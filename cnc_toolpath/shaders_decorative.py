# SPDX-License-Identifier: GPL-3.0-or-later
"""Physically grounded Decorative CNC & Horological Finish Shader Node Group (`CNC 装饰面刀路法线`).

Implements 6 real-world artistic CNC / Haute Horlogerie patterns at infinite procedural resolution:
  0. PERLAGE        — True 12-tap painter's-order overlapping fish-scale circles (Linear & Concentric-Ring)
  1. GENEVA_STRIPES — Straight & Circular Côtes de Genève with cup-wheel sweeping micro-arcs & crisp dividers
  2. CIRCULAR_CD    — Seamless Watchback CD Turning (0°), Snailing/Colimaçonnage (45°), & Sunburst (90°)
  3. WAVE_GUILLOCHE — Linear & Radial Solar Guilloché Waves (Vagues / Flinqué) + Barleycorn interference
  4. FAN_SCALLOP    — Sculpted Peacock / Seigaiha overlapping fan-scale CNC ripples
  5. CLOUS_DE_PARIS — Diamond-cut pyramidal hobnail grid with alternating diagonal facet anisotropy
"""

import math
import bpy

from .constants import (
    DEFAULT_DECORATIVE_ANISOTROPY,
    DEFAULT_DECORATIVE_CONTRAST,
    DEFAULT_DECORATIVE_GROOVE_PITCH_MM,
    DEFAULT_DECORATIVE_NORMAL_STRENGTH,
    DEFAULT_DECORATIVE_OVERLAP,
    DEFAULT_DECORATIVE_PATTERN_SIZE_MM,
    DEFAULT_DECORATIVE_RELIEF_UM,
    NG_DECORATIVE_NAME,
)


def _add_socket(tree, name, in_out, socket_type, default=None, min_val=None, max_val=None, hide_value=False):
    sock = tree.interface.new_socket(name=name, in_out=in_out, socket_type=socket_type)
    if default is not None and hasattr(sock, "default_value"):
        sock.default_value = default
    if min_val is not None and hasattr(sock, "min_value"):
        sock.min_value = min_val
    if max_val is not None and hasattr(sock, "max_value"):
        sock.max_value = max_val
    if hide_value and hasattr(sock, "hide_value"):
        sock.hide_value = True
    return sock


def _m(nodes, links, op, a=None, b=None, clamp=False):
    n = nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    if a is not None:
        if isinstance(a, (int, float)):
            n.inputs[0].default_value = float(a)
        else:
            links.new(a, n.inputs[0])
    if b is not None:
        if isinstance(b, (int, float)):
            n.inputs[1].default_value = float(b)
        else:
            links.new(b, n.inputs[1])
    return n.outputs[0]


def _vm(nodes, links, op, a=None, b=None, scale=None):
    n = nodes.new("ShaderNodeVectorMath")
    n.operation = op
    if a is not None:
        if isinstance(a, tuple):
            n.inputs[0].default_value = a
        else:
            links.new(a, n.inputs[0])
    if b is not None:
        if isinstance(b, tuple):
            n.inputs[1].default_value = b
        else:
            links.new(b, n.inputs[1])
    if scale is not None:
        if isinstance(scale, (int, float)):
            n.inputs["Scale"].default_value = float(scale)
        else:
            links.new(scale, n.inputs["Scale"])
    return n.outputs["Value"] if op in ("LENGTH", "DOT_PRODUCT", "DISTANCE") else n.outputs["Vector"]


def _mix_f(nodes, links, fac, a, b):
    m = nodes.new("ShaderNodeMix")
    m.data_type = "FLOAT"
    m.clamp_factor = True
    f_in = next(s for s in m.inputs if s.name == "Factor" and s.type == "VALUE")
    a_in = next(s for s in m.inputs if s.name == "A" and s.type == "VALUE")
    b_in = next(s for s in m.inputs if s.name == "B" and s.type == "VALUE")
    res = next(s for s in m.outputs if s.name == "Result" and s.type == "VALUE")
    if isinstance(fac, (int, float)):
        f_in.default_value = float(fac)
    else:
        links.new(fac, f_in)
    if isinstance(a, (int, float)):
        a_in.default_value = float(a)
    else:
        links.new(a, a_in)
    if isinstance(b, (int, float)):
        b_in.default_value = float(b)
    else:
        links.new(b, b_in)
    return res


def _mix_v(nodes, links, fac, a, b):
    m = nodes.new("ShaderNodeMix")
    m.data_type = "VECTOR"
    m.clamp_factor = True
    f_in = next(s for s in m.inputs if s.name == "Factor" and s.type == "VALUE")
    a_in = next(s for s in m.inputs if s.name == "A" and s.type == "VECTOR")
    b_in = next(s for s in m.inputs if s.name == "B" and s.type == "VECTOR")
    res = next(s for s in m.outputs if s.name == "Result" and s.type == "VECTOR")
    if isinstance(fac, (int, float)):
        f_in.default_value = float(fac)
    else:
        links.new(fac, f_in)
    if isinstance(a, tuple):
        a_in.default_value = a
    else:
        links.new(a, a_in)
    if isinstance(b, tuple):
        b_in.default_value = b
    else:
        links.new(b, b_in)
    return res


def _smoothstep(nodes, links, val, fmin, fmax):
    mr = nodes.new("ShaderNodeMapRange")
    mr.interpolation_type = "SMOOTHSTEP"
    mr.clamp = True
    mr.inputs["From Min"].default_value = float(fmin)
    mr.inputs["From Max"].default_value = float(fmax)
    mr.inputs["To Min"].default_value = 0.0
    mr.inputs["To Max"].default_value = 1.0
    links.new(val, mr.inputs["Value"])
    return mr.outputs["Result"]


def _scallop(nodes, links, phase, exp=1.7):
    p = _m(nodes, links, "FRACT", phase)
    t = _m(nodes, links, "MAXIMUM", _m(nodes, links, "ABSOLUTE", _m(nodes, links, "SUBTRACT", _m(nodes, links, "MULTIPLY", p, 2.0), 1.0)), 1e-5)
    h = _m(nodes, links, "POWER", t, exp)
    return h, t, p


def _white_noise_1d(nodes, links, w_sock):
    wn = nodes.new("ShaderNodeTexWhiteNoise")
    wn.noise_dimensions = "1D"
    links.new(w_sock, wn.inputs["W"])
    return wn.outputs["Value"]


def _painter_tap(nodes, links, x, y, cx, cy, rad, cid, win_dx, win_dy, win_r, win_id, initialized=True):
    """Single painter's-order circular stamp composite: cleanly overwrites prior circles with crisp bevel."""
    dx = _m(nodes, links, "SUBTRACT", x, cx)
    dy = _m(nodes, links, "SUBTRACT", y, cy)
    dist = _m(nodes, links, "SQRT", _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", dx, dx), _m(nodes, links, "MULTIPLY", dy, dy)))
    rnorm = _m(nodes, links, "DIVIDE", dist, rad)
    out_ramp = _smoothstep(nodes, links, rnorm, 0.985, 1.015)
    hit = _m(nodes, links, "SUBTRACT", 1.0, out_ramp)
    if not initialized:
        return dx, dy, dist, cid
    new_dx = _mix_f(nodes, links, hit, win_dx, dx)
    new_dy = _mix_f(nodes, links, hit, win_dy, dy)
    new_r = _mix_f(nodes, links, hit, win_r, dist)
    new_id = _mix_f(nodes, links, hit, win_id, cid)
    return new_dx, new_dy, new_r, new_id


def ensure_decorative_node_group(force_rebuild=False):
    """Create or upgrade the shared `CNC 装饰面刀路法线` shader node group (v2.4.0)."""
    ng = bpy.data.node_groups.get(NG_DECORATIVE_NAME)
    if ng is not None and not force_rebuild:
        if ng.get("cnc_ng_version") == "2.4.0":
            return ng

    if ng is None:
        ng = bpy.data.node_groups.new(NG_DECORATIVE_NAME, "ShaderNodeTree")
    else:
        ng.nodes.clear()
        ng.interface.clear()

    # Interface Inputs
    _add_socket(ng, "基础法线", "INPUT", "NodeSocketVector", hide_value=True)
    _add_socket(ng, "平面U切线", "INPUT", "NodeSocketVector", hide_value=True)
    _add_socket(ng, "专用坐标", "INPUT", "NodeSocketVector", default=(0.0, 0.0, 0.0))
    _add_socket(ng, "装饰模式", "INPUT", "NodeSocketFloat", default=0.0, min_val=0.0, max_val=5.0)
    _add_socket(ng, "环形排布", "INPUT", "NodeSocketFloat", default=0.0, min_val=0.0, max_val=1.0)
    _add_socket(ng, "纹路角度 (度)", "INPUT", "NodeSocketFloat", default=0.0, min_val=-360.0, max_val=360.0)
    _add_socket(ng, "中心 X 偏移 (毫米)", "INPUT", "NodeSocketFloat", default=0.0, min_val=-10000.0, max_val=10000.0)
    _add_socket(ng, "中心 Y 偏移 (毫米)", "INPUT", "NodeSocketFloat", default=0.0, min_val=-10000.0, max_val=10000.0)
    _add_socket(ng, "图案尺寸 (毫米)", "INPUT", "NodeSocketFloat", default=DEFAULT_DECORATIVE_PATTERN_SIZE_MM, min_val=0.15, max_val=200.0)
    _add_socket(ng, "重叠/振幅/曲率", "INPUT", "NodeSocketFloat", default=DEFAULT_DECORATIVE_OVERLAP, min_val=0.0, max_val=1.0)
    _add_socket(ng, "交错相位", "INPUT", "NodeSocketFloat", default=0.0, min_val=0.0, max_val=1.0)
    _add_socket(ng, "放射倾角 (度)", "INPUT", "NodeSocketFloat", default=0.0, min_val=0.0, max_val=90.0)
    _add_socket(ng, "微槽间距 (毫米)", "INPUT", "NodeSocketFloat", default=DEFAULT_DECORATIVE_GROOVE_PITCH_MM, min_val=0.01, max_val=20.0)
    _add_socket(ng, "纹路深度 (微米)", "INPUT", "NodeSocketFloat", default=DEFAULT_DECORATIVE_RELIEF_UM, min_val=0.0, max_val=1000.0)
    _add_socket(ng, "法线强度", "INPUT", "NodeSocketFloat", default=DEFAULT_DECORATIVE_NORMAL_STRENGTH, min_val=0.0, max_val=10.0)
    _add_socket(ng, "装饰各向异性", "INPUT", "NodeSocketFloat", default=DEFAULT_DECORATIVE_ANISOTROPY, min_val=0.0, max_val=0.95)
    _add_socket(ng, "光影反差", "INPUT", "NodeSocketFloat", default=DEFAULT_DECORATIVE_CONTRAST, min_val=0.0, max_val=1.0)

    # Interface Outputs
    _add_socket(ng, "法线", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "切向", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "粗糙度偏移", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "各向异性", "OUTPUT", "NodeSocketFloat")

    nodes = ng.nodes
    links = ng.links
    g_in = nodes.new("NodeGroupInput")
    g_in.location = (-2400, 0)
    g_out = nodes.new("NodeGroupOutput")
    g_out.location = (2400, 0)

    # ---- Common Local Coordinates (x, y) in mm + Polar (r, phi) ----
    sep_uv = nodes.new("ShaderNodeSeparateXYZ")
    links.new(g_in.outputs["专用坐标"], sep_uv.inputs["Vector"])

    dx0 = _m(nodes, links, "SUBTRACT", sep_uv.outputs["X"], g_in.outputs["中心 X 偏移 (毫米)"])
    dy0 = _m(nodes, links, "SUBTRACT", sep_uv.outputs["Y"], g_in.outputs["中心 Y 偏移 (毫米)"])

    ang_rad = _m(nodes, links, "RADIANS", g_in.outputs["纹路角度 (度)"])
    cos_a = _m(nodes, links, "COSINE", ang_rad)
    sin_a = _m(nodes, links, "SINE", ang_rad)

    x = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", dx0, cos_a), _m(nodes, links, "MULTIPLY", dy0, sin_a))
    y = _m(nodes, links, "SUBTRACT", _m(nodes, links, "MULTIPLY", dy0, cos_a), _m(nodes, links, "MULTIPLY", dx0, sin_a))

    r2 = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", x, x), _m(nodes, links, "MULTIPLY", y, y))
    r = _m(nodes, links, "SQRT", r2)
    r_safe = _m(nodes, links, "MAXIMUM", r, 1e-4)
    phi = _m(nodes, links, "ARCTAN2", y, x)  # [-pi, pi]

    er_x = _m(nodes, links, "DIVIDE", x, r_safe)
    er_y = _m(nodes, links, "DIVIDE", y, r_safe)
    ep_x = _m(nodes, links, "MULTIPLY", er_y, -1.0)
    ep_y = er_x

    # Safe parameters
    pat_size = _m(nodes, links, "MAXIMUM", g_in.outputs["图案尺寸 (毫米)"], 0.15)
    pitch = _m(nodes, links, "MAXIMUM", g_in.outputs["微槽间距 (毫米)"], 0.01)
    ov = _m(nodes, links, "ADD", g_in.outputs["重叠/振幅/曲率"], 0.0, clamp=True)
    phase_sh = _m(nodes, links, "ADD", g_in.outputs["交错相位"], 0.0, clamp=True)
    is_circ = _m(nodes, links, "GREATER_THAN", g_in.outputs["环形排布"], 0.5)
    contrast = _m(nodes, links, "ADD", g_in.outputs["光影反差"], 0.0, clamp=True)

    # Mode selectors: 0=PERLAGE, 1=GENEVA, 2=CIRCULAR_CD, 3=WAVE_GUILLOCHE, 4=FAN_SCALLOP, 5=CLOUS_DE_PARIS
    m_ge1 = _m(nodes, links, "GREATER_THAN", g_in.outputs["装饰模式"], 0.5)
    m_ge2 = _m(nodes, links, "GREATER_THAN", g_in.outputs["装饰模式"], 1.5)
    m_ge3 = _m(nodes, links, "GREATER_THAN", g_in.outputs["装饰模式"], 2.5)
    m_ge4 = _m(nodes, links, "GREATER_THAN", g_in.outputs["装饰模式"], 3.5)
    m_ge5 = _m(nodes, links, "GREATER_THAN", g_in.outputs["装饰模式"], 4.5)
    is_fan = _m(nodes, links, "MULTIPLY", m_ge4, _m(nodes, links, "SUBTRACT", 1.0, m_ge5))

    # =========================================================================
    # MODE 0 (PERLAGE) & MODE 4 (FAN_SCALLOP): True Painter's-Order Overlapping Circles!
    # =========================================================================
    rad_c = _m(nodes, links, "MULTIPLY", pat_size, 0.5)

    # Linear lattice spacing (different overlap geometry for Perlage vs Peacock Fan Scales)
    ov_p = _m(nodes, links, "MINIMUM", _m(nodes, links, "MAXIMUM", ov, 0.05), 0.65)
    sx_perl = _m(nodes, links, "MAXIMUM", _m(nodes, links, "MULTIPLY", pat_size, _m(nodes, links, "SUBTRACT", 1.0, ov_p)), _m(nodes, links, "MULTIPLY", rad_c, 0.70))
    sy_perl = _m(nodes, links, "MULTIPLY", sx_perl, 0.76)

    sx_fan = _m(nodes, links, "MULTIPLY", pat_size, _m(nodes, links, "SUBTRACT", 1.0, _m(nodes, links, "MULTIPLY", ov_p, 0.12)))
    sy_fan = _m(nodes, links, "MULTIPLY", rad_c, _m(nodes, links, "SUBTRACT", 0.86, _m(nodes, links, "MULTIPLY", ov_p, 0.44)))

    sx_lin = _mix_f(nodes, links, is_fan, sx_perl, sx_fan)
    sy_lin = _mix_f(nodes, links, is_fan, sy_perl, sy_fan)

    # 12-tap Linear Painter's Composite (4 rows dr in {+2, +1, 0, -1} x 3 cols dc in {-1, 0, +1})
    row0 = _m(nodes, links, "FLOOR", _m(nodes, links, "DIVIDE", y, sy_lin))
    lin_dx = lin_dy = lin_r = lin_id = None
    first = True
    for dr in (2, 1, 0, -1):
        row_v = _m(nodes, links, "ADD", row0, float(dr)) if dr != 0 else row0
        # Exact 0.0 for even row, 0.5 for odd row (valid for negative & positive integers!)
        stag = _m(nodes, links, "FRACT", _m(nodes, links, "MULTIPLY", row_v, 0.5))
        cy_v = _m(nodes, links, "MULTIPLY", row_v, sy_lin)
        col_base = _m(nodes, links, "FLOOR", _m(nodes, links, "ADD", _m(nodes, links, "SUBTRACT", _m(nodes, links, "DIVIDE", x, sx_lin), stag), 0.5))
        for dc in (-1, 0, 1):
            col_v = _m(nodes, links, "ADD", col_base, float(dc)) if dc != 0 else col_base
            cx_v = _m(nodes, links, "MULTIPLY", _m(nodes, links, "ADD", col_v, stag), sx_lin)
            cid_v = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", row_v, 137.3), _m(nodes, links, "MULTIPLY", col_v, 17.9))
            lin_dx, lin_dy, lin_r, lin_id = _painter_tap(
                nodes, links, x, y, cx_v, cy_v, rad_c, cid_v, lin_dx, lin_dy, lin_r, lin_id, initialized=(not first)
            )
            first = False

    # 10-tap Concentric-Ring Perlage Composite (for watch movement circular mainplates, circular == 1!)
    dr_ring = sy_perl
    ring0 = _m(nodes, links, "MAXIMUM", _m(nodes, links, "FLOOR", _m(nodes, links, "DIVIDE", r, dr_ring)), 0.0)
    cir_dx = cir_dy = cir_r = cir_id = None
    c_first = True
    # Paint outer rings -> inner rings, finishing with center stamp at (0, 0)
    for dr in (2, 1, 0, -1):
        rg = _m(nodes, links, "MAXIMUM", _m(nodes, links, "ADD", ring0, float(dr)) if dr != 0 else ring0, 1.0)
        rc = _m(nodes, links, "MULTIPLY", rg, dr_ring)
        nc = _m(nodes, links, "MAXIMUM", _m(nodes, links, "FLOOR", _m(nodes, links, "ADD", _m(nodes, links, "DIVIDE", _m(nodes, links, "MULTIPLY", rc, 2.0 * math.pi), sx_perl), 0.5)), 6.0)
        dang = _m(nodes, links, "DIVIDE", 2.0 * math.pi, nc)
        rstag = _m(nodes, links, "FRACT", _m(nodes, links, "MULTIPLY", rg, 0.5))
        kbase = _m(nodes, links, "FLOOR", _m(nodes, links, "ADD", _m(nodes, links, "SUBTRACT", _m(nodes, links, "DIVIDE", phi, dang), rstag), 0.5))
        for dc in (-1, 0, 1):
            kv = _m(nodes, links, "ADD", kbase, float(dc)) if dc != 0 else kbase
            ang_c = _m(nodes, links, "MULTIPLY", _m(nodes, links, "ADD", kv, rstag), dang)
            cx_c = _m(nodes, links, "MULTIPLY", rc, _m(nodes, links, "COSINE", ang_c))
            cy_c = _m(nodes, links, "MULTIPLY", rc, _m(nodes, links, "SINE", ang_c))
            cid_c = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", rg, 211.7), _m(nodes, links, "MULTIPLY", kv, 29.3))
            cir_dx, cir_dy, cir_r, cir_id = _painter_tap(
                nodes, links, x, y, cx_c, cy_c, rad_c, cid_c, cir_dx, cir_dy, cir_r, cir_id, initialized=(not c_first)
            )
            c_first = False
    # Center circle at (0, 0) cleanly completes ring 0
    cir_dx, cir_dy, cir_r, cir_id = _painter_tap(
        nodes, links, x, y, 0.0, 0.0, rad_c, 0.77, cir_dx, cir_dy, cir_r, cir_id, initialized=True
    )

    use_cir_perl = _m(nodes, links, "MULTIPLY", is_circ, _m(nodes, links, "SUBTRACT", 1.0, is_fan))
    win_dx = _mix_f(nodes, links, use_cir_perl, lin_dx, cir_dx)
    win_dy = _mix_f(nodes, links, use_cir_perl, lin_dy, cir_dy)
    win_r = _mix_f(nodes, links, use_cir_perl, lin_r, cir_r)
    win_id = _mix_f(nodes, links, use_cir_perl, lin_id, cir_id)

    win_r_safe = _m(nodes, links, "MAXIMUM", win_r, 1e-4)
    win_rn = _m(nodes, links, "DIVIDE", win_r, rad_c)  # normalized [0..1] inside winning circle
    tu_perl = _m(nodes, links, "MULTIPLY", _m(nodes, links, "DIVIDE", win_dy, win_r_safe), -1.0)
    tv_perl = _m(nodes, links, "DIVIDE", win_dx, win_r_safe)

    id_rnd = _m(nodes, links, "SUBTRACT", _white_noise_1d(nodes, links, win_id), 0.5)
    ctr_fade_p = _smoothstep(nodes, links, win_rn, 0.02, 0.14)

    # Mode 0 (PERLAGE) Height: fine concentric abrasive rings + crisp crescent overlap rim
    h_p_rings, _, _ = _scallop(nodes, links, _m(nodes, links, "DIVIDE", win_r, pitch), 1.65)
    h_p_rim = _m(nodes, links, "MULTIPLY", _smoothstep(nodes, links, win_rn, 0.84, 0.995), 0.42)
    h_p_inner = _m(nodes, links, "MULTIPLY", h_p_rings, ctr_fade_p)
    h_p_base = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", h_p_inner, 0.72), h_p_rim)
    p_depth_mod = _m(nodes, links, "ADD", 1.0, _m(nodes, links, "MULTIPLY", id_rnd, _m(nodes, links, "MULTIPLY", contrast, 0.35)))
    h_perlage = _m(nodes, links, "MULTIPLY", h_p_base, p_depth_mod)
    r_perlage = _m(nodes, links, "MULTIPLY", id_rnd, _m(nodes, links, "MULTIPLY", contrast, 0.10))

    # Mode 4 (FAN_SCALLOP / Peacock Seigaiha Scales) Height: bold concentric sculptural wave arches + beveled scale rim
    fan_pitch = _m(nodes, links, "MAXIMUM", _m(nodes, links, "MULTIPLY", pitch, 2.4), 0.06)
    fan_cos = _m(nodes, links, "COSINE", _m(nodes, links, "MULTIPLY", _m(nodes, links, "DIVIDE", win_r, fan_pitch), 2.0 * math.pi))
    h_fan_wave = _m(nodes, links, "MULTIPLY", _m(nodes, links, "MULTIPLY", _m(nodes, links, "SUBTRACT", 1.0, fan_cos), 0.5), ctr_fade_p)
    h_fan_dome = _m(nodes, links, "MULTIPLY", _m(nodes, links, "POWER", _m(nodes, links, "MINIMUM", win_rn, 1.0), 2.4), 0.55)
    h_fan_rim = _m(nodes, links, "MULTIPLY", _smoothstep(nodes, links, win_rn, 0.90, 0.995), 0.35)
    h_fan = _m(nodes, links, "ADD", _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", h_fan_wave, 0.65), h_fan_dome), h_fan_rim)
    r_fan = _m(nodes, links, "MULTIPLY", id_rnd, _m(nodes, links, "MULTIPLY", contrast, 0.08))

    # =========================================================================
    # MODE 1 (GENEVA_STRIPES — Straight & Circular Côtes de Genève)
    # =========================================================================
    w_gen = _m(nodes, links, "MAXIMUM", pat_size, 0.4)
    across_g = _mix_f(nodes, links, is_circ, x, r)
    u_gen = _m(nodes, links, "DIVIDE", across_g, w_gen)
    gen_id = _m(nodes, links, "FLOOR", u_gen)
    p_gen = _m(nodes, links, "FRACT", u_gen)
    t_gen = _m(nodes, links, "ABSOLUTE", _m(nodes, links, "SUBTRACT", _m(nodes, links, "MULTIPLY", p_gen, 2.0), 1.0))
    s_loc_g = _m(nodes, links, "MULTIPLY", _m(nodes, links, "SUBTRACT", p_gen, 0.5), w_gen)

    # Rotary cup-wheel sweeping arc across each stripe (zero ±pi seam in circular mode!)
    curv_k = _m(nodes, links, "ADD", 0.35, _m(nodes, links, "MULTIPLY", ov, 1.30))
    r_whl = _m(nodes, links, "MAXIMUM", _m(nodes, links, "DIVIDE", w_gen, curv_k), _m(nodes, links, "MULTIPLY", w_gen, 0.55))
    sag_arg = _m(nodes, links, "MAXIMUM", _m(nodes, links, "SUBTRACT", _m(nodes, links, "MULTIPLY", r_whl, r_whl), _m(nodes, links, "MULTIPLY", s_loc_g, s_loc_g)), 1e-4)
    sag_sqrt = _m(nodes, links, "SQRT", sag_arg)
    arc_sag = _m(nodes, links, "SUBTRACT", sag_sqrt, r_whl)

    # Straight phase: (y - arc_sag) / pitch
    ph_g_lin = _m(nodes, links, "DIVIDE", _m(nodes, links, "SUBTRACT", y, arc_sag), pitch)
    # Seamless circular phase: exact integer micro-arcs around each concentric stripe ring!
    r_band = _m(nodes, links, "MULTIPLY", _m(nodes, links, "ADD", gen_id, 0.5), w_gen)
    n_arc_ring = _m(nodes, links, "MAXIMUM", _m(nodes, links, "FLOOR", _m(nodes, links, "ADD", _m(nodes, links, "DIVIDE", _m(nodes, links, "MULTIPLY", r_band, 2.0 * math.pi), pitch), 0.5)), 16.0)
    ph_g_cir = _m(nodes, links, "SUBTRACT", _m(nodes, links, "MULTIPLY", n_arc_ring, _m(nodes, links, "DIVIDE", phi, 2.0 * math.pi)), _m(nodes, links, "DIVIDE", arc_sag, pitch))
    ph_gen = _mix_f(nodes, links, is_circ, ph_g_lin, ph_g_cir)

    h_g_arc, _, _ = _scallop(nodes, links, ph_gen, 1.65)
    taper_g = _m(nodes, links, "SUBTRACT", 1.0, _smoothstep(nodes, links, t_gen, 0.88, 0.99))
    h_g_micro = _m(nodes, links, "MULTIPLY", _m(nodes, links, "MULTIPLY", h_g_arc, taper_g), 0.48)
    # Asymmetric ribbon crown + crisp Swiss step-edge border (gives velvety satin band roll-off)
    h_g_crown = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", _m(nodes, links, "SUBTRACT", p_gen, 0.5), 1.15), _m(nodes, links, "MULTIPLY", _m(nodes, links, "MULTIPLY", t_gen, t_gen), 0.70))
    h_g_edge = _m(nodes, links, "MULTIPLY", _smoothstep(nodes, links, t_gen, 0.92, 0.995), 0.45)
    h_geneva = _m(nodes, links, "ADD", _m(nodes, links, "ADD", h_g_micro, h_g_crown), h_g_edge)

    # Exact cup-wheel sweeping tangent (t_across = sag_sqrt / r_whl, t_along = -s_loc / r_whl)
    tg_ac = _m(nodes, links, "DIVIDE", sag_sqrt, r_whl)
    tg_al = _m(nodes, links, "MULTIPLY", _m(nodes, links, "DIVIDE", s_loc_g, r_whl), -1.0)
    tu_g_cir = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", tg_ac, er_x), _m(nodes, links, "MULTIPLY", tg_al, ep_x))
    tv_g_cir = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", tg_ac, er_y), _m(nodes, links, "MULTIPLY", tg_al, ep_y))
    tu_geneva = _mix_f(nodes, links, is_circ, tg_ac, tu_g_cir)
    tv_geneva = _mix_f(nodes, links, is_circ, tg_al, tv_g_cir)

    gen_rnd = _m(nodes, links, "SUBTRACT", _white_noise_1d(nodes, links, gen_id), 0.5)
    r_geneva = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", gen_rnd, _m(nodes, links, "MULTIPLY", contrast, 0.07)), _m(nodes, links, "MULTIPLY", _m(nodes, links, "SUBTRACT", p_gen, 0.5), _m(nodes, links, "MULTIPLY", contrast, 0.08)))

    # =========================================================================
    # MODE 2 (CIRCULAR_CD — Watch Caseback CD / Snailing / Radial Sunburst)
    # =========================================================================
    swirl_rad = _m(nodes, links, "RADIANS", _m(nodes, links, "MINIMUM", _m(nodes, links, "MAXIMUM", g_in.outputs["放射倾角 (度)"], 0.0), 90.0))
    cos_b = _m(nodes, links, "COSINE", swirl_rad)
    sin_b = _m(nodes, links, "SINE", swirl_rad)

    # Exact integer ray count guarantees 100% seamless ±pi continuity for CD (0°), Snailing (45°), AND Sunburst (90°)!
    n_rays = _m(nodes, links, "FLOOR", _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", _m(nodes, links, "DIVIDE", 2.0 * math.pi * 8.0, pitch), sin_b), 0.5))
    ph_cd = _m(nodes, links, "ADD", _m(nodes, links, "DIVIDE", _m(nodes, links, "MULTIPLY", r, cos_b), pitch), _m(nodes, links, "MULTIPLY", n_rays, _m(nodes, links, "DIVIDE", phi, 2.0 * math.pi)))
    h_cd_ring, _, _ = _scallop(nodes, links, ph_cd, 1.7)

    # Seamless 3D brushed variation (uses cos/sin of phi so zero ±pi seam!)
    comb_cd = nodes.new("ShaderNodeCombineXYZ")
    links.new(_m(nodes, links, "MULTIPLY", er_x, _m(nodes, links, "ADD", 1.5, _m(nodes, links, "MULTIPLY", sin_b, 14.0))), comb_cd.inputs["X"])
    links.new(_m(nodes, links, "MULTIPLY", er_y, _m(nodes, links, "ADD", 1.5, _m(nodes, links, "MULTIPLY", sin_b, 14.0))), comb_cd.inputs["Y"])
    links.new(_m(nodes, links, "MULTIPLY", r, _m(nodes, links, "ADD", 0.3, _m(nodes, links, "MULTIPLY", cos_b, 8.0))), comb_cd.inputs["Z"])
    n_cd = nodes.new("ShaderNodeTexNoise")
    n_cd.noise_dimensions = "3D"
    n_cd.inputs["Scale"].default_value = 1.4
    n_cd.inputs["Detail"].default_value = 3.0
    n_cd.inputs["Roughness"].default_value = 0.55
    links.new(comb_cd.outputs["Vector"], n_cd.inputs["Vector"])
    cd_signed = _m(nodes, links, "SUBTRACT", n_cd.outputs["Fac"], 0.5)

    ctr_fade_cd = _smoothstep(nodes, links, r, 0.02, 0.16)
    h_cd = _m(nodes, links, "MULTIPLY", _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", h_cd_ring, 0.78), _m(nodes, links, "MULTIPLY", cd_signed, 0.28)), ctr_fade_cd)
    tu_cd = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", cos_b, ep_x), _m(nodes, links, "MULTIPLY", sin_b, er_x))
    tv_cd = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", cos_b, ep_y), _m(nodes, links, "MULTIPLY", sin_b, er_y))
    r_cd = _m(nodes, links, "MULTIPLY", cd_signed, _m(nodes, links, "MULTIPLY", contrast, 0.08))

    # =========================================================================
    # MODE 3 (WAVE_GUILLOCHE — Linear & Radial Solar Guilloché Waves + Barleycorn)
    # =========================================================================
    wl = _m(nodes, links, "MAXIMUM", pat_size, 0.3)
    kw = _m(nodes, links, "DIVIDE", 2.0 * math.pi, wl)
    ph_sh_rad = _m(nodes, links, "MULTIPLY", phase_sh, 2.0 * math.pi)
    mix_inter = _smoothstep(nodes, links, phase_sh, 0.0, 0.08)

    # Linear wave (Vagues / Barleycorn)
    amp_lin = _m(nodes, links, "MULTIPLY", _m(nodes, links, "ADD", 0.06, _m(nodes, links, "MULTIPLY", ov, 0.38)), wl)
    kx = _m(nodes, links, "MULTIPLY", kw, x)
    y_w1 = _m(nodes, links, "ADD", y, _m(nodes, links, "MULTIPLY", amp_lin, _m(nodes, links, "SINE", kx)))
    y_w2 = _m(nodes, links, "ADD", _m(nodes, links, "ADD", y, _m(nodes, links, "MULTIPLY", pitch, 0.5)), _m(nodes, links, "MULTIPLY", amp_lin, _m(nodes, links, "SINE", _m(nodes, links, "ADD", kx, ph_sh_rad))))
    hw1_l, _, _ = _scallop(nodes, links, _m(nodes, links, "DIVIDE", y_w1, pitch), 1.8)
    hw2_l, _, _ = _scallop(nodes, links, _m(nodes, links, "DIVIDE", y_w2, pitch), 1.8)
    # Raised bead profile (1 - h) so min() carves crisp intersecting diamond barleycorn troughs!
    b1_l = _m(nodes, links, "SUBTRACT", 1.0, hw1_l)
    b2_l = _m(nodes, links, "SUBTRACT", 1.0, hw2_l)
    h_gw_lin = _mix_f(nodes, links, mix_inter, b1_l, _m(nodes, links, "MINIMUM", b1_l, b2_l))

    # Exact analytical linear wave tangent (1, -A*k*cos(kx)) normalized
    dy_dx = _m(nodes, links, "MULTIPLY", _m(nodes, links, "MULTIPLY", _m(nodes, links, "MULTIPLY", amp_lin, kw), _m(nodes, links, "COSINE", kx)), -1.0)
    tlen_l = _m(nodes, links, "SQRT", _m(nodes, links, "ADD", 1.0, _m(nodes, links, "MULTIPLY", dy_dx, dy_dx)))
    tu_gw_lin = _m(nodes, links, "DIVIDE", 1.0, tlen_l)
    tv_gw_lin = _m(nodes, links, "DIVIDE", dy_dx, tlen_l)

    # Radial Solar Guilloché Waves (exact match to 05_sunburst_solar_guilloche_wheel.jpg!)
    n_pet = _m(nodes, links, "MAXIMUM", _m(nodes, links, "FLOOR", _m(nodes, links, "ADD", _m(nodes, links, "DIVIDE", 72.0, wl), 0.5)), 4.0)
    amp_rad = _m(nodes, links, "MULTIPLY", _m(nodes, links, "ADD", 0.20, _m(nodes, links, "MULTIPLY", ov, 1.40)), _m(nodes, links, "MULTIPLY", pitch, 3.0))
    nphi = _m(nodes, links, "MULTIPLY", n_pet, phi)
    r_w1 = _m(nodes, links, "ADD", r, _m(nodes, links, "MULTIPLY", amp_rad, _m(nodes, links, "SINE", nphi)))
    r_w2 = _m(nodes, links, "ADD", _m(nodes, links, "ADD", r, _m(nodes, links, "MULTIPLY", pitch, 0.5)), _m(nodes, links, "MULTIPLY", amp_rad, _m(nodes, links, "SINE", _m(nodes, links, "ADD", nphi, ph_sh_rad))))
    hw1_r, _, _ = _scallop(nodes, links, _m(nodes, links, "DIVIDE", r_w1, pitch), 1.8)
    hw2_r, _, _ = _scallop(nodes, links, _m(nodes, links, "DIVIDE", r_w2, pitch), 1.8)
    b1_r = _m(nodes, links, "SUBTRACT", 1.0, hw1_r)
    b2_r = _m(nodes, links, "SUBTRACT", 1.0, hw2_r)
    h_gw_rad = _m(nodes, links, "MULTIPLY", _mix_f(nodes, links, mix_inter, b1_r, _m(nodes, links, "MINIMUM", b1_r, b2_r)), _smoothstep(nodes, links, r, 0.05, 0.30))

    # Exact radial wave tangent perpendicular to grad(r + A*sin(N*phi))
    sl_r = _m(nodes, links, "MINIMUM", _m(nodes, links, "MAXIMUM", _m(nodes, links, "DIVIDE", _m(nodes, links, "MULTIPLY", _m(nodes, links, "MULTIPLY", amp_rad, n_pet), _m(nodes, links, "COSINE", nphi)), _m(nodes, links, "MAXIMUM", r, 0.25)), -6.0), 6.0)
    neg_sl_r = _m(nodes, links, "MULTIPLY", sl_r, -1.0)
    tlen_r = _m(nodes, links, "SQRT", _m(nodes, links, "ADD", 1.0, _m(nodes, links, "MULTIPLY", sl_r, sl_r)))
    tr_comp = _m(nodes, links, "DIVIDE", neg_sl_r, tlen_r)
    tp_comp = _m(nodes, links, "DIVIDE", 1.0, tlen_r)
    tu_gw_rad = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", tr_comp, er_x), _m(nodes, links, "MULTIPLY", tp_comp, ep_x))
    tv_gw_rad = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", tr_comp, er_y), _m(nodes, links, "MULTIPLY", tp_comp, ep_y))

    h_wave = _mix_f(nodes, links, is_circ, h_gw_lin, h_gw_rad)
    tu_wave = _mix_f(nodes, links, is_circ, tu_gw_lin, tu_gw_rad)
    tv_wave = _mix_f(nodes, links, is_circ, tv_gw_lin, tv_gw_rad)
    # Zero-mean crest/trough micro-sheen (crest slightly glossier, trough slightly softer)
    r_wave = _m(nodes, links, "MULTIPLY", _m(nodes, links, "SUBTRACT", 0.5, h_wave), _m(nodes, links, "MULTIPLY", contrast, 0.08))

    # =========================================================================
    # MODE 5 (CLOUS_DE_PARIS — Diamond-Cut Pyramidal Hobnail Grid)
    # =========================================================================
    p_cdp = _m(nodes, links, "MAXIMUM", pat_size, 0.20)
    inv_sq2 = 0.70710678
    u45 = _m(nodes, links, "DIVIDE", _m(nodes, links, "MULTIPLY", _m(nodes, links, "ADD", x, y), inv_sq2), p_cdp)
    v45 = _m(nodes, links, "DIVIDE", _m(nodes, links, "MULTIPLY", _m(nodes, links, "SUBTRACT", y, x), inv_sq2), p_cdp)
    tx_c = _m(nodes, links, "ABSOLUTE", _m(nodes, links, "SUBTRACT", _m(nodes, links, "MULTIPLY", _m(nodes, links, "FRACT", u45), 2.0), 1.0))
    ty_c = _m(nodes, links, "ABSOLUTE", _m(nodes, links, "SUBTRACT", _m(nodes, links, "MULTIPLY", _m(nodes, links, "FRACT", v45), 2.0), 1.0))
    pyr_raw = _m(nodes, links, "MAXIMUM", _m(nodes, links, "MINIMUM", _m(nodes, links, "SUBTRACT", 1.0, tx_c), _m(nodes, links, "SUBTRACT", 1.0, ty_c)), 1e-4)
    h_cdp = _m(nodes, links, "POWER", pyr_raw, 0.90)

    u_dom = _m(nodes, links, "GREATER_THAN", tx_c, ty_c)
    tu_cdp = _mix_f(nodes, links, u_dom, inv_sq2, -inv_sq2)
    tv_cdp = inv_sq2

    cdp_cell_id = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", _m(nodes, links, "FLOOR", u45), 73.1), _m(nodes, links, "MULTIPLY", _m(nodes, links, "FLOOR", v45), 19.7))
    cdp_rnd = _m(nodes, links, "SUBTRACT", _white_noise_1d(nodes, links, cdp_cell_id), 0.5)
    r_cdp = _m(nodes, links, "MULTIPLY", cdp_rnd, _m(nodes, links, "MULTIPLY", contrast, 0.06))

    # =========================================================================
    # SELECT ACTIVE MODE (0..5) FOR HEIGHT, 2D TANGENT, AND ZERO-MEAN ROUGHNESS
    # =========================================================================
    h_01 = _mix_f(nodes, links, m_ge1, h_perlage, h_geneva)
    h_02 = _mix_f(nodes, links, m_ge2, h_01, h_cd)
    h_03 = _mix_f(nodes, links, m_ge3, h_02, h_wave)
    h_04 = _mix_f(nodes, links, m_ge4, h_03, h_fan)
    h_final = _mix_f(nodes, links, m_ge5, h_04, h_cdp)

    tu_01 = _mix_f(nodes, links, m_ge1, tu_perl, tu_geneva)
    tu_02 = _mix_f(nodes, links, m_ge2, tu_01, tu_cd)
    tu_03 = _mix_f(nodes, links, m_ge3, tu_02, tu_wave)
    tu_04 = _mix_f(nodes, links, m_ge4, tu_03, tu_perl)
    tu_rot = _mix_f(nodes, links, m_ge5, tu_04, tu_cdp)

    tv_01 = _mix_f(nodes, links, m_ge1, tv_perl, tv_geneva)
    tv_02 = _mix_f(nodes, links, m_ge2, tv_01, tv_cd)
    tv_03 = _mix_f(nodes, links, m_ge3, tv_02, tv_wave)
    tv_04 = _mix_f(nodes, links, m_ge4, tv_03, tv_perl)
    tv_rot = _mix_f(nodes, links, m_ge5, tv_04, tv_cdp)

    r_01 = _mix_f(nodes, links, m_ge1, r_perlage, r_geneva)
    r_02 = _mix_f(nodes, links, m_ge2, r_01, r_cd)
    r_03 = _mix_f(nodes, links, m_ge3, r_02, r_wave)
    r_04 = _mix_f(nodes, links, m_ge4, r_03, r_fan)
    r_off = _mix_f(nodes, links, m_ge5, r_04, r_cdp)

    # Un-rotate 2D tangent (tu_rot, tv_rot) back to UV basis (U, V)
    tu_uv = _m(nodes, links, "SUBTRACT", _m(nodes, links, "MULTIPLY", tu_rot, cos_a), _m(nodes, links, "MULTIPLY", tv_rot, sin_a))
    tv_uv = _m(nodes, links, "ADD", _m(nodes, links, "MULTIPLY", tu_rot, sin_a), _m(nodes, links, "MULTIPLY", tv_rot, cos_a))

    # Reconstruct exact World-Space Orthonormal Frame (U_3D, V_3D) perpendicular to shading normal N!
    n_unit = _vm(nodes, links, "NORMALIZE", g_in.outputs["基础法线"])
    u_len = _vm(nodes, links, "LENGTH", g_in.outputs["平面U切线"])
    u_ok = _m(nodes, links, "GREATER_THAN", u_len, 0.001)
    u_raw = _vm(nodes, links, "NORMALIZE", _mix_v(nodes, links, u_ok, (1.0, 0.0, 0.0), g_in.outputs["平面U切线"]))

    u_dot_n = _vm(nodes, links, "DOT_PRODUCT", u_raw, n_unit)
    u_proj = _vm(nodes, links, "SUBTRACT", u_raw, _vm(nodes, links, "SCALE", n_unit, scale=u_dot_n))
    up_ok = _m(nodes, links, "GREATER_THAN", _vm(nodes, links, "LENGTH", u_proj), 0.001)
    u3d = _vm(nodes, links, "NORMALIZE", _mix_v(nodes, links, up_ok, (1.0, 0.0, 0.0), u_proj))

    v_cross = _vm(nodes, links, "CROSS_PRODUCT", n_unit, u3d)
    vp_ok = _m(nodes, links, "GREATER_THAN", _vm(nodes, links, "LENGTH", v_cross), 0.001)
    v3d = _vm(nodes, links, "NORMALIZE", _mix_v(nodes, links, vp_ok, (0.0, 1.0, 0.0), v_cross))

    t_sum = _vm(nodes, links, "ADD", _vm(nodes, links, "SCALE", u3d, scale=tu_uv), _vm(nodes, links, "SCALE", v3d, scale=tv_uv))
    ts_ok = _m(nodes, links, "GREATER_THAN", _vm(nodes, links, "LENGTH", t_sum), 0.001)
    t_final = _vm(nodes, links, "NORMALIZE", _mix_v(nodes, links, ts_ok, u3d, t_sum))

    # Physical Bump
    str_cl = _m(nodes, links, "ADD", g_in.outputs["法线强度"], 0.0, clamp=True)
    str_ov = _m(nodes, links, "MAXIMUM", g_in.outputs["法线强度"], 1.0)
    dist_m = _m(nodes, links, "MULTIPLY", _m(nodes, links, "MULTIPLY", g_in.outputs["纹路深度 (微米)"], 3.5e-7), str_ov)

    bump = nodes.new("ShaderNodeBump")
    bump.location = (1800, 300)
    if "Filter Width" in bump.inputs:
        bump.inputs["Filter Width"].default_value = 0.05
    links.new(str_cl, bump.inputs["Strength"])
    links.new(dist_m, bump.inputs["Distance"])
    links.new(h_final, bump.inputs["Height"])
    links.new(g_in.outputs["基础法线"], bump.inputs["Normal"])

    aniso_out = _m(nodes, links, "MINIMUM", g_in.outputs["装饰各向异性"], 0.95, clamp=True)

    links.new(bump.outputs["Normal"], g_out.inputs["法线"])
    links.new(t_final, g_out.inputs["切向"])
    links.new(r_off, g_out.inputs["粗糙度偏移"])
    links.new(aniso_out, g_out.inputs["各向异性"])

    ng["cnc_ng_version"] = "2.4.0"
    return ng
