# SPDX-License-Identifier: GPL-3.0-or-later
"""CNC Toolpath Generator (CNC 刀路生成器) v2.5.1 for Blender 5.2 LTS."""

bl_info = {
    "name": "CNC Toolpath Generator (CNC 刀路)",
    "author": "CNC Toolpath v2.5",
    "version": (2, 5, 1),
    "blender": (5, 2, 0),
    "location": "View3D > Sidebar (N) > CNC Toolpath",
    "description": "Per-object & per-linked-flat-face-group CNC & horological toolmark generator with CAM Constant-Corner-Radius, Inside-Out/Outside-In cutting order, continuous corner feed arcs, and blade-vs-ridge roughness gain (EN/ZH/JA)",
    "category": "Material",
}

import importlib

if "bpy" in locals():
    for _mod in (
        "constants",
        "translations",
        "geometry_pocket",
        "geometry_decorative",
        "geometry_sidewall",
        "geometry_ribbon",
        "geometry_fillet",
        "geometry_chamfer",
        "shaders_decorative",
        "shaders",
        "presets",
        "properties",
        "operators",
        "ui",
    ):
        if _mod in locals():
            importlib.reload(locals()[_mod])

import bpy
from bpy.props import PointerProperty

from . import (
    constants,
    geometry_chamfer,
    geometry_decorative,
    geometry_fillet,
    geometry_pocket,
    geometry_ribbon,
    geometry_sidewall,
    operators,
    presets,
    properties,
    shaders,
    shaders_decorative,
    translations,
    ui,
)


ALL_CLASSES = (
    *properties.CLASSES,
    *operators.CLASSES,
    *ui.CLASSES,
)


def register():
    translations.register_translations()
    for cls in ALL_CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.cnc_toolpath = PointerProperty(type=properties.CNCToolpathSceneSettings)
    bpy.types.Object.cnc_toolpath = PointerProperty(type=properties.CNCToolpathObjectSettings)


def unregister():
    if hasattr(bpy.types.Object, "cnc_toolpath"):
        del bpy.types.Object.cnc_toolpath
    if hasattr(bpy.types.Scene, "cnc_toolpath"):
        del bpy.types.Scene.cnc_toolpath
    for cls in reversed(ALL_CLASSES):
        bpy.utils.unregister_class(cls)
    translations.unregister_translations()


if __name__ == "__main__":
    register()
