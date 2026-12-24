# SPDX-License-Identifier: GPL-3.0-or-later
"""Sidewall connected-island grouping, per-island spindle-axis auto-detection, and continuous arc-length UVs."""

from collections import deque

import bmesh
import numpy as np
from mathutils import Vector

from .constants import (
    ATTR_SIDEWALL_AXIS,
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


def _scaled_face_normal_and_area(face, scale_xyz):
    verts_s = [_scaled_pos(v.co, scale_xyz) for v in face.verts]
    if len(verts_s) >= 3:
        v0 = verts_s[0]
        acc = Vector((0.0, 0.0, 0.0))
        for i in range(1, len(verts_s) - 1):
            acc += (verts_s[i] - v0).cross(verts_s[i + 1] - v0)
        area = 0.5 * acc.length
        if acc.length > 1e-12:
            return acc.normalized(), max(area, 1e-12)
    n = Vector((face.normal.x / scale_xyz[0], face.normal.y / scale_xyz[1], face.normal.z / scale_xyz[2]))
    return (n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))), 1e-12


def _fallback_perp_axis(axis):
    ref = Vector((1.0, 0.0, 0.0)) if abs(axis.x) < 0.9 else Vector((0.0, 1.0, 0.0))
    t = ref - ref.dot(axis) * axis
    return t.normalized()


def _detect_island_spindle_axis(island, face_normals, face_areas):
    """Detect exact best-fit CNC spindle axis for a sidewall island via normal-covariance SVD.

    Every extruded pocket/boss sidewall has normals n_i perpendicular to the spindle axis a
    (n_i · a ≈ 0), so a is the unit eigenvector with minimum eigenvalue of M = sum(A_i * n_i n_i^T).
    Works seamlessly on cardinal axes (+X/-X/+Y/-Y/+Z/-Z) AND arbitrary angled 5-axis pockets!
    """
    cov = np.zeros((3, 3), dtype=np.float64)
    n_sum = Vector((0.0, 0.0, 0.0))
    for f in island:
        n = face_normals[f.index]
        a = float(face_areas[f.index])
        nv = np.array([n.x, n.y, n.z], dtype=np.float64)
        cov += a * np.outer(nv, nv)
        n_sum += n * a

    evals, evecs = np.linalg.eigh(cov)
    max_ev = max(float(evals[2]), 1e-12)

    if float(evals[1]) > 1e-3 * max_ev:
        # Curved or multi-wall island: smallest eigenvector is the unique exact spindle axis!
        ax = Vector((float(evecs[0, 0]), float(evecs[1, 0]), float(evecs[2, 0]))).normalized()
    else:
        # Single flat planar wall: pick cardinal axis most perpendicular to wall normal (prefer +Z)
        avg_n = n_sum.normalized() if n_sum.length > 1e-8 else Vector((0.0, 1.0, 0.0))
        candidates = (Vector((0.0, 0.0, 1.0)), Vector((1.0, 0.0, 0.0)), Vector((0.0, 1.0, 0.0)))
        best = min(candidates, key=lambda c: abs(avg_n.dot(c)))
        ax = best - best.dot(avg_n) * avg_n
        ax = ax.normalized() if ax.length > 1e-6 else Vector((0.0, 0.0, 1.0))

    # Snap near-exact cardinal axes (<0.25 deg) for clean numerical stability
    for cardinal in (Vector((1.0, 0.0, 0.0)), Vector((0.0, 1.0, 0.0)), Vector((0.0, 0.0, 1.0))):
        if abs(ax.dot(cardinal)) > 0.99999:
            ax = cardinal.copy()
            break

    # Deterministic canonical sign (largest-magnitude component positive)
    dom = max(range(3), key=lambda k: abs(ax[k]))
    if ax[dom] < 0.0:
        ax = -ax
    return ax.normalized()


def _to_unscaled_object_axis(axis_scaled, scale_xyz):
    """Convert scaled-space unit axis to object-space vector so M_world @ v aligns with world spindle axis."""
    v = Vector((
        axis_scaled.x / scale_xyz[0],
        axis_scaled.y / scale_xyz[1],
        axis_scaled.z / scale_xyz[2],
    ))
    return v.normalized() if v.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def build_object_sidewall_uvs(obj):
    """Build dedicated `CNC_Sidewall_UV` coordinates and `CNC_Sidewall_Axis` object-space vectors.

    UV convention (in physical millimeters):
        U = coordinate along the island's spindle tool axis (`p · axis * 1000`).
        V = continuous unwrapped horizontal arc-length around each connected
            sidewall island perpendicular to the tool axis (in millimeters).

    Also writes `CNC_Sidewall_Axis` (CORNER FLOAT_VECTOR) so the shader projects the exact
    3D World-Space spindle axis orthogonally onto every shading normal — 100% immune to
    MikkTSpace UV-winding flips, object rotation, non-uniform scale, and curved corner seams!

    Returns dict: ok, face_count, group_count, message.
    """
    if obj is None or obj.type != "MESH":
        return {"ok": False, "face_count": 0, "group_count": 0, "message": "非网格物体"}

    sw_slots = get_sidewall_material_indices(obj)
    mesh = obj.data
    scale_xyz = _safe_scale(obj)
    axis_key = obj.cnc_toolpath.sidewall_axis
    use_auto = (axis_key == "AUTO")
    manual_axis = Vector(SIDEWALL_AXIS_VECTORS.get(axis_key, (0.0, 0.0, 1.0))).normalized()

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

    # Precompute scaled positions, face normals, and areas
    vert_pos = {}
    face_normals = {}
    face_areas = {}
    for f in sw_faces:
        n_f, a_f = _scaled_face_normal_and_area(f, scale_xyz)
        face_normals[f.index] = n_f
        face_areas[f.index] = a_f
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

    face_axis_obj = {}  # face.index -> unscaled object-space axis tuple (ax, ay, az)

    # Unwrap each island with continuous arc-length V, tool-axis U (mm), and exact 3D axis vector
    for island in islands:
        axis = _detect_island_spindle_axis(island, face_normals, face_areas) if use_auto else manual_axis
        fallback_t = _fallback_perp_axis(axis)
        axis_obj = _to_unscaled_object_axis(axis, scale_xyz)
        axis_tuple = (float(axis_obj.x), float(axis_obj.y), float(axis_obj.z))

        # Seed on the largest face most perpendicular to the tool axis (keeps seams off small corner triangles!)
        def _seed_score(face):
            perp = face_normals[face.index].cross(axis).length
            return (perp ** 2) * (face_areas[face.index] ** 0.35)

        seed = max(island, key=_seed_score)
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
                    n_nb = face_normals[nb.index]
                    # Parallel-transport cur_t into nb's tangent plane as continuous reference
                    cur_t_proj = cur_t - cur_t.dot(n_nb) * n_nb
                    cur_t_ref = cur_t_proj.normalized() if cur_t_proj.length > 1e-4 else cur_t

                    nb_cross = n_nb.cross(axis)
                    if nb_cross.length > 0.35:
                        nb_t = nb_cross.normalized()
                        # Never let nb_t flip 180 deg across a pole or winding seam!
                        if nb_t.dot(cur_t_ref) < 0.0:
                            nb_t = -nb_t
                    else:
                        # Near-pole face (e.g. manual axis perpendicular to face): smooth parallel transport!
                        nb_t = cur_t_ref.copy()

                    face_t[nb.index] = nb_t

                    # Shared vertices along connecting edge(s)
                    shared = [v.index for v in nb.verts if v.index in cur_s]
                    if shared:
                        offsets = [
                            cur_s[vi] - (vert_pos[vi].dot(nb_t) * 1000.0)
                            for vi in shared
                        ]
                        s_offset = sum(offsets) / len(offsets)
                        nb_s = {}
                        for v in nb.verts:
                            if v.index in cur_s:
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

        # Write UVs per loop and record exact object-space axis for every face in this island
        for f in island:
            face_axis_obj[f.index] = axis_tuple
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

    # Write exact per-corner object-space spindle axis attribute (`CNC_Sidewall_Axis`)
    attr = mesh.attributes.get(ATTR_SIDEWALL_AXIS)
    if attr is None or attr.data_type != "FLOAT_VECTOR" or attr.domain != "CORNER":
        if attr is not None:
            mesh.attributes.remove(attr)
        attr = mesh.attributes.new(name=ATTR_SIDEWALL_AXIS, type="FLOAT_VECTOR", domain="CORNER")

    n_loops = len(mesh.loops)
    axis_flat = np.zeros((n_loops, 3), dtype=np.float32)
    for poly in mesh.polygons:
        ax_t = face_axis_obj.get(poly.index)
        if ax_t is not None:
            s0 = poly.loop_start
            s1 = s0 + poly.loop_total
            axis_flat[s0:s1, 0] = ax_t[0]
            axis_flat[s0:s1, 1] = ax_t[1]
            axis_flat[s0:s1, 2] = ax_t[2]
    attr.data.foreach_set("vector", axis_flat.ravel())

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
