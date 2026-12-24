# SPDX-License-Identifier: GPL-3.0-or-later
"""CNC 刀路生成器 (CNC Toolpath Generator) for Blender 5.2 LTS."""

bl_info = {
    "name": "CNC 刀路 (CNC Toolpath Generator)",
    "author": "CNC Toolpath v2.1",
    "version": (2, 1, 0),
    "blender": (5, 2, 0),
    "location": "View3D > Sidebar (N) > CNC 刀路",
    "description": "基于 2D 边界距离场、真实次摆线底刃弧纹、切向各向异性反光与连续侧壁弧长坐标的 CNC 铣削刀纹材质生成器",
    "category": "Material",
}

import bpy
from bpy.props import PointerProperty

from . import operators, properties, ui


ALL_CLASSES = (
    *properties.CLASSES,
    *operators.CLASSES,
    *ui.CLASSES,
)


def register():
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


if __name__ == "__main__":
    register()
