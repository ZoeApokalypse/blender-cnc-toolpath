# SPDX-License-Identifier: GPL-3.0-or-later
"""CNC Toolpath Generator (CNC 刀路生成器) v2.2.0 for Blender 5.2 LTS."""

bl_info = {
    "name": "CNC Toolpath Generator (CNC 刀路)",
    "author": "CNC Toolpath v2.2",
    "version": (2, 2, 0),
    "blender": (5, 2, 0),
    "location": "View3D > Sidebar (N) > CNC Toolpath",
    "description": "Physically grounded CNC toolmark shader & geometry generator for Pockets, Sidewalls, Fillets, and Chamfers (EN/ZH/JA)",
    "category": "Material",
}

import bpy
from bpy.props import PointerProperty

from . import operators, properties, translations, ui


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
