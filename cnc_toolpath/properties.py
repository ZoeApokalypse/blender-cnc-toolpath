# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene and Object PropertyGroups for CNC Toolpath Generator (v2.0)."""

import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)

from .constants import (
    DEFAULT_CORNER_SMOOTH_MM,
    DEFAULT_CUTTER_BLUNTNESS,
    DEFAULT_CUTTER_DIAMETER_MM,
    DEFAULT_FACET_DEFLECTION_DEG,
    DEFAULT_FEED_ARC_STRENGTH,
    DEFAULT_FEED_PER_TOOTH_MM,
    DEFAULT_FEED_PITCH_MM,
    DEFAULT_FINE_FLUTE_HEIGHT_UM,
    DEFAULT_FINE_FLUTE_SPACING_MM,
    DEFAULT_FLUTE_HELIX_DEG,
    DEFAULT_GROUP_RESOLUTION,
    DEFAULT_JUNCTION_MARK_STRENGTH,
    DEFAULT_MACRO_BAND_WIDTH_MM,
    DEFAULT_NORMAL_STRENGTH,
    DEFAULT_POCKET_ANISOTROPY,
    DEFAULT_REALISM,
    DEFAULT_SCALLOP_HEIGHT_UM,
    DEFAULT_SIDEWALL_AXIS,
    DEFAULT_SIDEWALL_REFLECT_BOOST,
    DEFAULT_SIDEWALL_STRENGTH,
    DEFAULT_STEPDOWN_MM,
    DEFAULT_STEPDOWN_STRENGTH,
    DEFAULT_STEPOVER_MM,
    DEFAULT_TRAILING_CROSSHATCH,
    POCKET_MODE_CONTOUR,
    POCKET_MODE_FACE_MILL,
    POCKET_MODE_PARALLEL,
    POCKET_MODE_SPIRAL,
    POCKET_MODE_TROCHOIDAL,
)
from .geometry_sidewall import build_object_sidewall_uvs
from .shaders import (
    push_object_pocket_params,
    push_object_sidewall_params,
    push_scene_pocket_params,
)


def _on_scene_pocket_update(self, context):
    scene = context.scene if context else getattr(self, "id_data", None)
    if scene is not None:
        push_scene_pocket_params(scene)


def _on_object_pocket_update(self, context):
    obj = getattr(self, "id_data", None)
    scene = context.scene if context else None
    if obj is not None:
        push_object_pocket_params(obj, scene)


def _on_object_sidewall_param_update(self, context):
    obj = getattr(self, "id_data", None)
    if obj is not None:
        push_object_sidewall_params(obj)


def _on_object_sidewall_axis_update(self, context):
    obj = getattr(self, "id_data", None)
    if obj is None or obj.type != "MESH":
        return
    if obj.mode == "OBJECT":
        build_object_sidewall_uvs(obj)
        push_object_sidewall_params(obj)
    else:
        obj.cnc_toolpath.sidewall_uv_valid = False


class CNCToolpathSceneSettings(bpy.types.PropertyGroup):
    machining_preset: EnumProperty(
        name="加工工艺预设",
        description="基于真实 CNC 铣削工艺（立铣精加工/镜面高速铣/面铣飞刀/摆线开粗/球刀等高）的一键参数预设",
        items=[
            ("FINISH_ENDMILL", "精密平底立铣 (Ra 1.6 · 默认)", "标准铝合金腔体沿边环切精铣，细腻底刃弧纹与切向各向异性"),
            ("HSM_MIRROR", "高速精铣镜面 (HSM · Ra 0.8)", "细密步距、极浅残留峰高与高光切向金属反光"),
            ("FACE_MILL", "大面飞刀面铣 (Face Mill 交叉弧纹)", "宽幅盘铣刀扫掠大圆弧 + 轻微后刀面交叉网纹"),
            ("TROCHOIDAL_ROUGH", "摆线动态开粗 (Trochoidal HSM)", "高速动态清腔月牙摆线弧纹 + 显著刀纹写实度"),
            ("ROUGH_HEAVY", "粗铣强刀纹 (Roughing · Ra 6.3)", "大步距深刀峰、强振纹与深腔 Z 向层切接刀痕"),
            ("SIDEWALL_DEEP", "深腔侧壁精铣 (竖纹 + Z分层痕)", "清晰立铣刀侧刃分面条带 + 真实多刀层切步距线"),
            ("BALLNOSE_3D", "球刀等高精加工 (3D 曲面步距)", "0.25 mm 细密等高 Z 向步距纹，适合曲面与圆角倒斜"),
        ],
        default="FINISH_ENDMILL",
    )
    group_resolution: EnumProperty(
        name="每个分组分辨率",
        description="每个平面凹腔分组的距离场贴图分辨率",
        items=[
            ("512", "512", "512 px 距离场分辨率（最快）"),
            ("1024", "1024", "1024 px 距离场分辨率"),
            ("2048", "2048", "2048 px 距离场分辨率（推荐）"),
            ("4096", "4096", "4096 px 超高精度距离场分辨率"),
        ],
        default=DEFAULT_GROUP_RESOLUTION,
    )
    corner_smooth_mm: FloatProperty(
        name="转角平滑 (毫米)",
        description="沿边轮廓内角 CAM 圆弧平滑半径（0 为严格几何等距；修改后点击更新距离场生效）",
        default=DEFAULT_CORNER_SMOOTH_MM,
        min=0.0,
        soft_min=0.0,
        soft_max=3.0,
        max=10.0,
        precision=2,
        step=5,
    )
    stepover_mm: FloatProperty(
        name="刀路间距 (毫米)",
        description="相邻两条 CNC 刀路之间的物理步距（毫米）",
        default=DEFAULT_STEPOVER_MM,
        min=0.05,
        soft_min=0.10,
        soft_max=10.0,
        max=50.0,
        precision=2,
        step=5,
        update=_on_scene_pocket_update,
    )
    scallop_height_um: FloatProperty(
        name="残留峰高 (微米)",
        description="相邻刀路之间的切削残留高度（微米）",
        default=DEFAULT_SCALLOP_HEIGHT_UM,
        min=0.0,
        soft_min=0.0,
        soft_max=300.0,
        max=2000.0,
        precision=2,
        step=100,
        update=_on_scene_pocket_update,
    )
    normal_strength: FloatProperty(
        name="法线强度",
        description="凹腔刀路法线/凹凸整体强度倍率",
        default=DEFAULT_NORMAL_STRENGTH,
        min=0.0,
        soft_min=0.0,
        soft_max=3.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_scene_pocket_update,
    )
    cutter_bluntness: FloatProperty(
        name="刀具截面圆钝度",
        description="控制刀路沟槽与刀峰截面形状（2.0 为标准球头/牛鼻刀抛物面）",
        default=DEFAULT_CUTTER_BLUNTNESS,
        min=0.15,
        soft_min=0.5,
        soft_max=5.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_scene_pocket_update,
    )
    realism: FloatProperty(
        name="刀纹写实度",
        description="真实铣削逐刀微差、顺逆铣反差与多刃偏摆波动（不再添加脏污噪波）",
        default=DEFAULT_REALISM,
        min=0.0,
        max=1.0,
        precision=2,
        step=1,
        update=_on_scene_pocket_update,
    )
    pocket_anisotropy: FloatProperty(
        name="刀纹各向异性",
        description="沿真实走刀切线方向的各向异性金属拉丝反光强度（还原铣削高光带）",
        default=DEFAULT_POCKET_ANISOTROPY,
        min=0.0,
        max=0.95,
        precision=2,
        step=2,
        update=_on_scene_pocket_update,
    )
    feed_arc_strength: FloatProperty(
        name="底刃进给弧纹",
        description="刀头旋转叠加进给行进形成的正交次摆线微铣削弧纹强度",
        default=DEFAULT_FEED_ARC_STRENGTH,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_scene_pocket_update,
    )
    feed_per_tooth_mm: FloatProperty(
        name="进给/转速比 (毫米/齿)",
        description="进给速度与主轴转速之比（每齿进给量 fz）：数值越小弧纹越密、越大越疏且摆线倾斜越明显",
        default=DEFAULT_FEED_PER_TOOTH_MM,
        min=0.02,
        soft_min=0.06,
        soft_max=1.20,
        max=5.0,
        precision=2,
        step=1,
        update=_on_scene_pocket_update,
    )
    junction_mark_strength: FloatProperty(
        name="交汇接刀痕",
        description="独立调节沿边刀路中轴交汇脊线区域的接刀过渡微痕（0 为完全干净无扩散）",
        default=DEFAULT_JUNCTION_MARK_STRENGTH,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_scene_pocket_update,
    )
    show_object_status: BoolProperty(
        name="物体刀路状态",
        description="展开或折叠场景中所有含 CNC 刀路物体的状态列表",
        default=False,
    )
    cache_dir: StringProperty(
        name="距离场缓存目录",
        description="用于保存 32 位浮点 OpenEXR 距离场贴图的目录",
        subtype="DIR_PATH",
        default="//cnc_toolpath_cache",
    )


class CNCToolpathObjectSettings(bpy.types.PropertyGroup):
    pocket_mode: EnumProperty(
        name="凹腔模式",
        description="当前物体的凹腔/平面 CNC 铣削走刀策略",
        items=[
            (POCKET_MODE_CONTOUR, "沿边轮廓", "基于 2D 边界距离场的等距环切刀路（立铣腔体）"),
            (POCKET_MODE_PARALLEL, "平行精铣", "沿指定方向角度的往复平行精铣刀路"),
            (POCKET_MODE_SPIRAL, "连续螺旋", "自动中心 + 偏移 · 固定逆时针连续阿基米德螺旋"),
            (POCKET_MODE_FACE_MILL, "面铣飞刀", "大直径盘铣刀/飞刀扫掠大圆弧 + 后刀面交叉网纹"),
            (POCKET_MODE_TROCHOIDAL, "摆线开粗", "高速动态铣削（HSM）连续月牙摆线清腔刀纹"),
        ],
        default=POCKET_MODE_CONTOUR,
        update=_on_object_pocket_update,
    )
    parallel_angle: FloatProperty(
        name="方向角度 (度)",
        description="平行精铣 / 面铣飞刀 / 摆线开粗的走刀方向角度（度）",
        default=0.0,
        min=-180.0,
        max=180.0,
        precision=2,
        step=100,
        update=_on_object_pocket_update,
    )
    spiral_offset_x: FloatProperty(
        name="中心 X 偏移 (毫米)",
        description="连续螺旋刀路中心在局部平面 X 方向的偏移量（毫米）",
        default=0.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=2,
        step=50,
        update=_on_object_pocket_update,
    )
    spiral_offset_y: FloatProperty(
        name="中心 Y 偏移 (毫米)",
        description="连续螺旋刀路中心在局部平面 Y 方向的偏移量（毫米）",
        default=0.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=2,
        step=50,
        update=_on_object_pocket_update,
    )
    cutter_diameter_mm: FloatProperty(
        name="刀具直径 (毫米)",
        description="面铣飞刀或摆线立铣刀的物理直径（决定扫掠圆弧曲率与道宽）",
        default=DEFAULT_CUTTER_DIAMETER_MM,
        min=1.0,
        soft_min=3.0,
        soft_max=80.0,
        max=300.0,
        precision=2,
        step=50,
        update=_on_object_pocket_update,
    )
    feed_pitch_mm: FloatProperty(
        name="每转进给 (毫米)",
        description="面铣飞刀相邻扫掠圆弧之间的进给间距（毫米）",
        default=DEFAULT_FEED_PITCH_MM,
        min=0.04,
        soft_min=0.08,
        soft_max=3.0,
        max=20.0,
        precision=2,
        step=2,
        update=_on_object_pocket_update,
    )
    trailing_crosshatch: FloatProperty(
        name="后刀面交叉",
        description="模拟主轴微小偏摆导致的面铣后刀面回扫交叉网纹强度",
        default=DEFAULT_TRAILING_CROSSHATCH,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_pocket_update,
    )

    show_sidewall_advanced: BoolProperty(
        name="侧壁竖纹高级设置",
        description="展开或折叠侧壁竖纹参数",
        default=True,
    )
    sidewall_axis: EnumProperty(
        name="侧壁刀轴",
        description="侧壁铣削刀具主轴方向（物体局部坐标系）",
        items=[
            ("+Z", "+Z", "沿局部 +Z 轴"),
            ("-Z", "-Z", "沿局部 -Z 轴"),
            ("+X", "+X", "沿局部 +X 轴"),
            ("-X", "-X", "沿局部 -X 轴"),
            ("+Y", "+Y", "沿局部 +Y 轴"),
            ("-Y", "-Y", "沿局部 -Y 轴"),
        ],
        default=DEFAULT_SIDEWALL_AXIS,
        update=_on_object_sidewall_axis_update,
    )
    macro_band_width_mm: FloatProperty(
        name="宏观条带宽度 (毫米)",
        description="侧壁立铣刀插补分面/宏观竖向条带的宽度（毫米）",
        default=DEFAULT_MACRO_BAND_WIDTH_MM,
        min=0.05,
        soft_min=0.20,
        soft_max=20.0,
        max=200.0,
        precision=2,
        step=10,
        update=_on_object_sidewall_param_update,
    )
    facet_deflection_deg: FloatProperty(
        name="分面偏转 (度)",
        description="宏观竖向条带绕刀轴的法线偏转角度（度）",
        default=DEFAULT_FACET_DEFLECTION_DEG,
        min=0.0,
        soft_min=0.0,
        soft_max=10.0,
        max=45.0,
        precision=2,
        step=10,
        update=_on_object_sidewall_param_update,
    )
    fine_flute_spacing_mm: FloatProperty(
        name="细刃纹间距 (毫米)",
        description="立铣刀侧刃微观进给竖纹的间距（毫米）",
        default=DEFAULT_FINE_FLUTE_SPACING_MM,
        min=0.005,
        soft_min=0.02,
        soft_max=2.0,
        max=20.0,
        precision=2,
        step=1,
        update=_on_object_sidewall_param_update,
    )
    fine_flute_height_um: FloatProperty(
        name="细刃纹高度 (微米)",
        description="细刃纹微观凹凸残留高度（微米）",
        default=DEFAULT_FINE_FLUTE_HEIGHT_UM,
        min=0.0,
        soft_min=0.0,
        soft_max=20.0,
        max=200.0,
        precision=2,
        step=10,
        update=_on_object_sidewall_param_update,
    )
    sidewall_strength: FloatProperty(
        name="竖纹强度",
        description="侧壁竖纹综合法线与凹凸强度",
        default=DEFAULT_SIDEWALL_STRENGTH,
        min=0.0,
        soft_min=0.0,
        soft_max=3.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_object_sidewall_param_update,
    )
    sidewall_reflect_boost: FloatProperty(
        name="竖纹反光强化",
        description="增强侧壁竖纹的各向异性金属反光与条带光泽对比",
        default=DEFAULT_SIDEWALL_REFLECT_BOOST,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_sidewall_param_update,
    )
    stepdown_mm: FloatProperty(
        name="层切步距 (毫米)",
        description="多刀轴向分层铣削（Z-Level Step-Down）或球刀等高精加工的层间距（毫米）",
        default=DEFAULT_STEPDOWN_MM,
        min=0.05,
        soft_min=0.15,
        soft_max=10.0,
        max=100.0,
        precision=2,
        step=10,
        update=_on_object_sidewall_param_update,
    )
    stepdown_strength: FloatProperty(
        name="层切痕强度",
        description="侧壁水平分层接刀痕强度（0 为单刀通铣无接刀痕，0.2~0.5 为真实深腔多刀分层痕）",
        default=DEFAULT_STEPDOWN_STRENGTH,
        min=0.0,
        soft_min=0.0,
        soft_max=1.5,
        max=3.0,
        precision=2,
        step=5,
        update=_on_object_sidewall_param_update,
    )
    flute_helix_deg: FloatProperty(
        name="刀刃螺旋角 (度)",
        description="立铣刀螺旋刃造成的轻微斜向振纹倾角（0° 为纯竖直，15°~35° 为螺旋刃振纹）",
        default=DEFAULT_FLUTE_HELIX_DEG,
        min=-45.0,
        max=45.0,
        precision=1,
        step=100,
        update=_on_object_sidewall_param_update,
    )

    # Runtime cached metadata
    pocket_face_count: IntProperty(name="凹腔面数", default=0)
    pocket_group_count: IntProperty(name="凹腔分组数", default=0)
    pocket_df_valid: BoolProperty(name="距离场有效", default=False)
    pocket_df_image_name: StringProperty(name="距离场贴图名", default="")

    sidewall_face_count: IntProperty(name="侧壁面数", default=0)
    sidewall_group_count: IntProperty(name="侧壁分组数", default=0)
    sidewall_uv_valid: BoolProperty(name="竖纹坐标有效", default=False)


CLASSES = (
    CNCToolpathSceneSettings,
    CNCToolpathObjectSettings,
)
