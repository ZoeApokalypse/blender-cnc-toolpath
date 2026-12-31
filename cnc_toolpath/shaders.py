# SPDX-License-Identifier: GPL-3.0-or-later
"""Physically grounded CNC pocket & sidewall shader node groups (v2.1) and universal BSDF sync."""

import math
from collections import deque

import bpy

from .constants import (
    ATTR_DECORATIVE_U,
    ATTR_FLAT_GROUP_CFG,
    ATTR_POCKET_GROUP_CFG,
    ATTR_SIDEWALL_AXIS,
    CHAMFER_MAT_SUFFIX,
    CHAMFER_MODE_INDEX,
    CUTTING_ORDER_INDEX,
    DECORATIVE_MAT_SUFFIX,
    DECORATIVE_MODE_INDEX,
    DEFAULT_CHAMFER_ANISOTROPY,
    DEFAULT_CHAMFER_EDGE_GROOVE,
    DEFAULT_CHAMFER_FLUTE_HEIGHT_UM,
    DEFAULT_CHAMFER_FLUTE_SPACING_MM,
    DEFAULT_CHAMFER_HELIX_DEG,
    DEFAULT_CHAMFER_NORMAL_STRENGTH,
    DEFAULT_CHAMFER_STEPOVER_MM,
    DEFAULT_CUTTER_BLUNTNESS,
    DEFAULT_CUTTER_DIAMETER_MM,
    DEFAULT_FACET_DEFLECTION_DEG,
    DEFAULT_FEED_ARC_STRENGTH,
    DEFAULT_FEED_PER_TOOTH_MM,
    DEFAULT_FEED_PITCH_MM,
    DEFAULT_FILLET_ANISOTROPY,
    DEFAULT_FILLET_BLUNTNESS,
    DEFAULT_FILLET_FEED_PITCH_MM,
    DEFAULT_FILLET_FEED_STRENGTH,
    DEFAULT_FILLET_NORMAL_STRENGTH,
    DEFAULT_FILLET_SCALLOP_UM,
    DEFAULT_FILLET_STEPOVER_MM,
    DEFAULT_FINE_FLUTE_HEIGHT_UM,
    DEFAULT_FINE_FLUTE_SPACING_MM,
    DEFAULT_FLUTE_HELIX_DEG,
    DEFAULT_JUNCTION_MARK_STRENGTH,
    DEFAULT_MACRO_BAND_WIDTH_MM,
    DEFAULT_NORMAL_STRENGTH,
    DEFAULT_OUTER_FINISH_PASSES,
    DEFAULT_POCKET_ANISOTROPY,
    DEFAULT_REALISM,
    DEFAULT_ROUGHNESS_GAIN,
    DEFAULT_ROUGHNESS_GAIN_WEIGHT,
    DEFAULT_SCALLOP_HEIGHT_UM,
    DEFAULT_SIDEWALL_REFLECT_BOOST,
    DEFAULT_SIDEWALL_STRENGTH,
    DEFAULT_STEPDOWN_MM,
    DEFAULT_STEPDOWN_STRENGTH,
    DEFAULT_STEPOVER_MM,
    DEFAULT_TRAILING_CROSSHATCH,
    FILLET_MAT_SUFFIX,
    FILLET_MODE_INDEX,
    FLAT_MAT_SUFFIX,
    NG_CHAMFER_NAME,
    NG_DECORATIVE_NAME,
    NG_FILLET_NAME,
    NG_POCKET_NAME,
    NG_SIDEWALL_NAME,
    NODE_TAG_PROP,
    POCKET_MAT_SUFFIX,
    POCKET_MODE_INDEX,
    PROP_BASE_MAT,
    PROP_MAT_KIND,
    PROP_OWNER_OBJ,
    ROLE_CHAMFER_ANISO_MAX,
    ROLE_CHAMFER_GROUP,
    ROLE_CHAMFER_ROUGH_ADD,
    ROLE_CHAMFER_ROUGH_BASE,
    ROLE_CHAMFER_TANGENT,
    ROLE_CHAMFER_UV,
    ROLE_DECORATIVE_ANISO_MAX,
    ROLE_DECORATIVE_GROUP,
    ROLE_DECORATIVE_ROUGH_ADD,
    ROLE_DECORATIVE_ROUGH_BASE,
    ROLE_DECORATIVE_TANGENT,
    ROLE_DECORATIVE_U_ATTR,
    ROLE_DECORATIVE_U_XFORM,
    ROLE_DECORATIVE_UV,
    ROLE_FILLET_ANISO_MAX,
    ROLE_FILLET_GROUP,
    ROLE_FILLET_ROUGH_ADD,
    ROLE_FILLET_ROUGH_BASE,
    ROLE_FILLET_TANGENT,
    ROLE_FILLET_UV,
    ROLE_POCKET_ANISO_MAX,
    ROLE_POCKET_DF_IMG,
    ROLE_POCKET_DF_IMG_AUX,
    ROLE_POCKET_DF_IMG_CORE,
    ROLE_POCKET_DF_UV,
    ROLE_POCKET_DF_UV_AUX,
    ROLE_POCKET_DF_UV_CORE,
    ROLE_POCKET_GROUP,
    ROLE_POCKET_GROUP_CFG_ATTR,
    ROLE_POCKET_LOCAL_UV,
    ROLE_POCKET_ROUGH_ADD,
    ROLE_POCKET_ROUGH_BASE,
    ROLE_POCKET_TANGENT,
    ROLE_SIDEWALL_ANISO_MAX,
    ROLE_SIDEWALL_AXIS_ATTR,
    ROLE_SIDEWALL_AXIS_XFORM,
    ROLE_SIDEWALL_BEVEL,
    ROLE_SIDEWALL_GROUP,
    ROLE_SIDEWALL_ROUGH_ADD,
    ROLE_SIDEWALL_ROUGH_BASE,
    ROLE_SIDEWALL_TANGENT,
    ROLE_SIDEWALL_UV,
    SIDEWALL_MAT_SUFFIX,
    UV_CHAMFER,
    UV_DECORATIVE,
    UV_FILLET,
    UV_FLAT_DF,
    UV_FLAT_LOCAL,
    UV_POCKET_DF,
    UV_POCKET_LOCAL,
    UV_SIDEWALL,
)
from .geometry_chamfer import is_chamfer_material
from .geometry_decorative import is_decorative_material
from .geometry_fillet import is_fillet_material
from .geometry_pocket import is_flat_material, is_pocket_material, sync_object_group_cfg_attribute
from .geometry_sidewall import is_sidewall_material
from .shaders_decorative import ensure_decorative_node_group


# ---------------------------------------------------------------------------
# Helpers for Blender 5.2 node tree building (language-independent)
# ---------------------------------------------------------------------------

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


def _new_math(nodes, op, loc=(0, 0), use_clamp=False, val0=None, val1=None):
    n = nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = use_clamp
    n.location = loc
    if val0 is not None:
        n.inputs[0].default_value = val0
    if val1 is not None:
        n.inputs[1].default_value = val1
    return n


def _new_vec_math(nodes, op, loc=(0, 0)):
    n = nodes.new("ShaderNodeVectorMath")
    n.operation = op
    n.location = loc
    return n


def _new_mix(nodes, data_type, loc=(0, 0), clamp_factor=True):
    n = nodes.new("ShaderNodeMix")
    n.data_type = data_type
    n.clamp_factor = clamp_factor
    n.location = loc
    return n


def _new_smoothstep(nodes, loc, from_min, from_max, to_min=0.0, to_max=1.0):
    """Create a clamped MapRange smoothstep node (requires from_min < from_max)."""
    mr = nodes.new("ShaderNodeMapRange")
    mr.interpolation_type = "SMOOTHSTEP"
    mr.clamp = True
    mr.location = loc
    mr.inputs["From Min"].default_value = from_min
    mr.inputs["From Max"].default_value = from_max
    mr.inputs["To Min"].default_value = to_min
    mr.inputs["To Max"].default_value = to_max
    return mr


def _mix_sockets(mix_node):
    dtype = mix_node.data_type
    target_type = {"FLOAT": "VALUE", "VECTOR": "VECTOR", "RGBA": "RGBA"}[dtype]
    fac = next(s for s in mix_node.inputs if s.name == "Factor" and s.type == "VALUE")
    a_in = next(s for s in mix_node.inputs if s.name == "A" and s.type == target_type)
    b_in = next(s for s in mix_node.inputs if s.name == "B" and s.type == target_type)
    res = next(s for s in mix_node.outputs if s.name == "Result" and s.type == target_type)
    return fac, a_in, b_in, res


def _ensure_material_node_tree(mat):
    nt = getattr(mat, "node_tree", None)
    if nt is None:
        try:
            mat.use_nodes = True
        except Exception:
            pass
        nt = mat.node_tree
    return nt


def _find_output_material(nt):
    outputs = [n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"]
    if not outputs:
        return None
    active = next((n for n in outputs if getattr(n, "is_active_output", False)), None)
    return active or outputs[0]


def _is_bsdf_target(node):
    """Return True if node is a surface BSDF shader that accepts Normal/Roughness."""
    if node is None:
        return False
    if node.type in (
        "BSDF_PRINCIPLED",
        "BSDF_METALLIC",
        "BSDF_GLOSSY",
        "BSDF_ANISOTROPIC",
        "BSDF_DIFFUSE",
        "BSDF_GLASS",
        "BSDF_SHEEN",
    ):
        return True
    # Also support custom shader group nodes that expose Normal + Roughness sockets
    if node.type == "GROUP" and ("Normal" in node.inputs or "Roughness" in node.inputs):
        return any(o.type == "SHADER" for o in node.outputs)
    return False


def _find_active_bsdfs(nt):
    """Trace upstream from active Material Output -> Surface to find ALL active BSDF nodes.

    Handles Metallic BSDF (Blender 4.3+/5.2), Principled BSDF, Glossy BSDF, and Mix/Add Shader
    networks seamlessly, NEVER hijacking an orphaned/disconnected Principled BSDF!
    """
    out = _find_output_material(nt)
    found = []
    seen = set()

    if out is not None:
        surf_in = out.inputs.get("Surface")
        if surf_in and surf_in.is_linked:
            queue = deque([lk.from_node for lk in surf_in.links])
            while queue:
                node = queue.popleft()
                if node is None or node in seen:
                    continue
                seen.add(node)
                if _is_bsdf_target(node):
                    found.append(node)
                elif node.type in ("MIX_SHADER", "ADD_SHADER", "REROUTE"):
                    for inp in node.inputs:
                        if inp.type == "SHADER" and inp.is_linked:
                            for lk in inp.links:
                                queue.append(lk.from_node)

    if found:
        return found

    # Fallback if Material Output is unlinked: prefer Metallic BSDF, then Principled BSDF, then any BSDF
    for pref_type in ("BSDF_METALLIC", "BSDF_PRINCIPLED", "BSDF_GLOSSY"):
        n = next((x for x in nt.nodes if x.type == pref_type), None)
        if n is not None:
            if out is not None and out.inputs.get("Surface") and not out.inputs["Surface"].is_linked:
                sh_out = next((o for o in n.outputs if o.type == "SHADER"), None)
                if sh_out is not None:
                    nt.links.new(sh_out, out.inputs["Surface"])
            return [n]

    # Create a Principled BSDF + Material Output if material tree was empty
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    if out is None:
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        out.location = (300, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return [bsdf]


def _get_anisotropy_input(bsdf):
    """Return Anisotropic/Anisotropy input socket across Principled, Metallic, and Glossy BSDFs."""
    return bsdf.inputs.get("Anisotropic") or bsdf.inputs.get("Anisotropy")


def _find_tagged_node(nt, role):
    return next((n for n in nt.nodes if n.get(NODE_TAG_PROP) == role), None)


def _find_all_tagged_nodes(nt, role):
    return [n for n in nt.nodes if n.get(NODE_TAG_PROP) == role]


def _clear_node_group(ng):
    ng.nodes.clear()
    ng.interface.clear()


def _link_mix_float(nodes, links, fac_out, a_out, b_out, loc):
    m = _new_mix(nodes, "FLOAT", loc)
    f_in, a_in, b_in, res = _mix_sockets(m)
    links.new(fac_out, f_in)
    links.new(a_out, a_in)
    links.new(b_out, b_in)
    return res


def _scallop_profile(nodes, links, phase_out, blunt_out, x0, y0):
    p_frac = _new_math(nodes, "FRACT", (x0, y0))
    links.new(phase_out, p_frac.inputs[0])
    p2 = _new_math(nodes, "MULTIPLY", (x0 + 130, y0), val1=2.0)
    links.new(p_frac.outputs[0], p2.inputs[0])
    p2m1 = _new_math(nodes, "SUBTRACT", (x0 + 260, y0), val1=1.0)
    links.new(p2.outputs[0], p2m1.inputs[0])
    t_abs = _new_math(nodes, "ABSOLUTE", (x0 + 390, y0))
    links.new(p2m1.outputs[0], t_abs.inputs[0])
    t_safe = _new_math(nodes, "MAXIMUM", (x0 + 520, y0), val1=1e-5)
    links.new(t_abs.outputs[0], t_safe.inputs[0])
    h_pow = _new_math(nodes, "POWER", (x0 + 650, y0))
    links.new(t_safe.outputs[0], h_pow.inputs[0])
    links.new(blunt_out, h_pow.inputs[1])
    return h_pow.outputs[0], t_safe.outputs[0], p_frac.outputs[0]


def _scallop_profile_asym(nodes, links, phase_out, blunt_out, center_out, x0, y0):
    """Asymmetric shingled pass profile matching real pass-overwrite cutting order (Outside-In vs Inside-Out)."""
    p_frac = _new_math(nodes, "FRACT", (x0, y0))
    links.new(phase_out, p_frac.inputs[0])

    # Left wing: (center - p) / center
    c_mp = _new_math(nodes, "SUBTRACT", (x0 + 130, y0 + 60))
    links.new(center_out, c_mp.inputs[0])
    links.new(p_frac.outputs[0], c_mp.inputs[1])
    t_left = _new_math(nodes, "DIVIDE", (x0 + 260, y0 + 60))
    links.new(c_mp.outputs[0], t_left.inputs[0])
    links.new(center_out, t_left.inputs[1])

    # Right wing: (p - center) / (1 - center)
    p_mc = _new_math(nodes, "SUBTRACT", (x0 + 130, y0 - 60))
    links.new(p_frac.outputs[0], p_mc.inputs[0])
    links.new(center_out, p_mc.inputs[1])
    one_mc = _new_math(nodes, "SUBTRACT", (x0 + 130, y0 - 160), val0=1.0)
    links.new(center_out, one_mc.inputs[1])
    t_right = _new_math(nodes, "DIVIDE", (x0 + 260, y0 - 60))
    links.new(p_mc.outputs[0], t_right.inputs[0])
    links.new(one_mc.outputs[0], t_right.inputs[1])

    t_max = _new_math(nodes, "MAXIMUM", (x0 + 390, y0), use_clamp=True)
    links.new(t_left.outputs[0], t_max.inputs[0])
    links.new(t_right.outputs[0], t_max.inputs[1])

    t_safe = _new_math(nodes, "MAXIMUM", (x0 + 520, y0), val1=1e-5)
    links.new(t_max.outputs[0], t_safe.inputs[0])

    h_pow = _new_math(nodes, "POWER", (x0 + 650, y0))
    links.new(t_safe.outputs[0], h_pow.inputs[0])
    links.new(blunt_out, h_pow.inputs[1])
    return h_pow.outputs[0], t_safe.outputs[0], p_frac.outputs[0]


def _build_roughness_gain_delta(nodes, links, m_swept_out, gain_sock, weight_sock, x0, y0):
    """Compute signed additive Roughness Gain modulated by blade-swept vs residual-cusp weight.

    - weight = 0.0: uniform gain across both blade-swept floor and residual cusp ridges
    - weight = 0.5: linear profile (1.0 on blade-swept floor -> 0.0 on cusp ridge tips)
    - weight = 1.0: crisp S-curve bimodal separation (full gain on swept floor, 0.0 on residual cusp ridges)
    """
    m_cl = _new_math(nodes, "ADD", (x0, y0), use_clamp=True, val1=0.0)
    links.new(m_swept_out, m_cl.inputs[0])

    w_low = _new_math(nodes, "MULTIPLY", (x0, y0 - 140), use_clamp=True, val1=2.0)
    links.new(weight_sock, w_low.inputs[0])

    w_sub = _new_math(nodes, "SUBTRACT", (x0, y0 - 260), val1=0.5)
    links.new(weight_sock, w_sub.inputs[0])
    w_hi = _new_math(nodes, "MULTIPLY", (x0 + 130, y0 - 260), use_clamp=True, val1=2.0)
    links.new(w_sub.outputs[0], w_hi.inputs[0])

    mr_crisp = _new_smoothstep(nodes, (x0 + 160, y0 - 40), 0.30, 0.70, 0.0, 1.0)
    links.new(m_cl.outputs[0], mr_crisp.inputs["Value"])

    # weight 0.5 -> 1.0 sharpens linear mask into crisp blade-vs-ridge S-curve contrast!
    m_shaped = _link_mix_float(nodes, links, w_hi.outputs[0], m_cl.outputs[0], mr_crisp.outputs["Result"], (x0 + 380, y0 - 80))

    one_c = _new_math(nodes, "ADD", (x0 + 380, y0 + 80), val0=1.0, val1=0.0)
    w_eff = _link_mix_float(nodes, links, w_low.outputs[0], one_c.outputs[0], m_shaped, (x0 + 580, y0 - 20))

    delta = _new_math(nodes, "MULTIPLY", (x0 + 760, y0 - 20))
    links.new(gain_sock, delta.inputs[0])
    links.new(w_eff, delta.inputs[1])
    return delta.outputs[0]


# ---------------------------------------------------------------------------
# Node Group 1: CNC 凹腔刀路法线 (v2.1 — True Cycloidal Arcs + Medial Coherence Mask)
# ---------------------------------------------------------------------------

def ensure_pocket_node_group(force_rebuild=False):
    """Create or update the shared `CNC 凹腔刀路法线` shader node group (v2.1)."""
    ng = bpy.data.node_groups.get(NG_POCKET_NAME)
    if ng is not None and not force_rebuild:
        in_names = {
            item.name
            for item in ng.interface.items_tree
            if item.item_type == "SOCKET" and item.in_out == "INPUT"
        }
        if (
            ng.get("cnc_ng_version") == "2.5.1"
            and "距离场辅助" in in_names
            and "距离场弧长" in in_names
            and "距离场核心" in in_names
            and "面组配置" in in_names
            and "走刀顺序" in in_names
            and "外圈精修刀数" in in_names
            and "粗糙度增益" in in_names
            and "粗糙度增益权重" in in_names
        ):
            return ng

    if ng is None:
        ng = bpy.data.node_groups.new(NG_POCKET_NAME, "ShaderNodeTree")
    else:
        _clear_node_group(ng)

    # Interface Inputs
    _add_socket(ng, "基础法线", "INPUT", "NodeSocketVector", hide_value=True)
    _add_socket(ng, "平面U切线", "INPUT", "NodeSocketVector", hide_value=True)
    _add_socket(ng, "距离场像素", "INPUT", "NodeSocketColor", default=(0.0, 1.0, 0.0, 1.0))
    _add_socket(ng, "距离场辅助", "INPUT", "NodeSocketColor", default=(0.0, 1.0, 0.0, 1.0))
    _add_socket(ng, "距离场弧长", "INPUT", "NodeSocketFloat", default=0.0)
    _add_socket(ng, "距离场核心", "INPUT", "NodeSocketColor", default=(0.0, 1.0, 0.0, 1.0))
    _add_socket(ng, "距离场核心弧长", "INPUT", "NodeSocketFloat", default=0.0)
    _add_socket(ng, "距离场核心转角", "INPUT", "NodeSocketFloat", default=0.0)
    _add_socket(ng, "局部平面坐标", "INPUT", "NodeSocketVector", default=(0.0, 0.0, 0.0))
    _add_socket(ng, "面组配置", "INPUT", "NodeSocketVector", default=(0.0, 0.0, 0.0))
    _add_socket(ng, "凹腔模式", "INPUT", "NodeSocketFloat", default=0.0, min_val=0.0, max_val=4.0)
    _add_socket(ng, "走刀顺序", "INPUT", "NodeSocketFloat", default=0.0, min_val=0.0, max_val=1.0)
    _add_socket(ng, "外圈精修刀数", "INPUT", "NodeSocketFloat", default=float(DEFAULT_OUTER_FINISH_PASSES), min_val=0.0, max_val=8.0)
    _add_socket(ng, "方向角度 (度)", "INPUT", "NodeSocketFloat", default=0.0, min_val=-360.0, max_val=360.0)
    _add_socket(ng, "中心 X 偏移 (毫米)", "INPUT", "NodeSocketFloat", default=0.0, min_val=-10000.0, max_val=10000.0)
    _add_socket(ng, "中心 Y 偏移 (毫米)", "INPUT", "NodeSocketFloat", default=0.0, min_val=-10000.0, max_val=10000.0)
    _add_socket(ng, "刀具直径 (毫米)", "INPUT", "NodeSocketFloat", default=DEFAULT_CUTTER_DIAMETER_MM, min_val=0.5, max_val=300.0)
    _add_socket(ng, "每转进给 (毫米)", "INPUT", "NodeSocketFloat", default=DEFAULT_FEED_PITCH_MM, min_val=0.03, max_val=20.0)
    _add_socket(ng, "后刀面交叉", "INPUT", "NodeSocketFloat", default=DEFAULT_TRAILING_CROSSHATCH, min_val=0.0, max_val=1.0)
    _add_socket(ng, "刀路间距 (毫米)", "INPUT", "NodeSocketFloat", default=DEFAULT_STEPOVER_MM, min_val=0.01, max_val=100.0)
    _add_socket(ng, "残留峰高 (微米)", "INPUT", "NodeSocketFloat", default=DEFAULT_SCALLOP_HEIGHT_UM, min_val=0.0, max_val=5000.0)
    _add_socket(ng, "法线强度", "INPUT", "NodeSocketFloat", default=DEFAULT_NORMAL_STRENGTH, min_val=0.0, max_val=10.0)
    _add_socket(ng, "刀具截面圆钝度", "INPUT", "NodeSocketFloat", default=DEFAULT_CUTTER_BLUNTNESS, min_val=0.1, max_val=10.0)
    _add_socket(ng, "刀纹写实度", "INPUT", "NodeSocketFloat", default=DEFAULT_REALISM, min_val=0.0, max_val=1.0)
    _add_socket(ng, "刀纹各向异性", "INPUT", "NodeSocketFloat", default=DEFAULT_POCKET_ANISOTROPY, min_val=0.0, max_val=0.98)
    _add_socket(ng, "底刃进给弧纹", "INPUT", "NodeSocketFloat", default=DEFAULT_FEED_ARC_STRENGTH, min_val=0.0, max_val=1.0)
    _add_socket(ng, "进给/转速比 (毫米/齿)", "INPUT", "NodeSocketFloat", default=DEFAULT_FEED_PER_TOOTH_MM, min_val=0.02, max_val=5.0)
    _add_socket(ng, "交汇接刀痕", "INPUT", "NodeSocketFloat", default=DEFAULT_JUNCTION_MARK_STRENGTH, min_val=0.0, max_val=1.0)
    _add_socket(ng, "粗糙度增益", "INPUT", "NodeSocketFloat", default=DEFAULT_ROUGHNESS_GAIN, min_val=-0.5, max_val=0.5)
    _add_socket(ng, "粗糙度增益权重", "INPUT", "NodeSocketFloat", default=DEFAULT_ROUGHNESS_GAIN_WEIGHT, min_val=0.0, max_val=1.0)

    # Interface Outputs
    _add_socket(ng, "法线", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "切向", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "粗糙度偏移", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "粗糙度增益偏移", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "各向异性", "OUTPUT", "NodeSocketFloat")

    nodes = ng.nodes
    links = ng.links

    g_in = nodes.new("NodeGroupInput")
    g_in.location = (-2400, 0)
    g_out = nodes.new("NodeGroupOutput")
    g_out.location = (2400, 0)

    # ---- Separate EXR Strip 0 (Wall), Strip 1 (Aux), and Strip 2 (Regularized Core) ----
    sep_df = nodes.new("ShaderNodeSeparateColor")
    sep_df.mode = "RGB"
    sep_df.location = (-2080, 680)
    links.new(g_in.outputs["距离场像素"], sep_df.inputs["Color"])

    sep_aux = nodes.new("ShaderNodeSeparateColor")
    sep_aux.mode = "RGB"
    sep_aux.location = (-2080, 1020)
    links.new(g_in.outputs["距离场辅助"], sep_aux.inputs["Color"])

    sep_core = nodes.new("ShaderNodeSeparateColor")
    sep_core.mode = "RGB"
    sep_core.location = (-2080, 1340)
    links.new(g_in.outputs["距离场核心"], sep_core.inputs["Color"])

    # Normalize wall inward normal (G, B)
    g2 = _new_math(nodes, "MULTIPLY", (-1880, 820))
    links.new(sep_df.outputs["Green"], g2.inputs[0])
    links.new(sep_df.outputs["Green"], g2.inputs[1])
    b2 = _new_math(nodes, "MULTIPLY", (-1880, 700))
    links.new(sep_df.outputs["Blue"], b2.inputs[0])
    links.new(sep_df.outputs["Blue"], b2.inputs[1])
    gb2 = _new_math(nodes, "ADD", (-1720, 760))
    links.new(g2.outputs[0], gb2.inputs[0])
    links.new(b2.outputs[0], gb2.inputs[1])
    g_len = _new_math(nodes, "SQRT", (-1560, 760))
    links.new(gb2.outputs[0], g_len.inputs[0])
    g_len_safe = _new_math(nodes, "MAXIMUM", (-1400, 760), val1=1e-4)
    links.new(g_len.outputs[0], g_len_safe.inputs[0])

    gx_w = _new_math(nodes, "DIVIDE", (-1240, 840))
    links.new(sep_df.outputs["Green"], gx_w.inputs[0])
    links.new(g_len_safe.outputs[0], gx_w.inputs[1])
    gy_w = _new_math(nodes, "DIVIDE", (-1240, 700))
    links.new(sep_df.outputs["Blue"], gy_w.inputs[0])
    links.new(g_len_safe.outputs[0], gy_w.inputs[1])

    # Normalize core inward normal (G, B) & extract core coherence directly from vector length!
    cg2 = _new_math(nodes, "MULTIPLY", (-1880, 1460))
    links.new(sep_core.outputs["Green"], cg2.inputs[0])
    links.new(sep_core.outputs["Green"], cg2.inputs[1])
    cb2 = _new_math(nodes, "MULTIPLY", (-1880, 1340))
    links.new(sep_core.outputs["Blue"], cb2.inputs[0])
    links.new(sep_core.outputs["Blue"], cb2.inputs[1])
    cgb2 = _new_math(nodes, "ADD", (-1720, 1400))
    links.new(cg2.outputs[0], cgb2.inputs[0])
    links.new(cb2.outputs[0], cgb2.inputs[1])
    c_len = _new_math(nodes, "SQRT", (-1560, 1400))
    links.new(cgb2.outputs[0], c_len.inputs[0])
    c_len_safe = _new_math(nodes, "MAXIMUM", (-1400, 1400), val1=1e-4)
    links.new(c_len.outputs[0], c_len_safe.inputs[0])

    gx_c = _new_math(nodes, "DIVIDE", (-1240, 1460))
    links.new(sep_core.outputs["Green"], gx_c.inputs[0])
    links.new(c_len_safe.outputs[0], gx_c.inputs[1])
    gy_c = _new_math(nodes, "DIVIDE", (-1240, 1340))
    links.new(sep_core.outputs["Blue"], gy_c.inputs[0])
    links.new(c_len_safe.outputs[0], gy_c.inputs[1])

    mr_core_ac = _new_smoothstep(nodes, (-1400, 1220), 0.80, 0.94, 0.0, 1.0)
    links.new(c_len.outputs[0], mr_core_ac.inputs["Value"])

    # Decoupled analytical masks from Linear-filtered EXR Strip 1
    arc_clean_wall = sep_aux.outputs["Green"]
    medial_mask_out = sep_aux.outputs["Blue"]
    theta_wall = sep_aux.outputs["Red"]

    sep_xy = nodes.new("ShaderNodeSeparateXYZ")
    sep_xy.location = (-2080, 220)
    links.new(g_in.outputs["局部平面坐标"], sep_xy.inputs["Vector"])

    safe_step = _new_math(nodes, "MAXIMUM", (-2080, -340), val1=0.01)
    links.new(g_in.outputs["刀路间距 (毫米)"], safe_step.inputs[0])

    blunt_safe = _new_math(nodes, "MAXIMUM", (-2080, -500), val1=0.15)
    links.new(g_in.outputs["刀具截面圆钝度"], blunt_safe.inputs[0])

    # Per-face-group live override vector (X=cutting_order, Y=outer_finish_passes, Z=valid)
    sep_gcfg = nodes.new("ShaderNodeSeparateXYZ")
    sep_gcfg.location = (-2380, 1660)
    links.new(g_in.outputs["面组配置"], sep_gcfg.inputs["Vector"])
    has_gcfg = _new_math(nodes, "GREATER_THAN", (-2240, 1740), val1=0.5)
    links.new(sep_gcfg.outputs["Z"], has_gcfg.inputs[0])
    eff_order_out = _link_mix_float(nodes, links, has_gcfg.outputs[0], g_in.outputs["走刀顺序"], sep_gcfg.outputs["X"], (-2240, 1620))
    eff_outer_out = _link_mix_float(nodes, links, has_gcfg.outputs[0], g_in.outputs["外圈精修刀数"], sep_gcfg.outputs["Y"], (-2240, 1500))

    # Cutting Order flags: 0 = Outside-In (由外向内), 1 = Inside-Out (由内向外)
    is_inout = _new_math(nodes, "GREATER_THAN", (-2080, 1660), val1=0.5)
    links.new(eff_order_out, is_inout.inputs[0])
    has_outer_fin = _new_math(nodes, "GREATER_THAN", (-2080, 1540), val1=0.5)
    links.new(eff_outer_out, has_outer_fin.inputs[0])
    inout_core_en = _new_math(nodes, "MULTIPLY", (-1880, 1620))
    links.new(is_inout.outputs[0], inout_core_en.inputs[0])
    links.new(has_outer_fin.outputs[0], inout_core_en.inputs[1])

    outer_cnt_pos = _new_math(nodes, "MAXIMUM", (-1880, 1740), val1=0.0)
    links.new(eff_outer_out, outer_cnt_pos.inputs[0])
    w_outer_mm = _new_math(nodes, "MULTIPLY", (-1700, 1700))
    links.new(outer_cnt_pos.outputs[0], w_outer_mm.inputs[0])
    links.new(safe_step.outputs[0], w_outer_mm.inputs[1])

    # Exact outer-finish overwrite mask: d_wall < outer_finish_passes * stepover!
    in_outer_zone = _new_math(nodes, "LESS_THAN", (-1520, 1700))
    links.new(sep_df.outputs["Red"], in_outer_zone.inputs[0])
    links.new(w_outer_mm.outputs[0], in_outer_zone.inputs[1])
    not_outer_zone = _new_math(nodes, "SUBTRACT", (-1360, 1700), val0=1.0)
    links.new(in_outer_zone.outputs[0], not_outer_zone.inputs[1])
    use_core = _new_math(nodes, "MULTIPLY", (-1200, 1660))
    links.new(inout_core_en.outputs[0], use_core.inputs[0])
    links.new(not_outer_zone.outputs[0], use_core.inputs[1])

    # Overwrite seam guard & crisp physical cut lip strictly where wall diverges from regularized core!
    dw_sub_wo = _new_math(nodes, "SUBTRACT", (-1520, 1860))
    links.new(sep_df.outputs["Red"], dw_sub_wo.inputs[0])
    links.new(w_outer_mm.outputs[0], dw_sub_wo.inputs[1])
    dw_seam_abs = _new_math(nodes, "ABSOLUTE", (-1360, 1860))
    links.new(dw_sub_wo.outputs[0], dw_seam_abs.inputs[0])
    dw_seam_norm = _new_math(nodes, "DIVIDE", (-1200, 1860))
    links.new(dw_seam_abs.outputs[0], dw_seam_norm.inputs[0])
    links.new(safe_step.outputs[0], dw_seam_norm.inputs[1])

    mr_seam_taper = _new_smoothstep(nodes, (-1040, 1860), 0.02, 0.10, 0.0, 1.0)
    links.new(dw_seam_norm.outputs[0], mr_seam_taper.inputs["Value"])
    one_seam = _new_math(nodes, "ADD", (-1040, 1720), val0=1.0, val1=0.0)
    seam_arc_gate = _link_mix_float(nodes, links, inout_core_en.outputs[0], one_seam.outputs[0], mr_seam_taper.outputs["Result"], (-860, 1820))

    # Measure core-vs-wall divergence so lip ONLY appears where outer contour slices across core passes!
    dw_dc = _new_math(nodes, "SUBTRACT", (-1520, 2020))
    links.new(sep_df.outputs["Red"], dw_dc.inputs[0])
    links.new(sep_core.outputs["Red"], dw_dc.inputs[1])
    dw_dc_abs = _new_math(nodes, "ABSOLUTE", (-1360, 2020))
    links.new(dw_dc.outputs[0], dw_dc_abs.inputs[0])
    step_div_ref = _new_math(nodes, "MULTIPLY", (-1360, 2140), val1=0.35)
    links.new(safe_step.outputs[0], step_div_ref.inputs[0])
    core_div_d = _new_math(nodes, "DIVIDE", (-1200, 2060), use_clamp=True)
    links.new(dw_dc_abs.outputs[0], core_div_d.inputs[0])
    links.new(step_div_ref.outputs[0], core_div_d.inputs[1])

    dgx = _new_math(nodes, "SUBTRACT", (-1040, 2060))
    links.new(gx_w.outputs[0], dgx.inputs[0])
    links.new(gx_c.outputs[0], dgx.inputs[1])
    dgx_a = _new_math(nodes, "ABSOLUTE", (-900, 2060))
    links.new(dgx.outputs[0], dgx_a.inputs[0])
    dgy = _new_math(nodes, "SUBTRACT", (-1040, 2180))
    links.new(gy_w.outputs[0], dgy.inputs[0])
    links.new(gy_c.outputs[0], dgy.inputs[1])
    dgy_a = _new_math(nodes, "ABSOLUTE", (-900, 2180))
    links.new(dgy.outputs[0], dgy_a.inputs[0])
    dg_sum = _new_math(nodes, "ADD", (-760, 2120))
    links.new(dgx_a.outputs[0], dg_sum.inputs[0])
    links.new(dgy_a.outputs[0], dg_sum.inputs[1])
    core_div = _new_math(nodes, "ADD", (-600, 2080), use_clamp=True)
    links.new(core_div_d.outputs[0], core_div.inputs[0])
    links.new(dg_sum.outputs[0], core_div.inputs[1])

    mr_lip_zone = _new_smoothstep(nodes, (-1040, 1980), 0.0, 0.09, 1.0, 0.0)
    links.new(dw_seam_norm.outputs[0], mr_lip_zone.inputs["Value"])
    lip_m1 = _new_math(nodes, "MULTIPLY", (-600, 1940))
    links.new(mr_lip_zone.outputs["Result"], lip_m1.inputs[0])
    links.new(in_outer_zone.outputs[0], lip_m1.inputs[1])
    lip_m2 = _new_math(nodes, "MULTIPLY", (-440, 1940))
    links.new(lip_m1.outputs[0], lip_m2.inputs[0])
    links.new(inout_core_en.outputs[0], lip_m2.inputs[1])
    lip_m3 = _new_math(nodes, "MULTIPLY", (-280, 1980))
    links.new(lip_m2.outputs[0], lip_m3.inputs[0])
    links.new(core_div.outputs[0], lip_m3.inputs[1])
    seam_lip_h = _new_math(nodes, "MULTIPLY", (-120, 1980), val1=0.32)
    links.new(lip_m3.outputs[0], seam_lip_h.inputs[0])

    # Mode selection flags
    is_ge1 = _new_math(nodes, "GREATER_THAN", (-1760, 1460), val1=0.5)
    links.new(g_in.outputs["凹腔模式"], is_ge1.inputs[0])
    is_ge2 = _new_math(nodes, "GREATER_THAN", (-1760, 1340), val1=1.5)
    links.new(g_in.outputs["凹腔模式"], is_ge2.inputs[0])
    is_ge3 = _new_math(nodes, "GREATER_THAN", (-1760, 1220), val1=2.5)
    links.new(g_in.outputs["凹腔模式"], is_ge3.inputs[0])
    is_ge4 = _new_math(nodes, "GREATER_THAN", (-1760, 1100), val1=3.5)
    links.new(g_in.outputs["凹腔模式"], is_ge4.inputs[0])

    is_contour = _new_math(nodes, "SUBTRACT", (-1580, 1460), val0=1.0)
    links.new(is_ge1.outputs[0], is_contour.inputs[1])

    not_ge3 = _new_math(nodes, "SUBTRACT", (-1580, 1220), val0=1.0)
    links.new(is_ge3.outputs[0], not_ge3.inputs[1])
    is_spiral = _new_math(nodes, "MULTIPLY", (-1420, 1340))
    links.new(is_ge2.outputs[0], is_spiral.inputs[0])
    links.new(not_ge3.outputs[0], is_spiral.inputs[1])
    not_spiral = _new_math(nodes, "SUBTRACT", (-1260, 1340), val0=1.0)
    links.new(is_spiral.outputs[0], not_spiral.inputs[1])

    # is_parallel = is_ge1 * (1 - is_ge2)
    not_ge2 = _new_math(nodes, "SUBTRACT", (-1580, 1340), val0=1.0)
    links.new(is_ge2.outputs[0], not_ge2.inputs[1])
    is_parallel = _new_math(nodes, "MULTIPLY", (-1420, 1460))
    links.new(is_ge1.outputs[0], is_parallel.inputs[0])
    links.new(not_ge2.outputs[0], is_parallel.inputs[1])

    # ---- Mode 0: Contour Offset (Wall vs Inside-Out Regularized Core!) ----
    coord_0_eff = _link_mix_float(nodes, links, use_core.outputs[0], sep_df.outputs["Red"], sep_core.outputs["Red"], (-1760, 480))
    gx_u = _link_mix_float(nodes, links, use_core.outputs[0], gx_w.outputs[0], gx_c.outputs[0], (-1040, 820))
    gy_u = _link_mix_float(nodes, links, use_core.outputs[0], gy_w.outputs[0], gy_c.outputs[0], (-1040, 700))
    s0_eff = _link_mix_float(nodes, links, use_core.outputs[0], g_in.outputs["距离场弧长"], g_in.outputs["距离场核心弧长"], (-880, 560))
    theta_out = _link_mix_float(nodes, links, use_core.outputs[0], theta_wall, g_in.outputs["距离场核心转角"], (-880, 440))
    arc_clean_0 = _link_mix_float(nodes, links, use_core.outputs[0], arc_clean_wall, mr_core_ac.outputs["Result"], (-880, 1080))
    arc_clean_out_n = _new_math(nodes, "MULTIPLY", (-700, 1080))
    links.new(arc_clean_0, arc_clean_out_n.inputs[0])
    links.new(seam_arc_gate, arc_clean_out_n.inputs[1])
    arc_clean_out = arc_clean_out_n.outputs[0]

    # Exact contour 2D tangent: (-gy_u, gx_u)
    tu_0 = _new_math(nodes, "MULTIPLY", (-880, 880), val1=-1.0)
    links.new(gy_u, tu_0.inputs[0])
    tv_0 = gx_u

    # ---- Rotated Linear Frame (Parallel, Face Mill, Trochoidal) ----
    rad = _new_math(nodes, "RADIANS", (-1760, 160))
    links.new(g_in.outputs["方向角度 (度)"], rad.inputs[0])
    cos_t = _new_math(nodes, "COSINE", (-1580, 220))
    links.new(rad.outputs[0], cos_t.inputs[0])
    sin_t = _new_math(nodes, "SINE", (-1580, 80))
    links.new(rad.outputs[0], sin_t.inputs[0])

    x_c = _new_math(nodes, "MULTIPLY", (-1380, 260))
    links.new(sep_xy.outputs["X"], x_c.inputs[0])
    links.new(cos_t.outputs[0], x_c.inputs[1])
    y_s = _new_math(nodes, "MULTIPLY", (-1380, 140))
    links.new(sep_xy.outputs["Y"], y_s.inputs[0])
    links.new(sin_t.outputs[0], y_s.inputs[1])
    s_lin = _new_math(nodes, "ADD", (-1200, 200))
    links.new(x_c.outputs[0], s_lin.inputs[0])
    links.new(y_s.outputs[0], s_lin.inputs[1])

    x_s = _new_math(nodes, "MULTIPLY", (-1380, 0))
    links.new(sep_xy.outputs["X"], x_s.inputs[0])
    links.new(sin_t.outputs[0], x_s.inputs[1])
    y_c = _new_math(nodes, "MULTIPLY", (-1380, -120))
    links.new(sep_xy.outputs["Y"], y_c.inputs[0])
    links.new(cos_t.outputs[0], y_c.inputs[1])
    a_lin = _new_math(nodes, "SUBTRACT", (-1200, -60))
    links.new(y_c.outputs[0], a_lin.inputs[0])
    links.new(x_s.outputs[0], a_lin.inputs[1])

    tu_1 = _new_math(nodes, "MULTIPLY", (-1040, 1020), val1=-1.0)
    links.new(sin_t.outputs[0], tu_1.inputs[0])
    tv_1 = cos_t.outputs[0]

    # ---- Mode 2: Continuous Archimedean Spiral (连续螺旋) ----
    dx = _new_math(nodes, "SUBTRACT", (-1680, -240))
    links.new(sep_xy.outputs["X"], dx.inputs[0])
    links.new(g_in.outputs["中心 X 偏移 (毫米)"], dx.inputs[1])
    dy = _new_math(nodes, "SUBTRACT", (-1680, -380))
    links.new(sep_xy.outputs["Y"], dy.inputs[0])
    links.new(g_in.outputs["中心 Y 偏移 (毫米)"], dy.inputs[1])

    dx2 = _new_math(nodes, "MULTIPLY", (-1500, -220))
    links.new(dx.outputs[0], dx2.inputs[0])
    links.new(dx.outputs[0], dx2.inputs[1])
    dy2 = _new_math(nodes, "MULTIPLY", (-1500, -340))
    links.new(dy.outputs[0], dy2.inputs[0])
    links.new(dy.outputs[0], dy2.inputs[1])
    r2 = _new_math(nodes, "ADD", (-1340, -280))
    links.new(dx2.outputs[0], r2.inputs[0])
    links.new(dy2.outputs[0], r2.inputs[1])
    r_val = _new_math(nodes, "SQRT", (-1180, -280))
    links.new(r2.outputs[0], r_val.inputs[0])
    r_safe = _new_math(nodes, "MAXIMUM", (-1020, -280), val1=1e-4)
    links.new(r_val.outputs[0], r_safe.inputs[0])

    phi = _new_math(nodes, "ARCTAN2", (-1500, -480))
    links.new(dy.outputs[0], phi.inputs[0])
    links.new(dx.outputs[0], phi.inputs[1])

    phi_norm = _new_math(nodes, "DIVIDE", (-1320, -480), val1=2.0 * math.pi)
    links.new(phi.outputs[0], phi_norm.inputs[0])
    sp_pitch = _new_math(nodes, "MULTIPLY", (-1140, -460))
    links.new(safe_step.outputs[0], sp_pitch.inputs[0])
    links.new(phi_norm.outputs[0], sp_pitch.inputs[1])
    coord_2 = _new_math(nodes, "SUBTRACT", (-960, -380))
    links.new(r_val.outputs[0], coord_2.inputs[0])
    links.new(sp_pitch.outputs[0], coord_2.inputs[1])

    neg_dy = _new_math(nodes, "MULTIPLY", (-1040, 1140), val1=-1.0)
    links.new(dy.outputs[0], neg_dy.inputs[0])
    tu_2 = _new_math(nodes, "DIVIDE", (-880, 1140))
    links.new(neg_dy.outputs[0], tu_2.inputs[0])
    links.new(r_safe.outputs[0], tu_2.inputs[1])
    tv_2 = _new_math(nodes, "DIVIDE", (-880, 1020))
    links.new(dx.outputs[0], tv_2.inputs[0])
    links.new(r_safe.outputs[0], tv_2.inputs[1])

    # Subtle metallic micro-grain (low-amplitude, non-frosted)
    noise_fine = nodes.new("ShaderNodeTexNoise")
    noise_fine.noise_dimensions = "2D"
    noise_fine.inputs["Scale"].default_value = 5.0
    noise_fine.inputs["Detail"].default_value = 2.0
    noise_fine.inputs["Roughness"].default_value = 0.5
    noise_fine.location = (-1180, -860)
    links.new(g_in.outputs["局部平面坐标"], noise_fine.inputs["Vector"])
    fine_signed = _new_math(nodes, "SUBTRACT", (-960, -860), val1=0.5)
    links.new(noise_fine.outputs["Fac"], fine_signed.inputs[0])

    # ---- Branch A: Modes 0, 1, 2 (Contour / Parallel / Spiral) ----
    c01 = _link_mix_float(nodes, links, is_ge1.outputs[0], coord_0_eff, s_lin.outputs[0], (-720, 260))
    c012 = _link_mix_float(nodes, links, is_ge2.outputs[0], c01, coord_2.outputs[0], (-540, 200))

    u_mod = _new_math(nodes, "DIVIDE", (-340, 200))
    links.new(c012, u_mod.inputs[0])
    links.new(safe_step.outputs[0], u_mod.inputs[1])

    pass_id_a = _new_math(nodes, "FLOOR", (-160, 40))
    links.new(u_mod.outputs[0], pass_id_a.inputs[0])

    # Exact Steiner parallel-offset physical arc-length along pass centerline d_pass = max((pass_id + 0.5) * stepover, 0.1*step)
    pid_mid = _new_math(nodes, "ADD", (-520, -20), val1=0.5)
    links.new(pass_id_a.outputs[0], pid_mid.inputs[0])
    d_pass_raw = _new_math(nodes, "MULTIPLY", (-360, -20))
    links.new(pid_mid.outputs[0], d_pass_raw.inputs[0])
    links.new(safe_step.outputs[0], d_pass_raw.inputs[1])
    d_pass_mm = _new_math(nodes, "MAXIMUM", (-280, -20), val1=0.05)
    links.new(d_pass_raw.outputs[0], d_pass_mm.inputs[0])
    d_theta_mm = _new_math(nodes, "MULTIPLY", (-200, -40))
    links.new(d_pass_mm.outputs[0], d_theta_mm.inputs[0])
    links.new(theta_out, d_theta_mm.inputs[1])
    along_0_steiner = _new_math(nodes, "ADD", (-40, -40))
    links.new(s0_eff, along_0_steiner.inputs[0])
    links.new(d_theta_mm.outputs[0], along_0_steiner.inputs[1])

    # Exact continuous unwrapped spiral arc-length (ZERO ±pi branch-cut seam, ZERO radial shear!):
    # On Archimedean spiral r = (w / 2pi) * theta:
    #   theta_unwrap = 2*pi * floor(u_mod) + phi  (continuous across phi = ±pi!)
    #   a_spiral     = (w / 4pi) * max(theta_unwrap, 0)^2  ->  da/ds === 1.000, da/dr === 0.000!
    twopi_k = _new_math(nodes, "MULTIPLY", (-520, -240), val1=2.0 * math.pi)
    links.new(pass_id_a.outputs[0], twopi_k.inputs[0])
    theta_unwrap = _new_math(nodes, "ADD", (-360, -240))
    links.new(twopi_k.outputs[0], theta_unwrap.inputs[0])
    links.new(phi.outputs[0], theta_unwrap.inputs[1])
    theta_pos = _new_math(nodes, "MAXIMUM", (-200, -240), val1=0.0)
    links.new(theta_unwrap.outputs[0], theta_pos.inputs[0])
    theta_sq = _new_math(nodes, "MULTIPLY", (-40, -240))
    links.new(theta_pos.outputs[0], theta_sq.inputs[0])
    links.new(theta_pos.outputs[0], theta_sq.inputs[1])
    w_over_4pi = _new_math(nodes, "MULTIPLY", (-200, -360), val1=1.0 / (4.0 * math.pi))
    links.new(safe_step.outputs[0], w_over_4pi.inputs[0])
    a_spiral = _new_math(nodes, "MULTIPLY", (120, -280))
    links.new(w_over_4pi.outputs[0], a_spiral.inputs[0])
    links.new(theta_sq.outputs[0], a_spiral.inputs[1])

    # Smooth center fade for spiral feed arcs so r -> 0 origin never pinches
    r_over_w = _new_math(nodes, "DIVIDE", (-360, -480))
    links.new(r_val.outputs[0], r_over_w.inputs[0])
    links.new(safe_step.outputs[0], r_over_w.inputs[1])
    mr_spiral_ctr = _new_smoothstep(nodes, (-180, -480), 0.40, 1.15, 0.0, 1.0)
    links.new(r_over_w.outputs[0], mr_spiral_ctr.inputs["Value"])

    # Along-path exact arc-length: Mode 0 -> Steiner, Mode 1 -> a_lin, Mode 2 -> a_spiral (seamless!)
    along_01 = _link_mix_float(nodes, links, is_ge1.outputs[0], along_0_steiner.outputs[0], a_lin.outputs[0], (140, -40))
    along_012 = _link_mix_float(nodes, links, is_ge2.outputs[0], along_01, a_spiral.outputs[0], (300, -40))

    # Alternating odd/even pass parity (-1 / +1) for zigzag parallel passes & climb/conv sheen
    half_pa = _new_math(nodes, "MULTIPLY", (-160, -140), val1=0.5)
    links.new(pass_id_a.outputs[0], half_pa.inputs[0])
    pa_frac = _new_math(nodes, "FRACT", (-20, -140))
    links.new(half_pa.outputs[0], pa_frac.inputs[0])
    pa_step = _new_math(nodes, "GREATER_THAN", (120, -140), val1=0.25)
    links.new(pa_frac.outputs[0], pa_step.inputs[0])
    pa_2 = _new_math(nodes, "MULTIPLY", (260, -140), val1=2.0)
    links.new(pa_step.outputs[0], pa_2.inputs[0])
    parity_a = _new_math(nodes, "SUBTRACT", (400, -140), val1=1.0)
    links.new(pa_2.outputs[0], parity_a.inputs[0])

    # Asymmetric shingled lane scallop profile reflecting true pass-overwrite cutting order:
    # Outside-In (is_inout=0): trough at 0.40 (later inner pass clips p->1); Inside-Out (is_inout=1): trough at 0.60 (later outer pass clips p->0)!
    c_outin = _new_math(nodes, "ADD", (-320, 360), val0=0.40, val1=0.0)
    c_inout = _new_math(nodes, "ADD", (-320, 440), val0=0.60, val1=0.0)
    c_sh_out = _link_mix_float(nodes, links, is_inout.outputs[0], c_outin.outputs[0], c_inout.outputs[0], (-160, 400))
    h_sc_a, t_a, p_a = _scallop_profile_asym(nodes, links, u_mod.outputs[0], blunt_safe.outputs[0], c_sh_out, -160, 240)

    # =========================================================================
    # TRUE NON-CIRCULAR CYCLOIDAL BOTTOM-CUTTER FEED ARCS (with Inside-Out / Outside-In overwrite asymmetry!)
    # =========================================================================
    cyc_c_out = _new_math(nodes, "ADD", (-120, -400), val0=0.36, val1=0.0)
    cyc_c_in = _new_math(nodes, "ADD", (-120, -480), val0=0.64, val1=0.0)
    p_cyc_ctr = _link_mix_float(nodes, links, is_inout.outputs[0], cyc_c_out.outputs[0], cyc_c_in.outputs[0], (-20, -420))
    p_centered = _new_math(nodes, "SUBTRACT", (60, -340))
    links.new(p_a, p_centered.inputs[0])
    links.new(p_cyc_ctr, p_centered.inputs[1])
    s_loc_a = _new_math(nodes, "MULTIPLY", (200, -340))
    links.new(p_centered.outputs[0], s_loc_a.inputs[0])
    links.new(safe_step.outputs[0], s_loc_a.inputs[1])

    # Cutter radius R = 0.85 * stepover (classic ~59% radial engagement -> curved arcs across lane)
    r_tool = _new_math(nodes, "MULTIPLY", (60, -500), val1=0.85)
    links.new(safe_step.outputs[0], r_tool.inputs[0])
    r_tool_safe = _new_math(nodes, "MAXIMUM", (200, -500), val1=0.01)
    links.new(r_tool.outputs[0], r_tool_safe.inputs[0])

    # q = s_loc / R in [-0.59, +0.59]
    q_raw = _new_math(nodes, "DIVIDE", (340, -400))
    links.new(s_loc_a.outputs[0], q_raw.inputs[0])
    links.new(r_tool_safe.outputs[0], q_raw.inputs[1])
    # Clamp q strictly inside (-0.95, +0.95) for NaN-proof sqrt & arcsin
    q_hi = _new_math(nodes, "MINIMUM", (480, -400), val1=0.95)
    links.new(q_raw.outputs[0], q_hi.inputs[0])
    q_clamped = _new_math(nodes, "MAXIMUM", (600, -400), val1=-0.95)
    links.new(q_hi.outputs[0], q_clamped.inputs[0])

    # Term 1 (circular cutting edge): R * sqrt(1 - q^2)
    q_sq = _new_math(nodes, "MULTIPLY", (740, -340))
    links.new(q_clamped.outputs[0], q_sq.inputs[0])
    links.new(q_clamped.outputs[0], q_sq.inputs[1])
    one_mq2 = _new_math(nodes, "SUBTRACT", (880, -340), val0=1.0)
    links.new(q_sq.outputs[0], one_mq2.inputs[1])
    one_mq2_s = _new_math(nodes, "MAXIMUM", (1000, -340), val1=0.01)
    links.new(one_mq2.outputs[0], one_mq2_s.inputs[0])
    sqrt_1mq2 = _new_math(nodes, "SQRT", (1120, -340))
    links.new(one_mq2_s.outputs[0], sqrt_1mq2.inputs[0])
    term_circle = _new_math(nodes, "MULTIPLY", (1260, -340))
    links.new(r_tool_safe.outputs[0], term_circle.inputs[0])
    links.new(sqrt_1mq2.outputs[0], term_circle.inputs[1])

    # Term 2 (spindle forward translation during cutter rotation angle alpha = arcsin(q)):
    # (2.5 * f_z / (2*pi)) * arcsin(q) -> authentic non-circular asymmetric cycloid skew!
    fz_safe = _new_math(nodes, "MAXIMUM", (600, -600), val1=0.02)
    links.new(g_in.outputs["进给/转速比 (毫米/齿)"], fz_safe.inputs[0])
    alpha_rad = _new_math(nodes, "ARCSINE", (740, -480))
    links.new(q_clamped.outputs[0], alpha_rad.inputs[0])
    cyc_k = _new_math(nodes, "MULTIPLY", (880, -600), val1=2.5 / (2.0 * math.pi))
    links.new(fz_safe.outputs[0], cyc_k.inputs[0])
    term_skew = _new_math(nodes, "MULTIPLY", (1040, -520))
    links.new(cyc_k.outputs[0], term_skew.inputs[0])
    links.new(alpha_rad.outputs[0], term_skew.inputs[1])

    # Full cycloidal arc offset delta_a_cyc = R*sqrt(1 - q^2) + (f_rev/(2*pi))*arcsin(q)
    delta_a_cyc = _new_math(nodes, "ADD", (1400, -400))
    links.new(term_circle.outputs[0], delta_a_cyc.inputs[0])
    links.new(term_skew.outputs[0], delta_a_cyc.inputs[1])

    # Zigzag direction flip on parallel mode (Mode 1); climb-milling direction flips with Cutting Order on Contour/Spiral!
    one_const = _new_math(nodes, "ADD", (400, -240), val0=1.0, val1=0.0)
    neg_one_const = _new_math(nodes, "ADD", (400, -320), val0=-1.0, val1=0.0)
    order_dir = _link_mix_float(nodes, links, is_inout.outputs[0], one_const.outputs[0], neg_one_const.outputs[0], (1240, -240))
    dir_sign_cyc = _link_mix_float(nodes, links, is_parallel.outputs[0], order_dir, parity_a.outputs[0], (1400, -240))
    delta_a_signed = _new_math(nodes, "MULTIPLY", (1540, -340))
    links.new(delta_a_cyc.outputs[0], delta_a_signed.inputs[0])
    links.new(dir_sign_cyc, delta_a_signed.inputs[1])

    a_cyc = _new_math(nodes, "SUBTRACT", (1680, -260))
    links.new(along_012, a_cyc.inputs[0])
    links.new(delta_a_signed.outputs[0], a_cyc.inputs[1])

    cyc_phase = _new_math(nodes, "DIVIDE", (1820, -260))
    links.new(a_cyc.outputs[0], cyc_phase.inputs[0])
    links.new(fz_safe.outputs[0], cyc_phase.inputs[1])

    # Per-tooth runout micro-variance (controlled by realism, replaces blotchy Perlin noise!)
    tooth_id = _new_math(nodes, "FLOOR", (1960, -420))
    links.new(cyc_phase.outputs[0], tooth_id.inputs[0])
    wn_tooth = nodes.new("ShaderNodeTexWhiteNoise")
    wn_tooth.noise_dimensions = "1D"
    wn_tooth.location = (2100, -420)
    links.new(tooth_id.outputs[0], wn_tooth.inputs["W"])
    tooth_signed = _new_math(nodes, "SUBTRACT", (2240, -420), val1=0.5)
    links.new(wn_tooth.outputs["Value"], tooth_signed.inputs[0])
    tooth_var_s = _new_math(nodes, "MULTIPLY", (2100, -560), val1=0.85)
    links.new(g_in.outputs["刀纹写实度"], tooth_var_s.inputs[0])
    tooth_var_m = _new_math(nodes, "MULTIPLY", (2240, -560))
    links.new(tooth_signed.outputs[0], tooth_var_m.inputs[0])
    links.new(tooth_var_s.outputs[0], tooth_var_m.inputs[1])
    tooth_mult = _new_math(nodes, "ADD", (2360, -560), val1=1.0)
    links.new(tooth_var_m.outputs[0], tooth_mult.inputs[0])

    # Cycloidal arc cusp height profile: |2*fract(cyc_phase) - 1|^1.65 - 0.5
    cyc_exp = _new_math(nodes, "ADD", (1820, -100), val0=1.65, val1=0.0)
    h_cyc_p, _, _ = _scallop_profile(nodes, links, cyc_phase.outputs[0], cyc_exp.outputs[0], 1960, -160)
    h_cyc_c = _new_math(nodes, "SUBTRACT", (2640, -160), val1=0.5)
    links.new(h_cyc_p, h_cyc_c.inputs[0])
    h_cyc_t = _new_math(nodes, "MULTIPLY", (2780, -240))
    links.new(h_cyc_c.outputs[0], h_cyc_t.inputs[0])
    links.new(tooth_mult.outputs[0], h_cyc_t.inputs[1])

    # Smooth zero-spike lane-edge taper: full 1.0 across 84% of pass width, gliding smoothly to 0.0 at ridge (t=0.99)
    # Prevents any ShaderNodeBump finite-difference spike across pass_id transitions while crisply framing each lane!
    mr_lane_edge = _new_smoothstep(nodes, (760, 40), 0.84, 0.99, 0.0, 1.0)
    links.new(t_a, mr_lane_edge.inputs["Value"])
    lane_taper = _new_math(nodes, "SUBTRACT", (980, 40), val0=1.0)
    links.new(mr_lane_edge.outputs["Result"], lane_taper.inputs[1])

    # Clean visibility mask for cycloidal feed arcs across ALL Branch-A modes:
    # Mode 0 (Contour): arc_clean_out (0 at medial axes & 1px wrap seam)
    # Mode 1 (Parallel): 1.0 (completely clean everywhere)
    # Mode 2 (Spiral): mr_spiral_ctr (seamless unwrapped spiral arcs, faded cleanly only at r -> 0!)
    arc_vis_01 = _link_mix_float(nodes, links, is_ge1.outputs[0], arc_clean_out, one_const.outputs[0], (1040, 180))
    arc_vis_mask = _link_mix_float(nodes, links, is_ge2.outputs[0], arc_vis_01, mr_spiral_ctr.outputs["Result"], (1200, 180))

    arc_vis_taper = _new_math(nodes, "MULTIPLY", (1340, 120))
    links.new(arc_vis_mask, arc_vis_taper.inputs[0])
    links.new(lane_taper.outputs[0], arc_vis_taper.inputs[1])

    # Amplitude of cycloidal micro-milling arcs driven by `底刃进给弧纹` (and subtly enhanced by `刀纹写实度`)
    real_arc_boost = _new_math(nodes, "MULTIPLY", (1200, -40), val1=0.25)
    links.new(g_in.outputs["刀纹写实度"], real_arc_boost.inputs[0])
    arc_eff_str = _new_math(nodes, "ADD", (1340, -40))
    links.new(g_in.outputs["底刃进给弧纹"], arc_eff_str.inputs[0])
    links.new(real_arc_boost.outputs[0], arc_eff_str.inputs[1])
    arc_amp_raw = _new_math(nodes, "MULTIPLY", (1480, 40), val1=0.20)
    links.new(arc_eff_str.outputs[0], arc_amp_raw.inputs[0])
    arc_amp = _new_math(nodes, "MULTIPLY", (1620, 80))
    links.new(arc_amp_raw.outputs[0], arc_amp.inputs[0])
    links.new(arc_vis_taper.outputs[0], arc_amp.inputs[1])

    h_cyc_final = _new_math(nodes, "MULTIPLY", (2920, -140))
    links.new(h_cyc_t.outputs[0], h_cyc_final.inputs[0])
    links.new(arc_amp.outputs[0], h_cyc_final.inputs[1])

    # Optional INDEPENDENT medial-axis toolpath junction mark (`交汇接刀痕`, default 0.00!)
    # Only active in Mode 0 (沿边轮廓) strictly along converging medial axes (`medial_mask_out`)
    jm_mode = _new_math(nodes, "MULTIPLY", (-960, 1240))
    links.new(medial_mask_out, jm_mode.inputs[0])
    links.new(is_contour.outputs[0], jm_mode.inputs[1])
    jm_str = _new_math(nodes, "MULTIPLY", (-800, 1240))
    links.new(jm_mode.outputs[0], jm_str.inputs[0])
    links.new(g_in.outputs["交汇接刀痕"], jm_str.inputs[1])

    # Crisp medium-scale chatter + dwell micro-ridge strictly inside the converging medial-axis zone
    noise_jm = nodes.new("ShaderNodeTexNoise")
    noise_jm.noise_dimensions = "2D"
    noise_jm.inputs["Scale"].default_value = 4.5
    noise_jm.inputs["Detail"].default_value = 5.0
    noise_jm.inputs["Roughness"].default_value = 0.65
    noise_jm.location = (-960, 1440)
    links.new(g_in.outputs["局部平面坐标"], noise_jm.inputs["Vector"])
    jm_n_signed = _new_math(nodes, "SUBTRACT", (-760, 1440), val1=0.5)
    links.new(noise_jm.outputs["Fac"], jm_n_signed.inputs[0])
    jm_chat = _new_math(nodes, "MULTIPLY", (-580, 1440), val1=1.35)
    links.new(jm_n_signed.outputs[0], jm_chat.inputs[0])
    jm_profile = _new_math(nodes, "ADD", (-420, 1380), val1=0.22)
    links.new(jm_chat.outputs[0], jm_profile.inputs[0])
    jm_h = _new_math(nodes, "MULTIPLY", (-240, 1280))
    links.new(jm_str.outputs[0], jm_h.inputs[0])
    links.new(jm_profile.outputs[0], jm_h.inputs[1])

    # Add crisp outer-overwrites-core lip strictly in Contour Inside-Out mode
    lip_contour = _new_math(nodes, "MULTIPLY", (900, 420))
    links.new(seam_lip_h.outputs[0], lip_contour.inputs[0])
    links.new(is_contour.outputs[0], lip_contour.inputs[1])

    h_a1 = _new_math(nodes, "ADD", (1020, 300))
    links.new(h_sc_a, h_a1.inputs[0])
    links.new(h_cyc_final.outputs[0], h_a1.inputs[1])
    h_a2 = _new_math(nodes, "ADD", (1120, 300))
    links.new(h_a1.outputs[0], h_a2.inputs[0])
    links.new(jm_h.outputs[0], h_a2.inputs[1])
    h_branch_a = _new_math(nodes, "ADD", (1220, 300))
    links.new(h_a2.outputs[0], h_branch_a.inputs[0])
    links.new(lip_contour.outputs[0], h_branch_a.inputs[1])

    # ---- Branch B: Modes 3 (面铣飞刀 Face Mill) & 4 (摆线开粗 Trochoidal) ----
    safe_diam = _new_math(nodes, "MAXIMUM", (-1760, -1340), val1=0.5)
    links.new(g_in.outputs["刀具直径 (毫米)"], safe_diam.inputs[0])

    lw_fm = _new_math(nodes, "MULTIPLY", (-1580, -1260), val1=0.72)
    links.new(safe_diam.outputs[0], lw_fm.inputs[0])
    lw_tr_d = _new_math(nodes, "MULTIPLY", (-1580, -1400), val1=0.65)
    links.new(safe_diam.outputs[0], lw_tr_d.inputs[0])
    lw_tr_s = _new_math(nodes, "MULTIPLY", (-1580, -1520), val1=2.5)
    links.new(safe_step.outputs[0], lw_tr_s.inputs[0])
    lw_tr = _new_math(nodes, "MAXIMUM", (-1400, -1440))
    links.new(lw_tr_d.outputs[0], lw_tr.inputs[0])
    links.new(lw_tr_s.outputs[0], lw_tr.inputs[1])

    lane_w_raw = _link_mix_float(nodes, links, is_ge4.outputs[0], lw_fm.outputs[0], lw_tr.outputs[0], (-1200, -1340))
    lane_w = _new_math(nodes, "MAXIMUM", (-1020, -1340), val1=0.5)
    links.new(lane_w_raw, lane_w.inputs[0])

    r_half = _new_math(nodes, "MULTIPLY", (-1200, -1520), val1=0.5)
    links.new(safe_diam.outputs[0], r_half.inputs[0])
    r_min = _new_math(nodes, "MULTIPLY", (-1020, -1520), val1=0.54)
    links.new(lane_w.outputs[0], r_min.inputs[0])
    rad_c = _new_math(nodes, "MAXIMUM", (-840, -1480))
    links.new(r_half.outputs[0], rad_c.inputs[0])
    links.new(r_min.outputs[0], rad_c.inputs[1])

    lane_u = _new_math(nodes, "DIVIDE", (-840, -1240))
    links.new(s_lin.outputs[0], lane_u.inputs[0])
    links.new(lane_w.outputs[0], lane_u.inputs[1])

    pass_id_b = _new_math(nodes, "FLOOR", (-660, -1140))
    links.new(lane_u.outputs[0], pass_id_b.inputs[0])
    lane_frac = _new_math(nodes, "FRACT", (-660, -1280))
    links.new(lane_u.outputs[0], lane_frac.inputs[0])

    lf_c = _new_math(nodes, "SUBTRACT", (-500, -1280), val1=0.5)
    links.new(lane_frac.outputs[0], lf_c.inputs[0])
    s_loc = _new_math(nodes, "MULTIPLY", (-340, -1280))
    links.new(lf_c.outputs[0], s_loc.inputs[0])
    links.new(lane_w.outputs[0], s_loc.inputs[1])

    rc2 = _new_math(nodes, "MULTIPLY", (-500, -1480))
    links.new(rad_c.outputs[0], rc2.inputs[0])
    links.new(rad_c.outputs[0], rc2.inputs[1])
    sl2 = _new_math(nodes, "MULTIPLY", (-180, -1380))
    links.new(s_loc.outputs[0], sl2.inputs[0])
    links.new(s_loc.outputs[0], sl2.inputs[1])
    sag_in = _new_math(nodes, "SUBTRACT", (-20, -1440))
    links.new(rc2.outputs[0], sag_in.inputs[0])
    links.new(sl2.outputs[0], sag_in.inputs[1])
    sag_safe = _new_math(nodes, "MAXIMUM", (120, -1440), val1=1e-4)
    links.new(sag_in.outputs[0], sag_safe.inputs[0])
    arc_sag = _new_math(nodes, "SQRT", (260, -1440))
    links.new(sag_safe.outputs[0], arc_sag.inputs[0])

    a_lead = _new_math(nodes, "SUBTRACT", (420, -1240))
    links.new(a_lin.outputs[0], a_lead.inputs[0])
    links.new(arc_sag.outputs[0], a_lead.inputs[1])
    a_trail = _new_math(nodes, "ADD", (420, -1420))
    links.new(a_lin.outputs[0], a_trail.inputs[0])
    links.new(arc_sag.outputs[0], a_trail.inputs[1])

    safe_feed_pitch = _new_math(nodes, "MAXIMUM", (220, -1640), val1=0.04)
    links.new(g_in.outputs["每转进给 (毫米)"], safe_feed_pitch.inputs[0])
    arc_pitch = _link_mix_float(nodes, links, is_ge4.outputs[0], safe_feed_pitch.outputs[0], safe_step.outputs[0], (420, -1620))

    ph_lead = _new_math(nodes, "DIVIDE", (600, -1240))
    links.new(a_lead.outputs[0], ph_lead.inputs[0])
    links.new(arc_pitch, ph_lead.inputs[1])
    ph_trail = _new_math(nodes, "DIVIDE", (600, -1460))
    links.new(a_trail.outputs[0], ph_trail.inputs[0])
    links.new(arc_pitch, ph_trail.inputs[1])

    h_lead, t_lead, p_lead = _scallop_profile(nodes, links, ph_lead.outputs[0], blunt_safe.outputs[0], 760, -1240)
    h_trail, _, _ = _scallop_profile(nodes, links, ph_trail.outputs[0], blunt_safe.outputs[0], 760, -1480)

    # =========================================================================
    # ORTHOGONAL MICRO CYCLOIDAL FEED ARCS FOR TROCHOIDAL (Mode 4) & FACE MILL (Mode 3)
    # Exact physical arc-length along circular crescent sweep:
    #   a_crescent = rad_c * arcsin(clamp(s_loc / rad_c, -0.95, 0.95))
    # (Exact 1.0 mm/mm speed along crescent AND zero shear across arc_pitch!)
    # =========================================================================
    sb_raw = _new_math(nodes, "DIVIDE", (600, -1680))
    links.new(s_loc.outputs[0], sb_raw.inputs[0])
    links.new(rad_c.outputs[0], sb_raw.inputs[1])
    sb_hi = _new_math(nodes, "MINIMUM", (740, -1680), val1=0.95)
    links.new(sb_raw.outputs[0], sb_hi.inputs[0])
    sb_cl = _new_math(nodes, "MAXIMUM", (880, -1680), val1=-0.95)
    links.new(sb_hi.outputs[0], sb_cl.inputs[0])
    beta_b = _new_math(nodes, "ARCSINE", (1020, -1680))
    links.new(sb_cl.outputs[0], beta_b.inputs[0])
    a_crescent = _new_math(nodes, "MULTIPLY", (1160, -1680))
    links.new(rad_c.outputs[0], a_crescent.inputs[0])
    links.new(beta_b.outputs[0], a_crescent.inputs[1])

    p_b_c = _new_math(nodes, "SUBTRACT", (960, -1820), val1=0.5)
    links.new(p_lead, p_b_c.inputs[0])
    s_loc_b = _new_math(nodes, "MULTIPLY", (1100, -1820))
    links.new(p_b_c.outputs[0], s_loc_b.inputs[0])
    links.new(arc_pitch, s_loc_b.inputs[1])

    r_sub_b0 = _new_math(nodes, "MULTIPLY", (960, -1960), val1=0.85)
    links.new(arc_pitch, r_sub_b0.inputs[0])
    r_sub_b = _new_math(nodes, "MAXIMUM", (1100, -1960), val1=0.01)
    links.new(r_sub_b0.outputs[0], r_sub_b.inputs[0])

    qb_raw = _new_math(nodes, "DIVIDE", (1240, -1880))
    links.new(s_loc_b.outputs[0], qb_raw.inputs[0])
    links.new(r_sub_b.outputs[0], qb_raw.inputs[1])
    qb_hi = _new_math(nodes, "MINIMUM", (1380, -1880), val1=0.95)
    links.new(qb_raw.outputs[0], qb_hi.inputs[0])
    qb_cl = _new_math(nodes, "MAXIMUM", (1520, -1880), val1=-0.95)
    links.new(qb_hi.outputs[0], qb_cl.inputs[0])

    qb_sq = _new_math(nodes, "MULTIPLY", (1660, -1820))
    links.new(qb_cl.outputs[0], qb_sq.inputs[0])
    links.new(qb_cl.outputs[0], qb_sq.inputs[1])
    qb_1m = _new_math(nodes, "SUBTRACT", (1800, -1820), val0=1.0)
    links.new(qb_sq.outputs[0], qb_1m.inputs[1])
    qb_1ms = _new_math(nodes, "MAXIMUM", (1920, -1820), val1=0.01)
    links.new(qb_1m.outputs[0], qb_1ms.inputs[0])
    qb_sqrt = _new_math(nodes, "SQRT", (2040, -1820))
    links.new(qb_1ms.outputs[0], qb_sqrt.inputs[0])
    tb_circ = _new_math(nodes, "MULTIPLY", (2180, -1820))
    links.new(r_sub_b.outputs[0], tb_circ.inputs[0])
    links.new(qb_sqrt.outputs[0], tb_circ.inputs[1])

    qb_ang = _new_math(nodes, "ARCSINE", (1660, -1960))
    links.new(qb_cl.outputs[0], qb_ang.inputs[0])
    tb_skew = _new_math(nodes, "MULTIPLY", (1840, -1960))
    links.new(cyc_k.outputs[0], tb_skew.inputs[0])
    links.new(qb_ang.outputs[0], tb_skew.inputs[1])

    delta_ab = _new_math(nodes, "ADD", (2320, -1880))
    links.new(tb_circ.outputs[0], delta_ab.inputs[0])
    links.new(tb_skew.outputs[0], delta_ab.inputs[1])

    a_cyc_b = _new_math(nodes, "SUBTRACT", (2460, -1760))
    links.new(a_crescent.outputs[0], a_cyc_b.inputs[0])
    links.new(delta_ab.outputs[0], a_cyc_b.inputs[1])

    cyc_phase_b = _new_math(nodes, "DIVIDE", (2600, -1760))
    links.new(a_cyc_b.outputs[0], cyc_phase_b.inputs[0])
    links.new(fz_safe.outputs[0], cyc_phase_b.inputs[1])

    h_cyc_bp, _, _ = _scallop_profile(nodes, links, cyc_phase_b.outputs[0], cyc_exp.outputs[0], 2740, -1760)
    h_cyc_bc = _new_math(nodes, "SUBTRACT", (3420, -1760), val1=0.5)
    links.new(h_cyc_bp, h_cyc_bc.inputs[0])

    # Zero-spike taper on BOTH crescent cusp ridge AND outer trochoidal lane seam
    mr_lead_edge = _new_smoothstep(nodes, (2460, -1580), 0.84, 0.99, 0.0, 1.0)
    links.new(t_lead, mr_lead_edge.inputs["Value"])
    taper_lead = _new_math(nodes, "SUBTRACT", (2660, -1580), val0=1.0)
    links.new(mr_lead_edge.outputs["Result"], taper_lead.inputs[1])

    lf_2 = _new_math(nodes, "MULTIPLY", (-340, -1100), val1=2.0)
    links.new(lane_frac.outputs[0], lf_2.inputs[0])
    lf_2m1 = _new_math(nodes, "SUBTRACT", (-180, -1100), val1=1.0)
    links.new(lf_2.outputs[0], lf_2m1.inputs[0])
    lf_abs = _new_math(nodes, "ABSOLUTE", (-20, -1100))
    links.new(lf_2m1.outputs[0], lf_abs.inputs[0])
    lf_safe = _new_math(nodes, "MAXIMUM", (120, -1100), val1=1e-5)
    links.new(lf_abs.outputs[0], lf_safe.inputs[0])
    lane_seam = _new_math(nodes, "POWER", (260, -1100), val1=6.0)
    links.new(lf_safe.outputs[0], lane_seam.inputs[0])
    lane_seam_fm = _new_math(nodes, "MULTIPLY", (420, -1060), val1=0.09)
    links.new(lane_seam.outputs[0], lane_seam_fm.inputs[0])
    lane_seam_tr = _new_math(nodes, "MULTIPLY", (420, -1160), val1=0.22)
    links.new(lane_seam.outputs[0], lane_seam_tr.inputs[0])

    tr_w = _new_math(nodes, "MULTIPLY", (1240, -1620), val1=0.55)
    links.new(g_in.outputs["后刀面交叉"], tr_w.inputs[0])
    h_tr_s = _new_math(nodes, "MULTIPLY", (1420, -1480))
    links.new(h_trail, h_tr_s.inputs[0])
    links.new(tr_w.outputs[0], h_tr_s.inputs[1])
    h_ld_s = _new_math(nodes, "MULTIPLY", (1420, -1240), val1=0.65)
    links.new(h_lead, h_ld_s.inputs[0])
    h_fm_sum = _new_math(nodes, "ADD", (1580, -1340))
    links.new(h_ld_s.outputs[0], h_fm_sum.inputs[0])
    links.new(h_tr_s.outputs[0], h_fm_sum.inputs[1])
    h_fm = _new_math(nodes, "ADD", (1720, -1340))
    links.new(h_fm_sum.outputs[0], h_fm.inputs[0])
    links.new(lane_seam_fm.outputs[0], h_fm.inputs[1])

    h_tr_main = _new_math(nodes, "MULTIPLY", (1420, -1100), val1=0.90)
    links.new(h_lead, h_tr_main.inputs[0])
    h_troch = _new_math(nodes, "ADD", (1580, -1100))
    links.new(h_tr_main.outputs[0], h_troch.inputs[0])
    links.new(lane_seam_tr.outputs[0], h_troch.inputs[1])

    h_branch_b_base = _link_mix_float(nodes, links, is_ge4.outputs[0], h_fm.outputs[0], h_troch.outputs[0], (1860, -1200))

    # Taper at outer lane seam so feed arcs never spike across trochoidal/face-mill lane edges
    mr_lane_b_edge = _new_smoothstep(nodes, (2460, -1420), 0.88, 0.99, 0.0, 1.0)
    links.new(lf_safe.outputs[0], mr_lane_b_edge.inputs["Value"])
    taper_lane_b = _new_math(nodes, "SUBTRACT", (2660, -1420), val0=1.0)
    links.new(mr_lane_b_edge.outputs["Result"], taper_lane_b.inputs[1])
    taper_b_all = _new_math(nodes, "MULTIPLY", (2840, -1500))
    links.new(taper_lead.outputs[0], taper_b_all.inputs[0])
    links.new(taper_lane_b.outputs[0], taper_b_all.inputs[1])

    # Face Mill gets 0.65x subtle per-insert micro-arcs; Trochoidal gets full 1.0x orthogonal endmill feed arcs!
    fm_gain = _new_math(nodes, "ADD", (2660, -1260), val0=0.65, val1=0.0)
    mode_b_gain = _link_mix_float(nodes, links, is_ge4.outputs[0], fm_gain.outputs[0], one_const.outputs[0], (2840, -1300))
    amp_b1 = _new_math(nodes, "MULTIPLY", (3020, -1400))
    links.new(arc_amp_raw.outputs[0], amp_b1.inputs[0])
    links.new(taper_b_all.outputs[0], amp_b1.inputs[1])
    amp_b2 = _new_math(nodes, "MULTIPLY", (3200, -1460))
    links.new(amp_b1.outputs[0], amp_b2.inputs[0])
    links.new(mode_b_gain, amp_b2.inputs[1])

    h_cyc_b_final = _new_math(nodes, "MULTIPLY", (3560, -1620))
    links.new(h_cyc_bc.outputs[0], h_cyc_b_final.inputs[0])
    links.new(amp_b2.outputs[0], h_cyc_b_final.inputs[1])

    h_branch_b = _new_math(nodes, "ADD", (2020, -1200))
    links.new(h_branch_b_base, h_branch_b.inputs[0])
    links.new(h_cyc_b_final.outputs[0], h_branch_b.inputs[1])

    # Arc 2D tangent for Modes 3 & 4
    ts_b = _new_math(nodes, "DIVIDE", (420, -1820))
    links.new(arc_sag.outputs[0], ts_b.inputs[0])
    links.new(rad_c.outputs[0], ts_b.inputs[1])
    neg_sl = _new_math(nodes, "MULTIPLY", (260, -1960), val1=-1.0)
    links.new(s_loc.outputs[0], neg_sl.inputs[0])
    ta_b = _new_math(nodes, "DIVIDE", (420, -1960))
    links.new(neg_sl.outputs[0], ta_b.inputs[0])
    links.new(rad_c.outputs[0], ta_b.inputs[1])

    b1 = _new_math(nodes, "MULTIPLY", (600, -1800))
    links.new(ts_b.outputs[0], b1.inputs[0])
    links.new(cos_t.outputs[0], b1.inputs[1])
    b2 = _new_math(nodes, "MULTIPLY", (600, -1920))
    links.new(ta_b.outputs[0], b2.inputs[0])
    links.new(sin_t.outputs[0], b2.inputs[1])
    tu_b = _new_math(nodes, "SUBTRACT", (760, -1840))
    links.new(b1.outputs[0], tu_b.inputs[0])
    links.new(b2.outputs[0], tu_b.inputs[1])

    b3 = _new_math(nodes, "MULTIPLY", (600, -2060))
    links.new(ts_b.outputs[0], b3.inputs[0])
    links.new(sin_t.outputs[0], b3.inputs[1])
    b4 = _new_math(nodes, "MULTIPLY", (600, -2180))
    links.new(ta_b.outputs[0], b4.inputs[0])
    links.new(cos_t.outputs[0], b4.inputs[1])
    tv_b = _new_math(nodes, "ADD", (760, -2100))
    links.new(b3.outputs[0], tv_b.inputs[0])
    links.new(b4.outputs[0], tv_b.inputs[1])

    # ---- Select Height, Pass ID, and 2D Tangent across all 5 modes ----
    h_mode = _link_mix_float(nodes, links, is_ge3.outputs[0], h_branch_a.outputs[0], h_branch_b.outputs[0], (1360, 240))
    pass_id = _link_mix_float(nodes, links, is_ge3.outputs[0], pass_id_a.outputs[0], pass_id_b.outputs[0], (1360, 40))

    tu_01 = _link_mix_float(nodes, links, is_ge1.outputs[0], tu_0.outputs[0], tu_1.outputs[0], (-520, 960))
    tu_012 = _link_mix_float(nodes, links, is_ge2.outputs[0], tu_01, tu_2.outputs[0], (-340, 960))
    tu_all = _link_mix_float(nodes, links, is_ge3.outputs[0], tu_012, tu_b.outputs[0], (-140, 960))

    tv_01 = _link_mix_float(nodes, links, is_ge1.outputs[0], tv_0, tv_1, (-520, 760))
    tv_012 = _link_mix_float(nodes, links, is_ge2.outputs[0], tv_01, tv_2.outputs[0], (-340, 760))
    tv_all = _link_mix_float(nodes, links, is_ge3.outputs[0], tv_012, tv_b.outputs[0], (-140, 760))

    # Convert 2D local tangent (tu, tv) -> 3D World Tangent T_3D = normalize(tu*U_3D + tv*(N x U_3D))
    u_len = _new_vec_math(nodes, "LENGTH", (140, 1460))
    links.new(g_in.outputs["平面U切线"], u_len.inputs[0])
    u_ok = _new_math(nodes, "GREATER_THAN", (320, 1460), val1=0.001)
    links.new(u_len.outputs["Value"], u_ok.inputs[0])

    u_safe_mix = _new_mix(nodes, "VECTOR", (480, 1420))
    fu, au, bu, u_safe = _mix_sockets(u_safe_mix)
    au.default_value = (1.0, 0.0, 0.0)
    links.new(u_ok.outputs[0], fu)
    links.new(g_in.outputs["平面U切线"], bu)
    u3d = _new_vec_math(nodes, "NORMALIZE", (660, 1420))
    links.new(u_safe, u3d.inputs[0])

    v_cross = _new_vec_math(nodes, "CROSS_PRODUCT", (840, 1260))
    links.new(g_in.outputs["基础法线"], v_cross.inputs[0])
    links.new(u3d.outputs["Vector"], v_cross.inputs[1])
    v_len = _new_vec_math(nodes, "LENGTH", (1020, 1140))
    links.new(v_cross.outputs["Vector"], v_len.inputs[0])
    v_ok = _new_math(nodes, "GREATER_THAN", (1180, 1140), val1=0.001)
    links.new(v_len.outputs["Value"], v_ok.inputs[0])
    v_safe_mix = _new_mix(nodes, "VECTOR", (1340, 1220))
    fv, av, bv, v_safe = _mix_sockets(v_safe_mix)
    av.default_value = (0.0, 1.0, 0.0)
    links.new(v_ok.outputs[0], fv)
    links.new(v_cross.outputs["Vector"], bv)
    v3d = _new_vec_math(nodes, "NORMALIZE", (1500, 1220))
    links.new(v_safe, v3d.inputs[0])

    tu_u = _new_vec_math(nodes, "SCALE", (1660, 1380))
    links.new(u3d.outputs["Vector"], tu_u.inputs[0])
    links.new(tu_all, tu_u.inputs["Scale"])

    tv_v = _new_vec_math(nodes, "SCALE", (1660, 1200))
    links.new(v3d.outputs["Vector"], tv_v.inputs[0])
    links.new(tv_all, tv_v.inputs["Scale"])

    t_sum = _new_vec_math(nodes, "ADD", (1820, 1280))
    links.new(tu_u.outputs["Vector"], t_sum.inputs[0])
    links.new(tv_v.outputs["Vector"], t_sum.inputs[1])

    t_sum_len = _new_vec_math(nodes, "LENGTH", (1820, 1100))
    links.new(t_sum.outputs["Vector"], t_sum_len.inputs[0])
    t_sum_ok = _new_math(nodes, "GREATER_THAN", (1960, 1100), val1=0.001)
    links.new(t_sum_len.outputs["Value"], t_sum_ok.inputs[0])

    t_safe_mix = _new_mix(nodes, "VECTOR", (1980, 1280))
    ft, at, bt, t_safe = _mix_sockets(t_safe_mix)
    links.new(t_sum_ok.outputs[0], ft)
    links.new(u3d.outputs["Vector"], at)
    links.new(t_sum.outputs["Vector"], bt)

    t_final = _new_vec_math(nodes, "NORMALIZE", (2140, 1280))
    links.new(t_safe, t_final.inputs[0])

    # ---- Per-pass Z-depth variance + climb/conventional alternating sheen (masked off in SPIRAL mode!) ----
    wn_pass = nodes.new("ShaderNodeTexWhiteNoise")
    wn_pass.noise_dimensions = "1D"
    wn_pass.location = (1540, -180)
    links.new(pass_id, wn_pass.inputs["W"])
    pass_signed_raw = _new_math(nodes, "SUBTRACT", (1680, -180), val1=0.5)
    links.new(wn_pass.outputs["Value"], pass_signed_raw.inputs[0])
    pass_signed = _new_math(nodes, "MULTIPLY", (1800, -180))
    links.new(pass_signed_raw.outputs[0], pass_signed.inputs[0])
    links.new(not_spiral.outputs[0], pass_signed.inputs[1])

    half_pid = _new_math(nodes, "MULTIPLY", (1540, -340), val1=0.5)
    links.new(pass_id, half_pid.inputs[0])
    par_frac = _new_math(nodes, "FRACT", (1680, -340))
    links.new(half_pid.outputs[0], par_frac.inputs[0])
    par_step = _new_math(nodes, "GREATER_THAN", (1820, -340), val1=0.25)
    links.new(par_frac.outputs[0], par_step.inputs[0])
    par_2 = _new_math(nodes, "MULTIPLY", (1960, -340), val1=2.0)
    links.new(par_step.outputs[0], par_2.inputs[0])
    parity_raw = _new_math(nodes, "SUBTRACT", (2080, -340), val1=1.0)
    links.new(par_2.outputs[0], parity_raw.inputs[0])
    parity = _new_math(nodes, "MULTIPLY", (2200, -340))
    links.new(parity_raw.outputs[0], parity.inputs[0])
    links.new(not_spiral.outputs[0], parity.inputs[1])

    # Subtle per-pass depth mismatch (no blotchy Perlin noise!)
    pv_scale = _new_math(nodes, "MULTIPLY", (1680, 40), val1=0.45)
    links.new(g_in.outputs["刀纹写实度"], pv_scale.inputs[0])
    pv_val = _new_math(nodes, "MULTIPLY", (1820, 40))
    links.new(pv_scale.outputs[0], pv_val.inputs[0])
    links.new(pass_signed.outputs[0], pv_val.inputs[1])
    pv_mult = _new_math(nodes, "ADD", (1940, 40), val1=1.0)
    links.new(pv_val.outputs[0], pv_mult.inputs[0])

    h_mod = _new_math(nodes, "MULTIPLY", (2060, 240))
    links.new(h_mode, h_mod.inputs[0])
    links.new(pv_mult.outputs[0], h_mod.inputs[1])

    # Tiny fine metallic brushed micro-grain scaled conservatively by realism (no sub-pixel frosted haze)
    fine_hs = _new_math(nodes, "MULTIPLY", (1540, -860), val1=0.02)
    links.new(g_in.outputs["刀纹写实度"], fine_hs.inputs[0])
    fine_h = _new_math(nodes, "MULTIPLY", (1700, -860))
    links.new(fine_hs.outputs[0], fine_h.inputs[0])
    links.new(fine_signed.outputs[0], fine_h.inputs[1])

    h_final = _new_math(nodes, "ADD", (2180, 260))
    links.new(h_mod.outputs[0], h_final.inputs[0])
    links.new(fine_h.outputs[0], h_final.inputs[1])

    # ---- Physical Bump ----
    str_clamped = _new_math(nodes, "ADD", (1740, 560), use_clamp=True, val1=0.0)
    links.new(g_in.outputs["法线强度"], str_clamped.inputs[0])
    str_over = _new_math(nodes, "MAXIMUM", (1740, 700), val1=1.0)
    links.new(g_in.outputs["法线强度"], str_over.inputs[0])

    dist_m_base = _new_math(nodes, "MULTIPLY", (1740, 840), val1=3.5e-7)
    links.new(g_in.outputs["残留峰高 (微米)"], dist_m_base.inputs[0])
    dist_m = _new_math(nodes, "MULTIPLY", (1940, 760))
    links.new(dist_m_base.outputs[0], dist_m.inputs[0])
    links.new(str_over.outputs[0], dist_m.inputs[1])

    bump = nodes.new("ShaderNodeBump")
    bump.location = (2240, 520)
    if "Filter Width" in bump.inputs:
        bump.inputs["Filter Width"].default_value = 0.05
    links.new(str_clamped.outputs[0], bump.inputs["Strength"])
    links.new(dist_m.outputs[0], bump.inputs["Distance"])
    links.new(h_final.outputs[0], bump.inputs["Height"])
    links.new(g_in.outputs["基础法线"], bump.inputs["Normal"])

    # ---- Strictly Zero-Mean Roughness Offset (per-pass sheen + climb/conv contrast; zero DC bias!) ----
    r_pass_amp = _new_math(nodes, "MULTIPLY", (1940, -520), val1=0.085)
    links.new(g_in.outputs["刀纹写实度"], r_pass_amp.inputs[0])
    r_pass = _new_math(nodes, "MULTIPLY", (2080, -520))
    links.new(r_pass_amp.outputs[0], r_pass.inputs[0])
    links.new(pass_signed.outputs[0], r_pass.inputs[1])

    r_par_amp = _new_math(nodes, "MULTIPLY", (1940, -680), val1=0.028)
    links.new(g_in.outputs["刀纹写实度"], r_par_amp.inputs[0])
    r_par = _new_math(nodes, "MULTIPLY", (2080, -680))
    links.new(r_par_amp.outputs[0], r_par.inputs[0])
    links.new(parity.outputs[0], r_par.inputs[1])

    # Optional junction mark slight sheen contrast strictly on medial axis (0 when junction_mark == 0)
    r_jm = _new_math(nodes, "MULTIPLY", (1940, -820), val1=0.06)
    links.new(jm_str.outputs[0], r_jm.inputs[0])

    r_s1 = _new_math(nodes, "ADD", (2220, -580))
    links.new(r_pass.outputs[0], r_s1.inputs[0])
    links.new(r_par.outputs[0], r_s1.inputs[1])
    r_offset = _new_math(nodes, "ADD", (2320, -680))
    links.new(r_s1.outputs[0], r_offset.inputs[0])
    links.new(r_jm.outputs[0], r_offset.inputs[1])

    # ---- Explicit Blade-Swept vs Residual-Cusp Roughness Gain (acts on BOTH main toolpaths AND feed arcs!) ----
    # Branch A swept mask: m_main_a * (1 - f_feed_a * h_cyc_p)
    m_main_a = _new_math(nodes, "SUBTRACT", (1340, -960), use_clamp=True, val0=1.0)
    links.new(h_sc_a, m_main_a.inputs[1])
    f_feed_a = _new_math(nodes, "MULTIPLY", (1340, -1080), use_clamp=True)
    links.new(arc_eff_str.outputs[0], f_feed_a.inputs[0])
    links.new(arc_vis_taper.outputs[0], f_feed_a.inputs[1])
    fh_a = _new_math(nodes, "MULTIPLY", (1480, -1080), use_clamp=True)
    links.new(f_feed_a.outputs[0], fh_a.inputs[0])
    links.new(h_cyc_p, fh_a.inputs[1])
    mf_a = _new_math(nodes, "SUBTRACT", (1620, -1080), use_clamp=True, val0=1.0)
    links.new(fh_a.outputs[0], mf_a.inputs[1])
    m_swept_a = _new_math(nodes, "MULTIPLY", (1760, -1000), use_clamp=True)
    links.new(m_main_a.outputs[0], m_swept_a.inputs[0])
    links.new(mf_a.outputs[0], m_swept_a.inputs[1])

    # Branch B swept mask (Face Mill + Trochoidal): (1 - max(h_lead, h_trail_active)) * (1 - f_feed_b * h_cyc_bp)
    not_ge4 = _new_math(nodes, "SUBTRACT", (1340, -1220), val0=1.0)
    links.new(is_ge4.outputs[0], not_ge4.inputs[1])
    tr_act_w = _new_math(nodes, "MULTIPLY", (1480, -1220), use_clamp=True)
    links.new(g_in.outputs["后刀面交叉"], tr_act_w.inputs[0])
    links.new(not_ge4.outputs[0], tr_act_w.inputs[1])
    h_tr_rg = _new_math(nodes, "MULTIPLY", (1620, -1220))
    links.new(h_trail, h_tr_rg.inputs[0])
    links.new(tr_act_w.outputs[0], h_tr_rg.inputs[1])
    h_b_ridge = _new_math(nodes, "MAXIMUM", (1760, -1220), use_clamp=True)
    links.new(h_lead, h_b_ridge.inputs[0])
    links.new(h_tr_rg.outputs[0], h_b_ridge.inputs[1])
    m_main_b = _new_math(nodes, "SUBTRACT", (1900, -1220), use_clamp=True, val0=1.0)
    links.new(h_b_ridge.outputs[0], m_main_b.inputs[1])

    fb_1 = _new_math(nodes, "MULTIPLY", (1620, -1340), use_clamp=True)
    links.new(arc_eff_str.outputs[0], fb_1.inputs[0])
    links.new(taper_b_all.outputs[0], fb_1.inputs[1])
    f_feed_b = _new_math(nodes, "MULTIPLY", (1760, -1340), use_clamp=True)
    links.new(fb_1.outputs[0], f_feed_b.inputs[0])
    links.new(mode_b_gain, f_feed_b.inputs[1])
    fh_b = _new_math(nodes, "MULTIPLY", (1900, -1340), use_clamp=True)
    links.new(f_feed_b.outputs[0], fh_b.inputs[0])
    links.new(h_cyc_bp, fh_b.inputs[1])
    mf_b = _new_math(nodes, "SUBTRACT", (2040, -1340), use_clamp=True, val0=1.0)
    links.new(fh_b.outputs[0], mf_b.inputs[1])
    m_swept_b = _new_math(nodes, "MULTIPLY", (2180, -1260), use_clamp=True)
    links.new(m_main_b.outputs[0], m_swept_b.inputs[0])
    links.new(mf_b.outputs[0], m_swept_b.inputs[1])

    m_swept_all = _link_mix_float(nodes, links, is_ge3.outputs[0], m_swept_a.outputs[0], m_swept_b.outputs[0], (2320, -1080))
    r_gain_delta = _build_roughness_gain_delta(
        nodes, links, m_swept_all, g_in.outputs["粗糙度增益"], g_in.outputs["粗糙度增益权重"], 2480, -1080
    )

    aniso_out = _new_math(nodes, "MINIMUM", (2220, -880), use_clamp=True, val1=0.95)
    links.new(g_in.outputs["刀纹各向异性"], aniso_out.inputs[0])

    links.new(bump.outputs["Normal"], g_out.inputs["法线"])
    links.new(t_final.outputs["Vector"], g_out.inputs["切向"])
    links.new(r_offset.outputs[0], g_out.inputs["粗糙度偏移"])
    links.new(r_gain_delta, g_out.inputs["粗糙度增益偏移"])
    links.new(aniso_out.outputs[0], g_out.inputs["各向异性"])

    ng["cnc_ng_version"] = "2.5.1"
    return ng


# ---------------------------------------------------------------------------
# Node Group 2: CNC 侧壁竖纹法线 (v2.1)
# ---------------------------------------------------------------------------

def ensure_sidewall_node_group(force_rebuild=False):
    ng = bpy.data.node_groups.get(NG_SIDEWALL_NAME)
    if ng is not None and not force_rebuild:
        in_names = {
            item.name
            for item in ng.interface.items_tree
            if item.item_type == "SOCKET" and item.in_out == "INPUT"
        }
        out_names = {
            item.name
            for item in ng.interface.items_tree
            if item.item_type == "SOCKET" and item.in_out == "OUTPUT"
        }
        if (
            ng.get("cnc_ng_version") == "2.5.0"
            and "层切步距 (毫米)" in in_names
            and "刀刃螺旋角 (度)" in in_names
            and "刀轴切线" in in_names
            and "粗糙度增益" in in_names
            and "切向" in out_names
            and "粗糙度增益偏移" in out_names
        ):
            return ng

    if ng is None:
        ng = bpy.data.node_groups.new(NG_SIDEWALL_NAME, "ShaderNodeTree")
    else:
        _clear_node_group(ng)

    _add_socket(ng, "法线", "INPUT", "NodeSocketVector", hide_value=True)
    _add_socket(ng, "专用坐标", "INPUT", "NodeSocketVector", default=(0.0, 0.0, 0.0))
    _add_socket(ng, "刀轴切线", "INPUT", "NodeSocketVector", hide_value=True)
    _add_socket(ng, "宏观条带宽度 (毫米)", "INPUT", "NodeSocketFloat", default=DEFAULT_MACRO_BAND_WIDTH_MM, min_val=0.05, max_val=200.0)
    _add_socket(ng, "分面法线偏转 (度)", "INPUT", "NodeSocketFloat", default=DEFAULT_FACET_DEFLECTION_DEG, min_val=0.0, max_val=45.0)
    _add_socket(ng, "微观刃纹间距 (毫米)", "INPUT", "NodeSocketFloat", default=DEFAULT_FINE_FLUTE_SPACING_MM, min_val=0.005, max_val=20.0)
    _add_socket(ng, "微观刃纹高度 (微米)", "INPUT", "NodeSocketFloat", default=DEFAULT_FINE_FLUTE_HEIGHT_UM, min_val=0.0, max_val=500.0)
    _add_socket(ng, "竖纹强度", "INPUT", "NodeSocketFloat", default=DEFAULT_SIDEWALL_STRENGTH, min_val=0.0, max_val=10.0)
    _add_socket(ng, "竖纹反光强化", "INPUT", "NodeSocketFloat", default=DEFAULT_SIDEWALL_REFLECT_BOOST, min_val=0.0, max_val=1.0)
    _add_socket(ng, "层切步距 (毫米)", "INPUT", "NodeSocketFloat", default=DEFAULT_STEPDOWN_MM, min_val=0.05, max_val=100.0)
    _add_socket(ng, "层切痕强度", "INPUT", "NodeSocketFloat", default=DEFAULT_STEPDOWN_STRENGTH, min_val=0.0, max_val=3.0)
    _add_socket(ng, "刀刃螺旋角 (度)", "INPUT", "NodeSocketFloat", default=DEFAULT_FLUTE_HELIX_DEG, min_val=-45.0, max_val=45.0)
    _add_socket(ng, "粗糙度增益", "INPUT", "NodeSocketFloat", default=DEFAULT_ROUGHNESS_GAIN, min_val=-0.5, max_val=0.5)
    _add_socket(ng, "粗糙度增益权重", "INPUT", "NodeSocketFloat", default=DEFAULT_ROUGHNESS_GAIN_WEIGHT, min_val=0.0, max_val=1.0)

    _add_socket(ng, "法线", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "切向", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "粗糙度偏移", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "粗糙度增益偏移", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "各向异性", "OUTPUT", "NodeSocketFloat")

    nodes = ng.nodes
    links = ng.links

    g_in = nodes.new("NodeGroupInput")
    g_in.location = (-1700, 0)
    g_out = nodes.new("NodeGroupOutput")
    g_out.location = (1500, 0)

    sep_uv = nodes.new("ShaderNodeSeparateXYZ")
    sep_uv.location = (-1420, 120)
    links.new(g_in.outputs["专用坐标"], sep_uv.inputs["Vector"])

    # Layer 1: Macro Faceted Vertical Bands
    safe_bw = _new_math(nodes, "MAXIMUM", (-1200, 460), val1=0.05)
    links.new(g_in.outputs["宏观条带宽度 (毫米)"], safe_bw.inputs[0])

    band_coord = _new_math(nodes, "DIVIDE", (-1020, 460))
    links.new(sep_uv.outputs["Y"], band_coord.inputs[0])
    links.new(safe_bw.outputs[0], band_coord.inputs[1])

    band_id = _new_math(nodes, "FLOOR", (-840, 520))
    links.new(band_coord.outputs[0], band_id.inputs[0])
    band_frac = _new_math(nodes, "FRACT", (-840, 340))
    links.new(band_coord.outputs[0], band_frac.inputs[0])

    wn_band = nodes.new("ShaderNodeTexWhiteNoise")
    wn_band.noise_dimensions = "1D"
    wn_band.location = (-660, 540)
    links.new(band_id.outputs[0], wn_band.inputs["W"])

    band_r2 = _new_math(nodes, "MULTIPLY", (-480, 540), val1=2.0)
    links.new(wn_band.outputs["Value"], band_r2.inputs[0])
    band_rand = _new_math(nodes, "SUBTRACT", (-320, 540), val1=1.0)
    links.new(band_r2.outputs[0], band_rand.inputs[0])
    band_rand_w = _new_math(nodes, "MULTIPLY", (-160, 540), val1=0.80)
    links.new(band_rand.outputs[0], band_rand_w.inputs[0])

    chord_c = _new_math(nodes, "SUBTRACT", (-480, 340), val1=0.5)
    links.new(band_frac.outputs[0], chord_c.inputs[0])
    chord_w = _new_math(nodes, "MULTIPLY", (-320, 340), val1=0.55)
    links.new(chord_c.outputs[0], chord_w.inputs[0])

    tilt_sum = _new_math(nodes, "ADD", (20, 460))
    links.new(band_rand_w.outputs[0], tilt_sum.inputs[0])
    links.new(chord_w.outputs[0], tilt_sum.inputs[1])

    defl_rad = _new_math(nodes, "RADIANS", (-160, 680))
    links.new(g_in.outputs["分面法线偏转 (度)"], defl_rad.inputs[0])
    str_cap = _new_math(nodes, "MINIMUM", (-160, 800), val1=3.0)
    links.new(g_in.outputs["竖纹强度"], str_cap.inputs[0])
    angle_amp = _new_math(nodes, "MULTIPLY", (20, 720))
    links.new(defl_rad.outputs[0], angle_amp.inputs[0])
    links.new(str_cap.outputs[0], angle_amp.inputs[1])

    # Exact World-Space Tangent-Plane Projection of the 3D Spindle Axis onto Shading Normal N:
    #   T_proj = A_unit - (A_unit · N) * N,  sin_theta = ||T_proj||,  T_unit = normalize(T_proj)
    # 100% immune to MikkTSpace UV-winding flips, object rotation, and pole singularities!
    a_len = _new_vec_math(nodes, "LENGTH", (-160, 960))
    links.new(g_in.outputs["刀轴切线"], a_len.inputs[0])
    a_valid = _new_math(nodes, "GREATER_THAN", (0, 960), val1=0.001)
    links.new(a_len.outputs["Value"], a_valid.inputs[0])

    safe_a_mix = _new_mix(nodes, "VECTOR", (140, 960))
    fsa0, asa0, bsa0, safe_a_raw = _mix_sockets(safe_a_mix)
    asa0.default_value = (0.0, 0.0, 1.0)
    links.new(a_valid.outputs[0], fsa0)
    links.new(g_in.outputs["刀轴切线"], bsa0)

    a_unit = _new_vec_math(nodes, "NORMALIZE", (280, 960))
    links.new(safe_a_raw, a_unit.inputs[0])

    n_unit = _new_vec_math(nodes, "NORMALIZE", (140, 1100))
    links.new(g_in.outputs["法线"], n_unit.inputs[0])

    a_dot_n = _new_vec_math(nodes, "DOT_PRODUCT", (420, 1040))
    links.new(a_unit.outputs["Vector"], a_dot_n.inputs[0])
    links.new(n_unit.outputs["Vector"], a_dot_n.inputs[1])

    a_along_n = _new_vec_math(nodes, "SCALE", (560, 1040))
    links.new(n_unit.outputs["Vector"], a_along_n.inputs[0])
    links.new(a_dot_n.outputs["Value"], a_along_n.inputs["Scale"])

    t_proj = _new_vec_math(nodes, "SUBTRACT", (700, 960))
    links.new(a_unit.outputs["Vector"], t_proj.inputs[0])
    links.new(a_along_n.outputs["Vector"], t_proj.inputs[1])

    sin_theta = _new_vec_math(nodes, "LENGTH", (700, 800))
    links.new(t_proj.outputs["Vector"], sin_theta.inputs[0])

    t_valid = _new_math(nodes, "GREATER_THAN", (840, 800), val1=0.001)
    links.new(sin_theta.outputs["Value"], t_valid.inputs[0])

    safe_t_mix = _new_mix(nodes, "VECTOR", (860, 960))
    fsa, asa, bsa, safe_t_raw = _mix_sockets(safe_t_mix)
    asa.default_value = (0.0, 0.0, 1.0)
    links.new(t_valid.outputs[0], fsa)
    links.new(t_proj.outputs["Vector"], bsa)

    t_ortho = _new_vec_math(nodes, "NORMALIZE", (1000, 960))
    links.new(safe_t_raw, t_ortho.inputs[0])

    # Smooth pole fade (1.0 on all true sidewalls where sin_theta ~ 1.0; smoothly fades to 0 near poles!)
    mr_pole = _new_smoothstep(nodes, (840, 680), 0.15, 0.45, 0.0, 1.0)
    links.new(sin_theta.outputs["Value"], mr_pole.inputs["Value"])
    pole_fade = _new_math(nodes, "MULTIPLY", (1000, 740))
    links.new(mr_pole.outputs["Result"], pole_fade.inputs[0])
    links.new(a_valid.outputs[0], pole_fade.inputs[1])

    rot_angle = _new_math(nodes, "MULTIPLY", (220, 580))
    links.new(tilt_sum.outputs[0], rot_angle.inputs[0])
    links.new(angle_amp.outputs[0], rot_angle.inputs[1])

    rot_angle_safe = _new_math(nodes, "MULTIPLY", (400, 580))
    links.new(rot_angle.outputs[0], rot_angle_safe.inputs[0])
    links.new(pole_fade.outputs[0], rot_angle_safe.inputs[1])

    vrot = nodes.new("ShaderNodeVectorRotate")
    vrot.rotation_type = "AXIS_ANGLE"
    vrot.location = (600, 580)
    links.new(g_in.outputs["法线"], vrot.inputs["Vector"])
    links.new(t_ortho.outputs["Vector"], vrot.inputs["Axis"])
    links.new(rot_angle_safe.outputs[0], vrot.inputs["Angle"])

    n_macro = _new_vec_math(nodes, "NORMALIZE", (800, 580))
    links.new(vrot.outputs["Vector"], n_macro.inputs[0])

    # Layer 2: Micro Fine Flute Marks with optional Helix Angle
    helix_rad = _new_math(nodes, "RADIANS", (-1420, -140))
    links.new(g_in.outputs["刀刃螺旋角 (度)"], helix_rad.inputs[0])
    helix_tan = _new_math(nodes, "TANGENT", (-1260, -140))
    links.new(helix_rad.outputs[0], helix_tan.inputs[0])
    helix_shift = _new_math(nodes, "MULTIPLY", (-1100, -140))
    links.new(sep_uv.outputs["X"], helix_shift.inputs[0])
    links.new(helix_tan.outputs[0], helix_shift.inputs[1])
    v_flute_mm = _new_math(nodes, "ADD", (-940, -140))
    links.new(sep_uv.outputs["Y"], v_flute_mm.inputs[0])
    links.new(helix_shift.outputs[0], v_flute_mm.inputs[1])

    safe_fs = _new_math(nodes, "MAXIMUM", (-1100, -280), val1=0.005)
    links.new(g_in.outputs["微观刃纹间距 (毫米)"], safe_fs.inputs[0])

    flute_raw = _new_math(nodes, "DIVIDE", (-780, -140))
    links.new(v_flute_mm.outputs[0], flute_raw.inputs[0])
    links.new(safe_fs.outputs[0], flute_raw.inputs[1])

    comb_aniso = nodes.new("ShaderNodeCombineXYZ")
    comb_aniso.location = (-1040, -440)
    u_stretch = _new_math(nodes, "MULTIPLY", (-1220, -400), val1=0.12)
    links.new(sep_uv.outputs["X"], u_stretch.inputs[0])
    v_stretch = _new_math(nodes, "MULTIPLY", (-1220, -540), val1=2.2)
    links.new(v_flute_mm.outputs[0], v_stretch.inputs[0])
    links.new(u_stretch.outputs[0], comb_aniso.inputs["X"])
    links.new(v_stretch.outputs[0], comb_aniso.inputs["Y"])

    noise_brush = nodes.new("ShaderNodeTexNoise")
    noise_brush.noise_dimensions = "2D"
    noise_brush.inputs["Scale"].default_value = 1.8
    noise_brush.inputs["Detail"].default_value = 4.0
    noise_brush.inputs["Roughness"].default_value = 0.6
    noise_brush.location = (-840, -440)
    links.new(comb_aniso.outputs["Vector"], noise_brush.inputs["Vector"])

    brush_signed = _new_math(nodes, "SUBTRACT", (-640, -440), val1=0.5)
    links.new(noise_brush.outputs["Fac"], brush_signed.inputs[0])

    flute_wob = _new_math(nodes, "MULTIPLY", (-640, -280), val1=0.04)
    links.new(brush_signed.outputs[0], flute_wob.inputs[0])
    flute_u = _new_math(nodes, "ADD", (-480, -140))
    links.new(flute_raw.outputs[0], flute_u.inputs[0])
    links.new(flute_wob.outputs[0], flute_u.inputs[1])

    flute_id = _new_math(nodes, "FLOOR", (-320, -280))
    links.new(flute_u.outputs[0], flute_id.inputs[0])
    wn_flute = nodes.new("ShaderNodeTexWhiteNoise")
    wn_flute.noise_dimensions = "1D"
    wn_flute.location = (-160, -280)
    links.new(flute_id.outputs[0], wn_flute.inputs["W"])
    tooth_scale = _new_math(nodes, "MULTIPLY", (20, -280), val1=0.52)
    links.new(wn_flute.outputs["Value"], tooth_scale.inputs[0])
    tooth_var = _new_math(nodes, "ADD", (180, -280), val1=0.74)
    links.new(tooth_scale.outputs[0], tooth_var.inputs[0])

    blunt_flute = _new_math(nodes, "ADD", (180, -60), val0=1.8, val1=0.0)
    h_flute_base, _, _ = _scallop_profile(nodes, links, flute_u.outputs[0], blunt_flute.outputs[0], -320, -80)

    h_flute_mod = _new_math(nodes, "MULTIPLY", (540, -140))
    links.new(h_flute_base, h_flute_mod.inputs[0])
    links.new(tooth_var.outputs[0], h_flute_mod.inputs[1])

    brush_h = _new_math(nodes, "MULTIPLY", (400, -400), val1=0.14)
    links.new(brush_signed.outputs[0], brush_h.inputs[0])
    h_flute_total = _new_math(nodes, "ADD", (700, -200))
    links.new(h_flute_mod.outputs[0], h_flute_total.inputs[0])
    links.new(brush_h.outputs[0], h_flute_total.inputs[1])

    # Layer 3: Axial Z-Level Step-Down Witness Lines
    safe_sd = _new_math(nodes, "MAXIMUM", (-1100, -1060), val1=0.05)
    links.new(g_in.outputs["层切步距 (毫米)"], safe_sd.inputs[0])

    z_coord = _new_math(nodes, "DIVIDE", (-900, -1060))
    links.new(sep_uv.outputs["X"], z_coord.inputs[0])
    links.new(safe_sd.outputs[0], z_coord.inputs[1])

    z_id = _new_math(nodes, "FLOOR", (-700, -1180))
    links.new(z_coord.outputs[0], z_id.inputs[0])
    z_id_off = _new_math(nodes, "ADD", (-540, -1180), val1=211.7)
    links.new(z_id.outputs[0], z_id_off.inputs[0])
    wn_z = nodes.new("ShaderNodeTexWhiteNoise")
    wn_z.noise_dimensions = "1D"
    wn_z.location = (-380, -1180)
    links.new(z_id_off.outputs[0], wn_z.inputs["W"])
    z_rand = _new_math(nodes, "SUBTRACT", (-200, -1180), val1=0.5)
    links.new(wn_z.outputs["Value"], z_rand.inputs[0])

    z_exp = _new_math(nodes, "ADD", (-540, -960), val0=3.2, val1=0.0)
    h_z_cusp, _, _ = _scallop_profile(nodes, links, z_coord.outputs[0], z_exp.outputs[0], -700, -980)

    z_cusp_w = _new_math(nodes, "MULTIPLY", (160, -980), val1=0.72)
    links.new(h_z_cusp, z_cusp_w.inputs[0])
    z_tier_w = _new_math(nodes, "MULTIPLY", (160, -1160), val1=0.35)
    links.new(z_rand.outputs[0], z_tier_w.inputs[0])
    h_z_raw = _new_math(nodes, "ADD", (340, -1060))
    links.new(z_cusp_w.outputs[0], h_z_raw.inputs[0])
    links.new(z_tier_w.outputs[0], h_z_raw.inputs[1])

    sw_str_clamp_raw = _new_math(nodes, "ADD", (700, 220), use_clamp=True, val1=0.0)
    links.new(g_in.outputs["竖纹强度"], sw_str_clamp_raw.inputs[0])
    sw_str_clamp = _new_math(nodes, "MULTIPLY", (860, 260))
    links.new(sw_str_clamp_raw.outputs[0], sw_str_clamp.inputs[0])
    links.new(pole_fade.outputs[0], sw_str_clamp.inputs[1])
    sw_str_over = _new_math(nodes, "MAXIMUM", (700, 340), val1=1.0)
    links.new(g_in.outputs["竖纹强度"], sw_str_over.inputs[0])

    fh_m_base = _new_math(nodes, "MULTIPLY", (700, 80), val1=1e-6)
    links.new(g_in.outputs["微观刃纹高度 (微米)"], fh_m_base.inputs[0])
    fh_m = _new_math(nodes, "MULTIPLY", (860, 140))
    links.new(fh_m_base.outputs[0], fh_m.inputs[0])
    links.new(sw_str_over.outputs[0], fh_m.inputs[1])

    bump_flute = nodes.new("ShaderNodeBump")
    bump_flute.location = (1040, 360)
    if "Filter Width" in bump_flute.inputs:
        bump_flute.inputs["Filter Width"].default_value = 0.05
    links.new(sw_str_clamp.outputs[0], bump_flute.inputs["Strength"])
    links.new(fh_m.outputs[0], bump_flute.inputs["Distance"])
    links.new(h_flute_total.outputs[0], bump_flute.inputs["Height"])
    links.new(n_macro.outputs["Vector"], bump_flute.inputs["Normal"])

    sd_str_clamp_raw = _new_math(nodes, "ADD", (860, -1040), use_clamp=True, val1=0.0)
    links.new(g_in.outputs["层切痕强度"], sd_str_clamp_raw.inputs[0])
    sd_str_clamp = _new_math(nodes, "MULTIPLY", (1040, -1000))
    links.new(sd_str_clamp_raw.outputs[0], sd_str_clamp.inputs[0])
    links.new(pole_fade.outputs[0], sd_str_clamp.inputs[1])
    sd_str_over = _new_math(nodes, "MAXIMUM", (860, -1180), val1=1.0)
    links.new(g_in.outputs["层切痕强度"], sd_str_over.inputs[0])
    sd_dist = _new_math(nodes, "MULTIPLY", (1040, -1120), val1=8e-6)
    links.new(sd_str_over.outputs[0], sd_dist.inputs[0])

    bump_sd = nodes.new("ShaderNodeBump")
    bump_sd.location = (1260, 260)
    if "Filter Width" in bump_sd.inputs:
        bump_sd.inputs["Filter Width"].default_value = 0.08
    links.new(sd_str_clamp.outputs[0], bump_sd.inputs["Strength"])
    links.new(sd_dist.outputs[0], bump_sd.inputs["Distance"])
    links.new(h_z_raw.outputs[0], bump_sd.inputs["Height"])
    links.new(bump_flute.outputs["Normal"], bump_sd.inputs["Normal"])

    # Layer 4: Strictly Zero-Mean Roughness Offset & Anisotropic Reflection Boost
    band_id_r = _new_math(nodes, "ADD", (-580, -680), val1=91.3)
    links.new(band_id.outputs[0], band_id_r.inputs[0])
    wn_band_r = nodes.new("ShaderNodeTexWhiteNoise")
    wn_band_r.noise_dimensions = "1D"
    wn_band_r.location = (-400, -680)
    links.new(band_id_r.outputs[0], wn_band_r.inputs["W"])
    band_r_signed = _new_math(nodes, "SUBTRACT", (-220, -680), val1=0.5)
    links.new(wn_band_r.outputs["Value"], band_r_signed.inputs[0])

    ref_weight = _new_math(nodes, "ADD", (-220, -820), val1=0.10)
    links.new(g_in.outputs["竖纹反光强化"], ref_weight.inputs[0])
    band_r_amp = _new_math(nodes, "MULTIPLY", (-40, -760), val1=0.065)
    links.new(ref_weight.outputs[0], band_r_amp.inputs[0])
    band_r_delta = _new_math(nodes, "MULTIPLY", (160, -700))
    links.new(band_r_amp.outputs[0], band_r_delta.inputs[0])
    links.new(band_r_signed.outputs[0], band_r_delta.inputs[1])

    # Exact zero-mean center of |2p - 1|^1.8 is 1 / (1 + 1.8) = 0.35714 (eliminates negative DC bias!)
    flute_c = _new_math(nodes, "SUBTRACT", (600, -560), val1=1.0 / 2.8)
    links.new(h_flute_base, flute_c.inputs[0])
    flute_r_amp = _new_math(nodes, "MULTIPLY", (600, -700), val1=0.03)
    links.new(ref_weight.outputs[0], flute_r_amp.inputs[0])
    flute_r_delta = _new_math(nodes, "MULTIPLY", (780, -620))
    links.new(flute_c.outputs[0], flute_r_delta.inputs[0])
    links.new(flute_r_amp.outputs[0], flute_r_delta.inputs[1])

    z_r_amp = _new_math(nodes, "MULTIPLY", (540, -1260), val1=0.05)
    links.new(g_in.outputs["层切痕强度"], z_r_amp.inputs[0])
    z_r_delta = _new_math(nodes, "MULTIPLY", (720, -1240))
    links.new(z_r_amp.outputs[0], z_r_delta.inputs[0])
    links.new(z_rand.outputs[0], z_r_delta.inputs[1])

    r_sum2 = _new_math(nodes, "ADD", (960, -680))
    links.new(band_r_delta.outputs[0], r_sum2.inputs[0])
    links.new(flute_r_delta.outputs[0], r_sum2.inputs[1])
    r_total = _new_math(nodes, "ADD", (1180, -760))
    links.new(r_sum2.outputs[0], r_total.inputs[0])
    links.new(z_r_delta.outputs[0], r_total.inputs[1])

    # Blade-swept vs flute/Z-step cusp Roughness Gain on sidewalls
    m_sw_fl = _new_math(nodes, "SUBTRACT", (860, -1380), use_clamp=True, val0=1.0)
    links.new(h_flute_base, m_sw_fl.inputs[1])
    z_act_c = _new_math(nodes, "MULTIPLY", (860, -1500), use_clamp=True)
    links.new(sd_str_clamp.outputs[0], z_act_c.inputs[0])
    links.new(h_z_cusp, z_act_c.inputs[1])
    m_sw_z = _new_math(nodes, "SUBTRACT", (1000, -1500), use_clamp=True, val0=1.0)
    links.new(z_act_c.outputs[0], m_sw_z.inputs[1])
    m_sw_all = _new_math(nodes, "MULTIPLY", (1140, -1440), use_clamp=True)
    links.new(m_sw_fl.outputs[0], m_sw_all.inputs[0])
    links.new(m_sw_z.outputs[0], m_sw_all.inputs[1])
    sw_r_gain = _build_roughness_gain_delta(
        nodes, links, m_sw_all.outputs[0], g_in.outputs["粗糙度增益"], g_in.outputs["粗糙度增益权重"], 1280, -1440
    )

    aniso_raw = _new_math(nodes, "MULTIPLY", (960, -880), val1=0.85)
    links.new(g_in.outputs["竖纹反光强化"], aniso_raw.inputs[0])
    aniso_pole = _new_math(nodes, "MULTIPLY", (1100, -880))
    links.new(aniso_raw.outputs[0], aniso_pole.inputs[0])
    links.new(pole_fade.outputs[0], aniso_pole.inputs[1])
    aniso_cap = _new_math(nodes, "MINIMUM", (1260, -880), use_clamp=True, val1=0.95)
    links.new(aniso_pole.outputs[0], aniso_cap.inputs[0])

    links.new(bump_sd.outputs["Normal"], g_out.inputs["法线"])
    links.new(t_ortho.outputs["Vector"], g_out.inputs["切向"])
    links.new(r_total.outputs[0], g_out.inputs["粗糙度偏移"])
    links.new(sw_r_gain, g_out.inputs["粗糙度增益偏移"])
    links.new(aniso_cap.outputs[0], g_out.inputs["各向异性"])

    ng["cnc_ng_version"] = "2.5.0"
    return ng


# ---------------------------------------------------------------------------
# Node Group 3: CNC 圆角刀路法线 (v2.2 — Ball-Nose Scallop & Form Cutter)
# ---------------------------------------------------------------------------

def ensure_fillet_node_group(force_rebuild=False):
    """Create or update the shared `CNC 圆角刀路法线` shader node group."""
    ng = bpy.data.node_groups.get(NG_FILLET_NAME)
    if ng is not None and not force_rebuild:
        in_names = {
            item.name
            for item in ng.interface.items_tree
            if item.item_type == "SOCKET" and item.in_out == "INPUT"
        }
        if ng.get("cnc_ng_version") == "2.5.0" and "圆角步距 (毫米)" in in_names and "球刀峰高 (微米)" in in_names and "圆角切线" in in_names and "粗糙度增益" in in_names:
            return ng

    if ng is None:
        ng = bpy.data.node_groups.new(NG_FILLET_NAME, "ShaderNodeTree")
    else:
        _clear_node_group(ng)

    _add_socket(ng, "基础法线", "INPUT", "NodeSocketVector", hide_value=True)
    _add_socket(ng, "专用坐标", "INPUT", "NodeSocketVector", default=(0.0, 0.0, 0.0))
    _add_socket(ng, "圆角切线", "INPUT", "NodeSocketVector", hide_value=True)
    _add_socket(ng, "圆角模式", "INPUT", "NodeSocketFloat", default=0.0, min_val=0.0, max_val=1.0)
    _add_socket(ng, "方向交换", "INPUT", "NodeSocketFloat", default=0.0, min_val=0.0, max_val=1.0)
    _add_socket(ng, "圆角步距 (毫米)", "INPUT", "NodeSocketFloat", default=DEFAULT_FILLET_STEPOVER_MM, min_val=0.02, max_val=20.0)
    _add_socket(ng, "球刀峰高 (微米)", "INPUT", "NodeSocketFloat", default=DEFAULT_FILLET_SCALLOP_UM, min_val=0.0, max_val=500.0)
    _add_socket(ng, "截面圆钝度", "INPUT", "NodeSocketFloat", default=DEFAULT_FILLET_BLUNTNESS, min_val=0.2, max_val=8.0)
    _add_socket(ng, "进给微纹强度", "INPUT", "NodeSocketFloat", default=DEFAULT_FILLET_FEED_STRENGTH, min_val=0.0, max_val=1.0)
    _add_socket(ng, "进给/转速比 (毫米/齿)", "INPUT", "NodeSocketFloat", default=DEFAULT_FILLET_FEED_PITCH_MM, min_val=0.02, max_val=5.0)
    _add_socket(ng, "法线强度", "INPUT", "NodeSocketFloat", default=DEFAULT_FILLET_NORMAL_STRENGTH, min_val=0.0, max_val=10.0)
    _add_socket(ng, "各向异性", "INPUT", "NodeSocketFloat", default=DEFAULT_FILLET_ANISOTROPY, min_val=0.0, max_val=0.95)
    _add_socket(ng, "粗糙度增益", "INPUT", "NodeSocketFloat", default=DEFAULT_ROUGHNESS_GAIN, min_val=-0.5, max_val=0.5)
    _add_socket(ng, "粗糙度增益权重", "INPUT", "NodeSocketFloat", default=DEFAULT_ROUGHNESS_GAIN_WEIGHT, min_val=0.0, max_val=1.0)

    _add_socket(ng, "法线", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "切向", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "粗糙度偏移", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "粗糙度增益偏移", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "各向异性", "OUTPUT", "NodeSocketFloat")

    nodes = ng.nodes
    links = ng.links

    g_in = nodes.new("NodeGroupInput")
    g_in.location = (-1900, 0)
    g_out = nodes.new("NodeGroupOutput")
    g_out.location = (1800, 0)

    sep_uv = nodes.new("ShaderNodeSeparateXYZ")
    sep_uv.location = (-1620, 260)
    links.new(g_in.outputs["专用坐标"], sep_uv.inputs["Vector"])

    # Optional live UV swap: Flowline (along fillet U, step across V) vs Cross-raster (step along U, sweep across V)
    is_swap = _new_math(nodes, "GREATER_THAN", (-1620, 520), val1=0.5)
    links.new(g_in.outputs["方向交换"], is_swap.inputs[0])
    is_form = _new_math(nodes, "GREATER_THAN", (-1620, 680), val1=0.5)
    links.new(g_in.outputs["圆角模式"], is_form.inputs[0])

    u_eff = _link_mix_float(nodes, links, is_swap.outputs[0], sep_uv.outputs["X"], sep_uv.outputs["Y"], (-1360, 320))
    v_eff = _link_mix_float(nodes, links, is_swap.outputs[0], sep_uv.outputs["Y"], sep_uv.outputs["X"], (-1360, 140))

    safe_step = _new_math(nodes, "MAXIMUM", (-1360, -140), val1=0.02)
    links.new(g_in.outputs["圆角步距 (毫米)"], safe_step.inputs[0])
    blunt_safe = _new_math(nodes, "MAXIMUM", (-1360, -300), val1=0.2)
    links.new(g_in.outputs["截面圆钝度"], blunt_safe.inputs[0])
    fz_safe = _new_math(nodes, "MAXIMUM", (-1360, -480), val1=0.02)
    links.new(g_in.outputs["进给/转速比 (毫米/齿)"], fz_safe.inputs[0])

    # ---- Mode 0: Ball-Nose Endmill Scallop Passes (球刀等高 / 流线) ----
    pass_coord = _new_math(nodes, "DIVIDE", (-1080, 160))
    links.new(v_eff, pass_coord.inputs[0])
    links.new(safe_step.outputs[0], pass_coord.inputs[1])

    pass_id = _new_math(nodes, "FLOOR", (-900, 20))
    links.new(pass_coord.outputs[0], pass_id.inputs[0])

    h_scallop, t_pass, p_pass = _scallop_profile(nodes, links, pass_coord.outputs[0], blunt_safe.outputs[0], -900, 220)

    # Per-pass depth & gloss micro-variation (climb/conventional alternating sheen)
    wn_pass = nodes.new("ShaderNodeTexWhiteNoise")
    wn_pass.noise_dimensions = "1D"
    wn_pass.location = (-700, 0)
    links.new(pass_id.outputs[0], wn_pass.inputs["W"])
    pass_signed = _new_math(nodes, "SUBTRACT", (-520, 0), val1=0.5)
    links.new(wn_pass.outputs["Value"], pass_signed.inputs[0])

    pass_var = _new_math(nodes, "MULTIPLY", (-340, 0), val1=0.28)
    links.new(pass_signed.outputs[0], pass_var.inputs[0])
    pass_mult = _new_math(nodes, "ADD", (-180, 0), val1=1.0)
    links.new(pass_var.outputs[0], pass_mult.inputs[0])
    h_sc_mod = _new_math(nodes, "MULTIPLY", (20, 180))
    links.new(h_scallop, h_sc_mod.inputs[0])
    links.new(pass_mult.outputs[0], h_sc_mod.inputs[1])

    # Along-pass ball-nose flute feed micro-arcs (subtle curved cycloidal micro-ridges along U inside each lane)
    p_c = _new_math(nodes, "SUBTRACT", (-700, -340), val1=0.5)
    links.new(p_pass, p_c.inputs[0])
    s_loc = _new_math(nodes, "MULTIPLY", (-540, -340))
    links.new(p_c.outputs[0], s_loc.inputs[0])
    links.new(safe_step.outputs[0], s_loc.inputs[1])
    r_bn0 = _new_math(nodes, "MULTIPLY", (-700, -500), val1=0.95)
    links.new(safe_step.outputs[0], r_bn0.inputs[0])
    r_bn = _new_math(nodes, "MAXIMUM", (-540, -500), val1=0.01)
    links.new(r_bn0.outputs[0], r_bn.inputs[0])
    q_raw = _new_math(nodes, "DIVIDE", (-380, -400))
    links.new(s_loc.outputs[0], q_raw.inputs[0])
    links.new(r_bn.outputs[0], q_raw.inputs[1])
    q_hi = _new_math(nodes, "MINIMUM", (-240, -400), val1=0.92)
    links.new(q_raw.outputs[0], q_hi.inputs[0])
    q_cl = _new_math(nodes, "MAXIMUM", (-100, -400), val1=-0.92)
    links.new(q_hi.outputs[0], q_cl.inputs[0])

    q_sq = _new_math(nodes, "MULTIPLY", (60, -360))
    links.new(q_cl.outputs[0], q_sq.inputs[0])
    links.new(q_cl.outputs[0], q_sq.inputs[1])
    omq = _new_math(nodes, "SUBTRACT", (200, -360), val0=1.0)
    links.new(q_sq.outputs[0], omq.inputs[1])
    omq_s = _new_math(nodes, "MAXIMUM", (340, -360), val1=0.02)
    links.new(omq.outputs[0], omq_s.inputs[0])
    sq_1 = _new_math(nodes, "SQRT", (460, -360))
    links.new(omq_s.outputs[0], sq_1.inputs[0])
    arc_c = _new_math(nodes, "MULTIPLY", (600, -360))
    links.new(r_bn.outputs[0], arc_c.inputs[0])
    links.new(sq_1.outputs[0], arc_c.inputs[1])

    q_ang = _new_math(nodes, "ARCSINE", (60, -520))
    links.new(q_cl.outputs[0], q_ang.inputs[0])
    sk_k = _new_math(nodes, "MULTIPLY", (200, -560), val1=2.2 / (2.0 * math.pi))
    links.new(fz_safe.outputs[0], sk_k.inputs[0])
    arc_sk = _new_math(nodes, "MULTIPLY", (360, -520))
    links.new(sk_k.outputs[0], arc_sk.inputs[0])
    links.new(q_ang.outputs[0], arc_sk.inputs[1])

    d_arc = _new_math(nodes, "ADD", (740, -420))
    links.new(arc_c.outputs[0], d_arc.inputs[0])
    links.new(arc_sk.outputs[0], d_arc.inputs[1])
    u_cyc = _new_math(nodes, "SUBTRACT", (880, -420))
    links.new(u_eff, u_cyc.inputs[0])
    links.new(d_arc.outputs[0], u_cyc.inputs[1])
    ph_bn_feed = _new_math(nodes, "DIVIDE", (1020, -420))
    links.new(u_cyc.outputs[0], ph_bn_feed.inputs[0])
    links.new(fz_safe.outputs[0], ph_bn_feed.inputs[1])

    exp_16 = _new_math(nodes, "ADD", (1020, -240), val0=1.65, val1=0.0)
    h_bn_fp, _, _ = _scallop_profile(nodes, links, ph_bn_feed.outputs[0], exp_16.outputs[0], 1160, -420)
    h_bn_fc = _new_math(nodes, "SUBTRACT", (1840, -420), val1=0.5)
    links.new(h_bn_fp, h_bn_fc.inputs[0])

    mr_edge = _new_smoothstep(nodes, (20, -140), 0.84, 0.99, 0.0, 1.0)
    links.new(t_pass, mr_edge.inputs["Value"])
    taper_bn = _new_math(nodes, "SUBTRACT", (240, -140), val0=1.0)
    links.new(mr_edge.outputs["Result"], taper_bn.inputs[1])

    bn_f_amp0 = _new_math(nodes, "MULTIPLY", (420, -140), val1=0.22)
    links.new(g_in.outputs["进给微纹强度"], bn_f_amp0.inputs[0])
    bn_f_amp = _new_math(nodes, "MULTIPLY", (580, -140))
    links.new(bn_f_amp0.outputs[0], bn_f_amp.inputs[0])
    links.new(taper_bn.outputs[0], bn_f_amp.inputs[1])

    h_bn_feed = _new_math(nodes, "MULTIPLY", (760, -140))
    links.new(h_bn_fc.outputs[0], h_bn_feed.inputs[0])
    links.new(bn_f_amp.outputs[0], h_bn_feed.inputs[1])

    h_mode0 = _new_math(nodes, "ADD", (940, 160))
    links.new(h_sc_mod.outputs[0], h_mode0.inputs[0])
    links.new(h_bn_feed.outputs[0], h_mode0.inputs[1])

    # ---- Mode 1: Corner-Rounding Form Cutter (成型圆角刀) ----
    # Transverse rotating-flute micro-chatter + fine continuous longitudinal polish streaks
    v_skew = _new_math(nodes, "MULTIPLY", (-900, -820), val1=0.20)
    links.new(v_eff, v_skew.inputs[0])
    u_form_fl = _new_math(nodes, "ADD", (-720, -820))
    links.new(u_eff, u_form_fl.inputs[0])
    links.new(v_skew.outputs[0], u_form_fl.inputs[1])
    ph_form = _new_math(nodes, "DIVIDE", (-540, -820))
    links.new(u_form_fl.outputs[0], ph_form.inputs[0])
    links.new(fz_safe.outputs[0], ph_form.inputs[1])

    h_form_fl, _, _ = _scallop_profile(nodes, links, ph_form.outputs[0], exp_16.outputs[0], -360, -820)
    h_form_flc = _new_math(nodes, "SUBTRACT", (320, -820), val1=0.5)
    links.new(h_form_fl, h_form_flc.inputs[0])

    # Longitudinal fine form-edge micro-grooves along V
    comb_fg = nodes.new("ShaderNodeCombineXYZ")
    comb_fg.location = (-720, -1040)
    u_fg = _new_math(nodes, "MULTIPLY", (-900, -1000), val1=0.06)
    links.new(u_eff, u_fg.inputs[0])
    v_fg = _new_math(nodes, "MULTIPLY", (-900, -1120), val1=16.0)
    links.new(v_eff, v_fg.inputs[0])
    links.new(u_fg.outputs[0], comb_fg.inputs["X"])
    links.new(v_fg.outputs[0], comb_fg.inputs["Y"])

    noise_fg = nodes.new("ShaderNodeTexNoise")
    noise_fg.noise_dimensions = "2D"
    noise_fg.inputs["Scale"].default_value = 1.6
    noise_fg.inputs["Detail"].default_value = 4.0
    noise_fg.inputs["Roughness"].default_value = 0.6
    noise_fg.location = (-500, -1040)
    links.new(comb_fg.outputs["Vector"], noise_fg.inputs["Vector"])
    fg_signed = _new_math(nodes, "SUBTRACT", (-300, -1040), val1=0.5)
    links.new(noise_fg.outputs["Fac"], fg_signed.inputs[0])

    form_fl_w = _new_math(nodes, "ADD", (320, -960), val1=0.35)
    links.new(g_in.outputs["进给微纹强度"], form_fl_w.inputs[0])
    form_fl_amp = _new_math(nodes, "MULTIPLY", (500, -880), val1=0.55)
    links.new(form_fl_w.outputs[0], form_fl_amp.inputs[0])
    h_form1 = _new_math(nodes, "MULTIPLY", (680, -840))
    links.new(h_form_flc.outputs[0], h_form1.inputs[0])
    links.new(form_fl_amp.outputs[0], h_form1.inputs[1])
    h_form2 = _new_math(nodes, "MULTIPLY", (500, -1040), val1=0.28)
    links.new(fg_signed.outputs[0], h_form2.inputs[0])
    h_mode1 = _new_math(nodes, "ADD", (860, -900))
    links.new(h_form1.outputs[0], h_mode1.inputs[0])
    links.new(h_form2.outputs[0], h_mode1.inputs[1])

    h_total = _link_mix_float(nodes, links, is_form.outputs[0], h_mode0.outputs[0], h_mode1.outputs[0], (1140, 140))

    # ---- Physical Bump ----
    str_cl = _new_math(nodes, "ADD", (1140, 420), use_clamp=True, val1=0.0)
    links.new(g_in.outputs["法线强度"], str_cl.inputs[0])
    str_ov = _new_math(nodes, "MAXIMUM", (1140, 560), val1=1.0)
    links.new(g_in.outputs["法线强度"], str_ov.inputs[0])
    dist_base = _new_math(nodes, "MULTIPLY", (1140, 700), val1=4.5e-7)
    links.new(g_in.outputs["球刀峰高 (微米)"], dist_base.inputs[0])
    dist_m = _new_math(nodes, "MULTIPLY", (1340, 620))
    links.new(dist_base.outputs[0], dist_m.inputs[0])
    links.new(str_ov.outputs[0], dist_m.inputs[1])

    bump = nodes.new("ShaderNodeBump")
    bump.location = (1540, 420)
    if "Filter Width" in bump.inputs:
        bump.inputs["Filter Width"].default_value = 0.05
    links.new(str_cl.outputs[0], bump.inputs["Strength"])
    links.new(dist_m.outputs[0], bump.inputs["Distance"])
    links.new(h_total, bump.inputs["Height"])
    links.new(g_in.outputs["基础法线"], bump.inputs["Normal"])

    # ---- 3D Flowline Anisotropic Tangent (swaps cleanly to N x T when 方向交换 is enabled!) ----
    t_cross = _new_vec_math(nodes, "CROSS_PRODUCT", (940, 880))
    links.new(g_in.outputs["基础法线"], t_cross.inputs[0])
    links.new(g_in.outputs["圆角切线"], t_cross.inputs[1])
    t_cross_n = _new_vec_math(nodes, "NORMALIZE", (1140, 880))
    links.new(t_cross.outputs["Vector"], t_cross_n.inputs[0])
    t_mix = _new_mix(nodes, "VECTOR", (1340, 880))
    ft, at, bt, t_res = _mix_sockets(t_mix)
    links.new(is_swap.outputs[0], ft)
    links.new(g_in.outputs["圆角切线"], at)
    links.new(t_cross_n.outputs["Vector"], bt)
    t_out = _new_vec_math(nodes, "NORMALIZE", (1540, 880))
    links.new(t_res, t_out.inputs[0])

    # ---- Roughness Offset & Anisotropy ----
    r_pass = _new_math(nodes, "MULTIPLY", (1140, -140), val1=0.055)
    links.new(pass_signed.outputs[0], r_pass.inputs[0])
    r_form = _new_math(nodes, "MULTIPLY", (1140, -280), val1=0.04)
    links.new(fg_signed.outputs[0], r_form.inputs[0])
    r_off = _link_mix_float(nodes, links, is_form.outputs[0], r_pass.outputs[0], r_form.outputs[0], (1380, -180))

    # Blade-swept vs ball-nose scallop & feed-mark Roughness Gain on fillets
    m_f_main = _new_math(nodes, "SUBTRACT", (940, -640), use_clamp=True, val0=1.0)
    links.new(h_scallop, m_f_main.inputs[1])
    f_ff = _new_math(nodes, "MULTIPLY", (940, -760), use_clamp=True)
    links.new(g_in.outputs["进给微纹强度"], f_ff.inputs[0])
    links.new(taper_bn.outputs[0], f_ff.inputs[1])
    ff_h = _new_math(nodes, "MULTIPLY", (1080, -760), use_clamp=True)
    links.new(f_ff.outputs[0], ff_h.inputs[0])
    links.new(h_bn_fp, ff_h.inputs[1])
    m_f_feed = _new_math(nodes, "SUBTRACT", (1220, -760), use_clamp=True, val0=1.0)
    links.new(ff_h.outputs[0], m_f_feed.inputs[1])
    m_f_m0 = _new_math(nodes, "MULTIPLY", (1360, -680), use_clamp=True)
    links.new(m_f_main.outputs[0], m_f_m0.inputs[0])
    links.new(m_f_feed.outputs[0], m_f_m0.inputs[1])
    m_f_m1 = _new_math(nodes, "SUBTRACT", (1220, -900), use_clamp=True, val0=1.0)
    links.new(h_form_fl, m_f_m1.inputs[1])
    m_f_all = _link_mix_float(nodes, links, is_form.outputs[0], m_f_m0.outputs[0], m_f_m1.outputs[0], (1500, -760))
    fl_r_gain = _build_roughness_gain_delta(
        nodes, links, m_f_all, g_in.outputs["粗糙度增益"], g_in.outputs["粗糙度增益权重"], 1660, -760
    )

    aniso_out = _new_math(nodes, "MINIMUM", (1480, -380), use_clamp=True, val1=0.95)
    links.new(g_in.outputs["各向异性"], aniso_out.inputs[0])

    links.new(bump.outputs["Normal"], g_out.inputs["法线"])
    links.new(t_out.outputs["Vector"], g_out.inputs["切向"])
    links.new(r_off, g_out.inputs["粗糙度偏移"])
    links.new(fl_r_gain, g_out.inputs["粗糙度增益偏移"])
    links.new(aniso_out.outputs[0], g_out.inputs["各向异性"])

    ng["cnc_ng_version"] = "2.5.0"
    return ng


# ---------------------------------------------------------------------------
# Node Group 4: CNC 倒角刀路法线 (v2.2 — Chamfer Mill Helical Flute & Multi-Pass)
# ---------------------------------------------------------------------------

def ensure_chamfer_node_group(force_rebuild=False):
    """Create or update the shared `CNC 倒角刀路法线` shader node group."""
    ng = bpy.data.node_groups.get(NG_CHAMFER_NAME)
    if ng is not None and not force_rebuild:
        in_names = {
            item.name
            for item in ng.interface.items_tree
            if item.item_type == "SOCKET" and item.in_out == "INPUT"
        }
        if ng.get("cnc_ng_version") == "2.5.0" and "每齿斜纹间距 (毫米)" in in_names and "刃纹螺旋角 (度)" in in_names and "倒角切线" in in_names and "粗糙度增益" in in_names:
            return ng

    if ng is None:
        ng = bpy.data.node_groups.new(NG_CHAMFER_NAME, "ShaderNodeTree")
    else:
        _clear_node_group(ng)

    _add_socket(ng, "基础法线", "INPUT", "NodeSocketVector", hide_value=True)
    _add_socket(ng, "专用坐标", "INPUT", "NodeSocketVector", default=(0.0, 0.0, 0.0))
    _add_socket(ng, "倒角切线", "INPUT", "NodeSocketVector", hide_value=True)
    _add_socket(ng, "倒角模式", "INPUT", "NodeSocketFloat", default=0.0, min_val=0.0, max_val=1.0)
    _add_socket(ng, "斜纹翻转", "INPUT", "NodeSocketFloat", default=0.0, min_val=0.0, max_val=1.0)
    _add_socket(ng, "倒角步距 (毫米)", "INPUT", "NodeSocketFloat", default=DEFAULT_CHAMFER_STEPOVER_MM, min_val=0.05, max_val=20.0)
    _add_socket(ng, "每齿斜纹间距 (毫米)", "INPUT", "NodeSocketFloat", default=DEFAULT_CHAMFER_FLUTE_SPACING_MM, min_val=0.01, max_val=10.0)
    _add_socket(ng, "斜纹峰高 (微米)", "INPUT", "NodeSocketFloat", default=DEFAULT_CHAMFER_FLUTE_HEIGHT_UM, min_val=0.0, max_val=200.0)
    _add_socket(ng, "刃纹螺旋角 (度)", "INPUT", "NodeSocketFloat", default=DEFAULT_CHAMFER_HELIX_DEG, min_val=-65.0, max_val=65.0)
    _add_socket(ng, "纵向刃纹强度", "INPUT", "NodeSocketFloat", default=DEFAULT_CHAMFER_EDGE_GROOVE, min_val=0.0, max_val=1.0)
    _add_socket(ng, "法线强度", "INPUT", "NodeSocketFloat", default=DEFAULT_CHAMFER_NORMAL_STRENGTH, min_val=0.0, max_val=10.0)
    _add_socket(ng, "各向异性", "INPUT", "NodeSocketFloat", default=DEFAULT_CHAMFER_ANISOTROPY, min_val=0.0, max_val=0.95)
    _add_socket(ng, "粗糙度增益", "INPUT", "NodeSocketFloat", default=DEFAULT_ROUGHNESS_GAIN, min_val=-0.5, max_val=0.5)
    _add_socket(ng, "粗糙度增益权重", "INPUT", "NodeSocketFloat", default=DEFAULT_ROUGHNESS_GAIN_WEIGHT, min_val=0.0, max_val=1.0)

    _add_socket(ng, "法线", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "切向", "OUTPUT", "NodeSocketVector")
    _add_socket(ng, "粗糙度偏移", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "粗糙度增益偏移", "OUTPUT", "NodeSocketFloat")
    _add_socket(ng, "各向异性", "OUTPUT", "NodeSocketFloat")

    nodes = ng.nodes
    links = ng.links

    g_in = nodes.new("NodeGroupInput")
    g_in.location = (-1800, 0)
    g_out = nodes.new("NodeGroupOutput")
    g_out.location = (1700, 0)

    sep_uv = nodes.new("ShaderNodeSeparateXYZ")
    sep_uv.location = (-1520, 220)
    links.new(g_in.outputs["专用坐标"], sep_uv.inputs["Vector"])

    is_multi = _new_math(nodes, "GREATER_THAN", (-1520, 560), val1=0.5)
    links.new(g_in.outputs["倒角模式"], is_multi.inputs[0])
    is_flip = _new_math(nodes, "GREATER_THAN", (-1520, 420), val1=0.5)
    links.new(g_in.outputs["斜纹翻转"], is_flip.inputs[0])

    # Flip sign: +1.0 or -1.0
    flip_2 = _new_math(nodes, "MULTIPLY", (-1340, 420), val1=2.0)
    links.new(is_flip.outputs[0], flip_2.inputs[0])
    flip_sign = _new_math(nodes, "SUBTRACT", (-1180, 420), val0=1.0)
    links.new(flip_2.outputs[0], flip_sign.inputs[1])

    # ---- Layer 1: Helical / Oblique Per-Tooth Flute Feed Marks across Bevel ----
    helix_rad = _new_math(nodes, "RADIANS", (-1340, 60))
    links.new(g_in.outputs["刃纹螺旋角 (度)"], helix_rad.inputs[0])
    helix_tan = _new_math(nodes, "TANGENT", (-1180, 60))
    links.new(helix_rad.outputs[0], helix_tan.inputs[0])
    helix_tan_s = _new_math(nodes, "MULTIPLY", (-1020, 120))
    links.new(helix_tan.outputs[0], helix_tan_s.inputs[0])
    links.new(flip_sign.outputs[0], helix_tan_s.inputs[1])

    v_shift = _new_math(nodes, "MULTIPLY", (-860, 120))
    links.new(sep_uv.outputs["Y"], v_shift.inputs[0])
    links.new(helix_tan_s.outputs[0], v_shift.inputs[1])
    s_flute = _new_math(nodes, "ADD", (-700, 200))
    links.new(sep_uv.outputs["X"], s_flute.inputs[0])
    links.new(v_shift.outputs[0], s_flute.inputs[1])

    safe_fs = _new_math(nodes, "MAXIMUM", (-860, -40), val1=0.01)
    links.new(g_in.outputs["每齿斜纹间距 (毫米)"], safe_fs.inputs[0])
    flute_u = _new_math(nodes, "DIVIDE", (-520, 200))
    links.new(s_flute.outputs[0], flute_u.inputs[0])
    links.new(safe_fs.outputs[0], flute_u.inputs[1])

    flute_id = _new_math(nodes, "FLOOR", (-340, 40))
    links.new(flute_u.outputs[0], flute_id.inputs[0])
    wn_fl = nodes.new("ShaderNodeTexWhiteNoise")
    wn_fl.noise_dimensions = "1D"
    wn_fl.location = (-160, 40)
    links.new(flute_id.outputs[0], wn_fl.inputs["W"])
    fl_var_s = _new_math(nodes, "MULTIPLY", (20, 40), val1=0.45)
    links.new(wn_fl.outputs["Value"], fl_var_s.inputs[0])
    fl_var = _new_math(nodes, "ADD", (180, 40), val1=0.78)
    links.new(fl_var_s.outputs[0], fl_var.inputs[0])

    fl_exp = _new_math(nodes, "ADD", (-520, 340), val0=1.75, val1=0.0)
    h_fl_base, _, _ = _scallop_profile(nodes, links, flute_u.outputs[0], fl_exp.outputs[0], -340, 260)
    h_fl_mod = _new_math(nodes, "MULTIPLY", (420, 220))
    links.new(h_fl_base, h_fl_mod.inputs[0])
    links.new(fl_var.outputs[0], h_fl_mod.inputs[1])

    # ---- Layer 2: Crisp Longitudinal Cutting-Edge Witness Grooves parallel to Bevel Rail ----
    comb_eg = nodes.new("ShaderNodeCombineXYZ")
    comb_eg.location = (-900, -340)
    u_eg = _new_math(nodes, "MULTIPLY", (-1100, -280), val1=0.05)
    links.new(sep_uv.outputs["X"], u_eg.inputs[0])
    v_eg = _new_math(nodes, "MULTIPLY", (-1100, -420), val1=22.0)
    links.new(sep_uv.outputs["Y"], v_eg.inputs[0])
    links.new(u_eg.outputs[0], comb_eg.inputs["X"])
    links.new(v_eg.outputs[0], comb_eg.inputs["Y"])

    noise_eg = nodes.new("ShaderNodeTexNoise")
    noise_eg.noise_dimensions = "2D"
    noise_eg.inputs["Scale"].default_value = 1.8
    noise_eg.inputs["Detail"].default_value = 5.0
    noise_eg.inputs["Roughness"].default_value = 0.65
    noise_eg.location = (-680, -340)
    links.new(comb_eg.outputs["Vector"], noise_eg.inputs["Vector"])
    eg_signed = _new_math(nodes, "SUBTRACT", (-480, -340), val1=0.5)
    links.new(noise_eg.outputs["Fac"], eg_signed.inputs[0])

    # Add subtle crisp linear rail groove harmonics along V
    v_gr_ph = _new_math(nodes, "MULTIPLY", (-680, -540), val1=9.0)
    links.new(sep_uv.outputs["Y"], v_gr_ph.inputs[0])
    v_gr_sin = _new_math(nodes, "SINE", (-480, -540))
    links.new(v_gr_ph.outputs[0], v_gr_sin.inputs[0])
    v_gr_w = _new_math(nodes, "MULTIPLY", (-300, -540), val1=0.18)
    links.new(v_gr_sin.outputs[0], v_gr_w.inputs[0])
    eg_comb = _new_math(nodes, "ADD", (-120, -400))
    links.new(eg_signed.outputs[0], eg_comb.inputs[0])
    links.new(v_gr_w.outputs[0], eg_comb.inputs[1])

    eg_amp = _new_math(nodes, "MULTIPLY", (100, -400), val1=0.85)
    links.new(g_in.outputs["纵向刃纹强度"], eg_amp.inputs[0])
    h_edge = _new_math(nodes, "MULTIPLY", (300, -400))
    links.new(eg_comb.outputs[0], h_edge.inputs[0])
    links.new(eg_amp.outputs[0], h_edge.inputs[1])

    # ---- Layer 3: Multi-Pass Chamfer Step-Over Lanes (Mode 1: 多道分层倒角) ----
    safe_cstep = _new_math(nodes, "MAXIMUM", (-900, -760), val1=0.05)
    links.new(g_in.outputs["倒角步距 (毫米)"], safe_cstep.inputs[0])
    c_pass_u = _new_math(nodes, "DIVIDE", (-700, -760))
    links.new(sep_uv.outputs["Y"], c_pass_u.inputs[0])
    links.new(safe_cstep.outputs[0], c_pass_u.inputs[1])

    c_pass_id = _new_math(nodes, "FLOOR", (-500, -900))
    links.new(c_pass_u.outputs[0], c_pass_id.inputs[0])
    wn_cp = nodes.new("ShaderNodeTexWhiteNoise")
    wn_cp.noise_dimensions = "1D"
    wn_cp.location = (-320, -900)
    links.new(c_pass_id.outputs[0], wn_cp.inputs["W"])
    cp_signed = _new_math(nodes, "SUBTRACT", (-140, -900), val1=0.5)
    links.new(wn_cp.outputs["Value"], cp_signed.inputs[0])

    cp_exp = _new_math(nodes, "ADD", (-500, -700), val0=2.4, val1=0.0)
    h_cp_base, _, _ = _scallop_profile(nodes, links, c_pass_u.outputs[0], cp_exp.outputs[0], -320, -720)
    h_cp_w = _new_math(nodes, "MULTIPLY", (360, -720), val1=1.35)
    links.new(h_cp_base, h_cp_w.inputs[0])
    h_cp_masked = _new_math(nodes, "MULTIPLY", (540, -720))
    links.new(h_cp_w.outputs[0], h_cp_masked.inputs[0])
    links.new(is_multi.outputs[0], h_cp_masked.inputs[1])

    # Combine all 3 chamfer height layers
    h_c1 = _new_math(nodes, "ADD", (660, 140))
    links.new(h_fl_mod.outputs[0], h_c1.inputs[0])
    links.new(h_edge.outputs[0], h_c1.inputs[1])
    h_c_total = _new_math(nodes, "ADD", (860, 140))
    links.new(h_c1.outputs[0], h_c_total.inputs[0])
    links.new(h_cp_masked.outputs[0], h_c_total.inputs[1])

    # ---- Physical Bump ----
    str_cl = _new_math(nodes, "ADD", (1020, 420), use_clamp=True, val1=0.0)
    links.new(g_in.outputs["法线强度"], str_cl.inputs[0])
    str_ov = _new_math(nodes, "MAXIMUM", (1020, 560), val1=1.0)
    links.new(g_in.outputs["法线强度"], str_ov.inputs[0])
    dist_base = _new_math(nodes, "MULTIPLY", (1020, 700), val1=1.1e-6)
    links.new(g_in.outputs["斜纹峰高 (微米)"], dist_base.inputs[0])
    dist_m = _new_math(nodes, "MULTIPLY", (1220, 620))
    links.new(dist_base.outputs[0], dist_m.inputs[0])
    links.new(str_ov.outputs[0], dist_m.inputs[1])

    bump = nodes.new("ShaderNodeBump")
    bump.location = (1420, 420)
    if "Filter Width" in bump.inputs:
        bump.inputs["Filter Width"].default_value = 0.05
    links.new(str_cl.outputs[0], bump.inputs["Strength"])
    links.new(dist_m.outputs[0], bump.inputs["Distance"])
    links.new(h_c_total.outputs[0], bump.inputs["Height"])
    links.new(g_in.outputs["基础法线"], bump.inputs["Normal"])

    # ---- Strictly Zero-Mean Roughness Offset (no DC shift off base material roughness!) ----
    r_eg = _new_math(nodes, "MULTIPLY", (860, -340), val1=0.045)
    links.new(eg_signed.outputs[0], r_eg.inputs[0])
    r_cp = _new_math(nodes, "MULTIPLY", (860, -520), val1=0.06)
    links.new(cp_signed.outputs[0], r_cp.inputs[0])
    r_cp_m = _new_math(nodes, "MULTIPLY", (1040, -520))
    links.new(r_cp.outputs[0], r_cp_m.inputs[0])
    links.new(is_multi.outputs[0], r_cp_m.inputs[1])
    r_off = _new_math(nodes, "ADD", (1380, -420))
    links.new(r_eg.outputs[0], r_off.inputs[0])
    links.new(r_cp_m.outputs[0], r_off.inputs[1])

    # Blade-swept vs helical flute & multi-pass step cusp Roughness Gain on chamfers
    m_ch_fl = _new_math(nodes, "SUBTRACT", (860, -760), use_clamp=True, val0=1.0)
    links.new(h_fl_base, m_ch_fl.inputs[1])
    ch_mp_h = _new_math(nodes, "MULTIPLY", (860, -880), use_clamp=True)
    links.new(is_multi.outputs[0], ch_mp_h.inputs[0])
    links.new(h_cp_base, ch_mp_h.inputs[1])
    m_ch_mp = _new_math(nodes, "SUBTRACT", (1000, -880), use_clamp=True, val0=1.0)
    links.new(ch_mp_h.outputs[0], m_ch_mp.inputs[1])
    m_ch_all = _new_math(nodes, "MULTIPLY", (1140, -820), use_clamp=True)
    links.new(m_ch_fl.outputs[0], m_ch_all.inputs[0])
    links.new(m_ch_mp.outputs[0], m_ch_all.inputs[1])
    ch_r_gain = _build_roughness_gain_delta(
        nodes, links, m_ch_all.outputs[0], g_in.outputs["粗糙度增益"], g_in.outputs["粗糙度增益权重"], 1280, -820
    )

    aniso_out = _new_math(nodes, "MINIMUM", (1380, -600), use_clamp=True, val1=0.95)
    links.new(g_in.outputs["各向异性"], aniso_out.inputs[0])

    links.new(bump.outputs["Normal"], g_out.inputs["法线"])
    links.new(g_in.outputs["倒角切线"], g_out.inputs["切向"])
    links.new(r_off.outputs[0], g_out.inputs["粗糙度偏移"])
    links.new(ch_r_gain, g_out.inputs["粗糙度增益偏移"])
    links.new(aniso_out.outputs[0], g_out.inputs["各向异性"])

    ng["cnc_ng_version"] = "2.5.0"
    return ng


# ---------------------------------------------------------------------------
# Material Creation, Syncing, and Live Parameter Push (Universal BSDF Support!)
# ---------------------------------------------------------------------------

def get_base_material(mat):
    if mat is None:
        return None
    base_name = mat.get(PROP_BASE_MAT)
    if base_name:
        bm = bpy.data.materials.get(base_name)
        if bm is not None:
            return bm
    name = mat.name
    for suffix in (POCKET_MAT_SUFFIX, FLAT_MAT_SUFFIX, DECORATIVE_MAT_SUFFIX, SIDEWALL_MAT_SUFFIX, FILLET_MAT_SUFFIX, CHAMFER_MAT_SUFFIX):
        idx = name.find(suffix)
        if idx > 0:
            candidate = bpy.data.materials.get(name[:idx])
            if candidate is not None:
                return candidate
    return mat


def ensure_default_base_material(obj):
    if len(obj.material_slots) == 0 or obj.material_slots[0].material is None:
        base_mat = bpy.data.materials.get("CNC_Base_Metal")
        if base_mat is None:
            base_mat = bpy.data.materials.new("CNC_Base_Metal")
            nt = _ensure_material_node_tree(base_mat)
            bsdfs = _find_active_bsdfs(nt)
            if bsdfs and bsdfs[0].type == "BSDF_PRINCIPLED":
                bsdfs[0].inputs["Base Color"].default_value = (0.76, 0.77, 0.79, 1.0)
                bsdfs[0].inputs["Metallic"].default_value = 1.0
                bsdfs[0].inputs["Roughness"].default_value = 0.28
        if len(obj.material_slots) == 0:
            obj.data.materials.append(base_mat)
        else:
            obj.material_slots[0].material = base_mat
        return base_mat
    return get_base_material(obj.material_slots[0].material)


def _copy_node_tree_from_base(src_mat, dst_mat):
    src_nt = _ensure_material_node_tree(src_mat)
    dst_nt = _ensure_material_node_tree(dst_mat)
    dst_nt.nodes.clear()

    dst_mat.diffuse_color = tuple(src_mat.diffuse_color)
    dst_mat.metallic = src_mat.metallic
    dst_mat.roughness = src_mat.roughness

    node_map = {}
    skip_props = {
        "rna_type", "name", "label", "location", "location_absolute",
        "width", "height", "dimensions", "hide", "mute", "select",
        "parent", "use_custom_color", "color", "internal_links",
        "inputs", "outputs", "type", "bl_idname", "bl_label",
        "bl_description", "bl_icon", "bl_static_type", "bl_width_default",
        "bl_width_min", "bl_width_max", "bl_height_default", "bl_height_min",
        "bl_height_max", "show_options", "show_preview", "show_texture",
        "warning_propagation",
    }

    for sn in src_nt.nodes:
        dn = dst_nt.nodes.new(sn.bl_idname)
        dn.name = sn.name
        dn.label = sn.label
        dn.location = tuple(sn.location)
        dn.width = sn.width
        dn.height = sn.height
        dn.hide = sn.hide
        dn.mute = sn.mute
        dn.use_custom_color = sn.use_custom_color
        if sn.use_custom_color:
            dn.color = tuple(sn.color)

        if hasattr(sn, "node_tree") and sn.node_tree is not None:
            dn.node_tree = sn.node_tree

        for prop in sn.bl_rna.properties:
            pid = prop.identifier
            if pid in skip_props or prop.is_readonly:
                continue
            try:
                setattr(dn, pid, getattr(sn, pid))
            except Exception:
                pass

        if hasattr(sn, "color_ramp") and sn.color_ramp is not None:
            sr = sn.color_ramp
            dr = dn.color_ramp
            dr.color_mode = sr.color_mode
            dr.interpolation = sr.interpolation
            dr.hue_interpolation = sr.hue_interpolation
            while len(dr.elements) > len(sr.elements):
                dr.elements.remove(dr.elements[-1])
            while len(dr.elements) < len(sr.elements):
                dr.elements.new(0.5)
            for se, de in zip(sr.elements, dr.elements):
                de.position = se.position
                de.color = tuple(se.color)

        # Deep-copy CurveMapping for FloatCurve / RGBCurve / VectorCurve nodes!
        if hasattr(sn, "mapping") and sn.mapping is not None and hasattr(sn.mapping, "curves"):
            sm = sn.mapping
            dm = dn.mapping
            for attr in ("use_clip", "clip_min_x", "clip_min_y", "clip_max_x", "clip_max_y", "extend"):
                if hasattr(sm, attr) and hasattr(dm, attr):
                    try:
                        setattr(dm, attr, getattr(sm, attr))
                    except Exception:
                        pass
            for sc, dc in zip(sm.curves, dm.curves):
                while len(dc.points) > len(sc.points):
                    dc.points.remove(dc.points[-1])
                while len(dc.points) < len(sc.points):
                    dc.points.new(0.5, 0.5)
                for sp_pt, dp_pt in zip(sc.points, dc.points):
                    dp_pt.location = tuple(sp_pt.location)
                    if hasattr(sp_pt, "handle_type") and hasattr(dp_pt, "handle_type"):
                        try:
                            dp_pt.handle_type = sp_pt.handle_type
                        except Exception:
                            pass
            try:
                dm.update()
            except Exception:
                pass

        # Copy ImageUser timing settings for animated/sequence textures
        if hasattr(sn, "image_user") and sn.image_user is not None and hasattr(dn, "image_user"):
            for attr in ("frame_duration", "frame_start", "frame_offset", "use_cyclic", "use_auto_refresh"):
                if hasattr(sn.image_user, attr):
                    try:
                        setattr(dn.image_user, attr, getattr(sn.image_user, attr))
                    except Exception:
                        pass

        for si, di in zip(sn.inputs, dn.inputs):
            if hasattr(si, "default_value") and hasattr(di, "default_value"):
                try:
                    val = si.default_value
                    di.default_value = tuple(val) if hasattr(val, "__len__") else val
                except Exception:
                    pass

        node_map[sn] = dn

    for sn, dn in node_map.items():
        if sn.parent and sn.parent in node_map:
            dn.parent = node_map[sn.parent]

    for lk in src_nt.links:
        if lk.from_node in node_map and lk.to_node in node_map:
            src_idx = list(lk.from_node.outputs).index(lk.from_socket)
            dst_idx = list(lk.to_node.inputs).index(lk.to_socket)
            try:
                dst_nt.links.new(
                    node_map[lk.from_node].outputs[src_idx],
                    node_map[lk.to_node].inputs[dst_idx],
                )
            except Exception:
                pass


def _wire_bsdf_outputs(nt, bsdf, normal_out, rough_off_out, aniso_out, tangent_out, rough_base_role, rough_add_role, aniso_max_role, y_offset=0, rough_gain_out=None):
    """Non-destructively blend CNC outputs into ANY BSDF (Principled, Metallic, Glossy, etc.),
    preserving pre-existing Normal, Roughness, Anisotropy, and Tangent upstream node trees!
    """
    nodes = nt.nodes
    links = nt.links
    bx, by = bsdf.location.x, bsdf.location.y + y_offset

    # 1. Normal (already chained upstream: Base Normal -> CNC Node Group -> normal_out)
    norm_sock = bsdf.inputs.get("Normal")
    if norm_sock is not None and normal_out is not None:
        for lk in list(norm_sock.links):
            links.remove(lk)
        links.new(normal_out, norm_sock)

    # 2. Tangent — if BSDF already had a custom Tangent input, hemisphere-aligned blend + normalize!
    tan_sock = bsdf.inputs.get("Tangent")
    if tan_sock is not None and tangent_out is not None:
        orig_tan_from = tan_sock.links[0].from_socket if tan_sock.is_linked else None
        for lk in list(tan_sock.links):
            links.remove(lk)
        if orig_tan_from is not None and aniso_out is not None:
            # Align hemispheres (T and -T are optically identical for anisotropy; prevents cancellation to 0!)
            dot_t = _new_vec_math(nodes, "DOT_PRODUCT", (bx - 420, by - 520))
            links.new(orig_tan_from, dot_t.inputs[0])
            links.new(tangent_out, dot_t.inputs[1])

            is_neg = _new_math(nodes, "LESS_THAN", (bx - 300, by - 520), val1=0.0)
            links.new(dot_t.outputs["Value"], is_neg.inputs[0])

            neg_orig = _new_vec_math(nodes, "SCALE", (bx - 420, by - 640))
            neg_orig.inputs["Scale"].default_value = -1.0
            links.new(orig_tan_from, neg_orig.inputs[0])

            orig_align = _new_mix(nodes, "VECTOR", (bx - 240, by - 620))
            fa, aa, ba, ra = _mix_sockets(orig_align)
            links.new(is_neg.outputs[0], fa)
            links.new(orig_tan_from, aa)
            links.new(neg_orig.outputs["Vector"], ba)

            tan_mix = _new_mix(nodes, "VECTOR", (bx - 160, by - 520))
            tan_mix.label = "基础切线 + 刀路切线混合"
            fm, am, bm, rm = _mix_sockets(tan_mix)
            links.new(aniso_out, fm)
            links.new(ra, am)
            links.new(tangent_out, bm)

            tan_norm = _new_vec_math(nodes, "NORMALIZE", (bx - 60, by - 520))
            links.new(rm, tan_norm.inputs[0])
            links.new(tan_norm.outputs["Vector"], tan_sock)
        else:
            links.new(tangent_out, tan_sock)

    # 3. Roughness — strictly symmetric zero-mean relative modulation:
    #    clamp(base_r * clamp(1.0 + 2.2 * rough_off, 0.35, 1.65), 0.0, 1.0)
    #    Preserves exact mean roughness == base_r for ANY base value or texture map (no upward/downward drift!)
    rough_sock = bsdf.inputs.get("Roughness")
    if rough_sock is not None and rough_off_out is not None:
        orig_rough_from = rough_sock.links[0].from_socket if rough_sock.is_linked else None
        orig_rough_val = float(rough_sock.default_value)
        for lk in list(rough_sock.links):
            links.remove(lk)

        if orig_rough_from is not None:
            base_r_out = orig_rough_from
        else:
            val_r = nodes.new("ShaderNodeValue")
            val_r.label = "基础粗糙度"
            val_r.outputs[0].default_value = orig_rough_val
            val_r.location = (bx - 480, by + 120)
            val_r[NODE_TAG_PROP] = rough_base_role
            base_r_out = val_r.outputs[0]

        off_mul = _new_math(nodes, "MULTIPLY", (bx - 360, by - 40), val1=2.2)
        links.new(rough_off_out, off_mul.inputs[0])
        rel_raw = _new_math(nodes, "ADD", (bx - 260, by - 40), val1=1.0)
        links.new(off_mul.outputs[0], rel_raw.inputs[0])
        rel_hi = _new_math(nodes, "MINIMUM", (bx - 180, by - 40), val1=1.65)
        links.new(rel_raw.outputs[0], rel_hi.inputs[0])
        rel_fac = _new_math(nodes, "MAXIMUM", (bx - 120, by - 40), val1=0.35)
        links.new(rel_hi.outputs[0], rel_fac.inputs[0])

        mul_r = _new_math(nodes, "MULTIPLY", (bx - 40, by + 20), use_clamp=True)
        mul_r.label = "基础粗糙度 × 刀纹微调"
        mul_r[NODE_TAG_PROP] = rough_add_role
        links.new(base_r_out, mul_r.inputs[0])
        links.new(rel_fac.outputs[0], mul_r.inputs[1])
        if rough_gain_out is not None:
            add_rg = _new_math(nodes, "ADD", (bx + 40, by + 20), use_clamp=True)
            add_rg.label = "粗糙度增益叠加"
            links.new(mul_r.outputs[0], add_rg.inputs[0])
            links.new(rough_gain_out, add_rg.inputs[1])
            links.new(add_rg.outputs[0], rough_sock)
        else:
            links.new(mul_r.outputs[0], rough_sock)

    # 4. Anisotropic (Principled) OR Anisotropy (Metallic / Glossy)
    #    Screen blend: 1 - (1 - orig) * (1 - cnc) -> preserves full variation of pre-linked maps without flat clipping!
    aniso_sock = _get_anisotropy_input(bsdf)
    if aniso_sock is not None and aniso_out is not None:
        orig_aniso_from = aniso_sock.links[0].from_socket if aniso_sock.is_linked else None
        orig_aniso_val = float(aniso_sock.default_value)
        for lk in list(aniso_sock.links):
            links.remove(lk)

        one_m_a = _new_math(nodes, "SUBTRACT", (bx - 340, by - 260), use_clamp=True, val0=1.0)
        if orig_aniso_from is not None:
            links.new(orig_aniso_from, one_m_a.inputs[1])
        else:
            one_m_a.inputs[1].default_value = orig_aniso_val

        one_m_b = _new_math(nodes, "SUBTRACT", (bx - 340, by - 380), use_clamp=True, val0=1.0)
        links.new(aniso_out, one_m_b.inputs[1])

        prod_ab = _new_math(nodes, "MULTIPLY", (bx - 220, by - 320))
        links.new(one_m_a.outputs[0], prod_ab.inputs[0])
        links.new(one_m_b.outputs[0], prod_ab.inputs[1])

        scr_a = _new_math(nodes, "SUBTRACT", (bx - 140, by - 320), use_clamp=True, val0=1.0)
        links.new(prod_ab.outputs[0], scr_a.inputs[1])

        cap_a = _new_math(nodes, "MINIMUM", (bx - 60, by - 320), use_clamp=True, val1=0.95)
        cap_a.label = "各向异性滤色叠加"
        cap_a[NODE_TAG_PROP] = aniso_max_role
        links.new(scr_a.outputs[0], cap_a.inputs[0])
        links.new(cap_a.outputs[0], aniso_sock)


def _get_or_create_group_per_normal(nt, bsdf, ng, grp_name, grp_role, norm_socket_name, default_norm_out, extra_input_links, norm_cache, y_offset=0):
    """Reuse one CNC node group for BSDFs sharing the same upstream Normal, or spawn an independent
    group instance when a Mix/Add Shader combines BSDFs with different upstream Normal maps!
    """
    norm_sock = bsdf.inputs.get("Normal")
    orig_norm_from = norm_sock.links[0].from_socket if (norm_sock and norm_sock.is_linked) else None
    cache_key = orig_norm_from if orig_norm_from is not None else "__DEFAULT__"

    if cache_key in norm_cache:
        return norm_cache[cache_key]

    nodes = nt.nodes
    links = nt.links
    bx, by = bsdf.location.x, bsdf.location.y + y_offset

    grp = nodes.new("ShaderNodeGroup")
    grp.node_tree = ng
    grp.name = grp_name
    grp.label = grp_name
    grp.width = 250
    grp.location = (bx - 620, by - 120)
    grp[NODE_TAG_PROP] = grp_role

    links.new(orig_norm_from if orig_norm_from is not None else default_norm_out, grp.inputs[norm_socket_name])
    for src_sock, dst_name in extra_input_links:
        links.new(src_sock, grp.inputs[dst_name])

    norm_cache[cache_key] = grp
    return grp


def _inject_pocket_nodes(mat, obj, scene, df_image=None, kind="POCKET"):
    """Inject the shared `CNC 凹腔刀路法线` network for either POCKET (`_刀路`) or FLAT (`_平面`)."""
    nt = _ensure_material_node_tree(mat)
    nodes = nt.nodes
    links = nt.links
    bsdfs = _find_active_bsdfs(nt)
    primary = bsdfs[0]
    bx, by = primary.location.x, primary.location.y

    is_flat = (kind == "FLAT")
    uv_df_name = UV_FLAT_DF if is_flat else UV_POCKET_DF
    uv_local_name = UV_FLAT_LOCAL if is_flat else UV_POCKET_LOCAL
    img_prefix = "CNC_FLAT_DF_" if is_flat else "CNC_DF_"
    lbl_prefix = "平面" if is_flat else "凹腔"

    uv_df = nodes.new("ShaderNodeUVMap")
    uv_df.uv_map = uv_df_name
    uv_df.label = f"{lbl_prefix}距离场 UV"
    uv_df.location = (bx - 1180, by - 100)
    uv_df[NODE_TAG_PROP] = ROLE_POCKET_DF_UV

    tex_df = nodes.new("ShaderNodeTexImage")
    tex_df.label = f"CNC {lbl_prefix}距离场贴图 (主)"
    tex_df.interpolation = "Cubic"
    tex_df.extension = "EXTEND"
    tex_df.location = (bx - 920, by + 120)
    tex_df[NODE_TAG_PROP] = ROLE_POCKET_DF_IMG
    if df_image is None and obj is not None:
        img_name = obj.cnc_toolpath.flat_df_image_name if is_flat else obj.cnc_toolpath.pocket_df_image_name
        df_image = bpy.data.images.get(img_name) if img_name else bpy.data.images.get(f"{img_prefix}{obj.name}")
    if df_image is not None:
        df_image.alpha_mode = "CHANNEL_PACKED"
        tex_df.image = df_image
    links.new(uv_df.outputs["UV"], tex_df.inputs["Vector"])

    uv_aux_add = _new_vec_math(nodes, "ADD", (bx - 1140, by - 260))
    uv_aux_add.label = "辅助通道 UV (+1/3)"
    uv_aux_add.inputs[1].default_value = (1.0 / 3.0, 0.0, 0.0)
    uv_aux_add[NODE_TAG_PROP] = ROLE_POCKET_DF_UV_AUX
    links.new(uv_df.outputs["UV"], uv_aux_add.inputs[0])

    tex_df_aux = nodes.new("ShaderNodeTexImage")
    tex_df_aux.label = f"CNC {lbl_prefix}距离场贴图 (弧长/遮罩)"
    tex_df_aux.interpolation = "Linear"
    tex_df_aux.extension = "EXTEND"
    tex_df_aux.location = (bx - 920, by - 160)
    tex_df_aux[NODE_TAG_PROP] = ROLE_POCKET_DF_IMG_AUX
    if df_image is not None:
        tex_df_aux.image = df_image
    links.new(uv_aux_add.outputs["Vector"], tex_df_aux.inputs["Vector"])

    uv_core_add = _new_vec_math(nodes, "ADD", (bx - 1140, by - 420))
    uv_core_add.label = "核心通道 UV (+2/3)"
    uv_core_add.inputs[1].default_value = (2.0 / 3.0, 0.0, 0.0)
    uv_core_add[NODE_TAG_PROP] = ROLE_POCKET_DF_UV_CORE
    links.new(uv_df.outputs["UV"], uv_core_add.inputs[0])

    tex_df_core = nodes.new("ShaderNodeTexImage")
    tex_df_core.label = f"CNC {lbl_prefix}距离场贴图 (内部规整核心)"
    tex_df_core.interpolation = "Linear"
    tex_df_core.extension = "EXTEND"
    tex_df_core.location = (bx - 920, by - 360)
    tex_df_core[NODE_TAG_PROP] = ROLE_POCKET_DF_IMG_CORE
    if df_image is not None:
        tex_df_core.image = df_image
    links.new(uv_core_add.outputs["Vector"], tex_df_core.inputs["Vector"])

    uv_local = nodes.new("ShaderNodeUVMap")
    uv_local.uv_map = uv_local_name
    uv_local.label = f"{lbl_prefix}局部平面坐标"
    uv_local.location = (bx - 920, by - 580)
    uv_local[NODE_TAG_PROP] = ROLE_POCKET_LOCAL_UV

    tan_local = nodes.new("ShaderNodeTangent")
    tan_local.direction_type = "UV_MAP"
    tan_local.uv_map = uv_local_name
    tan_local.label = f"{lbl_prefix}局部平面切线"
    tan_local.location = (bx - 920, by - 740)
    tan_local[NODE_TAG_PROP] = ROLE_POCKET_TANGENT

    attr_gcfg = nodes.new("ShaderNodeAttribute")
    attr_gcfg.attribute_name = ATTR_FLAT_GROUP_CFG if is_flat else ATTR_POCKET_GROUP_CFG
    attr_gcfg.label = f"{lbl_prefix}面组独立配置"
    attr_gcfg.location = (bx - 920, by - 900)
    attr_gcfg[NODE_TAG_PROP] = ROLE_POCKET_GROUP_CFG_ATTR

    geom = nodes.new("ShaderNodeNewGeometry")
    geom.location = (bx - 920, by + 340)

    ng = ensure_pocket_node_group()
    extra_links = [
        (tan_local.outputs["Tangent"], "平面U切线"),
        (tex_df.outputs["Color"], "距离场像素"),
        (tex_df.outputs["Alpha"], "距离场核心转角"),
        (tex_df_aux.outputs["Color"], "距离场辅助"),
        (tex_df_aux.outputs["Alpha"], "距离场弧长"),
        (tex_df_core.outputs["Color"], "距离场核心"),
        (tex_df_core.outputs["Alpha"], "距离场核心弧长"),
        (uv_local.outputs["UV"], "局部平面坐标"),
        (attr_gcfg.outputs["Vector"], "面组配置"),
    ]
    norm_cache = {}
    for idx, bsdf in enumerate(bsdfs):
        grp = _get_or_create_group_per_normal(
            nt, bsdf, ng, NG_POCKET_NAME, ROLE_POCKET_GROUP, "基础法线",
            geom.outputs["Normal"], extra_links, norm_cache, y_offset=-idx * 40,
        )
        _apply_pocket_values_to_node(grp, obj, scene, kind=kind)
        _wire_bsdf_outputs(
            nt,
            bsdf,
            normal_out=grp.outputs["法线"],
            rough_off_out=grp.outputs["粗糙度偏移"],
            aniso_out=grp.outputs["各向异性"],
            tangent_out=grp.outputs["切向"],
            rough_base_role=ROLE_POCKET_ROUGH_BASE,
            rough_add_role=ROLE_POCKET_ROUGH_ADD,
            aniso_max_role=ROLE_POCKET_ANISO_MAX,
            y_offset=-idx * 40,
            rough_gain_out=grp.outputs.get("粗糙度增益偏移"),
        )


def _inject_sidewall_nodes(mat, obj):
    """Inject the `CNC 侧壁竖纹法线` v2.3.1 node network into ALL active BSDFs.

    Uses exact World-Space object-transformed `CNC_Sidewall_Axis` attribute (falling back cleanly to
    UV tangent only on legacy un-baked meshes), eliminating all MikkTSpace corner/winding flips!
    """
    nt = _ensure_material_node_tree(mat)
    nodes = nt.nodes
    links = nt.links
    bsdfs = _find_active_bsdfs(nt)
    primary = bsdfs[0]
    bx, by = primary.location.x, primary.location.y

    uv_sw = nodes.new("ShaderNodeUVMap")
    uv_sw.uv_map = UV_SIDEWALL
    uv_sw.label = "侧壁竖纹专用坐标"
    uv_sw.location = (bx - 1220, by - 140)
    uv_sw[NODE_TAG_PROP] = ROLE_SIDEWALL_UV

    # Exact per-island spindle axis in Object Space -> World Space (zero MikkTSpace flips!)
    attr_ax = nodes.new("ShaderNodeAttribute")
    attr_ax.attribute_name = ATTR_SIDEWALL_AXIS
    attr_ax.label = "侧壁刀轴属性"
    attr_ax.location = (bx - 1420, by - 360)
    attr_ax[NODE_TAG_PROP] = ROLE_SIDEWALL_AXIS_ATTR

    xform_ax = nodes.new("ShaderNodeVectorTransform")
    xform_ax.vector_type = "VECTOR"
    xform_ax.convert_from = "OBJECT"
    xform_ax.convert_to = "WORLD"
    xform_ax.label = "刀轴对象→世界空间"
    xform_ax.location = (bx - 1220, by - 360)
    xform_ax[NODE_TAG_PROP] = ROLE_SIDEWALL_AXIS_XFORM
    links.new(attr_ax.outputs["Vector"], xform_ax.inputs["Vector"])

    tan_sw = nodes.new("ShaderNodeTangent")
    tan_sw.direction_type = "UV_MAP"
    tan_sw.uv_map = UV_SIDEWALL
    tan_sw.label = "侧壁刀轴回退切线"
    tan_sw.location = (bx - 1220, by - 560)
    tan_sw[NODE_TAG_PROP] = ROLE_SIDEWALL_TANGENT

    ax_len = _new_vec_math(nodes, "LENGTH", (bx - 1040, by - 280))
    links.new(xform_ax.outputs["Vector"], ax_len.inputs[0])
    ax_ok = _new_math(nodes, "GREATER_THAN", (bx - 900, by - 280), val1=0.001)
    links.new(ax_len.outputs["Value"], ax_ok.inputs[0])

    ax_pick = _new_mix(nodes, "VECTOR", (bx - 900, by - 420))
    fp, ap, bp, rp = _mix_sockets(ax_pick)
    links.new(ax_ok.outputs[0], fp)
    links.new(tan_sw.outputs["Tangent"], ap)
    links.new(xform_ax.outputs["Vector"], bp)

    ax_world = _new_vec_math(nodes, "NORMALIZE", (bx - 760, by - 420))
    links.new(rp, ax_world.inputs[0])

    bev = nodes.new("ShaderNodeBevel")
    bev.samples = 4
    bev.inputs["Radius"].default_value = 0.0
    bev.location = (bx - 940, by + 160)
    bev[NODE_TAG_PROP] = ROLE_SIDEWALL_BEVEL

    ng = ensure_sidewall_node_group()
    extra_links = [
        (uv_sw.outputs["UV"], "专用坐标"),
        (ax_world.outputs["Vector"], "刀轴切线"),
    ]
    norm_cache = {}
    for idx, bsdf in enumerate(bsdfs):
        grp = _get_or_create_group_per_normal(
            nt, bsdf, ng, NG_SIDEWALL_NAME, ROLE_SIDEWALL_GROUP, "法线",
            bev.outputs["Normal"], extra_links, norm_cache, y_offset=-idx * 40,
        )
        _apply_sidewall_values_to_node(grp, obj)
        _wire_bsdf_outputs(
            nt,
            bsdf,
            normal_out=grp.outputs["法线"],
            rough_off_out=grp.outputs["粗糙度偏移"],
            aniso_out=grp.outputs["各向异性"],
            tangent_out=grp.outputs["切向"],
            rough_base_role=ROLE_SIDEWALL_ROUGH_BASE,
            rough_add_role=ROLE_SIDEWALL_ROUGH_ADD,
            aniso_max_role=ROLE_SIDEWALL_ANISO_MAX,
            y_offset=-idx * 40,
            rough_gain_out=grp.outputs.get("粗糙度增益偏移"),
        )


def _inject_fillet_nodes(mat, obj):
    """Inject the `CNC 圆角刀路法线` v2.2 node network into ALL active BSDFs (preserving per-BSDF Normal trees)."""
    nt = _ensure_material_node_tree(mat)
    nodes = nt.nodes
    links = nt.links
    bsdfs = _find_active_bsdfs(nt)
    primary = bsdfs[0]
    bx, by = primary.location.x, primary.location.y

    uv_fl = nodes.new("ShaderNodeUVMap")
    uv_fl.uv_map = UV_FILLET
    uv_fl.label = "圆角专用坐标"
    uv_fl.location = (bx - 940, by - 140)
    uv_fl[NODE_TAG_PROP] = ROLE_FILLET_UV

    tan_fl = nodes.new("ShaderNodeTangent")
    tan_fl.direction_type = "UV_MAP"
    tan_fl.uv_map = UV_FILLET
    tan_fl.label = "圆角走刀方向切线"
    tan_fl.location = (bx - 940, by - 360)
    tan_fl[NODE_TAG_PROP] = ROLE_FILLET_TANGENT

    geom = nodes.new("ShaderNodeNewGeometry")
    geom.location = (bx - 940, by + 160)

    ng = ensure_fillet_node_group()
    extra_links = [
        (uv_fl.outputs["UV"], "专用坐标"),
        (tan_fl.outputs["Tangent"], "圆角切线"),
    ]
    norm_cache = {}
    for idx, bsdf in enumerate(bsdfs):
        grp = _get_or_create_group_per_normal(
            nt, bsdf, ng, NG_FILLET_NAME, ROLE_FILLET_GROUP, "基础法线",
            geom.outputs["Normal"], extra_links, norm_cache, y_offset=-idx * 40,
        )
        _apply_fillet_values_to_node(grp, obj)
        _wire_bsdf_outputs(
            nt,
            bsdf,
            normal_out=grp.outputs["法线"],
            rough_off_out=grp.outputs["粗糙度偏移"],
            aniso_out=grp.outputs["各向异性"],
            tangent_out=grp.outputs["切向"],
            rough_base_role=ROLE_FILLET_ROUGH_BASE,
            rough_add_role=ROLE_FILLET_ROUGH_ADD,
            aniso_max_role=ROLE_FILLET_ANISO_MAX,
            y_offset=-idx * 40,
            rough_gain_out=grp.outputs.get("粗糙度增益偏移"),
        )


def _inject_chamfer_nodes(mat, obj):
    """Inject the `CNC 倒角刀路法线` v2.2 node network into ALL active BSDFs (preserving per-BSDF Normal trees)."""
    nt = _ensure_material_node_tree(mat)
    nodes = nt.nodes
    links = nt.links
    bsdfs = _find_active_bsdfs(nt)
    primary = bsdfs[0]
    bx, by = primary.location.x, primary.location.y

    uv_ch = nodes.new("ShaderNodeUVMap")
    uv_ch.uv_map = UV_CHAMFER
    uv_ch.label = "倒角专用坐标"
    uv_ch.location = (bx - 940, by - 140)
    uv_ch[NODE_TAG_PROP] = ROLE_CHAMFER_UV

    tan_ch = nodes.new("ShaderNodeTangent")
    tan_ch.direction_type = "UV_MAP"
    tan_ch.uv_map = UV_CHAMFER
    tan_ch.label = "倒角走刀方向切线"
    tan_ch.location = (bx - 940, by - 360)
    tan_ch[NODE_TAG_PROP] = ROLE_CHAMFER_TANGENT

    geom = nodes.new("ShaderNodeNewGeometry")
    geom.location = (bx - 940, by + 160)

    ng = ensure_chamfer_node_group()
    extra_links = [
        (uv_ch.outputs["UV"], "专用坐标"),
        (tan_ch.outputs["Tangent"], "倒角切线"),
    ]
    norm_cache = {}
    for idx, bsdf in enumerate(bsdfs):
        grp = _get_or_create_group_per_normal(
            nt, bsdf, ng, NG_CHAMFER_NAME, ROLE_CHAMFER_GROUP, "基础法线",
            geom.outputs["Normal"], extra_links, norm_cache, y_offset=-idx * 40,
        )
        _apply_chamfer_values_to_node(grp, obj)
        _wire_bsdf_outputs(
            nt,
            bsdf,
            normal_out=grp.outputs["法线"],
            rough_off_out=grp.outputs["粗糙度偏移"],
            aniso_out=grp.outputs["各向异性"],
            tangent_out=grp.outputs["切向"],
            rough_base_role=ROLE_CHAMFER_ROUGH_BASE,
            rough_add_role=ROLE_CHAMFER_ROUGH_ADD,
            aniso_max_role=ROLE_CHAMFER_ANISO_MAX,
            y_offset=-idx * 40,
            rough_gain_out=grp.outputs.get("粗糙度增益偏移"),
        )


def _inject_decorative_nodes(mat, obj):
    """Inject the `CNC 装饰面刀路法线` v2.4 node network into ALL active BSDFs (zero MikkTSpace flips)."""
    nt = _ensure_material_node_tree(mat)
    nodes = nt.nodes
    links = nt.links
    bsdfs = _find_active_bsdfs(nt)
    primary = bsdfs[0]
    bx, by = primary.location.x, primary.location.y

    uv_dec = nodes.new("ShaderNodeUVMap")
    uv_dec.uv_map = UV_DECORATIVE
    uv_dec.label = "装饰面专用坐标"
    uv_dec.location = (bx - 1220, by - 140)
    uv_dec[NODE_TAG_PROP] = ROLE_DECORATIVE_UV

    attr_u = nodes.new("ShaderNodeAttribute")
    attr_u.attribute_name = ATTR_DECORATIVE_U
    attr_u.label = "装饰面U方向属性"
    attr_u.location = (bx - 1420, by - 360)
    attr_u[NODE_TAG_PROP] = ROLE_DECORATIVE_U_ATTR

    xform_u = nodes.new("ShaderNodeVectorTransform")
    xform_u.vector_type = "VECTOR"
    xform_u.convert_from = "OBJECT"
    xform_u.convert_to = "WORLD"
    xform_u.label = "U方向对象→世界空间"
    xform_u.location = (bx - 1220, by - 360)
    xform_u[NODE_TAG_PROP] = ROLE_DECORATIVE_U_XFORM
    links.new(attr_u.outputs["Vector"], xform_u.inputs["Vector"])

    tan_dec = nodes.new("ShaderNodeTangent")
    tan_dec.direction_type = "UV_MAP"
    tan_dec.uv_map = UV_DECORATIVE
    tan_dec.label = "装饰面回退切线"
    tan_dec.location = (bx - 1220, by - 560)
    tan_dec[NODE_TAG_PROP] = ROLE_DECORATIVE_TANGENT

    u_len = _new_vec_math(nodes, "LENGTH", (bx - 1040, by - 280))
    links.new(xform_u.outputs["Vector"], u_len.inputs[0])
    u_ok = _new_math(nodes, "GREATER_THAN", (bx - 900, by - 280), val1=0.001)
    links.new(u_len.outputs["Value"], u_ok.inputs[0])

    u_pick = _new_mix(nodes, "VECTOR", (bx - 900, by - 420))
    fp, ap, bp, rp = _mix_sockets(u_pick)
    links.new(u_ok.outputs[0], fp)
    links.new(tan_dec.outputs["Tangent"], ap)
    links.new(xform_u.outputs["Vector"], bp)

    u_world = _new_vec_math(nodes, "NORMALIZE", (bx - 760, by - 420))
    links.new(rp, u_world.inputs[0])

    geom = nodes.new("ShaderNodeNewGeometry")
    geom.location = (bx - 940, by + 160)

    ng = ensure_decorative_node_group()
    extra_links = [
        (u_world.outputs["Vector"], "平面U切线"),
        (uv_dec.outputs["UV"], "专用坐标"),
    ]
    norm_cache = {}
    for idx, bsdf in enumerate(bsdfs):
        grp = _get_or_create_group_per_normal(
            nt, bsdf, ng, NG_DECORATIVE_NAME, ROLE_DECORATIVE_GROUP, "基础法线",
            geom.outputs["Normal"], extra_links, norm_cache, y_offset=-idx * 40,
        )
        _apply_decorative_values_to_node(grp, obj)
        _wire_bsdf_outputs(
            nt,
            bsdf,
            normal_out=grp.outputs["法线"],
            rough_off_out=grp.outputs["粗糙度偏移"],
            aniso_out=grp.outputs["各向异性"],
            tangent_out=grp.outputs["切向"],
            rough_base_role=ROLE_DECORATIVE_ROUGH_BASE,
            rough_add_role=ROLE_DECORATIVE_ROUGH_ADD,
            aniso_max_role=ROLE_DECORATIVE_ANISO_MAX,
            y_offset=-idx * 40,
        )


def _set_input_if_exists(node, name, val):
    sock = node.inputs.get(name)
    if sock is not None:
        sock.default_value = val


def _apply_pocket_values_to_node(grp_node, obj, scene=None, kind="POCKET"):
    """Push per-object planar settings (either POCKET or FLAT) onto the shared planar node group."""
    if grp_node is None or obj is None or not hasattr(obj, "cnc_toolpath"):
        return
    op = obj.cnc_toolpath
    if kind == "FLAT":
        _set_input_if_exists(grp_node, "刀路间距 (毫米)", op.flat_stepover_mm)
        _set_input_if_exists(grp_node, "残留峰高 (微米)", op.flat_scallop_height_um)
        _set_input_if_exists(grp_node, "法线强度", op.flat_normal_strength)
        _set_input_if_exists(grp_node, "刀具截面圆钝度", op.flat_cutter_bluntness)
        _set_input_if_exists(grp_node, "刀纹写实度", op.flat_realism)
        _set_input_if_exists(grp_node, "刀纹各向异性", op.flat_anisotropy)
        _set_input_if_exists(grp_node, "底刃进给弧纹", op.flat_feed_arc_strength)
        _set_input_if_exists(grp_node, "进给/转速比 (毫米/齿)", op.flat_feed_per_tooth_mm)
        _set_input_if_exists(grp_node, "交汇接刀痕", op.flat_junction_mark_strength)
        _set_input_if_exists(grp_node, "凹腔模式", POCKET_MODE_INDEX.get(op.flat_mode, 0.0))
        _set_input_if_exists(grp_node, "走刀顺序", CUTTING_ORDER_INDEX.get(op.flat_cutting_order, 0.0))
        _set_input_if_exists(grp_node, "外圈精修刀数", float(op.flat_outer_finish_passes))
        _set_input_if_exists(grp_node, "粗糙度增益", op.flat_roughness_gain)
        _set_input_if_exists(grp_node, "粗糙度增益权重", op.flat_roughness_gain_weight)
        _set_input_if_exists(grp_node, "方向角度 (度)", op.flat_parallel_angle)
        _set_input_if_exists(grp_node, "中心 X 偏移 (毫米)", op.flat_spiral_offset_x)
        _set_input_if_exists(grp_node, "中心 Y 偏移 (毫米)", op.flat_spiral_offset_y)
        _set_input_if_exists(grp_node, "刀具直径 (毫米)", op.flat_cutter_diameter_mm)
        _set_input_if_exists(grp_node, "每转进给 (毫米)", op.flat_feed_pitch_mm)
        _set_input_if_exists(grp_node, "后刀面交叉", op.flat_trailing_crosshatch)
    else:
        _set_input_if_exists(grp_node, "刀路间距 (毫米)", op.stepover_mm)
        _set_input_if_exists(grp_node, "残留峰高 (微米)", op.scallop_height_um)
        _set_input_if_exists(grp_node, "法线强度", op.normal_strength)
        _set_input_if_exists(grp_node, "刀具截面圆钝度", op.cutter_bluntness)
        _set_input_if_exists(grp_node, "刀纹写实度", op.realism)
        _set_input_if_exists(grp_node, "刀纹各向异性", op.pocket_anisotropy)
        _set_input_if_exists(grp_node, "底刃进给弧纹", op.feed_arc_strength)
        _set_input_if_exists(grp_node, "进给/转速比 (毫米/齿)", op.feed_per_tooth_mm)
        _set_input_if_exists(grp_node, "交汇接刀痕", op.junction_mark_strength)
        _set_input_if_exists(grp_node, "凹腔模式", POCKET_MODE_INDEX.get(op.pocket_mode, 0.0))
        _set_input_if_exists(grp_node, "走刀顺序", CUTTING_ORDER_INDEX.get(op.cutting_order, 0.0))
        _set_input_if_exists(grp_node, "外圈精修刀数", float(op.outer_finish_passes))
        _set_input_if_exists(grp_node, "粗糙度增益", op.roughness_gain)
        _set_input_if_exists(grp_node, "粗糙度增益权重", op.roughness_gain_weight)
        _set_input_if_exists(grp_node, "方向角度 (度)", op.parallel_angle)
        _set_input_if_exists(grp_node, "中心 X 偏移 (毫米)", op.spiral_offset_x)
        _set_input_if_exists(grp_node, "中心 Y 偏移 (毫米)", op.spiral_offset_y)
        _set_input_if_exists(grp_node, "刀具直径 (毫米)", op.cutter_diameter_mm)
        _set_input_if_exists(grp_node, "每转进给 (毫米)", op.feed_pitch_mm)
        _set_input_if_exists(grp_node, "后刀面交叉", op.trailing_crosshatch)


def _apply_sidewall_values_to_node(grp_node, obj):
    if grp_node is None or obj is None or not hasattr(obj, "cnc_toolpath"):
        return
    op = obj.cnc_toolpath
    _set_input_if_exists(grp_node, "宏观条带宽度 (毫米)", op.macro_band_width_mm)
    _set_input_if_exists(grp_node, "分面法线偏转 (度)", op.facet_deflection_deg)
    _set_input_if_exists(grp_node, "微观刃纹间距 (毫米)", op.fine_flute_spacing_mm)
    _set_input_if_exists(grp_node, "微观刃纹高度 (微米)", op.fine_flute_height_um)
    _set_input_if_exists(grp_node, "竖纹强度", op.sidewall_strength)
    _set_input_if_exists(grp_node, "竖纹反光强化", op.sidewall_reflect_boost)
    _set_input_if_exists(grp_node, "层切步距 (毫米)", op.stepdown_mm)
    _set_input_if_exists(grp_node, "层切痕强度", op.stepdown_strength)
    _set_input_if_exists(grp_node, "刀刃螺旋角 (度)", op.flute_helix_deg)
    _set_input_if_exists(grp_node, "粗糙度增益", op.sidewall_roughness_gain)
    _set_input_if_exists(grp_node, "粗糙度增益权重", op.sidewall_roughness_gain_weight)


def _apply_fillet_values_to_node(grp_node, obj):
    if grp_node is None or obj is None or not hasattr(obj, "cnc_toolpath"):
        return
    op = obj.cnc_toolpath
    _set_input_if_exists(grp_node, "圆角模式", FILLET_MODE_INDEX.get(op.fillet_mode, 0.0))
    _set_input_if_exists(grp_node, "方向交换", 1.0 if op.fillet_swap_uv else 0.0)
    _set_input_if_exists(grp_node, "圆角步距 (毫米)", op.fillet_stepover_mm)
    _set_input_if_exists(grp_node, "球刀峰高 (微米)", op.fillet_scallop_um)
    _set_input_if_exists(grp_node, "截面圆钝度", op.fillet_bluntness)
    _set_input_if_exists(grp_node, "进给微纹强度", op.fillet_feed_strength)
    _set_input_if_exists(grp_node, "进给/转速比 (毫米/齿)", op.fillet_feed_pitch_mm)
    _set_input_if_exists(grp_node, "法线强度", op.fillet_normal_strength)
    _set_input_if_exists(grp_node, "各向异性", op.fillet_anisotropy)
    _set_input_if_exists(grp_node, "粗糙度增益", op.fillet_roughness_gain)
    _set_input_if_exists(grp_node, "粗糙度增益权重", op.fillet_roughness_gain_weight)


def _apply_chamfer_values_to_node(grp_node, obj):
    if grp_node is None or obj is None or not hasattr(obj, "cnc_toolpath"):
        return
    op = obj.cnc_toolpath
    _set_input_if_exists(grp_node, "倒角模式", CHAMFER_MODE_INDEX.get(op.chamfer_mode, 0.0))
    _set_input_if_exists(grp_node, "斜纹翻转", 1.0 if op.chamfer_flip_angle else 0.0)
    _set_input_if_exists(grp_node, "倒角步距 (毫米)", op.chamfer_stepover_mm)
    _set_input_if_exists(grp_node, "每齿斜纹间距 (毫米)", op.chamfer_flute_spacing_mm)
    _set_input_if_exists(grp_node, "斜纹峰高 (微米)", op.chamfer_flute_height_um)
    _set_input_if_exists(grp_node, "刃纹螺旋角 (度)", op.chamfer_helix_deg)
    _set_input_if_exists(grp_node, "纵向刃纹强度", op.chamfer_edge_groove)
    _set_input_if_exists(grp_node, "法线强度", op.chamfer_normal_strength)
    _set_input_if_exists(grp_node, "各向异性", op.chamfer_anisotropy)
    _set_input_if_exists(grp_node, "粗糙度增益", op.chamfer_roughness_gain)
    _set_input_if_exists(grp_node, "粗糙度增益权重", op.chamfer_roughness_gain_weight)


def _apply_decorative_values_to_node(grp_node, obj):
    if grp_node is None or obj is None or not hasattr(obj, "cnc_toolpath"):
        return
    op = obj.cnc_toolpath
    _set_input_if_exists(grp_node, "装饰模式", DECORATIVE_MODE_INDEX.get(op.decorative_mode, 0.0))
    _set_input_if_exists(grp_node, "环形排布", 1.0 if op.decorative_circular else 0.0)
    _set_input_if_exists(grp_node, "纹路角度 (度)", op.decorative_angle)
    _set_input_if_exists(grp_node, "中心 X 偏移 (毫米)", op.decorative_offset_x)
    _set_input_if_exists(grp_node, "中心 Y 偏移 (毫米)", op.decorative_offset_y)
    _set_input_if_exists(grp_node, "图案尺寸 (毫米)", op.decorative_pattern_size_mm)
    _set_input_if_exists(grp_node, "重叠/振幅/曲率", op.decorative_overlap)
    _set_input_if_exists(grp_node, "交错相位", op.decorative_phase_shift)
    _set_input_if_exists(grp_node, "放射倾角 (度)", op.decorative_swirl_angle)
    _set_input_if_exists(grp_node, "微槽间距 (毫米)", op.decorative_groove_pitch_mm)
    _set_input_if_exists(grp_node, "纹路深度 (微米)", op.decorative_relief_um)
    _set_input_if_exists(grp_node, "法线强度", op.decorative_normal_strength)
    _set_input_if_exists(grp_node, "装饰各向异性", op.decorative_anisotropy)
    _set_input_if_exists(grp_node, "光影反差", op.decorative_contrast)


def is_any_cnc_material(mat):
    return (
        is_pocket_material(mat)
        or is_flat_material(mat)
        or is_decorative_material(mat)
        or is_sidewall_material(mat)
        or is_fillet_material(mat)
        or is_chamfer_material(mat)
    )


def _material_used_by_other_object(mat, obj):
    if mat is None or mat.users == 0:
        return False
    for other in bpy.data.objects:
        if other == obj or other.type != "MESH" or other.data == obj.data:
            continue
        if any(s.material == mat for s in other.material_slots):
            return True
    return False


def _ensure_unique_object_slot_material(obj, slot):
    """Ensure a CNC derived material on obj is NOT shared with another mesh object (e.g. after Shift+D)."""
    m = slot.material
    if m is None:
        return None
    if _material_used_by_other_object(m, obj):
        m_copy = m.copy()
        m_copy[PROP_OWNER_OBJ] = obj.name
        slot.material = m_copy
        return m_copy
    if not m.get(PROP_OWNER_OBJ):
        m[PROP_OWNER_OBJ] = obj.name
    return m


def get_or_create_derived_material(obj, base_mat, kind, scene, df_image=None):
    suffix_map = {
        "POCKET": POCKET_MAT_SUFFIX,
        "FLAT": FLAT_MAT_SUFFIX,
        "DECORATIVE": DECORATIVE_MAT_SUFFIX,
        "SIDEWALL": SIDEWALL_MAT_SUFFIX,
        "FILLET": FILLET_MAT_SUFFIX,
        "CHAMFER": CHAMFER_MAT_SUFFIX,
    }
    suffix = suffix_map.get(kind, POCKET_MAT_SUFFIX)

    for slot in obj.material_slots:
        m = slot.material
        if m is None:
            continue
        if m.get(PROP_MAT_KIND) == kind and m.get(PROP_BASE_MAT) == base_mat.name:
            m = _ensure_unique_object_slot_material(obj, slot)
            if m is not None:
                m[PROP_OWNER_OBJ] = obj.name
                return m

    clean_name = f"{base_mat.name}{suffix}"
    existing = bpy.data.materials.get(clean_name)
    if existing is not None:
        owner = existing.get(PROP_OWNER_OBJ)
        used_by_other = _material_used_by_other_object(existing, obj)
        if owner == obj.name and not used_by_other:
            return existing
        if not used_by_other and existing.get(PROP_BASE_MAT, base_mat.name) == base_mat.name:
            mat = existing
        else:
            mat = bpy.data.materials.new(name=f"{clean_name}_{obj.name}")
    else:
        mat = bpy.data.materials.new(name=clean_name)

    mat[PROP_MAT_KIND] = kind
    mat[PROP_BASE_MAT] = base_mat.name
    mat[PROP_OWNER_OBJ] = obj.name

    sync_derived_material(mat, obj, scene, df_image=df_image)
    return mat


def sync_derived_material(mat, obj, scene, df_image=None):
    kind = mat.get(PROP_MAT_KIND)
    if kind is None:
        if is_pocket_material(mat):
            kind = "POCKET"
        elif is_flat_material(mat):
            kind = "FLAT"
        elif is_decorative_material(mat):
            kind = "DECORATIVE"
        elif is_sidewall_material(mat):
            kind = "SIDEWALL"
        elif is_fillet_material(mat):
            kind = "FILLET"
        elif is_chamfer_material(mat):
            kind = "CHAMFER"
        else:
            return False
        mat[PROP_MAT_KIND] = kind

    base_mat = get_base_material(mat)
    if base_mat is None or base_mat == mat:
        return False
    mat[PROP_BASE_MAT] = base_mat.name
    if obj is not None:
        mat[PROP_OWNER_OBJ] = obj.name

    _copy_node_tree_from_base(base_mat, mat)
    if kind == "POCKET":
        _inject_pocket_nodes(mat, obj, scene, df_image=df_image, kind="POCKET")
    elif kind == "FLAT":
        _inject_pocket_nodes(mat, obj, scene, df_image=df_image, kind="FLAT")
    elif kind == "DECORATIVE":
        _inject_decorative_nodes(mat, obj)
    elif kind == "SIDEWALL":
        _inject_sidewall_nodes(mat, obj)
    elif kind == "FILLET":
        _inject_fillet_nodes(mat, obj)
    elif kind == "CHAMFER":
        _inject_chamfer_nodes(mat, obj)
    return True


def _update_planar_material_image(obj, df_image, scene, kind="POCKET"):
    if obj is None or obj.type != "MESH":
        return
    is_flat = (kind == "FLAT")
    pred = is_flat_material if is_flat else is_pocket_material
    for slot in obj.material_slots:
        if not pred(slot.material):
            continue
        m = _ensure_unique_object_slot_material(obj, slot)
        nt = _ensure_material_node_tree(m)
        tex = _find_tagged_node(nt, ROLE_POCKET_DF_IMG)
        tex_aux = _find_tagged_node(nt, ROLE_POCKET_DF_IMG_AUX)
        tex_core = _find_tagged_node(nt, ROLE_POCKET_DF_IMG_CORE)
        attr_gcfg = _find_tagged_node(nt, ROLE_POCKET_GROUP_CFG_ATTR)
        grps = _find_all_tagged_nodes(nt, ROLE_POCKET_GROUP)
        tan = _find_tagged_node(nt, ROLE_POCKET_TANGENT)
        has_v251_links = bool(grps) and all(
            g.inputs.get("距离场辅助") is not None
            and g.inputs["距离场辅助"].is_linked
            and g.inputs.get("距离场弧长") is not None
            and g.inputs["距离场弧长"].is_linked
            and g.inputs.get("距离场核心") is not None
            and g.inputs["距离场核心"].is_linked
            and g.inputs.get("距离场核心弧长") is not None
            and g.inputs["距离场核心弧长"].is_linked
            and g.inputs.get("面组配置") is not None
            and g.inputs["面组配置"].is_linked
            and g.outputs.get("粗糙度增益偏移") is not None
            and g.outputs["粗糙度增益偏移"].is_linked
            for g in grps
        )
        if tex is None or tex_aux is None or tex_core is None or attr_gcfg is None or not grps or tan is None or not has_v251_links:
            sync_derived_material(m, obj, scene, df_image=df_image)
        else:
            if df_image is not None:
                df_image.alpha_mode = "CHANNEL_PACKED"
                tex.image = df_image
                tex_aux.image = df_image
                tex_core.image = df_image
            for g in grps:
                _apply_pocket_values_to_node(g, obj, scene, kind=kind)


def update_pocket_material_image(obj, df_image, scene):
    _update_planar_material_image(obj, df_image, scene, kind="POCKET")


def update_flat_material_image(obj, df_image, scene):
    _update_planar_material_image(obj, df_image, scene, kind="FLAT")


def push_object_pocket_params(obj, scene=None):
    if obj is None or obj.type != "MESH":
        return
    sync_object_group_cfg_attribute(obj, kind="POCKET")
    for slot in obj.material_slots:
        if not is_pocket_material(slot.material):
            continue
        m = _ensure_unique_object_slot_material(obj, slot)
        nt = _ensure_material_node_tree(m)
        grps = _find_all_tagged_nodes(nt, ROLE_POCKET_GROUP)
        if (
            not grps
            or _find_tagged_node(nt, ROLE_POCKET_DF_IMG_CORE) is None
            or _find_tagged_node(nt, ROLE_POCKET_GROUP_CFG_ATTR) is None
        ):
            sync_derived_material(m, obj, scene)
            continue
        for grp in grps:
            _apply_pocket_values_to_node(grp, obj, scene, kind="POCKET")


def push_object_flat_params(obj, scene=None):
    if obj is None or obj.type != "MESH":
        return
    sync_object_group_cfg_attribute(obj, kind="FLAT")
    for slot in obj.material_slots:
        if not is_flat_material(slot.material):
            continue
        m = _ensure_unique_object_slot_material(obj, slot)
        nt = _ensure_material_node_tree(m)
        grps = _find_all_tagged_nodes(nt, ROLE_POCKET_GROUP)
        if (
            not grps
            or _find_tagged_node(nt, ROLE_POCKET_DF_IMG_CORE) is None
            or _find_tagged_node(nt, ROLE_POCKET_GROUP_CFG_ATTR) is None
        ):
            sync_derived_material(m, obj, scene)
            continue
        for grp in grps:
            _apply_pocket_values_to_node(grp, obj, scene, kind="FLAT")


def push_object_sidewall_params(obj):
    if obj is None or obj.type != "MESH":
        return
    for slot in obj.material_slots:
        if not is_sidewall_material(slot.material):
            continue
        m = _ensure_unique_object_slot_material(obj, slot)
        nt = _ensure_material_node_tree(m)
        grps = _find_all_tagged_nodes(nt, ROLE_SIDEWALL_GROUP)
        need_sync = (
            _find_tagged_node(nt, ROLE_SIDEWALL_AXIS_ATTR) is None
            or not grps
            or any(g.outputs.get("粗糙度增益偏移") is None or not g.outputs["粗糙度增益偏移"].is_linked for g in grps)
        )
        if need_sync:
            sync_derived_material(m, obj, scene=None)
            continue
        for grp in grps:
            _apply_sidewall_values_to_node(grp, obj)


def push_object_fillet_params(obj):
    if obj is None or obj.type != "MESH":
        return
    for slot in obj.material_slots:
        if not is_fillet_material(slot.material):
            continue
        m = _ensure_unique_object_slot_material(obj, slot)
        nt = _ensure_material_node_tree(m)
        grps = _find_all_tagged_nodes(nt, ROLE_FILLET_GROUP)
        if not grps or any(g.outputs.get("粗糙度增益偏移") is None or not g.outputs["粗糙度增益偏移"].is_linked for g in grps):
            sync_derived_material(m, obj, scene=None)
            continue
        for grp in grps:
            _apply_fillet_values_to_node(grp, obj)


def push_object_chamfer_params(obj):
    if obj is None or obj.type != "MESH":
        return
    for slot in obj.material_slots:
        if not is_chamfer_material(slot.material):
            continue
        m = _ensure_unique_object_slot_material(obj, slot)
        nt = _ensure_material_node_tree(m)
        grps = _find_all_tagged_nodes(nt, ROLE_CHAMFER_GROUP)
        if not grps or any(g.outputs.get("粗糙度增益偏移") is None or not g.outputs["粗糙度增益偏移"].is_linked for g in grps):
            sync_derived_material(m, obj, scene=None)
            continue
        for grp in grps:
            _apply_chamfer_values_to_node(grp, obj)


def push_object_decorative_params(obj):
    if obj is None or obj.type != "MESH":
        return
    for slot in obj.material_slots:
        if not is_decorative_material(slot.material):
            continue
        m = _ensure_unique_object_slot_material(obj, slot)
        nt = _ensure_material_node_tree(m)
        if _find_tagged_node(nt, ROLE_DECORATIVE_GROUP) is None:
            sync_derived_material(m, obj, scene=None)
            continue
        for grp in _find_all_tagged_nodes(nt, ROLE_DECORATIVE_GROUP):
            _apply_decorative_values_to_node(grp, obj)


def push_all_object_params(obj, scene=None):
    push_object_pocket_params(obj, scene)
    push_object_flat_params(obj, scene)
    push_object_decorative_params(obj)
    push_object_sidewall_params(obj)
    push_object_fillet_params(obj)
    push_object_chamfer_params(obj)
