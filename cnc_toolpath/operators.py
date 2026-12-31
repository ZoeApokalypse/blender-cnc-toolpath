# SPDX-License-Identifier: GPL-3.0-or-later
"""Operators for CNC Toolpath v2.3: 5-surface per-object assignment, smart selection, custom presets, and universal sync."""

import math
from collections import deque

import bmesh
import bpy
from bpy.props import IntProperty, StringProperty
from mathutils import Vector

from .constants import (
    ADDON_VERSION,
    ATTR_FLAT_GROUP_ID,
    ATTR_POCKET_GROUP_ID,
    GROUP_OVERRIDE_INHERIT,
    SIDEWALL_AXIS_VECTORS,
)
from .geometry_chamfer import (
    build_object_chamfer_uvs,
    get_chamfer_material_indices,
)
from .geometry_decorative import (
    build_object_decorative_uvs,
    get_decorative_material_indices,
)
from .geometry_fillet import (
    build_object_fillet_uvs,
    get_fillet_material_indices,
)
from .geometry_pocket import (
    bake_object_flat_distance_field,
    bake_object_pocket_distance_field,
    get_flat_material_indices,
    get_pocket_material_indices,
    is_flat_material,
    resolve_face_group_effective,
    set_suppress_group_updates,
    sync_object_group_cfg_attribute,
)
from .geometry_sidewall import (
    build_object_sidewall_uvs,
    get_sidewall_material_indices,
)
from .presets import (
    apply_preset_to_object,
    delete_custom_preset,
    find_preset_by_id,
    is_custom_preset,
    save_custom_preset,
)
from .shaders import (
    ensure_chamfer_node_group,
    ensure_decorative_node_group,
    ensure_default_base_material,
    ensure_fillet_node_group,
    ensure_pocket_node_group,
    ensure_sidewall_node_group,
    get_base_material,
    get_or_create_derived_material,
    is_any_cnc_material,
    push_all_object_params,
    push_object_chamfer_params,
    push_object_decorative_params,
    push_object_fillet_params,
    push_object_flat_params,
    push_object_pocket_params,
    push_object_sidewall_params,
    sync_derived_material,
    update_flat_material_image,
    update_pocket_material_image,
)
from .translations import tr


def _ensure_slot_index(obj, mat):
    for idx, slot in enumerate(obj.material_slots):
        if slot.material == mat:
            return idx
    obj.data.materials.append(mat)
    return len(obj.material_slots) - 1


def _object_has_cnc_slots(obj):
    if obj is None or obj.type != "MESH":
        return False, False, False, False, False, False
    return (
        bool(get_pocket_material_indices(obj)),
        bool(get_flat_material_indices(obj)),
        bool(get_decorative_material_indices(obj)),
        bool(get_sidewall_material_indices(obj)),
        bool(get_fillet_material_indices(obj)),
        bool(get_chamfer_material_indices(obj)),
    )


def _count_cnc_faces_fast(obj):
    if obj is None or obj.type != "MESH":
        return 0, 0, 0, 0, 0, 0
    p_slots = get_pocket_material_indices(obj)
    fl_slots = get_flat_material_indices(obj)
    dec_slots = get_decorative_material_indices(obj)
    s_slots = get_sidewall_material_indices(obj)
    f_slots = get_fillet_material_indices(obj)
    c_slots = get_chamfer_material_indices(obj)
    p_cnt = fl_cnt = dec_cnt = s_cnt = f_cnt = c_cnt = 0
    if p_slots or fl_slots or dec_slots or s_slots or f_slots or c_slots:
        for poly in obj.data.polygons:
            mi = poly.material_index
            if mi in p_slots:
                p_cnt += 1
            elif mi in fl_slots:
                fl_cnt += 1
            elif mi in dec_slots:
                dec_cnt += 1
            elif mi in s_slots:
                s_cnt += 1
            elif mi in f_slots:
                f_cnt += 1
            elif mi in c_slots:
                c_cnt += 1
    op = obj.cnc_toolpath
    op.pocket_face_count = p_cnt
    op.flat_face_count = fl_cnt
    op.decorative_face_count = dec_cnt
    op.sidewall_face_count = s_cnt
    op.fillet_face_count = f_cnt
    op.chamfer_face_count = c_cnt
    if p_cnt == 0:
        op.pocket_group_count = 0
        op.pocket_df_valid = False
    if fl_cnt == 0:
        op.flat_group_count = 0
        op.flat_df_valid = False
    if dec_cnt == 0:
        op.decorative_group_count = 0
        op.decorative_uv_valid = False
    if s_cnt == 0:
        op.sidewall_group_count = 0
        op.sidewall_uv_valid = False
    if f_cnt == 0:
        op.fillet_group_count = 0
        op.fillet_uv_valid = False
    if c_cnt == 0:
        op.chamfer_group_count = 0
        op.chamfer_uv_valid = False
    return p_cnt, fl_cnt, dec_cnt, s_cnt, f_cnt, c_cnt


def _rebuild_object_cnc_data(obj, scene):
    """Rebuild distance fields & UVs for all 6 assigned CNC surface types on obj."""
    p_cnt, fl_cnt, dec_cnt, s_cnt, f_cnt, c_cnt = _count_cnc_faces_fast(obj)
    if p_cnt > 0:
        res = bake_object_pocket_distance_field(obj, scene)
        update_pocket_material_image(obj, res.get("image"), scene)
        push_object_pocket_params(obj, scene)
    if fl_cnt > 0:
        res = bake_object_flat_distance_field(obj, scene)
        update_flat_material_image(obj, res.get("image"), scene)
        push_object_flat_params(obj, scene)
    if dec_cnt > 0:
        build_object_decorative_uvs(obj)
        push_object_decorative_params(obj)
    if s_cnt > 0:
        build_object_sidewall_uvs(obj)
        push_object_sidewall_params(obj)
    if f_cnt > 0:
        build_object_fillet_uvs(obj)
        push_object_fillet_params(obj)
    if c_cnt > 0:
        build_object_chamfer_uvs(obj)
        push_object_chamfer_params(obj)
    return p_cnt, fl_cnt, dec_cnt, s_cnt, f_cnt, c_cnt


def _assign_selected_faces(context, kind):
    scene = context.scene
    ensure_pocket_node_group()
    ensure_decorative_node_group()
    ensure_sidewall_node_group()
    ensure_fillet_node_group()
    ensure_chamfer_node_group()

    edit_objs = [o for o in context.objects_in_mode if o.type == "MESH"]
    if not edit_objs and context.active_object and context.active_object.type == "MESH":
        edit_objs = [context.active_object]

    if not edit_objs:
        return 0, []

    total_assigned = 0
    touched_objs = []

    for obj in edit_objs:
        bm = bmesh.from_edit_mesh(obj.data)
        sel_faces = [f for f in bm.faces if f.select]
        if not sel_faces:
            continue

        default_base = ensure_default_base_material(obj)

        base_to_faces = {}
        for f in sel_faces:
            cur_mat = (
                obj.material_slots[f.material_index].material
                if 0 <= f.material_index < len(obj.material_slots)
                else None
            )
            base_mat = get_base_material(cur_mat) if cur_mat is not None else default_base
            if base_mat is None:
                base_mat = default_base
            base_to_faces.setdefault(base_mat, []).append(f)

        for base_mat, faces in base_to_faces.items():
            derived_mat = get_or_create_derived_material(obj, base_mat, kind, scene)
            slot_idx = _ensure_slot_index(obj, derived_mat)
            for f in faces:
                f.material_index = slot_idx
            total_assigned += len(faces)

        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        touched_objs.append(obj)

    if not touched_objs:
        return 0, []

    if context.mode == "EDIT_MESH":
        bpy.ops.object.mode_set(mode="OBJECT")

    for obj in touched_objs:
        _rebuild_object_cnc_data(obj, scene)

    if kind in ("POCKET", "FLAT", "DECORATIVE", "SIDEWALL", "FILLET", "CHAMFER"):
        scene.cnc_toolpath.active_ui_tab = kind

    return total_assigned, touched_objs


class CNC_OT_init_system(bpy.types.Operator):
    bl_idname = "cnc_toolpath.init_system"
    bl_label = "Initialize / Upgrade System"
    bl_description = "Initialize or rebuild shared CNC shader node groups and sync scene materials"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        ensure_pocket_node_group(force_rebuild=True)
        ensure_decorative_node_group(force_rebuild=True)
        ensure_sidewall_node_group(force_rebuild=True)
        ensure_fillet_node_group(force_rebuild=True)
        ensure_chamfer_node_group(force_rebuild=True)

        synced_objs = 0
        for obj in scene.objects:
            if obj.type != "MESH":
                continue
            if not any(_object_has_cnc_slots(obj)):
                continue
            op = obj.cnc_toolpath
            p_img = (
                bpy.data.images.get(op.pocket_df_image_name)
                if op.pocket_df_image_name
                else bpy.data.images.get(f"CNC_DF_{obj.name}")
            )
            fl_img = (
                bpy.data.images.get(op.flat_df_image_name)
                if op.flat_df_image_name
                else bpy.data.images.get(f"CNC_FLAT_DF_{obj.name}")
            )
            for slot in obj.material_slots:
                m = slot.material
                if is_any_cnc_material(m):
                    df_i = fl_img if is_flat_material(m) else p_img
                    sync_derived_material(m, obj, scene, df_image=df_i)
            if obj.mode == "OBJECT":
                _count_cnc_faces_fast(obj)
            push_all_object_params(obj, scene)
            synced_objs += 1

        self.report({"INFO"}, f"{tr('CNC Toolpath system initialized')} v{ADDON_VERSION} ({synced_objs})")
        return {"FINISHED"}


class CNC_OT_assign_pocket(bpy.types.Operator):
    bl_idname = "cnc_toolpath.assign_pocket"
    bl_label = "Assign Pocket"
    bl_description = "Convert selected faces into CNC pocket toolpath surfaces and bake 2D distance field"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        count, _objs = _assign_selected_faces(context, "POCKET")
        if count == 0:
            self.report({"WARNING"}, tr("Please select at least one face in Edit Mode"))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{tr('Pocket')}: {count} {tr('Faces')}")
        return {"FINISHED"}


class CNC_OT_assign_flat(bpy.types.Operator):
    bl_idname = "cnc_toolpath.assign_flat"
    bl_label = "Assign Flat"
    bl_description = "Convert selected faces into CNC flat face toolpath surfaces (independent planar settings)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        count, _objs = _assign_selected_faces(context, "FLAT")
        if count == 0:
            self.report({"WARNING"}, tr("Please select at least one face in Edit Mode"))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{tr('Flat Face')}: {count} {tr('Faces')}")
        return {"FINISHED"}


class CNC_OT_assign_decorative(bpy.types.Operator):
    bl_idname = "cnc_toolpath.assign_decorative"
    bl_label = "Assign Decorative"
    bl_description = "Convert selected faces into artistic CNC / horological decorative surfaces (Perlage, Geneva Stripes, CD/Sunburst, Guilloché)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        count, _objs = _assign_selected_faces(context, "DECORATIVE")
        if count == 0:
            self.report({"WARNING"}, tr("Please select at least one face in Edit Mode"))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{tr('Decorative Finish')}: {count} {tr('Faces')}")
        return {"FINISHED"}


class CNC_OT_assign_sidewall(bpy.types.Operator):
    bl_idname = "cnc_toolpath.assign_sidewall"
    bl_label = "Assign Sidewall"
    bl_description = "Convert selected faces into CNC vertical sidewall surfaces with continuous arc-length UVs"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        count, _objs = _assign_selected_faces(context, "SIDEWALL")
        if count == 0:
            self.report({"WARNING"}, tr("Please select at least one face in Edit Mode"))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{tr('Sidewall')}: {count} {tr('Faces')}")
        return {"FINISHED"}


class CNC_OT_assign_fillet(bpy.types.Operator):
    bl_idname = "cnc_toolpath.assign_fillet"
    bl_label = "Assign Fillet"
    bl_description = "Convert selected faces into CNC fillet surfaces (ball-nose scallop or form cutter)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        count, _objs = _assign_selected_faces(context, "FILLET")
        if count == 0:
            self.report({"WARNING"}, tr("Please select at least one face in Edit Mode"))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{tr('Fillet')}: {count} {tr('Faces')}")
        return {"FINISHED"}


class CNC_OT_assign_chamfer(bpy.types.Operator):
    bl_idname = "cnc_toolpath.assign_chamfer"
    bl_label = "Assign Chamfer"
    bl_description = "Convert selected faces into CNC chamfer surfaces (45° helical bevel cutter)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        count, _objs = _assign_selected_faces(context, "CHAMFER")
        if count == 0:
            self.report({"WARNING"}, tr("Please select at least one face in Edit Mode"))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{tr('Chamfer')}: {count} {tr('Faces')}")
        return {"FINISHED"}


class CNC_OT_restore_base(bpy.types.Operator):
    bl_idname = "cnc_toolpath.restore_base"
    bl_label = "Restore Base Material"
    bl_description = "Restore selected CNC faces back to their original base material"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        scene = context.scene
        edit_objs = [o for o in context.objects_in_mode if o.type == "MESH"]
        if not edit_objs and context.active_object and context.active_object.type == "MESH":
            edit_objs = [context.active_object]

        restored_total = 0
        touched_objs = []

        for obj in edit_objs:
            bm = bmesh.from_edit_mesh(obj.data)
            restored_obj = 0
            for f in bm.faces:
                if not f.select:
                    continue
                if not (0 <= f.material_index < len(obj.material_slots)):
                    continue
                cur_mat = obj.material_slots[f.material_index].material
                if not is_any_cnc_material(cur_mat):
                    continue
                base_mat = get_base_material(cur_mat)
                if base_mat is not None and base_mat != cur_mat:
                    slot_idx = _ensure_slot_index(obj, base_mat)
                    f.material_index = slot_idx
                    restored_obj += 1
            if restored_obj > 0:
                bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
                restored_total += restored_obj
                touched_objs.append(obj)

        if restored_total == 0:
            self.report({"WARNING"}, tr("Please select at least one face in Edit Mode"))
            return {"CANCELLED"}

        bpy.ops.object.mode_set(mode="OBJECT")
        for obj in touched_objs:
            _rebuild_object_cnc_data(obj, scene)
        bpy.ops.object.mode_set(mode="EDIT")

        self.report({"INFO"}, f"{tr('Restored faces to base material')}: {restored_total}")
        return {"FINISHED"}


class CNC_OT_select_coplanar(bpy.types.Operator):
    bl_idname = "cnc_toolpath.select_coplanar"
    bl_label = "Select Coplanar"
    bl_description = "Expand selection to all coplanar faces on the same plane (±2°, ±0.25 mm)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        obj = context.active_object
        bm = bmesh.from_edit_mesh(obj.data)
        seeds = [f for f in bm.faces if f.select]
        if not seeds:
            self.report({"WARNING"}, tr("Please select at least one face in Edit Mode"))
            return {"CANCELLED"}

        cos_tol = math.cos(math.radians(2.0))
        plane_tol_m = 0.00025
        planes = [(f.normal.normalized(), f.calc_center_median().dot(f.normal.normalized())) for f in seeds]

        count = 0
        for f in bm.faces:
            fn = f.normal.normalized()
            fc = f.calc_center_median()
            for pn, pd in planes:
                if fn.dot(pn) >= cos_tol and abs(fc.dot(pn) - pd) <= plane_tol_m:
                    f.select = True
                    count += 1
                    break

        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"{tr('Selected faces')}: {count}")
        return {"FINISHED"}


class CNC_OT_select_sidewalls(bpy.types.Operator):
    bl_idname = "cnc_toolpath.select_sidewalls"
    bl_label = "Select Sidewalls"
    bl_description = "Select all faces perpendicular to the active Sidewall Axis"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        obj = context.active_object
        axis_key = obj.cnc_toolpath.sidewall_axis
        bm = bmesh.from_edit_mesh(obj.data)

        if axis_key == "AUTO":
            seeds = [f for f in bm.faces if f.select]
            if seeds:
                # If a planar pocket floor was selected, use its average normal as spindle axis
                n_acc = Vector((0.0, 0.0, 0.0))
                for f in seeds:
                    n_acc += f.normal * max(f.calc_area(), 1e-10)
                axis = n_acc.normalized() if n_acc.length > 1e-6 else Vector((0.0, 0.0, 1.0))
            else:
                axis = Vector((0.0, 0.0, 1.0))
        else:
            axis = Vector(SIDEWALL_AXIS_VECTORS.get(axis_key, (0.0, 0.0, 1.0))).normalized()

        sin_tol = math.sin(math.radians(10.0))
        count = 0
        for f in bm.faces:
            fn = f.normal.normalized()
            is_wall = abs(fn.dot(axis)) <= sin_tol
            f.select = is_wall
            if is_wall:
                count += 1

        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"{tr('Selected faces')}: {count} ({axis_key})")
        return {"FINISHED"}


def _face_is_large_flat(face, area_thresh):
    if face.calc_area() <= area_thresh:
        return False
    for e in face.edges:
        if len(e.link_faces) == 2:
            if math.degrees(e.calc_face_angle(0.0)) >= 1.2:
                return False
    return True


class CNC_OT_select_fillets(bpy.types.Operator):
    bl_idname = "cnc_toolpath.select_fillets"
    bl_label = "Select Fillets"
    bl_description = "Expand selection along smoothly curved fillet strips without spilling onto flat faces"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        obj = context.active_object
        bm = bmesh.from_edit_mesh(obj.data)
        seeds = [f for f in bm.faces if f.select]
        if not seeds:
            self.report({"WARNING"}, tr("Please select at least one face in Edit Mode"))
            return {"CANCELLED"}

        seed_mats = {f.material_index for f in seeds}
        seed_areas = sorted(f.calc_area() for f in seeds)
        med_area = max(seed_areas[len(seed_areas) // 2], 1e-10)
        area_cutoff = med_area * 4.5
        seed_max_edge = max(max(e.calc_length() for e in f.edges) for f in seeds)
        edge_len_cutoff = max(seed_max_edge * 2.4, 1e-4)

        visited = {f.index for f in seeds}
        q = deque(seeds)
        while q:
            cur = q.popleft()
            for e in cur.edges:
                if len(e.link_faces) != 2:
                    continue
                ang_deg = math.degrees(e.calc_face_angle(0.0))
                if ang_deg > 26.0:
                    continue
                nb = e.link_faces[0] if e.link_faces[1] == cur else e.link_faces[1]
                if nb.index in visited or nb.material_index not in seed_mats:
                    continue
                if nb.calc_area() > area_cutoff or _face_is_large_flat(nb, area_cutoff):
                    continue
                if max(ne.calc_length() for ne in nb.edges) > edge_len_cutoff:
                    continue
                has_curve = any(
                    len(ne.link_faces) == 2 and 2.5 <= math.degrees(ne.calc_face_angle(0.0)) <= 26.0
                    for ne in nb.edges
                )
                if not has_curve:
                    continue
                visited.add(nb.index)
                nb.select = True
                q.append(nb)

        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"{tr('Selected faces')}: {len(visited)}")
        return {"FINISHED"}


class CNC_OT_select_chamfers(bpy.types.Operator):
    bl_idname = "cnc_toolpath.select_chamfers"
    bl_label = "Select Chamfers"
    bl_description = "Expand selection along narrow chamfer/bevel strips bounded by crisp crease edges"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        obj = context.active_object
        bm = bmesh.from_edit_mesh(obj.data)
        seeds = [f for f in bm.faces if f.select]
        if not seeds:
            self.report({"WARNING"}, tr("Please select at least one face in Edit Mode"))
            return {"CANCELLED"}

        seed_mats = {f.material_index for f in seeds}
        seed_areas = sorted(f.calc_area() for f in seeds)
        med_area = max(seed_areas[len(seed_areas) // 2], 1e-10)
        area_max = med_area * 8.0

        visited = {f.index for f in seeds}
        q = deque(seeds)
        while q:
            cur = q.popleft()
            for e in cur.edges:
                if len(e.link_faces) != 2:
                    continue
                ang_deg = math.degrees(e.calc_face_angle(0.0))
                if ang_deg >= 22.0:
                    continue
                nb = e.link_faces[0] if e.link_faces[1] == cur else e.link_faces[1]
                if nb.index in visited or nb.material_index not in seed_mats:
                    continue
                if nb.calc_area() > area_max:
                    continue
                visited.add(nb.index)
                nb.select = True
                q.append(nb)

        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"{tr('Selected faces')}: {len(visited)}")
        return {"FINISHED"}


class CNC_OT_apply_preset(bpy.types.Operator):
    bl_idname = "cnc_toolpath.apply_preset"
    bl_label = "Apply Preset"
    bl_description = "Apply the selected built-in or custom machining preset"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        sp = scene.cnc_toolpath
        preset = find_preset_by_id(sp.machining_preset)
        if preset is None:
            return {"CANCELLED"}

        targets = [o for o in context.selected_objects if o.type == "MESH"]
        if not targets and context.active_object and context.active_object.type == "MESH":
            targets = [context.active_object]

        target_planar = "FLAT" if sp.active_ui_tab == "FLAT" else "POCKET"
        for obj in targets:
            op = obj.cnc_toolpath
            prev_p_df = (op.contour_method, round(op.corner_radius_mm, 4), round(op.corner_smooth_mm, 4))
            prev_f_df = (op.flat_contour_method, round(op.flat_corner_radius_mm, 4), round(op.flat_corner_smooth_mm, 4))
            apply_preset_to_object(preset, obj, target_planar=target_planar)
            cur_p_df = (op.contour_method, round(op.corner_radius_mm, 4), round(op.corner_smooth_mm, 4))
            cur_f_df = (op.flat_contour_method, round(op.flat_corner_radius_mm, 4), round(op.flat_corner_smooth_mm, 4))
            if obj.mode == "OBJECT":
                if cur_p_df != prev_p_df and get_pocket_material_indices(obj):
                    res = bake_object_pocket_distance_field(obj, scene)
                    update_pocket_material_image(obj, res.get("image"), scene)
                if cur_f_df != prev_f_df and get_flat_material_indices(obj):
                    res = bake_object_flat_distance_field(obj, scene)
                    update_flat_material_image(obj, res.get("image"), scene)
            push_all_object_params(obj, scene)

        self.report({"INFO"}, f"{tr('Preset applied')}: {tr(preset['name'])}")
        return {"FINISHED"}


class CNC_OT_save_preset(bpy.types.Operator):
    bl_idname = "cnc_toolpath.save_preset"
    bl_label = "Save Current as Preset"
    bl_description = "Save all current CNC parameters as a reusable custom preset"
    bl_options = {"REGISTER", "UNDO"}

    preset_name: StringProperty(
        name="Preset Name",
        description="Name for the new custom machining preset",
        default="My CNC Preset",
    )

    def invoke(self, context, event):
        cur = find_preset_by_id(context.scene.cnc_toolpath.machining_preset)
        if cur and is_custom_preset(cur.get("id", "")):
            self.preset_name = cur["name"]
        return context.window_manager.invoke_props_dialog(self, width=300)

    def draw(self, context):
        self.layout.prop(self, "preset_name")

    def execute(self, context):
        name = self.preset_name.strip()
        if not name:
            self.report({"WARNING"}, tr("Please enter a preset name"))
            return {"CANCELLED"}

        new_id = save_custom_preset(context.scene, context.active_object, name)
        try:
            context.scene.cnc_toolpath.machining_preset = new_id
        except Exception:
            pass
        self.report({"INFO"}, f"{tr('Preset saved')}: {name}")
        return {"FINISHED"}


class CNC_OT_delete_preset(bpy.types.Operator):
    bl_idname = "cnc_toolpath.delete_preset"
    bl_label = "Delete Custom Preset"
    bl_description = "Delete the currently selected custom user preset"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if context.scene is None or not hasattr(context.scene, "cnc_toolpath"):
            return False
        return is_custom_preset(context.scene.cnc_toolpath.machining_preset)

    def execute(self, context):
        sp = context.scene.cnc_toolpath
        pid = sp.machining_preset
        if not is_custom_preset(pid):
            self.report({"WARNING"}, tr("Built-in presets cannot be deleted"))
            return {"CANCELLED"}
        if delete_custom_preset(pid):
            sp.machining_preset = "FINISH_ENDMILL"
            self.report({"INFO"}, tr("Preset deleted"))
            return {"FINISHED"}
        return {"CANCELLED"}


def _update_objects(objects, scene):
    ensure_pocket_node_group()
    ensure_decorative_node_group()
    ensure_sidewall_node_group()
    ensure_fillet_node_group()
    ensure_chamfer_node_group()

    updated = 0
    for obj in objects:
        if obj is None or obj.type != "MESH":
            continue
        if not any(_object_has_cnc_slots(obj)):
            continue
        counts = _rebuild_object_cnc_data(obj, scene)
        if any(counts):
            updated += 1
    return updated


class CNC_OT_update_selected(bpy.types.Operator):
    bl_idname = "cnc_toolpath.update_selected"
    bl_label = "Update Selected"
    bl_description = "Generate or update 2D distance fields and ribbon UVs for selected objects"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        was_edit = context.mode == "EDIT_MESH"
        if was_edit:
            bpy.ops.object.mode_set(mode="OBJECT")

        targets = [o for o in context.selected_objects if o.type == "MESH"]
        if not targets and context.active_object and context.active_object.type == "MESH":
            targets = [context.active_object]

        updated = _update_objects(targets, context.scene)
        if was_edit:
            bpy.ops.object.mode_set(mode="EDIT")

        self.report({"INFO"}, f"{tr('Updated')}: {updated}")
        return {"FINISHED"}


class CNC_OT_update_all(bpy.types.Operator):
    bl_idname = "cnc_toolpath.update_all"
    bl_label = "Update All"
    bl_description = "Update all CNC objects in the scene"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        was_edit = context.mode == "EDIT_MESH"
        if was_edit:
            bpy.ops.object.mode_set(mode="OBJECT")

        targets = [o for o in context.scene.objects if o.type == "MESH"]
        updated = _update_objects(targets, context.scene)
        if was_edit:
            bpy.ops.object.mode_set(mode="EDIT")

        self.report({"INFO"}, f"{tr('Updated')}: {updated}")
        return {"FINISHED"}


class CNC_OT_resync_base(bpy.types.Operator):
    bl_idname = "cnc_toolpath.resync_base"
    bl_label = "Resync Base Material"
    bl_description = "Copy changes from base materials while preserving CNC shader wiring"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        ensure_pocket_node_group()
        ensure_decorative_node_group()
        ensure_sidewall_node_group()
        ensure_fillet_node_group()
        ensure_chamfer_node_group()

        targets = [o for o in context.selected_objects if o.type == "MESH"]
        if not targets and context.active_object and context.active_object.type == "MESH":
            targets = [context.active_object]
        if not targets:
            targets = [o for o in scene.objects if o.type == "MESH"]

        synced = 0
        done_mats = set()
        for obj in targets:
            op = obj.cnc_toolpath
            p_img = (
                bpy.data.images.get(op.pocket_df_image_name)
                if op.pocket_df_image_name
                else bpy.data.images.get(f"CNC_DF_{obj.name}")
            )
            fl_img = (
                bpy.data.images.get(op.flat_df_image_name)
                if op.flat_df_image_name
                else bpy.data.images.get(f"CNC_FLAT_DF_{obj.name}")
            )
            for slot in obj.material_slots:
                m = slot.material
                if m is None or m.name in done_mats:
                    continue
                if is_any_cnc_material(m):
                    df_i = fl_img if is_flat_material(m) else p_img
                    if sync_derived_material(m, obj, scene, df_image=df_i):
                        done_mats.add(m.name)
                        synced += 1

        self.report({"INFO"}, f"{tr('Synced materials from base')}: {synced}")
        return {"FINISHED"}


class CNC_OT_select_face_group(bpy.types.Operator):
    bl_idname = "cnc_toolpath.select_face_group"
    bl_label = "Select Face Group"
    bl_description = "Highlight and select all faces belonging to this linked-flat face group in Edit Mode"
    bl_options = {"REGISTER", "UNDO"}

    kind: StringProperty(name="Surface Kind", default="POCKET")
    group_index: IntProperty(name="Group Index", default=-1)

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == "MESH"

    def execute(self, context):
        obj = context.active_object
        op = obj.cnc_toolpath
        is_flat = (self.kind == "FLAT")
        coll = op.flat_groups if is_flat else op.pocket_groups
        g_idx = self.group_index if self.group_index >= 0 else (op.active_flat_group_index if is_flat else op.active_pocket_group_index)
        if g_idx < 0 or g_idx >= len(coll):
            return {"CANCELLED"}

        attr_id_name = ATTR_FLAT_GROUP_ID if is_flat else ATTR_POCKET_GROUP_ID
        if obj.mode != "EDIT":
            bpy.ops.object.mode_set(mode="EDIT")
        context.tool_settings.mesh_select_mode = (False, False, True)

        bm = bmesh.from_edit_mesh(obj.data)
        bm.faces.ensure_lookup_table()
        gid_lay = bm.faces.layers.int.get(attr_id_name)
        if gid_lay is None:
            self.report({"WARNING"}, tr("Needs Update"))
            return {"CANCELLED"}

        count = 0
        first_face = None
        for f in bm.faces:
            match = (int(f[gid_lay]) == g_idx)
            f.select = match
            if match:
                count += 1
                if first_face is None:
                    first_face = f
        if first_face is not None:
            bm.faces.active = first_face
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"{tr('Selected faces')}: {count} ({coll[g_idx].name})")
        return {"FINISHED"}


class CNC_OT_pick_face_group(bpy.types.Operator):
    bl_idname = "cnc_toolpath.pick_face_group"
    bl_label = "Pick from Selected Face"
    bl_description = "Focus the linked-flat face group containing the currently selected face in Edit Mode"
    bl_options = {"REGISTER", "UNDO"}

    kind: StringProperty(name="Surface Kind", default="POCKET")

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return context.mode == "EDIT_MESH" and obj is not None and obj.type == "MESH"

    def execute(self, context):
        obj = context.active_object
        op = obj.cnc_toolpath
        bm = bmesh.from_edit_mesh(obj.data)
        bm.faces.ensure_lookup_table()

        candidates = []
        if bm.faces.active is not None and bm.faces.active.select:
            candidates.append(bm.faces.active)
        candidates.extend(f for f in bm.faces if f.select and f != bm.faces.active)
        if not candidates:
            self.report({"WARNING"}, tr("Please select at least one face in Edit Mode"))
            return {"CANCELLED"}

        search_order = [("FLAT", ATTR_FLAT_GROUP_ID), ("POCKET", ATTR_POCKET_GROUP_ID)] if self.kind == "FLAT" else [("POCKET", ATTR_POCKET_GROUP_ID), ("FLAT", ATTR_FLAT_GROUP_ID)]
        for k_name, attr_name in search_order:
            gid_lay = bm.faces.layers.int.get(attr_name)
            if gid_lay is None:
                continue
            coll = op.flat_groups if k_name == "FLAT" else op.pocket_groups
            for f in candidates:
                gid = int(f[gid_lay])
                if 0 <= gid < len(coll):
                    if k_name == "FLAT":
                        op.active_flat_group_index = gid
                    else:
                        op.active_pocket_group_index = gid
                    context.scene.cnc_toolpath.active_ui_tab = k_name
                    self.report({"INFO"}, f"{tr('Face Group')}: {coll[gid].name} ({coll[gid].face_count} {tr('Faces')})")
                    return {"FINISHED"}

        self.report({"WARNING"}, tr("Selected face does not belong to any baked Pocket or Flat group"))
        return {"CANCELLED"}


class CNC_OT_reset_face_group(bpy.types.Operator):
    bl_idname = "cnc_toolpath.reset_face_group"
    bl_label = "Reset Group Override"
    bl_description = "Reset this linked-flat face group back to inheriting all object-level settings"
    bl_options = {"REGISTER", "UNDO"}

    kind: StringProperty(name="Surface Kind", default="POCKET")
    group_index: IntProperty(name="Group Index", default=-1)

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == "MESH"

    def execute(self, context):
        obj = context.active_object
        scene = context.scene
        op = obj.cnc_toolpath
        is_flat = (self.kind == "FLAT")
        coll = op.flat_groups if is_flat else op.pocket_groups
        g_idx = self.group_index if self.group_index >= 0 else (op.active_flat_group_index if is_flat else op.active_pocket_group_index)
        if g_idx < 0 or g_idx >= len(coll):
            return {"CANCELLED"}

        g_item = coll[g_idx]
        prev_eff = resolve_face_group_effective(op, g_item, is_flat=is_flat)
        obj_cr = float(op.flat_corner_radius_mm if is_flat else op.corner_radius_mm)
        obj_ofp = int(op.flat_outer_finish_passes if is_flat else op.outer_finish_passes)

        set_suppress_group_updates(True)
        try:
            g_item.contour_method = GROUP_OVERRIDE_INHERIT
            g_item.use_custom_corner_radius = False
            g_item.corner_radius_mm = obj_cr
            g_item.cutting_order = GROUP_OVERRIDE_INHERIT
            g_item.use_custom_outer_passes = False
            g_item.outer_finish_passes = obj_ofp
        finally:
            set_suppress_group_updates(False)

        new_eff = resolve_face_group_effective(op, g_item, is_flat=is_flat)
        need_rebake = (prev_eff[0] != new_eff[0]) or (abs(prev_eff[1] - new_eff[1]) > 1e-4)

        if need_rebake:
            was_edit = (obj.mode == "EDIT")
            if was_edit:
                bpy.ops.object.mode_set(mode="OBJECT")
            if is_flat:
                res = bake_object_flat_distance_field(obj, scene)
                update_flat_material_image(obj, res.get("image"), scene)
                push_object_flat_params(obj, scene)
            else:
                res = bake_object_pocket_distance_field(obj, scene)
                update_pocket_material_image(obj, res.get("image"), scene)
                push_object_pocket_params(obj, scene)
            if was_edit:
                bpy.ops.object.mode_set(mode="EDIT")
        else:
            sync_object_group_cfg_attribute(obj, kind=self.kind)

        self.report({"INFO"}, f"{tr('Reset Group Override')}: {g_item.name}")
        return {"FINISHED"}


class CNC_OT_select_object(bpy.types.Operator):
    bl_idname = "cnc_toolpath.select_object"
    bl_label = "Select Object"
    bl_description = "Select and activate this CNC object in the viewport"
    bl_options = {"REGISTER", "UNDO"}

    object_name: StringProperty(name="Object Name", default="")

    def execute(self, context):
        obj = context.scene.objects.get(self.object_name)
        if obj is None:
            return {"CANCELLED"}
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {"FINISHED"}


CLASSES = (
    CNC_OT_init_system,
    CNC_OT_assign_pocket,
    CNC_OT_assign_flat,
    CNC_OT_assign_decorative,
    CNC_OT_assign_sidewall,
    CNC_OT_assign_fillet,
    CNC_OT_assign_chamfer,
    CNC_OT_restore_base,
    CNC_OT_select_coplanar,
    CNC_OT_select_sidewalls,
    CNC_OT_select_fillets,
    CNC_OT_select_chamfers,
    CNC_OT_apply_preset,
    CNC_OT_save_preset,
    CNC_OT_delete_preset,
    CNC_OT_update_selected,
    CNC_OT_update_all,
    CNC_OT_resync_base,
    CNC_OT_select_face_group,
    CNC_OT_pick_face_group,
    CNC_OT_reset_face_group,
    CNC_OT_select_object,
)
