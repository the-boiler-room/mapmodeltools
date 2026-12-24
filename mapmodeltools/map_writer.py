"""Valve-220 .map serializer for Kingpin: Life of Crime, Quake 2, TrenchBroom, and ericw-tools 2.0."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .flags import (
    CONTENTS_DETAIL,
    SURF_NODRAW,
    SURF_SKY,
    sanitize_kingpin_flags,
    sanitize_texture_name,
)
from .math3d import Vec3, fmt_num, vdot
from .mesh_decompose import BrushFace, ConvexBrush
from .uv_valve220 import box_project_uv, valve220_to_standard_q2


@dataclass
class PointEntity:
    classname: str
    origin: Vec3
    properties: Dict[str, str] = field(default_factory=dict)


@dataclass
class MapDocument:
    game: str = "kingpin"              # "kingpin" | "quake2"
    map_format: str = "valve220"       # "valve220" (TrenchBroom/ericw) | "standard" (QuArK/KPRadiant/Q2)
    sky: str = "sr"
    message: str = ""
    worldspawn_kv: Dict[str, str] = field(default_factory=dict)
    world_brushes: List[ConvexBrush] = field(default_factory=list)
    brush_entities: List[Tuple[str, Dict[str, str], List[ConvexBrush]]] = field(default_factory=list)
    point_entities: List[PointEntity] = field(default_factory=list)
    wrap_skybox: bool = False
    skybox_pad: float = 256.0
    skybox_thickness: float = 32.0
    skybox_texture: str = "common/0_sky"
    add_default_spawn: bool = False


def _sanitize_kv_token(val: str, max_bytes: int = 126) -> str:
    """Escape raw CR/LF into literal \\n (Kingpin ED_NewString safe) and obey COM_Parse <=127B limit."""
    s = str(val or "").replace("\r\n", "\\n").replace("\r", "\\n").replace("\n", "\\n").replace('"', "'")
    enc = s.encode("utf-8", errors="ignore")
    if len(enc) > max_bytes:
        s = enc[:max_bytes].decode("utf-8", errors="ignore")
    return s


def format_brush_face(
    face: BrushFace,
    *,
    game: str = "kingpin",
    map_format: str = "valve220",
    is_structural: bool = False,
) -> Tuple[str, List[str]]:
    tex = sanitize_texture_name(face.texture)
    c, s, warns = sanitize_kingpin_flags(face.contents, face.surface, is_structural=is_structural, game=game)
    uv = face.uv
    pts = (
        f"( {fmt_num(face.p1[0])} {fmt_num(face.p1[1])} {fmt_num(face.p1[2])} ) "
        f"( {fmt_num(face.p2[0])} {fmt_num(face.p2[1])} {fmt_num(face.p2[2])} ) "
        f"( {fmt_num(face.p3[0])} {fmt_num(face.p3[1])} {fmt_num(face.p3[2])} ) "
    )
    if (map_format or "valve220").lower() == "standard":
        if abs(vdot(uv.u_axis, uv.v_axis)) > 0.05:
            warns.append(
                "Standard Q2 format approximates sheared/non-orthogonal Valve-220 UVs; use Valve-220 for exact UV lock."
            )
        u_off, v_off, rot, su, sv = valve220_to_standard_q2(face.normal, uv, sample_point=face.p1)
        line = (
            f"{pts}{tex} "
            f"{fmt_num(u_off)} {fmt_num(v_off)} {fmt_num(rot)} {fmt_num(su)} {fmt_num(sv)} "
            f"{c} {s} {int(face.value)}"
        )
    else:
        line = (
            f"{pts}{tex} "
            f"[ {fmt_num(uv.u_axis[0])} {fmt_num(uv.u_axis[1])} {fmt_num(uv.u_axis[2])} {fmt_num(uv.u_offset)} ] "
            f"[ {fmt_num(uv.v_axis[0])} {fmt_num(uv.v_axis[1])} {fmt_num(uv.v_axis[2])} {fmt_num(uv.v_offset)} ] "
            f"{fmt_num(uv.rotation)} {fmt_num(uv.scale_u)} {fmt_num(uv.scale_v)} "
            f"{c} {s} {int(face.value)}"
        )
    return line, warns


def make_axis_box_brush(
    x0: float,
    y0: float,
    z0: float,
    x1: float,
    y1: float,
    z1: float,
    tex_by_side: Dict[str, str],
    *,
    contents: int = 0,
    flags_by_side: Optional[Dict[str, int]] = None,
) -> ConvexBrush:
    """Create a 6-plane structural axis-aligned box brush (used for optional skybox hull wrapper)."""
    fmap = flags_by_side or {}
    # Each tuple: (side_name, p1, p2, p3) where (p2 - p1) x (p3 - p1) points INWARD!
    sides = [
        ("west",   (x0, y0, z0), (x0, y1, z1), (x0, y0, z1), (-1.0, 0.0, 0.0), -x0),
        ("east",   (x1, y0, z0), (x1, y1, z1), (x1, y1, z0), ( 1.0, 0.0, 0.0),  x1),
        ("south",  (x0, y0, z0), (x1, y0, z1), (x1, y0, z0), ( 0.0,-1.0, 0.0), -y0),
        ("north",  (x0, y1, z0), (x1, y1, z1), (x0, y1, z1), ( 0.0, 1.0, 0.0),  y1),
        ("bottom", (x0, y0, z0), (x1, y1, z0), (x0, y1, z0), ( 0.0, 0.0,-1.0), -z0),
        ("top",    (x0, y0, z1), (x1, y1, z1), (x1, y0, z1), ( 0.0, 0.0, 1.0),  z1),
    ]
    bfaces: List[BrushFace] = []
    for sname, p1, p2, p3, n, d in sides:
        tex = tex_by_side.get(sname, tex_by_side.get("default", "common/0_nodraw"))
        sf = fmap.get(sname, fmap.get("default", 0))
        bfaces.append(
            BrushFace(
                p1=p1,
                p2=p2,
                p3=p3,
                normal=n,
                d=d,
                texture=tex,
                uv=box_project_uv(n, 1.0, 1.0),
                contents=contents,
                surface=sf,
                value=0,
            )
        )
    return ConvexBrush(faces=bfaces, source_name="skybox_hull")


def build_skybox_shell(
    brushes: Sequence[ConvexBrush],
    point_entities: Sequence[PointEntity],
    *,
    pad: float = 256.0,
    thickness: float = 32.0,
    sky_tex: str = "common/0_sky",
) -> Tuple[List[ConvexBrush], Vec3]:
    """Generate 6 airtight structural skybox slabs enclosing all exported geometry and entities."""
    xs: List[float] = []
    ys: List[float] = []
    zs: List[float] = []
    for b in brushes:
        for f in b.faces:
            for p in (f.p1, f.p2, f.p3):
                xs.append(p[0])
                ys.append(p[1])
                zs.append(p[2])
    for pe in point_entities:
        xs.append(pe.origin[0])
        ys.append(pe.origin[1])
        zs.append(pe.origin[2])

    if not xs:
        x0, y0, z0, x1, y1, z1 = -256.0, -256.0, -128.0, 256.0, 256.0, 256.0
    else:
        p = max(64.0, float(pad))
        x0 = float(int(min(xs) - p) // 16 * 16)
        y0 = float(int(min(ys) - p) // 16 * 16)
        z0 = float(int(min(zs) - p) // 16 * 16)
        x1 = float((int(max(xs) + p) // 16 + 1) * 16)
        y1 = float((int(max(ys) + p) // 16 + 1) * 16)
        z1 = float((int(max(zs) + p) // 16 + 1) * 16)

    t = max(16.0, float(thickness))
    sky_t = sanitize_texture_name(sky_tex, "common/0_sky")
    nodraw_t = "common/0_nodraw"

    slabs = [
        # Floor (inner top = sky, exterior = nodraw)
        make_axis_box_brush(
            x0 - t, y0 - t, z0 - t, x1 + t, y1 + t, z0,
            {"default": nodraw_t, "top": sky_t},
            flags_by_side={"default": SURF_NODRAW, "top": SURF_SKY},
        ),
        # Ceiling (inner bottom = sky)
        make_axis_box_brush(
            x0 - t, y0 - t, z1, x1 + t, y1 + t, z1 + t,
            {"default": nodraw_t, "bottom": sky_t},
            flags_by_side={"default": SURF_NODRAW, "bottom": SURF_SKY},
        ),
        # West wall (inner east = sky)
        make_axis_box_brush(
            x0 - t, y0 - t, z0, x0, y1 + t, z1,
            {"default": nodraw_t, "east": sky_t},
            flags_by_side={"default": SURF_NODRAW, "east": SURF_SKY},
        ),
        # East wall (inner west = sky)
        make_axis_box_brush(
            x1, y0 - t, z0, x1 + t, y1 + t, z1,
            {"default": nodraw_t, "west": sky_t},
            flags_by_side={"default": SURF_NODRAW, "west": SURF_SKY},
        ),
        # South wall (inner north = sky)
        make_axis_box_brush(
            x0, y0 - t, z0, x1, y0, z1,
            {"default": nodraw_t, "north": sky_t},
            flags_by_side={"default": SURF_NODRAW, "north": SURF_SKY},
        ),
        # North wall (inner south = sky)
        make_axis_box_brush(
            x0, y1, z0, x1, y1 + t, z1,
            {"default": nodraw_t, "south": sky_t},
            flags_by_side={"default": SURF_NODRAW, "south": SURF_SKY},
        ),
    ]
    spawn_pt = ((x0 + x1) * 0.5, y0 + max(64.0, p * 0.4) if xs else 0.0, z0 + 64.0)
    return slabs, spawn_pt


def serialize_map(doc: MapDocument) -> Tuple[str, List[str]]:
    """Serialize a MapDocument to strict Valve-220 .map text with zero _tb_* keys."""
    lines: List[str] = []
    warnings: List[str] = []
    seen_warns: set[str] = set()

    def _add_warns(ws: Sequence[str]) -> None:
        for w in ws:
            if w not in seen_warns:
                seen_warns.add(w)
                warnings.append(w)

    mfmt = (doc.map_format or "valve220").lower()
    game_label = "Kingpin" if doc.game == "kingpin" else "Quake2"
    lines.append(f"// Game: {game_label}")
    lines.append("// Format: Quake2 (Valve)" if mfmt == "valve220" else "// Format: Quake2")
    lines.append("// Exported by mapmodeltools (https://github.com/the-boiler-room/mapmodeltools)")

    all_brushes_for_bounds: List[ConvexBrush] = list(doc.world_brushes)
    for _, _, b_list in doc.brush_entities:
        all_brushes_for_bounds.extend(b_list)

    # Split world_brushes into plain worldspawn vs smooth func_group (_phong 1)
    plain_world: List[ConvexBrush] = []
    phong_groups: Dict[Tuple[int, int], List[ConvexBrush]] = {}
    for b in doc.world_brushes:
        if b.smooth and b.phong_angle > 0.0:
            key = (int(round(b.phong_angle)), int(b.phong_group))
            phong_groups.setdefault(key, []).append(b)
        else:
            plain_world.append(b)

    spawn_fallback: Optional[Vec3] = None
    if doc.wrap_skybox:
        slabs, spawn_fallback = build_skybox_shell(
            all_brushes_for_bounds,
            doc.point_entities,
            pad=doc.skybox_pad,
            thickness=doc.skybox_thickness,
            sky_tex=doc.skybox_texture,
        )
        plain_world = slabs + plain_world

    # --- Entity 0: worldspawn ---
    lines.append("{")
    lines.append('"classname" "worldspawn"')
    if mfmt == "valve220":
        lines.append('"Version" "220"')
    ws_kv: Dict[str, str] = {}
    if doc.sky:
        ws_kv["sky"] = doc.sky
    if doc.message:
        ws_kv["message"] = doc.message
    if doc.game == "kingpin":
        ws_kv.setdefault("_bouncestyled", "0")
        ws_kv.setdefault("_dirt", "1")
    for k, v in doc.worldspawn_kv.items():
        if k.startswith("_tb_") or k in ("classname", "Version"):
            continue
        if v != "":
            ws_kv[k] = v
    for k, v in ws_kv.items():
        lines.append(f'"{_sanitize_kv_token(k)}" "{_sanitize_kv_token(v)}"')

    for b in plain_world:
        is_struct = not any((f.contents & CONTENTS_DETAIL) for f in b.faces)
        lines.append("{")
        for f in b.faces:
            fl, fw = format_brush_face(f, game=doc.game, map_format=mfmt, is_structural=is_struct)
            _add_warns(fw)
            lines.append(fl)
        lines.append("}")
    lines.append("}")

    # --- Smooth Phong func_groups (ericw-tools 2.0 native smoothing!) ---
    for (p_angle, p_group), grp_brushes in sorted(phong_groups.items()):
        lines.append("{")
        lines.append('"classname" "func_group"')
        lines.append('"_phong" "1"')
        lines.append(f'"_phong_angle" "{p_angle}"')
        lines.append(f'"_phong_angle_concave" "{p_angle}"')
        if p_group > 0:
            lines.append(f'"_phong_group" "{p_group}"')
        for b in grp_brushes:
            is_struct = not any((f.contents & CONTENTS_DETAIL) for f in b.faces)
            lines.append("{")
            for f in b.faces:
                fl, fw = format_brush_face(f, game=doc.game, map_format=mfmt, is_structural=is_struct)
                _add_warns(fw)
                lines.append(fl)
            lines.append("}")
        lines.append("}")

    # --- Brush Entities (func_detail, func_wall, func_door, trigger_*, etc.) ---
    for classname, kv, b_list in doc.brush_entities:
        if not b_list:
            continue
        is_fg = (classname or "").strip().lower() == "func_group"
        lines.append("{")
        lines.append(f'"classname" "{_sanitize_kv_token(classname)}"')
        any_smooth = any(b.smooth and b.phong_angle > 0.0 for b in b_list)
        if any_smooth and "_phong" not in kv:
            max_ang = int(round(max(b.phong_angle for b in b_list if b.smooth)))
            lines.append('"_phong" "1"')
            lines.append(f'"_phong_angle" "{max_ang}"')
        for k, v in kv.items():
            if k.startswith("_tb_") or k == "classname":
                continue
            lines.append(f'"{_sanitize_kv_token(k)}" "{_sanitize_kv_token(v)}"')
        for b in b_list:
            # func_group merges into worldspawn at compile time -> structural unless CONTENTS_DETAIL is set!
            is_struct = is_fg and (not any((f.contents & CONTENTS_DETAIL) for f in b.faces))
            lines.append("{")
            for f in b.faces:
                fl, fw = format_brush_face(f, game=doc.game, map_format=mfmt, is_structural=is_struct)
                _add_warns(fw)
                lines.append(fl)
            lines.append("}")
        lines.append("}")

    # --- Point Entities ---
    point_ents = list(doc.point_entities)
    has_spawn = any(pe.classname in ("info_player_start", "info_player_deathmatch") for pe in point_ents)
    if doc.add_default_spawn and not has_spawn:
        sp = spawn_fallback or (0.0, 0.0, 48.0)
        point_ents.append(PointEntity("info_player_start", sp, {"angle": "90"}))
        point_ents.append(PointEntity("info_player_deathmatch", sp, {"angle": "90"}))

    for pe in point_ents:
        lines.append("{")
        lines.append(f'"classname" "{_sanitize_kv_token(pe.classname)}"')
        lines.append(f'"origin" "{fmt_num(pe.origin[0])} {fmt_num(pe.origin[1])} {fmt_num(pe.origin[2])}"')
        for k, v in pe.properties.items():
            if k.startswith("_tb_") or k in ("classname", "origin"):
                continue
            lines.append(f'"{_sanitize_kv_token(k)}" "{_sanitize_kv_token(v)}"')
        lines.append("}")

    return "\n".join(lines) + "\n", warnings
