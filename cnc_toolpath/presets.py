# SPDX-License-Identifier: GPL-3.0-or-later
"""Built-in CNC machining presets and persistent custom user preset storage (JSON)."""

import json
import os
import re

import bpy

from .constants import (
    CHAMFER_MODE_MULTI,
    CHAMFER_MODE_SINGLE,
    FILLET_MODE_BALL_NOSE,
    FILLET_MODE_FORM_CUTTER,
    POCKET_MODE_CONTOUR,
    POCKET_MODE_FACE_MILL,
    POCKET_MODE_TROCHOIDAL,
)

USER_PREFIX = "USER::"

# Module-level cache required by Blender's dynamic EnumProperty items callback to avoid GC of strings
_PRESET_ITEMS_CACHE = []

# Scene & Object fields captured when saving/applying a preset
SCENE_PRESET_FIELDS = (
    "stepover_mm",
    "scallop_height_um",
    "normal_strength",
    "cutter_bluntness",
    "realism",
    "pocket_anisotropy",
    "feed_arc_strength",
    "feed_per_tooth_mm",
    "junction_mark_strength",
    "corner_smooth_mm",
)

OBJECT_PRESET_FIELDS = (
    "pocket_mode",
    "parallel_angle",
    "spiral_offset_x",
    "spiral_offset_y",
    "cutter_diameter_mm",
    "feed_pitch_mm",
    "trailing_crosshatch",
    "macro_band_width_mm",
    "facet_deflection_deg",
    "fine_flute_spacing_mm",
    "fine_flute_height_um",
    "sidewall_strength",
    "sidewall_reflect_boost",
    "stepdown_mm",
    "stepdown_strength",
    "flute_helix_deg",
    "fillet_mode",
    "fillet_swap_uv",
    "fillet_stepover_mm",
    "fillet_scallop_um",
    "fillet_bluntness",
    "fillet_feed_strength",
    "fillet_feed_pitch_mm",
    "fillet_normal_strength",
    "fillet_anisotropy",
    "chamfer_mode",
    "chamfer_flip_angle",
    "chamfer_stepover_mm",
    "chamfer_flute_spacing_mm",
    "chamfer_flute_height_um",
    "chamfer_helix_deg",
    "chamfer_edge_groove",
    "chamfer_normal_strength",
    "chamfer_anisotropy",
)

BUILTIN_PRESETS = [
    {
        "id": "FINISH_ENDMILL",
        "name": "Precision Flat Endmill (Ra 1.6)",
        "description": "Standard aluminum pocket contour finishing with fine cycloidal arcs and tangential anisotropy",
        "scene": {
            "stepover_mm": 1.25,
            "scallop_height_um": 55.0,
            "normal_strength": 1.00,
            "cutter_bluntness": 2.00,
            "realism": 0.12,
            "pocket_anisotropy": 0.58,
            "feed_arc_strength": 0.35,
            "feed_per_tooth_mm": 0.22,
            "junction_mark_strength": 0.00,
            "corner_smooth_mm": 0.40,
        },
        "object": {
            "pocket_mode": POCKET_MODE_CONTOUR,
            "macro_band_width_mm": 3.00,
            "facet_deflection_deg": 2.20,
            "fine_flute_spacing_mm": 0.12,
            "fine_flute_height_um": 1.50,
            "sidewall_strength": 1.30,
            "sidewall_reflect_boost": 0.55,
            "stepdown_mm": 2.50,
            "stepdown_strength": 0.25,
            "flute_helix_deg": 0.0,
            "fillet_mode": FILLET_MODE_BALL_NOSE,
            "fillet_stepover_mm": 0.26,
            "fillet_scallop_um": 12.0,
            "fillet_feed_strength": 0.28,
            "fillet_feed_pitch_mm": 0.15,
            "fillet_normal_strength": 1.10,
            "fillet_anisotropy": 0.62,
            "chamfer_mode": CHAMFER_MODE_SINGLE,
            "chamfer_flute_spacing_mm": 0.13,
            "chamfer_flute_height_um": 2.20,
            "chamfer_helix_deg": 26.0,
            "chamfer_edge_groove": 0.35,
            "chamfer_normal_strength": 1.15,
            "chamfer_anisotropy": 0.68,
        },
    },
    {
        "id": "HSM_MIRROR",
        "name": "High-Speed Mirror Finish (Ra 0.8)",
        "description": "Tight stepover, ultra-low cusp height, and bright high-speed milled anisotropy",
        "scene": {
            "stepover_mm": 0.65,
            "scallop_height_um": 18.0,
            "normal_strength": 0.85,
            "cutter_bluntness": 2.40,
            "realism": 0.08,
            "pocket_anisotropy": 0.72,
            "feed_arc_strength": 0.18,
            "feed_per_tooth_mm": 0.14,
            "junction_mark_strength": 0.00,
            "corner_smooth_mm": 0.60,
        },
        "object": {
            "pocket_mode": POCKET_MODE_CONTOUR,
            "macro_band_width_mm": 4.50,
            "facet_deflection_deg": 1.20,
            "fine_flute_spacing_mm": 0.08,
            "fine_flute_height_um": 0.70,
            "sidewall_strength": 0.90,
            "sidewall_reflect_boost": 0.70,
            "stepdown_mm": 4.00,
            "stepdown_strength": 0.12,
            "flute_helix_deg": 0.0,
            "fillet_mode": FILLET_MODE_FORM_CUTTER,
            "fillet_stepover_mm": 0.14,
            "fillet_scallop_um": 5.5,
            "fillet_feed_strength": 0.16,
            "fillet_feed_pitch_mm": 0.10,
            "fillet_normal_strength": 0.85,
            "fillet_anisotropy": 0.76,
            "chamfer_mode": CHAMFER_MODE_SINGLE,
            "chamfer_flute_spacing_mm": 0.09,
            "chamfer_flute_height_um": 1.10,
            "chamfer_helix_deg": 22.0,
            "chamfer_edge_groove": 0.22,
            "chamfer_normal_strength": 0.85,
            "chamfer_anisotropy": 0.78,
        },
    },
    {
        "id": "FACE_MILL",
        "name": "Face Mill Crosshatch (Fly Cutter)",
        "description": "Wide face-mill sweeping arcs with trailing-edge crosshatch overlap",
        "scene": {
            "stepover_mm": 1.50,
            "scallop_height_um": 42.0,
            "normal_strength": 1.00,
            "cutter_bluntness": 1.90,
            "realism": 0.14,
            "pocket_anisotropy": 0.68,
            "feed_arc_strength": 0.20,
            "feed_per_tooth_mm": 0.25,
            "junction_mark_strength": 0.00,
        },
        "object": {
            "pocket_mode": POCKET_MODE_FACE_MILL,
            "cutter_diameter_mm": 28.0,
            "feed_pitch_mm": 0.42,
            "trailing_crosshatch": 0.45,
        },
    },
    {
        "id": "TROCHOIDAL_ROUGH",
        "name": "Trochoidal HSM Clearing",
        "description": "Dynamic high-speed crescent clearing passes with orthogonal flute arcs",
        "scene": {
            "stepover_mm": 1.40,
            "scallop_height_um": 95.0,
            "normal_strength": 1.15,
            "cutter_bluntness": 1.75,
            "realism": 0.22,
            "pocket_anisotropy": 0.50,
            "feed_arc_strength": 0.48,
            "feed_per_tooth_mm": 0.28,
            "junction_mark_strength": 0.00,
        },
        "object": {
            "pocket_mode": POCKET_MODE_TROCHOIDAL,
            "cutter_diameter_mm": 12.0,
        },
    },
    {
        "id": "ROUGH_HEAVY",
        "name": "Heavy Roughing (Ra 6.3)",
        "description": "Wide stepover, pronounced ridges, helical chatter, and clear Z-stepdown lines",
        "scene": {
            "stepover_mm": 2.40,
            "scallop_height_um": 145.0,
            "normal_strength": 1.25,
            "cutter_bluntness": 1.65,
            "realism": 0.30,
            "pocket_anisotropy": 0.42,
            "feed_arc_strength": 0.65,
            "feed_per_tooth_mm": 0.38,
            "junction_mark_strength": 0.25,
            "corner_smooth_mm": 0.0,
        },
        "object": {
            "pocket_mode": POCKET_MODE_CONTOUR,
            "macro_band_width_mm": 2.20,
            "facet_deflection_deg": 3.40,
            "fine_flute_spacing_mm": 0.22,
            "fine_flute_height_um": 3.50,
            "sidewall_strength": 1.65,
            "sidewall_reflect_boost": 0.45,
            "stepdown_mm": 1.80,
            "stepdown_strength": 0.55,
            "flute_helix_deg": 24.0,
            "fillet_mode": FILLET_MODE_BALL_NOSE,
            "fillet_stepover_mm": 0.55,
            "fillet_scallop_um": 38.0,
            "fillet_feed_strength": 0.50,
            "fillet_feed_pitch_mm": 0.30,
            "fillet_normal_strength": 1.45,
            "chamfer_mode": CHAMFER_MODE_MULTI,
            "chamfer_stepover_mm": 0.45,
            "chamfer_flute_spacing_mm": 0.22,
            "chamfer_flute_height_um": 4.20,
            "chamfer_helix_deg": 32.0,
            "chamfer_edge_groove": 0.55,
            "chamfer_normal_strength": 1.45,
        },
    },
    {
        "id": "SIDEWALL_DEEP",
        "name": "Deep-Pocket Sidewall & Z-Steps",
        "description": "Crisp vertical cutter facets paired with axial multi-depth Z-level witness lines",
        "scene": {},
        "object": {
            "macro_band_width_mm": 2.80,
            "facet_deflection_deg": 2.80,
            "fine_flute_spacing_mm": 0.11,
            "fine_flute_height_um": 1.90,
            "sidewall_strength": 1.45,
            "sidewall_reflect_boost": 0.62,
            "stepdown_mm": 2.00,
            "stepdown_strength": 0.48,
            "flute_helix_deg": 12.0,
        },
    },
    {
        "id": "BALLNOSE_FILLET",
        "name": "Ball-Nose 3D Fillet & Chamfer",
        "description": "Distinct 0.25 mm ball-nose scallop cusps on fillets and crisp helical bevel marks",
        "scene": {},
        "object": {
            "fillet_mode": FILLET_MODE_BALL_NOSE,
            "fillet_stepover_mm": 0.25,
            "fillet_scallop_um": 18.0,
            "fillet_bluntness": 2.00,
            "fillet_feed_strength": 0.35,
            "fillet_feed_pitch_mm": 0.16,
            "fillet_normal_strength": 1.25,
            "fillet_anisotropy": 0.64,
            "chamfer_mode": CHAMFER_MODE_SINGLE,
            "chamfer_flute_spacing_mm": 0.14,
            "chamfer_flute_height_um": 2.80,
            "chamfer_helix_deg": 28.0,
            "chamfer_edge_groove": 0.40,
            "chamfer_normal_strength": 1.25,
            "chamfer_anisotropy": 0.70,
            "stepdown_mm": 0.25,
            "stepdown_strength": 0.90,
        },
    },
]


def _get_presets_filepath():
    """Return a persistent writable JSON path for custom user presets."""
    try:
        cfg_dir = bpy.utils.user_resource("CONFIG", path="cnc_toolpath", create=False)
        if cfg_dir:
            os.makedirs(cfg_dir, exist_ok=True)
            if os.path.isdir(cfg_dir):
                return os.path.join(cfg_dir, "custom_presets.json")
    except Exception:
        pass
    fallback_dir = os.path.join(bpy.app.tempdir, "cnc_toolpath_presets")
    os.makedirs(fallback_dir, exist_ok=True)
    return os.path.join(fallback_dir, "custom_presets.json")


def load_custom_presets():
    """Load list of custom preset dicts from JSON file (returns [] if none)."""
    path = _get_presets_filepath()
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return [p for p in data if isinstance(p, dict) and p.get("id") and p.get("name")]
    except Exception:
        pass
    return []


def _write_custom_presets(presets_list):
    path = _get_presets_filepath()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(presets_list, f, ensure_ascii=False, indent=2)


def is_custom_preset(preset_id):
    return isinstance(preset_id, str) and preset_id.startswith(USER_PREFIX)


def _slugify(name):
    cleaned = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff\u3040-\u30ff]+", "_", name.strip()).strip("_")
    return cleaned or "custom"


def capture_current_preset(scene, obj, preset_name):
    """Capture current scene + active object CNC parameters into a custom preset dict."""
    sp = scene.cnc_toolpath
    scene_data = {k: getattr(sp, k) for k in SCENE_PRESET_FIELDS if hasattr(sp, k)}
    obj_data = {}
    if obj is not None and obj.type == "MESH" and hasattr(obj, "cnc_toolpath"):
        op = obj.cnc_toolpath
        obj_data = {k: getattr(op, k) for k in OBJECT_PRESET_FIELDS if hasattr(op, k)}

    slug = _slugify(preset_name)
    return {
        "id": f"{USER_PREFIX}{slug}",
        "name": preset_name.strip(),
        "description": f"Custom user preset: {preset_name.strip()}",
        "scene": scene_data,
        "object": obj_data,
    }


def save_custom_preset(scene, obj, preset_name):
    """Save or overwrite a custom preset by name; returns its preset_id."""
    entry = capture_current_preset(scene, obj, preset_name)
    presets = load_custom_presets()
    replaced = False
    for idx, item in enumerate(presets):
        if item.get("id") == entry["id"] or item.get("name") == entry["name"]:
            entry["id"] = item.get("id", entry["id"])
            presets[idx] = entry
            replaced = True
            break
    if not replaced:
        presets.append(entry)
    _write_custom_presets(presets)
    return entry["id"]


def delete_custom_preset(preset_id):
    """Delete a saved custom preset by id; returns True if deleted."""
    if not is_custom_preset(preset_id):
        return False
    presets = load_custom_presets()
    new_list = [p for p in presets if p.get("id") != preset_id]
    if len(new_list) == len(presets):
        return False
    _write_custom_presets(new_list)
    return True


def find_preset_by_id(preset_id):
    for p in BUILTIN_PRESETS:
        if p["id"] == preset_id:
            return p
    for p in load_custom_presets():
        if p.get("id") == preset_id:
            return p
    return None


def get_preset_enum_items(self, context):
    """Dynamic EnumProperty callback combining built-in and custom user presets."""
    global _PRESET_ITEMS_CACHE
    items = []
    for p in BUILTIN_PRESETS:
        items.append((p["id"], p["name"], p["description"]))

    customs = load_custom_presets()
    if customs:
        items.append(("", "Custom Presets", ""))
        for p in customs:
            items.append((
                p["id"],
                f"★ {p['name']}",
                p.get("description", ""),
            ))

    _PRESET_ITEMS_CACHE = items
    return _PRESET_ITEMS_CACHE
