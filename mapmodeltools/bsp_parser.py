"""Compiled Kingpin & Quake 2 .bsp parser supporting BOTH vanilla IBSP v38 and KPX QBSP v38."""
from __future__ import annotations

import array
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .flags import SURF_HINT, SURF_NODRAW, SURF_SKIP, SURF_SKY
from .map_writer import MapDocument, PointEntity
from .math3d import Vec2, Vec3, plane_basis, polygon_normal_area, vadd, vdot, vlen, vscale
from .mesh_decompose import BrushFace, ConvexBrush
from .textures import TextureResolver
from .uv_valve220 import Valve220UV, box_project_uv

HEADER_LUMPS = 19
LUMP_ENTITIES = 0
LUMP_PLANES = 1
LUMP_VERTEXES = 2
LUMP_NODES = 4
LUMP_TEXINFO = 5
LUMP_FACES = 6
LUMP_LEAFS = 8
LUMP_LEAFBRUSHES = 10
LUMP_EDGES = 11
LUMP_SURFEDGES = 12
LUMP_MODELS = 13
LUMP_BRUSHES = 14
LUMP_BRUSHSIDES = 15

_ENT_KV_RE = re.compile(r'"([^"]*)"\s+"([^"]*)"')


@dataclass
class BspFace:
    verts: List[Vec3]    # CCW outward winding
    uvs: List[Vec2]      # Normalized Blender/OBJ UVs (+V up)
    normal: Vec3
    texture: str
    flags: int = 0
    value: int = 0


@dataclass
class BspModelMesh:
    model_index: int
    name: str
    classname: str
    properties: Dict[str, str] = field(default_factory=dict)
    origin_offset: Vec3 = (0.0, 0.0, 0.0)
    faces: List[BspFace] = field(default_factory=list)


@dataclass
class BspPointEntity:
    classname: str
    origin: Vec3
    properties: Dict[str, str] = field(default_factory=dict)


@dataclass
class ParsedBspScene:
    magic: str
    version: int
    models: List[BspModelMesh] = field(default_factory=list)
    point_entities: List[BspPointEntity] = field(default_factory=list)
    worldspawn_properties: Dict[str, str] = field(default_factory=dict)
    total_faces: int = 0
    warnings: List[str] = field(default_factory=list)


def _parse_entity_lump(ent_text: str) -> List[Dict[str, str]]:
    entities: List[Dict[str, str]] = []
    cur: Optional[Dict[str, str]] = None
    for raw in ent_text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line == "{":
            cur = {}
        elif line == "}":
            if cur is not None:
                entities.append(cur)
                cur = None
        elif cur is not None:
            for m in _ENT_KV_RE.finditer(line):
                cur[m.group(1)] = m.group(2)
    return entities


def _parse_vec3(s: str, default: Vec3 = (0.0, 0.0, 0.0)) -> Vec3:
    parts = (s or "").split()
    if len(parts) < 3:
        return default
    try:
        return (float(parts[0]), float(parts[1]), float(parts[2]))
    except ValueError:
        return default


def parse_bsp_file(
    path: Path,
    *,
    gamedir: Optional[Path] = None,
    default_tex_size: Tuple[int, int] = (256, 256),
    skip_nodraw: bool = True,
    skip_sky: bool = False,
    skip_trigger: bool = True,
    include_bmodels: bool = True,
    scale: float = 1.0,
) -> ParsedBspScene:
    """Parse a Kingpin / Quake 2 compiled .bsp (IBSP v38 or KPX QBSP v38) into meshes & entities."""
    resolver = TextureResolver(gamedir=gamedir, default_size=default_tex_size)
    data = path.read_bytes()
    if len(data) < 8 + HEADER_LUMPS * 8:
        raise ValueError(f"File too small to be a valid Q2/Kingpin BSP: {path}")

    magic_b, version = struct.unpack_from("<4sI", data, 0)
    magic = magic_b.decode("ascii", errors="replace")
    if magic not in ("IBSP", "QBSP") or version != 38:
        raise ValueError(f"Unsupported BSP header ({magic!r} v{version}); expected IBSP or QBSP v38.")
    is_qbsp = magic == "QBSP"

    lumps: List[Tuple[int, int]] = []
    for i in range(HEADER_LUMPS):
        off, length = struct.unpack_from("<II", data, 8 + i * 8)
        lumps.append((off, length))

    def _lump_bytes(idx: int) -> bytes:
        off, length = lumps[idx]
        if length <= 0 or off + length > len(data):
            return b""
        return data[off : off + length]

    # 1. Entities
    ent_raw = _lump_bytes(LUMP_ENTITIES).split(b"\x00", 1)[0].decode("latin-1", errors="replace")
    all_ents = _parse_entity_lump(ent_raw)
    world_props: Dict[str, str] = {}
    model_ents: Dict[int, Dict[str, str]] = {}
    point_ents: List[BspPointEntity] = []
    for ent in all_ents:
        cls = ent.get("classname", "")
        if cls == "worldspawn" and not world_props:
            world_props = dict(ent)
            continue
        mdl = ent.get("model", "")
        if mdl.startswith("*") and mdl[1:].isdigit():
            model_ents[int(mdl[1:])] = dict(ent)
        elif "origin" in ent:
            orig = _parse_vec3(ent["origin"])
            point_ents.append(
                BspPointEntity(
                    classname=cls or "info_null",
                    origin=(orig[0] * scale, orig[1] * scale, orig[2] * scale),
                    properties={k: v for k, v in ent.items() if k not in ("classname", "origin")},
                )
            )

    # 2. Planes: <3fi (nx, ny, nz, dist, type) = 20B
    planes_raw = _lump_bytes(LUMP_PLANES)
    planes: List[Tuple[Vec3, float]] = [
        ((nx, ny, nz), dist)
        for nx, ny, nz, dist, _ptype in struct.Struct("<3ffi").iter_unpack(planes_raw)
    ]

    # 3. Vertexes: <3f
    verts_arr = array.array("f")
    verts_arr.frombytes(_lump_bytes(LUMP_VERTEXES))
    num_verts = len(verts_arr) // 3

    # 4. Edges: <2H (IBSP) or <2I (QBSP)
    edges_arr = array.array("I" if is_qbsp else "H")
    edges_arr.frombytes(_lump_bytes(LUMP_EDGES))
    num_edges = len(edges_arr) // 2

    # 5. Surfedges: <i
    surfedges = array.array("i")
    surfedges.frombytes(_lump_bytes(LUMP_SURFEDGES))

    # 6. Texinfo: <4f4fii32si (76B)
    texinfo_struct = struct.Struct("<4f4fii32si")
    texinfos: List[Tuple[Vec3, float, Vec3, float, int, int, str]] = []
    for sx, sy, sz, soff, tx, ty, tz, toff, flags, val, tbytes, _nxt in texinfo_struct.iter_unpack(_lump_bytes(LUMP_TEXINFO)):
        tname = tbytes.split(b"\x00", 1)[0].decode("latin-1", errors="replace").strip() or "common/0_default"
        texinfos.append(((sx, sy, sz), soff, (tx, ty, tz), toff, flags, val, tname))

    # 7. Faces: <Iiiii4Bi (QBSP, 28B) or <Hhihh4Bi (IBSP, 20B)
    face_struct = struct.Struct("<Iiiii4Bi" if is_qbsp else "<Hhihh4Bi")
    raw_faces = list(face_struct.iter_unpack(_lump_bytes(LUMP_FACES)))

    # 8. Models: <3f3f3fiii (48B)
    model_struct = struct.Struct("<9fiii")
    raw_models = list(model_struct.iter_unpack(_lump_bytes(LUMP_MODELS)))

    scene = ParsedBspScene(
        magic=magic,
        version=version,
        point_entities=point_ents,
        worldspawn_properties=world_props,
    )

    for midx, mrec in enumerate(raw_models):
        if midx > 0 and not include_bmodels:
            continue
        _mnx, _mny, _mnz, _mxx, _mxy, _mxz, ox, oy, oz, _head, firstface, numfaces = mrec
        ent_props = model_ents.get(midx, {})
        cls = "worldspawn" if midx == 0 else ent_props.get("classname", f"bmodel_{midx}")
        # Inline brush models use entity `"origin"` (e.g., rotating doors / trains) + dmodel origin
        ent_origin = _parse_vec3(ent_props.get("origin", ""), (0.0, 0.0, 0.0)) if midx > 0 else (0.0, 0.0, 0.0)
        tot_origin = (ox + ent_origin[0], oy + ent_origin[1], oz + ent_origin[2])

        if skip_trigger and cls.startswith("trigger_"):
            continue

        tname_label = ent_props.get("targetname")
        obj_name = "worldspawn" if midx == 0 else (f"{cls}_{tname_label}" if tname_label else f"{cls}_{midx}")
        bsp_model = BspModelMesh(
            model_index=midx,
            name=obj_name,
            classname=cls,
            properties=ent_props,
            origin_offset=(tot_origin[0] * scale, tot_origin[1] * scale, tot_origin[2] * scale),
        )

        end_face = min(len(raw_faces), firstface + numfaces)
        for fi in range(max(0, firstface), end_face):
            planenum, side, firstedge, numedges, texinfo_idx, *_styles, _lightofs = raw_faces[fi]
            if numedges < 3 or texinfo_idx < 0 or texinfo_idx >= len(texinfos):
                continue
            s_vec, s_off, t_vec, t_off, flags, value, tname = texinfos[texinfo_idx]
            tlow = tname.lower()
            if skip_nodraw and ((flags & (SURF_NODRAW | SURF_SKIP | SURF_HINT)) or "nodraw" in tlow or "caulk" in tlow):
                continue
            if skip_sky and ((flags & SURF_SKY) or tlow.endswith("_sky")):
                continue
            if skip_trigger and ("trigger" in tlow or "0_clip" in tlow or "0_origin" in tlow):
                continue

            # Extract polygon vertex loop from surfedges -> edges -> vertexes
            raw_pts: List[Vec3] = []
            valid = True
            for ei in range(firstedge, firstedge + numedges):
                if ei < 0 or ei >= len(surfedges):
                    valid = False
                    break
                se = surfedges[ei]
                eidx = se if se >= 0 else -se
                if eidx < 0 or eidx >= num_edges:
                    valid = False
                    break
                vidx = edges_arr[eidx * 2] if se >= 0 else edges_arr[eidx * 2 + 1]
                if vidx < 0 or vidx >= num_verts:
                    valid = False
                    break
                raw_pts.append((verts_arr[vidx * 3], verts_arr[vidx * 3 + 1], verts_arr[vidx * 3 + 2]))
            if not valid or len(raw_pts) < 3:
                continue

            # Expected outward front-facing normal from BSP plane + side bit
            expected_n: Optional[Vec3] = None
            if 0 <= planenum < len(planes):
                pn = planes[planenum][0]
                expected_n = (-pn[0], -pn[1], -pn[2]) if side else pn

            # Q2/Kingpin BSP surfedges walk CW from front -> reverse to CCW outward (verified against plane!)
            raw_pts.reverse()
            n_chk, area = polygon_normal_area(raw_pts)
            if n_chk is None or area < 1e-4:
                continue
            if expected_n is not None and vdot(n_chk, expected_n) < 0.0:
                raw_pts.reverse()
                n_chk = (-n_chk[0], -n_chk[1], -n_chk[2])

            tex_w, tex_h = resolver.get_size(tname)
            uvs: List[Vec2] = []
            world_pts: List[Vec3] = []
            for p in raw_pts:
                # UVs are evaluated in local bmodel vertex space (matching Q2 renderer!)
                s_tex = vdot(p, s_vec) + s_off
                t_tex = vdot(p, t_vec) + t_off
                uvs.append((s_tex / float(tex_w), 1.0 - (t_tex / float(tex_h))))
                wp = vadd(p, tot_origin)
                world_pts.append((wp[0] * scale, wp[1] * scale, wp[2] * scale))

            bsp_model.faces.append(
                BspFace(
                    verts=world_pts,
                    uvs=uvs,
                    normal=expected_n or n_chk,
                    texture=tname,
                    flags=flags,
                    value=value,
                )
            )
            scene.total_faces += 1

        if bsp_model.faces:
            scene.models.append(bsp_model)

    return scene


def bsp_to_map_document(
    path: Path,
    *,
    game: str = "kingpin",
    map_format: str = "valve220",
    include_bmodels: bool = True,
    scale: float = 1.0,
) -> Tuple[MapDocument, List[str]]:
    """Decompile a compiled IBSP/QBSP v38 .bsp back into an editable MapDocument using LUMP_BRUSHES.

    Recovers original convex brushes per model (worldspawn + inline *1/*2/... brush entities),
    exact texinfo UV projections, content/surface flags, worldspawn lighting keys (_minlight, etc.),
    and all point entities.
    """
    data = path.read_bytes()
    if len(data) < 8 + HEADER_LUMPS * 8:
        raise ValueError(f"File too small to be a valid Q2/Kingpin BSP: {path}")

    magic_b, version = struct.unpack_from("<4sI", data, 0)
    magic = magic_b.decode("ascii", errors="replace")
    if magic not in ("IBSP", "QBSP") or version != 38:
        raise ValueError(f"Unsupported BSP header ({magic!r} v{version}); expected IBSP or QBSP v38.")
    is_qbsp = magic == "QBSP"

    lumps: List[Tuple[int, int]] = [
        struct.unpack_from("<II", data, 8 + i * 8) for i in range(HEADER_LUMPS)
    ]

    def _lb(idx: int) -> bytes:
        off, length = lumps[idx]
        if length <= 0 or off + length > len(data):
            return b""
        return data[off : off + length]

    warnings: List[str] = []

    # Entities
    ent_raw = _lb(LUMP_ENTITIES).split(b"\x00", 1)[0].decode("latin-1", errors="replace")
    all_ents = _parse_entity_lump(ent_raw)
    world_props: Dict[str, str] = {}
    model_ents: Dict[int, Dict[str, str]] = {}
    point_ents: List[PointEntity] = []
    for ent in all_ents:
        cls = ent.get("classname", "")
        if cls == "worldspawn" and not world_props:
            world_props = dict(ent)
            continue
        mdl = ent.get("model", "")
        if mdl.startswith("*") and mdl[1:].isdigit():
            model_ents[int(mdl[1:])] = dict(ent)
        elif "origin" in ent:
            ox, oy, oz = _parse_vec3(ent["origin"])
            point_ents.append(
                PointEntity(
                    classname=cls or "info_null",
                    origin=(ox * scale, oy * scale, oz * scale),
                    properties={k: v for k, v in ent.items() if k not in ("classname", "origin")},
                )
            )

    planes: List[Tuple[Vec3, float]] = [
        ((nx, ny, nz), dist)
        for nx, ny, nz, dist, _pt in struct.Struct("<3ffi").iter_unpack(_lb(LUMP_PLANES))
    ]
    texinfos: List[Tuple[Vec3, float, Vec3, float, int, int, str]] = []
    for sx, sy, sz, soff, tx, ty, tz, toff, flags, val, tbytes, _nxt in struct.Struct("<4f4fii32si").iter_unpack(_lb(LUMP_TEXINFO)):
        tname = tbytes.split(b"\x00", 1)[0].decode("latin-1", errors="replace").strip() or "common/0_default"
        texinfos.append(((sx, sy, sz), soff, (tx, ty, tz), toff, flags, val, tname))

    brushes_raw = list(struct.Struct("<iii").iter_unpack(_lb(LUMP_BRUSHES)))
    brushsides_raw = list(struct.Struct("<Ii" if is_qbsp else "<Hh").iter_unpack(_lb(LUMP_BRUSHSIDES)))
    nodes_raw = list(struct.Struct("<i2i6fII" if is_qbsp else "<i2i6hHH").iter_unpack(_lb(LUMP_NODES)))
    leafs_raw = list(struct.Struct("<iii6fIIII" if is_qbsp else "<ihh6hHHHH").iter_unpack(_lb(LUMP_LEAFS)))
    leafbrushes = array.array("I" if is_qbsp else "H")
    leafbrushes.frombytes(_lb(LUMP_LEAFBRUSHES))
    models_raw = list(struct.Struct("<9fiii").iter_unpack(_lb(LUMP_MODELS)))

    def _collect_model_brushes(headnode: int) -> List[int]:
        found: set[int] = set()
        stack = [headnode]
        visited_nodes: set[int] = set()
        while stack:
            nid = stack.pop()
            if nid < 0:
                leaf_i = -(nid + 1)
                if 0 <= leaf_i < len(leafs_raw):
                    first_lb = leafs_raw[leaf_i][11]
                    num_lb = leafs_raw[leaf_i][12]
                    for li in range(first_lb, min(len(leafbrushes), first_lb + num_lb)):
                        found.add(int(leafbrushes[li]))
            else:
                if nid in visited_nodes or nid >= len(nodes_raw):
                    continue
                visited_nodes.add(nid)
                stack.append(nodes_raw[nid][1])
                stack.append(nodes_raw[nid][2])
        return sorted(found)

    def _texinfo_to_uv(ti_idx: int, n: Vec3, origin_shift: Vec3) -> Tuple[str, Valve220UV, int, int]:
        if ti_idx < 0 or ti_idx >= len(texinfos):
            return "common/0_nodraw", box_project_uv(n, 1.0, 1.0), SURF_NODRAW, 0
        s_vec, s_off, t_vec, t_off, flags, value, tname = texinfos[ti_idx]
        ls = vlen(s_vec)
        lt = vlen(t_vec)
        if ls < 1e-7 or lt < 1e-7:
            return tname, box_project_uv(n, 1.0, 1.0), flags, value
        su = (1.0 / ls) * scale
        sv = (1.0 / lt) * scale
        u_ax = (s_vec[0] / ls, s_vec[1] / ls, s_vec[2] / ls)
        v_ax = (t_vec[0] / lt, t_vec[1] / lt, t_vec[2] / lt)
        # Compensate offset for world translation of inline bmodels
        u_off = s_off - vdot(origin_shift, s_vec)
        v_off = t_off - vdot(origin_shift, t_vec)
        return tname, Valve220UV(u_ax, u_off, v_ax, v_off, 0.0, su, sv), flags, value

    def _build_brush(bi: int, origin_shift: Vec3) -> Optional[ConvexBrush]:
        if bi < 0 or bi >= len(brushes_raw):
            return None
        firstside, numsides, contents = brushes_raw[bi]
        if numsides < 4:
            return None
        bfaces: List[BrushFace] = []
        seen_planes: List[Tuple[Vec3, float]] = []
        for si in range(firstside, min(len(brushsides_raw), firstside + numsides)):
            pnum, ti_idx = brushsides_raw[si]
            if pnum < 0 or pnum >= len(planes):
                continue
            pn, pd = planes[pnum]
            # Shift plane by bmodel origin and scale
            d_shifted = (pd + vdot(pn, origin_shift)) * scale
            if any(vdot(pn, epn) > 0.99995 and abs(d_shifted - epd) < 0.02 for epn, epd in seen_planes):
                continue
            seen_planes.append((pn, d_shifted))
            t_ax, b_ax = plane_basis(pn)
            c0 = vscale(pn, d_shifted)
            # CW-outside triple: (p3 - p1) x (p2 - p1) = t_ax x b_ax = +pn (OUTWARD) -> (p2-p1)x(p3-p1) INWARD!
            p1 = c0
            p2 = vadd(c0, vscale(b_ax, 64.0))
            p3 = vadd(c0, vscale(t_ax, 64.0))
            tname, uv, sflags, sval = _texinfo_to_uv(ti_idx, pn, origin_shift)
            bfaces.append(
                BrushFace(
                    p1=p1,
                    p2=p2,
                    p3=p3,
                    normal=pn,
                    d=d_shifted,
                    texture=tname,
                    uv=uv,
                    contents=contents,
                    surface=sflags,
                    value=sval,
                )
            )
        return ConvexBrush(faces=bfaces, source_name=f"bsp_brush_{bi}") if len(bfaces) >= 4 else None

    doc = MapDocument(
        game=game,
        map_format=map_format,
        sky=world_props.get("sky", "sr"),
        message=world_props.get("message", ""),
        worldspawn_kv={k: v for k, v in world_props.items() if k not in ("classname", "Version", "sky", "message")},
        point_entities=point_ents,
    )

    if not brushes_raw:
        warnings.append("BSP contains empty LUMP_BRUSHES; no brush geometry could be decompiled.")
        return doc, warnings

    assigned: set[int] = set()
    for midx, mrec in enumerate(models_raw):
        if midx > 0 and not include_bmodels:
            continue
        ox, oy, oz, headnode = mrec[6], mrec[7], mrec[8], mrec[9]
        ent_props = model_ents.get(midx, {})
        ent_origin = _parse_vec3(ent_props.get("origin", ""), (0.0, 0.0, 0.0)) if midx > 0 else (0.0, 0.0, 0.0)
        tot_origin = (ox + ent_origin[0], oy + ent_origin[1], oz + ent_origin[2])
        b_indices = _collect_model_brushes(headnode)
        built: List[ConvexBrush] = []
        for bi in b_indices:
            if midx == 0 and bi in assigned:
                continue
            assigned.add(bi)
            br = _build_brush(bi, tot_origin)
            if br is not None:
                built.append(br)
        if midx == 0:
            doc.world_brushes.extend(built)
        elif built:
            cls = ent_props.get("classname", f"func_wall")
            kv = {k: v for k, v in ent_props.items() if k not in ("classname", "model")}
            doc.brush_entities.append((cls, kv, built))

    return doc, warnings

