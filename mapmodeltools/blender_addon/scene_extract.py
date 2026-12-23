"""Extract Blender scene meshes, materials, UV layers, Lights, Empties & worldspawn lighting keys."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import bpy

from ..exporter import ExportSettings
from ..flags import CONTENTS_DETAIL, CONTENTS_PLAYERCLIP, SURF_NODRAW, sanitize_texture_name
from ..map_writer import PointEntity
from ..math3d import Vec2, Vec3
from ..mesh_decompose import MaterialSpec, MeshObject
from ..textures import TextureResolver

_KNOWN_POINT_ENTITIES = {
    "info_player_start",
    "info_player_deathmatch",
    "info_player_coop",
    "info_gang_start",
    "info_crash_start",
    "info_null",
    "info_notnull",
    "dm_safebag",
    "dm_cashspawn",
    "light",
    "lightflare",
    "target_speaker",
    "target_splash",
    "target_earthquake",
    "props_steam_machine",
    "func_timer",
    "path_corner",
}


def _parse_kv_string(raw: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for chunk in (raw or "").split(";"):
        chunk = chunk.strip()
        if not chunk or "=" not in chunk:
            continue
        k, v = chunk.split("=", 1)
        k, v = k.strip(), v.strip()
        if k:
            out[k] = v
    return out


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


def _material_to_spec(
    mat: Optional[bpy.types.Material],
    default_texture: str,
    resolver: TextureResolver,
    *,
    role: str = "DETAIL",
) -> MaterialSpec:
    if role == "PLAYERCLIP":
        return MaterialSpec(
            name="playerclip",
            texture="common/0_clip",
            tex_size=(128, 128),
            contents=CONTENTS_PLAYERCLIP,
            surface=SURF_NODRAW,
            value=0,
        )

    if mat is None:
        tname = sanitize_texture_name(default_texture)
        return MaterialSpec(
            name="default",
            texture=tname,
            tex_size=resolver.get_size(tname),
            contents=0 if role == "STRUCTURAL" else CONTENTS_DETAIL,
            surface=0,
            value=0,
        )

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

    return MaterialSpec(
        name=mat.name,
        texture=tex_name,
        tex_size=tex_size,
        contents=contents,
        surface=surface,
        value=value,
        is_structural=(role == "STRUCTURAL"),
    )


def _role_to_entity_and_detail(role: str, custom_cls: str) -> Tuple[str, Optional[bool]]:
    if role == "STRUCTURAL":
        return "worldspawn", False
    if role == "DETAIL":
        return "worldspawn", True
    if role == "PLAYERCLIP":
        return "worldspawn", None
    if role == "CUSTOM":
        return (custom_cls.strip() or "worldspawn"), None
    return role.lower(), None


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
    """Read evaluated Blender objects, lights, empties, and preserved worldspawn keys into export models."""
    scene = context.scene
    scfg = getattr(scene, "mmt_settings", None)
    depsgraph = context.evaluated_depsgraph_get()

    scale = float(scale_override if scale_override is not None else (scfg.scale if scfg else 32.0))
    grid_snap = float(snap_override if snap_override is not None else (scfg.grid_snap if scfg else 0.0))
    default_tex = default_texture_override or (scfg.default_texture if scfg else "common/0_default")
    do_lights = bool(export_lights_override if export_lights_override is not None else (scfg.export_lights if scfg else True))
    do_empties = bool(export_empties_override if export_empties_override is not None else (scfg.export_empties if scfg else True))

    gd_raw = str(gamedir_override) if gamedir_override else (bpy.path.abspath(scfg.gamedir) if (scfg and scfg.gamedir.strip()) else "")
    resolver = TextureResolver(gamedir=Path(gd_raw) if gd_raw.strip() else None)

    # Start with any extra preserved worldspawn keyvalues imported from an earlier .map/.bsp!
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
        for attr, ws_key in (
            ("minlight", "_minlight"),
            ("minlight_color", "_minlight_color"),
            ("sunlight", "_sunlight"),
            ("sunlight_color", "_sunlight_color"),
            ("sun_mangle", "_sun_mangle"),
            ("sunlight2", "_sunlight2"),
            ("sunlight2_color", "_sunlight2_color"),
            ("dirt", "_dirt"),
            ("bouncestyled", "_bouncestyled"),
            ("fogdensity", "fogdensity"),
            ("fogval", "fogval"),
        ):
            val = str(getattr(scfg, attr, "") or "").strip()
            if val:
                worldspawn_kv[ws_key] = val

    meshes_out: List[MeshObject] = []
    point_ents: List[PointEntity] = []

    objs = list(context.selected_objects) if selected_only else list(scene.objects)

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
                if not me.polygons or not me.vertices:
                    continue
                mw = eval_obj.matrix_world
                neg_scale = mw.determinant() < 0.0
                verts: List[Vec3] = []
                for v in me.vertices:
                    wp = mw @ v.co
                    verts.append((float(wp.x) * scale, float(wp.y) * scale, float(wp.z) * scale))

                uv_layer = me.uv_layers.active.data if (me.uv_layers and me.uv_layers.active) else None
                faces: List[List[int]] = []
                face_uvs: List[Optional[List[Vec2]]] = []
                face_mats: List[int] = []
                face_smooth: List[bool] = []

                for poly in me.polygons:
                    l_idxs = list(poly.loop_indices)
                    if len(l_idxs) < 3:
                        continue
                    v_idxs = [int(me.loops[li].vertex_index) for li in l_idxs]
                    f_uv = [(float(uv_layer[li].uv.x), float(uv_layer[li].uv.y)) for li in l_idxs] if uv_layer else None
                    if neg_scale:
                        v_idxs.reverse()
                        if f_uv:
                            f_uv.reverse()
                    faces.append(v_idxs)
                    face_uvs.append(f_uv)
                    face_mats.append(int(poly.material_index))
                    face_smooth.append(bool(poly.use_smooth))

                role = ocfg.brush_role if ocfg else "DETAIL"
                custom_cls = ocfg.custom_classname if ocfg else ""
                if structural_override is True:
                    role = "STRUCTURAL"
                ent_cls, force_detail = _role_to_entity_and_detail(role, custom_cls)

                mat_specs: List[MaterialSpec] = []
                if me.materials:
                    for mslot in me.materials:
                        mat_specs.append(_material_to_spec(mslot, default_tex, resolver, role=role))
                else:
                    mat_specs.append(_material_to_spec(None, default_tex, resolver, role=role))

                ent_kv = _parse_kv_string(ocfg.custom_kv_json if ocfg else "")
                if ocfg is not None:
                    if ocfg.obj_minlight.strip():
                        ent_kv["_minlight"] = ocfg.obj_minlight.strip()
                    if ocfg.obj_minlight_color.strip():
                        ent_kv["_minlight_color"] = ocfg.obj_minlight_color.strip()
                    if ocfg.obj_shadow.strip():
                        ent_kv["_shadow"] = ocfg.obj_shadow.strip()
                for k in obj.keys():
                    if k.startswith("kp_") and k not in ("kp_classname",):
                        ent_kv[k[3:]] = str(obj[k])
                if "kp_classname" in obj and not custom_cls:
                    ent_cls = str(obj["kp_classname"]).strip() or ent_cls

                # If per-object lighting keys (_minlight / _shadow) were set on a worldspawn mesh,
                # automatically promote it to a func_group so ericw-tools applies those keys!
                if ent_cls == "worldspawn" and any(k in ent_kv for k in ("_minlight", "_minlight_color", "_shadow")):
                    ent_cls = "func_group"

                eff_mode = (mode_override or (ocfg.decompose_mode if ocfg else "AUTO")).upper()
                if role == "PLAYERCLIP" and eff_mode == "AUTO":
                    eff_mode = "HULL"

                meshes_out.append(
                    MeshObject(
                        name=obj.name,
                        verts=verts,
                        faces=faces,
                        face_uvs=face_uvs if uv_layer is not None else None,
                        face_mat_indices=face_mats,
                        face_smooth=face_smooth,
                        materials=mat_specs,
                        mode=eff_mode,
                        entity_class=ent_cls,
                        entity_kv=ent_kv,
                        force_detail=force_detail,
                        shell_thickness=float(thickness_override if thickness_override is not None else (ocfg.shell_thickness if ocfg else 8.0)),
                        terrain_base_pad=float(terrain_pad_override if terrain_pad_override is not None else (ocfg.terrain_base_pad if ocfg else 32.0)),
                        phong_angle=float(phong_angle_override if phong_angle_override is not None else (ocfg.phong_angle if ocfg else 65.0)),
                        phong_group=int(ocfg.phong_group if ocfg else 0),
                        grid_snap=grid_snap,
                        use_uvs=bool(use_uvs_override if use_uvs_override is not None else (ocfg.use_uvs if ocfg else True)),
                        uv_fallback_scale=float(uv_scale_override if uv_scale_override is not None else (ocfg.uv_fallback_scale if ocfg else 1.0)),
                    )
                )
            finally:
                eval_obj.to_mesh_clear()

        # --- 2. Blender Lights -> Kingpin/Q2 `light` or worldspawn `_sunlight` ---
        elif obj.type == "LIGHT" and do_lights:
            ldata = obj.data
            loc = obj.matrix_world.translation
            origin: Vec3 = (float(loc.x) * scale, float(loc.y) * scale, float(loc.z) * scale)
            col = ldata.color
            col_str = f"{col[0]:.3f} {col[1]:.3f} {col[2]:.3f}"
            if ldata.type == "SUN":
                from mathutils import Vector

                fwd = obj.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))
                fwd.normalize()
                yaw = math.degrees(math.atan2(fwd.y, fwd.x))
                pitch = math.degrees(math.asin(max(-1.0, min(1.0, fwd.z))))
                worldspawn_kv.setdefault("_sunlight", str(max(20, int(round(ldata.energy * 35.0)))))
                worldspawn_kv.setdefault("_sunlight_color", col_str)
                worldspawn_kv.setdefault("_sun_mangle", f"{yaw:.1f} {pitch:.1f} 0")
            else:
                props: Dict[str, str] = {}
                for k in obj.keys():
                    if k.startswith("kp_") and k != "kp_classname":
                        props[k[3:]] = str(obj[k])
                if "light" not in props:
                    props["light"] = str(max(40, min(4000, int(round(max(1.0, ldata.energy) * 1.5)))))
                props.setdefault("_color", col_str)
                if ldata.type == "SPOT" and "_cone" not in props:
                    props["_cone"] = str(int(round(math.degrees(ldata.spot_size) * 0.5)))
                cls = str(obj.get("kp_classname") or "light")
                point_ents.append(PointEntity(cls, origin, props))

        # --- 3. Blender Empties -> Point Entities ---
        elif obj.type == "EMPTY" and do_empties:
            cls = ""
            if ocfg and ocfg.custom_classname.strip():
                cls = ocfg.custom_classname.strip()
            elif "kp_classname" in obj:
                cls = str(obj["kp_classname"]).strip()
            else:
                base = obj.name.split(".", 1)[0].strip().lower()
                if base in _KNOWN_POINT_ENTITIES:
                    cls = base
            if not cls:
                continue
            loc = obj.matrix_world.translation
            origin = (float(loc.x) * scale, float(loc.y) * scale, float(loc.z) * scale)
            props = _parse_kv_string(ocfg.custom_kv_json if ocfg else "")
            for k in obj.keys():
                if k.startswith("kp_") and k != "kp_classname":
                    props[k[3:]] = str(obj[k])
            if "angle" not in props and "angles" not in props:
                yaw_deg = math.degrees(obj.matrix_world.to_euler().z)
                props["angle"] = str(int(round(yaw_deg)) % 360)
            point_ents.append(PointEntity(cls, origin, props))

    settings = ExportSettings(
        game=game_override or (scfg.game if scfg else "kingpin"),
        map_format=map_format_override or (scfg.map_format if scfg else "valve220"),
        sky=scfg.sky if scfg else "sr",
        map_message=scfg.map_message if scfg else "",
        worldspawn_kv=worldspawn_kv,
        wrap_skybox=bool(scfg.wrap_skybox) if scfg else False,
        skybox_pad=float(scfg.skybox_pad) if scfg else 256.0,
        add_default_spawn=bool(scfg.add_default_spawn) if scfg else False,
    )
    return meshes_out, point_ents, settings
