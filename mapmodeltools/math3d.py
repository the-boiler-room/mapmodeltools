"""Pure-Python 3D vector, plane, polygon clipping, and 3x3 linear algebra primitives (zero dependencies)."""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

Vec2 = Tuple[float, float]
Vec3 = Tuple[float, float, float]
Plane = Tuple[Vec3, float]  # (unit_outward_normal, d) where dot(n, p) == d

EPS_ZERO = 1e-9
EPS_PLANE = 1e-3


def fmt_num(v: float) -> str:
    """Format a float cleanly for Valve-220 .map output (exact ints when close, no -0)."""
    if abs(v) < 1e-6:
        return "0"
    r = round(v)
    if abs(v - r) < 1e-4:
        return str(int(r))
    s = f"{v:.5f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def vadd(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vsub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vscale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def vdot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def vcross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def vlen_sq(a: Vec3) -> float:
    return a[0] * a[0] + a[1] * a[1] + a[2] * a[2]


def vlen(a: Vec3) -> float:
    return math.sqrt(vlen_sq(a))


def vnorm(a: Vec3) -> Optional[Vec3]:
    l = vlen(a)
    if l < EPS_ZERO:
        return None
    inv = 1.0 / l
    return (a[0] * inv, a[1] * inv, a[2] * inv)


def vlerp(a: Vec3, b: Vec3, t: float) -> Vec3:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def uvlerp(a: Vec2, b: Vec2, t: float) -> Vec2:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def snap_vec3(v: Vec3, grid: float) -> Vec3:
    if grid <= 0.0:
        return v
    return (
        round(v[0] / grid) * grid,
        round(v[1] / grid) * grid,
        round(v[2] / grid) * grid,
    )


def polygon_normal_area(verts: Sequence[Vec3]) -> Tuple[Optional[Vec3], float]:
    """Newell's method polygon normal and area (robust for arbitrary planar n-gons)."""
    n = len(verts)
    if n < 3:
        return None, 0.0
    nx = ny = nz = 0.0
    for i in range(n):
        x1, y1, z1 = verts[i]
        x2, y2, z2 = verts[(i + 1) % n]
        nx += (y1 - y2) * (z1 + z2)
        ny += (z1 - z2) * (x1 + x2)
        nz += (x1 - x2) * (y1 + y2)
    l = math.sqrt(nx * nx + ny * ny + nz * nz)
    if l < EPS_ZERO:
        return None, 0.0
    return (nx / l, ny / l, nz / l), 0.5 * l


def best_plane_triangle(verts: Sequence[Vec3]) -> Optional[Tuple[Vec3, Vec3, Vec3]]:
    """Choose 3 vertices of a planar polygon forming the largest non-degenerate CCW triangle.

    Maximizing triangle area minimizes plane-normal drift when qbsp parses 3-point planes.
    """
    n = len(verts)
    if n < 3:
        return None
    if n == 3:
        cr = vcross(vsub(verts[1], verts[0]), vsub(verts[2], verts[0]))
        return (verts[0], verts[1], verts[2]) if vlen_sq(cr) > 1e-8 else None

    poly_n, _ = polygon_normal_area(verts)
    if poly_n is None:
        return None

    best_area = 0.0
    best_tri: Optional[Tuple[Vec3, Vec3, Vec3]] = None
    # Sample well-spaced pivot candidates (all pairs for small n, strided for large n)
    step = 1 if n <= 16 else max(1, n // 16)
    idxs = list(range(0, n, step))
    for ai in range(len(idxs)):
        a = verts[idxs[ai]]
        for bi in range(ai + 1, len(idxs)):
            b = verts[idxs[bi]]
            ab = vsub(b, a)
            for ci in range(bi + 1, len(idxs)):
                c = verts[idxs[ci]]
                cr = vcross(ab, vsub(c, a))
                signed = vdot(cr, poly_n)
                if signed > best_area:
                    best_area = signed
                    best_tri = (a, b, c)
    if best_area < 1e-6:
        return None
    return best_tri


def solve_3x3(
    r0: Vec3,
    r1: Vec3,
    r2: Vec3,
    rhs: Vec3,
) -> Optional[Vec3]:
    """Solve 3x3 linear system [r0; r1; r2] * x = rhs via Cramer's rule / Gaussian elimination."""
    a00, a01, a02 = r0
    a10, a11, a12 = r1
    a20, a21, a22 = r2
    det = (
        a00 * (a11 * a22 - a12 * a21)
        - a01 * (a10 * a22 - a12 * a20)
        + a02 * (a10 * a21 - a11 * a20)
    )
    if abs(det) < 1e-12:
        return None
    b0, b1, b2 = rhs
    inv = 1.0 / det
    x0 = (
        b0 * (a11 * a22 - a12 * a21)
        - a01 * (b1 * a22 - a12 * b2)
        + a02 * (b1 * a21 - a11 * b2)
    ) * inv
    x1 = (
        a00 * (b1 * a22 - a12 * b2)
        - b0 * (a10 * a22 - a12 * a20)
        + a02 * (a10 * b2 - b1 * a20)
    ) * inv
    x2 = (
        a00 * (a11 * b2 - b1 * a21)
        - a01 * (a10 * b2 - b1 * a20)
        + b0 * (a10 * a21 - a11 * a20)
    ) * inv
    return (x0, x1, x2)


def plane_basis(normal: Vec3) -> Tuple[Vec3, Vec3]:
    """Return orthonormal 2D basis (tangent, bitangent) spanning a plane with unit normal."""
    n = vnorm(normal) or (0.0, 0.0, 1.0)
    ref = (0.0, 0.0, 1.0) if abs(n[2]) < 0.9 else (1.0, 0.0, 0.0)
    t = vnorm(vcross(ref, n)) or (1.0, 0.0, 0.0)
    b = vnorm(vcross(n, t)) or (0.0, 1.0, 0.0)
    return t, b


def ear_clip_polygon_3d(verts: Sequence[Vec3], normal: Vec3) -> List[Tuple[int, int, int]]:
    """Triangulate a simple 3D planar polygon (convex or concave) via 2D ear clipping.

    Returns index triples into `verts` oriented CCW relative to `normal`.
    """
    n = len(verts)
    if n < 3:
        return []
    if n == 3:
        return [(0, 1, 2)]

    t_ax, b_ax = plane_basis(normal)
    origin = verts[0]
    pts2: List[Vec2] = [
        (vdot(vsub(p, origin), t_ax), vdot(vsub(p, origin), b_ax))
        for p in verts
    ]

    # Ensure 2D winding is CCW; if CW, reverse index order
    signed_area2 = 0.0
    for i in range(n):
        x1, y1 = pts2[i]
        x2, y2 = pts2[(i + 1) % n]
        signed_area2 += x1 * y2 - x2 * y1

    indices = list(range(n))
    flipped = False
    if signed_area2 < 0.0:
        indices.reverse()
        flipped = True

    def _cross2(a: Vec2, b: Vec2, c: Vec2) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def _pt_in_tri(p: Vec2, a: Vec2, b: Vec2, c: Vec2) -> bool:
        c1 = _cross2(a, b, p)
        c2 = _cross2(b, c, p)
        c3 = _cross2(c, a, p)
        return c1 >= -1e-7 and c2 >= -1e-7 and c3 >= -1e-7

    tris: List[Tuple[int, int, int]] = []
    guard = n * n + 10
    while len(indices) > 3 and guard > 0:
        guard -= 1
        ear_found = False
        m = len(indices)
        for i in range(m):
            i_prev = indices[(i - 1) % m]
            i_curr = indices[i]
            i_next = indices[(i + 1) % m]
            a, b, c = pts2[i_prev], pts2[i_curr], pts2[i_next]
            if _cross2(a, b, c) <= 1e-8:
                continue
            has_inside = False
            for j in indices:
                if j in (i_prev, i_curr, i_next):
                    continue
                if _pt_in_tri(pts2[j], a, b, c):
                    has_inside = True
                    break
            if not has_inside:
                tris.append((i_prev, i_curr, i_next))
                indices.pop(i)
                ear_found = True
                break
        if not ear_found:
            # Degenerate collinear vertex fallback: pop smallest-area corner
            i_prev, i_curr, i_next = indices[-1], indices[0], indices[1]
            if abs(_cross2(pts2[i_prev], pts2[i_curr], pts2[i_next])) > 1e-9:
                tris.append((i_prev, i_curr, i_next))
            indices.pop(0)

    if len(indices) == 3:
        tris.append((indices[0], indices[1], indices[2]))

    if flipped:
        tris = [(a, c, b) for (a, b, c) in tris]
    return tris


def intersect_three_planes(p1: Plane, p2: Plane, p3: Plane) -> Optional[Vec3]:
    """Exact intersection point of 3 planes (n_i . x = d_i)."""
    return solve_3x3(p1[0], p2[0], p3[0], (p1[1], p2[1], p3[1]))


def brush_vertices_from_planes(planes: Sequence[Plane], eps: float = 0.05) -> List[Vec3]:
    """Compute unique vertices of a convex brush defined by outward half-spaces (n . x <= d)."""
    m = len(planes)
    if m < 4:
        return []
    verts: List[Vec3] = []
    for i in range(m):
        for j in range(i + 1, m):
            for k in range(j + 1, m):
                pt = intersect_three_planes(planes[i], planes[j], planes[k])
                if pt is None:
                    continue
                # Reject points outside any half-space
                outside = False
                for l in range(m):
                    if l in (i, j, k):
                        continue
                    if vdot(planes[l][0], pt) - planes[l][1] > eps:
                        outside = True
                        break
                if outside:
                    continue
                # Deduplicate close points
                dup = False
                for ex in verts:
                    if vlen_sq(vsub(pt, ex)) < 1e-3:
                        dup = True
                        break
                if not dup:
                    verts.append(pt)
    return verts
