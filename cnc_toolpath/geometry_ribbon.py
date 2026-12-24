# SPDX-License-Identifier: GPL-3.0-or-later
"""Topology-agnostic ribbon/strip physical millimeter UV unwrapper for CNC fillets & chamfers.

Handles triangulated CAD meshes (e.g. Plasticity / Fusion 360 / SolidWorks exports),
quad strips, closed loops (bolt-hole countersinks, pocket rim fillets), open curved ribbons,
and 3-way curved fillet corner patches cleanly without tearing or diagonal-edge distortion.

UV Convention (physical millimeters):
    U = continuous longitudinal arc-length along the fillet/chamfer sweep path (mm)
        -> ShaderNodeTangent(UV_MAP) points directly along the cutter sweep tangent!
    V = smooth transverse distance across the fillet arc or chamfer bevel width (mm)
        -> Runs from 0.0 mm on Rail A to W_mm on Rail B perpendicular to both rails!
"""

import math
from collections import defaultdict, deque

import bmesh
import numpy as np
from mathutils import Vector


def safe_scale(obj):
    sx = abs(obj.scale.x) if abs(obj.scale.x) > 1e-6 else 1.0
    sy = abs(obj.scale.y) if abs(obj.scale.y) > 1e-6 else 1.0
    sz = abs(obj.scale.z) if abs(obj.scale.z) > 1e-6 else 1.0
    return sx, sy, sz


def scaled_pos(co, scale_xyz):
    return Vector((co.x * scale_xyz[0], co.y * scale_xyz[1], co.z * scale_xyz[2]))


def scaled_face_normal(face, scale_xyz):
    verts_s = [scaled_pos(v.co, scale_xyz) for v in face.verts]
    if len(verts_s) >= 3:
        v0 = verts_s[0]
        acc = Vector((0.0, 0.0, 0.0))
        for i in range(1, len(verts_s) - 1):
            acc += (verts_s[i] - v0).cross(verts_s[i + 1] - v0)
        if acc.length > 1e-12:
            return acc.normalized()
    n = Vector((face.normal.x / scale_xyz[0], face.normal.y / scale_xyz[1], face.normal.z / scale_xyz[2]))
    return n.normalized() if n.length > 1e-8 else Vector((0.0, 0.0, 1.0))


def _chain_boundary_edges(boundary_edges, vert_pos):
    """Chain island boundary edges into ordered vertex loops/polylines."""
    adj = defaultdict(list)
    for idx, e in enumerate(boundary_edges):
        va, vb = e.verts[0].index, e.verts[1].index
        adj[va].append((idx, vb))
        adj[vb].append((idx, va))

    used = [False] * len(boundary_edges)
    chains = []

    for start_idx, e in enumerate(boundary_edges):
        if used[start_idx]:
            continue
        used[start_idx] = True
        v0, v1 = e.verts[0].index, e.verts[1].index
        chain_v = [v0, v1]

        # Extend forward
        cur = v1
        while True:
            nxt = None
            for e_i, nb_v in adj[cur]:
                if not used[e_i]:
                    nxt = (e_i, nb_v)
                    break
            if nxt is None:
                break
            used[nxt[0]] = True
            chain_v.append(nxt[1])
            cur = nxt[1]

        # Extend backward
        cur = v0
        back = []
        while True:
            prv = None
            for e_i, nb_v in adj[cur]:
                if not used[e_i]:
                    prv = (e_i, nb_v)
                    break
            if prv is None:
                break
            used[prv[0]] = True
            back.append(prv[1])
            cur = prv[1]

        if back:
            back.reverse()
            chain_v = back + chain_v

        is_closed = len(chain_v) >= 4 and chain_v[0] == chain_v[-1]
        if is_closed:
            chain_v = chain_v[:-1]

        # Compute physical length in mm
        length_mm = 0.0
        m = len(chain_v)
        n_segs = m if is_closed else max(m - 1, 0)
        for i in range(n_segs):
            a = vert_pos[chain_v[i]]
            b = vert_pos[chain_v[(i + 1) % m]]
            length_mm += (b - a).length * 1000.0

        chains.append((chain_v, is_closed, length_mm))

    return chains


def _extract_two_rails(island, island_set, vert_pos):
    """Identify the two opposite longitudinal rails (rail_a_verts, rail_b_verts) of a ribbon island.

    Returns (set_a, set_b) or (None, None) if the island is not a clean two-rail ribbon
    (e.g. a closed sphere or 3-way corner patch, which gracefully falls back to curvature axes).
    """
    boundary_edges = []
    seen_e = set()
    for f in island:
        for e in f.edges:
            if e.index in seen_e:
                continue
            seen_e.add(e.index)
            in_cnt = sum(1 for lf in e.link_faces if lf.index in island_set)
            if in_cnt == 1:
                boundary_edges.append(e)

    if not boundary_edges:
        return None, None

    chains = _chain_boundary_edges(boundary_edges, vert_pos)
    closed_chains = [c for c in chains if c[1]]

    # Case A: Two closed boundary loops (bolt-hole countersink, closed pocket rim fillet, etc.)
    if len(chains) == 2 and len(closed_chains) == 2:
        set_a = set(chains[0][0])
        set_b = set(chains[1][0])
        if set_a and set_b and set_a.isdisjoint(set_b):
            return set_a, set_b

    # Case B: Single closed boundary loop -> open ribbon with 2 long side rails + 2 short end-caps
    if len(chains) == 1 and len(closed_chains) == 1:
        loop_v = chains[0][0]
        m = len(loop_v)
        if m >= 4:
            # Find sharp corners along the boundary loop (turn angle > 42 degrees)
            corners = []
            for i in range(m):
                p_prev = vert_pos[loop_v[(i - 1) % m]]
                p_cur = vert_pos[loop_v[i]]
                p_next = vert_pos[loop_v[(i + 1) % m]]
                d0 = p_cur - p_prev
                d1 = p_next - p_cur
                if d0.length > 1e-8 and d1.length > 1e-8:
                    ang = d0.normalized().angle(d1.normalized(), 0.0)
                    if ang > math.radians(42.0):
                        corners.append((i, ang))

            # If we have >= 4 corners, split loop into spans between consecutive corners
            if len(corners) >= 4:
                # Keep the 4 sharpest corners (the 4 corners of the open ribbon!)
                if len(corners) > 4:
                    corners = sorted(corners, key=lambda item: item[1], reverse=True)[:4]
                c_idx = sorted(item[0] for item in corners)

                spans = []
                for s_i in range(4):
                    i0 = c_idx[s_i]
                    i1 = c_idx[(s_i + 1) % 4]
                    pts = []
                    cur = i0
                    while True:
                        pts.append(loop_v[cur])
                        if cur == i1:
                            break
                        cur = (cur + 1) % m
                    seg_len = sum(
                        (vert_pos[pts[k + 1]] - vert_pos[pts[k]]).length * 1000.0
                        for k in range(len(pts) - 1)
                    )
                    spans.append((pts, seg_len))

                # Opposite pairs: (0, 2) vs (1, 3) — pick the pair with larger combined length!
                pair02_len = spans[0][1] + spans[2][1]
                pair13_len = spans[1][1] + spans[3][1]
                if pair02_len >= pair13_len:
                    ra, rb = set(spans[0][0]), set(spans[2][0])
                else:
                    ra, rb = set(spans[1][0]), set(spans[3][0])

                # Ensure rails are strictly disjoint (in case of tiny 1-edge end-cap sharing a corner)
                overlap = ra & rb
                if overlap:
                    ra -= overlap
                    rb -= overlap
                if ra and rb:
                    return ra, rb

    return None, None


def _solve_harmonic_across_width(island, vert_pos, rail_a, rail_b, scale_xyz):
    """Solve smooth harmonic parameter h(v) in [0, 1] from rail_a (0.0) to rail_b (1.0).

    Returns (h_map, face_ev, face_eu, width_mm) where:
      - h_map[vi]: smooth transverse fraction in [0, 1]
      - face_ev[fi]: exact unit vector across width (Rail A -> Rail B) per face
      - face_eu[fi]: exact unit vector along ribbon sweep (n x ev) per face
      - width_mm: median physical arc-width across the ribbon in mm
    """
    island_verts = set()
    nbrs = defaultdict(list)
    seen_e = set()
    for f in island:
        for v in f.verts:
            island_verts.add(v.index)
        for e in f.edges:
            if e.index in seen_e:
                continue
            seen_e.add(e.index)
            va, vb = e.verts[0].index, e.verts[1].index
            el = max((vert_pos[vb] - vert_pos[va]).length, 1e-6)
            w = 1.0 / el
            nbrs[va].append((vb, w))
            nbrs[vb].append((va, w))

    # Initialize boundary values (0 on Rail A, 1 on Rail B, 0.5 interior)
    h = {}
    free_verts = []
    for vi in island_verts:
        if vi in rail_a:
            h[vi] = 0.0
        elif vi in rail_b:
            h[vi] = 1.0
        else:
            h[vi] = 0.5
            free_verts.append(vi)

    # Fast Gauss-Seidel harmonic relaxation for multi-row fillets (0 iterations needed for 1-row chamfers!)
    if free_verts:
        n_iters = min(max(30, len(free_verts) // 2), 90)
        for _ in range(n_iters):
            max_diff = 0.0
            for vi in free_verts:
                num = 0.0
                den = 0.0
                for nb_v, w in nbrs[vi]:
                    num += w * h[nb_v]
                    den += w
                if den > 1e-12:
                    new_val = num / den
                    diff = abs(new_val - h[vi])
                    if diff > max_diff:
                        max_diff = diff
                    h[vi] = new_val
            if max_diff < 1e-5:
                break

    # Compute exact linear gradient grad(h) on every face to get local physical width & exact tangent frame
    face_ev = {}
    face_eu = {}
    widths = []

    for f in island:
        verts = f.verts
        p0 = vert_pos[verts[0].index]
        h0 = h[verts[0].index]
        n = Vector((0.0, 0.0, 0.0))
        grad_acc = Vector((0.0, 0.0, 0.0))
        area_acc = 0.0
        for i in range(1, len(verts) - 1):
            p1 = vert_pos[verts[i].index]
            p2 = vert_pos[verts[i + 1].index]
            e1 = p1 - p0
            e2 = p2 - p0
            c = e1.cross(e2)
            a2 = c.length
            if a2 < 1e-14:
                continue
            nf = c / a2
            n += c
            dh1 = h[verts[i].index] - h0
            dh2 = h[verts[i + 1].index] - h0
            # Exact triangle gradient of linear function h:
            # grad_h = (dh1 * (nf x e2) + dh2 * (e1 x nf)) / a2  [verify: grad_h . e1 = dh1, grad_h . e2 = dh2!]
            gh = (dh1 * nf.cross(e2) + dh2 * e1.cross(nf)) / a2
            grad_acc += gh * a2
            area_acc += a2

        if n.length > 1e-12:
            nf = n.normalized()
        else:
            nf = Vector((0.0, 0.0, 1.0))

        if area_acc > 1e-14:
            gh = grad_acc / area_acc
            # Project cleanly into face tangent plane
            gh = gh - gh.dot(nf) * nf
            gl = gh.length
            if gl > 1e-6:
                ev = gh / gl
                eu = nf.cross(ev).normalized()
                face_ev[f.index] = ev
                face_eu[f.index] = eu
                # gl is in (1 / meters) -> physical width in mm is 1000 / gl
                w_mm = 1000.0 / gl
                if 0.01 < w_mm < 500.0:
                    widths.append(w_mm)

    if not widths:
        return None, None, None, 1.0

    widths.sort()
    median_w = widths[len(widths) // 2]

    # Propagate tangent frame to any degenerate/constant-h end triangles via BFS
    if len(face_eu) < len(island) and face_eu:
        q = deque(f for f in island if f.index in face_eu)
        island_set = {f.index for f in island}
        while q:
            cur = q.popleft()
            for e in cur.edges:
                for nb in e.link_faces:
                    if nb.index in island_set and nb.index not in face_eu:
                        # Project neighbor tangent cleanly
                        nf = scaled_face_normal(nb, scale_xyz)
                        ev = face_ev[cur.index] - face_ev[cur.index].dot(nf) * nf
                        if ev.length > 1e-6:
                            ev.normalize()
                        else:
                            ev = face_ev[cur.index].copy()
                        face_ev[nb.index] = ev
                        face_eu[nb.index] = nf.cross(ev).normalized()
                        q.append(nb)

    return h, face_ev, face_eu, median_w


def _estimate_curvature_frame(island, island_set, face_normals, vert_pos):
    """Fallback tangent frame for non-ribbon patches (e.g. 3-way corner fillets or domes).

    Estimates cross-curvature direction (V) from neighbor normal differences and sweep
    direction (U = N x V) orthogonal to curvature.
    """
    face_ev = {}
    face_eu = {}

    for f in island:
        nf = face_normals[f.index]
        # Accumulate tangent-projected normal differences to find dominant curvature axis
        cov = np.zeros((3, 3), dtype=np.float64)
        cnt = 0
        for e in f.edges:
            for nb in e.link_faces:
                if nb.index == f.index or nb.index not in island_set:
                    continue
                dn = face_normals[nb.index] - nf
                dn = dn - dn.dot(nf) * nf
                if dn.length > 1e-4:
                    v = np.array([dn.x, dn.y, dn.z], dtype=np.float64)
                    cov += np.outer(v, v)
                    cnt += 1

        ev = None
        if cnt > 0:
            vals, vecs = np.linalg.eigh(cov)
            if vals[-1] > 1e-7:
                cand = Vector(vecs[:, -1])
                cand = cand - cand.dot(nf) * nf
                if cand.length > 1e-5:
                    ev = cand.normalized()

        if ev is None:
            # Flat patch fallback: align with longest edge
            best_e = max(f.edges, key=lambda e: (vert_pos[e.verts[1].index] - vert_pos[e.verts[0].index]).length)
            eu_c = vert_pos[best_e.verts[1].index] - vert_pos[best_e.verts[0].index]
            eu_c = eu_c - eu_c.dot(nf) * nf
            if eu_c.length > 1e-6:
                eu = eu_c.normalized()
                ev = eu.cross(nf).normalized()
            else:
                ref = Vector((1.0, 0.0, 0.0)) if abs(nf.x) < 0.9 else Vector((0.0, 1.0, 0.0))
                eu = (ref - ref.dot(nf) * nf).normalized()
                ev = eu.cross(nf).normalized()
        else:
            eu = nf.cross(ev).normalized()

        face_eu[f.index] = eu
        face_ev[f.index] = ev

    # Propagate consistent sign across island via BFS
    seed = island[0]
    visited = {seed.index}
    q = deque([seed])
    while q:
        cur = q.popleft()
        eu_c = face_eu[cur.index]
        ev_c = face_ev[cur.index]
        for e in cur.edges:
            for nb in e.link_faces:
                if nb.index in island_set and nb.index not in visited:
                    visited.add(nb.index)
                    if face_eu[nb.index].dot(eu_c) < 0.0:
                        face_eu[nb.index] = -face_eu[nb.index]
                    if face_ev[nb.index].dot(ev_c) < 0.0:
                        face_ev[nb.index] = -face_ev[nb.index]
                    q.append(nb)

    return face_eu, face_ev


def unwrap_ribbon_islands(obj, mat_indices, uv_layer_name):
    """Build continuous physical-mm (U=along, V=across) UVs for all faces in mat_indices.

    Returns dict: ok, face_count, group_count, message.
    """
    if obj is None or obj.type != "MESH":
        return {"ok": False, "face_count": 0, "group_count": 0, "message": "Non-mesh object"}

    mesh = obj.data
    scale_xyz = safe_scale(obj)

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()

    target_faces = [f for f in bm.faces if f.material_index in mat_indices]
    if not target_faces:
        bm.free()
        return {"ok": True, "face_count": 0, "group_count": 0, "message": "No faces"}

    target_set = {f.index for f in target_faces}
    vert_pos = {}
    face_normals = {}
    for f in target_faces:
        face_normals[f.index] = scaled_face_normal(f, scale_xyz)
        for v in f.verts:
            if v.index not in vert_pos:
                vert_pos[v.index] = scaled_pos(v.co, scale_xyz)

    # Partition into edge-connected islands
    visited = set()
    islands = []
    for f in target_faces:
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
                    if nb.index in target_set and nb.index not in visited:
                        visited.add(nb.index)
                        q.append(nb)
        islands.append(island)

    uv_layer = bm.loops.layers.uv.get(uv_layer_name)
    if uv_layer is None:
        uv_layer = bm.loops.layers.uv.new(uv_layer_name)

    for island in islands:
        island_set = {f.index for f in island}
        rail_a, rail_b = _extract_two_rails(island, island_set, vert_pos)

        h_map = None
        face_eu = None
        face_ev = None
        width_mm = 1.0

        if rail_a and rail_b:
            h_map, face_ev, face_eu, width_mm = _solve_harmonic_across_width(island, vert_pos, rail_a, rail_b, scale_xyz)

        use_harmonic_v = h_map is not None and face_eu is not None and len(face_eu) == len(island)
        if not use_harmonic_v:
            face_eu, face_ev = _estimate_curvature_frame(island, island_set, face_normals, vert_pos)

        # Edge-anchored BFS continuous arc-length unwrap along face_eu (U) and optionally face_ev (V)
        seed = max(island, key=lambda f: f.calc_area())
        p0 = vert_pos[seed.verts[0].index]
        eu0 = face_eu[seed.index]
        ev0 = face_ev[seed.index]

        face_vert_u = {
            seed.index: {v.index: (vert_pos[v.index] - p0).dot(eu0) * 1000.0 for v in seed.verts}
        }
        if use_harmonic_v:
            face_vert_v = None
        else:
            face_vert_v = {
                seed.index: {v.index: (vert_pos[v.index] - p0).dot(ev0) * 1000.0 for v in seed.verts}
            }

        unwrapped = {seed.index}
        bfs = deque([seed])
        while bfs:
            cur = bfs.popleft()
            cur_u = face_vert_u[cur.index]
            cur_eu = face_eu[cur.index]

            for e in cur.edges:
                for nb in e.link_faces:
                    if nb.index not in island_set or nb.index in unwrapped:
                        continue
                    nb_eu = face_eu[nb.index]
                    # Keep consistent progression along shared edge
                    if nb_eu.dot(cur_eu) < -0.5:
                        nb_eu = -nb_eu
                        face_eu[nb.index] = nb_eu

                    shared = [v.index for v in nb.verts if v.index in cur_u]
                    if shared:
                        u_offs = [cur_u[vi] - vert_pos[vi].dot(nb_eu) * 1000.0 for vi in shared]
                        u_off = sum(u_offs) / len(u_offs)
                        nb_u = {
                            v.index: cur_u[v.index] if v.index in cur_u else (vert_pos[v.index].dot(nb_eu) * 1000.0 + u_off)
                            for v in nb.verts
                        }
                    else:
                        pr = vert_pos[nb.verts[0].index]
                        nb_u = {v.index: (vert_pos[v.index] - pr).dot(nb_eu) * 1000.0 for v in nb.verts}
                    face_vert_u[nb.index] = nb_u

                    if not use_harmonic_v:
                        cur_v = face_vert_v[cur.index]
                        nb_ev = face_ev[nb.index]
                        if shared:
                            v_offs = [cur_v[vi] - vert_pos[vi].dot(nb_ev) * 1000.0 for vi in shared]
                            v_off = sum(v_offs) / len(v_offs)
                            nb_v = {
                                v.index: cur_v[v.index] if v.index in cur_v else (vert_pos[v.index].dot(nb_ev) * 1000.0 + v_off)
                                for v in nb.verts
                            }
                        else:
                            pr = vert_pos[nb.verts[0].index]
                            nb_v = {v.index: (vert_pos[v.index] - pr).dot(nb_ev) * 1000.0 for v in nb.verts}
                        face_vert_v[nb.index] = nb_v

                    unwrapped.add(nb.index)
                    bfs.append(nb)

        # Write loop UVs in physical millimeters
        for f in island:
            u_map = face_vert_u[f.index]
            if use_harmonic_v:
                for loop in f.loops:
                    vi = loop.vert.index
                    loop[uv_layer].uv = (u_map[vi], h_map[vi] * width_mm)
            else:
                v_map = face_vert_v[f.index]
                for loop in f.loops:
                    vi = loop.vert.index
                    loop[uv_layer].uv = (u_map[vi], v_map[vi])

    prev_active_uv_name = mesh.uv_layers.active.name if mesh.uv_layers.active else None
    prev_render_uv_name = next((u.name for u in mesh.uv_layers if u.active_render), None)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    if prev_active_uv_name and prev_active_uv_name in mesh.uv_layers:
        mesh.uv_layers.active = mesh.uv_layers[prev_active_uv_name]
    if prev_render_uv_name and prev_render_uv_name in mesh.uv_layers:
        mesh.uv_layers[prev_render_uv_name].active_render = True

    return {
        "ok": True,
        "face_count": len(target_faces),
        "group_count": len(islands),
        "message": f"{len(target_faces)} faces / {len(islands)} groups",
    }
