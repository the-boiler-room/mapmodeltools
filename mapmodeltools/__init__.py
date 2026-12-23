"""MapModelTools: Kingpin / Quake 2 bidirectional Blender add-on & standalone CLI suite.

Includes:
  - Blender Add-on / Extension (Blender 3.6 - 4.3+):
      * File -> Export -> Kingpin / Quake 2 (.map) [blend2map]
      * File -> Import -> Kingpin / Quake 2 (.map)
      * File -> Import -> Kingpin / Quake 2 (.bsp) [IBSP v38 & KPX QBSP v38]
      * 3D View 'MapModelTools' sidebar & Material Kingpin/Q2 flags panel
  - Standalone CLI tools:
      * blend2map, obj2map, map2obj, bsp2obj, mapmodeltools
"""
from __future__ import annotations

__version__ = "0.1.0"

bl_info = {
    "name": "MapModelTools (Kingpin / Quake 2 .map & .bsp Suite)",
    "author": "The Boiler Room",
    "version": (0, 1, 0),
    "blender": (3, 6, 0),
    "location": "File > Import / Export > Kingpin / Quake 2 (.map / .bsp) | 3D View > Sidebar > MapModelTools",
    "description": "Export clean Valve-220 .map brushes and import Kingpin/Quake 2 .map & .bsp levels with exact UVs, Phong smoothing, and engine flags.",
    "doc_url": "https://github.com/the-boiler-room/mapmodeltools",
    "tracker_url": "https://github.com/the-boiler-room/mapmodeltools/issues",
    "category": "Import-Export",
}


def register() -> None:
    from .blender_addon import register as _reg

    _reg()


def unregister() -> None:
    from .blender_addon import unregister as _unreg

    _unreg()
