# SPDX-License-Identifier: GPL-3.0-or-later
"""Clean, tabbed, multi-language (EN/ZH/JA) 3D Viewport N-Panel UI for CNC Toolpath v2.2."""

import bpy

from .constants import (
    ADDON_VERSION,
    CHAMFER_MODE_MULTI,
    FILLET_MODE_BALL_NOSE,
    PANEL_CATEGORY,
    PANEL_LABEL,
    POCKET_MODE_CONTOUR,
    POCKET_MODE_FACE_MILL,
    POCKET_MODE_PARALLEL,
    POCKET_MODE_SPIRAL,
    POCKET_MODE_TROCHOIDAL,
)
from .geometry_chamfer import get_chamfer_material_indices
from .geometry_fillet import get_fillet_material_indices
from .geometry_pocket import get_pocket_material_indices
from .geometry_sidewall import get_sidewall_material_indices
from .translations import tr


def _surface_flags(obj):
    if obj is None or obj.type != "MESH":
        return False, False, False, False
    op = obj.cnc_toolpath
    has_p = bool(get_pocket_material_indices(obj)) and (op.pocket_face_count > 0 or op.pocket_df_valid)
    has_s = bool(get_sidewall_material_indices(obj)) and (op.sidewall_face_count > 0 or op.sidewall_uv_valid)
    has_f = bool(get_fillet_material_indices(obj)) and (op.fillet_face_count > 0 or op.fillet_uv_valid)
    has_c = bool(get_chamfer_material_indices(obj)) and (op.chamfer_face_count > 0 or op.chamfer_uv_valid)
    return has_p, has_s, has_f, has_c


class CNC_PT_main_panel(bpy.types.Panel):
    bl_idname = "CNC_PT_main_panel"
    bl_label = PANEL_LABEL
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = PANEL_CATEGORY

    def _draw_pocket_tab(self, layout, scene, obj, has_p):
        sp = scene.cnc_toolpath
        op = obj.cnc_toolpath

        if has_p:
            status_txt = f"{tr('Ready')} · {op.pocket_face_count} {tr('Faces')} / {op.pocket_group_count} {tr('Groups')}"
            layout.label(text=status_txt, icon="CHECKMARK")
        else:
            layout.label(text="Not assigned on active object yet (assign in Edit Mode)", icon="INFO")

        # 1. Strategy
        b_strat = layout.box()
        b_strat.label(text="Toolpath Strategy", icon="CURVE_PATH")
        b_strat.prop(op, "pocket_mode", text="")
        if op.pocket_mode == POCKET_MODE_PARALLEL:
            b_strat.prop(op, "parallel_angle")
        elif op.pocket_mode == POCKET_MODE_SPIRAL:
            col = b_strat.column(align=True)
            col.prop(op, "spiral_offset_x")
            col.prop(op, "spiral_offset_y")
            b_strat.label(text="Auto Center + Offset · Counter-Clockwise", icon="INFO")
        elif op.pocket_mode == POCKET_MODE_FACE_MILL:
            col = b_strat.column(align=True)
            col.prop(op, "parallel_angle")
            col.prop(op, "cutter_diameter_mm")
            col.prop(op, "feed_pitch_mm")
            col.prop(op, "trailing_crosshatch")
        elif op.pocket_mode == POCKET_MODE_TROCHOIDAL:
            col = b_strat.column(align=True)
            col.prop(op, "parallel_angle")
            col.prop(op, "cutter_diameter_mm")

        # 2. Primary Profile
        b_prof = layout.box()
        b_prof.label(text="Primary Profile", icon="MOD_WAVE")
        col = b_prof.column(align=True)
        col.prop(sp, "stepover_mm")
        col.prop(sp, "scallop_height_um")
        col.prop(sp, "cutter_bluntness")
        if op.pocket_mode == POCKET_MODE_CONTOUR:
            col.prop(sp, "corner_smooth_mm")

        # 3. Bottom Feed Arcs & Micro Detail
        b_feed = layout.box()
        b_feed.label(text="Feed Arcs & Micro Detail", icon="FORCE_VORTEX")
        col = b_feed.column(align=True)
        col.prop(sp, "feed_arc_strength")
        col.prop(sp, "feed_per_tooth_mm")
        col.prop(sp, "realism")
        if op.pocket_mode == POCKET_MODE_CONTOUR:
            col.prop(sp, "junction_mark_strength")

        # 4. Shading & Bake Quality
        b_opt = layout.box()
        b_opt.label(text="Shading & Bake Quality", icon="SHADING_RENDERED")
        col = b_opt.column(align=True)
        col.prop(sp, "normal_strength")
        col.prop(sp, "pocket_anisotropy")
        col.separator(factor=0.4)
        col.prop(sp, "group_resolution")

    def _draw_sidewall_tab(self, layout, obj, has_s):
        op = obj.cnc_toolpath
        if has_s and op.sidewall_uv_valid:
            status_txt = f"{tr('Ready')} · {op.sidewall_face_count} {tr('Faces')} / {op.sidewall_group_count} {tr('Groups')}"
            layout.label(text=status_txt, icon="CHECKMARK")
        elif has_s:
            layout.label(text="Needs Update", icon="ERROR")
        else:
            layout.label(text="Not assigned on active object yet (assign in Edit Mode)", icon="INFO")

        b_ax = layout.box()
        b_ax.label(text="Tool Axis", icon="ORIENTATION_LOCAL")
        row = b_ax.row(align=True)
        row.prop(op, "sidewall_axis", expand=True)

        b_mac = layout.box()
        b_mac.label(text="Macro Facets & Z Step-Down", icon="MOD_ARRAY")
        col = b_mac.column(align=True)
        col.prop(op, "macro_band_width_mm")
        col.prop(op, "facet_deflection_deg")
        col.separator(factor=0.4)
        col.prop(op, "stepdown_mm")
        col.prop(op, "stepdown_strength")

        b_fin = layout.box()
        b_fin.label(text="Fine Flutes & Sheen", icon="SHADING_RENDERED")
        col = b_fin.column(align=True)
        col.prop(op, "fine_flute_spacing_mm")
        col.prop(op, "fine_flute_height_um")
        col.prop(op, "flute_helix_deg")
        col.separator(factor=0.4)
        col.prop(op, "sidewall_strength")
        col.prop(op, "sidewall_reflect_boost")

    def _draw_fillet_tab(self, layout, obj, has_f):
        op = obj.cnc_toolpath
        if has_f and op.fillet_uv_valid:
            status_txt = f"{tr('Ready')} · {op.fillet_face_count} {tr('Faces')} / {op.fillet_group_count} {tr('Groups')}"
            layout.label(text=status_txt, icon="CHECKMARK")
        elif has_f:
            layout.label(text="Needs Update", icon="ERROR")
        else:
            layout.label(text="Not assigned on active object yet (assign in Edit Mode)", icon="INFO")

        b_st = layout.box()
        b_st.label(text="Fillet Strategy", icon="SPHERECURVE")
        b_st.prop(op, "fillet_mode", text="")
        b_st.prop(op, "fillet_swap_uv")

        if op.fillet_mode == FILLET_MODE_BALL_NOSE:
            b_sc = layout.box()
            b_sc.label(text="Ball-Nose Scallop", icon="MOD_WAVE")
            col = b_sc.column(align=True)
            col.prop(op, "fillet_stepover_mm")
            col.prop(op, "fillet_scallop_um")
            col.prop(op, "fillet_bluntness")
        else:
            b_sc = layout.box()
            b_sc.label(text="Primary Profile", icon="MOD_WAVE")
            b_sc.prop(op, "fillet_scallop_um")

        b_fd = layout.box()
        b_fd.label(text="Micro Feed & Sheen", icon="SHADING_RENDERED")
        col = b_fd.column(align=True)
        col.prop(op, "fillet_feed_strength")
        col.prop(op, "fillet_feed_pitch_mm")
        col.separator(factor=0.4)
        col.prop(op, "fillet_normal_strength")
        col.prop(op, "fillet_anisotropy")

    def _draw_chamfer_tab(self, layout, obj, has_c):
        op = obj.cnc_toolpath
        if has_c and op.chamfer_uv_valid:
            status_txt = f"{tr('Ready')} · {op.chamfer_face_count} {tr('Faces')} / {op.chamfer_group_count} {tr('Groups')}"
            layout.label(text=status_txt, icon="CHECKMARK")
        elif has_c:
            layout.label(text="Needs Update", icon="ERROR")
        else:
            layout.label(text="Not assigned on active object yet (assign in Edit Mode)", icon="INFO")

        b_st = layout.box()
        b_st.label(text="Chamfer Strategy", icon="MOD_BEVEL")
        b_st.prop(op, "chamfer_mode", text="")
        if op.chamfer_mode == CHAMFER_MODE_MULTI:
            b_st.prop(op, "chamfer_stepover_mm")
        b_st.prop(op, "chamfer_flip_angle")

        b_fl = layout.box()
        b_fl.label(text="Flute & Edge Marks", icon="MOD_WAVE")
        col = b_fl.column(align=True)
        col.prop(op, "chamfer_flute_spacing_mm")
        col.prop(op, "chamfer_flute_height_um")
        col.prop(op, "chamfer_helix_deg")
        col.prop(op, "chamfer_edge_groove")

        b_sh = layout.box()
        b_sh.label(text="Shading & Bake Quality", icon="SHADING_RENDERED")
        col = b_sh.column(align=True)
        col.prop(op, "chamfer_normal_strength")
        col.prop(op, "chamfer_anisotropy")

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = False
        scene = context.scene
        sp = scene.cnc_toolpath
        obj = context.active_object

        # ------------------------------------------------------------------
        # 1. Context-Aware Quick Action Bar
        # ------------------------------------------------------------------
        box_act = layout.box()
        if context.mode == "EDIT_MESH":
            box_act.label(text="Edit Mode — Assign Faces", icon="EDITMODE_HLT")
            grid = box_act.grid_flow(row_major=True, columns=2, even_columns=True, even_rows=True, align=True)
            grid.operator("cnc_toolpath.assign_pocket", text="Pocket", icon="MESH_GRID")
            grid.operator("cnc_toolpath.assign_sidewall", text="Sidewall", icon="MOD_ARRAY")
            grid.operator("cnc_toolpath.assign_fillet", text="Fillet", icon="SPHERECURVE")
            grid.operator("cnc_toolpath.assign_chamfer", text="Chamfer", icon="MOD_BEVEL")

            box_act.separator(factor=0.3)
            box_act.label(text="Smart Select", icon="RESTRICT_SELECT_OFF")
            row_sel = box_act.row(align=True)
            row_sel.operator("cnc_toolpath.select_coplanar", text="Select Coplanar")
            row_sel.operator("cnc_toolpath.select_sidewalls", text="Select Sidewalls")
            row_sel2 = box_act.row(align=True)
            row_sel2.operator("cnc_toolpath.select_fillets", text="Select Fillets")
            row_sel2.operator("cnc_toolpath.select_chamfers", text="Select Chamfers")

            box_act.separator(factor=0.3)
            box_act.operator("cnc_toolpath.restore_base", text="Restore Base Material", icon="LOOP_BACK")
        else:
            row_u = box_act.row(align=True)
            row_u.scale_y = 1.15
            row_u.operator("cnc_toolpath.update_selected", text="Update Selected", icon="FILE_REFRESH")
            row_u.operator("cnc_toolpath.update_all", text="Update All", icon="RECOVER_LAST")
            box_act.operator("cnc_toolpath.resync_base", text="Resync Base Material", icon="MATERIAL_DATA")

        # ------------------------------------------------------------------
        # 2. Compact Machining Preset Toolbar (+ Save / - Delete)
        # ------------------------------------------------------------------
        box_pre = layout.box()
        box_pre.label(text="Machining Preset", icon="PRESET")
        row_p = box_pre.row(align=True)
        row_p.prop(sp, "machining_preset", text="")
        row_p.operator("cnc_toolpath.apply_preset", text="Apply", icon="CHECKMARK")
        row_p.operator("cnc_toolpath.save_preset", text="", icon="ADD")
        row_p.operator("cnc_toolpath.delete_preset", text="", icon="REMOVE")

        # ------------------------------------------------------------------
        # 3. 4-Surface Tabbed Parameter Inspector
        # ------------------------------------------------------------------
        if obj is None or obj.type != "MESH":
            box_msg = layout.box()
            box_msg.label(text="Select a mesh object to inspect or edit CNC parameters", icon="INFO")
            return

        has_p, has_s, has_f, has_c = _surface_flags(obj)

        header = layout.row(align=True)
        header.label(text=f"{tr('Active Object')}: {obj.name}", icon="MESH_DATA")

        tabs = layout.row(align=True)
        tabs.scale_y = 1.15
        tabs.prop(sp, "active_ui_tab", expand=True)

        tab = sp.active_ui_tab
        if tab == "POCKET":
            self._draw_pocket_tab(layout, scene, obj, has_p)
        elif tab == "SIDEWALL":
            self._draw_sidewall_tab(layout, obj, has_s)
        elif tab == "FILLET":
            self._draw_fillet_tab(layout, obj, has_f)
        elif tab == "CHAMFER":
            self._draw_chamfer_tab(layout, obj, has_c)


class CNC_PT_object_status(bpy.types.Panel):
    bl_idname = "CNC_PT_object_status"
    bl_label = "Object Status"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = PANEL_CATEGORY
    bl_parent_id = "CNC_PT_main_panel"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        active_obj = context.active_object

        cnc_objs = [
            o for o in scene.objects
            if o.type == "MESH" and (
                get_pocket_material_indices(o)
                or get_sidewall_material_indices(o)
                or get_fillet_material_indices(o)
                or get_chamfer_material_indices(o)
            )
        ]

        if not cnc_objs:
            layout.label(text="No CNC toolpath objects in scene", icon="INFO")
            return

        col = layout.column(align=True)
        for o in cnc_objs:
            op_i = o.cnc_toolpath
            box_o = col.box()
            row_top = box_o.row(align=True)
            btn = row_top.operator(
                "cnc_toolpath.select_object",
                text=o.name,
                icon="MESH_DATA",
                depress=(o == active_obj),
            )
            btn.object_name = o.name

            tags = []
            if op_i.pocket_face_count > 0:
                tags.append(f"{tr('Pocket')}:{op_i.pocket_face_count}")
            if op_i.sidewall_face_count > 0:
                tags.append(f"{tr('Sidewall')}:{op_i.sidewall_face_count}")
            if op_i.fillet_face_count > 0:
                tags.append(f"{tr('Fillet')}:{op_i.fillet_face_count}")
            if op_i.chamfer_face_count > 0:
                tags.append(f"{tr('Chamfer')}:{op_i.chamfer_face_count}")
            box_o.label(text="  |  ".join(tags) if tags else tr("Needs Update"))


class CNC_PT_system_settings(bpy.types.Panel):
    bl_idname = "CNC_PT_system_settings"
    bl_label = "System & Cache"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = PANEL_CATEGORY
    bl_parent_id = "CNC_PT_main_panel"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        sp = context.scene.cnc_toolpath
        layout.operator("cnc_toolpath.init_system", text="Initialize / Upgrade System", icon="TOOL_SETTINGS")
        layout.separator(factor=0.3)
        layout.label(text="Distance Field Cache Folder", icon="FILE_FOLDER")
        layout.prop(sp, "cache_dir", text="")
        layout.label(text=f"{tr('Addon Version')} {ADDON_VERSION}")


CLASSES = (
    CNC_PT_main_panel,
    CNC_PT_object_status,
    CNC_PT_system_settings,
)
