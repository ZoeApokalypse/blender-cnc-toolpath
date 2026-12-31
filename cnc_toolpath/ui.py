# SPDX-License-Identifier: GPL-3.0-or-later
"""Clean, 5-surface per-object, multi-language (EN/ZH/JA) 3D Viewport N-Panel UI for CNC Toolpath v2.3."""

import bpy

from .constants import (
    ADDON_VERSION,
    CHAMFER_MODE_MULTI,
    CONTOUR_METHOD_CAM_RADIUS,
    CONTOUR_METHOD_CLASSIC,
    CUTTING_ORDER_INSIDE_OUT,
    DECORATIVE_MODE_CIRCULAR_CD,
    DECORATIVE_MODE_CLOUS_DE_PARIS,
    DECORATIVE_MODE_FAN_SCALLOP,
    DECORATIVE_MODE_GENEVA,
    DECORATIVE_MODE_PERLAGE,
    DECORATIVE_MODE_WAVE_GUILLOCHE,
    FILLET_MODE_BALL_NOSE,
    GROUP_OVERRIDE_INHERIT,
    PANEL_CATEGORY,
    PANEL_LABEL,
    POCKET_MODE_CONTOUR,
    POCKET_MODE_FACE_MILL,
    POCKET_MODE_PARALLEL,
    POCKET_MODE_SPIRAL,
    POCKET_MODE_TROCHOIDAL,
)
from .geometry_chamfer import get_chamfer_material_indices
from .geometry_decorative import get_decorative_material_indices
from .geometry_fillet import get_fillet_material_indices
from .geometry_pocket import (
    get_flat_material_indices,
    get_pocket_material_indices,
    resolve_face_group_effective,
)
from .geometry_sidewall import get_sidewall_material_indices
from .translations import tr


def _format_group_override_badge(op, item, is_flat):
    has_override = (
        item.contour_method != GROUP_OVERRIDE_INHERIT
        or item.use_custom_corner_radius
        or item.cutting_order != GROUP_OVERRIDE_INHERIT
        or item.use_custom_outer_passes
    )
    if not has_override:
        return tr("Follow Object"), "MESH_GRID"

    eff_cm, eff_cr, eff_co, _eff_ofp = resolve_face_group_effective(op, item, is_flat=is_flat)
    parts = []
    if item.contour_method != GROUP_OVERRIDE_INHERIT or item.use_custom_corner_radius:
        if eff_cm == CONTOUR_METHOD_CAM_RADIUS:
            parts.append(f"CAM R{eff_cr:.2g}")
        else:
            parts.append(tr("Classic DF Tag"))
    if item.cutting_order != GROUP_OVERRIDE_INHERIT or item.use_custom_outer_passes:
        parts.append(tr("In-Out Tag") if eff_co == CUTTING_ORDER_INSIDE_OUT else tr("Out-In Tag"))
    return " · ".join(parts) if parts else tr("Follow Object"), "PINNED"


class CNC_UL_face_group_list(bpy.types.UIList):
    """Compact linked-flat face group list showing face count and live CAM override badges."""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        is_flat = (item.kind == "FLAT")
        badge_txt, badge_icon = _format_group_override_badge(data, item, is_flat)
        if self.layout_type in {"DEFAULT", "COMPACT"}:
            row = layout.row(align=True)
            row.prop(item, "name", text="", emboss=False, icon=badge_icon)
            sub_cnt = row.row(align=True)
            sub_cnt.alignment = "RIGHT"
            sub_cnt.label(text=f"{item.face_count}{tr('Faces')} | {badge_txt}")
        elif self.layout_type == "GRID":
            layout.alignment = "CENTER"
            layout.label(text=item.name, icon=badge_icon)


def _surface_flags(obj):
    if obj is None or obj.type != "MESH":
        return False, False, False, False, False, False
    op = obj.cnc_toolpath
    has_p = bool(get_pocket_material_indices(obj)) and (op.pocket_face_count > 0 or op.pocket_df_valid)
    has_fl = bool(get_flat_material_indices(obj)) and (op.flat_face_count > 0 or op.flat_df_valid)
    has_dec = bool(get_decorative_material_indices(obj)) and (op.decorative_face_count > 0 or op.decorative_uv_valid)
    has_s = bool(get_sidewall_material_indices(obj)) and (op.sidewall_face_count > 0 or op.sidewall_uv_valid)
    has_f = bool(get_fillet_material_indices(obj)) and (op.fillet_face_count > 0 or op.fillet_uv_valid)
    has_c = bool(get_chamfer_material_indices(obj)) and (op.chamfer_face_count > 0 or op.chamfer_uv_valid)
    return has_p, has_fl, has_dec, has_s, has_f, has_c


class CNC_PT_main_panel(bpy.types.Panel):
    bl_idname = "CNC_PT_main_panel"
    bl_label = PANEL_LABEL
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = PANEL_CATEGORY

    def _draw_planar_tab(self, layout, obj, has_assigned, is_flat=False):
        """Shared UI drawer for Pocket (`凹腔`) and Flat (`平面`) — 100% per-object parameters."""
        op = obj.cnc_toolpath

        if is_flat:
            fc = op.flat_face_count
            gc = op.flat_group_count
            df_valid = op.flat_df_valid
            kind_str = "FLAT"
            groups_coll = op.flat_groups
            groups_prop = "flat_groups"
            active_idx_prop = "active_flat_group_index"
            mode_prop = "flat_mode"
            cm_prop = "flat_contour_method"
            cr_prop = "flat_corner_radius_mm"
            co_prop = "flat_cutting_order"
            ofp_prop = "flat_outer_finish_passes"
            angle_prop = "flat_parallel_angle"
            sx_prop = "flat_spiral_offset_x"
            sy_prop = "flat_spiral_offset_y"
            diam_prop = "flat_cutter_diameter_mm"
            fp_prop = "flat_feed_pitch_mm"
            tr_prop = "flat_trailing_crosshatch"
            step_prop = "flat_stepover_mm"
            sc_prop = "flat_scallop_height_um"
            bl_prop = "flat_cutter_bluntness"
            cs_prop = "flat_corner_smooth_mm"
            fa_prop = "flat_feed_arc_strength"
            fz_prop = "flat_feed_per_tooth_mm"
            re_prop = "flat_realism"
            jm_prop = "flat_junction_mark_strength"
            ns_prop = "flat_normal_strength"
            an_prop = "flat_anisotropy"
            rg_prop = "flat_roughness_gain"
            rgw_prop = "flat_roughness_gain_weight"
            res_prop = "flat_group_resolution"
        else:
            fc = op.pocket_face_count
            gc = op.pocket_group_count
            df_valid = op.pocket_df_valid
            kind_str = "POCKET"
            groups_coll = op.pocket_groups
            groups_prop = "pocket_groups"
            active_idx_prop = "active_pocket_group_index"
            mode_prop = "pocket_mode"
            cm_prop = "contour_method"
            cr_prop = "corner_radius_mm"
            co_prop = "cutting_order"
            ofp_prop = "outer_finish_passes"
            angle_prop = "parallel_angle"
            sx_prop = "spiral_offset_x"
            sy_prop = "spiral_offset_y"
            diam_prop = "cutter_diameter_mm"
            fp_prop = "feed_pitch_mm"
            tr_prop = "trailing_crosshatch"
            step_prop = "stepover_mm"
            sc_prop = "scallop_height_um"
            bl_prop = "cutter_bluntness"
            cs_prop = "corner_smooth_mm"
            fa_prop = "feed_arc_strength"
            fz_prop = "feed_per_tooth_mm"
            re_prop = "realism"
            jm_prop = "junction_mark_strength"
            ns_prop = "normal_strength"
            an_prop = "pocket_anisotropy"
            rg_prop = "roughness_gain"
            rgw_prop = "roughness_gain_weight"
            res_prop = "group_resolution"

        cur_mode = getattr(op, mode_prop)
        cur_cm = getattr(op, cm_prop)
        cur_co = getattr(op, co_prop)

        if has_assigned:
            if df_valid:
                status_txt = f"{tr('Ready')} · {fc} {tr('Faces')} / {gc} {tr('Groups')}"
                layout.label(text=status_txt, icon="CHECKMARK")
            else:
                row_st = layout.row(align=True)
                row_st.alert = True
                row_st.label(text=f"{tr('Needs Update')} · {fc} {tr('Faces')} / {gc} {tr('Groups')}", icon="ERROR")
                row_st.operator("cnc_toolpath.update_selected", text="", icon="FILE_REFRESH")
        else:
            layout.label(text="Not assigned on active object yet (assign in Edit Mode)", icon="INFO")

        # 1. Strategy
        b_strat = layout.box()
        b_strat.label(text="Toolpath Strategy", icon="CURVE_PATH")
        b_strat.prop(op, mode_prop, text="")
        if cur_mode == POCKET_MODE_CONTOUR:
            b_strat.prop(op, cm_prop, text="")
            if cur_cm == CONTOUR_METHOD_CAM_RADIUS:
                row_r = b_strat.row(align=True)
                row_r.prop(op, cr_prop)
                sub_ref = row_r.row(align=True)
                sub_ref.alert = has_assigned and not df_valid
                sub_ref.operator("cnc_toolpath.update_selected", text="", icon="FILE_REFRESH")
            row_ord = b_strat.row(align=True)
            row_ord.prop(op, co_prop, expand=True)
            if cur_co == CUTTING_ORDER_INSIDE_OUT:
                b_strat.prop(op, ofp_prop)
        elif cur_mode == POCKET_MODE_PARALLEL:
            b_strat.prop(op, angle_prop)
            row_ord = b_strat.row(align=True)
            row_ord.prop(op, co_prop, expand=True)
        elif cur_mode == POCKET_MODE_SPIRAL:
            col = b_strat.column(align=True)
            col.prop(op, sx_prop)
            col.prop(op, sy_prop)
            row_ord = b_strat.row(align=True)
            row_ord.prop(op, co_prop, expand=True)
            b_strat.label(text="Auto Center + Offset · Counter-Clockwise", icon="INFO")
        elif cur_mode == POCKET_MODE_FACE_MILL:
            col = b_strat.column(align=True)
            col.prop(op, angle_prop)
            col.prop(op, diam_prop)
            col.prop(op, fp_prop)
            col.prop(op, tr_prop)
        elif cur_mode == POCKET_MODE_TROCHOIDAL:
            col = b_strat.column(align=True)
            col.prop(op, angle_prop)
            col.prop(op, diam_prop)

        # 1B. Per-Linked-Flat Face Group Overrides (independent DF algorithm, corner radius & cutting order!)
        if len(groups_coll) > 0 and cur_mode in (POCKET_MODE_CONTOUR, POCKET_MODE_PARALLEL, POCKET_MODE_SPIRAL):
            b_grp = layout.box()
            row_gh = b_grp.row(align=True)
            row_gh.label(text=f"{tr('Face Groups (Linked Flat)')} ({len(groups_coll)})", icon="OUTLINER_DATA_MESH")
            if obj.mode == "EDIT":
                op_pick = row_gh.operator("cnc_toolpath.pick_face_group", text="", icon="EYEDROPPER")
                op_pick.kind = kind_str

            b_grp.template_list(
                "CNC_UL_face_group_list",
                kind_str,
                op,
                groups_prop,
                op,
                active_idx_prop,
                rows=3,
                maxrows=5,
            )

            active_g_idx = getattr(op, active_idx_prop)
            if 0 <= active_g_idx < len(groups_coll):
                g_item = groups_coll[active_g_idx]
                eff_cm, _eff_cr, eff_co, _eff_ofp = resolve_face_group_effective(op, g_item, is_flat=is_flat)

                row_ga = b_grp.row(align=True)
                op_sel = row_ga.operator("cnc_toolpath.select_face_group", text="Select Face Group", icon="RESTRICT_SELECT_OFF")
                op_sel.kind = kind_str
                op_sel.group_index = active_g_idx
                if obj.mode == "EDIT":
                    op_pk = row_ga.operator("cnc_toolpath.pick_face_group", text="Pick Selected Face", icon="EYEDROPPER")
                    op_pk.kind = kind_str
                op_rst = row_ga.operator("cnc_toolpath.reset_face_group", text="", icon="LOOP_BACK")
                op_rst.kind = kind_str
                op_rst.group_index = active_g_idx

                col_go = b_grp.column(align=True)
                if cur_mode == POCKET_MODE_CONTOUR:
                    col_go.prop(g_item, "contour_method")
                    if eff_cm == CONTOUR_METHOD_CAM_RADIUS:
                        row_gr = col_go.row(align=True)
                        if g_item.contour_method == GROUP_OVERRIDE_INHERIT:
                            row_gr.prop(g_item, "use_custom_corner_radius", text="")
                            sub_rad = row_gr.row(align=True)
                            sub_rad.enabled = g_item.use_custom_corner_radius
                            sub_rad.prop(g_item, "corner_radius_mm")
                        else:
                            row_gr.prop(g_item, "corner_radius_mm")
                        sub_gref = row_gr.row(align=True)
                        sub_gref.alert = has_assigned and not df_valid
                        sub_gref.operator("cnc_toolpath.update_selected", text="", icon="FILE_REFRESH")

                col_go.prop(g_item, "cutting_order")
                if cur_mode == POCKET_MODE_CONTOUR and eff_co == CUTTING_ORDER_INSIDE_OUT:
                    if g_item.cutting_order == GROUP_OVERRIDE_INHERIT:
                        row_gof = col_go.row(align=True)
                        row_gof.prop(g_item, "use_custom_outer_passes", text="")
                        sub_of = row_gof.row(align=True)
                        sub_of.enabled = g_item.use_custom_outer_passes
                        sub_of.prop(g_item, "outer_finish_passes")
                    else:
                        col_go.prop(g_item, "outer_finish_passes")

        # 2. Primary Profile
        b_prof = layout.box()
        b_prof.label(text="Primary Profile", icon="MOD_WAVE")
        col = b_prof.column(align=True)
        col.prop(op, step_prop)
        col.prop(op, sc_prop)
        col.prop(op, bl_prop)
        if cur_mode == POCKET_MODE_CONTOUR and cur_cm == CONTOUR_METHOD_CLASSIC:
            row_cs = col.row(align=True)
            row_cs.prop(op, cs_prop)
            sub_csref = row_cs.row(align=True)
            sub_csref.alert = has_assigned and not df_valid
            sub_csref.operator("cnc_toolpath.update_selected", text="", icon="FILE_REFRESH")

        # 3. Bottom Feed Arcs & Micro Detail
        b_feed = layout.box()
        b_feed.label(text="Feed Arcs & Micro Detail", icon="FORCE_VORTEX")
        col = b_feed.column(align=True)
        col.prop(op, fa_prop)
        col.prop(op, fz_prop)
        col.prop(op, re_prop)
        if cur_mode == POCKET_MODE_CONTOUR:
            col.prop(op, jm_prop)

        # 4. Shading & Bake Quality
        b_opt = layout.box()
        b_opt.label(text="Shading & Bake Quality", icon="SHADING_RENDERED")
        col = b_opt.column(align=True)
        col.prop(op, ns_prop)
        col.prop(op, an_prop)
        col.separator(factor=0.35)
        col.prop(op, rg_prop)
        col.prop(op, rgw_prop)
        col.separator(factor=0.4)
        col.prop(op, res_prop)

    def _draw_decorative_tab(self, layout, obj, has_dec):
        """Dedicated UI drawer for Decorative Finish (`装饰面` / `_装饰`) — 6 horological & CNC art patterns."""
        op = obj.cnc_toolpath
        dm = op.decorative_mode

        if has_dec and op.decorative_uv_valid:
            status_txt = f"{tr('Ready')} · {op.decorative_face_count} {tr('Faces')} / {op.decorative_group_count} {tr('Groups')}"
            layout.label(text=status_txt, icon="CHECKMARK")
        elif has_dec:
            layout.label(text="Needs Update", icon="ERROR")
        else:
            layout.label(text="Not assigned on active object yet (assign in Edit Mode)", icon="INFO")

        # 1. Decorative Pattern & Layout
        b_st = layout.box()
        b_st.label(text="Decorative Pattern", icon="FORCE_VORTEX")
        b_st.prop(op, "decorative_mode", text="")
        if dm in (DECORATIVE_MODE_PERLAGE, DECORATIVE_MODE_GENEVA, DECORATIVE_MODE_WAVE_GUILLOCHE):
            b_st.prop(op, "decorative_circular")
        col_o = b_st.column(align=True)
        col_o.prop(op, "decorative_angle")
        if dm == DECORATIVE_MODE_CIRCULAR_CD or (
            op.decorative_circular and dm in (DECORATIVE_MODE_PERLAGE, DECORATIVE_MODE_GENEVA, DECORATIVE_MODE_WAVE_GUILLOCHE)
        ):
            col_o.prop(op, "decorative_offset_x")
            col_o.prop(op, "decorative_offset_y")

        # 2. Motif Geometry (context-aware labels per pattern!)
        b_geo = layout.box()
        b_geo.label(text="Motif Geometry", icon="MOD_WAVE")
        col_g = b_geo.column(align=True)
        if dm == DECORATIVE_MODE_PERLAGE:
            col_g.prop(op, "decorative_pattern_size_mm", text="Scale Diameter (mm)")
            col_g.prop(op, "decorative_overlap", text="Scale Overlap")
        elif dm == DECORATIVE_MODE_FAN_SCALLOP:
            col_g.prop(op, "decorative_pattern_size_mm", text="Fan Diameter (mm)")
            col_g.prop(op, "decorative_overlap", text="Scale Overlap")
        elif dm == DECORATIVE_MODE_GENEVA:
            col_g.prop(op, "decorative_pattern_size_mm", text="Stripe Width (mm)")
            col_g.prop(op, "decorative_overlap", text="Arc Curvature")
        elif dm == DECORATIVE_MODE_CIRCULAR_CD:
            col_g.prop(op, "decorative_swirl_angle")
        elif dm == DECORATIVE_MODE_WAVE_GUILLOCHE:
            col_g.prop(op, "decorative_pattern_size_mm", text="Wave Period (mm)")
            col_g.prop(op, "decorative_overlap", text="Wave Amplitude")
            col_g.prop(op, "decorative_phase_shift")
        elif dm == DECORATIVE_MODE_CLOUS_DE_PARIS:
            col_g.prop(op, "decorative_pattern_size_mm", text="Hobnail Pitch (mm)")

        # 3. Micro-Grooves & Shading
        b_sh = layout.box()
        b_sh.label(text="Micro-Grooves & Sheen", icon="SHADING_RENDERED")
        col_s = b_sh.column(align=True)
        if dm != DECORATIVE_MODE_CLOUS_DE_PARIS:
            col_s.prop(op, "decorative_groove_pitch_mm")
        col_s.prop(op, "decorative_relief_um")
        col_s.separator(factor=0.4)
        col_s.prop(op, "decorative_normal_strength")
        col_s.prop(op, "decorative_anisotropy")
        col_s.prop(op, "decorative_contrast")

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
        col.separator(factor=0.35)
        col.prop(op, "sidewall_roughness_gain")
        col.prop(op, "sidewall_roughness_gain_weight")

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
        col.separator(factor=0.35)
        col.prop(op, "fillet_roughness_gain")
        col.prop(op, "fillet_roughness_gain_weight")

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
        col.separator(factor=0.35)
        col.prop(op, "chamfer_roughness_gain")
        col.prop(op, "chamfer_roughness_gain_weight")

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = False
        scene = context.scene
        sp = scene.cnc_toolpath
        obj = context.active_object

        # ------------------------------------------------------------------
        # 1. Context-Aware Quick Action Bar (2x3 symmetric 6-surface grid)
        # ------------------------------------------------------------------
        box_act = layout.box()
        if context.mode == "EDIT_MESH":
            box_act.label(text="Edit Mode — Assign Faces", icon="EDITMODE_HLT")
            row_a1 = box_act.row(align=True)
            row_a1.scale_y = 1.1
            row_a1.operator("cnc_toolpath.assign_pocket", text="Pocket", icon="MESH_GRID")
            row_a1.operator("cnc_toolpath.assign_flat", text="Flat Face", icon="MESH_PLANE")
            row_a1.operator("cnc_toolpath.assign_decorative", text="Decorative Finish", icon="FORCE_VORTEX")

            row_a2 = box_act.row(align=True)
            row_a2.scale_y = 1.05
            row_a2.operator("cnc_toolpath.assign_sidewall", text="Sidewall", icon="MOD_ARRAY")
            row_a2.operator("cnc_toolpath.assign_fillet", text="Fillet", icon="SPHERECURVE")
            row_a2.operator("cnc_toolpath.assign_chamfer", text="Chamfer", icon="MOD_BEVEL")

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
        # 3. 5-Surface Per-Object Parameter Inspector (2 clean tab rows)
        # ------------------------------------------------------------------
        if obj is None or obj.type != "MESH":
            box_msg = layout.box()
            box_msg.label(text="Select a mesh object to inspect or edit CNC parameters", icon="INFO")
            return

        has_p, has_fl, has_dec, has_s, has_f, has_c = _surface_flags(obj)

        header = layout.row(align=True)
        header.label(text=f"{tr('Active Object')}: {obj.name}", icon="MESH_DATA")

        col_tabs = layout.column(align=True)
        r_t1 = col_tabs.row(align=True)
        r_t1.scale_y = 1.12
        r_t1.prop_enum(sp, "active_ui_tab", "POCKET")
        r_t1.prop_enum(sp, "active_ui_tab", "FLAT")
        r_t1.prop_enum(sp, "active_ui_tab", "DECORATIVE")

        r_t2 = col_tabs.row(align=True)
        r_t2.scale_y = 1.08
        r_t2.prop_enum(sp, "active_ui_tab", "SIDEWALL")
        r_t2.prop_enum(sp, "active_ui_tab", "FILLET")
        r_t2.prop_enum(sp, "active_ui_tab", "CHAMFER")

        tab = sp.active_ui_tab
        if tab == "POCKET":
            self._draw_planar_tab(layout, obj, has_p, is_flat=False)
        elif tab == "FLAT":
            self._draw_planar_tab(layout, obj, has_fl, is_flat=True)
        elif tab == "DECORATIVE":
            self._draw_decorative_tab(layout, obj, has_dec)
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
                or get_flat_material_indices(o)
                or get_decorative_material_indices(o)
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
            if op_i.flat_face_count > 0:
                tags.append(f"{tr('Flat Face')}:{op_i.flat_face_count}")
            if op_i.decorative_face_count > 0:
                tags.append(f"{tr('Decorative Finish')}:{op_i.decorative_face_count}")
            if op_i.sidewall_face_count > 0:
                tags.append(f"{tr('Sidewall')}:{op_i.sidewall_face_count}")
            if op_i.fillet_face_count > 0:
                tags.append(f"{tr('Fillet')}:{op_i.fillet_face_count}")
            if op_i.chamfer_face_count > 0:
                tags.append(f"{tr('Chamfer')}:{op_i.chamfer_face_count}")
            box_o.label(text=" | ".join(tags) if tags else tr("Needs Update"))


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
    CNC_UL_face_group_list,
    CNC_PT_main_panel,
    CNC_PT_object_status,
    CNC_PT_system_settings,
)
