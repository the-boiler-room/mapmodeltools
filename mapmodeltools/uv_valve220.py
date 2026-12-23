"""Exact affine Blender-UV to Valve-220 projection solver with world-space box fallback."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Sequence, Tuple

from .math3d import (
    Vec2,
    Vec3,
    polygon_normal_area,
    solve_3x3,
    vcross,
    vdot,
    vlen,
    vnorm,
    vsub,
)

MIN_UV_SCALE = 0.005
MAX_UV_SCALE = 1024.0


@dataclass(frozen=True)
class Valve220UV:
    u_axis: Vec3
    u_offset: float
    v_axis: Vec3
    v_offset: float
    rotation: float
    scale_u: float
    scale_v: float

    def eval_texel(self, point: Vec3) -> Vec2:
        """Evaluate exact Valve-220 texel coordinates (s, t) at 3D point."""
        s = vdot(point, self.u_axis) / self.scale_u + self.u_offset
        t = vdot(point, self.v_axis) / self.scale_v + self.v_offset
        return (s, t)

    def signature(self, tol: int = 3) -> Tuple[float, ...]:
        """Quantized comparison key so coplanar faces with matching projections can merge."""
        return (
            round(self.u_axis[0], tol),
            round(self.u_axis[1], tol),
            round(self.u_axis[2], tol),
            round(self.u_offset, 1),
            round(self.v_axis[0], tol),
            round(self.v_axis[1], tol),
            round(self.v_axis[2], tol),
            round(self.v_offset, 1),
            round(self.scale_u, tol),
            round(self.scale_v, tol),
        )


def auto_box_uv_axes(outward_normal: Vec3) -> Tuple[Vec3, Vec3]:
    """Clean world-space Valve-220 projection axes facing outside (L->R U, top->down V)."""
    n = vnorm(outward_normal) or (0.0, 0.0, 1.0)
    nx, ny, nz = n
    if abs(nz) > 0.85:
        return ((1.0, 0.0, 0.0), (0.0, -1.0, 0.0))
    u = vnorm((-ny, nx, 0.0)) or (1.0, 0.0, 0.0)
    v = vnorm(vcross(u, n)) or (0.0, 0.0, -1.0)
    return (u, v)


def box_project_uv(
    outward_normal: Vec3,
    scale_u: float = 1.0,
    scale_v: float = 1.0,
    u_offset: float = 0.0,
    v_offset: float = 0.0,
) -> Valve220UV:
    u_ax, v_ax = auto_box_uv_axes(outward_normal)
    return Valve220UV(
        u_axis=u_ax,
        u_offset=u_offset,
        v_axis=v_ax,
        v_offset=v_offset,
        rotation=0.0,
        scale_u=scale_u,
        scale_v=scale_v,
    )


def _wrap_offset(off: float, period: float) -> float:
    """Keep texel offsets tidy while preserving exact modulo-period alignment."""
    if period <= 0.0 or not math.isfinite(off):
        return 0.0
    if abs(off) <= 4.0 * period:
        return off
    wrapped = math.fmod(off, period)
    if wrapped > period * 0.5:
        wrapped -= period
    elif wrapped < -period * 0.5:
        wrapped += period
    return wrapped


def solve_valve220_uv(
    verts: Sequence[Vec3],
    uvs: Optional[Sequence[Vec2]],
    *,
    tex_size: Tuple[int, int] = (256, 256),
    outward_normal: Optional[Vec3] = None,
    fallback_scale: float = 1.0,
    flip_v: bool = True,
) -> Valve220UV:
    """Solve exact Valve-220 UV axes/offsets/scales from per-vertex Blender UVs.

    In Valve-220:
        s_texel = dot(P, u_axis) / scale_u + u_offset
        t_texel = dot(P, v_axis) / scale_v + v_offset

    Blender UVs have +V pointing UP, while Valve-220/Kingpin +V points DOWN, so
    `flip_v=True` maps `t_texel = (1.0 - uv.y) * tex_h`.
    Falls back cleanly to world-space box projection on degenerate/missing UVs.
    """
    n = vnorm(outward_normal) if outward_normal is not None else None
    if n is None:
        n, _ = polygon_normal_area(verts)
    if n is None:
        n = (0.0, 0.0, 1.0)

    if not uvs or len(uvs) != len(verts) or len(verts) < 3:
        return box_project_uv(n, scale_u=fallback_scale, scale_v=fallback_scale)

    tex_w = max(1.0, float(tex_size[0]))
    tex_h = max(1.0, float(tex_size[1]))

    # Pick the largest-area 3D triangle on this face for optimal numerical conditioning
    best_idx = (0, 1, 2)
    best_a = 0.0
    nv = len(verts)
    limit = min(nv, 12)
    for i in range(limit):
        for j in range(i + 1, limit):
            e1 = vsub(verts[j], verts[i])
            for k in range(j + 1, limit):
                cr = vcross(e1, vsub(verts[k], verts[i]))
                a = vlen(cr)
                if a > best_a:
                    best_a = a
                    best_idx = (i, j, k)
    if best_a < 1e-6:
        return box_project_uv(n, scale_u=fallback_scale, scale_v=fallback_scale)

    i0, i1, i2 = best_idx
    p0, p1, p2 = verts[i0], verts[i1], verts[i2]
    uv0, uv1, uv2 = uvs[i0], uvs[i1], uvs[i2]

    s0, s1, s2 = uv0[0] * tex_w, uv1[0] * tex_w, uv2[0] * tex_w
    if flip_v:
        t0, t1, t2 = (1.0 - uv0[1]) * tex_h, (1.0 - uv1[1]) * tex_h, (1.0 - uv2[1]) * tex_h
    else:
        t0, t1, t2 = uv0[1] * tex_h, uv1[1] * tex_h, uv2[1] * tex_h

    e1 = vsub(p1, p0)
    e2 = vsub(p2, p0)

    # Solve in-plane texel gradients g_u, g_v: dot(e1, g) = ds1, dot(e2, g) = ds2, dot(n, g) = 0
    g_u = solve_3x3(e1, e2, n, (s1 - s0, s2 - s0, 0.0))
    g_v = solve_3x3(e1, e2, n, (t1 - t0, t2 - t0, 0.0))
    if g_u is None or g_v is None:
        return box_project_uv(n, scale_u=fallback_scale, scale_v=fallback_scale)

    len_u = vlen(g_u)
    len_v = vlen(g_v)
    if len_u < 1e-7 or len_v < 1e-7:
        return box_project_uv(n, scale_u=fallback_scale, scale_v=fallback_scale)

    su = 1.0 / len_u
    sv = 1.0 / len_v
    if not (MIN_UV_SCALE <= su <= MAX_UV_SCALE and MIN_UV_SCALE <= sv <= MAX_UV_SCALE):
        return box_project_uv(n, scale_u=fallback_scale, scale_v=fallback_scale)

    u_ax = (g_u[0] * su, g_u[1] * su, g_u[2] * su)
    v_ax = (g_v[0] * sv, g_v[1] * sv, g_v[2] * sv)

    # Reject near-collinear U/V projection axes (collapsed UV island -> qbsp texinfo errors)
    if vlen(vcross(u_ax, v_ax)) < 1e-3:
        return box_project_uv(n, scale_u=fallback_scale, scale_v=fallback_scale)

    u_off = _wrap_offset(s0 - vdot(p0, g_u), tex_w)
    v_off = _wrap_offset(t0 - vdot(p0, g_v), tex_h)

    return Valve220UV(
        u_axis=u_ax,
        u_offset=u_off,
        v_axis=v_ax,
        v_offset=v_off,
        rotation=0.0,
        scale_u=su,
        scale_v=sv,
    )


# Quake 2 canonical base axes for legacy non-Valve-220 Standard format (QuArK / KPRadiant / stock qbsp)
_Q2_STD_AXES: Tuple[Tuple[Vec3, Vec3, Vec3], ...] = (
    ((0.0, 0.0,  1.0), (1.0, 0.0, 0.0), (0.0, -1.0,  0.0)),
    ((0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, -1.0,  0.0)),
    ((1.0, 0.0,  0.0), (0.0, 1.0, 0.0), (0.0,  0.0, -1.0)),
    ((-1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0,  0.0, -1.0)),
    ((0.0, 1.0,  0.0), (1.0, 0.0, 0.0), (0.0,  0.0, -1.0)),
    ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0,  0.0, -1.0)),
)


def valve220_to_standard_q2(
    outward_normal: Vec3,
    uv: Valve220UV,
    sample_point: Optional[Vec3] = None,
) -> Tuple[float, float, float, float, float]:
    """Convert a Valve-220 UV projection into Quake 2 Standard (u_off, v_off, rot_deg, scale_u, scale_v).

    Compatible with TrenchBroom Standard Q2, QuArK, KPRadiant, QERadiant, and legacy compilers.
    """
    n = vnorm(outward_normal) or (0.0, 0.0, 1.0)
    best_idx = max(range(6), key=lambda i: vdot(n, _Q2_STD_AXES[i][0]))
    _, base_u, base_v = _Q2_STD_AXES[best_idx]

    # Project Valve-220 gradient g_u = u_axis / scale_u onto (base_u, base_v) plane
    g_u = (uv.u_axis[0] / uv.scale_u, uv.u_axis[1] / uv.scale_u, uv.u_axis[2] / uv.scale_u)
    g_v = (uv.v_axis[0] / uv.scale_v, uv.v_axis[1] / uv.scale_v, uv.v_axis[2] / uv.scale_v)

    ux, uy = vdot(g_u, base_u), vdot(g_u, base_v)
    vx, vy = vdot(g_v, base_u), vdot(g_v, base_v)

    rot_rad = math.atan2(uy, ux) if (ux * ux + uy * uy) > 1e-12 else 0.0
    rot_deg = math.degrees(rot_rad)
    # Snap tiny float angles near 0 / 90 / 180 / 270 to exact degrees
    for snap_a in (0.0, 90.0, -90.0, 180.0, -180.0):
        if abs(rot_deg - snap_a) < 0.25:
            rot_deg = 0.0 if abs(snap_a) == 0.0 else snap_a
            rot_rad = math.radians(rot_deg)
            break

    ca, sa = math.cos(rot_rad), math.sin(rot_rad)
    ru = (base_u[0] * ca + base_v[0] * sa, base_u[1] * ca + base_v[1] * sa, base_u[2] * ca + base_v[2] * sa)
    rv = (-base_u[0] * sa + base_v[0] * ca, -base_u[1] * sa + base_v[1] * ca, -base_u[2] * sa + base_v[2] * ca)

    proj_u = vdot(g_u, ru)
    proj_v = vdot(g_v, rv)

    su = (1.0 / proj_u) if abs(proj_u) > 1e-6 else uv.scale_u
    sv = (1.0 / proj_v) if abs(proj_v) > 1e-6 else uv.scale_v
    su = max(-MAX_UV_SCALE, min(MAX_UV_SCALE, su))
    sv = max(-MAX_UV_SCALE, min(MAX_UV_SCALE, sv))
    if abs(su) < MIN_UV_SCALE:
        su = 1.0
    if abs(sv) < MIN_UV_SCALE:
        sv = 1.0

    if sample_point is not None:
        s_target, t_target = uv.eval_texel(sample_point)
        u_off = s_target - vdot(sample_point, ru) / su
        v_off = t_target - vdot(sample_point, rv) / sv
    else:
        u_off = uv.u_offset
        v_off = uv.v_offset

    return (u_off, v_off, rot_deg, su, sv)

