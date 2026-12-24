"""Import Kingpin / Quake 2 .map, .bsp, and .map prefabs into Blender with exact per-face flags, brush IDs & entities."""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import bpy

from ..bsp_parser import parse_bsp_file
from ..flags import CONTENTS_DETAIL, to_i32
from ..map_parser import parse_map_file
from ..math3d import Vec2, Vec3
from ..textures import TextureResolver, auto_detect_gamedir
from .utils import (
    ATTR_BRUSH_ID,
    ATTR_FACE_CONTENTS,
    ATTR_FACE_OVERRIDE,
    ATTR_FACE_SURFACE,
    ATTR_FACE_VALUE,
    apply_entity_viewport_style,
    get_or_create_game_material,
    parse_rgb_triplet,
    populate_obj_kv_from_dict,
    set_obj_classname,
)

_WORLDSPAWN_MAPPED_KEYS: Dict[str, str] = {
    "sky": "sky",
    "message": "map_message",
    "gravity": "gravity",
    "sounds": "sounds",
    "episode": "episode",
    "nextmap": "nextmap",
    "skyrotate": "skyrotate",
    "skyaxis": "skyaxis",
    "_minlight": "minlight",
    "_minlight_color": "minlight_color",
    "_minlight_dirt": "minlight_dirt",
    "_sunlight": "sunlight",
    "_sunlight_color": "sunlight_color",
    "_sun_mangle": "sun_mangle",
    "_sunlight_penumbra": "sunlight_penumbra",
    "_sun2": "sun2",
    "_sun2_color": "sun2_color",
    "_sun2_mangle": "sun2_mangle",
    "_sunlight2": "sunlight2",
    "_sunlight2_color": "sunlight2_color",
    "_sunlight3": "sunlight3",
    "_sunlight3_color": "sunlight3_color",
    "_dirt": "dirt",
    "_dirtscale": "dirtscale",
    "_dirtdepth": "dirtdepth",
    "_dirtgain": "dirtgain",
    "_bounce": "bounce",
    "_bouncescale": "bouncescale",
    "_bouncecolorscale": "bouncecolorscale",
    "_bouncestyled": "bouncestyled",
    "_anglescale": "anglescale",
    "_gamma": "gamma",
    "fogdensity": "fogdensity",
    "fogval": "fogval",
    "fogdensity2": "fogdensity2",
    "fogval2": "fogval2",
}


def _apply_worldspawn_metadata(scene: bpy.types.Scene, props: Dict[str, str], gamedir: Optional[Path]) -> None:
    scfg = getattr(scene, "mmt_settings", None)
    extra: Dict[str, str] = {}
    if scfg is not None:
        if gamedir is not None and not scfg.gamedir.strip():
            scfg.gamedir = str(gamedir)
        scfg.worldspawn_kv_items.clear()

    for k, v in props.items():
        if k in ("classname", "Version") or k.startswith("_tb_"):
            continue
        if scfg is not None and k in _WORLDSPAWN_MAPPED_KEYS:
            setattr(scfg, _WORLDSPAWN_MAPPED_KEYS[k], str(v))
        else:
            extra[k] = str(v)
            if scfg is not None:
                it = scfg.worldspawn_kv_items.add()
                it.key = str(k)
                it.value = str(v)
    if extra:
        scene["mmt_worldspawn_extra"] = json.dumps(extra, ensure_ascii=True)


def _build_mesh_object(
    name: str,
    faces: Sequence[Tuple[List[Vec3], List[Vec2], str, int, int, int, int]],
    resolver: TextureResolver,
    mat_cache: Dict[str, bpy.types.Material],
    collection: bpy.types.Collection,
    *,
    smooth: bool = False,
) -> Optional[bpy.types.Object]:
    """Create a Blender mesh object from (verts, uvs, texture, contents, surface, value, brush_id) faces.

    Preserves exact per-face (contents, surface, value) via FACE integer attributes whenever a face
    differs from its material's default flags, and stamps `mmt_brush_id` for lossless .map round-trips.
    """
    if not faces:
        return None

    # Find dominant (contents, surface, value) per texture in this mesh for clean material defaults
    tex_flag_counts: Dict[str, Counter] = {}
    for _, _, tex, c, s, val, _ in faces:
        tk = (tex or "common/0_default").strip().lower()
        tex_flag_counts.setdefault(tk, Counter())[(c, s, val)] += 1
    tex_default_flags: Dict[str, Tuple[int, int, int]] = {
        tk: cnt.most_common(1)[0][0] for tk, cnt in tex_flag_counts.items()
    }

    v_map: Dict[Tuple[int, int, int], int] = {}
    verts: List[Vec3] = []
    poly_v_idxs: List[List[int]] = []
    poly_uvs: List[List[Vec2]] = []
    poly_mats: List[int] = []
    poly_flags: List[Tuple[int, int, int, int, int]] = []  # (override, contents_i32, surface_i32, value, brush_id)
    local_mats: List[bpy.types.Material] = []
    local_mat_idx: Dict[str, int] = {}

    for f_verts, f_uvs, tex, contents, surface, val, brush_id in faces:
        if len(f_verts) < 3:
            continue
        idxs: List[int] = []
        uvs_clean: List[Vec2] = []
        seen_in_poly: set[int] = set()
        for li, p in enumerate(f_verts):
            vk = (int(round(p[0] * 10000.0)), int(round(p[1] * 10000.0)), int(round(p[2] * 10000.0)))
            vi = v_map.get(vk)
            if vi is None:
                vi = len(verts)
                v_map[vk] = vi
                verts.append(p)
            if vi in seen_in_poly:
                continue
            seen_in_poly.add(vi)
            idxs.append(vi)
            uvs_clean.append(f_uvs[li] if li < len(f_uvs) else (0.0, 0.0))
        if len(idxs) < 3:
            continue

        tkey = (tex or "common/0_default").strip().lower()
        mi = local_mat_idx.get(tkey)
        if mi is None:
            def_c, def_s, def_v = tex_default_flags.get(tkey, (contents, surface, val))
            mat = get_or_create_game_material(tkey, resolver, mat_cache, contents=def_c, surface=def_s, value=def_v)
            mi = len(local_mats)
            local_mat_idx[tkey] = mi
            local_mats.append(mat)
        else:
            mat = local_mats[mi]

        mmt = getattr(mat, "mmt_mat", None)
        mc = mmt.contents_mask() if mmt else CONTENTS_DETAIL
        ms = mmt.surface_mask() if mmt else 0
        mv = int(mmt.light_value) if mmt else 0
        needs_ov = 1 if (contents != mc or surface != ms or int(val) != mv) else 0

        poly_v_idxs.append(idxs)
        poly_uvs.append(uvs_clean)
        poly_mats.append(mi)
        poly_flags.append((needs_ov, to_i32(contents), to_i32(surface), int(val), int(brush_id)))

    if not poly_v_idxs:
        return None

    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], poly_v_idxs)
    for mat in local_mats:
        me.materials.append(mat)

    uv_layer = me.uv_layers.new(name="UVMap")
    for pi, poly in enumerate(me.polygons):
        poly.material_index = poly_mats[pi]
        poly.use_smooth = smooth
        p_uvs = poly_uvs[pi]
        for k, li in enumerate(poly.loop_indices):
            if k < len(p_uvs):
                uv_layer.data[li].uv = p_uvs[k]

    # Write per-face override & lossless brush_id attributes cleanly
    n_p = len(me.polygons)
    if n_p == len(poly_flags):
        if any(pf[0] != 0 for pf in poly_flags):
            for attr_name, col_i in (
                (ATTR_FACE_OVERRIDE, 0),
                (ATTR_FACE_CONTENTS, 1),
                (ATTR_FACE_SURFACE, 2),
                (ATTR_FACE_VALUE, 3),
            ):
                at = me.attributes.new(name=attr_name, type="INT", domain="FACE")
                at.data.foreach_set("value", [pf[col_i] for pf in poly_flags])
        if any(pf[4] > 0 for pf in poly_flags):
            at_b = me.attributes.new(name=ATTR_BRUSH_ID, type="INT", domain="FACE")
            at_b.data.foreach_set("value", [pf[4] for pf in poly_flags])

    me.update()
    obj = bpy.data.objects.new(name, me)
    collection.objects.link(obj)
    return obj


def _create_point_entity_object(
    classname: str,
    origin: Vec3,
    props: Dict[str, str],
    collection: bpy.types.Collection,
    scene: Optional[bpy.types.Scene] = None,
) -> bpy.types.Object:
    cls_low = (classname or "").lower()
    if cls_low in ("light", "junior"):
        is_spot = ("mangle" in props) or ("target" in props) or ("_cone" in props)
        ldata = bpy.data.lights.new(name=classname, type="SPOT" if is_spot else "POINT")
        try:
            intensity = float(props.get("light", "300"))
        except ValueError:
            intensity = 300.0
        ldata.energy = max(1.0, intensity / 1.5)
        if "_color" in props:
            ldata.color = parse_rgb_triplet(props["_color"])
        if is_spot:
            try:
                cone = float(props.get("angle") or props.get("_cone") or "45")
                ldata.spot_size = math.radians(max(5.0, min(175.0, cone)))
            except ValueError:
                pass
        obj = bpy.data.objects.new(name=classname, object_data=ldata)
        if is_spot and "mangle" in props:
            parts = props["mangle"].split()
            if len(parts) >= 2:
                try:
                    yaw = math.radians(float(parts[0]))
                    pitch = math.radians(float(parts[1]))
                    # Blender Spot points along local -Z; align local -Z to (cos(p)cos(y), cos(p)sin(y), sin(p))
                    from mathutils import Vector

                    dvec = Vector((math.cos(pitch) * math.cos(yaw), math.cos(pitch) * math.sin(yaw), math.sin(pitch)))
                    obj.rotation_euler = dvec.to_track_quat("-Z", "Y").to_euler()
                except Exception:
                    pass
    else:
        obj = bpy.data.objects.new(name=classname, object_data=None)

    obj.location = origin
    if "angle" in props and obj.type != "LIGHT":
        try:
            obj.rotation_euler = (0.0, 0.0, math.radians(float(props["angle"])))
        except ValueError:
            pass

    set_obj_classname(obj, classname)
    populate_obj_kv_from_dict(obj, props, skip_keys=("classname", "origin"))
    apply_entity_viewport_style(obj, classname, scene)
    collection.objects.link(obj)
    return obj


def _apply_brush_entity_props(
    obj: bpy.types.Object,
    classname: str,
    props: Dict[str, str],
    scene: Optional[bpy.types.Scene],
    *,
    is_structural: bool = False,
) -> None:
    ocfg = getattr(obj, "mmt_obj", None)
    if ocfg is None:
        return
    ocfg.is_structural = bool(is_structural)
    set_obj_classname(obj, classname)

    if "_phong" in props:
        pv = str(props["_phong"]).strip()
        ocfg.phong_mode = "ON" if pv not in ("", "0") else "OFF"
    if "_phong_angle" in props:
        try:
            ocfg.phong_angle = float(props["_phong_angle"])
        except ValueError:
            pass
    if "_phong_group" in props:
        try:
            ocfg.phong_group = int(float(props["_phong_group"]))
        except ValueError:
            pass

    # Worldspawn global keys live on scene.mmt_settings; never duplicate them onto the worldspawn mesh object!
    if (classname or "worldspawn").strip().lower() != "worldspawn":
        populate_obj_kv_from_dict(obj, props, skip_keys=("classname", "model"))
    else:
        ocfg.kv_items.clear()
        ocfg.spawnflags = 0
    apply_entity_viewport_style(obj, classname, scene)


def import_map_into_blender(
    context: bpy.types.Context,
    filepath: Path,
    *,
    gamedir: Optional[Path] = None,
    scale: float = 1.0 / 32.0,
    default_tex_size: Tuple[int, int] = (256, 256),
    skip_nodraw: bool = False,
    skip_sky: bool = False,
    skip_clip: bool = False,
    skip_trigger: bool = False,
    split_brushes: bool = False,
    import_entities: bool = True,
    as_prefab: bool = False,
    offset_location: Optional[Vec3] = None,
) -> Dict[str, int]:
    """Import a Kingpin/Quake 2 .map file (or stamp it as a prefab without overwriting worldspawn)."""
    in_p = Path(filepath).resolve()
    gd = Path(gamedir).resolve() if gamedir else auto_detect_gamedir(in_p)
    resolver = TextureResolver(gamedir=gd, default_size=default_tex_size)
    parsed = parse_map_file(
        in_p,
        gamedir=gd,
        default_tex_size=default_tex_size,
        skip_nodraw=skip_nodraw,
        skip_sky=skip_sky,
        skip_clip=skip_clip,
        skip_trigger=skip_trigger,
        scale=scale,
    )

    col_prefix = "PREFAB" if as_prefab else "MAP"
    root_col = bpy.data.collections.new(f"{col_prefix}_{in_p.stem}")
    context.scene.collection.children.link(root_col)
    ent_col = bpy.data.collections.new(f"{col_prefix}_{in_p.stem}_Entities")
    root_col.children.link(ent_col)

    mat_cache: Dict[str, bpy.types.Material] = {}
    mesh_objs = 0
    point_objs = 0
    ent_counts: Dict[str, int] = {}
    ox, oy, oz = offset_location if offset_location is not None else (0.0, 0.0, 0.0)

    for ent in parsed.entities:
        if (not as_prefab) and ent.classname == "worldspawn" and ent_counts.get("worldspawn", 0) == 0:
            _apply_worldspawn_metadata(context.scene, ent.properties, gd)

        cnt = ent_counts.get(ent.classname, 0)
        ent_counts[ent.classname] = cnt + 1
        is_smooth = str(ent.properties.get("_phong", "0")).strip() not in ("", "0")

        if ent.brushes:
            tname = ent.properties.get("targetname")
            base_name = ent.classname if (ent.classname == "worldspawn" and cnt == 0) else (
                f"{ent.classname}_{tname}" if tname else f"{ent.classname}_{cnt}"
            )
            if split_brushes:
                for bi, br in enumerate(ent.brushes):
                    flist = [
                        ([(v[0] + ox, v[1] + oy, v[2] + oz) for v in f.verts], f.uvs, f.texture, f.contents, f.surface, f.value, bi + 1)
                        for f in br.faces
                    ]
                    obj = _build_mesh_object(f"{base_name}_b{bi:04d}", flist, resolver, mat_cache, root_col, smooth=is_smooth)
                    if obj is not None:
                        is_struct = not any((f.contents & CONTENTS_DETAIL) for f in br.faces)
                        _apply_brush_entity_props(obj, ent.classname, ent.properties, context.scene, is_structural=is_struct)
                        obj.mmt_obj.decompose_mode = "CONVEX"
                        mesh_objs += 1
            else:
                flist = [
                    ([(v[0] + ox, v[1] + oy, v[2] + oz) for v in f.verts], f.uvs, f.texture, f.contents, f.surface, f.value, bi + 1)
                    for bi, br in enumerate(ent.brushes)
                    for f in br.faces
                ]
                obj = _build_mesh_object(base_name, flist, resolver, mat_cache, root_col, smooth=is_smooth)
                if obj is not None:
                    is_struct = ent.classname == "worldspawn" and not all(
                        any((f.contents & CONTENTS_DETAIL) for f in br.faces) for br in ent.brushes
                    )
                    _apply_brush_entity_props(obj, ent.classname, ent.properties, context.scene, is_structural=is_struct)
                    mesh_objs += 1
        elif import_entities and ent.classname != "worldspawn" and "origin" in ent.properties:
            parts = ent.properties["origin"].split()
            if len(parts) >= 3:
                try:
                    orig = (float(parts[0]) * scale + ox, float(parts[1]) * scale + oy, float(parts[2]) * scale + oz)
                except ValueError:
                    orig = (ox, oy, oz)
                _create_point_entity_object(ent.classname, orig, ent.properties, ent_col, scene=context.scene)
                point_objs += 1

    if not as_prefab:
        scfg = getattr(context.scene, "mmt_settings", None)
        if scfg is not None and scale > 1e-6:
            scfg.scale = round(1.0 / scale, 4)

    return {
        "meshes": mesh_objs,
        "brushes": parsed.brush_count,
        "faces": parsed.face_count,
        "entities": point_objs,
        "materials": len(mat_cache),
    }


def import_bsp_into_blender(
    context: bpy.types.Context,
    filepath: Path,
    *,
    gamedir: Optional[Path] = None,
    scale: float = 1.0 / 32.0,
    default_tex_size: Tuple[int, int] = (256, 256),
    skip_nodraw: bool = True,
    skip_sky: bool = False,
    skip_trigger: bool = True,
    include_bmodels: bool = True,
    import_entities: bool = True,
) -> Dict[str, int]:
    """Import a compiled Kingpin/Quake 2 .bsp (IBSP v38 or KPX QBSP v38) into Blender."""
    in_p = Path(filepath).resolve()
    gd = Path(gamedir).resolve() if gamedir else auto_detect_gamedir(in_p)
    resolver = TextureResolver(gamedir=gd, default_size=default_tex_size)
    parsed = parse_bsp_file(
        in_p,
        gamedir=gd,
        default_tex_size=default_tex_size,
        skip_nodraw=skip_nodraw,
        skip_sky=skip_sky,
        skip_trigger=skip_trigger,
        include_bmodels=include_bmodels,
        scale=scale,
    )

    _apply_worldspawn_metadata(context.scene, parsed.worldspawn_properties, gd)

    root_col = bpy.data.collections.new(f"BSP_{in_p.stem}")
    context.scene.collection.children.link(root_col)
    ent_col = bpy.data.collections.new(f"BSP_{in_p.stem}_Entities")
    root_col.children.link(ent_col)

    mat_cache: Dict[str, bpy.types.Material] = {}
    mesh_objs = 0
    for mdl in parsed.models:
        flist = [(f.verts, f.uvs, f.texture, CONTENTS_DETAIL, f.flags, f.value, 0) for f in mdl.faces]
        obj = _build_mesh_object(mdl.name, flist, resolver, mat_cache, root_col, smooth=False)
        if obj is not None:
            _apply_brush_entity_props(obj, mdl.classname, mdl.properties, context.scene, is_structural=(mdl.model_index == 0))
            mesh_objs += 1

    point_objs = 0
    if import_entities:
        for pe in parsed.point_entities:
            _create_point_entity_object(pe.classname, pe.origin, pe.properties, ent_col, scene=context.scene)
            point_objs += 1

    scfg = getattr(context.scene, "mmt_settings", None)
    if scfg is not None and scale > 1e-6:
        scfg.scale = round(1.0 / scale, 4)

    return {
        "meshes": mesh_objs,
        "faces": parsed.total_faces,
        "entities": point_objs,
        "materials": len(mat_cache),
    }
