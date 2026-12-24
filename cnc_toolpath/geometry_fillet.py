# SPDX-License-Identifier: GPL-3.0-or-later
"""Fillet surface detection and continuous flowline UV unwrapping (`_圆角`)."""

from .constants import FILLET_MAT_SUFFIX, PROP_MAT_KIND, UV_FILLET
from .geometry_ribbon import unwrap_ribbon_islands


def is_fillet_material(mat):
    """Return True if material is a CNC fillet toolpath material."""
    if mat is None:
        return False
    if mat.get(PROP_MAT_KIND) == "FILLET":
        return True
    return mat.name.endswith(FILLET_MAT_SUFFIX) or (FILLET_MAT_SUFFIX + ".") in mat.name


def get_fillet_material_indices(obj):
    """Return set of material slot indices on obj that are fillet materials."""
    indices = set()
    for idx, slot in enumerate(obj.material_slots):
        if is_fillet_material(slot.material):
            indices.add(idx)
    return indices


def build_object_fillet_uvs(obj):
    """Build dedicated `CNC_Fillet_UV` coordinates (U=along fillet mm, V=across arc mm)."""
    if obj is None or obj.type != "MESH":
        return {"ok": False, "face_count": 0, "group_count": 0, "message": "Non-mesh object"}

    slots = get_fillet_material_indices(obj)
    if not slots:
        obj.cnc_toolpath.fillet_face_count = 0
        obj.cnc_toolpath.fillet_group_count = 0
        obj.cnc_toolpath.fillet_uv_valid = False
        return {"ok": True, "face_count": 0, "group_count": 0, "message": "No fillet faces"}

    res = unwrap_ribbon_islands(obj, slots, UV_FILLET)
    props = obj.cnc_toolpath
    props.fillet_face_count = res["face_count"]
    props.fillet_group_count = res["group_count"]
    props.fillet_uv_valid = res["ok"] and res["face_count"] > 0
    return res
