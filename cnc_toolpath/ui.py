# SPDX-License-Identifier: GPL-3.0-or-later
"""3D Viewport N-Panel UI for CNC Toolpath Generator (v2.0)."""

import bpy

from .constants import (
    ADDON_VERSION,
    PANEL_CATEGORY,
    PANEL_LABEL,
    POCKET_MODE_FACE_MILL,
    POCKET_MODE_PARALLEL,
    POCKET_MODE_SPIRAL,
    POCKET_MODE_TROCHOIDAL,
)
from .geometry_pocket import get_pocket_material_indices
from .geometry_sidewall import get_sidewall_material_indices


class CNC_PT_main_panel(bpy.types.Panel):
    bl_idname = "CNC_PT_main_panel"
    bl_label = PANEL_LABEL
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = PANEL_CATEGORY

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        sp = scene.cnc_toolpath
        obj = context.active_object

        # ------------------------------------------------------------------
        # Section 1: 基础材质 + CNC 刀路
        # ------------------------------------------------------------------
        box_top = layout.box()
        box_top.label(text="基础材质 + CNC 刀路", icon="MATERIAL")
        box_top.operator("cnc_toolpath.init_system", text="初始化刀路系统", icon="TOOL_SETTINGS")

        if context.mode == "EDIT_MESH":
            col = box_top.column(align=True)
            col.operator("cnc_toolpath.assign_pocket", text="将所选面制作成凹腔刀路", icon="MESH_GRID")
            col.operator("cnc_toolpath.assign_sidewall", text="将所选面制作成侧壁竖纹", icon="MOD_ARRAY")
            col.operator("cnc_toolpath.restore_base", text="将所选面恢复为基础材质", icon="LOOP_BACK")
            row_sel = box_top.row(align=True)
            row_sel.operator("cnc_toolpath.select_coplanar", text="选共面凹腔", icon="FACESEL")
            row_sel.operator("cnc_toolpath.select_sidewalls", text="选垂直侧壁", icon="NORMALS_FACE")
        else:
            row = box_top.row(align=True)
            row.operator("cnc_toolpath.update_selected", text="生成 / 更新所选距离场", icon="FILE_REFRESH")
            row.operator("cnc_toolpath.update_all", text="更新全部距离场", icon="RECOVER_LAST")
            box_top.operator("cnc_toolpath.resync_base", text="从基础材质重新同步", icon="MATERIAL_DATA")

        # ------------------------------------------------------------------
        # Section 2: 加工工艺预设 (Quick Industrial Milling Presets)
        # ------------------------------------------------------------------
        box_pre = layout.box()
        row_pre = box_pre.row(align=True)
        row_pre.prop(sp, "machining_preset", text="")
        row_pre.operator("cnc_toolpath.apply_preset", text="应用", icon="PRESET")

        # ------------------------------------------------------------------
        # Section 3: 当前物体刀路
        # ------------------------------------------------------------------
        box_obj = layout.box()
        box_obj.label(text="当前物体刀路", icon="OBJECT_DATAMODE")

        has_pocket = False
        has_sidewall = False
        if obj is not None and obj.type == "MESH":
            op = obj.cnc_toolpath
            has_pocket = bool(get_pocket_material_indices(obj)) and (
                op.pocket_face_count > 0 or op.pocket_df_valid or context.mode == "EDIT_MESH"
            )
            has_sidewall = bool(get_sidewall_material_indices(obj)) and (
                op.sidewall_face_count > 0 or op.sidewall_uv_valid or context.mode == "EDIT_MESH"
            )

        if obj is None or obj.type != "MESH" or not (has_pocket or has_sidewall):
            box_obj.label(text="请选择包含刀路面的网格物体", icon="INFO")
        else:
            op = obj.cnc_toolpath
            box_obj.label(text=obj.name)

            if has_pocket:
                row = box_obj.row()
                row.prop(op, "pocket_mode", text="凹腔模式")

                if op.pocket_mode == POCKET_MODE_PARALLEL:
                    box_obj.prop(op, "parallel_angle")
                elif op.pocket_mode == POCKET_MODE_SPIRAL:
                    col = box_obj.column(align=True)
                    col.prop(op, "spiral_offset_x")
                    col.prop(op, "spiral_offset_y")
                    box_obj.label(text="自动中心 + 偏移 · 固定逆时针", icon="INFO")
                elif op.pocket_mode == POCKET_MODE_FACE_MILL:
                    col = box_obj.column(align=True)
                    col.prop(op, "parallel_angle")
                    col.prop(op, "cutter_diameter_mm")
                    col.prop(op, "feed_pitch_mm")
                    col.prop(op, "trailing_crosshatch")
                elif op.pocket_mode == POCKET_MODE_TROCHOIDAL:
                    col = box_obj.column(align=True)
                    col.prop(op, "parallel_angle")
                    col.prop(op, "cutter_diameter_mm")

            if has_sidewall:
                row = box_obj.row()
                icon = "TRIA_DOWN" if op.show_sidewall_advanced else "TRIA_RIGHT"
                row.prop(
                    op,
                    "show_sidewall_advanced",
                    text="侧壁竖纹高级设置",
                    icon=icon,
                    emboss=False,
                )
                if op.show_sidewall_advanced:
                    col = box_obj.column(align=True)
                    col.prop(op, "sidewall_axis", text="侧壁刀轴")
                    col.separator(factor=0.5)
                    col.prop(op, "macro_band_width_mm")
                    col.prop(op, "facet_deflection_deg")
                    col.prop(op, "fine_flute_spacing_mm")
                    col.prop(op, "fine_flute_height_um")
                    col.prop(op, "sidewall_strength")
                    col.prop(op, "sidewall_reflect_boost")
                    col.separator(factor=0.5)
                    col.prop(op, "stepdown_mm")
                    col.prop(op, "stepdown_strength")
                    col.prop(op, "flute_helix_deg")

                    if op.sidewall_uv_valid and op.sidewall_face_count > 0:
                        box_obj.label(
                            text=f"竖纹坐标正常 · {op.sidewall_face_count} 面 · {op.sidewall_group_count} 组",
                            icon="CHECKMARK",
                        )
                    else:
                        box_obj.label(text="需更新竖纹坐标（请点击更新）", icon="ERROR")

        # ------------------------------------------------------------------
        # Section 4: 全局凹腔刀路参数
        # ------------------------------------------------------------------
        box_global = layout.box()
        box_global.label(text="全局凹腔刀路参数", icon="SHADING_TEXTURE")
        box_global.prop(sp, "group_resolution")
        col_g = box_global.column(align=True)
        col_g.prop(sp, "stepover_mm")
        col_g.prop(sp, "scallop_height_um")
        col_g.prop(sp, "normal_strength")
        col_g.prop(sp, "cutter_bluntness")
        col_g.prop(sp, "realism")
        col_g.separator(factor=0.5)
        col_g.prop(sp, "pocket_anisotropy")
        col_g.prop(sp, "feed_arc_strength")
        col_g.prop(sp, "feed_per_tooth_mm")
        col_g.prop(sp, "junction_mark_strength")
        col_g.prop(sp, "corner_smooth_mm")

        # ------------------------------------------------------------------
        # Section 5: 物体刀路状态 (Collapsible)
        # ------------------------------------------------------------------
        box_status = layout.box()
        row_st = box_status.row()
        st_icon = "TRIA_DOWN" if sp.show_object_status else "TRIA_RIGHT"
        row_st.prop(sp, "show_object_status", text="物体刀路状态", icon=st_icon, emboss=False)

        if sp.show_object_status:
            cnc_objs = [
                o for o in scene.objects
                if o.type == "MESH" and (get_pocket_material_indices(o) or get_sidewall_material_indices(o))
            ]
            if not cnc_objs:
                box_status.label(text="场景中暂无 CNC 刀路物体", icon="INFO")
            else:
                col_s = box_status.column(align=True)
                for o in cnc_objs:
                    op_i = o.cnc_toolpath
                    row_i = col_s.row(align=True)
                    btn = row_i.operator(
                        "cnc_toolpath.select_object",
                        text=o.name,
                        icon="MESH_DATA",
                        depress=(o == obj),
                    )
                    btn.object_name = o.name
                    parts = []
                    if op_i.pocket_face_count > 0:
                        parts.append(f"凹腔:{op_i.pocket_face_count}面/{op_i.pocket_group_count}组")
                    if op_i.sidewall_face_count > 0:
                        parts.append(f"竖纹:{op_i.sidewall_face_count}面/{op_i.sidewall_group_count}组")
                    row_i.label(text="  ".join(parts) if parts else "待更新")

        # ------------------------------------------------------------------
        # Section 6: 缓存路径与版本信息
        # ------------------------------------------------------------------
        col_foot = layout.column(align=True)
        col_foot.prop(sp, "cache_dir", text="")
        col_foot.label(text=f"插件版本 {ADDON_VERSION}")


CLASSES = (CNC_PT_main_panel,)
