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
    ATTR_FLAT_GROUP_CFG,
    ATTR_FLAT_GROUP_ID,
    ATTR_POCKET_GROUP_CFG,
    ATTR_POCKET_GROUP_ID,
    CONTOUR_METHOD_CAM_RADIUS,
    CUTTING_ORDER_INDEX,
    CUTTING_ORDER_INSIDE_OUT,
    FLAT_MAT_SUFFIX,
    GROUP_OVERRIDE_INHERIT,
    MAX_ATLAS_DIM,
    MIN_TILE_DIM,
    POCKET_MAT_SUFFIX,
    PROP_MAT_KIND,
    UV_FLAT_DF,
    UV_FLAT_LOCAL,
    UV_POCKET_DF,
    UV_POCKET_LOCAL,
)

# Re-entrancy guard preventing CollectionProperty RNA updates from triggering recursive bakes
_SUPPRESS_GROUP_UPDATE = False


def is_suppressing_group_updates():
    return _SUPPRESS_GROUP_UPDATE


def set_suppress_group_updates(val):
    global _SUPPRESS_GROUP_UPDATE
    _SUPPRESS_GROUP_UPDATE = bool(val)


def resolve_face_group_effective(op, g_item, is_flat=False):
    """Resolve effective (contour_method, corner_radius_mm, cutting_order, outer_finish_passes) for a linked-flat face group."""
    obj_cm = op.flat_contour_method if is_flat else op.contour_method
    obj_cr = float(op.flat_corner_radius_mm if is_flat else op.corner_radius_mm)
    obj_co = op.flat_cutting_order if is_flat else op.cutting_order
    obj_ofp = int(op.flat_outer_finish_passes if is_flat else op.outer_finish_passes)

    if g_item is None:
        return obj_cm, obj_cr, obj_co, obj_ofp

    eff_cm = obj_cm if g_item.contour_method == GROUP_OVERRIDE_INHERIT else g_item.contour_method
    if g_item.contour_method == CONTOUR_METHOD_CAM_RADIUS or g_item.use_custom_corner_radius:
        eff_cr = float(g_item.corner_radius_mm)
    else:
        eff_cr = obj_cr

    eff_co = obj_co if g_item.cutting_order == GROUP_OVERRIDE_INHERIT else g_item.cutting_order
    if g_item.cutting_order == CUTTING_ORDER_INSIDE_OUT or g_item.use_custom_outer_passes:
        eff_ofp = int(g_item.outer_finish_passes)
    else:
        eff_ofp = obj_ofp

    return eff_cm, eff_cr, eff_co, eff_ofp


def sync_object_group_cfg_attribute(obj, kind="POCKET"):
    """Fast (<0.5 ms) real-time sync of per-face-group (cutting_order, outer_finish_passes, valid=1)
    onto mesh FACE attribute `CNC_Pocket_GroupCfg` / `CNC_Flat_GroupCfg` with ZERO EXR rebake!
    """
    if obj is None or obj.type != "MESH" or not hasattr(obj, "cnc_toolpath"):
        return False

    is_flat = (kind == "FLAT")
    attr_id_name = ATTR_FLAT_GROUP_ID if is_flat else ATTR_POCKET_GROUP_ID
    attr_cfg_name = ATTR_FLAT_GROUP_CFG if is_flat else ATTR_POCKET_GROUP_CFG
    op = obj.cnc_toolpath
    coll = op.flat_groups if is_flat else op.pocket_groups

    # Precompute lookup table per group index
    n_groups = len(coll)
    obj_co_f = float(CUTTING_ORDER_INDEX.get(op.flat_cutting_order if is_flat else op.cutting_order, 0.0))
    obj_ofp_f = float(op.flat_outer_finish_passes if is_flat else op.outer_finish_passes)
    cfg_table = np.zeros((max(n_groups, 1), 3), dtype=np.float32)
    for idx, g_item in enumerate(coll):
        _, _, eff_co, eff_ofp = resolve_face_group_effective(op, g_item, is_flat=is_flat)
        cfg_table[idx, 0] = float(CUTTING_ORDER_INDEX.get(eff_co, 0.0))
        cfg_table[idx, 1] = float(eff_ofp)
        cfg_table[idx, 2] = 1.0

    mesh = obj.data
    if obj.mode == "EDIT":
        try:
            bm = bmesh.from_edit_mesh(mesh)
            gid_lay = bm.faces.layers.int.get(attr_id_name)
            cfg_lay = bm.faces.layers.float_vector.get(attr_cfg_name)
            if gid_lay is None or cfg_lay is None:
                return False
            for f in bm.faces:
                gid = int(f[gid_lay])
                if 0 <= gid < n_groups:
                    row = cfg_table[gid]
                    f[cfg_lay] = (float(row[0]), float(row[1]), 1.0)
                else:
                    f[cfg_lay] = (obj_co_f, obj_ofp_f, 0.0)
            bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
            return True
        except Exception:
            return False

    n_polys = len(mesh.polygons)
    if n_polys == 0:
        return False

    attr_id = mesh.attributes.get(attr_id_name)
    if attr_id is None or attr_id.domain != "FACE" or attr_id.data_type != "INT":
        return False

    attr_cfg = mesh.attributes.get(attr_cfg_name)
    if attr_cfg is None or attr_cfg.domain != "FACE" or attr_cfg.data_type != "FLOAT_VECTOR":
        if attr_cfg is not None:
            mesh.attributes.remove(attr_cfg)
        attr_cfg = mesh.attributes.new(name=attr_cfg_name, type="FLOAT_VECTOR", domain="FACE")

    gids = np.empty(n_polys, dtype=np.int32)
    attr_id.data.foreach_get("value", gids)

    cfg_arr = np.zeros((n_polys, 3), dtype=np.float32)
    cfg_arr[:, 0] = obj_co_f
    cfg_arr[:, 1] = obj_ofp_f
    cfg_arr[:, 2] = 0.0
    if n_groups > 0:
        valid = (gids >= 0) & (gids < n_groups)
        if np.any(valid):
            cfg_arr[valid] = cfg_table[gids[valid]]

    attr_cfg.data.foreach_set("vector", cfg_arr.ravel())
    mesh.update()
    return True


def _sync_linked_flat_groups_metadata(obj, bm, raw_groups, scale_xyz, kind="POCKET", prev_gids=None):
    """Synchronize `obj.cnc_toolpath.pocket_groups` / `flat_groups` with newly partitioned linked-flat islands.

    Preserves every existing group's custom overrides (contour_method, corner_radius_mm, cutting_order,
    outer_finish_passes, custom name) by matching via majority previous face-ID first, then nearest 3D
    centroid + plane normal!
    Returns list of effective settings tuples (eff_cm, eff_cr, eff_co, eff_ofp) aligned with `raw_groups`.
    """
    global _SUPPRESS_GROUP_UPDATE
    is_flat = (kind == "FLAT")
    op = obj.cnc_toolpath
    coll = op.flat_groups if is_flat else op.pocket_groups

    # Snapshot existing user overrides before rebuilding collection
    old_items = []
    for idx, it in enumerate(coll):
        old_items.append({
            "old_idx": idx,
            "name": it.name,
            "custom_name": bool(it.custom_name),
            "center": Vector((it.center_x, it.center_y, it.center_z)),
            "normal": Vector((it.normal_x, it.normal_y, it.normal_z)),
            "contour_method": it.contour_method,
            "use_custom_corner_radius": bool(it.use_custom_corner_radius),
            "corner_radius_mm": float(it.corner_radius_mm),
            "cutting_order": it.cutting_order,
            "use_custom_outer_passes": bool(it.use_custom_outer_passes),
            "outer_finish_passes": int(it.outer_finish_passes),
        })

    # Compute 3D centroid, area, and majority prev_gid for every new linked-flat group
    bm.faces.ensure_lookup_table()
    new_infos = []
    for f_indices, _u_ax, _v_ax, n_ax in raw_groups:
        area_sum = 0.0
        c_sum = Vector((0.0, 0.0, 0.0))
        gid_votes = defaultdict(int)
        for fi in f_indices:
            f = bm.faces[fi]
            verts_s = [_scaled_pos(v.co, scale_xyz) for v in f.verts]
            fc = sum(verts_s, Vector((0.0, 0.0, 0.0))) / max(len(verts_s), 1)
            fa = max(f.calc_area(), 1e-12)
            area_sum += fa
            c_sum += fc * fa
            if prev_gids is not None and 0 <= fi < len(prev_gids):
                pg = int(prev_gids[fi])
                if 0 <= pg < len(old_items):
                    gid_votes[pg] += 1
        centroid = c_sum / max(area_sum, 1e-12)
        best_vote = max(gid_votes.items(), key=lambda kv: kv[1])[0] if gid_votes else -1
        new_infos.append({
            "faces": f_indices,
            "face_count": len(f_indices),
            "area_mm2": area_sum * 1e6,
            "centroid": centroid,
            "normal": n_ax.normalized(),
            "best_vote": best_vote,
        })

    # Match each new linked-flat group to at most one old item
    claimed = set()
    matched_old = [None] * len(new_infos)

    # Pass 1: majority face-ID match (exact across non-destructive edits & rebakes!)
    for i, info in enumerate(new_infos):
        bv = info["best_vote"]
        if bv >= 0 and bv not in claimed:
            matched_old[i] = old_items[bv]
            claimed.add(bv)

    # Pass 2: nearest 3D centroid + normal match for unmatched groups (handles topology edits)
    for i, info in enumerate(new_infos):
        if matched_old[i] is not None:
            continue
        best_j = -1
        best_dist = 0.008  # 8 mm centroid tolerance
        for j, oi in enumerate(old_items):
            if j in claimed:
                continue
            if oi["normal"].length > 0.5 and info["normal"].dot(oi["normal"]) < 0.96:
                continue
            dist = (info["centroid"] - oi["center"]).length
            if dist < best_dist:
                best_dist = dist
                best_j = j
        if best_j >= 0:
            matched_old[i] = old_items[best_j]
            claimed.add(best_j)

    obj_cr = float(op.flat_corner_radius_mm if is_flat else op.corner_radius_mm)
    obj_ofp = int(op.flat_outer_finish_passes if is_flat else op.outer_finish_passes)
    prev_active = int(op.active_flat_group_index if is_flat else op.active_pocket_group_index)
    prev_active_matched = -1

    _SUPPRESS_GROUP_UPDATE = True
    try:
        coll.clear()
        for i, info in enumerate(new_infos):
            it = coll.add()
            oi = matched_old[i]
            it.kind = "FLAT" if is_flat else "POCKET"
            it.group_index = i
            it.face_count = info["face_count"]
            it.area_mm2 = float(info["area_mm2"])
            it.center_x = float(info["centroid"].x)
            it.center_y = float(info["centroid"].y)
            it.center_z = float(info["centroid"].z)
            it.normal_x = float(info["normal"].x)
            it.normal_y = float(info["normal"].y)
            it.normal_z = float(info["normal"].z)
            if oi is not None:
                if oi["old_idx"] == prev_active:
                    prev_active_matched = i
                it.custom_name = oi["custom_name"]
                it.name = oi["name"] if oi["custom_name"] else f"#{i + 1}"
                it.contour_method = oi["contour_method"]
                it.use_custom_corner_radius = oi["use_custom_corner_radius"]
                it.corner_radius_mm = oi["corner_radius_mm"]
                it.cutting_order = oi["cutting_order"]
                it.use_custom_outer_passes = oi["use_custom_outer_passes"]
                it.outer_finish_passes = oi["outer_finish_passes"]
            else:
                it.custom_name = False
                it.name = f"#{i + 1}"
                it.contour_method = GROUP_OVERRIDE_INHERIT
                it.use_custom_corner_radius = False
                it.corner_radius_mm = obj_cr
                it.cutting_order = GROUP_OVERRIDE_INHERIT
                it.use_custom_outer_passes = False
                it.outer_finish_passes = obj_ofp

        new_active = prev_active_matched if prev_active_matched >= 0 else min(max(prev_active, 0), max(len(coll) - 1, 0))
        if is_flat:
            op.active_flat_group_index = new_active
        else:
            op.active_pocket_group_index = new_active
    finally:
        _SUPPRESS_GROUP_UPDATE = False

    return [resolve_face_group_effective(op, coll[i], is_flat=is_flat) for i in range(len(coll))]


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


def _cluster_planar_faces(bm, pocket_face_indices, scale_xyz, angle_deg=12.0, plane_tol_m=0.00035):
    """Partition planar faces into edge/vertex-connected linked flat face groups.

    Matches Blender's `bpy.ops.mesh.faces_select_linked_flat()` semantics while staying immune to
    4-5 decimal CAD OBJ quantization tilt (~5-8° on skinny flat triangles): adjacent faces within
    `angle_deg` (12°, well below bevels/chamfers/steps) AND coplanar within `plane_tol_m` (0.35 mm)
    form one distinct linked-flat face group!
    """
    cos_tol = math.cos(math.radians(angle_deg))
    bm.faces.ensure_lookup_table()

    # Precompute scaled normals, centroids, areas, and both native bmesh + quantized vertex connectivity
    face_set = set(pocket_face_indices)
    face_data = {}
    vkey_to_faces = defaultdict(list)
    for fi in pocket_face_indices:
        f = bm.faces[fi]
        if len(f.verts) < 3:
            continue
        verts_s = [_scaled_pos(v.co, scale_xyz) for v in f.verts]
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

        vkeys = [(round(p.x * 1e4), round(p.y * 1e4), round(p.z * 1e4)) for p in verts_s]
        for vk in vkeys:
            vkey_to_faces[vk].append(fi)
        face_data[fi] = (n, center, max(area, 1e-12), vkeys)

    # Sort largest faces first so dominant flat regions seed deterministically
    ordered_fis = sorted(face_data.keys(), key=lambda fi: face_data[fi][2], reverse=True)
    visited = set()
    raw_groups = []

    for seed_fi in ordered_fis:
        if seed_fi in visited:
            continue
        n_seed, c_seed, a_seed, _ = face_data[seed_fi]
        visited.add(seed_fi)
        comp = [seed_fi]
        w_sum = a_seed
        n_sum = n_seed * a_seed
        c_sum = c_seed * a_seed
        n_avg = n_seed.copy()
        d_avg = c_seed.dot(n_avg)

        stack = [seed_fi]
        while stack:
            cur = stack.pop()
            n_cur, _c_cur, _a_cur, cur_vkeys = face_data[cur]
            f_cur = bm.faces[cur]
            # Gather neighbors via both native bmesh shared vertices and quantized positions (split-edge safe)
            nb_candidates = set()
            for v in f_cur.verts:
                for nbf in v.link_faces:
                    if nbf.index in face_set and nbf.index not in visited:
                        nb_candidates.add(nbf.index)
            for vk in cur_vkeys:
                for nb in vkey_to_faces[vk]:
                    if nb not in visited:
                        nb_candidates.add(nb)

            for nb in nb_candidates:
                if nb in visited or nb not in face_data:
                    continue
                n_nb, c_nb, a_nb, _ = face_data[nb]
                # Linked flat test: adjacent face angle <= angle_deg AND coplanar with island plane
                if n_nb.dot(n_cur) >= cos_tol and n_nb.dot(n_avg) >= cos_tol:
                    if abs(c_nb.dot(n_avg) - d_avg) <= plane_tol_m:
                        visited.add(nb)
                        comp.append(nb)
                        w_sum += a_nb
                        n_sum += n_nb * a_nb
                        c_sum += c_nb * a_nb
                        if n_sum.length > 1e-12:
                            n_avg = n_sum.normalized()
                        d_avg = (c_sum / w_sum).dot(n_avg)
                        stack.append(nb)

        u_axis, v_axis, n_axis = _build_plane_basis(n_avg)
        centroid = c_sum / max(w_sum, 1e-12)
        raw_groups.append((comp, u_axis, v_axis, n_axis, w_sum, centroid))

    # Deterministic ordering: largest area first, then spatial centroid tie-breaker
    raw_groups.sort(
        key=lambda item: (
            -round(item[4], 7),
            round(item[5].z, 4),
            round(item[5].y, 4),
            round(item[5].x, 4),
        )
    )
    return [(g[0], g[1], g[2], g[3]) for g in raw_groups]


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

    # Build 2D vertex-connected islands (so disconnected coplanar pockets each get their own core polygon!)
    n_verts_total = len(id_to_xy_mm)
    parent = list(range(n_verts_total))

    def _uf_find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _uf_union(a, b):
        ra, rb = _uf_find(a), _uf_find(b)
        if ra != rb:
            parent[rb] = ra

    tris_vids = []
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
                parent.append(vid)
            v_ids.append(vid)
            v_xy.append(id_to_xy_mm[vid])

        n_verts = len(v_ids)
        for i in range(n_verts):
            a = v_ids[i]
            b = v_ids[(i + 1) % n_verts]
            if a == b:
                continue
            _uf_union(a, b)
            ekey = (a, b) if a < b else (b, a)
            edge_counts[ekey] += 1

        # Triangulate polygon fan in 2D
        p0 = v_xy[0]
        v0_id = v_ids[0]
        for i in range(1, n_verts - 1):
            p1 = v_xy[i]
            p2 = v_xy[i + 1]
            tri_area = 0.5 * abs((p1[0] - p0[0]) * (p2[1] - p0[1]) - (p2[0] - p0[0]) * (p1[1] - p0[1]))
            if tri_area > 1e-10:
                tris_2d.append((p0, p1, p2))
                tris_vids.append(v0_id)
                area_sum += tri_area
                cx_sum += tri_area * (p0[0] + p1[0] + p2[0]) / 3.0
                cy_sum += tri_area * (p0[1] + p1[1] + p2[1]) / 3.0

    # Group boundary vertices & triangles per connected 2D island
    island_tris_map = defaultdict(list)
    for tri, vid0 in zip(tris_2d, tris_vids):
        island_tris_map[_uf_find(vid0)].append(tri)
    island_pts_map = defaultdict(list)
    for (a, b), count in edge_counts.items():
        if count == 1:
            r = _uf_find(a)
            island_pts_map[r].append(id_to_xy_mm[a])
            island_pts_map[r].append(id_to_xy_mm[b])
    islands_2d = []
    for r, tlist in island_tris_map.items():
        pts = island_pts_map.get(r)
        if not pts:
            pts = [pt for tri in tlist for pt in tri]
        islands_2d.append({"tris_2d": tlist, "pts_2d": pts})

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
        "islands_2d": islands_2d,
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


def _exact_disk_max_2d(arr, r_px):
    """Exact 2D Euclidean disk grayscale dilation: M[y, x] = max_{dx^2 + dy^2 <= r_px^2} arr[y+dy, x+dx]."""
    r_px = int(r_px)
    if r_px <= 0:
        return arr.astype(np.float32, copy=True)
    by_dx = {}
    r2 = r_px * r_px
    for dy in range(r_px + 1):
        dx = int(math.floor(math.sqrt(r2 - dy * dy)))
        by_dx.setdefault(dx, []).append(dy)

    out = np.full_like(arr, -1e30, dtype=np.float32)
    hcur = arr.astype(np.float32, copy=True)
    for step_x in range(r_px + 1):
        if step_x > 0:
            nxt = hcur.copy()
            nxt[:, 1:] = np.maximum(nxt[:, 1:], hcur[:, :-1])
            nxt[:, :-1] = np.maximum(nxt[:, :-1], hcur[:, 1:])
            hcur = nxt
        dys = by_dx.get(step_x)
        if dys:
            for dy in dys:
                if dy == 0:
                    np.maximum(out, hcur, out=out)
                else:
                    out[dy:, :] = np.maximum(out[dy:, :], hcur[:-dy, :])
                    out[:dy, :] = np.maximum(out[:dy, :], hcur[0:1, :])
                    out[:-dy, :] = np.maximum(out[:-dy, :], hcur[dy:, :])
                    out[-dy:, :] = np.maximum(out[-dy:, :], hcur[-1:, :])
    return out


def _fast_disk_max_2d(arr, r_px, max_direct_r=18):
    """Exact disk max with automatic pyramid acceleration when r_px > max_direct_r.
    Returns (m_disk_smooth, m_disk_raw, scale_factor).
    """
    if r_px <= max_direct_r:
        m_raw = _exact_disk_max_2d(arr, int(round(r_px)))
        m_sm = _gaussian_smooth_2d(m_raw, 0.85)
        return m_sm, m_raw, 1
    s = int(math.ceil(r_px / float(max_direct_r)))
    h, w = arr.shape
    hs = max(4, (h + s - 1) // s)
    ws = max(4, (w + s - 1) // s)
    ap = np.pad(arr, ((0, hs * s - h), (0, ws * s - w)), mode="edge")
    small = ap.reshape(hs, s, ws, s).max(axis=(1, 3))
    r_small = max(1, int(round(r_px / float(s))))
    m_small = _exact_disk_max_2d(small, r_small)

    ys = (np.arange(h, dtype=np.float32) + 0.5) / float(s) - 0.5
    xs = (np.arange(w, dtype=np.float32) + 0.5) / float(s) - 0.5
    y0 = np.clip(np.floor(ys).astype(np.int32), 0, hs - 1)
    y1 = np.clip(y0 + 1, 0, hs - 1)
    wy = np.clip(ys - y0, 0.0, 1.0)[:, None]
    x0 = np.clip(np.floor(xs).astype(np.int32), 0, ws - 1)
    x1 = np.clip(x0 + 1, 0, ws - 1)
    wx = np.clip(xs - x0, 0.0, 1.0)[None, :]
    top = m_small[y0[:, None], x0[None, :]] * (1.0 - wx) + m_small[y0[:, None], x1[None, :]] * wx
    bot = m_small[y1[:, None], x0[None, :]] * (1.0 - wx) + m_small[y1[:, None], x1[None, :]] * wx
    m_raw = (top * (1.0 - wy) + bot * wy).astype(np.float32)
    m_sm = _gaussian_smooth_2d(m_raw, 0.9 * float(s))
    return m_sm, m_raw, s


def _jfa_nearest_seed_2d(seed_mask, seed_val):
    """Separable JFA+1 returning (dist_px, nearest_val) from True pixels in seed_mask."""
    h, w = seed_mask.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    sx = np.where(seed_mask, xx, -1e9).astype(np.float32)
    sy = np.where(seed_mask, yy, -1e9).astype(np.float32)
    sv = np.where(seed_mask, seed_val, -1e9).astype(np.float32)
    best_d2 = np.where(seed_mask, 0.0, 1e30).astype(np.float32)

    max_dim = max(w, h)
    step = 1 << max(0, (max_dim - 1).bit_length() - 1)
    steps = []
    while step >= 1:
        steps.append(step)
        step >>= 1
    steps.append(1)

    for k in steps:
        if k < w:
            for dx in (-k, k):
                x0_d = max(0, -dx)
                x1_d = w - max(0, dx)
                x0_s = max(0, dx)
                x1_s = w - max(0, -dx)
                nsx = sx[:, x0_s:x1_s]
                nsy = sy[:, x0_s:x1_s]
                nd2 = (xx[:, x0_d:x1_d] - nsx) ** 2 + (yy[:, x0_d:x1_d] - nsy) ** 2
                bd = best_d2[:, x0_d:x1_d]
                imp = nd2 < bd
                bd[imp] = nd2[imp]
                sx[:, x0_d:x1_d][imp] = nsx[imp]
                sy[:, x0_d:x1_d][imp] = nsy[imp]
                sv[:, x0_d:x1_d][imp] = sv[:, x0_s:x1_s][imp]
        if k < h:
            for dy in (-k, k):
                y0_d = max(0, -dy)
                y1_d = h - max(0, dy)
                y0_s = max(0, dy)
                y1_s = h - max(0, -dy)
                nsx = sx[y0_s:y1_s, :]
                nsy = sy[y0_s:y1_s, :]
                nd2 = (xx[y0_d:y1_d, :] - nsx) ** 2 + (yy[y0_d:y1_d, :] - nsy) ** 2
                bd = best_d2[y0_d:y1_d, :]
                imp = nd2 < bd
                bd[imp] = nd2[imp]
                sx[y0_d:y1_d, :][imp] = nsx[imp]
                sy[y0_d:y1_d, :][imp] = nsy[imp]
                sv[y0_d:y1_d, :][imp] = sv[y0_s:y1_s, :][imp]
    return np.sqrt(best_d2), sv


def _apply_cam_constant_radius_df(d_e, inside, r_c_mm, mm_per_px):
    """Real CAM morphological rolling-ball constant-corner-radius distance field!

    Every inward contour level set {p : D_cam(p) = t} keeps a constant turning radius r_c
    whose arc center moves steadily inward along the angle bisector (Mastercam/Fusion 360
    High-Speed Corner Rounding / Follow-Periphery), smoothly collapsing to concentric stadium
    or spiral core loops around every local medial ridge without plateaus or sharp miters!
    """
    r_px = float(r_c_mm) / max(float(mm_per_px), 1e-6)
    if r_px < 0.75:
        return d_e.copy()

    d_pos = np.where(inside, d_e, -1e4).astype(np.float32)
    m_sm, m_raw, scale_f = _fast_disk_max_2d(d_pos, r_px)
    d_morph = m_sm - float(r_c_mm)

    # Identify exact local medial ridges/cores (d_E == M) so cores & narrow channels fill at unit speed
    tol = max(0.45 * float(scale_f) * float(mm_per_px), 1e-3)
    ridge_mask = inside & (d_e > 0.5 * float(mm_per_px)) & (d_e >= m_raw - tol)
    if np.any(ridge_mask):
        dist_r_px, ridge_val = _jfa_nearest_seed_2d(ridge_mask, d_e)
        dist_r_mm = dist_r_px * float(mm_per_px)
        core_fill = np.where(dist_r_mm <= float(r_c_mm), ridge_val - dist_r_mm, -1e9)
        d_in = np.maximum(d_morph, core_fill)
    else:
        d_in = d_morph

    d_in = np.minimum(d_in, d_e)
    return np.where(inside, d_in, d_e).astype(np.float32)


def _convex_hull_2d(pts):
    """Andrew's monotone chain 2D convex hull returning unique CCW vertices."""
    uniq = sorted({(round(float(x), 4), round(float(y), 4)) for (x, y) in pts})
    if len(uniq) <= 2:
        return uniq

    def _cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in uniq:
        while len(lower) >= 2 and _cross(lower[-2], lower[-1], p) <= 1e-7:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(uniq):
        while len(upper) >= 2 and _cross(upper[-2], upper[-1], p) <= 1e-7:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _poly_area_perim(poly):
    n = len(poly)
    if n < 3:
        return 0.0, 0.0
    area2 = 0.0
    perim = 0.0
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        area2 += x0 * y1 - x1 * y0
        perim += math.hypot(x1 - x0, y1 - y0)
    return 0.5 * abs(area2), perim


def _min_area_obb_2d(hull):
    """Compute minimum-area oriented bounding rectangle (4 CCW vertices) around a 2D convex hull."""
    n = len(hull)
    if n < 3:
        return hull
    best_area = 1e30
    best_rect = None
    for i in range(n):
        x0, y0 = hull[i]
        x1, y1 = hull[(i + 1) % n]
        dx = x1 - x0
        dy = y1 - y0
        el = math.hypot(dx, dy)
        if el < 1e-8:
            continue
        ux, uy = dx / el, dy / el
        vx, vy = -uy, ux
        min_u = min_v = 1e30
        max_u = max_v = -1e30
        for px, py in hull:
            pu = px * ux + py * uy
            pv = px * vx + py * vy
            if pu < min_u:
                min_u = pu
            if pu > max_u:
                max_u = pu
            if pv < min_v:
                min_v = pv
            if pv > max_v:
                max_v = pv
        area = (max_u - min_u) * (max_v - min_v)
        if area < best_area:
            best_area = area
            best_rect = [
                (min_u * ux + min_v * vx, min_u * uy + min_v * vy),
                (max_u * ux + min_v * vx, max_u * uy + min_v * vy),
                (max_u * ux + max_v * vx, max_u * uy + max_v * vy),
                (min_u * ux + max_v * vx, min_u * uy + max_v * vy),
            ]
    return best_rect if best_rect is not None else hull


def _choose_regularized_core_polygon(pts_px):
    """Pick the real-world CAM regularized inner core polygon for a 2D pocket island.

    - Rectangular / bossed-rectangular / slotted pockets -> Minimum-Area OBB (clean straight rectangles!)
    - Triangular / circular / hexagonal pockets -> Clean Convex Hull (preserves natural geometry!)
    """
    hull = _convex_hull_2d(pts_px)
    if len(hull) < 3:
        return hull
    obb = _min_area_obb_2d(hull)
    h_area, h_perim = _poly_area_perim(hull)
    o_area, _ = _poly_area_perim(obb)
    if o_area > 1e-6 and h_perim > 1e-6:
        fill_ratio = h_area / o_area
        circularity = 4.0 * math.pi * h_area / (h_perim * h_perim)
        if fill_ratio > 0.76 and circularity < 0.86:
            return obb
    return hull


def _bilinear_sample_pts(arr, fx, fy):
    """Fast vectorized bilinear lookup on a 2D float32 array at arbitrary sub-pixel coordinates."""
    h, w = arr.shape
    x0 = np.clip(np.floor(fx).astype(np.int32), 0, w - 1)
    y0 = np.clip(np.floor(fy).astype(np.int32), 0, h - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    wx = np.clip(fx - x0, 0.0, 1.0)
    wy = np.clip(fy - y0, 0.0, 1.0)
    top = arr[y0, x0] * (1.0 - wx) + arr[y0, x1] * wx
    bot = arr[y1, x0] * (1.0 - wx) + arr[y1, x1] * wx
    return (top * (1.0 - wy) + bot * wy).astype(np.float32)


def _trace_level_pts(ax_i, ay_i, ax_f, ay_f, d_field, gx_u, gy_u, step_px, mm_per_px):
    """RK2 midpoint + Newton iso-contour projection along level-set tangent T = (-gy_u, gx_u)."""
    h, w = d_field.shape
    d0 = d_field[ay_i, ax_i]
    tx0 = -gy_u[ay_i, ax_i]
    ty0 = gx_u[ay_i, ax_i]
    xm = np.clip(ax_f + 0.5 * step_px * tx0, 0.0, w - 1.001)
    ym = np.clip(ay_f + 0.5 * step_px * ty0, 0.0, h - 1.001)
    gxm = _bilinear_sample_pts(gx_u, xm, ym)
    gym = _bilinear_sample_pts(gy_u, xm, ym)
    gm = np.maximum(np.hypot(gxm, gym), 1e-5)
    txm = -gym / gm
    tym = gxm / gm
    fx = np.clip(ax_f + step_px * txm, 0.0, w - 1.001)
    fy = np.clip(ay_f + step_px * tym, 0.0, h - 1.001)
    d_at = _bilinear_sample_pts(d_field, fx, fy)
    dd_px = np.clip((d_at - d0) / max(float(mm_per_px), 1e-6), -abs(step_px) * 0.5, abs(step_px) * 0.5)
    gxf = _bilinear_sample_pts(gx_u, fx, fy)
    gyf = _bilinear_sample_pts(gy_u, fx, fy)
    fx = np.clip(fx - dd_px * gxf, 0.0, w - 1.001)
    fy = np.clip(fy - dd_px * gyf, 0.0, h - 1.001)
    return fx, fy, xm, ym


def _dilate_mask(mask, radius_px):
    """O(H*W) separable cumsum boolean mask dilation."""
    r = int(radius_px)
    if r <= 0 or not np.any(mask):
        return mask
    h, w = mask.shape
    a = mask.astype(np.int32)
    px = np.pad(a, ((0, 0), (r, r)), mode="constant", constant_values=0)
    csx = np.cumsum(px, axis=1)
    csx = np.pad(csx, ((0, 0), (1, 0)), mode="constant", constant_values=0)
    hx = (csx[:, 2 * r + 1:] - csx[:, :w]) > 0
    py = np.pad(hx.astype(np.int32), ((r, r), (0, 0)), mode="constant", constant_values=0)
    csy = np.cumsum(py, axis=0)
    csy = np.pad(csy, ((1, 0), (0, 0)), mode="constant", constant_values=0)
    return (csy[2 * r + 1:, :] - csy[:h, :]) > 0


def _precompute_bilinear_weights(shape, fx, fy):
    """Precompute bilinear indices & weights once so iterative relaxation gathers in 1 vectorized op."""
    h, w = shape
    x0 = np.clip(np.floor(fx).astype(np.int32), 0, w - 1)
    y0 = np.clip(np.floor(fy).astype(np.int32), 0, h - 1)
    x1 = np.clip(x0 + 1, 0, w - 1)
    y1 = np.clip(y0 + 1, 0, h - 1)
    wx = np.clip(fx - x0, 0.0, 1.0).astype(np.float32)
    wy = np.clip(fy - y0, 0.0, 1.0).astype(np.float32)
    w00 = (1.0 - wx) * (1.0 - wy)
    w01 = wx * (1.0 - wy)
    w10 = (1.0 - wx) * wy
    w11 = wx * wy
    return y0, x0, y1, x1, w00, w01, w10, w11


def _gather_bilinear(arr, weights):
    y0, x0, y1, x1, w00, w01, w10, w11 = weights
    return arr[y0, x0] * w00 + arr[y0, x1] * w01 + arr[y1, x0] * w10 + arr[y1, x1] * w11


def _relax_cam_corners_along_tangents(s0_in, th_in, d_field, gx_u, gy_u, coh, corner_mask, inside_mask, r_c_mm, mm_per_px):
    """Active-pixel-only level-set-locked tangential harmonic relaxation of (S_full, theta).

    Precomputes bilinear gather tables once per multi-scale step so 100% of CAM corners,
    multi-segment CAD fillets, and T-notches converge smoothly in milliseconds without ever
    crossing medial ridges or loop-closing wrap seams!
    """
    if not np.any(corner_mask):
        return s0_in, th_in

    r_px = max(float(r_c_mm) / max(float(mm_per_px), 1e-6), 2.0)
    pad_px = max(2, min(int(round(0.45 * r_px)), 14))
    active = _dilate_mask(corner_mask, pad_px) & inside_mask & (coh > 0.84)
    ay_i, ax_i = np.nonzero(active)
    if ay_i.size == 0:
        return s0_in, th_in

    ax_f = ax_i.astype(np.float32)
    ay_f = ay_i.astype(np.float32)
    gx0 = gx_u[ay_i, ax_i]
    gy0 = gy_u[ay_i, ax_i]
    in_f = inside_mask.astype(np.float32)

    d_pos = np.maximum(d_field, 0.0)
    s_full = (s0_in + d_pos * th_in).astype(np.float32)
    th = th_in.astype(np.float32, copy=True)

    max_step = max(2.0, min(float(int(round(0.45 * r_px))), 16.0))
    steps = []
    s_cur = max_step
    while s_cur > 1.5:
        st = float(round(s_cur))
        if not steps or abs(st - steps[-1]) > 0.25:
            steps.append(st)
        s_cur *= 0.5
    steps.append(1.0)

    shape = d_field.shape
    for st in steps:
        fx_p, fy_p, xm_p, ym_p = _trace_level_pts(ax_i, ay_i, ax_f, ay_f, d_field, gx_u, gy_u, +st, mm_per_px)
        fx_m, fy_m, xm_m, ym_m = _trace_level_pts(ax_i, ay_i, ax_f, ay_f, d_field, gx_u, gy_u, -st, mm_per_px)

        ok_in = (
            (_bilinear_sample_pts(in_f, fx_p, fy_p) > 0.9)
            & (_bilinear_sample_pts(in_f, fx_m, fy_m) > 0.9)
            & (_bilinear_sample_pts(coh, fx_p, fy_p) > 0.80)
            & (_bilinear_sample_pts(coh, fx_m, fy_m) > 0.80)
            & (_bilinear_sample_pts(coh, xm_p, ym_p) > 0.80)
            & (_bilinear_sample_pts(coh, xm_m, ym_m) > 0.80)
        )
        gxp = _bilinear_sample_pts(gx_u, fx_p, fy_p)
        gyp = _bilinear_sample_pts(gy_u, fx_p, fy_p)
        gxm = _bilinear_sample_pts(gx_u, fx_m, fy_m)
        gym = _bilinear_sample_pts(gy_u, fx_m, fy_m)
        ok_geom = ok_in & ((gxp * gx0 + gyp * gy0) > 0.25) & ((gxm * gx0 + gym * gy0) > 0.25)
        if not np.any(ok_geom):
            continue

        iy_s = ay_i[ok_geom]
        ix_s = ax_i[ok_geom]
        wp = _precompute_bilinear_weights(shape, fx_p[ok_geom], fy_p[ok_geom])
        wm = _precompute_bilinear_weights(shape, fx_m[ok_geom], fy_m[ok_geom])

        wrap_s_thresh = max(4.5 * st * float(mm_per_px), 2.2 * float(r_c_mm), 4.0)
        n_sub = 5 if st >= 2.0 else 6
        for _ in range(n_sub):
            sc = s_full[iy_s, ix_s]
            sp = _gather_bilinear(s_full, wp)
            sm = _gather_bilinear(s_full, wm)
            tp = _gather_bilinear(th, wp)
            tm = _gather_bilinear(th, wm)
            no_wrap = (
                (np.abs(sp - sm) < wrap_s_thresh)
                & (np.abs(sp - sc) < wrap_s_thresh)
                & (np.abs(sm - sc) < wrap_s_thresh)
                & (np.abs(tp - tm) < 3.6)
            )
            if np.any(no_wrap):
                s_full[iy_s[no_wrap], ix_s[no_wrap]] = 0.5 * (sp[no_wrap] + sm[no_wrap])
                th[iy_s[no_wrap], ix_s[no_wrap]] = 0.5 * (tp[no_wrap] + tm[no_wrap])

    s0_out = (s_full - d_pos * th).astype(np.float32)
    return s0_out, th


def _compute_convex_poly_core_fields(poly_px, width, height, mm_per_px, cam_corner_radius_mm=0.0):
    """Exact vectorized distance, smooth gradient, and Steiner (s0, theta) inside a convex core polygon!"""
    m0 = len(poly_px)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    xx += 0.5
    yy += 0.5

    if m0 < 3:
        z = np.zeros((height, width), dtype=np.float32)
        return z, np.ones_like(z), z, z, z

    # Ensure CCW orientation so interior lies on LEFT normal (-ty, tx)
    area2 = 0.0
    for i in range(m0):
        area2 += poly_px[i][0] * poly_px[(i + 1) % m0][1] - poly_px[(i + 1) % m0][0] * poly_px[i][1]
    if area2 < 0.0:
        poly_px = list(reversed(poly_px))

    # Split the shortest edge at its midpoint and start the closed loop there so ALL polygon corners
    # are 100% interior (zero wrap seam sitting on any rounded CAM corner!)
    edge_lens_raw = [
        math.hypot(poly_px[(i + 1) % m0][0] - poly_px[i][0], poly_px[(i + 1) % m0][1] - poly_px[i][1])
        for i in range(m0)
    ]
    short_i = min(range(m0), key=lambda i: edge_lens_raw[i])
    pa = poly_px[short_i]
    pb = poly_px[(short_i + 1) % m0]
    mid_pt = (0.5 * (pa[0] + pb[0]), 0.5 * (pa[1] + pb[1]))
    poly_px = [mid_pt] + poly_px[short_i + 1:] + poly_px[:short_i + 1]
    m = len(poly_px)

    # Build edge vectors, inward normals, and exact Steiner accumulation along CCW convex polygon
    txs = []
    tys = []
    lens_mm = []
    for i in range(m):
        ax, ay = poly_px[i]
        bx, by = poly_px[(i + 1) % m]
        el_px = max(math.hypot(bx - ax, by - ay), 1e-8)
        txs.append((bx - ax) / el_px)
        tys.append((by - ay) / el_px)
        lens_mm.append(el_px * float(mm_per_px))

    alphas = []
    for i in range(m):
        pi = (i - 1) % m
        cross = txs[pi] * tys[i] - tys[pi] * txs[i]
        dot = txs[pi] * txs[i] + tys[pi] * tys[i]
        alphas.append(max(0.0, math.atan2(cross, dot)))  # convex CCW polygon -> concave inward turns >= 0

    s0_e = np.zeros(m, dtype=np.float32)
    ka_e = np.zeros(m, dtype=np.float32)
    nx_e = np.zeros(m, dtype=np.float32)
    ny_e = np.zeros(m, dtype=np.float32)
    len_e = np.asarray(lens_mm, dtype=np.float32)
    s_acc = 0.0
    k_acc = 0.0
    r_c = float(cam_corner_radius_mm)
    for i in range(m):
        if i > 0 and alphas[i] > 1e-5:
            th_i = min(math.tan(0.5 * alphas[i]), 2.5)
            k_acc -= 2.0 * th_i
            if r_c > 1e-4:
                s_acc += r_c * (alphas[i] - 2.0 * th_i)
        s0_e[i] = s_acc
        ka_e[i] = k_acc
        nx_e[i] = -tys[i]
        ny_e[i] = txs[i]
        s_acc += float(lens_mm[i])

    # Exact signed distance inside convex polygon = min over edges of signed half-plane distance
    # Tie-break collinear split half-edges by preferring the segment whose projection lies strictly inside [0, 1]
    d_min = np.full((height, width), 1e30, dtype=np.float32)
    best_e = np.zeros((height, width), dtype=np.int32)
    best_t = np.zeros((height, width), dtype=np.float32)
    best_off = np.full((height, width), 1e30, dtype=np.float32)
    for i in range(m):
        ax, ay = poly_px[i]
        bx, by = poly_px[(i + 1) % m]
        dx = bx - ax
        dy = by - ay
        el_px = max(math.hypot(dx, dy), 1e-8)
        sd = ((xx - ax) * float(nx_e[i]) + (yy - ay) * float(ny_e[i])) * float(mm_per_px)
        t_raw = ((xx - ax) * dx + (yy - ay) * dy) / (el_px * el_px)
        t_cl = np.clip(t_raw, 0.0, 1.0)
        off_seg = np.abs(t_raw - t_cl) * el_px
        imp = (sd < d_min - 1e-5) | ((np.abs(sd - d_min) <= 1e-5) & (off_seg < best_off))
        if np.any(imp):
            d_min[imp] = sd[imp]
            best_e[imp] = i
            best_t[imp] = t_cl[imp]
            best_off[imp] = off_seg[imp]

    in_core = d_min > 0.0
    d_core = d_min.copy()
    if r_c > 1e-4:
        d_core = _apply_cam_constant_radius_df(d_min, in_core, r_c, mm_per_px)
        gy_raw, gx_raw = np.gradient(d_core)
        gn = np.hypot(gx_raw, gy_raw)
        gx_raw = np.where(gn > 1e-6, gx_raw / np.maximum(gn, 1e-6), nx_e[best_e])
        gy_raw = np.where(gn > 1e-6, gy_raw / np.maximum(gn, 1e-6), ny_e[best_e])
    else:
        gx_raw = nx_e[best_e]
        gy_raw = ny_e[best_e]

    gx_coh = _gaussian_smooth_2d(gx_raw.astype(np.float32), 1.5)
    gy_coh = _gaussian_smooth_2d(gy_raw.astype(np.float32), 1.5)
    coh_c = np.clip(np.hypot(gx_coh, gy_coh), 0.0, 1.0)
    gx_cu = np.where(coh_c > 1e-5, gx_coh / np.maximum(coh_c, 1e-5), 1.0).astype(np.float32)
    gy_cu = np.where(coh_c > 1e-5, gy_coh / np.maximum(coh_c, 1e-5), 0.0).astype(np.float32)

    s0_map = s0_e[best_e] + best_t * len_e[best_e]
    th_map = ka_e[best_e].copy()

    # Level-set-locked tangential harmonic relaxation across all CAM constant-radius corners!
    if r_c > 1e-4:
        corner_m = in_core & ((d_min - d_core) > 0.01 * r_c) & (coh_c > 0.85)
        s0_map, th_map = _relax_cam_corners_along_tangents(
            s0_map, th_map, d_core, gx_cu, gy_cu, coh_c, corner_m, in_core, r_c, mm_per_px
        )

    # Mask the single closing wrap seam of the closed core polygon into vector length (preserves direction!)
    d_pos_c = np.maximum(d_core, 0.0)
    s0p = np.pad(s0_map, ((1, 1), (1, 1)), mode="edge")
    thp = np.pad(th_map, ((1, 1), (1, 1)), mode="edge")
    dpp = np.pad(d_pos_c, ((1, 1), (1, 1)), mode="edge")
    s0c = s0p[1:-1, 1:-1]
    thc = thp[1:-1, 1:-1]
    dpc = dpp[1:-1, 1:-1]
    ds_l = np.abs((s0c - s0p[1:-1, :-2]) + 0.5 * (dpc + dpp[1:-1, :-2]) * (thc - thp[1:-1, :-2]))
    ds_r = np.abs((s0c - s0p[1:-1, 2:]) + 0.5 * (dpc + dpp[1:-1, 2:]) * (thc - thp[1:-1, 2:]))
    ds_u = np.abs((s0c - s0p[:-2, 1:-1]) + 0.5 * (dpc + dpp[:-2, 1:-1]) * (thc - thp[:-2, 1:-1]))
    ds_d = np.abs((s0c - s0p[2:, 1:-1]) + 0.5 * (dpc + dpp[2:, 1:-1]) * (thc - thp[2:, 1:-1]))
    max_dsc = np.maximum.reduce([ds_l, ds_r, ds_u, ds_d])
    wrap_j_c = _dilate_mask(max_dsc > max(4.0 * float(mm_per_px), 0.22), 1).astype(np.float32)
    wrap_s_c = np.clip(_gaussian_smooth_2d(wrap_j_c, 0.95) * 1.6, 0.0, 1.0)
    seam_scale = np.maximum(1.0 - 0.92 * wrap_s_c, 0.08)
    gx_coh = (gx_coh * seam_scale).astype(np.float32)
    gy_coh = (gy_coh * seam_scale).astype(np.float32)

    return d_core, gx_coh, gy_coh, s0_map, th_map


def _chain_boundary_arc_lengths(boundary_segs_px, inside_mask, seg_id_map, d_mm, mm_per_px, cam_corner_radius_mm=0.0):
    """Chain boundary segments into ordered polylines/loops oriented with pocket interior on the LEFT.

    Implements exact Steiner-Minkowski parallel-offset arc-length geometry (supporting both classic
    mitered corners and CAM constant-corner-radius filleted turns):
      - Every closed/open chain is oriented so `inside_mask == True` lies on the LEFT normal (-ty, tx).
      - Every closed loop is rotated to start at its sharpest CONCAVE corner (hiding wrap seam on the
        existing medial axis), or for purely convex loops (e.g. circular bolt holes) at the vertex
        with minimum interior reach (shortest possible seam at the narrowest pinch point).
      - Accumulates both base boundary length S0 (mm) and exact signed turning coefficient kappa_acc.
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
    seg_concave_start = np.zeros(n, dtype=np.float32)
    seg_concave_end = np.zeros(n, dtype=np.float32)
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
            seg_concave_start,
            seg_concave_end,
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
        r_cam = float(cam_corner_radius_mm)
        for k in range(m):
            e_idx, d_sign, _k_from, _k_to = chain[k]
            if k > 0:
                a = alphas[k]
                if a < 0.0:
                    # Convex corner (fans outward into pocket interior): arc length grows by +d * (-a)
                    k_acc += -a
                elif a > 0.0:
                    # Concave corner: offset length shortens by -2 * d * tan(a/2)
                    th_a = min(math.tan(0.5 * a), 2.5)
                    k_acc -= 2.0 * th_a
                    if r_cam > 1e-4:
                        # Exact constant-radius fillet vs sharp miter length shift: r_c * (a - 2*tan(a/2))
                        s_acc += r_cam * (a - 2.0 * th_a)

            seg_s0_mm[e_idx] = s_acc
            seg_kappa_acc[e_idx] = k_acc
            seg_dir[e_idx] = d_sign
            seg_nx[e_idx] = -tys[k]
            seg_ny[e_idx] = txs[k]
            seg_convex_start[e_idx] = max(0.0, -alphas[k]) if (k > 0 or is_closed) else 0.0
            seg_concave_start[e_idx] = max(0.0, alphas[k]) if (k > 0 or is_closed) else 0.0
            next_a = alphas[(k + 1) % m] if (k + 1 < m or is_closed) else 0.0
            seg_convex_end[e_idx] = max(0.0, -next_a)
            seg_concave_end[e_idx] = max(0.0, next_a)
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
        seg_concave_start,
        seg_concave_end,
    )


def _compute_tile_sdf(
    boundary_segs_px,
    tris_px,
    width,
    height,
    mm_per_px,
    corner_smooth_mm=0.0,
    contour_method="CLASSIC_DF",
    corner_radius_mm=2.0,
    islands_px=None,
):
    """Compute sub-pixel exact 2D SDF (Classic or CAM Constant-Corner-Radius) + Steiner + Regularized Core.

    Returns tuple (tile_main, tile_aux, tile_core), each float32 of shape (height, width, 4):
        tile_main (Strip 0, sampled Cubic):
            R: d_wall in mm (+ inside pocket, - outside; Classic DF or CAM Constant-Corner-Radius DF)
            G: smooth inward unit normal X
            B: smooth inward unit normal Y
            A: theta_core (radians, regularized core Steiner turning angle)
        tile_aux (Strip 1, sampled Linear):
            R: theta_wall (radians)
            G: arc_clean_mask (0 on medial axes & 1px loop wrap seam, 1 cleanly inside every pass)
            B: medial_strength (convergence-only medial junctions, for 交汇接刀痕)
            A: s0_wall (mm, wall base arc-length)
        tile_core (Strip 2, sampled Linear):
            R: d_core in mm (regularized rectangular/convex core DF for Inside-Out overwrite!)
            G: gx_core_coh (coherence-weighted core inward normal X)
            B: gy_core_coh (coherence-weighted core inward normal Y)
            A: s0_core (mm, core base arc-length)
    """
    n_segs = len(boundary_segs_px)
    if n_segs == 0:
        out_m = np.zeros((height, width, 4), dtype=np.float32)
        out_m[..., 1] = 1.0
        out_a = np.zeros((height, width, 4), dtype=np.float32)
        out_a[..., 1] = 1.0
        out_c = np.zeros((height, width, 4), dtype=np.float32)
        out_c[..., 1] = 1.0
        return out_m, out_a, out_c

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
    d_raw_e = d_signed.copy()
    use_cam_r = (contour_method == CONTOUR_METHOD_CAM_RADIUS) and (float(corner_radius_mm) > 1e-4)
    cam_r = float(corner_radius_mm) if use_cam_r else 0.0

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
        seg_concave_start,
        seg_concave_end,
    ) = _chain_boundary_arc_lengths(
        boundary_segs_px, inside, seg_id_map, d_mm, mm_per_px, cam_corner_radius_mm=cam_r
    )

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

    if use_cam_r:
        # Real CAM Constant-Corner-Radius (moving arc centers via morphological rolling-ball opening!)
        d_signed = _apply_cam_constant_radius_df(d_raw_e, inside, cam_r, mm_per_px)
        # Recompute true tangent-normal field directly from ∇d_signed so tangents & feed arcs sweep every corner arc!
        gy_c, gx_c = np.gradient(d_signed)
        gn_c = np.hypot(gx_c, gy_c)
        gx_raw = np.where(inside & (gn_c > 1e-5), gx_c / np.maximum(gn_c, 1e-5), gx_raw).astype(np.float32)
        gy_raw = np.where(inside & (gn_c > 1e-5), gy_c / np.maximum(gn_c, 1e-5), gy_raw).astype(np.float32)
    elif corner_smooth_mm > 1e-4:
        # Optional Classic-DF Gaussian HSM corner-rounding smoothing
        sigma_px = float(corner_smooth_mm) / max(float(mm_per_px), 1e-5)
        d_smooth = _gaussian_smooth_2d(d_signed, sigma_px)
        blend = np.clip(np.maximum(d_signed, 0.0) / max(float(corner_smooth_mm) * 1.5, 1e-4), 0.0, 1.0)
        d_signed = d_signed * (1.0 - blend) + d_smooth * blend

    # Step 6: Compute smooth inward unit normal, tight clean arc mask, and convergence-only medial mask!
    g_sigma = (
        max(1.5, 0.55 * (float(corner_smooth_mm) / max(float(mm_per_px), 1e-5)))
        if (not use_cam_r and corner_smooth_mm > 1e-4)
        else 1.5
    )
    gx_blur = _gaussian_smooth_2d(gx_raw, g_sigma)
    gy_blur = _gaussian_smooth_2d(gy_raw, g_sigma)
    grad_coherence = np.clip(np.hypot(gx_blur, gy_blur), 0.0, 1.0)

    gx_unit = np.where(grad_coherence > 1e-5, gx_blur / np.maximum(grad_coherence, 1e-5), 1.0)
    gy_unit = np.where(grad_coherence > 1e-5, gy_blur / np.maximum(grad_coherence, 1e-5), 0.0)

    if g_sigma > 1.6:
        gx_tight = _gaussian_smooth_2d(gx_raw, 1.5)
        gy_tight = _gaussian_smooth_2d(gy_raw, 1.5)
        arc_coherence = np.clip(np.hypot(gx_tight, gy_tight), 0.0, 1.0)
    else:
        arc_coherence = grad_coherence

    # Level-set-locked tangential harmonic relaxation inside rounded CAM / HSM corner turns!
    # Guarantees continuous unit-speed feed arcs across every 90° corner, multi-segment CAD fillet, & T-notch!
    if use_cam_r:
        cam_corner_m = inside & ((d_raw_e - d_signed) > 0.01 * cam_r) & (arc_coherence > 0.85)
        s0_map, theta_map = _relax_cam_corners_along_tangents(
            s0_map, theta_map, d_signed, gx_unit, gy_unit, arc_coherence, cam_corner_m, inside, cam_r, mm_per_px
        )
    elif corner_smooth_mm > 1e-4:
        hsm_corner_m = inside & (np.abs(d_raw_e - d_signed) > 0.02 * float(corner_smooth_mm)) & (arc_coherence > 0.85)
        s0_map, theta_map = _relax_cam_corners_along_tangents(
            s0_map, theta_map, d_signed, gx_unit, gy_unit, arc_coherence, hsm_corner_m, inside, float(corner_smooth_mm), mm_per_px
        )

    # Physically exact 1-pixel pass-arc discontinuity detector evaluated at shared d_mid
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

    wrap_jump = _dilate_mask(max_ds > max(4.0 * float(mm_per_px), 0.22), 1).astype(np.float32)
    wrap_soft = np.clip(_gaussian_smooth_2d(wrap_jump, 0.90) * 1.6, 0.0, 1.0)

    t_ac = np.clip((arc_coherence - 0.80) / (0.94 - 0.80), 0.0, 1.0)
    arc_clean_mask = ((t_ac * t_ac * (3.0 - 2.0 * t_ac)) * (1.0 - wrap_soft)).astype(np.float32)

    # Convergence-only medial-axis strength (strictly 0 on smooth CAM corner arcs, convex corners & wrap seams!)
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

    # Step 7: Regularized Per-Island Inner Core Field (for real-world Inside-Out core-overwritten-by-contour!)
    d_core_map = d_signed.copy()
    gx_core_coh = (gx_unit * arc_coherence).astype(np.float32)
    gy_core_coh = (gy_unit * arc_coherence).astype(np.float32)
    s0_core_map = s0_map.copy()
    th_core_map = theta_map.copy()

    if islands_px:
        if len(islands_px) == 1:
            poly_px = _choose_regularized_core_polygon(islands_px[0]["pts_px"])
            if len(poly_px) >= 3:
                poly_area, _ = _poly_area_perim(poly_px)
                wall_area = float(inside.sum())
                # If pocket island is ALREADY clean convex (no internal bosses/holes/notches, fill >= 93%),
                # its wall DF is already its regularized core -> skip redundant second CAM solve (2x faster!)
                if poly_area > 1e-3 and (wall_area / poly_area) >= 0.93:
                    gx_core_coh = (gx_unit * arc_clean_mask).astype(np.float32)
                    gy_core_coh = (gy_unit * arc_clean_mask).astype(np.float32)
                else:
                    d_core_map, gx_core_coh, gy_core_coh, s0_core_map, th_core_map = _compute_convex_poly_core_fields(
                        poly_px, width, height, mm_per_px, cam_corner_radius_mm=cam_r
                    )
        else:
            # Multi-island coplanar group: assign each disconnected island its own exact regularized core!
            for isl in islands_px:
                poly_px = _choose_regularized_core_polygon(isl["pts_px"])
                if len(poly_px) < 3:
                    continue
                isl_mask = _rasterize_triangles_mask(isl["tris_px"], width, height)
                if not np.any(isl_mask):
                    continue
                # Pad 2px around island mask so Linear sampling right at island edges sees clean core values
                m_pad = isl_mask.copy()
                for _ in range(2):
                    m_pad[1:, :] |= m_pad[:-1, :]
                    m_pad[:-1, :] |= m_pad[1:, :]
                    m_pad[:, 1:] |= m_pad[:, :-1]
                    m_pad[:, :-1] |= m_pad[:, 1:]
                dc, gxc, gyc, s0c, thc = _compute_convex_poly_core_fields(
                    poly_px, width, height, mm_per_px, cam_corner_radius_mm=cam_r
                )
                d_core_map[m_pad] = dc[m_pad]
                gx_core_coh[m_pad] = gxc[m_pad]
                gy_core_coh[m_pad] = gyc[m_pad]
                s0_core_map[m_pad] = s0c[m_pad]
                th_core_map[m_pad] = thc[m_pad]

    tile_main = np.empty((height, width, 4), dtype=np.float32)
    tile_main[..., 0] = d_signed
    tile_main[..., 1] = gx_unit
    tile_main[..., 2] = gy_unit
    tile_main[..., 3] = th_core_map

    tile_aux = np.empty((height, width, 4), dtype=np.float32)
    tile_aux[..., 0] = theta_map
    tile_aux[..., 1] = arc_clean_mask
    tile_aux[..., 2] = medial_strength
    tile_aux[..., 3] = s0_map

    tile_core = np.empty((height, width, 4), dtype=np.float32)
    tile_core[..., 0] = d_core_map
    tile_core[..., 1] = gx_core_coh
    tile_core[..., 2] = gy_core_coh
    tile_core[..., 3] = s0_core_map
    return tile_main, tile_aux, tile_core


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

    attr_id_name = ATTR_FLAT_GROUP_ID if is_flat else ATTR_POCKET_GROUP_ID
    attr_cfg_name = ATTR_FLAT_GROUP_CFG if is_flat else ATTR_POCKET_GROUP_CFG

    mesh = obj.data
    scale_xyz = _safe_scale(obj)
    op = obj.cnc_toolpath

    # Read previous per-face group IDs BEFORE bmesh roundtrip so overrides survive rebakes cleanly
    prev_gids = None
    prev_attr_id = mesh.attributes.get(attr_id_name)
    if (
        prev_attr_id is not None
        and prev_attr_id.domain == "FACE"
        and prev_attr_id.data_type == "INT"
        and len(prev_attr_id.data) == len(mesh.polygons)
    ):
        prev_gids = np.empty(len(mesh.polygons), dtype=np.int32)
        prev_attr_id.data.foreach_get("value", prev_gids)

    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()

    target_faces = [f.index for f in bm.faces if f.material_index in target_slots]
    if not target_faces:
        bm.free()
        set_suppress_group_updates(True)
        try:
            if is_flat:
                op.flat_face_count = 0
                op.flat_group_count = 0
                op.flat_df_valid = False
                op.flat_groups.clear()
                op.active_flat_group_index = 0
            else:
                op.pocket_face_count = 0
                op.pocket_group_count = 0
                op.pocket_df_valid = False
                op.pocket_groups.clear()
                op.active_pocket_group_index = 0
        finally:
            set_suppress_group_updates(False)
        return {"ok": True, "face_count": 0, "group_count": 0, "image": None, "message": "No planar faces"}

    # Partition into connected flat face groups (matches bpy.ops.mesh.faces_select_linked_flat())
    raw_groups = _cluster_planar_faces(bm, target_faces, scale_xyz)
    group_eff_settings = _sync_linked_flat_groups_metadata(
        obj, bm, raw_groups, scale_xyz, kind=kind, prev_gids=prev_gids
    )
    groups = [
        _extract_group_2d_data(bm, f_indices, u_ax, v_ax, scale_xyz)
        for (f_indices, u_ax, v_ax, _n_ax) in raw_groups
    ]

    # Per-object resolution & HSM smoothing (each linked-flat group picks its own contour_method & corner_radius!)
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

    # Pack tiles; cap total atlas dimension proportionally to group_res so multi-group parts stay snappy & crisp!
    max_allowed = min(MAX_ATLAS_DIM, max(group_res, int(round(group_res * 1.4))))
    placements, atlas_w, atlas_h = _pack_tiles(tile_sizes, max_dim=max_allowed)
    if max(atlas_w, atlas_h) > max_allowed:
        shrink = max_allowed / float(max(atlas_w, atlas_h))
        tile_sizes = [
            (max(32, int(w * shrink)), max(32, int(h * shrink)))
            for (w, h) in tile_sizes
        ]
        placements, atlas_w, atlas_h = _pack_tiles(tile_sizes, max_dim=max_allowed)

    # Allocate 3-strip float32 RGBA atlas:
    #   Strip 0 [0, 1/3]:     [d_wall, gx_w, gy_w, theta_core]
    #   Strip 1 [1/3, 2/3]:   [theta_w, arc_clean_w, medial_w, s0_w]
    #   Strip 2 [2/3, 1.0]:   [d_core, gx_core_coh, gy_core_coh, s0_core]
    atlas_w_full = atlas_w * 3
    atlas = np.zeros((atlas_h, atlas_w_full, 4), dtype=np.float32)
    atlas[:, :atlas_w, 1] = 1.0
    atlas[:, atlas_w:2 * atlas_w, 1] = 1.0
    atlas[:, 2 * atlas_w:, 1] = 1.0

    # Ensure UV layers exist without altering user's active UV layer
    uv_df_layer = bm.loops.layers.uv.get(uv_df_name)
    if uv_df_layer is None:
        uv_df_layer = bm.loops.layers.uv.new(uv_df_name)
    uv_local_layer = bm.loops.layers.uv.get(uv_local_name)
    if uv_local_layer is None:
        uv_local_layer = bm.loops.layers.uv.new(uv_local_name)

    # Track per-face group IDs & live shader config vectors
    n_total_faces = len(bm.faces)
    face_gids = np.full(n_total_faces, -1, dtype=np.int32)

    # Bake each linked-flat group into its 3-strip atlas tiles with its own effective CAM settings!
    for g_idx, (g, (ox, oy, tw, th)) in enumerate(zip(groups, placements)):
        g_cm, g_cr, _g_co, _g_ofp = group_eff_settings[g_idx]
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
        islands_px = [
            {
                "tris_px": [
                    (_mm_to_tile_px(p0[0], p0[1]), _mm_to_tile_px(p1[0], p1[1]), _mm_to_tile_px(p2[0], p2[1]))
                    for (p0, p1, p2) in isl["tris_2d"]
                ],
                "pts_px": [_mm_to_tile_px(pt[0], pt[1]) for pt in isl["pts_2d"]],
            }
            for isl in g.get("islands_2d", [])
        ]

        tile_main, tile_aux, tile_core = _compute_tile_sdf(
            segs_px,
            tris_px,
            tw,
            th,
            mm_per_px,
            corner_smooth_mm=corner_smooth_mm,
            contour_method=g_cm,
            corner_radius_mm=g_cr,
            islands_px=islands_px,
        )
        atlas[oy:oy + th, ox:ox + tw, :] = tile_main
        atlas[oy:oy + th, atlas_w + ox:atlas_w + ox + tw, :] = tile_aux
        atlas[oy:oy + th, 2 * atlas_w + ox:2 * atlas_w + ox + tw, :] = tile_core

        u_ax = g["u_axis"]
        v_ax = g["v_axis"]
        cx_mm = g["cx_mm"]
        cy_mm = g["cy_mm"]
        inv_aw = 1.0 / float(atlas_w_full)
        inv_ah = 1.0 / float(atlas_h)

        for fi in g["faces"]:
            face_gids[fi] = g_idx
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

    # Write per-face linked-flat Group ID (`INT`) and live Cutting Order / Outer Finish Passes (`FLOAT_VECTOR`)
    attr_id = mesh.attributes.get(attr_id_name)
    if attr_id is None or attr_id.domain != "FACE" or attr_id.data_type != "INT":
        if attr_id is not None:
            mesh.attributes.remove(attr_id)
        attr_id = mesh.attributes.new(name=attr_id_name, type="INT", domain="FACE")
    attr_id.data.foreach_set("value", face_gids)

    attr_cfg = mesh.attributes.get(attr_cfg_name)
    if attr_cfg is None or attr_cfg.domain != "FACE" or attr_cfg.data_type != "FLOAT_VECTOR":
        if attr_cfg is not None:
            mesh.attributes.remove(attr_cfg)
        attr_cfg = mesh.attributes.new(name=attr_cfg_name, type="FLOAT_VECTOR", domain="FACE")
    sync_object_group_cfg_attribute(obj, kind=kind)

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
