# SPDX-License-Identifier: GPL-3.0-or-later
"""Physical millimeter UV projection and world-space U-basis baking for Decorative CNC surfaces (`_装饰`)."""

from collections import deque

import bmesh
import numpy as np
from mathutils import Vector

from .constants import (
    ATTR_DECORATIVE_U,
    DECORATIVE_MAT_SUFFIX,
    PROP_MAT_KIND,
    UV_DECORATIVE,
)


def is_decorative_material(mat):
    """Return True if material is a CNC decorative finish material (`_装饰`)."""
    if mat is None:
        return False
    if mat.get(PROP_MAT_KIND) == "DECORATIVE":
        return True
    return mat.name.endswith(DECORATIVE_MAT_SUFFIX) or (DECORATIVE_MAT_SUFFIX + ".") in mat.name


def get_decorative_material_indices(obj):
    """Return set of material slot indices on obj that are decorative materials."""
    indices = set()
    for idx, slot in enumerate(obj.material_slots):
        if is_decorative_material(slot.material):
            indices.add(idx)
    return indices


def _safe_scale(obj):
    sx = abs(obj.scale.x) if abs(obj.scale.x) > 1e-6 else 1.0
    sy = abs(obj.scale.y) if abs(obj.scale.y) > 1e-6 else 1.0
    sz = abs(obj.scale.z) if abs(obj.scale.z) > 1e-6 else 1.0
    return sx, sy, sz


def _scaled_pos(co, scale_xyz):
    return Vector((co.x * scale_xyz[0], co.y * scale_xyz[1], co.z * scale_xyz[2]))


def _scaled_face_normal_area_center(face, scale_xyz):
    verts_s = [_scaled_pos(v.co, scale_xyz) for v in face.verts]
    center = sum(verts_s, Vector((0.0, 0.0, 0.0))) / max(len(verts_s), 1)
    if len(verts_s) >= 3:
        v0 = verts_s[0]
        acc = Vector((0.0, 0.0, 0.0))
        for i in range(1, len(verts_s) - 1):
            acc += (verts_s[i] - v0).cross(verts_s[i + 1] - v0)
        area = 0.5 * acc.length
        if acc.length > 1e-12:
            return acc.normalized(), max(area, 1e-12), center
    n = Vector((face.normal.x / scale_xyz[0], face.normal.y / scale_xyz[1], face.normal.z / scale_xyz[2]))
    return (n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))), 1e-12, center


def _build_cardinal_plane_basis(normal):
    """Build deterministic right-handed 2D orthonormal basis (U, V) perpendicular to normal.

    Aligns U cleanly along local +X (or +Y if normal is along X) so horizontal stripes and
    angles behave intuitively on watch casebacks, plates, dials, and side faces.
    """
    n = normal.normalized()
    # Prefer world/local +X as horizontal reference; if normal aligns with X, prefer +Y
    if abs(n.x) < 0.85:
        ref_u = Vector((1.0, 0.0, 0.0))
    else:
        ref_u = Vector((0.0, 1.0, 0.0))
    u = ref_u - ref_u.dot(n) * n
    if u.length < 1e-6:
        ref_u = Vector((0.0, 0.0, 1.0))
        u = ref_u - ref_u.dot(n) * n
    u.normalize()
    v = n.cross(u).normalized()
    return u, v, n


def _to_unscaled_object_vec(vec_scaled, scale_xyz):
    v = Vector((
        vec_scaled.x / scale_xyz[0],
        vec_scaled.y / scale_xyz[1],
        vec_scaled.z / scale_xyz[2],
    ))
    return v.normalized() if v.length > 1e-8 else Vector((1.0, 0.0, 0.0))


def build_object_decorative_uvs(obj):
    """Build centroid-centered physical millimeter `CNC_Decorative_UV` & `CNC_Decorative_U` basis.

    For each connected decorative island:
      - Planar / domed / beveled islands (watch casebacks, movement plates, dials, panels):
        Projects vertices onto the island's best-fit plane centered at the area-weighted centroid
        `(0, 0)` in millimeters, so Circular CD, Sunburst, Snailing, Circular Perlage, and Solar
        Guilloché auto-center dead-on every circular component on the very first click!
      - Wrapped cylindrical rings (where opposite normals cancel out, ||avg_n|| < 0.35):
        Automatically unwraps continuously around the SVD cylinder axis in millimeters `(arc_mm, axis_mm)`.
      - Writes `CNC_Decorative_U` (`CORNER FLOAT_VECTOR` attribute in unscaled Object space) so
        the shader computes an exact World-Space orthonormal tangent frame `(U_3D, V_3D = N × U_3D)`
        with zero MikkTSpace flips even on rotated or domed CAD meshes!
    """
    if obj is None or obj.type != "MESH":
        return {"ok": False, "face_count": 0, "group_count": 0, "message": "Non-mesh object"}

    dec_slots = get_decorative_material_indices(obj)
    mesh = obj.data
    scale_xyz = _safe_scale(obj)

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()

    dec_faces = [f for f in bm.faces if f.material_index in dec_slots]
    if not dec_faces:
        bm.free()
        op = obj.cnc_toolpath
        op.decorative_face_count = 0
        op.decorative_group_count = 0
        op.decorative_uv_valid = False
        return {"ok": True, "face_count": 0, "group_count": 0, "message": "No decorative faces"}

    dec_set = {f.index for f in dec_faces}
    vert_pos = {}
    face_info = {}
    for f in dec_faces:
        n_f, a_f, c_f = _scaled_face_normal_area_center(f, scale_xyz)
        face_info[f.index] = (n_f, a_f, c_f)
        for v in f.verts:
            if v.index not in vert_pos:
                vert_pos[v.index] = _scaled_pos(v.co, scale_xyz)

    # Partition into edge-connected islands
    visited = set()
    islands = []
    for f in dec_faces:
        if f.index in visited:
            continue
        island = []
        q = deque([f])
        visited.add(f.index)
        while q:
            cur = q.popleft()
            island.append(cur)
            for e in cur.edges:
                for nb in e.link_faces:
                    if nb.index in dec_set and nb.index not in visited:
                        visited.add(nb.index)
                        q.append(nb)
        islands.append(island)

    uv_layer = bm.loops.layers.uv.get(UV_DECORATIVE)
    if uv_layer is None:
        uv_layer = bm.loops.layers.uv.new(UV_DECORATIVE)

    face_u_obj = {}  # face.index -> (ux, uy, uz) in unscaled object space

    for island in islands:
        a_sum = 0.0
        n_sum = Vector((0.0, 0.0, 0.0))
        c_sum = Vector((0.0, 0.0, 0.0))
        for f in island:
            n_f, a_f, c_f = face_info[f.index]
            a_sum += a_f
            n_sum += n_f * a_f
            c_sum += c_f * a_f
        center = c_sum / max(a_sum, 1e-12)
        coherence = n_sum.length / max(a_sum, 1e-12)

        if coherence >= 0.35:
            # Planar, domed, or gently curved surface (watch caseback, dial, bridge, panel)
            u_ax, v_ax, _n_ax = _build_cardinal_plane_basis(n_sum)
            u_obj = _to_unscaled_object_vec(u_ax, scale_xyz)
            u_tuple = (float(u_obj.x), float(u_obj.y), float(u_obj.z))
            for f in island:
                face_u_obj[f.index] = u_tuple
                for loop in f.loops:
                    rel = vert_pos[loop.vert.index] - center
                    loop[uv_layer].uv = (rel.dot(u_ax) * 1000.0, rel.dot(v_ax) * 1000.0)
        else:
            # Full cylindrical / wrapped band: detect cylinder axis via SVD and unwrap continuously
            cov = np.zeros((3, 3), dtype=np.float64)
            for f in island:
                n_f, a_f, _ = face_info[f.index]
                nv = np.array([n_f.x, n_f.y, n_f.z], dtype=np.float64)
                cov += a_f * np.outer(nv, nv)
            _evals, evecs = np.linalg.eigh(cov)
            cyl_axis = Vector((float(evecs[0, 0]), float(evecs[1, 0]), float(evecs[2, 0]))).normalized()
            dom = max(range(3), key=lambda k: abs(cyl_axis[k]))
            if cyl_axis[dom] < 0.0:
                cyl_axis = -cyl_axis

            # Unwrap arc-length U around cylinder and axial coordinate V along cyl_axis
            seed = max(island, key=lambda fc: face_info[fc.index][0].cross(cyl_axis).length * (face_info[fc.index][1] ** 0.35))
            seed_cross = face_info[seed.index][0].cross(cyl_axis)
            t0 = seed_cross.normalized() if seed_cross.length > 1e-4 else _build_cardinal_plane_basis(cyl_axis)[0]
            face_t = {seed.index: t0}
            p0 = vert_pos[seed.verts[0].index]
            face_s = {seed.index: {v.index: (vert_pos[v.index] - p0).dot(t0) * 1000.0 for v in seed.verts}}
            unwrapped = {seed.index}
            bfs = deque([seed])
            while bfs:
                cur = bfs.popleft()
                cur_s = face_s[cur.index]
                cur_t = face_t[cur.index]
                for e in cur.edges:
                    for nb in e.link_faces:
                        if nb.index not in dec_set or nb.index in unwrapped:
                            continue
                        n_nb = face_info[nb.index][0]
                        c_proj = cur_t - cur_t.dot(n_nb) * n_nb
                        c_ref = c_proj.normalized() if c_proj.length > 1e-4 else cur_t
                        nb_c = n_nb.cross(cyl_axis)
                        if nb_c.length > 0.35:
                            nb_t = nb_c.normalized()
                            if nb_t.dot(c_ref) < 0.0:
                                nb_t = -nb_t
                        else:
                            nb_t = c_ref.copy()
                        face_t[nb.index] = nb_t
                        shared = [v.index for v in nb.verts if v.index in cur_s]
                        if shared:
                            off = sum(cur_s[vi] - vert_pos[vi].dot(nb_t) * 1000.0 for vi in shared) / len(shared)
                            nb_s = {
                                v.index: (cur_s[v.index] if v.index in cur_s else vert_pos[v.index].dot(nb_t) * 1000.0 + off)
                                for v in nb.verts
                            }
                        else:
                            pr = vert_pos[nb.verts[0].index]
                            nb_s = {v.index: (vert_pos[v.index] - pr).dot(nb_t) * 1000.0 for v in nb.verts}
                        face_s[nb.index] = nb_s
                        unwrapped.add(nb.index)
                        bfs.append(nb)

            for f in island:
                ft = face_t[f.index]
                u_obj = _to_unscaled_object_vec(ft, scale_xyz)
                face_u_obj[f.index] = (float(u_obj.x), float(u_obj.y), float(u_obj.z))
                s_map = face_s[f.index]
                for loop in f.loops:
                    vi = loop.vert.index
                    v_mm = (vert_pos[vi] - center).dot(cyl_axis) * 1000.0
                    loop[uv_layer].uv = (s_map[vi], v_mm)

    prev_active_uv_name = mesh.uv_layers.active.name if mesh.uv_layers.active else None
    prev_render_uv_name = next((u.name for u in mesh.uv_layers if u.active_render), None)

    bm.to_mesh(mesh)
    bm.free()

    # Write per-corner Object-space U basis attribute (`CNC_Decorative_U`)
    attr = mesh.attributes.get(ATTR_DECORATIVE_U)
    if attr is None or attr.data_type != "FLOAT_VECTOR" or attr.domain != "CORNER":
        if attr is not None:
            mesh.attributes.remove(attr)
        attr = mesh.attributes.new(name=ATTR_DECORATIVE_U, type="FLOAT_VECTOR", domain="CORNER")

    u_flat = np.zeros((len(mesh.loops), 3), dtype=np.float32)
    for poly in mesh.polygons:
        ut = face_u_obj.get(poly.index)
        if ut is not None:
            s0 = poly.loop_start
            s1 = s0 + poly.loop_total
            u_flat[s0:s1, 0] = ut[0]
            u_flat[s0:s1, 1] = ut[1]
            u_flat[s0:s1, 2] = ut[2]
    attr.data.foreach_set("vector", u_flat.ravel())

    mesh.update()

    if prev_active_uv_name and prev_active_uv_name in mesh.uv_layers:
        mesh.uv_layers.active = mesh.uv_layers[prev_active_uv_name]
    if prev_render_uv_name and prev_render_uv_name in mesh.uv_layers:
        mesh.uv_layers[prev_render_uv_name].active_render = True

    op = obj.cnc_toolpath
    op.decorative_face_count = len(dec_faces)
    op.decorative_group_count = len(islands)
    op.decorative_uv_valid = True

    return {
        "ok": True,
        "face_count": len(dec_faces),
        "group_count": len(islands),
        "message": f"{len(dec_faces)} faces / {len(islands)} islands",
    }
