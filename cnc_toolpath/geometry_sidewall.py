# SPDX-License-Identifier: GPL-3.0-or-later
"""Sidewall connected-island grouping and arc-length coordinate unwrapping for CNC vertical marks."""

from collections import deque

import bmesh
from mathutils import Vector

from .constants import (
    PROP_MAT_KIND,
    SIDEWALL_AXIS_VECTORS,
    SIDEWALL_MAT_SUFFIX,
    UV_SIDEWALL,
)


def is_sidewall_material(mat):
    """Return True if material is a CNC sidewall vertical-mark material."""
    if mat is None:
        return False
    if mat.get(PROP_MAT_KIND) == "SIDEWALL":
        return True
    return mat.name.endswith(SIDEWALL_MAT_SUFFIX) or (SIDEWALL_MAT_SUFFIX + ".") in mat.name


def get_sidewall_material_indices(obj):
    """Return set of material slot indices on obj that are sidewall materials."""
    indices = set()
    for idx, slot in enumerate(obj.material_slots):
        if is_sidewall_material(slot.material):
            indices.add(idx)
    return indices


def _safe_scale(obj):
    sx = abs(obj.scale.x) if abs(obj.scale.x) > 1e-6 else 1.0
    sy = abs(obj.scale.y) if abs(obj.scale.y) > 1e-6 else 1.0
    sz = abs(obj.scale.z) if abs(obj.scale.z) > 1e-6 else 1.0
    return sx, sy, sz


def _scaled_pos(co, scale_xyz):
    return Vector((co.x * scale_xyz[0], co.y * scale_xyz[1], co.z * scale_xyz[2]))


def _scaled_face_normal(face, scale_xyz):
    verts_s = [_scaled_pos(v.co, scale_xyz) for v in face.verts]
    if len(verts_s) >= 3:
        v0 = verts_s[0]
        acc = Vector((0.0, 0.0, 0.0))
        for i in range(1, len(verts_s) - 1):
            acc += (verts_s[i] - v0).cross(verts_s[i + 1] - v0)
        if acc.length > 1e-12:
            return acc.normalized()
    n = Vector((face.normal.x / scale_xyz[0], face.normal.y / scale_xyz[1], face.normal.z / scale_xyz[2]))
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _fallback_perp_axis(axis):
    ref = Vector((1.0, 0.0, 0.0)) if abs(axis.x) < 0.9 else Vector((0.0, 1.0, 0.0))
    t = ref - ref.dot(axis) * axis
    return t.normalized()


def build_object_sidewall_uvs(obj):
    """Build dedicated `CNC_Sidewall_UV` coordinates for all `_竖纹` faces on obj.

    UV convention (in physical millimeters):
        U = coordinate along the chosen tool axis (`p · axis * 1000`),
            so `ShaderNodeTangent(direction_type='UV_MAP', uv_map=CNC_Sidewall_UV)`
            points directly along the tool axis (`侧壁刀轴方向切线`).
        V = continuous unwrapped horizontal arc-length around each connected
            sidewall island perpendicular to the tool axis (in millimeters).

    Returns dict: ok, face_count, group_count, message.
    """
    if obj is None or obj.type != "MESH":
        return {"ok": False, "face_count": 0, "group_count": 0, "message": "非网格物体"}

    sw_slots = get_sidewall_material_indices(obj)
    mesh = obj.data
    scale_xyz = _safe_scale(obj)
    axis_key = obj.cnc_toolpath.sidewall_axis
    axis = Vector(SIDEWALL_AXIS_VECTORS.get(axis_key, (0.0, 0.0, 1.0))).normalized()
    fallback_t = _fallback_perp_axis(axis)

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()

    sw_faces = [f for f in bm.faces if f.material_index in sw_slots]
    if not sw_faces:
        bm.free()
        obj.cnc_toolpath.sidewall_face_count = 0
        obj.cnc_toolpath.sidewall_group_count = 0
        obj.cnc_toolpath.sidewall_uv_valid = False
        return {"ok": True, "face_count": 0, "group_count": 0, "message": "无侧壁竖纹面"}

    sw_set = set(f.index for f in sw_faces)

    # Precompute scaled positions for vertices on sidewall faces
    vert_pos = {}
    face_normals = {}
    for f in sw_faces:
        face_normals[f.index] = _scaled_face_normal(f, scale_xyz)
        for v in f.verts:
            if v.index not in vert_pos:
                vert_pos[v.index] = _scaled_pos(v.co, scale_xyz)

    # Partition sidewall faces into edge-connected islands ("组")
    visited_islands = set()
    islands = []
    for f in sw_faces:
        if f.index in visited_islands:
            continue
        island = []
        queue = deque([f])
        visited_islands.add(f.index)
        while queue:
            cur = queue.popleft()
            island.append(cur)
            for e in cur.edges:
                for nb in e.link_faces:
                    if nb.index in sw_set and nb.index not in visited_islands:
                        visited_islands.add(nb.index)
                        queue.append(nb)
        islands.append(island)

    # Ensure UV layer exists without disturbing user's active UV
    uv_layer = bm.loops.layers.uv.get(UV_SIDEWALL)
    if uv_layer is None:
        uv_layer = bm.loops.layers.uv.new(UV_SIDEWALL)

    # Unwrap each island with continuous arc-length V and tool-axis U (in mm)
    for island in islands:
        # Pick seed face whose normal is most perpendicular to the tool axis (cleanest tangent)
        def _perp_score(face):
            return face_normals[face.index].cross(axis).length

        seed = max(island, key=_perp_score)
        face_t = {}          # face.index -> unit horizontal tangent Vector
        face_vert_s = {}     # face.index -> dict{vert.index: arc_length_mm}

        seed_cross = face_normals[seed.index].cross(axis)
        t0 = seed_cross.normalized() if seed_cross.length > 1e-4 else fallback_t.copy()
        face_t[seed.index] = t0

        p0 = vert_pos[seed.verts[0].index]
        face_vert_s[seed.index] = {
            v.index: (vert_pos[v.index] - p0).dot(t0) * 1000.0
            for v in seed.verts
        }

        unwrapped = {seed.index}
        bfs = deque([seed])
        while bfs:
            cur = bfs.popleft()
            cur_s = face_vert_s[cur.index]
            cur_t = face_t[cur.index]

            for e in cur.edges:
                for nb in e.link_faces:
                    if nb.index not in sw_set or nb.index in unwrapped:
                        continue
                    # Determine neighbor horizontal tangent
                    nb_cross = face_normals[nb.index].cross(axis)
                    if nb_cross.length > 1e-4:
                        nb_t = nb_cross.normalized()
                        # Keep consistent progression if normals are opposing due to non-manifold/flipped winding
                        if face_normals[nb.index].dot(face_normals[cur.index]) < -0.5 and nb_t.dot(cur_t) < 0.0:
                            nb_t = -nb_t
                    else:
                        nb_t = cur_t.copy()

                    face_t[nb.index] = nb_t

                    # Shared vertices along connecting edge(s)
                    shared = [v.index for v in nb.verts if v.index in cur_s]
                    if shared:
                        # Compute anchor offset in mm so shared edge matches C0 seamlessly
                        offsets = [
                            cur_s[vi] - (vert_pos[vi].dot(nb_t) * 1000.0)
                            for vi in shared
                        ]
                        s_offset = sum(offsets) / len(offsets)
                        nb_s = {}
                        for v in nb.verts:
                            if v.index in cur_s:
                                # Preserve exact shared edge S so triangulated walls never tear
                                nb_s[v.index] = cur_s[v.index]
                            else:
                                nb_s[v.index] = (vert_pos[v.index].dot(nb_t) * 1000.0) + s_offset
                    else:
                        p_ref = vert_pos[nb.verts[0].index]
                        nb_s = {
                            v.index: (vert_pos[v.index] - p_ref).dot(nb_t) * 1000.0
                            for v in nb.verts
                        }

                    face_vert_s[nb.index] = nb_s
                    unwrapped.add(nb.index)
                    bfs.append(nb)

        # Write UVs per loop for this island
        for f in island:
            s_map = face_vert_s[f.index]
            for loop in f.loops:
                vi = loop.vert.index
                u_axis_mm = vert_pos[vi].dot(axis) * 1000.0
                v_arc_mm = s_map[vi]
                loop[uv_layer].uv = (u_axis_mm, v_arc_mm)

    prev_active_uv_name = mesh.uv_layers.active.name if mesh.uv_layers.active else None
    prev_render_uv_name = next((u.name for u in mesh.uv_layers if u.active_render), None)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    if prev_active_uv_name and prev_active_uv_name in mesh.uv_layers:
        mesh.uv_layers.active = mesh.uv_layers[prev_active_uv_name]
    if prev_render_uv_name and prev_render_uv_name in mesh.uv_layers:
        mesh.uv_layers[prev_render_uv_name].active_render = True

    props = obj.cnc_toolpath
    props.sidewall_face_count = len(sw_faces)
    props.sidewall_group_count = len(islands)
    props.sidewall_uv_valid = True

    return {
        "ok": True,
        "face_count": len(sw_faces),
        "group_count": len(islands),
        "message": f"竖纹坐标正常 · {len(sw_faces)} 面 · {len(islands)} 组",
    }
