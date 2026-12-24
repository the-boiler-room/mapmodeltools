"""Zero-overhead Blender 3.6-4.3+ GPU viewport overlay for TrenchBroom entity bounds and target link arrows."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import bpy
import gpu
from gpu_extras.batch import batch_for_shader
from mathutils import Vector

from ..entity_defs import get_entity_def
from .utils import (
    get_obj_classname,
    get_obj_kv_dict,
    get_scene_extra_fgd,
    get_scene_game,
    quake_to_blend,
)

# Flat cached GPU line geometry grouped by RGBA color — zero bpy.types.Object refs kept across frames!
_DRAW_HANDLE = None
_SHADER_NAME = "UNIFORM_COLOR" if bpy.app.version >= (4, 0, 0) else "3D_UNIFORM_COLOR"
_CACHED_GROUPS: List[Tuple[Tuple[float, float, float, float], List[Tuple[float, float, float]]]] = []
_CACHED_BATCHES: List[Tuple[Tuple[float, float, float, float], object]] = []
_DIRTY = True

_LINK_COLORS: Dict[str, Tuple[float, float, float, float]] = {
    "target": (0.15, 0.90, 1.00, 0.90),
    "killtarget": (1.00, 0.20, 0.20, 0.90),
    "pathtarget": (1.00, 0.78, 0.15, 0.90),
    "combattarget": (1.00, 0.55, 0.15, 0.85),
    "guard_target": (0.55, 0.65, 1.00, 0.85),
    "deathtarget": (0.95, 0.30, 0.65, 0.85),
}


def request_overlay_rebuild(scene: Optional[bpy.types.Scene] = None) -> None:
    global _DIRTY
    _DIRTY = True
    if scene is not None:
        _rebuild_cache(scene)


def _object_center_world(obj: bpy.types.Object) -> Vector:
    if obj.type == "MESH" and obj.bound_box:
        pts = [obj.matrix_world @ Vector(co) for co in obj.bound_box]
        return sum(pts, Vector((0.0, 0.0, 0.0))) / float(len(pts))
    return obj.matrix_world.translation.copy()


def _append_wire_box(
    dst: List[Tuple[float, float, float]],
    center: Vector,
    mn: Tuple[float, float, float],
    mx: Tuple[float, float, float],
    scene: bpy.types.Scene,
    yaw_rad: Optional[float] = None,
) -> None:
    x0 = center.x + quake_to_blend(mn[0], scene)
    y0 = center.y + quake_to_blend(mn[1], scene)
    z0 = center.z + quake_to_blend(mn[2], scene)
    x1 = center.x + quake_to_blend(mx[0], scene)
    y1 = center.y + quake_to_blend(mx[1], scene)
    z1 = center.z + quake_to_blend(mx[2], scene)
    c = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    for a, b in (
        (0, 1), (1, 2), (2, 3), (3, 0),
        (4, 5), (5, 6), (6, 7), (7, 4),
        (0, 4), (1, 5), (2, 6), (3, 7),
    ):
        dst.append(c[a])
        dst.append(c[b])
    # Facing direction tick
    if yaw_rad is not None:
        length = max(quake_to_blend(22.0, scene), (x1 - x0) * 0.75)
        zm = (z0 + z1) * 0.5
        p0 = (center.x, center.y, zm)
        p1 = (center.x + math.cos(yaw_rad) * length, center.y + math.sin(yaw_rad) * length, zm)
        dst.append(p0)
        dst.append(p1)


def _append_arrow(
    dst: List[Tuple[float, float, float]],
    p0: Vector,
    p1: Vector,
    head_len: float,
) -> None:
    d = p1 - p0
    L = d.length
    if L < 1e-4:
        return
    u = d / L
    dst.append((p0.x, p0.y, p0.z))
    dst.append((p1.x, p1.y, p1.z))
    # Midpoint + endpoint arrowheads so link direction reads immediately from any angle
    up = Vector((0.0, 0.0, 1.0)) if abs(u.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    side = u.cross(up).normalized()
    hlen = min(head_len, L * 0.25)
    for frac in (0.55, 0.96):
        tip = p0.lerp(p1, frac)
        base = tip - u * hlen
        left = base + side * (hlen * 0.45)
        right = base - side * (hlen * 0.45)
        dst.append((tip.x, tip.y, tip.z))
        dst.append((left.x, left.y, left.z))
        dst.append((tip.x, tip.y, tip.z))
        dst.append((right.x, right.y, right.z))


def _rebuild_cache(scene: Optional[bpy.types.Scene]) -> None:
    global _CACHED_GROUPS, _CACHED_BATCHES, _DIRTY
    _DIRTY = False
    _CACHED_GROUPS = []
    _CACHED_BATCHES = []
    if scene is None:
        return
    scfg = getattr(scene, "mmt_settings", None)
    if scfg is None or not scfg.overlay_enabled:
        return

    show_links = bool(scfg.overlay_target_links)
    show_bounds = bool(scfg.overlay_entity_bounds)
    if not show_links and not show_bounds:
        return

    game = get_scene_game(scene)
    extra_fgd = get_scene_extra_fgd(scene)

    buckets: Dict[Tuple[float, float, float, float], List[Tuple[float, float, float]]] = {}
    tname_centers: Dict[str, List[Vector]] = {}
    link_sources: List[Tuple[Vector, str, str]] = []

    for obj in scene.objects:
        if obj.hide_viewport or obj.type not in ("MESH", "EMPTY", "LIGHT"):
            continue
        cls = get_obj_classname(obj)
        kv = get_obj_kv_dict(obj)
        center = _object_center_world(obj)

        tname = (kv.get("targetname") or "").strip()
        if tname:
            tname_centers.setdefault(tname, []).append(center)

        if show_links:
            for rk in _LINK_COLORS:
                if cls.lower() == "target_spawner" and rk == "target":
                    continue
                rv = (kv.get(rk) or "").strip()
                if rv:
                    link_sources.append((center, rk, rv))

        if show_bounds and obj.type in ("EMPTY", "LIGHT") and cls:
            edef = get_entity_def(cls, game=game, extra_fgd_path=extra_fgd)
            if edef is not None and edef.bounds is not None:
                r, g, b = edef.color
                col_key = (round(r, 2), round(g, 2), round(b, 2), 0.78)
                yaw: Optional[float] = None
                if "angle" in kv:
                    try:
                        yaw = math.radians(float(kv["angle"]))
                    except ValueError:
                        yaw = obj.matrix_world.to_euler().z
                elif "angle" in edef.properties:
                    yaw = obj.matrix_world.to_euler().z
                _append_wire_box(buckets.setdefault(col_key, []), center, edef.bounds[0], edef.bounds[1], scene, yaw_rad=yaw)

    if show_links and link_sources:
        head_len = quake_to_blend(18.0, scene)
        for src_pt, rk, rv in link_sources:
            targets = tname_centers.get(rv)
            if not targets:
                continue
            col_key = _LINK_COLORS[rk]
            dst = buckets.setdefault(col_key, [])
            for dst_pt in targets:
                _append_arrow(dst, src_pt, dst_pt, head_len)

    _CACHED_GROUPS = [(col, pts) for col, pts in buckets.items() if pts]


def _draw_overlay_callback() -> None:
    global _CACHED_BATCHES
    if bpy.app.background:
        return
    ctx = bpy.context
    scene = getattr(ctx, "scene", None)
    if scene is None:
        return
    scfg = getattr(scene, "mmt_settings", None)
    if scfg is None or not scfg.overlay_enabled:
        return
    if _DIRTY:
        _rebuild_cache(scene)
    if not _CACHED_GROUPS:
        return

    try:
        shader = gpu.shader.from_builtin(_SHADER_NAME)
        if not _CACHED_BATCHES:
            _CACHED_BATCHES = [
                (rgba, batch_for_shader(shader, "LINES", {"pos": pts}))
                for rgba, pts in _CACHED_GROUPS
            ]
        gpu.state.blend_set("ALPHA")
        gpu.state.depth_test_set("LESS_EQUAL")
        gpu.state.line_width_set(1.5)
        for rgba, batch in _CACHED_BATCHES:
            shader.bind()
            shader.uniform_float("color", rgba)
            batch.draw(shader)
    except Exception:
        pass
    finally:
        gpu.state.line_width_set(1.0)
        gpu.state.depth_test_set("NONE")
        gpu.state.blend_set("NONE")


@bpy.app.handlers.persistent
def _on_depsgraph_update(scene, depsgraph) -> None:
    global _DIRTY
    _DIRTY = True


@bpy.app.handlers.persistent
def _on_load_post(_dummy) -> None:
    global _DIRTY, _CACHED_GROUPS, _CACHED_BATCHES
    _CACHED_GROUPS = []
    _CACHED_BATCHES = []
    _DIRTY = True


def register_overlays() -> None:
    global _DRAW_HANDLE
    if _on_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph_update)
    if _on_load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load_post)
    if not bpy.app.background and _DRAW_HANDLE is None:
        _DRAW_HANDLE = bpy.types.SpaceView3D.draw_handler_add(_draw_overlay_callback, (), "WINDOW", "POST_VIEW")


def unregister_overlays() -> None:
    global _DRAW_HANDLE, _CACHED_GROUPS, _CACHED_BATCHES, _DIRTY
    if _DRAW_HANDLE is not None:
        try:
            bpy.types.SpaceView3D.draw_handler_remove(_DRAW_HANDLE, "WINDOW")
        except Exception:
            pass
        _DRAW_HANDLE = None
    if _on_depsgraph_update in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_on_depsgraph_update)
    if _on_load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load_post)
    _CACHED_GROUPS = []
    _CACHED_BATCHES = []
    _DIRTY = True
