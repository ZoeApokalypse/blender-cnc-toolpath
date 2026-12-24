# SPDX-License-Identifier: GPL-3.0-or-later
"""Planar pocket grouping, sub-pixel exact 2D Signed Distance Field baking, and UV packing."""

import math
import os
import re
from collections import defaultdict

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from .constants import (
    FLAT_MAT_SUFFIX,
    MAX_ATLAS_DIM,
    MIN_TILE_DIM,
    POCKET_MAT_SUFFIX,
    PROP_MAT_KIND,
    UV_FLAT_DF,
    UV_FLAT_LOCAL,
    UV_POCKET_DF,
    UV_POCKET_LOCAL,
)


def is_pocket_material(mat):
    """Return True if material is a CNC pocket toolpath material."""
    if mat is None:
        return False
    kind = mat.get(PROP_MAT_KIND)
    if kind is not None:
        return kind == "POCKET"
    return mat.name.endswith(POCKET_MAT_SUFFIX) or (POCKET_MAT_SUFFIX + ".") in mat.name


def get_pocket_material_indices(obj):
    """Return set of material slot indices on obj that are pocket materials."""
    indices = set()
    for idx, slot in enumerate(obj.material_slots):
        if is_pocket_material(slot.material):
            indices.add(idx)
    return indices


def is_flat_material(mat):
    """Return True if material is a CNC flat-face toolpath material."""
    if mat is None:
        return False
    kind = mat.get(PROP_MAT_KIND)
    if kind is not None:
        return kind == "FLAT"
    return mat.name.endswith(FLAT_MAT_SUFFIX) or (FLAT_MAT_SUFFIX + ".") in mat.name


def get_flat_material_indices(obj):
    """Return set of material slot indices on obj that are flat-face materials."""
    indices = set()
    for idx, slot in enumerate(obj.material_slots):
        if is_flat_material(slot.material):
            indices.add(idx)
    return indices


def _safe_scale(obj):
    sx = abs(obj.scale.x) if abs(obj.scale.x) > 1e-6 else 1.0
    sy = abs(obj.scale.y) if abs(obj.scale.y) > 1e-6 else 1.0
    sz = abs(obj.scale.z) if abs(obj.scale.z) > 1e-6 else 1.0
    return sx, sy, sz


def _scaled_pos(co, scale_xyz):
    return Vector((co.x * scale_xyz[0], co.y * scale_xyz[1], co.z * scale_xyz[2]))


def _scaled_normal(normal, scale_xyz):
    n = Vector((normal.x / scale_xyz[0], normal.y / scale_xyz[1], normal.z / scale_xyz[2]))
    length = n.length
    if length > 1e-8:
        return n / length
    return Vector((0.0, 0.0, 1.0))


def _build_plane_basis(normal):
    """Build deterministic right-handed 2D orthonormal basis (u, v) perpendicular to normal."""
    n = normal.normalized()
    ref = Vector((1.0, 0.0, 0.0)) if abs(n.x) < 0.9 else Vector((0.0, 1.0, 0.0))
    u = ref - ref.dot(n) * n
    u.normalize()
    v = n.cross(u)
    v.normalize()
    return u, v, n


def _cluster_planar_faces(bm, pocket_face_indices, scale_xyz, angle_deg=5.0, plane_tol_m=0.00035):
    """Cluster pocket faces into coplanar planar groups.

    Coplanar pockets sharing the same plane (normal + plane offset) merge into one
    group so continuous spiral sweeps span coplanar pockets naturally while each
    pocket's own open boundaries produce independent contour-offset rings.
    """
    cos_tol = math.cos(math.radians(angle_deg))
    bm.faces.ensure_lookup_table()

    # Precompute scaled normals, centroids, areas
    face_infos = []
    for fi in pocket_face_indices:
        f = bm.faces[fi]
        if len(f.verts) < 3:
            continue
        verts_s = [_scaled_pos(v.co, scale_xyz) for v in f.verts]
        # Compute scaled normal & area via triangle fan
        v0 = verts_s[0]
        n_acc = Vector((0.0, 0.0, 0.0))
        area = 0.0
        for i in range(1, len(verts_s) - 1):
            c = (verts_s[i] - v0).cross(verts_s[i + 1] - v0)
            a = 0.5 * c.length
            area += a
            n_acc += c
        if n_acc.length > 1e-12:
            n = n_acc.normalized()
        else:
            n = _scaled_normal(f.normal, scale_xyz)
        center = sum(verts_s, Vector((0.0, 0.0, 0.0))) / len(verts_s)
        face_infos.append((fi, n, center, max(area, 1e-12)))

    # Sort largest faces first so dominant planes seed cleanly
    face_infos.sort(key=lambda item: item[3], reverse=True)

    clusters = []  # list of dicts: {n, d, w_sum, faces}
    for fi, n, center, area in face_infos:
        matched = None
        for cl in clusters:
            if n.dot(cl["n"]) >= cos_tol:
                plane_dist = abs(center.dot(cl["n"]) - cl["d"])
                if plane_dist <= plane_tol_m:
                    matched = cl
                    break
        if matched is None:
            clusters.append({
                "n": n.copy(),
                "d": center.dot(n),
                "w_sum": area,
                "faces": [fi],
                "n_sum": n * area,
                "c_sum": center * area,
            })
        else:
            matched["faces"].append(fi)
            matched["w_sum"] += area
            matched["n_sum"] += n * area
            matched["c_sum"] += center * area
            if matched["n_sum"].length > 1e-12:
                matched["n"] = matched["n_sum"].normalized()
            matched["d"] = (matched["c_sum"] / matched["w_sum"]).dot(matched["n"])

    # Guard against sparse disjoint coplanar islands that would waste huge atlas area:
    # Split a coplanar cluster into connected components if combined bbox >> sum of component bboxes.
    final_groups = []
    for cl in clusters:
        face_set = set(cl["faces"])
        u_axis, v_axis, n_axis = _build_plane_basis(cl["n"])

        # Find edge-connected components within this planar cluster (using quantized vertex keys)
        vkey_to_faces = defaultdict(list)
        f_vkeys = {}
        for fi in cl["faces"]:
            f = bm.faces[fi]
            keys = []
            for v in f.verts:
                p = _scaled_pos(v.co, scale_xyz)
                k = (round(p.x * 1e5), round(p.y * 1e5), round(p.z * 1e5))
                keys.append(k)
                vkey_to_faces[k].append(fi)
            f_vkeys[fi] = keys

        visited = set()
        comps = []
        for fi in cl["faces"]:
            if fi in visited:
                continue
            stack = [fi]
            visited.add(fi)
            comp = []
            while stack:
                cur = stack.pop()
                comp.append(cur)
                for k in f_vkeys[cur]:
                    for nb in vkey_to_faces[k]:
                        if nb not in visited:
                            visited.add(nb)
                            stack.append(nb)
            comps.append(comp)

        if len(comps) <= 1:
            final_groups.append((cl["faces"], u_axis, v_axis, n_axis))
            continue

        def _bbox_area(face_indices):
            xs = []
            ys = []
            for fi_ in face_indices:
                for v in bm.faces[fi_].verts:
                    p = _scaled_pos(v.co, scale_xyz)
                    xs.append(p.dot(u_axis))
                    ys.append(p.dot(v_axis))
            return max((max(xs) - min(xs)) * (max(ys) - min(ys)), 1e-12)

        total_box = _bbox_area(cl["faces"])
        comp_box_sum = sum(_bbox_area(c) for c in comps)
        # Only split if coplanar islands are very sparse (> 4.5x wasted bbox area)
        if total_box > comp_box_sum * 4.5:
            for c in comps:
                final_groups.append((c, u_axis, v_axis, n_axis))
        else:
            final_groups.append((cl["faces"], u_axis, v_axis, n_axis))

    return final_groups


def _extract_group_2d_data(bm, face_indices, u_axis, v_axis, scale_xyz):
    """Project planar group vertices to 2D mm, extract boundary segments and triangulated faces."""
    bm.faces.ensure_lookup_table()
    # Map quantized 3D position -> canonical vertex id & 2D mm coord
    pos_key_to_id = {}
    id_to_xy_mm = []
    edge_counts = defaultdict(int)
    tris_2d = []  # list of ((x0, y0), (x1, y1), (x2, y2)) in mm

    # Track area-weighted centroid in mm
    area_sum = 0.0
    cx_sum = 0.0
    cy_sum = 0.0

    for fi in face_indices:
        f = bm.faces[fi]
        v_ids = []
        v_xy = []
        for v in f.verts:
            p = _scaled_pos(v.co, scale_xyz)
            key = (round(p.x * 1e5), round(p.y * 1e5), round(p.z * 1e5))
            vid = pos_key_to_id.get(key)
            if vid is None:
                vid = len(id_to_xy_mm)
                pos_key_to_id[key] = vid
                id_to_xy_mm.append((p.dot(u_axis) * 1000.0, p.dot(v_axis) * 1000.0))
            v_ids.append(vid)
            v_xy.append(id_to_xy_mm[vid])

        n_verts = len(v_ids)
        for i in range(n_verts):
            a = v_ids[i]
            b = v_ids[(i + 1) % n_verts]
            if a == b:
                continue
            ekey = (a, b) if a < b else (b, a)
            edge_counts[ekey] += 1

        # Triangulate polygon fan in 2D
        p0 = v_xy[0]
        for i in range(1, n_verts - 1):
            p1 = v_xy[i]
            p2 = v_xy[i + 1]
            tri_area = 0.5 * abs((p1[0] - p0[0]) * (p2[1] - p0[1]) - (p2[0] - p0[0]) * (p1[1] - p0[1]))
            if tri_area > 1e-10:
                tris_2d.append((p0, p1, p2))
                area_sum += tri_area
                cx_sum += tri_area * (p0[0] + p1[0] + p2[0]) / 3.0
                cy_sum += tri_area * (p0[1] + p1[1] + p2[1]) / 3.0

    # Boundary segments: edges belonging to exactly 1 face in the group
    boundary_segs = []
    for (a, b), count in edge_counts.items():
        if count == 1:
            boundary_segs.append((id_to_xy_mm[a], id_to_xy_mm[b]))

    # Fallback if somehow closed degenerate manifold
    if not boundary_segs:
        for (a, b) in edge_counts.keys():
            boundary_segs.append((id_to_xy_mm[a], id_to_xy_mm[b]))

    xs = [pt[0] for pt in id_to_xy_mm]
    ys = [pt[1] for pt in id_to_xy_mm]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    if area_sum > 1e-10:
        cx_mm = cx_sum / area_sum
        cy_mm = cy_sum / area_sum
    else:
        cx_mm = 0.5 * (min_x + max_x)
        cy_mm = 0.5 * (min_y + max_y)

    return {
        "faces": face_indices,
        "u_axis": u_axis,
        "v_axis": v_axis,
        "min_x": min_x,
        "max_x": max_x,
        "min_y": min_y,
        "max_y": max_y,
        "cx_mm": cx_mm,
        "cy_mm": cy_mm,
        "boundary_segs": boundary_segs,
        "tris_2d": tris_2d,
    }


def _rasterize_triangles_mask(tris_px, width, height):
    """Fast vectorized triangle rasterization into boolean interior mask [H, W]."""
    inside = np.zeros((height, width), dtype=bool)
    for (x0, y0), (x1, y1), (x2, y2) in tris_px:
        # Ensure CCW orientation for edge tests
        area2 = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(area2) < 1e-8:
            continue
        if area2 < 0.0:
            x1, y1, x2, y2 = x2, y2, x1, y1

        ix0 = max(0, int(math.floor(min(x0, x1, x2))))
        ix1 = min(width - 1, int(math.ceil(max(x0, x1, x2))))
        iy0 = max(0, int(math.floor(min(y0, y1, y2))))
        iy1 = min(height - 1, int(math.ceil(max(y0, y1, y2))))
        if ix0 > ix1 or iy0 > iy1:
            continue

        px = np.arange(ix0, ix1 + 1, dtype=np.float32) + 0.5
        py = np.arange(iy0, iy1 + 1, dtype=np.float32) + 0.5
        gx, gy = np.meshgrid(px, py)

        e0 = (gx - x0) * (y1 - y0) - (gy - y0) * (x1 - x0)
        e1 = (gx - x1) * (y2 - y1) - (gy - y1) * (x2 - x1)
        e2 = (gx - x2) * (y0 - y2) - (gy - y2) * (x0 - x2)
        # Note: for CCW (x1-x0)*(y2-y0)-(y1-y0)*(x2-x0) > 0, interior satisfies e <= 0
        # Let's verify sign: cross(p1-p0, p-p0) = (x1-x0)*(gy-y0) - (y1-y0)*(gx-x0) = -e0 >= 0 => e0 <= 0!
        mask = (e0 <= 1e-5) & (e1 <= 1e-5) & (e2 <= 1e-5)
        inside[iy0:iy1 + 1, ix0:ix1 + 1] |= mask
    return inside


def _gaussian_smooth_2d(arr, sigma_px):
    """Fast pure-NumPy separable 1D Gaussian blur for optional HSM pocket corner rounding."""
    if sigma_px < 0.35:
        return arr
    radius = max(1, min(int(math.ceil(sigma_px * 2.5)), 40))
    xs = np.arange(-radius, radius + 1, dtype=np.float32)
    kernel = np.exp(-0.5 * (xs / float(sigma_px)) ** 2)
    kernel /= kernel.sum()

    # Horizontal pass (edge-replicated padding)
    padded_x = np.pad(arr, ((0, 0), (radius, radius)), mode="edge")
    tmp = np.zeros_like(arr, dtype=np.float32)
    w = arr.shape[1]
    for i, weight in enumerate(kernel):
        tmp += weight * padded_x[:, i:i + w]

    # Vertical pass
    padded_y = np.pad(tmp, ((radius, radius), (0, 0)), mode="edge")
    out = np.zeros_like(arr, dtype=np.float32)
    h = arr.shape[0]
    for i, weight in enumerate(kernel):
        out += weight * padded_y[i:i + h, :]
    return out


def _chain_boundary_arc_lengths(boundary_segs_px, inside_mask, seg_id_map, d_mm, mm_per_px):
    """Chain boundary segments into ordered polylines/loops oriented with pocket interior on the LEFT.

    Implements exact Steiner-Minkowski parallel-offset arc-length geometry:
      - Every closed/open chain is oriented so `inside_mask == True` lies on the LEFT normal (-ty, tx).
      - Every closed loop is rotated to start at its sharpest CONCAVE corner (hiding wrap seam on the
        existing medial axis), or for purely convex loops (e.g. circular bolt holes) at the vertex
        with minimum interior reach (shortest possible seam at the narrowest pinch point).
      - Accumulates both base boundary length S0 (mm) and exact signed turning coefficient kappa_acc:
          * Convex turn (alpha < 0, outward pie-wedge):  delta_kappa = -alpha > 0
          * Concave turn (alpha > 0, inward miter cut):  delta_kappa = -2 * min(tan(alpha/2), 3.732) < 0
      - Together with vertex pie-wedge angles, `S0 + d_pass * Theta` maintains exact unit tangential
        speed (||dS/ds|| == 1) and ZERO radial shear (dS/dd == 0) across straight edges, rounded
        fillets, circular bolt holes, and concave pockets!
    """
    n = len(boundary_segs_px)
    seg_s0_mm = np.zeros(n, dtype=np.float32)
    seg_kappa_acc = np.zeros(n, dtype=np.float32)
    seg_dir = np.ones(n, dtype=np.float32)
    seg_len_mm = np.zeros(n, dtype=np.float32)
    seg_nx = np.zeros(n, dtype=np.float32)
    seg_ny = np.zeros(n, dtype=np.float32)
    seg_convex_start = np.zeros(n, dtype=np.float32)
    seg_convex_end = np.zeros(n, dtype=np.float32)
    if n == 0:
        return (
            seg_s0_mm,
            seg_kappa_acc,
            seg_dir,
            seg_len_mm,
            seg_nx,
            seg_ny,
            seg_convex_start,
            seg_convex_end,
        )

    height, width = inside_mask.shape

    # Precompute maximum interior distance reached by each segment (for convex-loop start placement)
    seg_max_d = np.zeros(n, dtype=np.float32)
    valid_in = inside_mask & (seg_id_map >= 0)
    if np.any(valid_in):
        np.maximum.at(seg_max_d, seg_id_map[valid_in], d_mm[valid_in])

    def _pt_key(pt):
        return (round(float(pt[0]) * 100.0), round(float(pt[1]) * 100.0))

    adj = defaultdict(list)
    pt_coords = {}
    for idx, (a, b) in enumerate(boundary_segs_px):
        ka = _pt_key(a)
        kb = _pt_key(b)
        pt_coords[ka] = a
        pt_coords[kb] = b
        seg_len_mm[idx] = math.hypot(b[0] - a[0], b[1] - a[1]) * float(mm_per_px)
        adj[ka].append((idx, kb, 1.0))
        adj[kb].append((idx, ka, -1.0))

    def _pick_next_edge(cur_k, prev_tx, prev_ty):
        candidates = [(e_idx, other_k, d_sign) for (e_idx, other_k, d_sign) in adj[cur_k] if not visited[e_idx]]
        if not candidates:
            return None
        if len(candidates) == 1:
            e_idx, other_k, d_sign = candidates[0]
            return (e_idx, d_sign, cur_k, other_k)
        # At rare non-manifold pinch vertices (degree > 2), prefer straightest continuation
        p_cur = pt_coords[cur_k]
        best = None
        best_dot = -2.0
        for e_idx, other_k, d_sign in candidates:
            p_oth = pt_coords[other_k]
            dx = p_oth[0] - p_cur[0]
            dy = p_oth[1] - p_cur[1]
            el = math.hypot(dx, dy)
            dot = ((dx * prev_tx + dy * prev_ty) / el) if el > 1e-8 else 0.0
            if dot > best_dot:
                best_dot = dot
                best = (e_idx, d_sign, cur_k, other_k)
        return best

    visited = [False] * n
    for start_idx in range(n):
        if visited[start_idx]:
            continue
        a0, b0 = boundary_segs_px[start_idx]
        ka0 = _pt_key(a0)
        kb0 = _pt_key(b0)

        chain = [(start_idx, 1.0, ka0, kb0)]
        visited[start_idx] = True

        # Extend forward from kb0
        cur_k = kb0
        prev_p = pt_coords[ka0]
        cur_p = pt_coords[kb0]
        while True:
            el = math.hypot(cur_p[0] - prev_p[0], cur_p[1] - prev_p[1])
            ptx = (cur_p[0] - prev_p[0]) / el if el > 1e-8 else 1.0
            pty = (cur_p[1] - prev_p[1]) / el if el > 1e-8 else 0.0
            nxt = _pick_next_edge(cur_k, ptx, pty)
            if nxt is None:
                break
            visited[nxt[0]] = True
            chain.append(nxt)
            prev_p = cur_p
            cur_k = nxt[3]
            cur_p = pt_coords[cur_k]

        # Extend backward from ka0 if open chain
        cur_k = ka0
        cur_p = pt_coords[ka0]
        next_p = pt_coords[kb0]
        back = []
        while True:
            el = math.hypot(cur_p[0] - next_p[0], cur_p[1] - next_p[1])
            btx = (cur_p[0] - next_p[0]) / el if el > 1e-8 else -1.0
            bty = (cur_p[1] - next_p[1]) / el if el > 1e-8 else 0.0
            prv_raw = _pick_next_edge(cur_k, btx, bty)
            if prv_raw is None:
                break
            e_idx, d_sign, _from_k, other_k = prv_raw
            visited[e_idx] = True
            # Orient from other_k -> cur_k (opposite of cur_k -> other_k)
            back.append((e_idx, -d_sign, other_k, cur_k))
            next_p = cur_p
            cur_k = other_k
            cur_p = pt_coords[cur_k]

        if back:
            back.reverse()
            chain = back + chain

        # Step A: Orient chain so pocket interior (`inside_mask == True`) lies on the LEFT normal (-ty, tx)
        left_vote = 0.0
        for _e_idx, _d_sign, k_from, k_to in chain:
            p0 = pt_coords[k_from]
            p1 = pt_coords[k_to]
            dx = p1[0] - p0[0]
            dy = p1[1] - p0[1]
            el = math.hypot(dx, dy)
            if el < 1e-6:
                continue
            nx = -dy / el
            ny = dx / el
            mx = 0.5 * (p0[0] + p1[0])
            my = 0.5 * (p0[1] + p1[1])
            for eps in (0.65, 1.35, 2.25):
                ix_l = min(max(int(math.floor(mx + eps * nx)), 0), width - 1)
                iy_l = min(max(int(math.floor(my + eps * ny)), 0), height - 1)
                ix_r = min(max(int(math.floor(mx - eps * nx)), 0), width - 1)
                iy_r = min(max(int(math.floor(my - eps * ny)), 0), height - 1)
                in_l = bool(inside_mask[iy_l, ix_l])
                in_r = bool(inside_mask[iy_r, ix_r])
                if in_l and not in_r:
                    left_vote += el
                elif in_r and not in_l:
                    left_vote -= el

        if left_vote < 0.0:
            chain = [(e_idx, -d_sign, k_to, k_from) for (e_idx, d_sign, k_from, k_to) in reversed(chain)]

        m = len(chain)
        is_closed = (m >= 3 and chain[0][2] == chain[-1][3])

        # Step B: Precompute unit tangents and signed turn angles alpha[k] at vertex V_k
        txs = [1.0] * m
        tys = [0.0] * m
        for k, (_e_idx, _d_sign, k_from, k_to) in enumerate(chain):
            p0 = pt_coords[k_from]
            p1 = pt_coords[k_to]
            dx = p1[0] - p0[0]
            dy = p1[1] - p0[1]
            el = math.hypot(dx, dy)
            if el > 1e-8:
                txs[k] = dx / el
                tys[k] = dy / el
            elif k > 0:
                txs[k] = txs[k - 1]
                tys[k] = tys[k - 1]

        alphas = [0.0] * m
        for k in range(m):
            if k == 0 and not is_closed:
                alphas[0] = 0.0
            else:
                pk = (k - 1) % m
                cross = txs[pk] * tys[k] - tys[pk] * txs[k]
                dot = txs[pk] * txs[k] + tys[pk] * tys[k]
                alphas[k] = math.atan2(cross, dot)

        # Step C: Rotate closed loop start to hide closing wrap seam completely!
        if is_closed:
            max_concave = max(alphas)
            if max_concave > 0.25:
                # Priority 1: sharpest concave corner (already sits on medial axis -> zero extra seam!)
                best_k = max(range(m), key=lambda k: alphas[k])
            else:
                # Priority 2: purely convex loop (bolt hole / island) -> narrowest pinch point (min max_d)
                best_k = min(
                    range(m),
                    key=lambda k: max(float(seg_max_d[chain[(k - 1) % m][0]]), float(seg_max_d[chain[k][0]])),
                )
            if best_k != 0:
                chain = chain[best_k:] + chain[:best_k]
                txs = txs[best_k:] + txs[:best_k]
                tys = tys[best_k:] + tys[:best_k]
                alphas = alphas[best_k:] + alphas[:best_k]

        # Step D: Accumulate exact Steiner-Minkowski base length S0 & offset rate kappa_acc
        s_acc = 0.0
        k_acc = 0.0
        for k in range(m):
            e_idx, d_sign, _k_from, _k_to = chain[k]
            if k > 0:
                a = alphas[k]
                if a < 0.0:
                    # Convex corner (fans outward into pocket interior): arc length grows by +d * (-a)
                    k_acc += -a
                elif a > 0.0:
                    # Concave corner (mitered inward): offset length shortens by -2 * d * tan(a/2)
                    # Cap extreme sliver hairpin turns so thin CAD artifacts don't skew Theta
                    k_acc -= 2.0 * min(math.tan(0.5 * a), 2.5)

            seg_s0_mm[e_idx] = s_acc
            seg_kappa_acc[e_idx] = k_acc
            seg_dir[e_idx] = d_sign
            seg_nx[e_idx] = -tys[k]
            seg_ny[e_idx] = txs[k]
            seg_convex_start[e_idx] = max(0.0, -alphas[k]) if (k > 0 or is_closed) else 0.0
            next_a = alphas[(k + 1) % m] if (k + 1 < m or is_closed) else 0.0
            seg_convex_end[e_idx] = max(0.0, -next_a)
            s_acc += float(seg_len_mm[e_idx])

    return (
        seg_s0_mm,
        seg_kappa_acc,
        seg_dir,
        seg_len_mm,
        seg_nx,
        seg_ny,
        seg_convex_start,
        seg_convex_end,
    )


def _compute_tile_sdf(boundary_segs_px, tris_px, width, height, mm_per_px, corner_smooth_mm=0.0):
    """Compute sub-pixel exact 2D Signed Distance Field + Steiner parallel-offset arc-length & masks.

    Returns tuple (tile_main, tile_aux), each float32 of shape (height, width, 4):
        tile_main (sampled Cubic):
            R: signed distance in mm (+ inside pocket, - outside pocket)
            G: smooth inward unit normal X
            B: smooth inward unit normal Y
            A: 1.0
        tile_aux (sampled Linear — zero Cubic ringing across seams):
            R: Theta (radians, cumulative turning angle + exact convex vertex pie-wedge angle)
            G: arc_clean_mask (0 on medial axes & 1px loop wrap seam, 1 cleanly inside every pass)
            B: medial_strength (0 everywhere except converging medial-axis junctions, for 交汇接刀痕)
            A: S0 (mm, base boundary arc-length so S0 + d_pass * Theta has unit speed & zero shear!)
    """
    n_segs = len(boundary_segs_px)
    if n_segs == 0:
        out_m = np.zeros((height, width, 4), dtype=np.float32)
        out_m[..., 1] = 1.0
        out_m[..., 3] = 1.0
        out_a = np.zeros((height, width, 4), dtype=np.float32)
        out_a[..., 1] = 1.0
        return out_m, out_a

    segs = np.asarray(boundary_segs_px, dtype=np.float32)  # (N, 2, 2)
    ax = segs[:, 0, 0]
    ay = segs[:, 0, 1]
    bx = segs[:, 1, 0]
    by = segs[:, 1, 1]
    sdx = bx - ax
    sdy = by - ay
    slen2 = sdx * sdx + sdy * sdy
    slen = np.sqrt(slen2)
    slen2_safe = np.maximum(slen2, 1e-12)

    # Pixel center coordinates
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    xx += 0.5
    yy += 0.5

    sx = np.full((height, width), -1e9, dtype=np.float32)
    sy = np.full((height, width), -1e9, dtype=np.float32)
    best_d2 = np.full((height, width), 1e30, dtype=np.float32)
    seg_id_map = np.full((height, width), -1, dtype=np.int32)

    # Step 1: Vectorized sub-pixel seeding of 3x3 neighborhood around every boundary segment
    counts = np.maximum(2, np.ceil(slen * 2.5).astype(np.int32) + 1)
    total_samples = int(counts.sum())
    if total_samples > 0:
        seg_indices = np.repeat(np.arange(n_segs, dtype=np.int32), counts)
        # Parameter t in [0, 1] along each segment
        starts = np.cumsum(counts) - counts
        local_idx = np.arange(total_samples, dtype=np.float32) - np.repeat(starts, counts)
        denom = np.repeat(np.maximum(counts - 1, 1), counts).astype(np.float32)
        t_param = local_idx / denom

        px_s = ax[seg_indices] + t_param * sdx[seg_indices]
        py_s = ay[seg_indices] + t_param * sdy[seg_indices]
        base_ix = np.floor(px_s).astype(np.int32)
        base_iy = np.floor(py_s).astype(np.int32)

        # Expand to 3x3 neighborhood for exact boundary-band projection
        for oy in (-1, 0, 1):
            for ox in (-1, 0, 1):
                cix = np.clip(base_ix + ox, 0, width - 1)
                ciy = np.clip(base_iy + oy, 0, height - 1)
                pcx = cix.astype(np.float32) + 0.5
                pcy = ciy.astype(np.float32) + 0.5

                # Exact orthogonal projection onto segment
                a_x = ax[seg_indices]
                a_y = ay[seg_indices]
                d_x = sdx[seg_indices]
                d_y = sdy[seg_indices]
                proj = ((pcx - a_x) * d_x + (pcy - a_y) * d_y) / slen2_safe[seg_indices]
                proj = np.clip(proj, 0.0, 1.0)
                cx = a_x + proj * d_x
                cy = a_y + proj * d_y
                d2 = (pcx - cx) ** 2 + (pcy - cy) ** 2

                # Sort descending so smallest d2 writes last into duplicate pixels
                order = np.argsort(-d2)
                cix_o = cix[order]
                ciy_o = ciy[order]
                d2_o = d2[order]
                cx_o = cx[order]
                cy_o = cy[order]
                sid_o = seg_indices[order]

                # Only overwrite if better than current best_d2
                cur_d2 = best_d2[ciy_o, cix_o]
                imp = d2_o < cur_d2
                if np.any(imp):
                    iy_i = ciy_o[imp]
                    ix_i = cix_o[imp]
                    best_d2[iy_i, ix_i] = d2_o[imp]
                    sx[iy_i, ix_i] = cx_o[imp]
                    sy[iy_i, ix_i] = cy_o[imp]
                    seg_id_map[iy_i, ix_i] = sid_o[imp]

    # Step 2: Separable Jump Flooding Algorithm (JFA + 1)
    max_dim = max(width, height)
    step = 1 << max(0, (max_dim - 1).bit_length() - 1)
    steps = []
    while step >= 1:
        steps.append(step)
        step >>= 1
    steps.append(1)

    for k in steps:
        # Horizontal pass
        if k < width:
            for dx in (-k, k):
                x0_d = max(0, -dx)
                x1_d = width - max(0, dx)
                x0_s = max(0, dx)
                x1_s = width - max(0, -dx)
                nsx = sx[:, x0_s:x1_s]
                nsy = sy[:, x0_s:x1_s]
                nd2 = (xx[:, x0_d:x1_d] - nsx) ** 2 + (yy[:, x0_d:x1_d] - nsy) ** 2
                bd = best_d2[:, x0_d:x1_d]
                imp = nd2 < bd
                bd[imp] = nd2[imp]
                sx[:, x0_d:x1_d][imp] = nsx[imp]
                sy[:, x0_d:x1_d][imp] = nsy[imp]
                seg_id_map[:, x0_d:x1_d][imp] = seg_id_map[:, x0_s:x1_s][imp]
        # Vertical pass
        if k < height:
            for dy in (-k, k):
                y0_d = max(0, -dy)
                y1_d = height - max(0, dy)
                y0_s = max(0, dy)
                y1_s = height - max(0, -dy)
                nsx = sx[y0_s:y1_s, :]
                nsy = sy[y0_s:y1_s, :]
                nd2 = (xx[y0_d:y1_d, :] - nsx) ** 2 + (yy[y0_d:y1_d, :] - nsy) ** 2
                bd = best_d2[y0_d:y1_d, :]
                imp = nd2 < bd
                bd[imp] = nd2[imp]
                sx[y0_d:y1_d, :][imp] = nsx[imp]
                sy[y0_d:y1_d, :][imp] = nsy[imp]
                seg_id_map[y0_d:y1_d, :][imp] = seg_id_map[y0_s:y1_s, :][imp]

    # Step 3: Exact analytical point-to-segment refinement for every pixel
    valid = seg_id_map >= 0
    safe_sid = np.where(valid, seg_id_map, 0)
    a_x = ax[safe_sid]
    a_y = ay[safe_sid]
    d_x = sdx[safe_sid]
    d_y = sdy[safe_sid]
    proj = ((xx - a_x) * d_x + (yy - a_y) * d_y) / slen2_safe[safe_sid]
    proj = np.clip(proj, 0.0, 1.0)
    cx = a_x + proj * d_x
    cy = a_y + proj * d_y

    vx = xx - cx
    vy = yy - cy
    d_px = np.hypot(vx, vy)
    # Also compare against propagated seed just in case JFA seed beat segment refinement
    d_seed = np.hypot(xx - sx, yy - sy)
    use_seed = d_seed < d_px
    if np.any(use_seed):
        vx = np.where(use_seed, xx - sx, vx)
        vy = np.where(use_seed, yy - sy, vy)
        d_px = np.where(use_seed, d_seed, d_px)

    inv_d = np.where(d_px > 1e-6, 1.0 / np.maximum(d_px, 1e-6), 0.0)
    gx = vx * inv_d
    gy = vy * inv_d
    d_mm = d_px * float(mm_per_px)

    # Step 4: Interior sign mask so boundary interpolation crosses 0.0 mm cleanly
    inside = _rasterize_triangles_mask(tris_px, width, height)
    sign = np.where(inside, 1.0, -1.0).astype(np.float32)

    d_signed = d_mm * sign

    # Step 5: Exact Steiner-Minkowski parallel-offset coordinates (S0 in mm, Theta in rad)!
    (
        seg_s0_mm,
        seg_kappa_acc,
        seg_dir,
        seg_len_mm,
        seg_nx,
        seg_ny,
        seg_convex_start,
        seg_convex_end,
    ) = _chain_boundary_arc_lengths(boundary_segs_px, inside, seg_id_map, d_mm, mm_per_px)

    t_along = np.where(seg_dir[safe_sid] >= 0.0, proj, 1.0 - proj)
    s0_map = seg_s0_mm[safe_sid] + t_along * seg_len_mm[safe_sid]
    theta_map = seg_kappa_acc[safe_sid].copy()

    # Exact convex vertex pie-wedge angle sweep (100% eliminates polygon-vertex blank stripes & herringbone!)
    gx_raw = gx * sign
    gy_raw = gy * sign
    nx_p = seg_nx[safe_sid]
    ny_p = seg_ny[safe_sid]
    cross_ng = nx_p * gy_raw - ny_p * gx_raw
    dot_ng = nx_p * gx_raw + ny_p * gy_raw
    cw_ang = -np.arctan2(cross_ng, dot_ng)

    conv_end = seg_convex_end[safe_sid]
    conv_start = seg_convex_start[safe_sid]
    at_end = (t_along >= 1.0 - 1e-4) & (conv_end > 1e-6)
    at_start = (~at_end) & (t_along <= 1e-4) & (conv_start > 1e-6)
    if np.any(at_end):
        theta_map = np.where(at_end, theta_map + np.clip(cw_ang, 0.0, conv_end), theta_map)
    if np.any(at_start):
        theta_map = np.where(at_start, theta_map + np.clip(cw_ang, -conv_start, 0.0), theta_map)

    # Optional HSM corner-rounding smoothing (rounds sharp medial-axis corners like real CAM)
    if corner_smooth_mm > 1e-4:
        sigma_px = float(corner_smooth_mm) / max(float(mm_per_px), 1e-5)
        d_smooth = _gaussian_smooth_2d(d_signed, sigma_px)
        blend = np.clip(np.maximum(d_signed, 0.0) / max(float(corner_smooth_mm) * 1.5, 1e-4), 0.0, 1.0)
        d_signed = d_signed * (1.0 - blend) + d_smooth * blend

    # Step 6: Compute smooth inward unit normal, tight clean arc mask, and convergence-only medial mask!
    g_sigma = max(1.5, 0.55 * (float(corner_smooth_mm) / max(float(mm_per_px), 1e-5))) if corner_smooth_mm > 1e-4 else 1.5
    gx_blur = _gaussian_smooth_2d(gx_raw, g_sigma)
    gy_blur = _gaussian_smooth_2d(gy_raw, g_sigma)
    grad_coherence = np.clip(np.hypot(gx_blur, gy_blur), 0.0, 1.0)

    gx_unit = np.where(grad_coherence > 1e-5, gx_blur / np.maximum(grad_coherence, 1e-5), 1.0)
    gy_unit = np.where(grad_coherence > 1e-5, gy_blur / np.maximum(grad_coherence, 1e-5), 0.0)

    # Dedicated tight 1.5px coherence for arc_clean_mask so corner_smooth_mm never erases feed arcs near edges!
    if g_sigma > 1.6:
        gx_tight = _gaussian_smooth_2d(gx_raw, 1.5)
        gy_tight = _gaussian_smooth_2d(gy_raw, 1.5)
        arc_coherence = np.clip(np.hypot(gx_tight, gy_tight), 0.0, 1.0)
    else:
        arc_coherence = grad_coherence

    # Physically exact 1-pixel pass-arc discontinuity detector!
    # In the shader, each pass evaluates S = S0 + d_pass * Theta at CONSTANT d_pass across the pass,
    # so adjacent pixels p and q differ by (S0_q - S0_p) + d_mid * (Theta_q - Theta_p).
    # Evaluating at shared d_mid eliminates the spurious Theta * (d_q - d_p) term that falsely masked
    # outer perimeter loops whenever |Theta| accumulated beyond 4.0 radians!
    d_pos = np.maximum(d_signed, 0.0)
    s0_pad = np.pad(s0_map, ((1, 1), (1, 1)), mode="edge")
    th_pad = np.pad(theta_map, ((1, 1), (1, 1)), mode="edge")
    dp_pad = np.pad(d_pos, ((1, 1), (1, 1)), mode="edge")

    s0_c = s0_pad[1:-1, 1:-1]
    th_c = th_pad[1:-1, 1:-1]
    dp_c = dp_pad[1:-1, 1:-1]

    ds_left = np.abs((s0_c - s0_pad[1:-1, :-2]) + 0.5 * (dp_c + dp_pad[1:-1, :-2]) * (th_c - th_pad[1:-1, :-2]))
    ds_right = np.abs((s0_c - s0_pad[1:-1, 2:]) + 0.5 * (dp_c + dp_pad[1:-1, 2:]) * (th_c - th_pad[1:-1, 2:]))
    ds_up = np.abs((s0_c - s0_pad[:-2, 1:-1]) + 0.5 * (dp_c + dp_pad[:-2, 1:-1]) * (th_c - th_pad[:-2, 1:-1]))
    ds_down = np.abs((s0_c - s0_pad[2:, 1:-1]) + 0.5 * (dp_c + dp_pad[2:, 1:-1]) * (th_c - th_pad[2:, 1:-1]))
    max_ds = np.maximum.reduce([ds_left, ds_right, ds_up, ds_down])

    wrap_jump = (max_ds > max(4.0 * float(mm_per_px), 0.22)).astype(np.float32)
    wrap_soft = np.clip(_gaussian_smooth_2d(wrap_jump, 0.85) * 1.5, 0.0, 1.0)

    # Clean feed-arc visibility mask (0 strictly on medial axes & 1px loop wrap seam, 1 cleanly inside every pass)
    t_ac = np.clip((arc_coherence - 0.80) / (0.94 - 0.80), 0.0, 1.0)
    arc_clean_mask = ((t_ac * t_ac * (3.0 - 2.0 * t_ac)) * (1.0 - wrap_soft)).astype(np.float32)

    # Convergence-only medial-axis strength (for independent `交汇接刀痕`, strictly 0 on convex corners & wrap seams!)
    gxp = np.pad(gx_raw, ((0, 0), (1, 1)), mode="edge")
    gyp = np.pad(gy_raw, ((1, 1), (0, 0)), mode="edge")
    div_g = 0.5 * (gxp[:, 2:] - gxp[:, :-2]) + 0.5 * (gyp[2:, :] - gyp[:-2, :])
    med_sigma = min(max(1.8, 0.12 / max(float(mm_per_px), 1e-5)), 10.0)
    div_neg_blur = _gaussian_smooth_2d(np.minimum(div_g, 0.0), med_sigma)
    gx_med = _gaussian_smooth_2d(gx_raw, med_sigma)
    gy_med = _gaussian_smooth_2d(gy_raw, med_sigma)
    coh_med = np.clip(np.hypot(gx_med, gy_med), 0.0, 1.0)

    conv_gate = np.clip(-div_neg_blur * (med_sigma * 2.2), 0.0, 1.0)
    t_med = np.clip((0.94 - coh_med) / (0.94 - 0.45), 0.0, 1.0)
    med_drop = t_med * t_med * (3.0 - 2.0 * t_med)
    medial_strength = np.clip(
        np.maximum(conv_gate * 0.85, med_drop * np.clip(conv_gate * 2.0, 0.0, 1.0)),
        0.0,
        1.0,
    )
    medial_strength = np.where(d_signed > 1.5 * float(mm_per_px), medial_strength, 0.0).astype(np.float32)

    tile_main = np.empty((height, width, 4), dtype=np.float32)
    tile_main[..., 0] = d_signed
    tile_main[..., 1] = gx_unit
    tile_main[..., 2] = gy_unit
    tile_main[..., 3] = 1.0

    tile_aux = np.empty((height, width, 4), dtype=np.float32)
    tile_aux[..., 0] = theta_map
    tile_aux[..., 1] = arc_clean_mask
    tile_aux[..., 2] = medial_strength
    tile_aux[..., 3] = s0_map
    return tile_main, tile_aux


def _pack_tiles(tile_sizes, max_dim=MAX_ATLAS_DIM):
    """Simple shelf-packing of (w, h) tiles into a compact atlas.

    Returns (placements, atlas_w, atlas_h) where placements[i] = (ox, oy, w, h).
    """
    n = len(tile_sizes)
    if n == 1:
        w, h = tile_sizes[0]
        return [(0, 0, w, h)], w, h

    # Compute target atlas width from total area, clamped to max_dim
    total_area = sum(w * h for w, h in tile_sizes)
    max_tile_w = max(w for w, _ in tile_sizes)
    target_w = max(max_tile_w, int(math.ceil(math.sqrt(total_area * 1.15))))
    # Round up to multiple of 64
    target_w = min(max_dim, ((target_w + 63) // 64) * 64)

    order = sorted(range(n), key=lambda i: (tile_sizes[i][1], tile_sizes[i][0]), reverse=True)
    placements = [None] * n
    cur_x = 0
    cur_y = 0
    row_h = 0
    used_w = 0
    pad = 4

    for idx in order:
        w, h = tile_sizes[idx]
        if cur_x > 0 and cur_x + w > target_w:
            cur_x = 0
            cur_y += row_h + pad
            row_h = 0
        placements[idx] = (cur_x, cur_y, w, h)
        cur_x += w + pad
        used_w = max(used_w, cur_x - pad)
        row_h = max(row_h, h)

    atlas_w = max(64, used_w)
    atlas_h = max(64, cur_y + row_h)
    return placements, atlas_w, atlas_h


def _resolve_cache_dir(scene):
    """Resolve distance-field cache directory to an absolute writable path."""
    raw = scene.cnc_toolpath.cache_dir.strip() if hasattr(scene, "cnc_toolpath") else ""
    if raw:
        if raw.startswith("//"):
            if bpy.data.filepath:
                path = bpy.path.abspath(raw)
            else:
                sub = raw[2:].lstrip("/\\") or "cnc_toolpath_cache"
                path = os.path.join(bpy.app.tempdir, sub)
        else:
            path = os.path.abspath(bpy.path.abspath(raw))
    else:
        if bpy.data.filepath:
            path = os.path.join(os.path.dirname(bpy.data.filepath), "cnc_toolpath_cache")
        else:
            path = os.path.join(bpy.app.tempdir, "cnc_toolpath_cache")

    try:
        os.makedirs(path, exist_ok=True)
        return path
    except OSError:
        fallback = os.path.join(bpy.app.tempdir, "cnc_toolpath_cache")
        os.makedirs(fallback, exist_ok=True)
        return fallback


def _sanitize_filename(name):
    return re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "_", name).strip("_") or "object"


def _save_float_exr_image(img, filepath):
    """Save 32-bit float image to OpenEXR without clamping negative or >1 values."""
    img.filepath_raw = filepath
    img.file_format = "OPEN_EXR"
    # Ensure raw float data is written cleanly without view transform
    try:
        img.save()
        return True
    except Exception:
        return False


def bake_object_planar_distance_field(obj, scene, kind="POCKET"):
    """Bake 2D signed Euclidean distance field & planar UVs for either `_刀路` (POCKET) or `_平面` (FLAT).

    Reads resolution & corner smoothing strictly from `obj.cnc_toolpath` (per-object scoped).
    Returns dict with keys: ok, face_count, group_count, image, message.
    """
    if obj is None or obj.type != "MESH":
        return {"ok": False, "face_count": 0, "group_count": 0, "image": None, "message": "Non-mesh object"}

    is_flat = (kind == "FLAT")
    target_slots = get_flat_material_indices(obj) if is_flat else get_pocket_material_indices(obj)
    uv_df_name = UV_FLAT_DF if is_flat else UV_POCKET_DF
    uv_local_name = UV_FLAT_LOCAL if is_flat else UV_POCKET_LOCAL
    img_prefix = "CNC_FLAT_DF_" if is_flat else "CNC_DF_"
    file_suffix = "_cnc_flat_df.exr" if is_flat else "_cnc_df.exr"

    mesh = obj.data
    scale_xyz = _safe_scale(obj)
    op = obj.cnc_toolpath

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()

    target_faces = [f.index for f in bm.faces if f.material_index in target_slots]
    if not target_faces:
        bm.free()
        if is_flat:
            op.flat_face_count = 0
            op.flat_group_count = 0
            op.flat_df_valid = False
        else:
            op.pocket_face_count = 0
            op.pocket_group_count = 0
            op.pocket_df_valid = False
        return {"ok": True, "face_count": 0, "group_count": 0, "image": None, "message": "No planar faces"}

    # Cluster into planar groups
    raw_groups = _cluster_planar_faces(bm, target_faces, scale_xyz)
    groups = [
        _extract_group_2d_data(bm, f_indices, u_ax, v_ax, scale_xyz)
        for (f_indices, u_ax, v_ax, _n_ax) in raw_groups
    ]

    # Per-object resolution & HSM corner smoothing
    group_res = int(op.flat_group_resolution if is_flat else op.group_resolution)
    corner_smooth_mm = float(op.flat_corner_smooth_mm if is_flat else op.corner_smooth_mm)
    max_span_mm = max(
        max(g["max_x"] - g["min_x"], g["max_y"] - g["min_y"], 1e-3)
        for g in groups
    )
    margin_px = 6
    base_mm_per_px = max_span_mm / max(group_res - 2 * margin_px, 32)

    # First pass tile sizes
    tile_sizes = []
    for g in groups:
        span_x = max(g["max_x"] - g["min_x"], 1e-3)
        span_y = max(g["max_y"] - g["min_y"], 1e-3)
        w = int(math.ceil(span_x / base_mm_per_px)) + 2 * margin_px
        h = int(math.ceil(span_y / base_mm_per_px)) + 2 * margin_px
        if max(w, h) < MIN_TILE_DIM:
            scale_up = MIN_TILE_DIM / max(w, h, 1)
            w = max(32, int(math.ceil(w * scale_up)))
            h = max(32, int(math.ceil(h * scale_up)))
        w = min(w, group_res)
        h = min(h, group_res)
        tile_sizes.append((w, h))

    # Pack tiles; if atlas exceeds MAX_ATLAS_DIM, uniformly scale tiles down to fit
    placements, atlas_w, atlas_h = _pack_tiles(tile_sizes, max_dim=max(MAX_ATLAS_DIM, group_res))
    max_allowed = max(MAX_ATLAS_DIM, group_res)
    if max(atlas_w, atlas_h) > max_allowed:
        shrink = max_allowed / float(max(atlas_w, atlas_h))
        tile_sizes = [
            (max(32, int(w * shrink)), max(32, int(h * shrink)))
            for (w, h) in tile_sizes
        ]
        placements, atlas_w, atlas_h = _pack_tiles(tile_sizes, max_dim=max_allowed)

    # Allocate dual-half float32 RGBA atlas (Left half: [d, gx, gy, 1]; Right half: [Theta, arc_clean, medial, S0])
    atlas_w_full = atlas_w * 2
    atlas = np.zeros((atlas_h, atlas_w_full, 4), dtype=np.float32)
    atlas[:, :atlas_w, 1] = 1.0
    atlas[:, :atlas_w, 3] = 1.0
    atlas[:, atlas_w:, 1] = 1.0

    # Ensure UV layers exist without altering user's active UV layer
    uv_df_layer = bm.loops.layers.uv.get(uv_df_name)
    if uv_df_layer is None:
        uv_df_layer = bm.loops.layers.uv.new(uv_df_name)
    uv_local_layer = bm.loops.layers.uv.get(uv_local_name)
    if uv_local_layer is None:
        uv_local_layer = bm.loops.layers.uv.new(uv_local_name)

    # Bake each planar group into its dual-half atlas tiles and assign UVs (left half u in [0, 0.5])
    for g, (ox, oy, tw, th) in zip(groups, placements):
        span_x = max(g["max_x"] - g["min_x"], 1e-4)
        span_y = max(g["max_y"] - g["min_y"], 1e-4)
        avail_w = max(tw - 2 * margin_px, 4)
        avail_h = max(th - 2 * margin_px, 4)
        mm_per_px = max(span_x / avail_w, span_y / avail_h)

        used_px_w = span_x / mm_per_px
        used_px_h = span_y / mm_per_px
        pad_x = 0.5 * (tw - used_px_w)
        pad_y = 0.5 * (th - used_px_h)

        def _mm_to_tile_px(xmm, ymm):
            return (
                (xmm - g["min_x"]) / mm_per_px + pad_x,
                (ymm - g["min_y"]) / mm_per_px + pad_y,
            )

        segs_px = [
            (_mm_to_tile_px(a[0], a[1]), _mm_to_tile_px(b[0], b[1]))
            for (a, b) in g["boundary_segs"]
        ]
        tris_px = [
            (
                _mm_to_tile_px(p0[0], p0[1]),
                _mm_to_tile_px(p1[0], p1[1]),
                _mm_to_tile_px(p2[0], p2[1]),
            )
            for (p0, p1, p2) in g["tris_2d"]
        ]

        tile_main, tile_aux = _compute_tile_sdf(
            segs_px, tris_px, tw, th, mm_per_px, corner_smooth_mm=corner_smooth_mm
        )
        atlas[oy:oy + th, ox:ox + tw, :] = tile_main
        atlas[oy:oy + th, atlas_w + ox:atlas_w + ox + tw, :] = tile_aux

        u_ax = g["u_axis"]
        v_ax = g["v_axis"]
        cx_mm = g["cx_mm"]
        cy_mm = g["cy_mm"]
        inv_aw = 1.0 / float(atlas_w_full)
        inv_ah = 1.0 / float(atlas_h)

        for fi in g["faces"]:
            f = bm.faces[fi]
            for loop in f.loops:
                p = _scaled_pos(loop.vert.co, scale_xyz)
                xmm = p.dot(u_ax) * 1000.0
                ymm = p.dot(v_ax) * 1000.0
                tx, ty = _mm_to_tile_px(xmm, ymm)
                loop[uv_df_layer].uv = ((ox + tx) * inv_aw, (oy + ty) * inv_ah)
                loop[uv_local_layer].uv = (xmm - cx_mm, ymm - cy_mm)

    prev_active_uv_name = mesh.uv_layers.active.name if mesh.uv_layers.active else None
    prev_render_uv_name = next((u.name for u in mesh.uv_layers if u.active_render), None)

    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    if prev_active_uv_name and prev_active_uv_name in mesh.uv_layers:
        mesh.uv_layers.active = mesh.uv_layers[prev_active_uv_name]
    if prev_render_uv_name and prev_render_uv_name in mesh.uv_layers:
        mesh.uv_layers[prev_render_uv_name].active_render = True

    img_name = f"{img_prefix}{obj.name}"
    existing = bpy.data.images.get(img_name)
    if existing is not None and (
        existing.size[0] != atlas_w_full or existing.size[1] != atlas_h or not existing.is_float
    ):
        bpy.data.images.remove(existing, do_unlink=True)
        existing = None

    if existing is None:
        img = bpy.data.images.new(
            name=img_name,
            width=atlas_w_full,
            height=atlas_h,
            alpha=True,
            float_buffer=True,
        )
    else:
        img = existing
        img.source = "GENERATED"

    img.colorspace_settings.name = "Non-Color"
    img.alpha_mode = "CHANNEL_PACKED"
    img.pixels.foreach_set(atlas.ravel())
    img.update()

    cache_dir = _resolve_cache_dir(scene)
    exr_path = os.path.join(cache_dir, f"{_sanitize_filename(obj.name)}{file_suffix}")
    saved = _save_float_exr_image(img, exr_path)
    if saved:
        img.source = "FILE"
        img.filepath = exr_path
        img.reload()
        img.colorspace_settings.name = "Non-Color"
        img.alpha_mode = "CHANNEL_PACKED"
    else:
        try:
            img.pack()
        except Exception:
            pass

    if is_flat:
        op.flat_face_count = len(target_faces)
        op.flat_group_count = len(groups)
        op.flat_df_valid = True
        op.flat_df_image_name = img.name
    else:
        op.pocket_face_count = len(target_faces)
        op.pocket_group_count = len(groups)
        op.pocket_df_valid = True
        op.pocket_df_image_name = img.name

    return {
        "ok": True,
        "face_count": len(target_faces),
        "group_count": len(groups),
        "image": img,
        "atlas_size": (atlas_w, atlas_h),
        "message": f"{len(target_faces)} faces / {len(groups)} groups ({atlas_w}x{atlas_h})",
    }


def bake_object_pocket_distance_field(obj, scene):
    return bake_object_planar_distance_field(obj, scene, kind="POCKET")


def bake_object_flat_distance_field(obj, scene):
    return bake_object_planar_distance_field(obj, scene, kind="FLAT")
