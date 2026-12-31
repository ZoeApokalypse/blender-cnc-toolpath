# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene (UI/Cache) and Per-Object 5-Surface PropertyGroups for CNC Toolpath v2.3."""

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)

from .constants import (
    CHAMFER_MODE_MULTI,
    CHAMFER_MODE_SINGLE,
    CONTOUR_METHOD_CAM_RADIUS,
    CONTOUR_METHOD_CLASSIC,
    CUTTING_ORDER_INSIDE_OUT,
    CUTTING_ORDER_OUTSIDE_IN,
    DECORATIVE_MODE_CIRCULAR_CD,
    DECORATIVE_MODE_CLOUS_DE_PARIS,
    DECORATIVE_MODE_FAN_SCALLOP,
    DECORATIVE_MODE_GENEVA,
    DECORATIVE_MODE_PERLAGE,
    DECORATIVE_MODE_WAVE_GUILLOCHE,
    DEFAULT_CHAMFER_ANISOTROPY,
    DEFAULT_CHAMFER_EDGE_GROOVE,
    DEFAULT_CHAMFER_FLUTE_HEIGHT_UM,
    DEFAULT_CHAMFER_FLUTE_SPACING_MM,
    DEFAULT_CHAMFER_HELIX_DEG,
    DEFAULT_CHAMFER_MODE,
    DEFAULT_CHAMFER_NORMAL_STRENGTH,
    DEFAULT_CHAMFER_STEPOVER_MM,
    DEFAULT_CONTOUR_METHOD,
    DEFAULT_CORNER_RADIUS_MM,
    DEFAULT_CORNER_SMOOTH_MM,
    DEFAULT_CUTTER_BLUNTNESS,
    DEFAULT_CUTTER_DIAMETER_MM,
    DEFAULT_CUTTING_ORDER,
    DEFAULT_DECORATIVE_ANGLE_DEG,
    DEFAULT_DECORATIVE_ANISOTROPY,
    DEFAULT_DECORATIVE_CIRCULAR,
    DEFAULT_DECORATIVE_CONTRAST,
    DEFAULT_DECORATIVE_GROOVE_PITCH_MM,
    DEFAULT_DECORATIVE_MODE,
    DEFAULT_DECORATIVE_NORMAL_STRENGTH,
    DEFAULT_DECORATIVE_OFFSET_X_MM,
    DEFAULT_DECORATIVE_OFFSET_Y_MM,
    DEFAULT_DECORATIVE_OVERLAP,
    DEFAULT_DECORATIVE_PATTERN_SIZE_MM,
    DEFAULT_DECORATIVE_PHASE_SHIFT,
    DEFAULT_DECORATIVE_RELIEF_UM,
    DEFAULT_DECORATIVE_SWIRL_ANGLE_DEG,
    DEFAULT_FACET_DEFLECTION_DEG,
    DEFAULT_FEED_ARC_STRENGTH,
    DEFAULT_FEED_PER_TOOTH_MM,
    DEFAULT_FEED_PITCH_MM,
    DEFAULT_FILLET_ANISOTROPY,
    DEFAULT_FILLET_BLUNTNESS,
    DEFAULT_FILLET_FEED_PITCH_MM,
    DEFAULT_FILLET_FEED_STRENGTH,
    DEFAULT_FILLET_MODE,
    DEFAULT_FILLET_NORMAL_STRENGTH,
    DEFAULT_FILLET_SCALLOP_UM,
    DEFAULT_FILLET_STEPOVER_MM,
    DEFAULT_FINE_FLUTE_HEIGHT_UM,
    DEFAULT_FINE_FLUTE_SPACING_MM,
    DEFAULT_FLUTE_HELIX_DEG,
    DEFAULT_GROUP_RESOLUTION,
    DEFAULT_JUNCTION_MARK_STRENGTH,
    DEFAULT_MACRO_BAND_WIDTH_MM,
    DEFAULT_NORMAL_STRENGTH,
    DEFAULT_OUTER_FINISH_PASSES,
    DEFAULT_POCKET_ANISOTROPY,
    DEFAULT_REALISM,
    DEFAULT_ROUGHNESS_GAIN,
    DEFAULT_ROUGHNESS_GAIN_WEIGHT,
    DEFAULT_SCALLOP_HEIGHT_UM,
    DEFAULT_SIDEWALL_AXIS,
    DEFAULT_SIDEWALL_REFLECT_BOOST,
    DEFAULT_SIDEWALL_STRENGTH,
    DEFAULT_STEPDOWN_MM,
    DEFAULT_STEPDOWN_STRENGTH,
    DEFAULT_STEPOVER_MM,
    DEFAULT_TRAILING_CROSSHATCH,
    FILLET_MODE_BALL_NOSE,
    FILLET_MODE_FORM_CUTTER,
    GROUP_OVERRIDE_INHERIT,
    POCKET_MODE_CONTOUR,
    POCKET_MODE_FACE_MILL,
    POCKET_MODE_PARALLEL,
    POCKET_MODE_SPIRAL,
    POCKET_MODE_TROCHOIDAL,
)
from .geometry_pocket import (
    bake_object_flat_distance_field,
    bake_object_pocket_distance_field,
    get_flat_material_indices,
    get_pocket_material_indices,
    is_suppressing_group_updates,
    sync_object_group_cfg_attribute,
)
from .geometry_sidewall import build_object_sidewall_uvs
from .presets import get_preset_enum_items
from .shaders import (
    push_object_chamfer_params,
    push_object_decorative_params,
    push_object_fillet_params,
    push_object_flat_params,
    push_object_pocket_params,
    push_object_sidewall_params,
    update_flat_material_image,
    update_pocket_material_image,
)

_DECORATIVE_MODE_ITEMS = [
    (DECORATIVE_MODE_PERLAGE, "Perlage (Fish Scale)", "Overlapping circular engine-turned swirls (linear rows or concentric watch-plate rings)", "", 0),
    (DECORATIVE_MODE_GENEVA, "Côtes de Genève", "Swiss Geneva stripes with sweeping cup-wheel micro-arcs and crisp borders (straight or circular)", "", 1),
    (DECORATIVE_MODE_CIRCULAR_CD, "Circular CD / Sunburst", "Concentric watchback CD turning (0°), horological snailing (45°), and radial sunburst (90°)", "", 2),
    (DECORATIVE_MODE_WAVE_GUILLOCHE, "Guilloché Waves", "Rose-engine sinusoidal water waves & Barleycorn moiré interference (linear or radial solar)", "", 3),
    (DECORATIVE_MODE_FAN_SCALLOP, "Peacock Fan Scales", "Layered overlapping Seigaiha / peacock fan-scale sculptural CNC arches", "", 4),
    (DECORATIVE_MODE_CLOUS_DE_PARIS, "Clous de Paris (Hobnail)", "Diamond-cut 45° pyramidal hobnail grid with crisp alternating facet glints", "", 5),
]

_PLANAR_MODE_ITEMS = [
    (POCKET_MODE_CONTOUR, "Contour Offset", "Offset rings following exact 2D pocket boundaries"),
    (POCKET_MODE_PARALLEL, "Parallel Finish", "Zigzag parallel raster passes at a custom angle"),
    (POCKET_MODE_SPIRAL, "Continuous Spiral", "Seamless counter-clockwise Archimedean spiral"),
    (POCKET_MODE_FACE_MILL, "Face Mill", "Wide fly-cutter sweeping arcs with trailing crosshatch"),
    (POCKET_MODE_TROCHOIDAL, "Trochoidal HSM", "High-speed dynamic crescent clearing toolpaths"),
]

_CONTOUR_METHOD_ITEMS = [
    (CONTOUR_METHOD_CLASSIC, "Classic Distance Field", "Concentric Euclidean distance field (corner arc centers stay anchored on the outer boundary)", "", 0),
    (CONTOUR_METHOD_CAM_RADIUS, "CAM Constant Corner Radius", "Real CAM rolling-ball contour offset: constant corner radius with moving arc centers all the way to the core", "", 1),
]

_CUTTING_ORDER_ITEMS = [
    (CUTTING_ORDER_OUTSIDE_IN, "Outside-In", "Cut from outer wall inward; each inner pass overlaps and clips the previous outer pass", "", 0),
    (CUTTING_ORDER_INSIDE_OUT, "Inside-Out", "Cut neat regularized inner core outward; final outer contour passes wrap bosses/holes and overwrite inner passes", "", 1),
]

_GROUP_CONTOUR_METHOD_ITEMS = [
    (GROUP_OVERRIDE_INHERIT, "Follow Object", "Inherit the object-level Contour Algorithm", "", 0),
    (CONTOUR_METHOD_CLASSIC, "Classic Distance Field", "Concentric Euclidean distance field (fixed outer corner centers)", "", 1),
    (CONTOUR_METHOD_CAM_RADIUS, "CAM Constant Corner Radius", "Real CAM rolling-ball contour offset: constant corner radius with moving arc centers", "", 2),
]

_GROUP_CUTTING_ORDER_ITEMS = [
    (GROUP_OVERRIDE_INHERIT, "Follow Object", "Inherit the object-level Cutting Order", "", 0),
    (CUTTING_ORDER_OUTSIDE_IN, "Outside-In", "Cut from outer wall inward; each inner pass clips the previous outer pass", "", 1),
    (CUTTING_ORDER_INSIDE_OUT, "Inside-Out", "Cut neat regularized inner core outward; outer contour passes overwrite inner passes", "", 2),
]

_RESOLUTION_ITEMS = [
    ("512", "512", "512 px (Fastest)"),
    ("1024", "1024", "1024 px"),
    ("2048", "2048", "2048 px (Recommended)"),
    ("4096", "4096", "4096 px (Ultra Sharp)"),
]


def _on_object_pocket_update(self, context):
    obj = getattr(self, "id_data", None)
    scene = context.scene if context else None
    if obj is not None:
        push_object_pocket_params(obj, scene)


def _on_object_pocket_df_mode_update(self, context):
    obj = getattr(self, "id_data", None)
    scene = context.scene if context else None
    if obj is None or obj.type != "MESH" or scene is None:
        return
    if obj.mode == "OBJECT" and get_pocket_material_indices(obj):
        res = bake_object_pocket_distance_field(obj, scene)
        update_pocket_material_image(obj, res.get("image"), scene)
        push_object_pocket_params(obj, scene)
    else:
        obj.cnc_toolpath.pocket_df_valid = False


def _on_object_pocket_df_dirty(self, context):
    obj = getattr(self, "id_data", None)
    if obj is not None and hasattr(obj, "cnc_toolpath"):
        obj.cnc_toolpath.pocket_df_valid = False


def _on_object_flat_update(self, context):
    obj = getattr(self, "id_data", None)
    scene = context.scene if context else None
    if obj is not None:
        push_object_flat_params(obj, scene)


def _on_object_flat_df_mode_update(self, context):
    obj = getattr(self, "id_data", None)
    scene = context.scene if context else None
    if obj is None or obj.type != "MESH" or scene is None:
        return
    if obj.mode == "OBJECT" and get_flat_material_indices(obj):
        res = bake_object_flat_distance_field(obj, scene)
        update_flat_material_image(obj, res.get("image"), scene)
        push_object_flat_params(obj, scene)
    else:
        obj.cnc_toolpath.flat_df_valid = False


def _on_object_flat_df_dirty(self, context):
    obj = getattr(self, "id_data", None)
    if obj is not None and hasattr(obj, "cnc_toolpath"):
        obj.cnc_toolpath.flat_df_valid = False


def _on_face_group_name_update(self, context):
    if is_suppressing_group_updates():
        return
    self.custom_name = True


def _on_face_group_df_update(self, context):
    if is_suppressing_group_updates():
        return
    obj = getattr(self, "id_data", None)
    scene = context.scene if context else None
    if obj is None or obj.type != "MESH" or scene is None:
        return
    is_flat = (self.kind == "FLAT")
    has_slots = bool(get_flat_material_indices(obj) if is_flat else get_pocket_material_indices(obj))
    if not has_slots:
        return

    was_edit = (obj.mode == "EDIT")
    if was_edit:
        try:
            bpy.ops.object.mode_set(mode="OBJECT")
        except Exception:
            if is_flat:
                obj.cnc_toolpath.flat_df_valid = False
            else:
                obj.cnc_toolpath.pocket_df_valid = False
            return

    if is_flat:
        res = bake_object_flat_distance_field(obj, scene)
        update_flat_material_image(obj, res.get("image"), scene)
        push_object_flat_params(obj, scene)
    else:
        res = bake_object_pocket_distance_field(obj, scene)
        update_pocket_material_image(obj, res.get("image"), scene)
        push_object_pocket_params(obj, scene)

    if was_edit:
        try:
            bpy.ops.object.mode_set(mode="EDIT")
        except Exception:
            pass


def _on_face_group_radius_dirty(self, context):
    if is_suppressing_group_updates():
        return
    obj = getattr(self, "id_data", None)
    if obj is None or not hasattr(obj, "cnc_toolpath"):
        return
    if self.kind == "FLAT":
        obj.cnc_toolpath.flat_df_valid = False
    else:
        obj.cnc_toolpath.pocket_df_valid = False


def _on_face_group_live_update(self, context):
    if is_suppressing_group_updates():
        return
    obj = getattr(self, "id_data", None)
    if obj is None or obj.type != "MESH":
        return
    sync_object_group_cfg_attribute(obj, kind=self.kind)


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


def _on_object_fillet_update(self, context):
    obj = getattr(self, "id_data", None)
    if obj is not None:
        push_object_fillet_params(obj)


def _on_object_chamfer_update(self, context):
    obj = getattr(self, "id_data", None)
    if obj is not None:
        push_object_chamfer_params(obj)


def _on_object_decorative_update(self, context):
    obj = getattr(self, "id_data", None)
    if obj is not None:
        push_object_decorative_params(obj)


class CNCToolpathSceneSettings(bpy.types.PropertyGroup):
    """Scene-level UI navigation, preset picker, and EXR cache path only.
    All 5 machining surface parameter sets live per-object on CNCToolpathObjectSettings.
    """

    machining_preset: EnumProperty(
        name="Machining Preset",
        description="Apply the selected built-in or custom machining preset",
        items=get_preset_enum_items,
    )
    active_ui_tab: EnumProperty(
        name="Active Tab",
        description="Switch between Pocket, Flat, Decorative, Sidewall, Fillet, and Chamfer parameter views",
        items=[
            ("POCKET", "Pocket", "Pocket milling parameters", "MESH_GRID", 0),
            ("FLAT", "Flat Face", "Flat face milling parameters", "MESH_PLANE", 1),
            ("DECORATIVE", "Decorative Finish", "Artistic & horological CNC decorative finishes", "FORCE_VORTEX", 5),
            ("SIDEWALL", "Sidewall", "Vertical sidewall milling parameters", "MOD_ARRAY", 2),
            ("FILLET", "Fillet", "Curved fillet machining parameters", "SPHERECURVE", 3),
            ("CHAMFER", "Chamfer", "Angled chamfer & countersink parameters", "MOD_BEVEL", 4),
        ],
        default="POCKET",
    )
    cache_dir: StringProperty(
        name="Distance Field Cache Folder",
        description="Directory where 32-bit float OpenEXR distance-field maps are saved",
        subtype="DIR_PATH",
        default="//cnc_toolpath_cache",
    )


class CNCToolpathFaceGroupItem(bpy.types.PropertyGroup):
    """Per-linked-flat face group CAM override on the same object & same surface type (Pocket or Flat)."""

    name: StringProperty(
        name="Group Name",
        default="#1",
        update=_on_face_group_name_update,
    )
    custom_name: BoolProperty(default=False)
    kind: StringProperty(default="POCKET")
    group_index: IntProperty(default=0)
    face_count: IntProperty(default=0)
    area_mm2: FloatProperty(default=0.0)
    center_x: FloatProperty(default=0.0)
    center_y: FloatProperty(default=0.0)
    center_z: FloatProperty(default=0.0)
    normal_x: FloatProperty(default=0.0)
    normal_y: FloatProperty(default=0.0)
    normal_z: FloatProperty(default=1.0)

    contour_method: EnumProperty(
        name="Contour Algorithm",
        description="Override Classic Distance Field vs CAM Constant Corner Radius strictly for this linked-flat face group",
        items=_GROUP_CONTOUR_METHOD_ITEMS,
        default=GROUP_OVERRIDE_INHERIT,
        update=_on_face_group_df_update,
    )
    use_custom_corner_radius: BoolProperty(
        name="Custom Corner Radius",
        description="Override CAM turning corner radius strictly for this face group",
        default=False,
        update=_on_face_group_df_update,
    )
    corner_radius_mm: FloatProperty(
        name="CAM Corner Radius (mm)",
        description="Turning corner arc radius for this linked-flat face group (click Refresh after changing)",
        default=DEFAULT_CORNER_RADIUS_MM,
        min=0.2,
        soft_min=0.5,
        soft_max=8.0,
        max=25.0,
        precision=2,
        step=10,
        update=_on_face_group_radius_dirty,
    )
    cutting_order: EnumProperty(
        name="Cutting Order",
        description="Live real-time Outside-In / Inside-Out cutting direction override strictly for this face group",
        items=_GROUP_CUTTING_ORDER_ITEMS,
        default=GROUP_OVERRIDE_INHERIT,
        update=_on_face_group_live_update,
    )
    use_custom_outer_passes: BoolProperty(
        name="Custom Outer Passes",
        description="Override Outer Finish Passes count strictly for this face group",
        default=False,
        update=_on_face_group_live_update,
    )
    outer_finish_passes: IntProperty(
        name="Outer Finish Passes",
        description="Number of outer contour finish passes overwriting the regularized inner core on this face group",
        default=DEFAULT_OUTER_FINISH_PASSES,
        min=0,
        max=8,
        update=_on_face_group_live_update,
    )


class CNCToolpathObjectSettings(bpy.types.PropertyGroup):
    """Per-object CNC machining settings: same type on the same object shares settings;
    different objects are 100% independent across all 5 surface types!
    """

    # =====================================================================
    # 1. Pocket (`凹腔` / `_刀路`) — Per-Object Parameters
    # =====================================================================
    pocket_mode: EnumProperty(
        name="Pocket Mode",
        description="Milling toolpath strategy for pocket faces on this object",
        items=_PLANAR_MODE_ITEMS,
        default=POCKET_MODE_CONTOUR,
        update=_on_object_pocket_update,
    )
    contour_method: EnumProperty(
        name="Contour Algorithm",
        description="Choose Classic Distance Field (fixed outer corner centers) or CAM Constant Corner Radius (moving arc centers per pass)",
        items=_CONTOUR_METHOD_ITEMS,
        default=DEFAULT_CONTOUR_METHOD,
        update=_on_object_pocket_df_mode_update,
    )
    corner_radius_mm: FloatProperty(
        name="CAM Corner Radius (mm)",
        description="Constant turning arc radius maintained across every contour pass with moving arc centers (click Refresh after changing)",
        default=DEFAULT_CORNER_RADIUS_MM,
        min=0.2,
        soft_min=0.5,
        soft_max=8.0,
        max=25.0,
        precision=2,
        step=10,
        update=_on_object_pocket_df_dirty,
    )
    cutting_order: EnumProperty(
        name="Cutting Order",
        description="Step-over cutting sequence: Outside-In or Inside-Out (later passes overwrite earlier passes; Inside-Out starts from a neat regularized core)",
        items=_CUTTING_ORDER_ITEMS,
        default=DEFAULT_CUTTING_ORDER,
        update=_on_object_pocket_update,
    )
    outer_finish_passes: IntProperty(
        name="Outer Finish Passes",
        description="Number of outer contour passes wrapping bosses/holes that overwrite the regularized inner core in Inside-Out mode (0 = pure boundary offset)",
        default=DEFAULT_OUTER_FINISH_PASSES,
        min=0,
        max=8,
        update=_on_object_pocket_update,
    )
    parallel_angle: FloatProperty(
        name="Path Angle (°)",
        description="Travel angle for Parallel, Face Mill, and Trochoidal modes (degrees)",
        default=0.0,
        min=-180.0,
        max=180.0,
        precision=2,
        step=100,
        update=_on_object_pocket_update,
    )
    spiral_offset_x: FloatProperty(
        name="Center Offset X (mm)",
        description="Spiral origin X offset in local plane coordinates (mm)",
        default=0.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=2,
        step=50,
        update=_on_object_pocket_update,
    )
    spiral_offset_y: FloatProperty(
        name="Center Offset Y (mm)",
        description="Spiral origin Y offset in local plane coordinates (mm)",
        default=0.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=2,
        step=50,
        update=_on_object_pocket_update,
    )
    cutter_diameter_mm: FloatProperty(
        name="Cutter Diameter (mm)",
        description="Physical cutter diameter controlling sweep arc radius and lane width (mm)",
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
        name="Feed per Rev (mm)",
        description="Spacing between sweeping arcs per spindle revolution in Face Mill mode (mm)",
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
        name="Trailing Crosshatch",
        description="Back-cutting trailing-edge crosshatch overlap from slight spindle tram tilt",
        default=DEFAULT_TRAILING_CROSSHATCH,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_pocket_update,
    )
    group_resolution: EnumProperty(
        name="Group Resolution",
        description="Baked 2D signed distance field texture resolution per planar group",
        items=_RESOLUTION_ITEMS,
        default=DEFAULT_GROUP_RESOLUTION,
    )
    corner_smooth_mm: FloatProperty(
        name="Corner Smoothing (mm)",
        description="HSM corner-rounding radius for contour offsets (click Update after changing)",
        default=DEFAULT_CORNER_SMOOTH_MM,
        min=0.0,
        soft_min=0.0,
        soft_max=3.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_object_pocket_df_dirty,
    )
    stepover_mm: FloatProperty(
        name="Stepover (mm)",
        description="Physical spacing between adjacent CNC toolpath passes (mm)",
        default=DEFAULT_STEPOVER_MM,
        min=0.05,
        soft_min=0.10,
        soft_max=10.0,
        max=50.0,
        precision=2,
        step=5,
        update=_on_object_pocket_update,
    )
    scallop_height_um: FloatProperty(
        name="Scallop Height (µm)",
        description="Cusp ridge height remaining between adjacent toolpath passes (µm)",
        default=DEFAULT_SCALLOP_HEIGHT_UM,
        min=0.0,
        soft_min=0.0,
        soft_max=300.0,
        max=2000.0,
        precision=2,
        step=100,
        update=_on_object_pocket_update,
    )
    normal_strength: FloatProperty(
        name="Normal Strength",
        description="Overall bump/normal intensity multiplier",
        default=DEFAULT_NORMAL_STRENGTH,
        min=0.0,
        soft_min=0.0,
        soft_max=3.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_object_pocket_update,
    )
    cutter_bluntness: FloatProperty(
        name="Cutter Bluntness",
        description="Cross-sectional ridge curvature (2.0 = standard parabolic cusp)",
        default=DEFAULT_CUTTER_BLUNTNESS,
        min=0.15,
        soft_min=0.5,
        soft_max=5.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_object_pocket_update,
    )
    realism: FloatProperty(
        name="Toolmark Realism",
        description="Realism of per-pass depth/sheen variation and per-tooth runout (no blotchy noise)",
        default=DEFAULT_REALISM,
        min=0.0,
        max=1.0,
        precision=2,
        step=1,
        update=_on_object_pocket_update,
    )
    pocket_anisotropy: FloatProperty(
        name="Path Anisotropy",
        description="Anisotropic brushed metallic sheen aligned strictly along the 3D cutter travel direction",
        default=DEFAULT_POCKET_ANISOTROPY,
        min=0.0,
        max=0.95,
        precision=2,
        step=2,
        update=_on_object_pocket_update,
    )
    feed_arc_strength: FloatProperty(
        name="Bottom Feed Arcs",
        description="Strength of orthogonal non-circular cycloidal bottom-cutter micro-milling arcs (works across all 5 pocket modes)",
        default=DEFAULT_FEED_ARC_STRENGTH,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_pocket_update,
    )
    feed_per_tooth_mm: FloatProperty(
        name="Feed / RPM (mm/tooth)",
        description="Ratio of feed rate to spindle RPM (feed per tooth fz): smaller = denser arcs, larger = wider & more skewed cycloids",
        default=DEFAULT_FEED_PER_TOOTH_MM,
        min=0.02,
        soft_min=0.06,
        soft_max=1.20,
        max=5.0,
        precision=2,
        step=1,
        update=_on_object_pocket_update,
    )
    junction_mark_strength: FloatProperty(
        name="Junction Mark",
        description="Independent control for toolpath convergence / retract marks along medial-axis junctions (0 = completely clean)",
        default=DEFAULT_JUNCTION_MARK_STRENGTH,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_pocket_update,
    )
    roughness_gain: FloatProperty(
        name="Roughness Gain",
        description="Signed roughness offset added to blade-swept areas (negative = shinier burnished floor, positive = rougher matte cut)",
        default=DEFAULT_ROUGHNESS_GAIN,
        min=-0.50,
        soft_min=-0.30,
        soft_max=0.30,
        max=0.50,
        precision=3,
        step=1,
        update=_on_object_pocket_update,
    )
    roughness_gain_weight: FloatProperty(
        name="Roughness Gain Weight",
        description="Contrast weight separating blade-swept troughs from residual cusp ridges on both main toolpaths and feed arcs (0 = uniform, 1 = sharp trough isolation)",
        default=DEFAULT_ROUGHNESS_GAIN_WEIGHT,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_pocket_update,
    )

    # =====================================================================
    # 2. Flat (`平面` / `_平面`) — 5th Independent Type (Full Pocket Engine Reuse!)
    # =====================================================================
    flat_mode: EnumProperty(
        name="Flat Mode",
        description="Milling toolpath strategy for flat faces on this object",
        items=_PLANAR_MODE_ITEMS,
        default=POCKET_MODE_CONTOUR,
        update=_on_object_flat_update,
    )
    flat_contour_method: EnumProperty(
        name="Contour Algorithm",
        description="Choose Classic Distance Field (fixed outer corner centers) or CAM Constant Corner Radius (moving arc centers per pass)",
        items=_CONTOUR_METHOD_ITEMS,
        default=DEFAULT_CONTOUR_METHOD,
        update=_on_object_flat_df_mode_update,
    )
    flat_corner_radius_mm: FloatProperty(
        name="CAM Corner Radius (mm)",
        description="Constant turning arc radius maintained across every contour pass with moving arc centers (click Refresh after changing)",
        default=DEFAULT_CORNER_RADIUS_MM,
        min=0.2,
        soft_min=0.5,
        soft_max=8.0,
        max=25.0,
        precision=2,
        step=10,
        update=_on_object_flat_df_dirty,
    )
    flat_cutting_order: EnumProperty(
        name="Cutting Order",
        description="Step-over cutting sequence: Outside-In or Inside-Out (later passes overwrite earlier passes; Inside-Out starts from a neat regularized core)",
        items=_CUTTING_ORDER_ITEMS,
        default=DEFAULT_CUTTING_ORDER,
        update=_on_object_flat_update,
    )
    flat_outer_finish_passes: IntProperty(
        name="Outer Finish Passes",
        description="Number of outer contour passes wrapping bosses/holes that overwrite the regularized inner core in Inside-Out mode (0 = pure boundary offset)",
        default=DEFAULT_OUTER_FINISH_PASSES,
        min=0,
        max=8,
        update=_on_object_flat_update,
    )
    flat_parallel_angle: FloatProperty(
        name="Path Angle (°)",
        description="Travel angle for Parallel, Face Mill, and Trochoidal modes (degrees)",
        default=0.0,
        min=-180.0,
        max=180.0,
        precision=2,
        step=100,
        update=_on_object_flat_update,
    )
    flat_spiral_offset_x: FloatProperty(
        name="Center Offset X (mm)",
        description="Spiral origin X offset in local plane coordinates (mm)",
        default=0.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=2,
        step=50,
        update=_on_object_flat_update,
    )
    flat_spiral_offset_y: FloatProperty(
        name="Center Offset Y (mm)",
        description="Spiral origin Y offset in local plane coordinates (mm)",
        default=0.0,
        soft_min=-100.0,
        soft_max=100.0,
        precision=2,
        step=50,
        update=_on_object_flat_update,
    )
    flat_cutter_diameter_mm: FloatProperty(
        name="Cutter Diameter (mm)",
        description="Physical cutter diameter controlling sweep arc radius and lane width (mm)",
        default=DEFAULT_CUTTER_DIAMETER_MM,
        min=1.0,
        soft_min=3.0,
        soft_max=80.0,
        max=300.0,
        precision=2,
        step=50,
        update=_on_object_flat_update,
    )
    flat_feed_pitch_mm: FloatProperty(
        name="Feed per Rev (mm)",
        description="Spacing between sweeping arcs per spindle revolution in Face Mill mode (mm)",
        default=DEFAULT_FEED_PITCH_MM,
        min=0.04,
        soft_min=0.08,
        soft_max=3.0,
        max=20.0,
        precision=2,
        step=2,
        update=_on_object_flat_update,
    )
    flat_trailing_crosshatch: FloatProperty(
        name="Trailing Crosshatch",
        description="Back-cutting trailing-edge crosshatch overlap from slight spindle tram tilt",
        default=DEFAULT_TRAILING_CROSSHATCH,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_flat_update,
    )
    flat_group_resolution: EnumProperty(
        name="Group Resolution",
        description="Baked 2D signed distance field texture resolution per planar group",
        items=_RESOLUTION_ITEMS,
        default=DEFAULT_GROUP_RESOLUTION,
    )
    flat_corner_smooth_mm: FloatProperty(
        name="Corner Smoothing (mm)",
        description="HSM corner-rounding radius for contour offsets (click Update after changing)",
        default=DEFAULT_CORNER_SMOOTH_MM,
        min=0.0,
        soft_min=0.0,
        soft_max=3.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_object_flat_df_dirty,
    )
    flat_stepover_mm: FloatProperty(
        name="Stepover (mm)",
        description="Physical spacing between adjacent CNC toolpath passes (mm)",
        default=DEFAULT_STEPOVER_MM,
        min=0.05,
        soft_min=0.10,
        soft_max=10.0,
        max=50.0,
        precision=2,
        step=5,
        update=_on_object_flat_update,
    )
    flat_scallop_height_um: FloatProperty(
        name="Scallop Height (µm)",
        description="Cusp ridge height remaining between adjacent toolpath passes (µm)",
        default=DEFAULT_SCALLOP_HEIGHT_UM,
        min=0.0,
        soft_min=0.0,
        soft_max=300.0,
        max=2000.0,
        precision=2,
        step=100,
        update=_on_object_flat_update,
    )
    flat_normal_strength: FloatProperty(
        name="Normal Strength",
        description="Overall bump/normal intensity multiplier",
        default=DEFAULT_NORMAL_STRENGTH,
        min=0.0,
        soft_min=0.0,
        soft_max=3.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_object_flat_update,
    )
    flat_cutter_bluntness: FloatProperty(
        name="Cutter Bluntness",
        description="Cross-sectional ridge curvature (2.0 = standard parabolic cusp)",
        default=DEFAULT_CUTTER_BLUNTNESS,
        min=0.15,
        soft_min=0.5,
        soft_max=5.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_object_flat_update,
    )
    flat_realism: FloatProperty(
        name="Toolmark Realism",
        description="Realism of per-pass depth/sheen variation and per-tooth runout (no blotchy noise)",
        default=DEFAULT_REALISM,
        min=0.0,
        max=1.0,
        precision=2,
        step=1,
        update=_on_object_flat_update,
    )
    flat_anisotropy: FloatProperty(
        name="Path Anisotropy",
        description="Anisotropic brushed metallic sheen aligned strictly along the 3D cutter travel direction",
        default=DEFAULT_POCKET_ANISOTROPY,
        min=0.0,
        max=0.95,
        precision=2,
        step=2,
        update=_on_object_flat_update,
    )
    flat_feed_arc_strength: FloatProperty(
        name="Bottom Feed Arcs",
        description="Strength of orthogonal non-circular cycloidal bottom-cutter micro-milling arcs (works across all 5 pocket modes)",
        default=DEFAULT_FEED_ARC_STRENGTH,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_flat_update,
    )
    flat_feed_per_tooth_mm: FloatProperty(
        name="Feed / RPM (mm/tooth)",
        description="Ratio of feed rate to spindle RPM (feed per tooth fz): smaller = denser arcs, larger = wider & more skewed cycloids",
        default=DEFAULT_FEED_PER_TOOTH_MM,
        min=0.02,
        soft_min=0.06,
        soft_max=1.20,
        max=5.0,
        precision=2,
        step=1,
        update=_on_object_flat_update,
    )
    flat_junction_mark_strength: FloatProperty(
        name="Junction Mark",
        description="Independent control for toolpath convergence / retract marks along medial-axis junctions (0 = completely clean)",
        default=DEFAULT_JUNCTION_MARK_STRENGTH,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_flat_update,
    )
    flat_roughness_gain: FloatProperty(
        name="Roughness Gain",
        description="Signed roughness offset added to blade-swept areas (negative = shinier burnished floor, positive = rougher matte cut)",
        default=DEFAULT_ROUGHNESS_GAIN,
        min=-0.50,
        soft_min=-0.30,
        soft_max=0.30,
        max=0.50,
        precision=3,
        step=1,
        update=_on_object_flat_update,
    )
    flat_roughness_gain_weight: FloatProperty(
        name="Roughness Gain Weight",
        description="Contrast weight separating blade-swept troughs from residual cusp ridges on both main toolpaths and feed arcs (0 = uniform, 1 = sharp trough isolation)",
        default=DEFAULT_ROUGHNESS_GAIN_WEIGHT,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_flat_update,
    )

    # =====================================================================
    # 3. Sidewall (`侧壁` / `_竖纹`) — Per-Object Parameters
    # =====================================================================
    sidewall_axis: EnumProperty(
        name="Sidewall Axis",
        description="Spindle tool axis direction (Auto detects exact per-pocket axis automatically)",
        items=[
            ("AUTO", "Auto (Pocket Axis)", "Automatically detect each sidewall island's exact spindle axis", "", 6),
            ("+Z", "+Z", "+Z", "", 0),
            ("-Z", "-Z", "-Z", "", 1),
            ("+X", "+X", "+X", "", 2),
            ("-X", "-X", "-X", "", 3),
            ("+Y", "+Y", "+Y", "", 4),
            ("-Y", "-Y", "-Y", "", 5),
        ],
        default=DEFAULT_SIDEWALL_AXIS,
        update=_on_object_sidewall_axis_update,
    )
    macro_band_width_mm: FloatProperty(
        name="Macro Band Width (mm)",
        description="Width of vertical CNC contour interpolation facets along sidewalls (mm)",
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
        name="Facet Deflection (°)",
        description="Normal tilt angle of vertical macro facets around the tool axis (degrees)",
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
        name="Fine Flute Pitch (mm)",
        description="Horizontal spacing of peripheral endmill flute feed marks (mm)",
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
        name="Fine Flute Height (µm)",
        description="Microscopic relief height of peripheral flute marks (µm)",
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
        name="Sidewall Strength",
        description="Combined macro-facet and fine-flute normal intensity on sidewalls",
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
        name="Reflection Boost",
        description="Enhances metallic anisotropy and facet gloss contrast along sidewalls",
        default=DEFAULT_SIDEWALL_REFLECT_BOOST,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_sidewall_param_update,
    )
    stepdown_mm: FloatProperty(
        name="Z Step-Down (mm)",
        description="Axial Z-level depth step between multi-pass sidewall cuts (mm)",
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
        name="Z Step-Down Strength",
        description="Intensity of horizontal axial depth-cut witness lines (0 = single full-depth pass)",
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
        name="Flute Helix Angle (°)",
        description="Diagonal chatter tilt angle from helical endmill flutes (0° = purely vertical)",
        default=DEFAULT_FLUTE_HELIX_DEG,
        min=-45.0,
        max=45.0,
        precision=1,
        step=100,
        update=_on_object_sidewall_param_update,
    )
    sidewall_roughness_gain: FloatProperty(
        name="Roughness Gain",
        description="Signed roughness offset added to blade-swept areas (negative = shinier burnished wall, positive = rougher matte cut)",
        default=DEFAULT_ROUGHNESS_GAIN,
        min=-0.50,
        soft_min=-0.30,
        soft_max=0.30,
        max=0.50,
        precision=3,
        step=1,
        update=_on_object_sidewall_param_update,
    )
    sidewall_roughness_gain_weight: FloatProperty(
        name="Roughness Gain Weight",
        description="Contrast weight separating blade-swept troughs from flute & Z-stepdown cusp ridges (0 = uniform, 1 = sharp trough isolation)",
        default=DEFAULT_ROUGHNESS_GAIN_WEIGHT,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_sidewall_param_update,
    )

    # =====================================================================
    # 4. Fillet (`圆角` / `_圆角`) — Per-Object Parameters
    # =====================================================================
    fillet_mode: EnumProperty(
        name="Fillet Mode",
        description="Machining strategy for rounded fillet surfaces",
        items=[
            (FILLET_MODE_BALL_NOSE, "Ball-Nose Flowline", "Parallel ball-nose endmill step-over scallop passes along the fillet"),
            (FILLET_MODE_FORM_CUTTER, "Form Radius Cutter", "Single-pass corner-rounding cutter with transverse flute ticks & polish streaks"),
        ],
        default=DEFAULT_FILLET_MODE,
        update=_on_object_fillet_update,
    )
    fillet_swap_uv: BoolProperty(
        name="Swap Path Direction",
        description="Toggle between along-fillet flowline passes and cross-arc raster passes",
        default=False,
        update=_on_object_fillet_update,
    )
    fillet_stepover_mm: FloatProperty(
        name="Fillet Stepover (mm)",
        description="Step-over distance between adjacent ball-nose passes across the fillet radius (mm)",
        default=DEFAULT_FILLET_STEPOVER_MM,
        min=0.02,
        soft_min=0.08,
        soft_max=2.0,
        max=20.0,
        precision=2,
        step=2,
        update=_on_object_fillet_update,
    )
    fillet_scallop_um: FloatProperty(
        name="Ball Scallop (µm)",
        description="Ball-nose cusp ridge height between passes (µm)",
        default=DEFAULT_FILLET_SCALLOP_UM,
        min=0.0,
        soft_min=0.0,
        soft_max=80.0,
        max=500.0,
        precision=2,
        step=50,
        update=_on_object_fillet_update,
    )
    fillet_bluntness: FloatProperty(
        name="Cusp Bluntness",
        description="Cross-section sharpness of ball-nose scallop cusps (2.0 = circular ball profile)",
        default=DEFAULT_FILLET_BLUNTNESS,
        min=0.2,
        soft_min=0.6,
        soft_max=4.0,
        max=8.0,
        precision=2,
        step=5,
        update=_on_object_fillet_update,
    )
    fillet_feed_strength: FloatProperty(
        name="Micro Feed Marks",
        description="Intensity of per-tooth micro-feed arcs / transverse flute chatter along the fillet",
        default=DEFAULT_FILLET_FEED_STRENGTH,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_fillet_update,
    )
    fillet_feed_pitch_mm: FloatProperty(
        name="Feed / RPM (mm/tooth)",
        description="Feed-per-tooth pitch along the fillet sweep direction (mm)",
        default=DEFAULT_FILLET_FEED_PITCH_MM,
        min=0.02,
        soft_min=0.05,
        soft_max=1.0,
        max=5.0,
        precision=2,
        step=1,
        update=_on_object_fillet_update,
    )
    fillet_normal_strength: FloatProperty(
        name="Normal Strength",
        description="Overall bump/normal intensity on fillet surfaces",
        default=DEFAULT_FILLET_NORMAL_STRENGTH,
        min=0.0,
        soft_min=0.0,
        soft_max=3.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_object_fillet_update,
    )
    fillet_anisotropy: FloatProperty(
        name="Anisotropy",
        description="Curved flowline anisotropic specular highlight strength along fillets",
        default=DEFAULT_FILLET_ANISOTROPY,
        min=0.0,
        max=0.95,
        precision=2,
        step=2,
        update=_on_object_fillet_update,
    )
    fillet_roughness_gain: FloatProperty(
        name="Roughness Gain",
        description="Signed roughness offset added to blade-swept areas on fillets (negative = shinier, positive = rougher)",
        default=DEFAULT_ROUGHNESS_GAIN,
        min=-0.50,
        soft_min=-0.30,
        soft_max=0.30,
        max=0.50,
        precision=3,
        step=1,
        update=_on_object_fillet_update,
    )
    fillet_roughness_gain_weight: FloatProperty(
        name="Roughness Gain Weight",
        description="Contrast weight separating ball-nose troughs from residual scallop & feed ridges (0 = uniform, 1 = sharp trough isolation)",
        default=DEFAULT_ROUGHNESS_GAIN_WEIGHT,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_fillet_update,
    )

    # =====================================================================
    # 5. Chamfer (`倒角` / `_倒角`) — Per-Object Parameters
    # =====================================================================
    chamfer_mode: EnumProperty(
        name="Chamfer Mode",
        description="Machining strategy for chamfered bevels and countersinks",
        items=[
            (CHAMFER_MODE_SINGLE, "Single-Pass Chamfer", "Standard single-pass 45° chamfer mill with helical flute marks & rail streaks"),
            (CHAMFER_MODE_MULTI, "Multi-Pass Stepped", "Wide bevel cut in multiple parallel step-over passes"),
        ],
        default=DEFAULT_CHAMFER_MODE,
        update=_on_object_chamfer_update,
    )
    chamfer_flip_angle: BoolProperty(
        name="Flip Helix Direction",
        description="Reverse the diagonal direction of helical chamfer-mill flute marks",
        default=False,
        update=_on_object_chamfer_update,
    )
    chamfer_stepover_mm: FloatProperty(
        name="Chamfer Stepover (mm)",
        description="Step width between parallel passes in Multi-Pass chamfer mode (mm)",
        default=DEFAULT_CHAMFER_STEPOVER_MM,
        min=0.05,
        soft_min=0.10,
        soft_max=2.5,
        max=20.0,
        precision=2,
        step=5,
        update=_on_object_chamfer_update,
    )
    chamfer_flute_spacing_mm: FloatProperty(
        name="Flute Feed Pitch (mm)",
        description="Spacing between per-tooth diagonal chamfer-mill feed ridges along the bevel (mm)",
        default=DEFAULT_CHAMFER_FLUTE_SPACING_MM,
        min=0.01,
        soft_min=0.04,
        soft_max=1.0,
        max=10.0,
        precision=2,
        step=1,
        update=_on_object_chamfer_update,
    )
    chamfer_flute_height_um: FloatProperty(
        name="Flute Mark Height (µm)",
        description="Relief depth of chamfer cutter flute marks (µm)",
        default=DEFAULT_CHAMFER_FLUTE_HEIGHT_UM,
        min=0.0,
        soft_min=0.0,
        soft_max=15.0,
        max=200.0,
        precision=2,
        step=10,
        update=_on_object_chamfer_update,
    )
    chamfer_helix_deg: FloatProperty(
        name="Flute Helix Angle (°)",
        description="Tilt angle of chamfer-mill cutting-edge marks across the bevel width (degrees)",
        default=DEFAULT_CHAMFER_HELIX_DEG,
        min=-65.0,
        max=65.0,
        precision=1,
        step=100,
        update=_on_object_chamfer_update,
    )
    chamfer_edge_groove: FloatProperty(
        name="Longitudinal Edge Marks",
        description="Fine cutting-edge witness streaks running strictly parallel to the chamfer rail",
        default=DEFAULT_CHAMFER_EDGE_GROOVE,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_chamfer_update,
    )
    chamfer_normal_strength: FloatProperty(
        name="Normal Strength",
        description="Overall bump/normal intensity on chamfer surfaces",
        default=DEFAULT_CHAMFER_NORMAL_STRENGTH,
        min=0.0,
        soft_min=0.0,
        soft_max=3.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_object_chamfer_update,
    )
    chamfer_anisotropy: FloatProperty(
        name="Anisotropy",
        description="Bright brushed anisotropic metallic highlight along the chamfer rail",
        default=DEFAULT_CHAMFER_ANISOTROPY,
        min=0.0,
        max=0.95,
        precision=2,
        step=2,
        update=_on_object_chamfer_update,
    )
    chamfer_roughness_gain: FloatProperty(
        name="Roughness Gain",
        description="Signed roughness offset added to blade-swept areas on chamfers (negative = shinier, positive = rougher)",
        default=DEFAULT_ROUGHNESS_GAIN,
        min=-0.50,
        soft_min=-0.30,
        soft_max=0.30,
        max=0.50,
        precision=3,
        step=1,
        update=_on_object_chamfer_update,
    )
    chamfer_roughness_gain_weight: FloatProperty(
        name="Roughness Gain Weight",
        description="Contrast weight separating flute-swept bevel areas from residual flute & step ridges (0 = uniform, 1 = sharp isolation)",
        default=DEFAULT_ROUGHNESS_GAIN_WEIGHT,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_chamfer_update,
    )

    # =====================================================================
    # 6. Decorative Finish (`装饰面` / `_装饰`) — Horological & Artistic CNC
    # =====================================================================
    decorative_mode: EnumProperty(
        name="Decorative Pattern",
        description="Artistic CNC / haute horlogerie surface decoration pattern",
        items=_DECORATIVE_MODE_ITEMS,
        default=DEFAULT_DECORATIVE_MODE,
        update=_on_object_decorative_update,
    )
    decorative_circular: BoolProperty(
        name="Circular Layout",
        description="Arrange pattern radially around center (concentric watch-plate Perlage, circular Geneva rotor, or solar guilloché)",
        default=DEFAULT_DECORATIVE_CIRCULAR,
        update=_on_object_decorative_update,
    )
    decorative_angle: FloatProperty(
        name="Pattern Angle (°)",
        description="In-plane orientation angle of the decorative pattern (degrees)",
        default=DEFAULT_DECORATIVE_ANGLE_DEG,
        min=-180.0,
        max=180.0,
        precision=1,
        step=100,
        update=_on_object_decorative_update,
    )
    decorative_offset_x: FloatProperty(
        name="Center Offset X (mm)",
        description="Pattern center X offset in physical local millimeters (0 = auto island centroid)",
        default=DEFAULT_DECORATIVE_OFFSET_X_MM,
        soft_min=-100.0,
        soft_max=100.0,
        precision=2,
        step=50,
        update=_on_object_decorative_update,
    )
    decorative_offset_y: FloatProperty(
        name="Center Offset Y (mm)",
        description="Pattern center Y offset in physical local millimeters (0 = auto island centroid)",
        default=DEFAULT_DECORATIVE_OFFSET_Y_MM,
        soft_min=-100.0,
        soft_max=100.0,
        precision=2,
        step=50,
        update=_on_object_decorative_update,
    )
    decorative_pattern_size_mm: FloatProperty(
        name="Pattern Scale (mm)",
        description="Primary motif dimension: perlage/fan diameter, Geneva stripe width, wave wavelength, or hobnail pitch (mm)",
        default=DEFAULT_DECORATIVE_PATTERN_SIZE_MM,
        min=0.15,
        soft_min=0.40,
        soft_max=15.0,
        max=200.0,
        precision=2,
        step=10,
        update=_on_object_decorative_update,
    )
    decorative_overlap: FloatProperty(
        name="Scale Overlap",
        description="Perlage/fan scale overlap ratio, Geneva cup-wheel arc curvature, or guilloché wave amplitude",
        default=DEFAULT_DECORATIVE_OVERLAP,
        min=0.0,
        max=0.95,
        precision=2,
        step=2,
        update=_on_object_decorative_update,
    )
    decorative_phase_shift: FloatProperty(
        name="Wave Interlace",
        description="Interleaved wave phase shift (0 = flowing parallel water ripples; 0.5 = Barleycorn diamond interference)",
        default=DEFAULT_DECORATIVE_PHASE_SHIFT,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_decorative_update,
    )
    decorative_swirl_angle: FloatProperty(
        name="Swirl / Ray Angle (°)",
        description="0° = Concentric CD circles, 45° = Snailing (Colimaçonnage), 90° = Radial Sunburst (Soleillage)",
        default=DEFAULT_DECORATIVE_SWIRL_ANGLE_DEG,
        min=0.0,
        max=90.0,
        precision=1,
        step=100,
        update=_on_object_decorative_update,
    )
    decorative_groove_pitch_mm: FloatProperty(
        name="Micro-Groove Pitch (mm)",
        description="Fine spacing of abrasive micro-circles, CD rings, Geneva micro-arcs, or guilloché grooves (mm)",
        default=DEFAULT_DECORATIVE_GROOVE_PITCH_MM,
        min=0.015,
        soft_min=0.03,
        soft_max=1.20,
        max=20.0,
        precision=3,
        step=1,
        update=_on_object_decorative_update,
    )
    decorative_relief_um: FloatProperty(
        name="Relief Depth (µm)",
        description="Physical micro-topography relief depth of the decorative engraving (µm)",
        default=DEFAULT_DECORATIVE_RELIEF_UM,
        min=0.0,
        soft_min=0.0,
        soft_max=120.0,
        max=1000.0,
        precision=1,
        step=50,
        update=_on_object_decorative_update,
    )
    decorative_normal_strength: FloatProperty(
        name="Normal Strength",
        description="Overall bump/normal intensity on decorative surfaces",
        default=DEFAULT_DECORATIVE_NORMAL_STRENGTH,
        min=0.0,
        soft_min=0.0,
        soft_max=3.0,
        max=10.0,
        precision=2,
        step=5,
        update=_on_object_decorative_update,
    )
    decorative_anisotropy: FloatProperty(
        name="Decorative Anisotropy",
        description="Directional metallic luster following each swirl, stripe arc, CD circle, or wave crest",
        default=DEFAULT_DECORATIVE_ANISOTROPY,
        min=0.0,
        max=0.95,
        precision=2,
        step=2,
        update=_on_object_decorative_update,
    )
    decorative_contrast: FloatProperty(
        name="Sheen Contrast",
        description="Zero-mean per-scale / per-stripe micro-roughness and depth contrast (preserves exact base roughness)",
        default=DEFAULT_DECORATIVE_CONTRAST,
        min=0.0,
        max=1.0,
        precision=2,
        step=2,
        update=_on_object_decorative_update,
    )

    # =====================================================================
    # Per-Linked-Flat Face Group Overrides (Pocket & Flat)
    # =====================================================================
    pocket_groups: CollectionProperty(type=CNCToolpathFaceGroupItem)
    active_pocket_group_index: IntProperty(name="Active Pocket Face Group", default=0)

    flat_groups: CollectionProperty(type=CNCToolpathFaceGroupItem)
    active_flat_group_index: IntProperty(name="Active Flat Face Group", default=0)

    # =====================================================================
    # Runtime cached metadata for all 6 surface types
    # =====================================================================
    pocket_face_count: IntProperty(default=0)
    pocket_group_count: IntProperty(default=0)
    pocket_df_valid: BoolProperty(default=False)
    pocket_df_image_name: StringProperty(default="")

    flat_face_count: IntProperty(default=0)
    flat_group_count: IntProperty(default=0)
    flat_df_valid: BoolProperty(default=False)
    flat_df_image_name: StringProperty(default="")

    decorative_face_count: IntProperty(default=0)
    decorative_group_count: IntProperty(default=0)
    decorative_uv_valid: BoolProperty(default=False)

    sidewall_face_count: IntProperty(default=0)
    sidewall_group_count: IntProperty(default=0)
    sidewall_uv_valid: BoolProperty(default=False)

    fillet_face_count: IntProperty(default=0)
    fillet_group_count: IntProperty(default=0)
    fillet_uv_valid: BoolProperty(default=False)

    chamfer_face_count: IntProperty(default=0)
    chamfer_group_count: IntProperty(default=0)
    chamfer_uv_valid: BoolProperty(default=False)


CLASSES = (
    CNCToolpathSceneSettings,
    CNCToolpathFaceGroupItem,
    CNCToolpathObjectSettings,
)
