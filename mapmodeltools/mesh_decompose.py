"""Exact mesh-to-convex-brush decomposition engine for Quake 2 / Kingpin Valve-220 .map export.

Unlike naive obj2map tools that emit paper-thin triangles, blend2map:
  1. Welds coincident vertices and splits disconnected mesh islands.
  2. Recognizes already-convex solids and collapses coplanar triangles into clean minimal brushes.
  3. Recursively splits closed concave solids along optimal reflex-edge planes (preferring
     axis-aligned splits and minimal straddling) with exact 2D hole-bridging cap triangulation.
  4. Thickens open / curved non-manifold shells into solid airtight brushes.
  5. Converts terrain heightfields into airtight vertical prisms down to a flat base plane.
  6. Supports pure convex-hull generation (ideal for PLAYERCLIP collision volumes).
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .flags import CONTENTS_DETAIL, SURF_NODRAW
from .math3d import (
    Plane,
    Vec2,
    Vec3,
    best_plane_triangle,
    brush_vertices_from_planes,
    ear_clip_polygon_3d,
    plane_basis,
    polygon_normal_area,
    snap_vec3,
    vadd,
    vcross,
    vdot,
    vlen,
    vlen_sq,
    vlerp,
    vnorm,
    vscale,
    vsub,
    uvlerp,
)
from .uv_valve220 import Valve220UV, box_project_uv, solve_valve220_uv


@dataclass
class MaterialSpec:
    name: str
    texture: str
    tex_size: Tuple[int, int] = (256, 256)
    contents: int = CONTENTS_DETAIL
    surface: int = 0
    value: int = 0
    is_structural: bool = False


@dataclass
class PolyFace:
    """A single oriented planar polygon (CCW when viewed from outside) carrying material & UV info."""

    verts: List[Vec3]
    uvs: Optional[List[Vec2]] = None
    material_idx: int = 0
    smooth: bool = False
    is_cap: bool = False
    # Pre-solved Valve-220 UV (computed once before splitting so split halves keep exact texture lock!)
    uv_proj: Optional[Valve220UV] = None

    def normal_and_d(self) -> Optional[Plane]:
        n, area = polygon_normal_area(self.verts)
        if n is None or area < 1e-5:
            return None
        d = sum(vdot(n, v) for v in self.verts) / len(self.verts)
        return (n, d)


@dataclass
class BrushFace:
    """One half-space plane of a validated convex Quake/Kingpin brush."""

    p1: Vec3  # CW-outside winding triple -> (p2-p1) x (p3-p1) points INWARD
    p2: Vec3
    p3: Vec3
    normal: Vec3  # Outward unit normal
    d: float
    texture: str
    uv: Valve220UV
    contents: int = CONTENTS_DETAIL
    surface: int = 0
    value: int = 0


@dataclass
class ConvexBrush:
    faces: List[BrushFace]
    smooth: bool = False
    phong_angle: float = 0.0
    phong_group: int = 0
    source_name: str = ""
    entity_class: str = "worldspawn"
    entity_kv: Dict[str, str] = field(default_factory=dict)


@dataclass
class MeshObject:
    """Backend-agnostic mesh container produced by Blender extraction or standalone OBJ/STL/GLB loaders."""

    name: str
    verts: List[Vec3]
    faces: List[List[int]]  # Per-face vertex index lists (CCW outside)
    face_uvs: Optional[List[Optional[List[Vec2]]]] = None
    face_mat_indices: Optional[List[int]] = None
    face_smooth: Optional[List[bool]] = None
    face_brush_ids: Optional[List[int]] = None  # >0 preserves imported .map/.bsp brush boundaries losslessly
    materials: List[MaterialSpec] = field(default_factory=list)
    mode: str = "AUTO"  # AUTO | CONVEX | DECOMPOSE | THICKEN | TERRAIN | HULL
    entity_class: str = "worldspawn"
    entity_kv: Dict[str, str] = field(default_factory=dict)
    entity_group_key: str = ""  # Internal parent-child bundle key for multi-mesh brush entities
    force_detail: Optional[bool] = None  # True=CONTENTS_DETAIL, False=structural, None=per-material
    shell_thickness: float = 8.0
    terrain_base_pad: float = 32.0
    phong_angle: float = 65.0
    phong_group: int = 0
    grid_snap: float = 0.0
    use_uvs: bool = True
    uv_fallback_scale: float = 1.0
    max_decomp_depth: int = 22
    min_brush_volume: float = 1.0
    internal_cap_texture: str = ""  # Empty -> inherit object primary texture with SURF_NODRAW


# ---------------------------------------------------------------------------
# Vertex Welding, Island Splitting & Orientation
# ---------------------------------------------------------------------------


def _weld_key(v: Vec3, inv_eps: float = 1000.0) -> Tuple[int, int, int]:
    return (int(round(v[0] * inv_eps)), int(round(v[1] * inv_eps)), int(round(v[2] * inv_eps)))


def weld_and_split_islands(mesh: MeshObject) -> List[List[PolyFace]]:
    """Weld near-coincident vertices, solve per-face UVs, and split disconnected islands."""
    if not mesh.verts or not mesh.faces:
        return []

    snapped = [snap_vec3(v, mesh.grid_snap) for v in mesh.verts]
    key_to_wid: Dict[Tuple[int, int, int], int] = {}
    welded_verts: List[Vec3] = []
    old_to_new: List[int] = []
    for v in snapped:
        k = _weld_key(v, 2000.0)
        wid = key_to_wid.get(k)
        if wid is None:
            wid = len(welded_verts)
            key_to_wid[k] = wid
            welded_verts.append(v)
        old_to_new.append(wid)

    mats = mesh.materials or [MaterialSpec("default", "common/0_default")]
    poly_faces: List[Tuple[List[int], PolyFace]] = []
    brush_id_groups: Dict[int, List[PolyFace]] = defaultdict(list)

    for fi, f_idxs in enumerate(mesh.faces):
        raw_uvs = mesh.face_uvs[fi] if (mesh.face_uvs and fi < len(mesh.face_uvs)) else None
        mat_i = mesh.face_mat_indices[fi] if (mesh.face_mat_indices and fi < len(mesh.face_mat_indices)) else 0
        if mat_i < 0 or mat_i >= len(mats):
            mat_i = 0
        smooth = bool(mesh.face_smooth[fi]) if (mesh.face_smooth and fi < len(mesh.face_smooth)) else False
        bid = int(mesh.face_brush_ids[fi]) if (mesh.face_brush_ids and fi < len(mesh.face_brush_ids)) else 0

        # Deduplicate consecutive welded vertices on the polygon
        clean_ids: List[int] = []
        clean_pts: List[Vec3] = []
        clean_uvs: List[Vec2] = []
        for li, oi in enumerate(f_idxs):
            if oi < 0 or oi >= len(old_to_new):
                continue
            wi = old_to_new[oi]
            if clean_ids and clean_ids[-1] == wi:
                continue
            clean_ids.append(wi)
            clean_pts.append(welded_verts[wi])
            if raw_uvs and li < len(raw_uvs):
                clean_uvs.append(raw_uvs[li])
        if len(clean_ids) >= 2 and clean_ids[0] == clean_ids[-1]:
            clean_ids.pop()
            clean_pts.pop()
            if clean_uvs:
                clean_uvs.pop()
        if len(clean_ids) < 3:
            continue

        n, area = polygon_normal_area(clean_pts)
        if n is None or area < 1e-4:
            continue

        uv_list = clean_uvs if (len(clean_uvs) == len(clean_pts)) else None
        mat = mats[mat_i]
        if mesh.use_uvs and uv_list is not None:
            uv_proj = solve_valve220_uv(
                clean_pts,
                uv_list,
                tex_size=mat.tex_size,
                outward_normal=n,
                fallback_scale=mesh.uv_fallback_scale,
            )
        else:
            uv_proj = box_project_uv(n, scale_u=mesh.uv_fallback_scale, scale_v=mesh.uv_fallback_scale)

        pface = PolyFace(
            verts=clean_pts,
            uvs=uv_list,
            material_idx=mat_i,
            smooth=smooth,
            is_cap=False,
            uv_proj=uv_proj,
        )
        if bid > 0:
            brush_id_groups[bid].append(pface)
        else:
            poly_faces.append((clean_ids, pface))

    islands: List[List[PolyFace]] = []
    for bid in sorted(brush_id_groups):
        if brush_id_groups[bid]:
            islands.append(brush_id_groups[bid])

    if not poly_faces:
        return islands

    # Connected components by shared welded vertex IDs (for newly modeled faces without brush_id)
    vert_to_faces: Dict[int, List[int]] = defaultdict(list)
    for pi, (vids, _) in enumerate(poly_faces):
        for vid in vids:
            vert_to_faces[vid].append(pi)

    visited: Set[int] = set()
    for start in range(len(poly_faces)):
        if start in visited:
            continue
        comp: List[PolyFace] = []
        stack = [start]
        visited.add(start)
        while stack:
            cur = stack.pop()
            vids, pf = poly_faces[cur]
            comp.append(pf)
            for vid in vids:
                for nb in vert_to_faces[vid]:
                    if nb not in visited:
                        visited.add(nb)
                        stack.append(nb)
        if comp:
            islands.append(comp)
    return islands


def signed_mesh_volume(faces: Sequence[PolyFace]) -> float:
    """Compute signed volume of a closed polyhedral mesh (positive = outward CCW winding)."""
    vol6 = 0.0
    for f in faces:
        if len(f.verts) < 3:
            continue
        v0 = f.verts[0]
        for i in range(1, len(f.verts) - 1):
            vol6 += vdot(v0, vcross(f.verts[i], f.verts[i + 1]))
    return vol6 / 6.0


def is_closed_manifold(faces: Sequence[PolyFace]) -> bool:
    """Check whether every welded undirected edge is shared by an even number (>=2) of faces."""
    if len(faces) < 4:
        return False
    edge_counts: Dict[Tuple[Tuple[int, int, int], Tuple[int, int, int]], int] = defaultdict(int)
    for f in faces:
        n = len(f.verts)
        keys = [_weld_key(v, 500.0) for v in f.verts]
        for i in range(n):
            a, b = keys[i], keys[(i + 1) % n]
            if a == b:
                continue
            ek = (a, b) if a < b else (b, a)
            edge_counts[ek] += 1
    if not edge_counts:
        return False
    return all(cnt >= 2 and (cnt % 2 == 0) for cnt in edge_counts.values())


def ensure_outward_winding(faces: List[PolyFace]) -> List[PolyFace]:
    """Flip face windings if a closed solid has negative signed volume (inside-out normals)."""
    vol = signed_mesh_volume(faces)
    if vol < -1e-4:
        out: List[PolyFace] = []
        for f in faces:
            rv = list(reversed(f.verts))
            ruv = list(reversed(f.uvs)) if f.uvs else None
            out.append(
                PolyFace(
                    verts=rv,
                    uvs=ruv,
                    material_idx=f.material_idx,
                    smooth=f.smooth,
                    is_cap=f.is_cap,
                    uv_proj=f.uv_proj,
                )
            )
        return out
    return faces


# ---------------------------------------------------------------------------
# Convexity Test & Validated Convex Brush Extraction
# ---------------------------------------------------------------------------


def _all_verts_of(faces: Sequence[PolyFace]) -> List[Vec3]:
    seen: Set[Tuple[int, int, int]] = set()
    pts: List[Vec3] = []
    for f in faces:
        for v in f.verts:
            k = _weld_key(v, 1000.0)
            if k not in seen:
                seen.add(k)
                pts.append(v)
    return pts


def is_convex_solid(faces: Sequence[PolyFace], eps: float = 0.08) -> bool:
    """Return True iff every vertex of the solid lies on or behind every face plane."""
    if len(faces) < 4:
        return False
    pts = _all_verts_of(faces)
    if len(pts) < 4:
        return False
    planes: List[Plane] = []
    for f in faces:
        pl = f.normal_and_d()
        if pl is None:
            continue
        planes.append(pl)
    if len(planes) < 4:
        return False
    for n, d in planes:
        for p in pts:
            if vdot(n, p) - d > eps:
                return False
    return True


def _split_face_if_nonplanar(f: PolyFace, planar_eps: float = 0.05) -> List[PolyFace]:
    """Triangulate a face only if it is concave or non-planar; keep clean convex planar n-gons."""
    if len(f.verts) <= 3:
        return [f]
    n, area = polygon_normal_area(f.verts)
    if n is None or area < 1e-5:
        return []
    d = sum(vdot(n, v) for v in f.verts) / len(f.verts)
    nonplanar = any(abs(vdot(n, v) - d) > planar_eps for v in f.verts)
    if not nonplanar:
        # Check 2D convexity around normal
        is_poly_convex = True
        nv = len(f.verts)
        for i in range(nv):
            e1 = vsub(f.verts[(i + 1) % nv], f.verts[i])
            e2 = vsub(f.verts[(i + 2) % nv], f.verts[(i + 1) % nv])
            if vdot(vcross(e1, e2), n) < -1e-4:
                is_poly_convex = False
                break
        if is_poly_convex:
            return [f]

    tris = ear_clip_polygon_3d(f.verts, n)
    out: List[PolyFace] = []
    for a, b, c in tris:
        tv = [f.verts[a], f.verts[b], f.verts[c]]
        tn, ta = polygon_normal_area(tv)
        if tn is None or ta < 1e-5:
            continue
        tuv = [f.uvs[a], f.uvs[b], f.uvs[c]] if (f.uvs and len(f.uvs) == len(f.verts)) else None
        out.append(
            PolyFace(
                verts=tv,
                uvs=tuv,
                material_idx=f.material_idx,
                smooth=f.smooth,
                is_cap=f.is_cap,
                uv_proj=f.uv_proj if not nonplanar else None,
            )
        )
    return out


def convex_faces_to_brush(
    faces: Sequence[PolyFace],
    mesh: MeshObject,
    *,
    fallback_cap_tex: str,
) -> Optional[ConvexBrush]:
    """Collapse coplanar planes of a convex solid into a validated, airtight ConvexBrush."""
    mats = mesh.materials or [MaterialSpec("default", "common/0_default")]
    # Deduplicate coplanar planes: group by quantized (normal, d), keeping highest-area exterior face
    groups: List[Tuple[Plane, float, PolyFace]] = []
    for f in faces:
        pl = f.normal_and_d()
        if pl is None:
            continue
        n, d = pl
        _, area = polygon_normal_area(f.verts)
        matched = False
        for idx, (gn, gd_area, gf) in enumerate(groups):
            if vdot(n, gn[0]) > 0.99985 and abs(d - gn[1]) < 0.08:
                matched = True
                # Prefer non-cap visible face with largest area over internal cut caps
                if (gf.is_cap and not f.is_cap) or (gf.is_cap == f.is_cap and area > gd_area):
                    groups[idx] = (pl, area, f)
                break
        if not matched:
            groups.append((pl, area, f))

    if len(groups) < 4:
        return None

    # Validate actual 3D convex volume and thickness via plane intersection vertices
    planes_only = [g[0] for g in groups]
    if len(planes_only) <= 36:
        bverts = brush_vertices_from_planes(planes_only, eps=0.08)
        if len(bverts) < 4:
            return None
        xs = [v[0] for v in bverts]
        ys = [v[1] for v in bverts]
        zs = [v[2] for v in bverts]
        bbox_vol = (max(xs) - min(xs)) * (max(ys) - min(ys)) * (max(zs) - min(zs))
        if bbox_vol < mesh.min_brush_volume:
            return None
        # Reject paper-thin zero-thickness slivers along any face normal
        for n, d in planes_only:
            min_proj = min(vdot(n, v) for v in bverts)
            if (d - min_proj) < 0.2:
                return None
    else:
        # High-facet convex solid (e.g., geodesic sphere): check face-derived volume directly
        if abs(signed_mesh_volume(faces)) < mesh.min_brush_volume:
            return None

    brush_faces: List[BrushFace] = []
    any_smooth = False
    for (n, d), _, f in groups:
        tri = best_plane_triangle(f.verts)
        if tri is None:
            continue
        v0, v1, v2 = tri
        # Verify outward normal alignment; pass (v0, v2, v1) for Quake/Kingpin inward-normal rule
        cr = vcross(vsub(v1, v0), vsub(v2, v0))
        if vdot(cr, n) < 0.0:
            v1, v2 = v2, v1

        mat = mats[f.material_idx] if 0 <= f.material_idx < len(mats) else mats[0]
        if f.is_cap:
            # Internal concave split caps MUST NOT inherit SURF_SKY/WARP/ALPHA/LIGHT/TRANS*!
            tex = mesh.internal_cap_texture or "common/0_nodraw"
            contents = mat.contents
            surface = SURF_NODRAW
            val = 0
            uv = box_project_uv(n, scale_u=mesh.uv_fallback_scale, scale_v=mesh.uv_fallback_scale)
        else:
            tex = mat.texture
            contents = mat.contents
            surface = mat.surface
            val = mat.value
            if f.uv_proj is not None:
                uv = f.uv_proj
            elif mesh.use_uvs and f.uvs:
                uv = solve_valve220_uv(
                    f.verts,
                    f.uvs,
                    tex_size=mat.tex_size,
                    outward_normal=n,
                    fallback_scale=mesh.uv_fallback_scale,
                )
            else:
                uv = box_project_uv(n, scale_u=mesh.uv_fallback_scale, scale_v=mesh.uv_fallback_scale)
            if f.smooth:
                any_smooth = True

        if mesh.force_detail is True:
            contents |= CONTENTS_DETAIL
        elif mesh.force_detail is False:
            contents &= ~CONTENTS_DETAIL

        brush_faces.append(
            BrushFace(
                p1=v0,
                p2=v2,
                p3=v1,
                normal=n,
                d=d,
                texture=tex,
                uv=uv,
                contents=contents,
                surface=surface,
                value=val,
            )
        )

    if len(brush_faces) < 4:
        return None

    return ConvexBrush(
        faces=brush_faces,
        smooth=any_smooth,
        phong_angle=mesh.phong_angle if any_smooth else 0.0,
        phong_group=mesh.phong_group if any_smooth else 0,
        source_name=mesh.name,
        entity_class=mesh.entity_class,
        entity_kv=dict(mesh.entity_kv),
    )


# ---------------------------------------------------------------------------
# Exact BSP Plane Splitting for Closed Concave Solids
# ---------------------------------------------------------------------------


def _split_polygon_by_plane(
    face: PolyFace,
    plane: Plane,
    eps: float = 0.02,
) -> Tuple[Optional[PolyFace], Optional[PolyFace], Optional[Tuple[Vec3, Vec3]]]:
    """Split a polygon against plane=(n, d).

    Returns (front_face, back_face, cut_segment_for_back_cap) where:
      - front means dot(n, v) > d
      - back means dot(n, v) < d
      - cut_segment = (p_front_to_back, p_back_to_front) is directed CCW around +n on the back cap!
    """
    pn, pd = plane
    verts = face.verts
    uvs = face.uvs if (face.uvs and len(face.uvs) == len(verts)) else None
    dists = [vdot(pn, v) - pd for v in verts]

    pos = sum(1 for x in dists if x > eps)
    neg = sum(1 for x in dists if x < -eps)

    if pos == 0 and neg == 0:
        # Coplanar with split plane
        pl = face.normal_and_d()
        if pl is not None and vdot(pl[0], pn) >= 0.0:
            return None, face, None
        return face, None, None
    if neg == 0:
        return face, None, None
    if pos == 0:
        return None, face, None

    front_v: List[Vec3] = []
    front_uv: List[Vec2] = []
    back_v: List[Vec3] = []
    back_uv: List[Vec2] = []
    p_bf: Optional[Vec3] = None  # Crossing back -> front
    p_fb: Optional[Vec3] = None  # Crossing front -> back

    m = len(verts)
    for i in range(m):
        j = (i + 1) % m
        vi, vj = verts[i], verts[j]
        di, dj = dists[i], dists[j]
        uvi = uvs[i] if uvs else (0.0, 0.0)
        uvj = uvs[j] if uvs else (0.0, 0.0)

        if di >= -eps:
            front_v.append(vi)
            if uvs:
                front_uv.append(uvi)
        if di <= eps:
            back_v.append(vi)
            if uvs:
                back_uv.append(uvi)

        # Edge crosses strictly from one side to the other
        if (di > eps and dj < -eps) or (di < -eps and dj > eps):
            t = di / (di - dj)
            pt = vlerp(vi, vj, t)
            uvt = uvlerp(uvi, uvj, t)
            front_v.append(pt)
            back_v.append(pt)
            if uvs:
                front_uv.append(uvt)
                back_uv.append(uvt)
            if di < -eps and dj > eps:
                p_bf = pt
            else:
                p_fb = pt
        elif abs(di) <= eps:
            # Vertex lies directly on the plane; record entry/exit if adjacent edges cross sides
            d_prev = dists[(i - 1) % m]
            if d_prev < -eps and dj > eps:
                p_bf = vi
            elif d_prev > eps and dj < -eps:
                p_fb = vi

    def _dedup_poly(pv: List[Vec3], puv: List[Vec2]) -> Optional[PolyFace]:
        cv: List[Vec3] = []
        cuv: List[Vec2] = []
        for idx, p in enumerate(pv):
            if cv and vlen_sq(vsub(p, cv[-1])) < 1e-6:
                continue
            cv.append(p)
            if puv:
                cuv.append(puv[idx])
        if len(cv) >= 2 and vlen_sq(vsub(cv[0], cv[-1])) < 1e-6:
            cv.pop()
            if cuv:
                cuv.pop()
        if len(cv) < 3:
            return None
        _, a = polygon_normal_area(cv)
        if a < 1e-4:
            return None
        return PolyFace(
            verts=cv,
            uvs=cuv if (uvs and len(cuv) == len(cv)) else None,
            material_idx=face.material_idx,
            smooth=face.smooth,
            is_cap=face.is_cap,
            uv_proj=face.uv_proj,
        )

    f_face = _dedup_poly(front_v, front_uv)
    b_face = _dedup_poly(back_v, back_uv)

    cut_seg: Optional[Tuple[Vec3, Vec3]] = None
    if p_fb is not None and p_bf is not None and vlen_sq(vsub(p_fb, p_bf)) > 1e-6:
        cut_seg = (p_fb, p_bf)
    return f_face, b_face, cut_seg


def _collect_uncapped_plane_segments(
    faces: Sequence[PolyFace],
    plane: Plane,
    eps: float = 0.03,
) -> List[Tuple[Vec3, Vec3]]:
    """Find exact missing cap boundary segments on `plane` by directed half-edge cancellation.

    Splits collinear on-plane segments at any intermediate on-plane vertices (handling T-junctions
    from partial coplanar walls cleanly), cancels matched opposite pairs (a->b with b->a), and
    returns each surviving unmatched edge reversed (b->a) so it bounds the missing cap CCW!
    """
    pn, pd = plane
    raw_segs: List[Tuple[Vec3, Vec3]] = []
    plane_pts: Dict[Tuple[int, int, int], Vec3] = {}

    for f in faces:
        m = len(f.verts)
        for i in range(m):
            a = f.verts[i]
            b = f.verts[(i + 1) % m]
            if abs(vdot(pn, a) - pd) <= eps and abs(vdot(pn, b) - pd) <= eps:
                ka = _weld_key(a, 500.0)
                kb = _weld_key(b, 500.0)
                if ka == kb:
                    continue
                plane_pts.setdefault(ka, a)
                plane_pts.setdefault(kb, b)
                raw_segs.append((plane_pts[ka], plane_pts[kb]))

    if not raw_segs:
        return []

    # Subdivide any segment containing intermediate collinear on-plane vertices (T-junction safe!)
    all_pts = list(plane_pts.values())
    sub_segs: List[Tuple[Tuple[int, int, int], Tuple[int, int, int]]] = []
    for a, b in raw_segs:
        ab = vsub(b, a)
        ab_len2 = vlen_sq(ab)
        if ab_len2 < 1e-6:
            continue
        ab_len = math.sqrt(ab_len2)
        mids: List[Tuple[float, Tuple[int, int, int]]] = [(0.0, _weld_key(a, 500.0)), (1.0, _weld_key(b, 500.0))]
        for p in all_pts:
            kp = _weld_key(p, 500.0)
            if kp == mids[0][1] or kp == mids[1][1]:
                continue
            ap = vsub(p, a)
            t = vdot(ap, ab) / ab_len2
            if 1e-4 < t < 1.0 - 1e-4:
                proj = vadd(a, vscale(ab, t))
                if vlen_sq(vsub(p, proj)) < (0.04 * 0.04):
                    mids.append((t, kp))
        mids.sort(key=lambda item: item[0])
        for idx in range(len(mids) - 1):
            k0, k1 = mids[idx][1], mids[idx + 1][1]
            if k0 != k1:
                sub_segs.append((k0, k1))

    # Cancel opposite directed half-edges (k0 -> k1) against (k1 -> k0)
    edge_bal: Dict[Tuple[Tuple[int, int, int], Tuple[int, int, int]], int] = defaultdict(int)
    for k0, k1 in sub_segs:
        if edge_bal[(k1, k0)] > 0:
            edge_bal[(k1, k0)] -= 1
        else:
            edge_bal[(k0, k1)] += 1

    # Surviving unmatched edges (k0 -> k1) must be closed by cap edges (k1 -> k0)
    out: List[Tuple[Vec3, Vec3]] = []
    for (k0, k1), cnt in edge_bal.items():
        for _ in range(cnt):
            out.append((plane_pts[k1], plane_pts[k0]))
    return out


def _stitch_and_cap_single_side(
    segments: Sequence[Tuple[Vec3, Vec3]],
    cap_normal: Vec3,
    material_idx: int,
) -> List[PolyFace]:
    """Stitch directed boundary segments into 2D loops (bridging holes) and emit cap faces facing `cap_normal`."""
    if len(segments) < 3:
        return []

    pn = cap_normal
    t_ax, b_ax = plane_basis(pn)
    origin = segments[0][0]

    key_to_pt: Dict[Tuple[int, int, int], Vec3] = {}
    adj: Dict[Tuple[int, int, int], List[Tuple[int, int, int]]] = defaultdict(list)
    for a, b in segments:
        ka = _weld_key(a, 500.0)
        kb = _weld_key(b, 500.0)
        if ka == kb:
            continue
        key_to_pt.setdefault(ka, a)
        key_to_pt.setdefault(kb, b)
        adj[ka].append(kb)

    loops: List[List[Vec3]] = []
    while True:
        start_k = next((k for k, nxt in adj.items() if nxt), None)
        if start_k is None:
            break
        loop_keys = [start_k]
        cur = adj[start_k].pop()
        guard = len(segments) + 4
        closed = False
        while guard > 0:
            guard -= 1
            if cur == start_k:
                closed = True
                break
            if cur in loop_keys:
                idx = loop_keys.index(cur)
                sub = loop_keys[idx:]
                if len(sub) >= 3:
                    loops.append([key_to_pt[k] for k in sub])
                loop_keys = loop_keys[:idx]
                if not loop_keys:
                    break
            loop_keys.append(cur)
            nxts = adj.get(cur)
            if not nxts:
                break
            cur = nxts.pop()
        if closed and len(loop_keys) >= 3:
            loops.append([key_to_pt[k] for k in loop_keys])

    if not loops:
        return []

    def _to_2d(p: Vec3) -> Vec2:
        d = vsub(p, origin)
        return (vdot(d, t_ax), vdot(d, b_ax))

    def _signed_area_2d(pts2: Sequence[Vec2]) -> float:
        s = 0.0
        m = len(pts2)
        for i in range(m):
            x1, y1 = pts2[i]
            x2, y2 = pts2[(i + 1) % m]
            s += x1 * y2 - x2 * y1
        return 0.5 * s

    def _pt_in_poly_2d(pt: Vec2, poly: Sequence[Vec2]) -> bool:
        x, y = pt
        inside = False
        m = len(poly)
        j = m - 1
        for i in range(m):
            xi, yi = poly[i]
            xj, yj = poly[j]
            if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) + 1e-18) + xi):
                inside = not inside
            j = i
        return inside

    outers: List[Tuple[List[Vec3], List[Vec2], float]] = []
    holes: List[Tuple[List[Vec3], List[Vec2], float]] = []
    for lp in loops:
        p2 = [_to_2d(v) for v in lp]
        a = _signed_area_2d(p2)
        if abs(a) < 1e-4:
            continue
        if a > 0.0:
            outers.append((lp, p2, a))
        else:
            holes.append((lp, p2, -a))

    merged_polygons: List[List[Vec3]] = []
    used_holes: Set[int] = set()
    outers.sort(key=lambda item: item[2])
    for o_pts, o_p2, _ in outers:
        cur_pts = list(o_pts)
        cur_p2 = list(o_p2)
        contained: List[Tuple[float, int, List[Vec3], List[Vec2]]] = []
        for hi, (h_pts, h_p2, _) in enumerate(holes):
            if hi in used_holes:
                continue
            if _pt_in_poly_2d(h_p2[0], cur_p2):
                max_x = max(p[0] for p in h_p2)
                contained.append((max_x, hi, h_pts, h_p2))
        contained.sort(key=lambda item: -item[0])
        for _, hi, h_pts, h_p2 in contained:
            used_holes.add(hi)
            h_idx = max(range(len(h_p2)), key=lambda idx: h_p2[idx][0])
            hx, hy = h_p2[h_idx]
            best_o = min(
                range(len(cur_p2)),
                key=lambda idx: (
                    0 if cur_p2[idx][0] >= hx - 1e-4 else 1,
                    (cur_p2[idx][0] - hx) ** 2 + (cur_p2[idx][1] - hy) ** 2,
                ),
            )
            hole_ring_3d = h_pts[h_idx:] + h_pts[:h_idx] + [h_pts[h_idx]]
            hole_ring_2d = h_p2[h_idx:] + h_p2[:h_idx] + [h_p2[h_idx]]
            cur_pts = cur_pts[: best_o + 1] + hole_ring_3d + cur_pts[best_o:]
            cur_p2 = cur_p2[: best_o + 1] + hole_ring_2d + cur_p2[best_o:]
        merged_polygons.append(cur_pts)

    for hi, (h_pts, _, _) in enumerate(holes):
        if hi not in used_holes:
            merged_polygons.append(list(reversed(h_pts)))

    caps: List[PolyFace] = []
    for poly in merged_polygons:
        tris = ear_clip_polygon_3d(poly, pn)
        for i0, i1, i2 in tris:
            tv = [poly[i0], poly[i1], poly[i2]]
            tn, ta = polygon_normal_area(tv)
            if tn is None or ta < 1e-4:
                continue
            if vdot(tn, pn) < 0.0:
                tv = [tv[0], tv[2], tv[1]]
            caps.append(PolyFace(verts=tv, material_idx=material_idx, smooth=False, is_cap=True))
    return caps


def _choose_reflex_split_plane(faces: Sequence[PolyFace], eps: float = 0.08) -> Optional[Plane]:
    """Select an optimal cutting plane from faces adjacent to concave (reflex) edges."""
    pts = _all_verts_of(faces)
    candidates: List[Plane] = []
    for f in faces:
        pl = f.normal_and_d()
        if pl is None:
            continue
        n, d = pl
        # Only a plane with vertices strictly in FRONT of it can resolve a concavity
        has_front = any(vdot(n, p) - d > eps for p in pts)
        has_back = any(vdot(n, p) - d < -eps for p in pts)
        if not (has_front and has_back):
            continue
        # Deduplicate candidate planes
        if any(abs(vdot(n, cn)) > 0.999 and abs(d - cd) < 0.05 for cn, cd in candidates):
            continue
        candidates.append(pl)

    if not candidates:
        return None

    best_score = -1e18
    best_plane: Optional[Plane] = None
    for n, d in candidates:
        front_c = back_c = split_c = 0
        for f in faces:
            pos = neg = 0
            for v in f.verts:
                s = vdot(n, v) - d
                if s > 0.03:
                    pos += 1
                elif s < -0.03:
                    neg += 1
            if pos > 0 and neg > 0:
                split_c += 1
            elif pos > 0:
                front_c += 1
            elif neg > 0:
                back_c += 1
        if front_c + split_c == 0 or back_c + split_c == 0:
            continue
        # Strong bonus for axis-aligned splits (clean rectilinear TrenchBroom walls!), heavy penalty for splitting faces
        is_axial = max(abs(n[0]), abs(n[1]), abs(n[2])) > 0.999
        balance = -abs(front_c - back_c) * 0.25
        score = (20.0 if is_axial else 0.0) - (split_c * 4.0) + balance
        if score > best_score:
            best_score = score
            best_plane = (n, d)

    return best_plane


def _decompose_concave_recursive(
    faces: List[PolyFace],
    mesh: MeshObject,
    depth: int,
    fallback_cap_tex: str,
) -> List[ConvexBrush]:
    if len(faces) < 4:
        return []
    if is_convex_solid(faces):
        b = convex_faces_to_brush(faces, mesh, fallback_cap_tex=fallback_cap_tex)
        return [b] if b is not None else []

    if depth >= mesh.max_decomp_depth:
        # Safe fallback: thicken exterior faces so we never emit an invalid concave brush
        return thicken_open_shell([f for f in faces if not f.is_cap], mesh, fallback_cap_tex=fallback_cap_tex)

    split_plane = _choose_reflex_split_plane(faces)
    if split_plane is None:
        return thicken_open_shell([f for f in faces if not f.is_cap], mesh, fallback_cap_tex=fallback_cap_tex)

    front_faces: List[PolyFace] = []
    back_faces: List[PolyFace] = []
    cap_mat_idx = faces[0].material_idx

    for f in faces:
        ff, bf, _seg = _split_polygon_by_plane(f, split_plane)
        if ff is not None:
            front_faces.append(ff)
        if bf is not None:
            back_faces.append(bf)

    if not front_faces or not back_faces:
        return thicken_open_shell([f for f in faces if not f.is_cap], mesh, fallback_cap_tex=fallback_cap_tex)

    pn = split_plane[0]
    back_segs = _collect_uncapped_plane_segments(back_faces, split_plane)
    front_segs = _collect_uncapped_plane_segments(front_faces, split_plane)
    back_faces.extend(_stitch_and_cap_single_side(back_segs, pn, cap_mat_idx))
    front_faces.extend(_stitch_and_cap_single_side(front_segs, (-pn[0], -pn[1], -pn[2]), cap_mat_idx))

    out: List[ConvexBrush] = []
    out.extend(_decompose_concave_recursive(front_faces, mesh, depth + 1, fallback_cap_tex))
    out.extend(_decompose_concave_recursive(back_faces, mesh, depth + 1, fallback_cap_tex))
    return out


# ---------------------------------------------------------------------------
# Open Shell Thickening, Terrain Prisms, & Quick Convex Hull
# ---------------------------------------------------------------------------


def thicken_open_shell(
    faces: Sequence[PolyFace],
    mesh: MeshObject,
    *,
    fallback_cap_tex: str,
) -> List[ConvexBrush]:
    """Extrude each planar face along -face_normal by shell_thickness into a strictly convex brush."""
    thickness = max(1.0, float(mesh.shell_thickness))
    brushes: List[ConvexBrush] = []
    for raw_f in faces:
        for f in _split_face_if_nonplanar(raw_f):
            n, area = polygon_normal_area(f.verts)
            if n is None or area < 1e-4:
                continue
            offset = vscale(n, -thickness)
            front = f.verts
            back = [vadd(v, offset) for v in front]
            nv = len(front)
            prism_faces: List[PolyFace] = [
                f,
                PolyFace(verts=list(reversed(back)), material_idx=f.material_idx, smooth=False, is_cap=True),
            ]
            for i in range(nv):
                j = (i + 1) % nv
                side = [front[j], front[i], back[i], back[j]]
                prism_faces.append(PolyFace(verts=side, material_idx=f.material_idx, smooth=False, is_cap=True))
            b = convex_faces_to_brush(prism_faces, mesh, fallback_cap_tex=fallback_cap_tex)
            if b is not None:
                brushes.append(b)
    return brushes


def terrain_to_prisms(
    faces: Sequence[PolyFace],
    mesh: MeshObject,
    *,
    fallback_cap_tex: str,
) -> List[ConvexBrush]:
    """Convert upward-facing terrain mesh into airtight 5-plane vertical prisms down to Z_min - pad."""
    all_pts = _all_verts_of(faces)
    if not all_pts:
        return []
    z_base = min(p[2] for p in all_pts) - max(4.0, float(mesh.terrain_base_pad))
    if mesh.grid_snap > 0.0:
        z_base = math.floor(z_base / mesh.grid_snap) * mesh.grid_snap

    brushes: List[ConvexBrush] = []
    for raw_f in faces:
        n, area = polygon_normal_area(raw_f.verts)
        if n is None or area < 1e-4:
            continue
        # Ensure triangle faces upward (+Z)
        tris = ear_clip_polygon_3d(raw_f.verts, n)
        for a, b, c in tris:
            v0, v1, v2 = raw_f.verts[a], raw_f.verts[b], raw_f.verts[c]
            tn, ta = polygon_normal_area([v0, v1, v2])
            if tn is None or ta < 1e-4 or abs(tn[2]) < 0.02:
                continue
            if tn[2] < 0.0:
                v1, v2 = v2, v1
                b, c = c, b
            tuv = [raw_f.uvs[a], raw_f.uvs[b], raw_f.uvs[c]] if (raw_f.uvs and len(raw_f.uvs) == len(raw_f.verts)) else None
            b0 = (v0[0], v0[1], z_base)
            b1 = (v1[0], v1[1], z_base)
            b2 = (v2[0], v2[1], z_base)
            prism = [
                PolyFace(verts=[v0, v1, v2], uvs=tuv, material_idx=raw_f.material_idx, smooth=raw_f.smooth, is_cap=False, uv_proj=raw_f.uv_proj),
                PolyFace(verts=[b0, b2, b1], material_idx=raw_f.material_idx, smooth=False, is_cap=True),
                PolyFace(verts=[v1, v0, b0, b1], material_idx=raw_f.material_idx, smooth=False, is_cap=True),
                PolyFace(verts=[v2, v1, b1, b2], material_idx=raw_f.material_idx, smooth=False, is_cap=True),
                PolyFace(verts=[v0, v2, b2, b0], material_idx=raw_f.material_idx, smooth=False, is_cap=True),
            ]
            br = convex_faces_to_brush(prism, mesh, fallback_cap_tex=fallback_cap_tex)
            if br is not None:
                brushes.append(br)
    return brushes


def points_to_convex_hull_brush(
    points: Sequence[Vec3],
    mesh: MeshObject,
    *,
    fallback_cap_tex: str,
) -> Optional[ConvexBrush]:
    """Compute exact 3D convex hull of arbitrary points (incremental hull) as 1 ConvexBrush."""
    # Deduplicate points
    pts: List[Vec3] = []
    seen: Set[Tuple[int, int, int]] = set()
    for p in points:
        k = _weld_key(p, 500.0)
        if k not in seen:
            seen.add(k)
            pts.append(p)
    if len(pts) < 4:
        return None

    # Build initial non-degenerate tetrahedron from extremal points
    i0 = min(range(len(pts)), key=lambda i: (pts[i][0], pts[i][1], pts[i][2]))
    i1 = max(range(len(pts)), key=lambda i: vlen_sq(vsub(pts[i], pts[i0])))
    if vlen_sq(vsub(pts[i1], pts[i0])) < 1e-6:
        return None
    e01 = vsub(pts[i1], pts[i0])
    i2 = max(range(len(pts)), key=lambda i: vlen_sq(vcross(e01, vsub(pts[i], pts[i0]))))
    tri_n = vnorm(vcross(e01, vsub(pts[i2], pts[i0])))
    if tri_n is None:
        return None
    d0 = vdot(tri_n, pts[i0])
    i3 = max(range(len(pts)), key=lambda i: abs(vdot(tri_n, pts[i]) - d0))
    if abs(vdot(tri_n, pts[i3]) - d0) < 1e-3:
        return None

    if vdot(tri_n, pts[i3]) - d0 > 0.0:
        # Ensure initial base triangle points AWAY from i3
        i1, i2 = i2, i1

    hull_tris: List[Tuple[int, int, int]] = [
        (i0, i1, i2),
        (i0, i3, i1),
        (i1, i3, i2),
        (i2, i3, i0),
    ]

    def _tri_plane(t: Tuple[int, int, int]) -> Optional[Plane]:
        a, b, c = pts[t[0]], pts[t[1]], pts[t[2]]
        n = vnorm(vcross(vsub(b, a), vsub(c, a)))
        if n is None:
            return None
        return (n, vdot(n, a))

    # Incremental convex hull insertion
    for pi in range(len(pts)):
        if pi in (i0, i1, i2, i3):
            continue
        p = pts[pi]
        visible: List[int] = []
        for ti, t in enumerate(hull_tris):
            pl = _tri_plane(t)
            if pl is not None and vdot(pl[0], p) - pl[1] > 1e-3:
                visible.append(ti)
        if not visible:
            continue
        vis_set = set(visible)
        # Horizon edges: directed edges (a, b) of visible faces whose reverse (b, a) is NOT visible
        edge_set: Set[Tuple[int, int]] = set()
        for ti in visible:
            a, b, c = hull_tris[ti]
            for e in ((a, b), (b, c), (c, a)):
                edge_set.add(e)
        horizon = [e for e in edge_set if (e[1], e[0]) not in edge_set]
        hull_tris = [t for ti, t in enumerate(hull_tris) if ti not in vis_set]
        for a, b in horizon:
            hull_tris.append((a, b, pi))

    poly_faces = [
        PolyFace(verts=[pts[a], pts[b], pts[c]], material_idx=0, smooth=False, is_cap=False)
        for (a, b, c) in hull_tris
    ]
    return convex_faces_to_brush(poly_faces, mesh, fallback_cap_tex=fallback_cap_tex)


# ---------------------------------------------------------------------------
# Public Entrypoint: Decompose a MeshObject into Validated ConvexBrushes
# ---------------------------------------------------------------------------


def decompose_mesh_to_brushes(mesh: MeshObject) -> Tuple[List[ConvexBrush], List[str]]:
    """Decompose a MeshObject into airtight, validated ConvexBrushes according to `mesh.mode`."""
    warnings: List[str] = []
    mats = mesh.materials or [MaterialSpec("default", "common/0_default")]
    cap_tex = mesh.internal_cap_texture or mats[0].texture
    mode = (mesh.mode or "AUTO").upper()

    if mode == "HULL":
        snapped = [snap_vec3(v, mesh.grid_snap) for v in mesh.verts]
        hb = points_to_convex_hull_brush(snapped, mesh, fallback_cap_tex=cap_tex)
        if hb is None:
            warnings.append(f"Object '{mesh.name}': convex hull failed (degenerate or <4 non-coplanar vertices).")
            return [], warnings
        return [hb], warnings

    islands = weld_and_split_islands(mesh)
    if not islands:
        warnings.append(f"Object '{mesh.name}': no valid faces to export.")
        return [], warnings

    brushes: List[ConvexBrush] = []
    for island in islands:
        # Ensure all faces are planar & convex before convexity / splitting checks
        clean_island: List[PolyFace] = []
        for f in island:
            clean_island.extend(_split_face_if_nonplanar(f))
        if not clean_island:
            continue

        if mode == "TERRAIN":
            brushes.extend(terrain_to_prisms(clean_island, mesh, fallback_cap_tex=cap_tex))
            continue

        if mode == "THICKEN":
            brushes.extend(thicken_open_shell(clean_island, mesh, fallback_cap_tex=cap_tex))
            continue

        closed = is_closed_manifold(clean_island)
        if closed:
            clean_island = ensure_outward_winding(clean_island)

        if mode == "CONVEX":
            if closed and is_convex_solid(clean_island):
                b = convex_faces_to_brush(clean_island, mesh, fallback_cap_tex=cap_tex)
                if b is not None:
                    brushes.append(b)
                    continue
            hb = points_to_convex_hull_brush(_all_verts_of(clean_island), mesh, fallback_cap_tex=cap_tex)
            if hb is not None:
                brushes.append(hb)
            continue

        # AUTO or DECOMPOSE:
        if closed:
            if is_convex_solid(clean_island):
                b = convex_faces_to_brush(clean_island, mesh, fallback_cap_tex=cap_tex)
                if b is not None:
                    brushes.append(b)
            else:
                brushes.extend(_decompose_concave_recursive(clean_island, mesh, 0, cap_tex))
        else:
            # Open shell in AUTO mode: if all normals face upward, ask whether terrain or thicken
            up_faces = sum(1 for f in clean_island if (polygon_normal_area(f.verts)[0] or (0, 0, 0))[2] > 0.2)
            if up_faces == len(clean_island) and len(clean_island) >= 2 and mesh.shell_thickness <= 0.0:
                brushes.extend(terrain_to_prisms(clean_island, mesh, fallback_cap_tex=cap_tex))
            else:
                warnings.append(
                    f"Object '{mesh.name}': open/non-manifold island ({len(clean_island)} faces) thickened by {mesh.shell_thickness:g}u."
                )
                brushes.extend(thicken_open_shell(clean_island, mesh, fallback_cap_tex=cap_tex))

    return brushes, warnings
