"""Extract Blender scene meshes, per-face attributes, parent-child brush entities, Lights, Empties & worldspawn."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

import bpy

from ..entity_defs import get_entity_def
from ..exporter import ExportSettings
from ..flags import (
    CONTENTS_DETAIL,
    CONTENTS_PLAYERCLIP,
    SURF_NODRAW,
    sanitize_texture_name,
    to_u32,
)
from ..map_writer import PointEntity
from ..math3d import Vec2, Vec3
from ..mesh_decompose import MaterialSpec, MeshObject
from ..textures import TextureResolver
from .utils import (
    ATTR_BRUSH_ID,
    ATTR_FACE_CONTENTS,
    ATTR_FACE_OVERRIDE,
    ATTR_FACE_SURFACE,
    ATTR_FACE_VALUE,
    get_obj_classname,
    get_obj_kv_dict,
    get_parent_entity_root,
    get_scene_extra_fgd,
    get_scene_game,
    iter_entity_members,
)

_WORLDSPAWN_ATTR_MAP: Tuple[Tuple[str, str], ...] = (
    ("gravity", "gravity"),
    ("sounds", "sounds"),
    ("episode", "episode"),
    ("nextmap", "nextmap"),
    ("skyrotate", "skyrotate"),
    ("skyaxis", "skyaxis"),
    ("minlight", "_minlight"),
    ("minlight_color", "_minlight_color"),
    ("minlight_dirt", "_minlight_dirt"),
    ("sunlight", "_sunlight"),
    ("sunlight_color", "_sunlight_color"),
    ("sun_mangle", "_sun_mangle"),
    ("sunlight_penumbra", "_sunlight_penumbra"),
    ("sun2", "_sun2"),
    ("sun2_color", "_sun2_color"),
    ("sun2_mangle", "_sun2_mangle"),
    ("sunlight2", "_sunlight2"),
    ("sunlight2_color", "_sunlight2_color"),
    ("sunlight3", "_sunlight3"),
    ("sunlight3_color", "_sunlight3_color"),
    ("dirt", "_dirt"),
    ("dirtscale", "_dirtscale"),
    ("dirtdepth", "_dirtdepth"),
    ("dirtgain", "_dirtgain"),
    ("bounce", "_bounce"),
    ("bouncescale", "_bouncescale"),
    ("bouncecolorscale", "_bouncecolorscale"),
    ("bouncestyled", "_bouncestyled"),
    ("anglescale", "_anglescale"),
    ("gamma", "_gamma"),
    ("fogdensity", "fogdensity"),
    ("fogval", "fogval"),
    ("fogdensity2", "fogdensity2"),
    ("fogval2", "fogval2"),
)

_COMPILER_PROMOTE_KEYS = frozenset({
    "_minlight", "_minlight_color", "_minlight_exclude", "_autominlight",
    "_shadow", "_shadowself", "_shadowworldonly",
    "_dirt", "_bounce", "_light_alpha", "_light_twosided", "_lightignore",
    "_lightcolorscale", "_chop_order", "_mirrorinside", "_noclipfaces",
    "_light_channel_mask", "_shadow_channel_mask", "_object_channel_mask",
})


def _extract_image_info(mat: bpy.types.Material) -> Tuple[Optional[str], Optional[Tuple[int, int]]]:
    if not mat or not mat.use_nodes or not mat.node_tree:
        return None, None
    for node in mat.node_tree.nodes:
        if node.type == "TEX_IMAGE" and getattr(node, "image", None) is not None:
            img = node.image
            sz = (int(img.size[0]), int(img.size[1])) if (len(img.size) >= 2 and img.size[0] > 0 and img.size[1] > 0) else None
            fp = bpy.path.abspath(img.filepath) if img.filepath else img.name
            return fp, sz
    return None, None


def _base_material_info(
    mat: Optional[bpy.types.Material],
    default_texture: str,
    resolver: TextureResolver,
    *,
    is_playerclip_role: bool = False,
    is_structural: bool = False,
) -> Tuple[str, str, Tuple[int, int], int, int, int]:
    """Return (mat_name, texture, tex_size, contents, surface, value)."""
    if is_playerclip_role:
        return ("playerclip", "common/0_clip", (128, 128), CONTENTS_PLAYERCLIP, SURF_NODRAW, 0)

    if mat is None:
        tname = sanitize_texture_name(default_texture)
        return ("default", tname, resolver.get_size(tname), 0 if is_structural else CONTENTS_DETAIL, 0, 0)

    mmt = getattr(mat, "mmt_mat", None)
    img_fp, img_sz = _extract_image_info(mat)

    if mmt and mmt.texture_override.strip():
        tex_name = sanitize_texture_name(mmt.texture_override.strip(), default_texture)
    elif img_fp:
        norm = img_fp.replace("\\", "/")
        low = norm.lower()
        if "/textures/" in low:
            idx = low.rfind("/textures/") + len("/textures/")
            tex_name = sanitize_texture_name(norm[idx:], default_texture)
        else:
            tex_name = sanitize_texture_name(mat.name, sanitize_texture_name(Path(norm).stem, default_texture))
    else:
        tex_name = sanitize_texture_name(mat.name, default_texture)

    tex_size = img_sz if img_sz is not None else resolver.get_size(tex_name)
    contents = mmt.contents_mask() if mmt else CONTENTS_DETAIL
    surface = mmt.surface_mask() if mmt else 0
    value = int(mmt.light_value) if mmt else 0
    return (mat.name, tex_name, tex_size, contents, surface, value)


def _read_face_int_attr(me: bpy.types.Mesh, name: str, count: int) -> Optional[List[int]]:
    attr = me.attributes.get(name)
    if attr is None or attr.domain != "FACE" or attr.data_type != "INT" or len(attr.data) != count:
        return None
    vals = [0] * count
    attr.data.foreach_get("value", vals)
    return vals


def _read_face_bool_attr(me: bpy.types.Mesh, name: str, count: int) -> Optional[List[bool]]:
    attr = me.attributes.get(name)
    if attr is None or attr.domain != "FACE" or attr.data_type != "BOOLEAN" or len(attr.data) != count:
        return None
    vals = [False] * count
    attr.data.foreach_get("value", vals)
    return vals


def _collect_worldspawn_kv(scene: bpy.types.Scene) -> Dict[str, str]:
    scfg = getattr(scene, "mmt_settings", None)
    worldspawn_kv: Dict[str, str] = {}

    raw_extra = scene.get("mmt_worldspawn_extra")
    if isinstance(raw_extra, str) and raw_extra.strip():
        try:
            parsed_extra = json.loads(raw_extra)
            if isinstance(parsed_extra, dict):
                for ek, ev in parsed_extra.items():
                    worldspawn_kv[str(ek)] = str(ev)
        except Exception:
            pass

    if scfg is not None:
        for attr, ws_key in _WORLDSPAWN_ATTR_MAP:
            val = str(getattr(scfg, attr, "") or "").strip()
            if val:
                worldspawn_kv[ws_key] = val
        for it in scfg.worldspawn_kv_items:
            kk = (it.key or "").strip()
            if kk and kk not in ("classname", "Version") and not kk.startswith("_tb_"):
                if it.value != "":
                    worldspawn_kv[kk] = str(it.value)
    return worldspawn_kv


def _collect_export_objects(context: bpy.types.Context, selected_only: bool) -> List[bpy.types.Object]:
    scene = context.scene
    if not selected_only:
        return list(scene.objects)

    picked: List[bpy.types.Object] = []
    seen: Set[int] = set()
    for obj in context.selected_objects:
        # Automatically pull in parent-child brush entity root + siblings (e.g. door leaf + ORIGIN brush!)
        root = get_parent_entity_root(obj)
        members = iter_entity_members(root) if root is not None else [obj]
        for m in members:
            if id(m) not in seen:
                seen.add(id(m))
                picked.append(m)
    return picked


def extract_blender_scene(
    context: bpy.types.Context,
    *,
    selected_only: bool = False,
    game_override: Optional[str] = None,
    map_format_override: Optional[str] = None,
    scale_override: Optional[float] = None,
    mode_override: Optional[str] = None,
    snap_override: Optional[float] = None,
    structural_override: Optional[bool] = None,
    thickness_override: Optional[float] = None,
    terrain_pad_override: Optional[float] = None,
    default_texture_override: Optional[str] = None,
    phong_angle_override: Optional[float] = None,
    use_uvs_override: Optional[bool] = None,
    uv_scale_override: Optional[float] = None,
    export_lights_override: Optional[bool] = None,
    export_empties_override: Optional[bool] = None,
    gamedir_override: Optional[Path] = None,
) -> Tuple[List[MeshObject], List[PointEntity], ExportSettings]:
    """Read evaluated Blender objects, per-face overrides, parent-child brush entities, Lights & Empties."""
    scene = context.scene
    scfg = getattr(scene, "mmt_settings", None)

    # Flush uncommitted Edit Mode BMesh geometry & face attributes BEFORE evaluated_depsgraph_get()!
    for o in scene.objects:
        if getattr(o, "mode", None) == "EDIT":
            try:
                o.update_from_editmode()
            except Exception:
                pass

    depsgraph = context.evaluated_depsgraph_get()
    eff_game = game_override or get_scene_game(scene)
    extra_fgd = get_scene_extra_fgd(scene)

    scale = float(scale_override if scale_override is not None else (scfg.scale if scfg else 32.0))
    grid_snap = float(snap_override if snap_override is not None else (scfg.grid_snap if scfg else 0.0))
    default_tex = default_texture_override or (scfg.default_texture if scfg else "common/0_default")
    do_lights = bool(export_lights_override if export_lights_override is not None else (scfg.export_lights if scfg else True))
    do_empties = bool(export_empties_override if export_empties_override is not None else (scfg.export_empties if scfg else True))

    gd_raw = str(gamedir_override) if gamedir_override else (bpy.path.abspath(scfg.gamedir) if (scfg and scfg.gamedir.strip()) else "")
    resolver = TextureResolver(gamedir=Path(gd_raw) if gd_raw.strip() else None)
    worldspawn_kv = _collect_worldspawn_kv(scene)

    meshes_out: List[MeshObject] = []
    point_ents: List[PointEntity] = []
    objs = _collect_export_objects(context, selected_only)

    # Identify Empty objects serving as parent containers for multi-mesh brush entities (never emit as 0-brush PointEntity!)
    brush_container_empties: Set[int] = set()
    for obj in objs:
        if obj.type == "MESH":
            root = get_parent_entity_root(obj)
            if root is not None and root.type == "EMPTY":
                brush_container_empties.add(id(root))

    for obj in objs:
        if obj.hide_viewport and not selected_only:
            continue
        ocfg = getattr(obj, "mmt_obj", None)
        if ocfg is not None and not ocfg.export_enabled:
            continue

        # --- 1. Mesh Objects ---
        if obj.type == "MESH":
            eval_obj = obj.evaluated_get(depsgraph)
            me = eval_obj.to_mesh(preserve_all_data_layers=True, depsgraph=depsgraph)
            if me is None:
                continue
            try:
                n_polys = len(me.polygons)
                if n_polys == 0 or not me.vertices:
                    continue

                mw = eval_obj.matrix_world
                neg_scale = mw.determinant() < 0.0
                verts: List[Vec3] = []
                for v in me.vertices:
                    wp = mw @ v.co
                    verts.append((float(wp.x) * scale, float(wp.y) * scale, float(wp.z) * scale))

                # Determine entity ownership (parent-child bundle overrides child entity class)
                p_root = get_parent_entity_root(obj)
                owner_obj = p_root if p_root is not None else obj
                owner_cfg = getattr(owner_obj, "mmt_obj", None)
                entity_group_key = f"parent:{p_root.name}" if p_root is not None else ""

                ent_cls = get_obj_classname(owner_obj) or "worldspawn"
                is_playerclip_role = (getattr(ocfg, "brush_role", "") == "PLAYERCLIP")
                is_structural = bool(getattr(owner_cfg, "is_structural", False)) or (getattr(owner_cfg, "brush_role", "") == "STRUCTURAL")
                if structural_override is True:
                    is_structural = True
                    ent_cls = "worldspawn"

                if is_playerclip_role:
                    force_detail: Optional[bool] = None
                elif ent_cls == "worldspawn":
                    force_detail = False if is_structural else True
                else:
                    force_detail = None

                # Read per-face integer attributes (override flags + lossless brush_id)
                ov_vals = _read_face_int_attr(me, ATTR_FACE_OVERRIDE, n_polys)
                co_vals = _read_face_int_attr(me, ATTR_FACE_CONTENTS, n_polys)
                su_vals = _read_face_int_attr(me, ATTR_FACE_SURFACE, n_polys)
                va_vals = _read_face_int_attr(me, ATTR_FACE_VALUE, n_polys)
                bid_vals = _read_face_int_attr(me, ATTR_BRUSH_ID, n_polys)
                sharp_face_vals = _read_face_bool_attr(me, "sharp_face", n_polys)

                # Base materials per slot
                base_slots: List[Tuple[str, str, Tuple[int, int], int, int, int]] = []
                if me.materials:
                    for mslot in me.materials:
                        base_slots.append(_base_material_info(mslot, default_tex, resolver, is_playerclip_role=is_playerclip_role, is_structural=is_structural))
                else:
                    base_slots.append(_base_material_info(None, default_tex, resolver, is_playerclip_role=is_playerclip_role, is_structural=is_structural))

                # Deduplicate (slot_idx, contents, surface, value) into MaterialSpec entries
                spec_lookup: Dict[Tuple[int, int, int, int], int] = {}
                mat_specs: List[MaterialSpec] = []

                def _spec_idx_for(slot_i: int, c_u32: int, s_u32: int, val_i: int) -> int:
                    si = slot_i if 0 <= slot_i < len(base_slots) else 0
                    key = (si, c_u32, s_u32, val_i)
                    existing_idx = spec_lookup.get(key)
                    if existing_idx is not None:
                        return existing_idx
                    mname, tname, tsize, _, _, _ = base_slots[si]
                    new_idx = len(mat_specs)
                    mat_specs.append(
                        MaterialSpec(
                            name=mname,
                            texture=tname,
                            tex_size=tsize,
                            contents=c_u32,
                            surface=s_u32,
                            value=val_i,
                            is_structural=is_structural,
                        )
                    )
                    spec_lookup[key] = new_idx
                    return new_idx

                # Check Blender 4.1+ Smooth by Angle modifier (sharp_edge on every edge means flat face!)
                phong_mode = getattr(ocfg, "phong_mode", "AUTO") if ocfg is not None else "AUTO"
                sharp_edges: Optional[Set[Tuple[int, int]]] = None
                if phong_mode == "AUTO":
                    se_attr = me.attributes.get("sharp_edge")
                    if se_attr is not None and se_attr.domain == "EDGE" and se_attr.data_type == "BOOLEAN" and len(se_attr.data) == len(me.edges):
                        se_bools = [False] * len(me.edges)
                        se_attr.data.foreach_get("value", se_bools)
                        if any(se_bools):
                            sharp_edges = set()
                            for ei, is_sh in enumerate(se_bools):
                                if is_sh:
                                    v0, v1 = me.edges[ei].vertices
                                    sharp_edges.add((v0, v1) if v0 < v1 else (v1, v0))

                uv_layer = me.uv_layers.active.data if (me.uv_layers and me.uv_layers.active) else None
                faces: List[List[int]] = []
                face_uvs: List[Optional[List[Vec2]]] = []
                face_mats: List[int] = []
                face_smooth: List[bool] = []
                face_bids: List[int] = []

                for pi, poly in enumerate(me.polygons):
                    l_idxs = list(poly.loop_indices)
                    if len(l_idxs) < 3:
                        continue
                    v_idxs = [int(me.loops[li].vertex_index) for li in l_idxs]
                    f_uv = [(float(uv_layer[li].uv.x), float(uv_layer[li].uv.y)) for li in l_idxs] if uv_layer else None
                    if neg_scale:
                        v_idxs.reverse()
                        if f_uv:
                            f_uv.reverse()

                    slot_i = int(poly.material_index)
                    if slot_i < 0 or slot_i >= len(base_slots):
                        slot_i = 0
                    _, _, _, base_c, base_s, base_v = base_slots[slot_i]

                    if ov_vals is not None and ov_vals[pi] != 0 and not is_playerclip_role:
                        eff_c = to_u32(co_vals[pi]) if co_vals is not None else base_c
                        eff_s = to_u32(su_vals[pi]) if su_vals is not None else base_s
                        eff_v = int(va_vals[pi]) if va_vals is not None else base_v
                    else:
                        eff_c, eff_s, eff_v = base_c, base_s, base_v

                    mi = _spec_idx_for(slot_i, eff_c, eff_s, eff_v)

                    if phong_mode == "OFF":
                        is_sm = False
                    elif phong_mode == "ON":
                        is_sm = True
                    else:
                        is_sm = bool(poly.use_smooth)
                        if is_sm and sharp_face_vals is not None and sharp_face_vals[pi]:
                            is_sm = False
                        if is_sm and sharp_edges:
                            # If EVERY edge bordering this polygon is marked sharp, it is visually flat!
                            nv = len(v_idxs)
                            all_sh = True
                            for k in range(nv):
                                a, b = v_idxs[k], v_idxs[(k + 1) % nv]
                                ek = (a, b) if a < b else (b, a)
                                if ek not in sharp_edges:
                                    all_sh = False
                                    break
                            if all_sh:
                                is_sm = False

                    faces.append(v_idxs)
                    face_uvs.append(f_uv)
                    face_mats.append(mi)
                    face_smooth.append(is_sm)
                    face_bids.append(int(bid_vals[pi]) if bid_vals is not None else 0)

                if not faces:
                    continue

                ent_kv = get_obj_kv_dict(owner_obj)
                # Explicit _phong override in KV takes precedence
                if ent_kv.get("_phong") == "0":
                    face_smooth = [False] * len(face_smooth)
                elif ent_kv.get("_phong") == "1":
                    face_smooth = [True] * len(face_smooth)

                # Promote worldspawn mesh with compiler-only lighting/shadow keys to func_detail (if detail) or func_group (if structural)!
                if ent_cls == "worldspawn" and any(k in ent_kv for k in _COMPILER_PROMOTE_KEYS):
                    ent_cls = "func_group" if is_structural else "func_detail"

                eff_mode = (mode_override or (ocfg.decompose_mode if ocfg else "AUTO")).upper()
                if is_playerclip_role and eff_mode == "AUTO":
                    eff_mode = "HULL"

                # Override phong_angle / phong_group if present in KV
                eff_phong_angle = float(phong_angle_override if phong_angle_override is not None else (ocfg.phong_angle if ocfg else 65.0))
                if "_phong_angle" in ent_kv and phong_angle_override is None:
                    try:
                        eff_phong_angle = float(ent_kv["_phong_angle"])
                    except ValueError:
                        pass
                eff_phong_group = int(ocfg.phong_group if ocfg else 0)
                if "_phong_group" in ent_kv:
                    try:
                        eff_phong_group = int(float(ent_kv["_phong_group"]))
                    except ValueError:
                        pass

                has_any_bid = any(b > 0 for b in face_bids)
                meshes_out.append(
                    MeshObject(
                        name=obj.name,
                        verts=verts,
                        faces=faces,
                        face_uvs=face_uvs if uv_layer is not None else None,
                        face_mat_indices=face_mats,
                        face_smooth=face_smooth,
                        face_brush_ids=face_bids if has_any_bid else None,
                        materials=mat_specs,
                        mode=eff_mode,
                        entity_class=ent_cls,
                        entity_kv=ent_kv,
                        entity_group_key=entity_group_key,
                        force_detail=force_detail,
                        shell_thickness=float(thickness_override if thickness_override is not None else (ocfg.shell_thickness if ocfg else 8.0)),
                        terrain_base_pad=float(terrain_pad_override if terrain_pad_override is not None else (ocfg.terrain_base_pad if ocfg else 32.0)),
                        phong_angle=eff_phong_angle,
                        phong_group=eff_phong_group,
                        grid_snap=grid_snap,
                        use_uvs=bool(use_uvs_override if use_uvs_override is not None else (ocfg.use_uvs if ocfg else True)),
                        uv_fallback_scale=float(uv_scale_override if uv_scale_override is not None else (ocfg.uv_fallback_scale if ocfg else 1.0)),
                    )
                )
            finally:
                eval_obj.to_mesh_clear()

        # --- 2. Blender Lights -> Kingpin/Q2 `light` / `junior` / `lightflare` or worldspawn `_sunlight` ---
        elif obj.type == "LIGHT" and do_lights:
            ldata = obj.data
            loc = obj.matrix_world.translation
            origin: Vec3 = (float(loc.x) * scale, float(loc.y) * scale, float(loc.z) * scale)
            col = ldata.color
            col_str = f"{col[0]:.3f} {col[1]:.3f} {col[2]:.3f}"
            cls = get_obj_classname(obj) or "light"
            props = get_obj_kv_dict(obj)

            if ldata.type == "SUN" and cls == "light" and "_sun" not in props:
                from mathutils import Vector

                fwd = obj.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))
                fwd.normalize()
                yaw = math.degrees(math.atan2(fwd.y, fwd.x))
                pitch = math.degrees(math.asin(max(-1.0, min(1.0, fwd.z))))
                worldspawn_kv.setdefault("_sunlight", str(max(20, int(round(ldata.energy * 35.0)))))
                worldspawn_kv.setdefault("_sunlight_color", col_str)
                worldspawn_kv.setdefault("_sun_mangle", f"{yaw:.1f} {pitch:.1f} 0")
            else:
                if "light" not in props:
                    props["light"] = str(max(40, min(4000, int(round(max(1.0, ldata.energy) * 1.5)))))
                if cls != "lightflare":
                    props.setdefault("_color", col_str)
                if ldata.type == "SPOT":
                    from mathutils import Vector

                    if "mangle" not in props and "target" not in props:
                        fwd = obj.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))
                        fwd.normalize()
                        yaw = math.degrees(math.atan2(fwd.y, fwd.x))
                        pitch = math.degrees(math.asin(max(-1.0, min(1.0, fwd.z))))
                        props["mangle"] = f"{yaw:.1f} {pitch:.1f} 0"
                    if "angle" not in props and "_cone" not in props:
                        props["angle"] = str(int(round(math.degrees(ldata.spot_size))))
                point_ents.append(PointEntity(cls, origin, props))

        # --- 3. Blender Empties -> Point Entities (skip Empties that serve as parent brush entity containers!) ---
        elif obj.type == "EMPTY" and do_empties:
            if id(obj) in brush_container_empties:
                continue
            cls = get_obj_classname(obj)
            if not cls:
                continue
            loc = obj.matrix_world.translation
            origin = (float(loc.x) * scale, float(loc.y) * scale, float(loc.z) * scale)
            props = get_obj_kv_dict(obj)
            edef = get_entity_def(cls, game=eff_game, extra_fgd_path=extra_fgd)
            has_angle_prop = (edef is not None and "angle" in edef.properties) or cls.startswith(("info_player", "info_gang", "info_crash", "info_vip", "cast_", "monster_"))
            if "angle" not in props and "angles" not in props:
                yaw_deg = math.degrees(obj.matrix_world.to_euler().z)
                if has_angle_prop or abs(yaw_deg) > 0.5:
                    props["angle"] = str(int(round(yaw_deg)) % 360)
            point_ents.append(PointEntity(cls, origin, props))

    settings = ExportSettings(
        game=eff_game,
        map_format=map_format_override or (scfg.map_format if scfg else "valve220"),
        sky=scfg.sky if scfg else "sr",
        map_message=scfg.map_message if scfg else "",
        worldspawn_kv=worldspawn_kv,
        wrap_skybox=bool(scfg.wrap_skybox) if scfg else False,
        skybox_pad=float(scfg.skybox_pad) if scfg else 256.0,
        add_default_spawn=bool(scfg.add_default_spawn) if scfg else False,
    )
    return meshes_out, point_ents, settings


def extract_validation_snapshot(
    context: bpy.types.Context,
) -> Tuple[
    Dict[str, str],
    List[Tuple[str, str, Dict[str, str], List[Tuple[str, int, int, int]]]],
    List[Tuple[str, str, Dict[str, str]]],
]:
    """Extract live scene data using the exact same pipeline as export for zero-drift scene validation."""
    meshes, point_ents, settings = extract_blender_scene(context, selected_only=False)
    ws_kv = dict(settings.worldspawn_kv)
    if settings.sky:
        ws_kv["sky"] = settings.sky
    if settings.map_message:
        ws_kv["message"] = settings.map_message

    # Group parent-child brush entities identically to exporter.py!
    bundled: Dict[str, Tuple[str, str, Dict[str, str], List[Tuple[str, int, int, int]]]] = {}
    brush_summary: List[Tuple[str, str, Dict[str, str], List[Tuple[str, int, int, int]]]] = []

    for m in meshes:
        flist: List[Tuple[str, int, int, int]] = []
        mats = m.materials
        for mi in (m.face_mat_indices or []):
            ms = mats[mi] if 0 <= mi < len(mats) else mats[0]
            flist.append((ms.texture, ms.contents, ms.surface, ms.value))
        if m.entity_group_key and m.entity_class != "worldspawn":
            if m.entity_group_key not in bundled:
                root_name = m.entity_group_key.split(":", 1)[-1]
                bundled[m.entity_group_key] = (root_name, m.entity_class, dict(m.entity_kv), list(flist))
            else:
                bundled[m.entity_group_key][3].extend(flist)
        else:
            brush_summary.append((m.name, m.entity_class, dict(m.entity_kv), flist))

    brush_summary.extend(bundled.values())

    # Match point entities back to approximate object labels
    pt_summary: List[Tuple[str, str, Dict[str, str]]] = []
    for idx, pe in enumerate(point_ents):
        lbl = pe.properties.get("targetname") or f"{pe.classname}#{idx}"
        pt_summary.append((lbl, pe.classname, dict(pe.properties)))

    return ws_kv, brush_summary, pt_summary
