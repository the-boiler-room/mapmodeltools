"""Kingpin & Quake 2 .map parser (Valve-220 + legacy Standard) with exact half-space brush polygon reconstruction."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .flags import (
    CONTENTS_PLAYERCLIP,
    CONTENTS_MONSTERCLIP,
    SURF_HINT,
    SURF_NODRAW,
    SURF_SKIP,
    SURF_SKY,
)
from .math3d import (
    Plane,
    Vec2,
    Vec3,
    plane_basis,
    polygon_normal_area,
    vadd,
    vcross,
    vdot,
    vlen_sq,
    vlerp,
    vnorm,
    vscale,
    vsub,
)
from .textures import TextureResolver

# Quake 2 canonical base texture axes for legacy non-Valve-220 .map faces (from qbsp/map.c)
_Q2_BASEAXES: Tuple[Tuple[Vec3, Vec3, Vec3], ...] = (
    ((0.0, 0.0,  1.0), (1.0, 0.0, 0.0), (0.0, -1.0,  0.0)),  # floor (+Z)
    ((0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, -1.0,  0.0)),  # ceiling (-Z)
    ((1.0, 0.0,  0.0), (0.0, 1.0, 0.0), (0.0,  0.0, -1.0)),  # east (+X)
    ((-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0,  0.0, -1.0)),  # west (-X)
    ((0.0, 1.0,  0.0), (1.0, 0.0, 0.0), (0.0,  0.0, -1.0)),  # north (+Y)
    ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0,  0.0, -1.0)),  # south (-Y)
)

_VALVE220_RE = re.compile(
    r"^\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s*\)\s*"
    r"\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s*\)\s*"
    r"\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s*\)\s*"
    r"(?:\"([^\"]+)\"|(\S+))\s*"
    r"\[\s*([^\s\]]+)\s+([^\s\]]+)\s+([^\s\]]+)\s+([^\s\]]+)\s*\]\s*"
    r"\[\s*([^\s\]]+)\s+([^\s\]]+)\s+([^\s\]]+)\s+([^\s\]]+)\s*\]\s*"
    r"(\S+)\s+(\S+)\s+(\S+)(?:\s+(\S+)\s+(\S+)\s+(\S+))?"
)

_STANDARD_RE = re.compile(
    r"^\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s*\)\s*"
    r"\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s*\)\s*"
    r"\(\s*([^\s)]+)\s+([^\s)]+)\s+([^\s)]+)\s*\)\s*"
    r"(?:\"([^\"]+)\"|(\S+))\s*"
    r"(\S+)\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)(?:\s+(\S+)\s+(\S+)\s+(\S+))?"
)

_KV_RE = re.compile(r'^\s*"([^"]*)"\s+"([^"]*)"\s*$')


@dataclass
class ParsedMapPlane:
    p1: Vec3
    p2: Vec3
    p3: Vec3
    normal: Vec3  # Outward unit normal
    d: float      # dot(normal, p) == d
    texture: str
    u_axis: Vec3
    u_offset: float
    v_axis: Vec3
    v_offset: float
    scale_u: float
    scale_v: float
    contents: int = 0
    surface: int = 0
    value: int = 0


@dataclass
class ReconstructedFace:
    verts: List[Vec3]         # CCW when viewed from outside
    uvs: List[Vec2]           # Normalized Blender/OBJ UVs (+V up)
    normal: Vec3
    texture: str
    contents: int = 0
    surface: int = 0
    value: int = 0


@dataclass
class ReconstructedBrush:
    faces: List[ReconstructedFace]


@dataclass
class ParsedMapEntity:
    classname: str
    properties: Dict[str, str] = field(default_factory=dict)
    brushes: List[ReconstructedBrush] = field(default_factory=list)


@dataclass
class ParsedMapScene:
    entities: List[ParsedMapEntity] = field(default_factory=list)
    brush_count: int = 0
    face_count: int = 0
    warnings: List[str] = field(default_factory=list)


def _standard_q2_axes(normal: Vec3, rotation_deg: float) -> Tuple[Vec3, Vec3]:
    """Compute Quake 2 standard (non-Valve220) U/V projection vectors from plane normal + rotation."""
    best_dot = -1e9
    best_idx = 0
    for idx, (ax, _, _) in enumerate(_Q2_BASEAXES):
        dp = vdot(normal, ax)
        if dp > best_dot:
            best_dot = dp
            best_idx = idx
    _, xv, yv = _Q2_BASEAXES[best_idx]

    if abs(rotation_deg) < 1e-6:
        return xv, yv

    # Rotate around the dominant plane axis exactly as qbsp/map.c does
    ang = math.radians(rotation_deg)
    sinv, cosv = math.sin(ang), math.cos(ang)
    # Identify axis indices (0=X, 1=Y, 2=Z) of xv and yv
    sv = 0 if xv[0] != 0.0 else (1 if xv[1] != 0.0 else 2)
    tv = 0 if yv[0] != 0.0 else (1 if yv[1] != 0.0 else 2)

    def _rot(vec: Vec3) -> Vec3:
        arr = [vec[0], vec[1], vec[2]]
        a = cosv * arr[sv] - sinv * arr[tv]
        b = sinv * arr[sv] + cosv * arr[tv]
        arr[sv], arr[tv] = a, b
        return (arr[0], arr[1], arr[2])

    return _rot(xv), _rot(yv)


def _parse_face_line(line: str) -> Optional[ParsedMapPlane]:
    m = _VALVE220_RE.match(line)
    if m:
        g = m.groups()
        p1 = (float(g[0]), float(g[1]), float(g[2]))
        p2 = (float(g[3]), float(g[4]), float(g[5]))
        p3 = (float(g[6]), float(g[7]), float(g[8]))
        tex = (g[9] if g[9] is not None else g[10]) or "common/0_default"
        u_ax = (float(g[11]), float(g[12]), float(g[13]))
        u_off = float(g[14])
        v_ax = (float(g[15]), float(g[16]), float(g[17]))
        v_off = float(g[18])
        su = float(g[20]) or 1.0
        sv = float(g[21]) or 1.0
        contents = int(float(g[22])) if g[22] is not None else 0
        surface = int(float(g[23])) if g[23] is not None else 0
        value = int(float(g[24])) if g[24] is not None else 0
    else:
        m2 = _STANDARD_RE.match(line)
        if not m2:
            return None
        g = m2.groups()
        p1 = (float(g[0]), float(g[1]), float(g[2]))
        p2 = (float(g[3]), float(g[4]), float(g[5]))
        p3 = (float(g[6]), float(g[7]), float(g[8]))
        tex = (g[9] if g[9] is not None else g[10]) or "common/0_default"
        u_off = float(g[11])
        v_off = float(g[12])
        rot = float(g[13])
        su = float(g[14]) or 1.0
        sv = float(g[15]) or 1.0
        contents = int(float(g[16])) if g[16] is not None else 0
        surface = int(float(g[17])) if g[17] is not None else 0
        value = int(float(g[18])) if g[18] is not None else 0
        # Outward normal: (p3 - p1) x (p2 - p1)
        out_n_tmp = vnorm(vcross(vsub(p3, p1), vsub(p2, p1)))
        if out_n_tmp is None:
            return None
        u_ax, v_ax = _standard_q2_axes(out_n_tmp, rot)

    # Quake/Kingpin plane winding: (p2 - p1) x (p3 - p1) points INWARD -> (p3 - p1) x (p2 - p1) points OUTWARD!
    out_n = vnorm(vcross(vsub(p3, p1), vsub(p2, p1)))
    if out_n is None:
        return None
    d = vdot(out_n, p1)
    return ParsedMapPlane(
        p1=p1,
        p2=p2,
        p3=p3,
        normal=out_n,
        d=d,
        texture=tex,
        u_axis=u_ax,
        u_offset=u_off,
        v_axis=v_ax,
        v_offset=v_off,
        scale_u=su if abs(su) > 1e-6 else 1.0,
        scale_v=sv if abs(sv) > 1e-6 else 1.0,
        contents=contents,
        surface=surface,
        value=value,
    )


def _clip_polygon_to_halfspace(poly: Sequence[Vec3], plane: Plane, eps: float = 1e-3) -> List[Vec3]:
    """Keep the BACK half-space of `plane` (dot(n, p) <= d + eps) via Sutherland-Hodgman clipping."""
    if not poly:
        return []
    n, d = plane
    out: List[Vec3] = []
    m = len(poly)
    for i in range(m):
        curr = poly[i]
        nxt = poly[(i + 1) % m]
        dc = vdot(n, curr) - d
        dn = vdot(n, nxt) - d
        c_in = dc <= eps
        n_in = dn <= eps
        if c_in:
            out.append(curr)
            if not n_in:
                t = dc / (dc - dn)
                out.append(vlerp(curr, nxt, t))
        elif n_in:
            t = dc / (dc - dn)
            out.append(vlerp(curr, nxt, t))
    # Deduplicate consecutive close vertices
    clean: List[Vec3] = []
    for p in out:
        if clean and vlen_sq(vsub(p, clean[-1])) < 1e-6:
            continue
        clean.append(p)
    if len(clean) >= 2 and vlen_sq(vsub(clean[0], clean[-1])) < 1e-6:
        clean.pop()
    return clean


def reconstruct_brush_from_planes(
    planes: Sequence[ParsedMapPlane],
    resolver: TextureResolver,
    *,
    skip_nodraw: bool = False,
    skip_sky: bool = False,
    skip_clip: bool = False,
    skip_trigger: bool = False,
    scale: float = 1.0,
    world_extent: float = 65536.0,
) -> Optional[ReconstructedBrush]:
    """Exact O(K^2) Sutherland-Hodgman winding reconstruction of every face of a convex brush."""
    if len(planes) < 4:
        return None

    # Deduplicate identical planes to avoid zero-area clipping against self-duplicates
    unique_planes: List[ParsedMapPlane] = []
    for pl in planes:
        if any(vdot(pl.normal, ex.normal) > 0.99995 and abs(pl.d - ex.d) < 0.02 for ex in unique_planes):
            continue
        unique_planes.append(pl)
    if len(unique_planes) < 4:
        return None

    faces_out: List[ReconstructedFace] = []
    for i, fp in enumerate(unique_planes):
        tex_low = fp.texture.lower()
        if skip_nodraw and ((fp.surface & (SURF_NODRAW | SURF_SKIP | SURF_HINT)) or "nodraw" in tex_low or "caulk" in tex_low or tex_low.endswith("/skip")):
            continue
        if skip_sky and ((fp.surface & SURF_SKY) or tex_low.endswith("_sky") or "/sky" in tex_low):
            continue
        if skip_clip and ((fp.contents & (CONTENTS_PLAYERCLIP | CONTENTS_MONSTERCLIP)) or tex_low.endswith("clip")):
            continue
        if skip_trigger and ("trigger" in tex_low or "origin" in tex_low):
            continue

        # Base huge quad on plane i, wound CCW when viewed from outside (+fp.normal)
        t_ax, b_ax = plane_basis(fp.normal)
        center = vscale(fp.normal, fp.d)
        r = world_extent
        poly: List[Vec3] = [
            vadd(center, vadd(vscale(t_ax, -r), vscale(b_ax, -r))),
            vadd(center, vadd(vscale(t_ax,  r), vscale(b_ax, -r))),
            vadd(center, vadd(vscale(t_ax,  r), vscale(b_ax,  r))),
            vadd(center, vadd(vscale(t_ax, -r), vscale(b_ax,  r))),
        ]

        for j, other in enumerate(unique_planes):
            if i == j:
                continue
            poly = _clip_polygon_to_halfspace(poly, (other.normal, other.d))
            if len(poly) < 3:
                break

        if len(poly) < 3:
            continue

        n_chk, area = polygon_normal_area(poly)
        if n_chk is None or area < 1e-4:
            continue
        if vdot(n_chk, fp.normal) < 0.0:
            poly.reverse()

        tex_w, tex_h = resolver.get_size(fp.texture)
        uvs: List[Vec2] = []
        scaled_verts: List[Vec3] = []
        for p in poly:
            s_tex = vdot(p, fp.u_axis) / fp.scale_u + fp.u_offset
            t_tex = vdot(p, fp.v_axis) / fp.scale_v + fp.v_offset
            uvs.append((s_tex / float(tex_w), 1.0 - (t_tex / float(tex_h))))
            scaled_verts.append((p[0] * scale, p[1] * scale, p[2] * scale))

        faces_out.append(
            ReconstructedFace(
                verts=scaled_verts,
                uvs=uvs,
                normal=fp.normal,
                texture=fp.texture,
                contents=fp.contents,
                surface=fp.surface,
                value=fp.value,
            )
        )

    return ReconstructedBrush(faces=faces_out) if faces_out else None


def _strip_inline_comment(line: str) -> str:
    """Strip // comments (including QuArK //TX1 / //TX2 annotations) outside quoted strings."""
    in_q = False
    n = len(line)
    i = 0
    while i < n:
        ch = line[i]
        if ch == '"':
            in_q = not in_q
        elif not in_q and ch == "/" and i + 1 < n and line[i + 1] == "/":
            return line[:i].strip()
        i += 1
    return line.strip()


def parse_map_text(
    text: str,
    *,
    resolver: Optional[TextureResolver] = None,
    skip_nodraw: bool = False,
    skip_sky: bool = False,
    skip_clip: bool = False,
    skip_trigger: bool = False,
    scale: float = 1.0,
) -> ParsedMapScene:
    """Parse TrenchBroom / QuArK / KPRadiant .map files (Valve-220 or Q2 Standard) into brushes & entities."""
    res = resolver or TextureResolver()
    scene = ParsedMapScene()

    depth = 0
    cur_kv: Dict[str, str] = {}
    cur_brushes: List[ReconstructedBrush] = []
    cur_planes: List[ParsedMapPlane] = []
    in_patch = False

    for raw_line in text.splitlines():
        line = _strip_inline_comment(raw_line)
        if not line:
            continue

        if line == "{":
            depth += 1
            if depth == 1:
                cur_kv = {}
                cur_brushes = []
            elif depth == 2:
                cur_planes = []
                in_patch = False
            continue

        if line == "}":
            if depth == 2:
                if not in_patch and cur_planes:
                    br = reconstruct_brush_from_planes(
                        cur_planes,
                        res,
                        skip_nodraw=skip_nodraw,
                        skip_sky=skip_sky,
                        skip_clip=skip_clip,
                        skip_trigger=skip_trigger,
                        scale=scale,
                    )
                    if br is not None:
                        cur_brushes.append(br)
                        scene.brush_count += 1
                        scene.face_count += len(br.faces)
                cur_planes = []
                in_patch = False
            elif depth == 1:
                cls = cur_kv.get("classname", "worldspawn")
                scene.entities.append(ParsedMapEntity(classname=cls, properties=dict(cur_kv), brushes=cur_brushes))
                cur_kv = {}
                cur_brushes = []
            depth = max(0, depth - 1)
            continue

        if depth == 1:
            km = _KV_RE.match(line)
            if km:
                cur_kv[km.group(1)] = km.group(2)
        elif depth == 2:
            if line.lower().startswith("patchdef"):
                in_patch = True
                scene.warnings.append("Skipped Quake 3 patchDef block (not supported in Quake 2/Kingpin).")
                continue
            if not in_patch and line.startswith("("):
                pl = _parse_face_line(line)
                if pl is not None:
                    cur_planes.append(pl)

    return scene


def parse_map_file(
    path: Path,
    *,
    gamedir: Optional[Path] = None,
    default_tex_size: Tuple[int, int] = (256, 256),
    skip_nodraw: bool = False,
    skip_sky: bool = False,
    skip_clip: bool = False,
    skip_trigger: bool = False,
    scale: float = 1.0,
) -> ParsedMapScene:
    resolver = TextureResolver(gamedir=gamedir, default_size=default_tex_size)
    text = path.read_text(encoding="utf-8", errors="replace")
    return parse_map_text(
        text,
        resolver=resolver,
        skip_nodraw=skip_nodraw,
        skip_sky=skip_sky,
        skip_clip=skip_clip,
        skip_trigger=skip_trigger,
        scale=scale,
    )
