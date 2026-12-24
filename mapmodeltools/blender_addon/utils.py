"""Shared Blender helpers: centralized Quake<->Blender scale, i32 bitmasks, BMesh face attributes, KV sync & materials."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import bmesh
import bpy

from ..entity_defs import EntityClassDef, get_entity_def, get_entity_registry
from ..flags import (
    CONTENTS_AREAPORTAL,
    CONTENTS_DETAIL,
    CONTENTS_LADDER,
    CONTENTS_MONSTERCLIP,
    CONTENTS_ORIGIN,
    CONTENTS_PLAYERCLIP,
    SURF_ALPHA,
    SURF_HINT,
    SURF_NODRAW,
    SURF_SKIP,
    SURF_SKY,
    SURF_TRANS33,
    SURF_TRANS66,
    SURF_WNDW33,
    SURF_WNDW66,
    sanitize_texture_name,
    to_i32,
    to_u32,
)
from ..textures import TextureResolver

# Mesh FACE integer attribute names (round-tripped cleanly across .map <-> .blend <-> .bsp)
ATTR_FACE_OVERRIDE = "mmt_face_override"
ATTR_FACE_CONTENTS = "mmt_face_contents"
ATTR_FACE_SURFACE = "mmt_face_surface"
ATTR_FACE_VALUE = "mmt_face_value"
ATTR_BRUSH_ID = "mmt_brush_id"

# Role -> classname compatibility map for legacy v0.1.0 scenes
LEGACY_ROLE_TO_CLASS: Dict[str, str] = {
    "DETAIL": "worldspawn",
    "STRUCTURAL": "worldspawn",
    "PLAYERCLIP": "worldspawn",
    "FUNC_DETAIL": "func_detail",
    "FUNC_DETAIL_ILLUSIONARY": "func_detail_illusionary",
    "FUNC_WALL": "func_wall",
    "FUNC_DOOR": "func_door",
    "FUNC_DOOR_ROTATING": "func_door_rotating",
    "FUNC_ROTATING": "func_rotating",
    "TRIGGER_PUSH": "trigger_push",
    "TRIGGER_HURT": "trigger_hurt",
}

_KNOWN_AUTO_POINT_PREFIXES = (
    "info_", "dm_", "ctf_", "light", "junior", "target_", "path_", "func_timer",
    "func_clock", "trigger_relay", "trigger_always", "trigger_key", "trigger_elevator",
    "props", "weapon_", "ammo_", "item_", "key_", "pistol_mod_", "hmg_mod_",
    "cast_", "ai_guard", "ai_combat_spot", "ai_safespot", "pawn_o_matic",
    "misc_", "monster_", "smoke_", "rotating_light", "sfx_",
)

_RESOLVER_CACHE: Dict[str, TextureResolver] = {}


def get_scene_scale(scene: Optional[bpy.types.Scene]) -> float:
    scfg = getattr(scene, "mmt_settings", None) if scene is not None else None
    sc = float(getattr(scfg, "scale", 32.0) if scfg is not None else 32.0)
    return sc if sc > 1e-6 else 32.0


def quake_to_blend(units: float, scene: Optional[bpy.types.Scene]) -> float:
    return float(units) / get_scene_scale(scene)


def blend_to_quake(meters: float, scene: Optional[bpy.types.Scene]) -> float:
    return float(meters) * get_scene_scale(scene)


def get_scene_game(scene: Optional[bpy.types.Scene]) -> str:
    scfg = getattr(scene, "mmt_settings", None) if scene is not None else None
    return str(getattr(scfg, "game", "kingpin") or "kingpin")


def get_scene_extra_fgd(scene: Optional[bpy.types.Scene]) -> Optional[Path]:
    scfg = getattr(scene, "mmt_settings", None) if scene is not None else None
    raw = str(getattr(scfg, "extra_fgd_path", "") or "").strip()
    if not raw:
        return None
    p = Path(bpy.path.abspath(raw))
    return p if p.is_file() else None


def get_scene_resolver(scene: Optional[bpy.types.Scene]) -> TextureResolver:
    scfg = getattr(scene, "mmt_settings", None) if scene is not None else None
    raw = str(getattr(scfg, "gamedir", "") or "").strip()
    gd_key = str(Path(bpy.path.abspath(raw)).resolve()) if raw else ""
    res = _RESOLVER_CACHE.get(gd_key)
    if res is None:
        res = TextureResolver(gamedir=Path(gd_key) if gd_key else None)
        _RESOLVER_CACHE[gd_key] = res
    return res


def clear_resolver_cache() -> None:
    _RESOLVER_CACHE.clear()


def parse_kv_string(raw: str) -> Dict[str, str]:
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


def parse_rgb_triplet(raw: str) -> Tuple[float, float, float]:
    parts = (raw or "").split()
    if len(parts) < 3:
        return (1.0, 1.0, 1.0)
    try:
        vals = [float(parts[0]), float(parts[1]), float(parts[2])]
        if max(vals) > 1.5:
            vals = [v / 255.0 for v in vals]
        return (
            max(0.0, min(1.0, vals[0])),
            max(0.0, min(1.0, vals[1])),
            max(0.0, min(1.0, vals[2])),
        )
    except ValueError:
        return (1.0, 1.0, 1.0)


def format_rgb_triplet(rgb: Sequence[float], as_255: bool = False) -> str:
    r = max(0.0, min(1.0, float(rgb[0])))
    g = max(0.0, min(1.0, float(rgb[1])))
    b = max(0.0, min(1.0, float(rgb[2])))
    if as_255:
        return f"{int(round(r * 255))} {int(round(g * 255))} {int(round(b * 255))}"
    return f"{r:.3f} {g:.3f} {b:.3f}"


# ---------------------------------------------------------------------------
# Unified Object Classname, Spawnflags & KV helpers (MESH, EMPTY, LIGHT)
# ---------------------------------------------------------------------------

def get_obj_classname(obj: bpy.types.Object) -> str:
    ocfg = getattr(obj, "mmt_obj", None)
    if ocfg is not None:
        cls = (ocfg.classname or "").strip()
        if cls:
            return cls
        if obj.type == "MESH":
            role = getattr(ocfg, "brush_role", "DETAIL")
            if role == "CUSTOM" and (ocfg.custom_classname or "").strip():
                return ocfg.custom_classname.strip()
            if role in LEGACY_ROLE_TO_CLASS and role not in ("DETAIL", "STRUCTURAL", "PLAYERCLIP"):
                return LEGACY_ROLE_TO_CLASS[role]
            if (ocfg.custom_classname or "").strip():
                return ocfg.custom_classname.strip()
        else:
            if (ocfg.custom_classname or "").strip():
                return ocfg.custom_classname.strip()

    if "kp_classname" in obj:
        kp_c = str(obj["kp_classname"]).strip()
        if kp_c:
            return kp_c

    if obj.type == "MESH":
        return "worldspawn"
    if obj.type == "LIGHT":
        return "light"
    if obj.type == "EMPTY":
        base = obj.name.split(".", 1)[0].strip().lower()
        if base.startswith(_KNOWN_AUTO_POINT_PREFIXES):
            return base
    return ""


def set_obj_classname(obj: bpy.types.Object, classname: str) -> None:
    cls = (classname or "").strip()
    ocfg = getattr(obj, "mmt_obj", None)
    if ocfg is not None:
        ocfg.classname = cls
        if obj.type == "MESH":
            rev = {v: k for k, v in LEGACY_ROLE_TO_CLASS.items() if k not in ("DETAIL", "STRUCTURAL", "PLAYERCLIP")}
            if cls == "worldspawn":
                ocfg.brush_role = "STRUCTURAL" if ocfg.is_structural else "DETAIL"
            elif cls in rev:
                ocfg.brush_role = rev[cls]
            else:
                ocfg.brush_role = "CUSTOM"
                ocfg.custom_classname = cls
        else:
            ocfg.custom_classname = cls
    obj["kp_classname"] = cls


def get_obj_spawnflags(obj: bpy.types.Object) -> int:
    ocfg = getattr(obj, "mmt_obj", None)
    if ocfg is not None:
        sf = to_u32(ocfg.spawnflags)
        if sf:
            return sf
        for it in ocfg.kv_items:
            if it.key.strip().lower() == "spawnflags":
                try:
                    return to_u32(int(float(it.value)))
                except ValueError:
                    pass
    if "kp_spawnflags" in obj:
        try:
            return to_u32(int(float(str(obj["kp_spawnflags"]))))
        except ValueError:
            pass
    return 0


def set_obj_spawnflags(obj: bpy.types.Object, mask: int) -> None:
    ocfg = getattr(obj, "mmt_obj", None)
    u = to_u32(mask)
    if ocfg is not None:
        ocfg.spawnflags = to_i32(u)
        # Keep kv_items deduplicated (spawnflags lives in ocfg.spawnflags)
        for idx in range(len(ocfg.kv_items) - 1, -1, -1):
            if ocfg.kv_items[idx].key.strip().lower() == "spawnflags":
                ocfg.kv_items.remove(idx)
    if "kp_spawnflags" in obj:
        del obj["kp_spawnflags"]


def get_obj_kv_dict(obj: bpy.types.Object) -> Dict[str, str]:
    """Read unified entity key-values with lossless fallback for v0.1.0 legacy fields."""
    out: Dict[str, str] = {}
    ocfg = getattr(obj, "mmt_obj", None)

    # 1. Lowest priority: legacy custom props & semicolon string
    for k in obj.keys():
        if k.startswith("kp_") and k not in ("kp_classname", "kp_spawnflags"):
            out[k[3:]] = str(obj[k])
    if ocfg is not None:
        for k, v in parse_kv_string(ocfg.custom_kv_json).items():
            if k.lower() != "spawnflags":
                out[k] = v
        if (ocfg.obj_minlight or "").strip():
            out["_minlight"] = ocfg.obj_minlight.strip()
        if (ocfg.obj_minlight_color or "").strip():
            out["_minlight_color"] = ocfg.obj_minlight_color.strip()
        if (ocfg.obj_shadow or "").strip():
            out["_shadow"] = ocfg.obj_shadow.strip()

        # 2. Highest priority: unified kv_items collection
        for it in ocfg.kv_items:
            kk = (it.key or "").strip()
            if not kk or kk.lower() in ("classname", "origin", "spawnflags"):
                continue
            out[kk] = str(it.value)

    sf = get_obj_spawnflags(obj)
    if sf:
        out["spawnflags"] = str(sf)
    return out


def get_obj_kv_value(obj: bpy.types.Object, key: str, default: str = "") -> str:
    return get_obj_kv_dict(obj).get(key, default)


def set_obj_kv(obj: bpy.types.Object, key: str, value: str) -> None:
    k = (key or "").strip()
    if not k or k.lower() in ("classname", "origin"):
        return
    if k.lower() == "spawnflags":
        try:
            set_obj_spawnflags(obj, int(float(value or "0")))
        except ValueError:
            pass
        return
    ocfg = getattr(obj, "mmt_obj", None)
    if ocfg is None:
        obj[f"kp_{k}"] = str(value)
        return

    val = str(value)
    # Remove if empty string
    if val == "":
        for idx in range(len(ocfg.kv_items) - 1, -1, -1):
            if ocfg.kv_items[idx].key == k:
                ocfg.kv_items.remove(idx)
        if f"kp_{k}" in obj:
            del obj[f"kp_{k}"]
        if k == "_minlight":
            ocfg.obj_minlight = ""
        elif k == "_minlight_color":
            ocfg.obj_minlight_color = ""
        elif k == "_shadow":
            ocfg.obj_shadow = ""
        return

    for it in ocfg.kv_items:
        if it.key == k:
            it.value = val
            return
    ni = ocfg.kv_items.add()
    ni.key = k
    ni.value = val


def populate_obj_kv_from_dict(obj: bpy.types.Object, props: Dict[str, str], *, skip_keys: Sequence[str] = ("classname", "origin", "model")) -> None:
    ocfg = getattr(obj, "mmt_obj", None)
    if ocfg is None:
        return
    ocfg.kv_items.clear()
    ocfg.spawnflags = 0
    skip_set = set(skip_keys)
    for k, v in props.items():
        if k in skip_set or k.startswith("_tb_"):
            continue
        if k.lower() == "spawnflags":
            try:
                ocfg.spawnflags = to_i32(int(float(v)))
            except ValueError:
                pass
            continue
        ni = ocfg.kv_items.add()
        ni.key = str(k)
        ni.value = str(v)


# ---------------------------------------------------------------------------
# Material Flags, Viewport Styling & Shared Game Texture Creation
# ---------------------------------------------------------------------------

def get_mat_masks(mat: Optional[bpy.types.Material]) -> Tuple[int, int, int]:
    """Return (contents_u32, surface_u32, light_value) for a Blender material."""
    if mat is None:
        return (CONTENTS_DETAIL, 0, 0)
    mmt = getattr(mat, "mmt_mat", None)
    if mmt is None:
        return (CONTENTS_DETAIL, 0, 0)
    return (mmt.contents_mask(), mmt.surface_mask(), int(mmt.light_value))


def configure_material_viewport(mat: bpy.types.Material, contents: int, surface: int, tex_name: str = "") -> None:
    """Give special utility volumes (Clip, Trigger, Hint, Origin, AreaPortal, Glass) clear TrenchBroom colors."""
    tl = (tex_name or mat.name or "").lower()
    tint: Optional[Tuple[float, float, float, float]] = None
    if (contents & CONTENTS_ORIGIN) or tl.endswith("origin"):
        tint = (0.95, 0.55, 0.10, 0.65)
    elif (contents & CONTENTS_AREAPORTAL) or "areaportal" in tl:
        tint = (0.85, 0.20, 0.85, 0.55)
    elif (contents & CONTENTS_LADDER):
        tint = (0.95, 0.85, 0.15, 0.50)
    elif (contents & (CONTENTS_PLAYERCLIP | CONTENTS_MONSTERCLIP)) or tl.endswith("clip"):
        tint = (0.90, 0.20, 0.20, 0.35)
    elif "trigger" in tl:
        tint = (0.95, 0.60, 0.10, 0.35)
    elif (surface & SURF_HINT) or tl.endswith("hint"):
        tint = (0.15, 0.85, 0.35, 0.35)
    elif (surface & SURF_SKIP) or tl.endswith("skip"):
        tint = (0.50, 0.50, 0.55, 0.20)
    elif (surface & SURF_SKY) or tl.endswith("_sky"):
        tint = (0.35, 0.70, 1.00, 0.85)
    elif (surface & SURF_NODRAW) or "nodraw" in tl:
        tint = (0.35, 0.35, 0.40, 0.45)

    if tint is not None:
        mat.diffuse_color = tint
        if hasattr(mat, "blend_method") and tint[3] < 0.95:
            try:
                mat.blend_method = "BLEND"
            except Exception:
                pass
    elif surface & (SURF_ALPHA | SURF_TRANS33 | SURF_TRANS66 | SURF_WNDW33 | SURF_WNDW66):
        alpha = 0.35 if (surface & (SURF_TRANS33 | SURF_WNDW33)) else 0.66
        mat.diffuse_color = (0.8, 0.9, 1.0, alpha)
        if hasattr(mat, "blend_method"):
            try:
                mat.blend_method = "BLEND"
            except Exception:
                pass


def get_or_create_game_material(
    tex_name: str,
    resolver: TextureResolver,
    mat_cache: Optional[Dict[str, bpy.types.Material]] = None,
    *,
    contents: int = CONTENTS_DETAIL,
    surface: int = 0,
    value: int = 0,
) -> bpy.types.Material:
    key = sanitize_texture_name(tex_name, "common/0_default")
    if mat_cache is not None and key in mat_cache:
        return mat_cache[key]

    existing = bpy.data.materials.get(key)
    mat = existing or bpy.data.materials.new(name=key)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        nt.nodes.clear()
        out_n = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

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
            if (surface & SURF_ALPHA) and "Alpha" in bsdf.inputs:
                nt.links.new(tex_node.outputs["Alpha"], bsdf.inputs["Alpha"])
        except Exception:
            pass

    if existing is None:
        mmt = getattr(mat, "mmt_mat", None)
        if mmt is not None:
            mmt.texture_override = key
            mmt.apply_masks(contents, surface, value)
        configure_material_viewport(mat, contents, surface, key)

    if mat_cache is not None:
        mat_cache[key] = mat
    return mat


def apply_entity_viewport_style(
    obj: bpy.types.Object,
    classname: str,
    scene: Optional[bpy.types.Scene],
) -> None:
    """Apply TrenchBroom-style display color, bounding size, and wire/bounds hint to an entity object."""
    game = get_scene_game(scene)
    fgd_p = get_scene_extra_fgd(scene)
    edef: Optional[EntityClassDef] = get_entity_def(classname, game=game, extra_fgd_path=fgd_p)
    cls_low = (classname or "").lower()

    if edef is not None:
        r, g, b = edef.color
        obj.color = (r, g, b, 0.85)
    if obj.type == "EMPTY":
        obj.empty_display_type = "ARROWS"
        if edef is not None and edef.bounds is not None:
            mn, mx = edef.bounds
            half_xy = max(abs(mx[0] - mn[0]), abs(mx[1] - mn[1])) * 0.5
            obj.empty_display_size = max(0.2, quake_to_blend(half_xy, scene))
        else:
            obj.empty_display_size = max(0.25, quake_to_blend(16.0, scene))
    elif obj.type == "MESH":
        if cls_low.startswith(("trigger_", "ai_")) or cls_low in ("func_areaportal", "func_killbox"):
            obj.display_type = "WIRE"


# ---------------------------------------------------------------------------
# Edit-Mode BMesh Per-Face Attribute Helpers (safe while obj.mode == 'EDIT')
# ---------------------------------------------------------------------------

def ensure_bmesh_face_layers(bm: bmesh.types.BMesh):
    ov = bm.faces.layers.int.get(ATTR_FACE_OVERRIDE) or bm.faces.layers.int.new(ATTR_FACE_OVERRIDE)
    co = bm.faces.layers.int.get(ATTR_FACE_CONTENTS) or bm.faces.layers.int.new(ATTR_FACE_CONTENTS)
    su = bm.faces.layers.int.get(ATTR_FACE_SURFACE) or bm.faces.layers.int.new(ATTR_FACE_SURFACE)
    va = bm.faces.layers.int.get(ATTR_FACE_VALUE) or bm.faces.layers.int.new(ATTR_FACE_VALUE)
    return ov, co, su, va


def read_bmesh_face_flags(
    obj: bpy.types.Object,
    bm: bmesh.types.BMesh,
    face: bmesh.types.BMFace,
) -> Tuple[bool, int, int, int]:
    """Return (has_override, contents_u32, surface_u32, value) for a live Edit-Mode BMFace."""
    ov_l = bm.faces.layers.int.get(ATTR_FACE_OVERRIDE)
    co_l = bm.faces.layers.int.get(ATTR_FACE_CONTENTS)
    su_l = bm.faces.layers.int.get(ATTR_FACE_SURFACE)
    va_l = bm.faces.layers.int.get(ATTR_FACE_VALUE)

    if ov_l is not None and face[ov_l] != 0:
        c = to_u32(face[co_l]) if co_l is not None else CONTENTS_DETAIL
        s = to_u32(face[su_l]) if su_l is not None else 0
        v = int(face[va_l]) if va_l is not None else 0
        return (True, c, s, v)

    mats = obj.data.materials
    mat = mats[face.material_index] if (mats and 0 <= face.material_index < len(mats)) else None
    c, s, v = get_mat_masks(mat)
    return (False, c, s, v)


def resolve_mesh_face_texture_and_size(
    obj: bpy.types.Object,
    mat_index: int,
    scene: Optional[bpy.types.Scene],
) -> Tuple[str, Tuple[int, int]]:
    mats = obj.data.materials
    mat = mats[mat_index] if (mats and 0 <= mat_index < len(mats)) else None
    scfg = getattr(scene, "mmt_settings", None) if scene is not None else None
    default_tex = str(getattr(scfg, "default_texture", "common/0_default") or "common/0_default")
    resolver = get_scene_resolver(scene)
    if mat is None:
        t = sanitize_texture_name(default_tex)
        return t, resolver.get_size(t)
    mmt = getattr(mat, "mmt_mat", None)
    if mmt and mmt.texture_override.strip():
        t = sanitize_texture_name(mmt.texture_override.strip(), default_tex)
    else:
        t = sanitize_texture_name(mat.name, default_tex)
    # Check Blender image size first
    if mat.use_nodes and mat.node_tree:
        for n in mat.node_tree.nodes:
            if n.type == "TEX_IMAGE" and getattr(n, "image", None) is not None:
                im = n.image
                if len(im.size) >= 2 and im.size[0] > 0 and im.size[1] > 0:
                    return t, (int(im.size[0]), int(im.size[1]))
    return t, resolver.get_size(t)


def get_parent_entity_root(obj: bpy.types.Object) -> Optional[bpy.types.Object]:
    """If `obj` belongs to a parent-child brush entity (e.g. door leaf + origin brush), return its root."""
    cur = obj
    root = obj
    visited: set[int] = set()
    while cur.parent is not None and id(cur.parent) not in visited:
        visited.add(id(cur.parent))
        p = cur.parent
        p_cls = get_obj_classname(p)
        if p.type in ("MESH", "EMPTY") and p_cls and p_cls != "worldspawn":
            root = p
        cur = p
    if root is not obj:
        return root
    # Check if `obj` itself is a non-world brush entity root with child MESHes
    my_cls = get_obj_classname(obj)
    if my_cls and my_cls != "worldspawn" and any(ch.type == "MESH" for ch in obj.children_recursive):
        return obj
    return None


def iter_entity_members(root: bpy.types.Object) -> List[bpy.types.Object]:
    out = [root]
    for ch in root.children_recursive:
        if ch.type == "MESH":
            out.append(ch)
    return out
