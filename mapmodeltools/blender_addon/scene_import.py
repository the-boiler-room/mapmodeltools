"""Import Kingpin / Quake 2 .map and .bsp files cleanly into Blender with UVs, textures, flags & lighting metadata."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import bpy

from ..bsp_parser import parse_bsp_file
from ..flags import CONTENTS_DETAIL, CONTENTS_PLAYERCLIP
from ..map_parser import parse_map_file
from ..math3d import Vec2, Vec3
from ..textures import TextureResolver, auto_detect_gamedir

_WORLDSPAWN_MAPPED_KEYS = {
    "sky": "sky",
    "message": "map_message",
    "_minlight": "minlight",
    "_minlight_color": "minlight_color",
    "_sunlight": "sunlight",
    "_sunlight_color": "sunlight_color",
    "_sun_mangle": "sun_mangle",
    "_sunlight2": "sunlight2",
    "_sunlight2_color": "sunlight2_color",
    "_dirt": "dirt",
    "_bouncestyled": "bouncestyled",
    "fogdensity": "fogdensity",
    "fogval": "fogval",
}


def _apply_worldspawn_metadata(scene: bpy.types.Scene, props: Dict[str, str], gamedir: Optional[Path]) -> None:
    scfg = getattr(scene, "mmt_settings", None)
    extra: Dict[str, str] = {}
    if scfg is not None and gamedir is not None and not scfg.gamedir.strip():
        scfg.gamedir = str(gamedir)
    for k, v in props.items():
        if k in ("classname", "Version"):
            continue
        if scfg is not None and k in _WORLDSPAWN_MAPPED_KEYS:
            setattr(scfg, _WORLDSPAWN_MAPPED_KEYS[k], str(v))
        else:
            extra[k] = str(v)
    if extra:
        scene["mmt_worldspawn_extra"] = json.dumps(extra, ensure_ascii=True)


def _get_or_create_material(
    tex_name: str,
    resolver: TextureResolver,
    mat_cache: Dict[str, bpy.types.Material],
    *,
    contents: int = CONTENTS_DETAIL,
    surface: int = 0,
    value: int = 0,
) -> bpy.types.Material:
    key = (tex_name or "common/0_default").strip().lower()
    if key in mat_cache:
        return mat_cache[key]

    mat = bpy.data.materials.get(key) or bpy.data.materials.new(name=key)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

    # Load actual displayable image (.tga/.png/.jpg — from loose folder OR pak*.pak OR decoded .wal!)
    img_path = resolver.get_displayable_image(key)
    if img_path is not None and img_path.is_file():
        tex_node = next((n for n in nt.nodes if n.type == "TEX_IMAGE"), None)
        if tex_node is None:
            tex_node = nt.nodes.new("ShaderNodeTexImage")
            tex_node.location = (-360, 260)
            nt.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])
        try:
            img = bpy.data.images.load(str(img_path), check_existing=True)
            tex_node.image = img
        except Exception:
            pass

    mmt = getattr(mat, "mmt_mat", None)
    if mmt is not None:
        mmt.texture_override = key
        mmt.apply_masks(contents, surface, value)

    mat_cache[key] = mat
    return mat


def _build_mesh_object(
    name: str,
    faces: Sequence[Tuple[List[Vec3], List[Vec2], str, int, int, int]],
    resolver: TextureResolver,
    mat_cache: Dict[str, bpy.types.Material],
    collection: bpy.types.Collection,
    *,
    smooth: bool = False,
) -> Optional[bpy.types.Object]:
    """Create a Blender mesh object from (verts, uvs, texture, contents, surface, value) faces."""
    if not faces:
        return None

    v_map: Dict[Tuple[int, int, int], int] = {}
    verts: List[Vec3] = []
    poly_v_idxs: List[List[int]] = []
    poly_uvs: List[List[Vec2]] = []
    poly_mats: List[int] = []
    local_mats: List[bpy.types.Material] = []
    local_mat_idx: Dict[str, int] = {}

    for f_verts, f_uvs, tex, contents, surface, val in faces:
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
            mat = _get_or_create_material(tkey, resolver, mat_cache, contents=contents, surface=surface, value=val)
            mi = len(local_mats)
            local_mat_idx[tkey] = mi
            local_mats.append(mat)
        poly_v_idxs.append(idxs)
        poly_uvs.append(uvs_clean)
        poly_mats.append(mi)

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
    me.update()

    obj = bpy.data.objects.new(name, me)
    collection.objects.link(obj)
    return obj


def _parse_rgb_color(raw: str) -> Tuple[float, float, float]:
    parts = (raw or "").split()
    if len(parts) < 3:
        return (1.0, 1.0, 1.0)
    try:
        vals = [float(parts[0]), float(parts[1]), float(parts[2])]
        if max(vals) > 1.5:
            vals = [v / 255.0 for v in vals]
        return (max(0.0, min(1.0, vals[0])), max(0.0, min(1.0, vals[1])), max(0.0, min(1.0, vals[2])))
    except ValueError:
        return (1.0, 1.0, 1.0)


def _create_point_entity_object(
    classname: str,
    origin: Vec3,
    props: Dict[str, str],
    collection: bpy.types.Collection,
) -> bpy.types.Object:
    if classname == "light":
        ldata = bpy.data.lights.new(name="light", type="POINT")
        try:
            intensity = float(props.get("light", "300"))
        except ValueError:
            intensity = 300.0
        ldata.energy = max(1.0, intensity / 1.5)
        if "_color" in props:
            ldata.color = _parse_rgb_color(props["_color"])
        obj = bpy.data.objects.new(name="light", object_data=ldata)
    else:
        obj = bpy.data.objects.new(name=classname, object_data=None)
        obj.empty_display_type = "ARROWS"
        obj.empty_display_size = 0.75

    obj.location = origin
    if "angle" in props:
        try:
            obj.rotation_euler = (0.0, 0.0, math.radians(float(props["angle"])))
        except ValueError:
            pass
    ocfg = getattr(obj, "mmt_obj", None)
    if ocfg is not None:
        ocfg.custom_classname = classname
    obj["kp_classname"] = classname
    for k, v in props.items():
        if k in ("classname", "origin"):
            continue
        obj[f"kp_{k}"] = str(v)

    collection.objects.link(obj)
    return obj


def _apply_brush_entity_props(obj: bpy.types.Object, classname: str, props: Dict[str, str], *, is_structural: bool = False) -> None:
    ocfg = getattr(obj, "mmt_obj", None)
    if ocfg is None:
        return
    cls_low = (classname or "worldspawn").lower()
    role_map = {
        "func_detail": "FUNC_DETAIL",
        "func_detail_illusionary": "FUNC_DETAIL_ILLUSIONARY",
        "func_wall": "FUNC_WALL",
        "func_door": "FUNC_DOOR",
        "func_door_rotating": "FUNC_DOOR_ROTATING",
        "func_rotating": "FUNC_ROTATING",
        "trigger_push": "TRIGGER_PUSH",
        "trigger_hurt": "TRIGGER_HURT",
    }
    if cls_low == "worldspawn":
        ocfg.brush_role = "STRUCTURAL" if is_structural else "DETAIL"
    elif cls_low in role_map:
        ocfg.brush_role = role_map[cls_low]
    else:
        ocfg.brush_role = "CUSTOM"
        ocfg.custom_classname = classname

    if "_minlight" in props:
        ocfg.obj_minlight = str(props["_minlight"])
    if "_minlight_color" in props:
        ocfg.obj_minlight_color = str(props["_minlight_color"])
    if "_shadow" in props:
        ocfg.obj_shadow = str(props["_shadow"])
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

    for k, v in props.items():
        if k in ("classname", "_minlight", "_minlight_color", "_shadow", "_phong", "_phong_angle", "_phong_angle_concave", "_phong_group", "model"):
            continue
        obj[f"kp_{k}"] = str(v)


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
) -> Dict[str, int]:
    """Import a Kingpin/Quake 2 .map file (Valve-220 or Standard) into Blender."""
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

    root_col = bpy.data.collections.new(f"MAP_{in_p.stem}")
    context.scene.collection.children.link(root_col)
    ent_col = bpy.data.collections.new(f"MAP_{in_p.stem}_Entities")
    root_col.children.link(ent_col)

    mat_cache: Dict[str, bpy.types.Material] = {}
    mesh_objs = 0
    point_objs = 0
    ent_counts: Dict[str, int] = {}

    for ent in parsed.entities:
        if ent.classname == "worldspawn" and ent_counts.get("worldspawn", 0) == 0:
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
                    flist = [(f.verts, f.uvs, f.texture, f.contents, f.surface, f.value) for f in br.faces]
                    obj = _build_mesh_object(f"{base_name}_b{bi:04d}", flist, resolver, mat_cache, root_col, smooth=is_smooth)
                    if obj is not None:
                        is_struct = not any((f.contents & CONTENTS_DETAIL) for f in br.faces)
                        _apply_brush_entity_props(obj, ent.classname, ent.properties, is_structural=is_struct)
                        obj.mmt_obj.decompose_mode = "CONVEX"
                        mesh_objs += 1
            else:
                flist = [(f.verts, f.uvs, f.texture, f.contents, f.surface, f.value) for br in ent.brushes for f in br.faces]
                obj = _build_mesh_object(base_name, flist, resolver, mat_cache, root_col, smooth=is_smooth)
                if obj is not None:
                    is_struct = ent.classname == "worldspawn" and not all(
                        any((f.contents & CONTENTS_DETAIL) for f in br.faces) for br in ent.brushes
                    )
                    _apply_brush_entity_props(obj, ent.classname, ent.properties, is_structural=is_struct)
                    mesh_objs += 1
        elif import_entities and ent.classname != "worldspawn" and "origin" in ent.properties:
            parts = ent.properties["origin"].split()
            if len(parts) >= 3:
                try:
                    orig = (float(parts[0]) * scale, float(parts[1]) * scale, float(parts[2]) * scale)
                except ValueError:
                    orig = (0.0, 0.0, 0.0)
                _create_point_entity_object(ent.classname, orig, ent.properties, ent_col)
                point_objs += 1

    # Sync scene scale to inverse of import scale so re-export matches 1:1 automatically!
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
        flist = [(f.verts, f.uvs, f.texture, CONTENTS_DETAIL, f.flags, f.value) for f in mdl.faces]
        obj = _build_mesh_object(mdl.name, flist, resolver, mat_cache, root_col, smooth=False)
        if obj is not None:
            _apply_brush_entity_props(obj, mdl.classname, mdl.properties, is_structural=(mdl.model_index == 0))
            mesh_objs += 1

    point_objs = 0
    if import_entities:
        for pe in parsed.point_entities:
            _create_point_entity_object(pe.classname, pe.origin, pe.properties, ent_col)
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
