# SPDX-License-Identifier: GPL-3.0-or-later
"""Chamfer surface detection and continuous bevel-rail UV unwrapping (`_倒角`)."""

from .constants import CHAMFER_MAT_SUFFIX, PROP_MAT_KIND, UV_CHAMFER
from .geometry_ribbon import unwrap_ribbon_islands


def is_chamfer_material(mat):
    """Return True if material is a CNC chamfer toolpath material."""
    if mat is None:
        return False
    if mat.get(PROP_MAT_KIND) == "CHAMFER":
        return True
    return mat.name.endswith(CHAMFER_MAT_SUFFIX) or (CHAMFER_MAT_SUFFIX + ".") in mat.name


def get_chamfer_material_indices(obj):
    """Return set of material slot indices on obj that are chamfer materials."""
    indices = set()
    for idx, slot in enumerate(obj.material_slots):
        if is_chamfer_material(slot.material):
            indices.add(idx)
    return indices


def build_object_chamfer_uvs(obj):
    """Build dedicated `CNC_Chamfer_UV` coordinates (U=along chamfer edge mm, V=across bevel width mm)."""
    if obj is None or obj.type != "MESH":
        return {"ok": False, "face_count": 0, "group_count": 0, "message": "Non-mesh object"}

    slots = get_chamfer_material_indices(obj)
    if not slots:
        obj.cnc_toolpath.chamfer_face_count = 0
        obj.cnc_toolpath.chamfer_group_count = 0
        obj.cnc_toolpath.chamfer_uv_valid = False
        return {"ok": True, "face_count": 0, "group_count": 0, "message": "No chamfer faces"}

    res = unwrap_ribbon_islands(obj, slots, UV_CHAMFER)
    props = obj.cnc_toolpath
    props.chamfer_face_count = res["face_count"]
    props.chamfer_group_count = res["group_count"]
    props.chamfer_uv_valid = res["ok"] and res["face_count"] > 0
    return res
