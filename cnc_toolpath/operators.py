# SPDX-License-Identifier: GPL-3.0-or-later
"""Operators for CNC Toolpath v2.0: assignment, baking, smart selection, presets, and material sync."""

import math

import bmesh
import bpy
from bpy.props import StringProperty
from mathutils import Vector

from .constants import (
    ADDON_VERSION,
    POCKET_MODE_CONTOUR,
    POCKET_MODE_FACE_MILL,
    POCKET_MODE_TROCHOIDAL,
    SIDEWALL_AXIS_VECTORS,
)
from .geometry_pocket import (
    bake_object_pocket_distance_field,
    get_pocket_material_indices,
    is_pocket_material,
)
from .geometry_sidewall import (
    build_object_sidewall_uvs,
    get_sidewall_material_indices,
    is_sidewall_material,
)
from .shaders import (
    ensure_default_base_material,
    ensure_pocket_node_group,
    ensure_sidewall_node_group,
    get_base_material,
    get_or_create_derived_material,
    push_object_pocket_params,
    push_object_sidewall_params,
    push_scene_pocket_params,
    sync_derived_material,
    update_pocket_material_image,
)


def _ensure_slot_index(obj, mat):
    for idx, slot in enumerate(obj.material_slots):
        if slot.material == mat:
            return idx
    obj.data.materials.append(mat)
    return len(obj.material_slots) - 1


def _object_has_cnc_slots(obj):
    if obj is None or obj.type != "MESH":
        return False, False
    return bool(get_pocket_material_indices(obj)), bool(get_sidewall_material_indices(obj))


def _count_cnc_faces_fast(obj):
    if obj is None or obj.type != "MESH":
        return 0, 0
    p_slots = get_pocket_material_indices(obj)
    s_slots = get_sidewall_material_indices(obj)
    p_cnt = 0
    s_cnt = 0
    if p_slots or s_slots:
        for poly in obj.data.polygons:
            mi = poly.material_index
            if mi in p_slots:
                p_cnt += 1
            elif mi in s_slots:
                s_cnt += 1
    obj.cnc_toolpath.pocket_face_count = p_cnt
    obj.cnc_toolpath.sidewall_face_count = s_cnt
    if p_cnt == 0:
        obj.cnc_toolpath.pocket_group_count = 0
        obj.cnc_toolpath.pocket_df_valid = False
    if s_cnt == 0:
        obj.cnc_toolpath.sidewall_group_count = 0
        obj.cnc_toolpath.sidewall_uv_valid = False
    return p_cnt, s_cnt


def _assign_selected_faces(context, kind):
    scene = context.scene
    ensure_pocket_node_group()
    ensure_sidewall_node_group()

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
        p_cnt, s_cnt = _count_cnc_faces_fast(obj)
        if kind == "POCKET" or p_cnt > 0:
            if p_cnt > 0:
                res = bake_object_pocket_distance_field(obj, scene)
                update_pocket_material_image(obj, res.get("image"), scene)
                push_object_pocket_params(obj, scene)
        if kind == "SIDEWALL" or s_cnt > 0:
            if s_cnt > 0:
                build_object_sidewall_uvs(obj)
                push_object_sidewall_params(obj)
                if kind == "SIDEWALL":
                    obj.cnc_toolpath.show_sidewall_advanced = True

    return total_assigned, touched_objs


class CNC_OT_init_system(bpy.types.Operator):
    bl_idname = "cnc_toolpath.init_system"
    bl_label = "初始化刀路系统"
    bl_description = "初始化或升级共享 CNC 刀路/侧壁竖纹着色器节点组，并同步场景中的刀路材质"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        ensure_pocket_node_group(force_rebuild=True)
        ensure_sidewall_node_group(force_rebuild=True)

        synced_objs = 0
        used_derived = set()
        for obj in scene.objects:
            if obj.type != "MESH":
                continue
            has_p, has_s = _object_has_cnc_slots(obj)
            if not (has_p or has_s):
                continue
            df_img = (
                bpy.data.images.get(obj.cnc_toolpath.pocket_df_image_name)
                if obj.cnc_toolpath.pocket_df_image_name
                else bpy.data.images.get(f"CNC_DF_{obj.name}")
            )
            for slot in obj.material_slots:
                m = slot.material
                if is_pocket_material(m) or is_sidewall_material(m):
                    used_derived.add(m.name)
                    sync_derived_material(m, obj, scene, df_image=df_img)
            if obj.mode == "OBJECT":
                _count_cnc_faces_fast(obj)
            synced_objs += 1

        push_scene_pocket_params(scene)

        orphan_derived = [
            m.name
            for m in bpy.data.materials
            if (is_pocket_material(m) or is_sidewall_material(m)) and m.name not in used_derived
        ]
        if orphan_derived:
            self.report(
                {"INFO"},
                f"已初始化刀路系统（同步 {synced_objs} 个物体；跳过未使用材质: {', '.join(orphan_derived[:3])}）",
            )
        else:
            self.report({"INFO"}, f"已初始化 CNC 刀路系统 v{ADDON_VERSION}（同步 {synced_objs} 个物体）")
        return {"FINISHED"}


class CNC_OT_assign_pocket(bpy.types.Operator):
    bl_idname = "cnc_toolpath.assign_pocket"
    bl_label = "将所选面制作成凹腔刀路"
    bl_description = "将编辑模式下所选面转为 CNC 凹腔刀路材质，并自动烘焙 2D 边界距离场与局部平面坐标"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        count, _objs = _assign_selected_faces(context, "POCKET")
        if count == 0:
            self.report({"WARNING"}, "请先在编辑模式下选择至少一个面")
            return {"CANCELLED"}
        self.report({"INFO"}, f"已为 {count} 个面制作刀路材质")
        return {"FINISHED"}


class CNC_OT_assign_sidewall(bpy.types.Operator):
    bl_idname = "cnc_toolpath.assign_sidewall"
    bl_label = "将所选面制作成侧壁竖纹"
    bl_description = "将编辑模式下所选面转为 CNC 侧壁竖纹材质，并自动生成连续弧长与刀轴切线坐标"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        count, _objs = _assign_selected_faces(context, "SIDEWALL")
        if count == 0:
            self.report({"WARNING"}, "请先在编辑模式下选择至少一个面")
            return {"CANCELLED"}
        self.report({"INFO"}, f"已为 {count} 个面制作侧壁竖纹")
        return {"FINISHED"}


class CNC_OT_restore_base(bpy.types.Operator):
    bl_idname = "cnc_toolpath.restore_base"
    bl_label = "将所选面恢复为基础材质"
    bl_description = "将编辑模式下所选的刀路或侧壁竖纹面恢复为原始基础材质"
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
                if not (is_pocket_material(cur_mat) or is_sidewall_material(cur_mat)):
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
            self.report({"WARNING"}, "所选面中没有可恢复的刀路或竖纹面")
            return {"CANCELLED"}

        bpy.ops.object.mode_set(mode="OBJECT")
        for obj in touched_objs:
            p_cnt, s_cnt = _count_cnc_faces_fast(obj)
            if p_cnt > 0:
                res = bake_object_pocket_distance_field(obj, scene)
                update_pocket_material_image(obj, res.get("image"), scene)
            if s_cnt > 0:
                build_object_sidewall_uvs(obj)
        bpy.ops.object.mode_set(mode="EDIT")

        self.report({"INFO"}, f"已恢复 {restored_total} 个面")
        return {"FINISHED"}


class CNC_OT_select_coplanar(bpy.types.Operator):
    bl_idname = "cnc_toolpath.select_coplanar"
    bl_label = "选共面凹腔"
    bl_description = "基于当前所选面，一键扩展选中同一平面（±2° 法向、±0.25mm 高度）的所有共面凹腔面"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        obj = context.active_object
        bm = bmesh.from_edit_mesh(obj.data)
        seeds = [f for f in bm.faces if f.select]
        if not seeds:
            self.report({"WARNING"}, "请先点击选中至少一个目标平面面")
            return {"CANCELLED"}

        cos_tol = math.cos(math.radians(2.5))
        plane_tol = 0.00025
        planes = []
        for sf in seeds:
            n = sf.normal.normalized()
            d = sf.calc_center_median().dot(n)
            if not any(n.dot(pn) >= cos_tol and abs(d - pd) <= plane_tol for pn, pd in planes):
                planes.append((n, d))

        count = 0
        for f in bm.faces:
            if f.hide:
                continue
            fn = f.normal.normalized()
            fc = f.calc_center_median()
            for pn, pd in planes:
                if fn.dot(pn) >= cos_tol and abs(fc.dot(pn) - pd) <= plane_tol:
                    f.select = True
                    count += 1
                    break

        bm.select_flush(True)
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"已选中 {count} 个共面凹腔面")
        return {"FINISHED"}


class CNC_OT_select_sidewalls(bpy.types.Operator):
    bl_idname = "cnc_toolpath.select_sidewalls"
    bl_label = "选垂直侧壁"
    bl_description = "根据当前物体的侧壁刀轴，一键选中所有垂直于刀轴的侧壁面（若已选面则优先按法向推断刀轴）"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH" and context.active_object is not None

    def execute(self, context):
        obj = context.active_object
        bm = bmesh.from_edit_mesh(obj.data)
        axis_vec = Vector(SIDEWALL_AXIS_VECTORS.get(obj.cnc_toolpath.sidewall_axis, (0.0, 0.0, 1.0))).normalized()

        # Select faces whose normal is nearly perpendicular to the sidewall tool axis (|n . axis| <= sin(15 deg))
        sin_tol = math.sin(math.radians(15.0))
        count = 0
        for f in bm.faces:
            if f.hide:
                continue
            if abs(f.normal.normalized().dot(axis_vec)) <= sin_tol:
                f.select = True
                count += 1
            else:
                f.select = False

        bm.select_flush(True)
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"已沿刀轴 {obj.cnc_toolpath.sidewall_axis} 选中 {count} 个侧壁面")
        return {"FINISHED"}


class CNC_OT_apply_preset(bpy.types.Operator):
    bl_idname = "cnc_toolpath.apply_preset"
    bl_label = "应用工艺预设"
    bl_description = "将选定的真实 CNC 铣削工艺预设应用到当前场景与活动物体参数"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        sp = scene.cnc_toolpath
        obj = context.active_object
        op = obj.cnc_toolpath if (obj is not None and obj.type == "MESH") else None
        preset = sp.machining_preset

        if preset == "FINISH_ENDMILL":
            sp.stepover_mm = 1.35
            sp.scallop_height_um = 65.0
            sp.normal_strength = 1.00
            sp.cutter_bluntness = 2.00
            sp.realism = 0.12
            sp.pocket_anisotropy = 0.58
            sp.feed_arc_strength = 0.35
            sp.feed_per_tooth_mm = 0.22
            sp.junction_mark_strength = 0.00
            if op:
                op.pocket_mode = POCKET_MODE_CONTOUR
        elif preset == "HSM_MIRROR":
            sp.stepover_mm = 0.65
            sp.scallop_height_um = 25.0
            sp.normal_strength = 0.85
            sp.cutter_bluntness = 2.60
            sp.realism = 0.06
            sp.pocket_anisotropy = 0.72
            sp.feed_arc_strength = 0.20
            sp.feed_per_tooth_mm = 0.12
            sp.junction_mark_strength = 0.00
            if op:
                op.pocket_mode = POCKET_MODE_CONTOUR
        elif preset == "FACE_MILL":
            sp.scallop_height_um = 32.0
            sp.normal_strength = 1.00
            sp.cutter_bluntness = 1.90
            sp.realism = 0.08
            sp.pocket_anisotropy = 0.78
            sp.junction_mark_strength = 0.00
            if op:
                op.pocket_mode = POCKET_MODE_FACE_MILL
                op.cutter_diameter_mm = 36.0
                op.feed_pitch_mm = 0.36
                op.trailing_crosshatch = 0.42
        elif preset == "TROCHOIDAL_ROUGH":
            sp.stepover_mm = 1.15
            sp.scallop_height_um = 95.0
            sp.normal_strength = 1.25
            sp.cutter_bluntness = 1.75
            sp.realism = 0.24
            sp.pocket_anisotropy = 0.62
            sp.junction_mark_strength = 0.00
            if op:
                op.pocket_mode = POCKET_MODE_TROCHOIDAL
                op.cutter_diameter_mm = 12.0
        elif preset == "ROUGH_HEAVY":
            sp.stepover_mm = 2.20
            sp.scallop_height_um = 135.0
            sp.normal_strength = 1.40
            sp.cutter_bluntness = 1.65
            sp.realism = 0.36
            sp.pocket_anisotropy = 0.48
            sp.feed_arc_strength = 0.65
            sp.feed_per_tooth_mm = 0.42
            sp.junction_mark_strength = 0.18
            if op:
                op.pocket_mode = POCKET_MODE_CONTOUR
                op.stepdown_mm = 2.00
                op.stepdown_strength = 0.75
                op.flute_helix_deg = 22.0
        elif preset == "SIDEWALL_DEEP":
            if op:
                op.macro_band_width_mm = 3.00
                op.facet_deflection_deg = 2.60
                op.fine_flute_spacing_mm = 0.12
                op.fine_flute_height_um = 1.80
                op.sidewall_strength = 1.40
                op.sidewall_reflect_boost = 0.60
                op.stepdown_mm = 2.50
                op.stepdown_strength = 0.45
                op.flute_helix_deg = 0.0
        elif preset == "BALLNOSE_3D":
            if op:
                op.macro_band_width_mm = 6.00
                op.facet_deflection_deg = 0.60
                op.fine_flute_spacing_mm = 0.08
                op.fine_flute_height_um = 0.50
                op.sidewall_strength = 0.80
                op.sidewall_reflect_boost = 0.65
                op.stepdown_mm = 0.25
                op.stepdown_strength = 1.10
                op.flute_helix_deg = 0.0

        push_scene_pocket_params(scene)
        if obj is not None and obj.type == "MESH":
            push_object_pocket_params(obj, scene)
            push_object_sidewall_params(obj)

        self.report({"INFO"}, f"已应用 CNC 工艺预设: {preset}")
        return {"FINISHED"}


def _update_objects_toolpaths(objs, scene):
    ensure_pocket_node_group()
    ensure_sidewall_node_group()
    updated = 0
    for obj in objs:
        if obj.type != "MESH":
            continue
        p_cnt, s_cnt = _count_cnc_faces_fast(obj)
        if p_cnt == 0 and s_cnt == 0:
            continue
        if p_cnt > 0:
            res = bake_object_pocket_distance_field(obj, scene)
            update_pocket_material_image(obj, res.get("image"), scene)
            push_object_pocket_params(obj, scene)
        if s_cnt > 0:
            build_object_sidewall_uvs(obj)
            push_object_sidewall_params(obj)
        updated += 1
    return updated


class CNC_OT_update_selected(bpy.types.Operator):
    bl_idname = "cnc_toolpath.update_selected"
    bl_label = "生成 / 更新所选距离场"
    bl_description = "为当前所选包含刀路或侧壁竖纹的物体重新烘焙距离场与竖纹坐标"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        if context.mode != "OBJECT":
            return False
        objs = list(context.selected_objects)
        if context.active_object and context.active_object not in objs:
            objs.append(context.active_object)
        return any(any(_object_has_cnc_slots(o)) for o in objs if o.type == "MESH")

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == "MESH"]
        if context.active_object and context.active_object.type == "MESH" and context.active_object not in objs:
            objs.append(context.active_object)
        count = _update_objects_toolpaths(objs, context.scene)
        self.report({"INFO"}, f"已生成 / 更新 {count} 个物体")
        return {"FINISHED"}


class CNC_OT_update_all(bpy.types.Operator):
    bl_idname = "cnc_toolpath.update_all"
    bl_label = "更新全部距离场"
    bl_description = "为场景中所有包含 CNC 刀路或侧壁竖纹的物体重新烘焙距离场与竖纹坐标"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def execute(self, context):
        objs = [o for o in context.scene.objects if o.type == "MESH"]
        count = _update_objects_toolpaths(objs, context.scene)
        if count == 0:
            self.report({"WARNING"}, "场景中没有包含刀路面或侧壁竖纹面的物体")
            return {"CANCELLED"}
        self.report({"INFO"}, f"已更新全部 {count} 个物体")
        return {"FINISHED"}


class CNC_OT_resync_base(bpy.types.Operator):
    bl_idname = "cnc_toolpath.resync_base"
    bl_label = "从基础材质重新同步"
    bl_description = "将原始基础材质的颜色、金属度、粗糙度及节点网络重新同步到对应的刀路与侧壁竖纹材质"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def execute(self, context):
        scene = context.scene
        ensure_pocket_node_group()
        ensure_sidewall_node_group()

        selected = [o for o in context.selected_objects if o.type == "MESH"]
        if context.active_object and context.active_object.type == "MESH" and context.active_object not in selected:
            selected.append(context.active_object)

        target_objs = [o for o in selected if any(_object_has_cnc_slots(o))]
        if not target_objs:
            target_objs = [o for o in scene.objects if o.type == "MESH" and any(_object_has_cnc_slots(o))]

        synced_mats = 0
        for obj in target_objs:
            df_img = (
                bpy.data.images.get(obj.cnc_toolpath.pocket_df_image_name)
                if obj.cnc_toolpath.pocket_df_image_name
                else bpy.data.images.get(f"CNC_DF_{obj.name}")
            )
            for slot in obj.material_slots:
                m = slot.material
                if is_pocket_material(m) or is_sidewall_material(m):
                    if sync_derived_material(m, obj, scene, df_image=df_img):
                        synced_mats += 1

        if synced_mats == 0:
            self.report({"WARNING"}, "未找到可同步的刀路或侧壁竖纹材质")
            return {"CANCELLED"}
        self.report({"INFO"}, f"已从基础材质同步 {synced_mats} 个材质")
        return {"FINISHED"}


class CNC_OT_select_object(bpy.types.Operator):
    bl_idname = "cnc_toolpath.select_object"
    bl_label = "选中物体"
    bl_description = "在视图中选中并激活此含 CNC 刀路的物体"
    bl_options = {"REGISTER", "UNDO"}

    object_name: StringProperty(name="物体名称")

    def execute(self, context):
        obj = bpy.data.objects.get(self.object_name)
        if obj is None or obj.name not in context.view_layer.objects:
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
    CNC_OT_assign_sidewall,
    CNC_OT_restore_base,
    CNC_OT_select_coplanar,
    CNC_OT_select_sidewalls,
    CNC_OT_apply_preset,
    CNC_OT_update_selected,
    CNC_OT_update_all,
    CNC_OT_resync_base,
    CNC_OT_select_object,
)
