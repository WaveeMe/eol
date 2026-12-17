"""Движок «думающих орбов» — чистая математика, без Qt.

Порт ``thinking-orbs`` (src/engine/*.ts, presets.ts, profiles.ts):
https://github.com/Jakubantalik/Libraries.dev/tree/main/packages/thinking-orbs

Copyright (c) 2026 Jakub Antalik — MIT License (текст в LICENSE-thirdparty).
Порт на Python для проекта Эол; геометрия сверяется с spec/orbs-golden.json
(tests/test_thinking_orb.py).

Кадр = (dots, lines). Точка: (x, y, z, r, white, a); линия: (x1, y1, x2, y2, white, a, w).
Точки уже отсортированы по z (дальние первыми), радиусы подрезаны; линии рисуются раньше точек.
``white`` — значение «чернил» для светлой темы (0 = самый тёмный); на тёмной подложке
рисовальщик зеркалит его (1 - white), чтобы ближние точки были светлее.
"""
from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Tuple

Dot = Tuple[float, float, float, float, float, float]
Line = Tuple[float, float, float, float, float, float, float]
Frame = Tuple[List[Dot], List[Line]]
Opts = Dict[str, float]

PI = math.pi
_floor = math.floor


def js_round(x: float) -> int:
    """Math.round из JS: .5 округляется вверх (в Python round() — к чётному)."""
    return int(_floor(x + 0.5))


# --------------------------------------------------------------------------- core

def lerp(a: float, b: float, f: float) -> float:
    return a + (b - a) * f


def frac(x: float) -> float:
    return x - _floor(x)


def hash_d(a: float, b: float) -> float:
    h = math.sin(a * 12.9898 + b * 78.233) * 43758.5453
    return h - _floor(h)


def vnoise(x: float, y: float) -> float:
    xi = _floor(x)
    yi = _floor(y)
    fx = x - xi
    fy = y - yi
    fx = fx * fx * (3 - 2 * fx)
    fy = fy * fy * (3 - 2 * fy)
    a = hash_d(xi, yi)
    b = hash_d(xi + 1, yi)
    c = hash_d(xi, yi + 1)
    d = hash_d(xi + 1, yi + 1)
    return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy


def fib_dir(i: int, n: int) -> Tuple[float, float, float]:
    golden = PI * (3 - math.sqrt(5))
    y = 1 - (2 * (i + 0.5)) / n
    rad = math.sqrt(1 - y * y)
    a = i * golden
    return (rad * math.cos(a), y, rad * math.sin(a))


def angle_delta(a: float, b: float) -> float:
    return math.atan2(math.sin(a - b), math.cos(a - b))


def make_proj(yaw: float, tilt: float, cx: float, cy: float, scale: float):
    """Вращение + наклон + ортографическая проекция."""
    st = math.sin(tilt)
    ct = math.cos(tilt)
    sy = math.sin(yaw)
    cyw = math.cos(yaw)

    def proj(x: float, y: float, z: float) -> Tuple[float, float, float]:
        x1 = x * cyw + z * sy
        z1 = -x * sy + z * cyw
        y1 = y * ct - z1 * st
        z2 = y * st + z1 * ct
        return (cx + x1 * scale, cy - y1 * scale, z2)

    return proj


def radius_scale(size: float, pow_: float) -> float:
    return (size / 300) ** pow_


def finalize_frame(dots: List[list], lines: List[Line], r_min: float = 0.3) -> Frame:
    """Отбросить невидимое, подрезать радиусы, отсортировать дальние -> ближние."""
    visible: List[Dot] = []
    for d in dots:
        if d[5] < 0.02:
            continue
        visible.append((d[0], d[1], d[2], max(r_min, d[3]), d[4], d[5]))
    visible.sort(key=lambda d: d[2])  # сортировка устойчивая, как в JS
    return visible, [ln for ln in lines if ln[5] >= 0.02]


def _o(o: Opts, key: str, default: float) -> float:
    v = o.get(key)
    return default if v is None else v


# ------------------------------------------------------------------------ orbits

def frame_orbits(size: float, t: float, o: Opts) -> Frame:
    cx = cy = size / 2
    R = (size / 2) * 0.82
    pt = make_proj(t * 0.12, 0.3, cx, cy, 1)
    rs = radius_scale(size, _o(o, "rsPow", 0.6))

    dots: List[list] = []
    orbit_n = int(_o(o, "orbitN", 12))
    ghost_n = int(_o(o, "ghostN", 40))
    particles = int(_o(o, "particles", 3))
    ghost_r = _o(o, "ghostR", 0.9)
    ghost_a = _o(o, "ghostA", 0.5)
    part_r = _o(o, "partR", 1.2)
    part_rd = _o(o, "partRDepth", 1.6)

    for orb in range(orbit_n):
        h1 = hash_d(orb, 1.7)
        h2 = hash_d(orb, 5.2)
        h3 = hash_d(orb, 8.9)
        ro = R * (0.45 + 0.52 * h1)
        th = h1 * 2 * PI
        phi = math.acos(2 * h2 - 1)
        nx = math.sin(phi) * math.cos(th)
        ny = math.cos(phi)
        nz = math.sin(phi) * math.sin(th)
        ux = -ny
        uy = nx
        uz = 0.0
        ul = max(1e-6, math.sqrt(ux * ux + uy * uy))
        ux /= ul
        uy /= ul
        vx = ny * uz - nz * uy
        vy = nz * ux - nx * uz
        vz = nx * uy - ny * ux
        speed = (0.25 + 0.55 * h3) * (1 if h3 > 0.5 else -1)

        for k in range(ghost_n):
            a = (k / ghost_n) * 2 * PI
            ca, sa = math.cos(a), math.sin(a)
            px, py, z = pt((ux * ca + vx * sa) * ro, (uy * ca + vy * sa) * ro, (uz * ca + vz * sa) * ro)
            depth = (z / ro + 1) / 2
            dots.append([px, py, z, ghost_r * rs, 0.72, ghost_a * (0.4 + 0.6 * depth)])
        for m in range(particles):
            a = t * speed + (m / particles) * 2 * PI + h2 * 6
            ca, sa = math.cos(a), math.sin(a)
            px, py, z = pt((ux * ca + vx * sa) * ro, (uy * ca + vy * sa) * ro, (uz * ca + vz * sa) * ro)
            depth = (z / ro + 1) / 2
            dots.append([px, py, z, (part_r + part_rd * depth) * rs, 0.3 - 0.22 * depth, 1.0])
    return finalize_frame(dots, [], _o(o, "rMin", 0.3))


# ------------------------------------------------------------------ lattice modes

def _solve_cycle(time: float, count: int, slot_dur: float, rest: float):
    cyc = 2 * count * slot_dur + rest
    tc = time % cyc
    amount = [0.0] * count
    active = -1
    if tc < 2 * count * slot_dur:
        slot = int(_floor(tc / slot_dur))
        p = (tc - slot * slot_dur) / slot_dur
        cl = min(1.0, p / 0.7)
        ep = 1 - (1 - cl) ** 3
        if slot < count:
            for i in range(slot):
                amount[i] = 1.0
            amount[slot] = ep
            active = slot
        else:
            u = 2 * count - 1 - slot
            for i in range(u):
                amount[i] = 1.0
            amount[u] = 1 - ep
            active = u
    return amount, active


def _apply_moves(x: float, y: float, z: float, moves, amount, active):
    in_active = False
    for i, (axis, lo, hi, ang) in enumerate(moves):
        if amount[i] <= 0:
            continue
        coord = x if axis == 0 else (y if axis == 1 else z)
        if coord < lo or coord >= hi:
            continue
        if i == active:
            in_active = True
        a = ang * amount[i]
        ca = math.cos(a)
        sa = math.sin(a)
        if axis == 0:
            y2 = y * ca - z * sa
            z = y * sa + z * ca
            y = y2
        elif axis == 1:
            x2 = x * ca + z * sa
            z = -x * sa + z * ca
            x = x2
        else:
            x2 = x * ca - y * sa
            y = x * sa + y * ca
            x = x2
    return x, y, z, in_active


def _make_moves(count: int):
    moves = []
    for i in range(count):
        axis = min(2, int(_floor(hash_d(i, 2.3) * 3)))
        lo = -1.0 + 0.5 * min(3, int(_floor(hash_d(i, 5.9) * 4)))
        d = 1 if hash_d(i, 7.7) < 0.5 else -1
        moves.append((axis, lo, lo + 0.5, d * PI / 2))
    return moves


def frame_globe(size: float, t: float, o: Opts) -> Frame:
    spin = 0.5
    cx = cy = size / 2
    radius = (size / 2) * 0.82
    tilt = 0.4 + 0.06 * math.sin(t * 0.35)
    pt = make_proj(t * spin, tilt, cx, cy, radius)
    scan = t * (spin + (1.7 - spin) * _o(o, "scanMul", 1))
    rs = radius_scale(size, _o(o, "rsPow", 0.6))
    dim_base = _o(o, "dimBase", 1)
    r_base, r_depth, r_boost = _o(o, "rBase", 0.6), _o(o, "rDepth", 1.7), _o(o, "rBoost", 1)
    ink_far, ink_span = _o(o, "inkFar", 0.62), _o(o, "inkSpan", 0.54)

    dots: List[list] = []
    lat_rings = int(_o(o, "latRings", 17))
    lon_density = _o(o, "lonDensity", 44)
    for li in range(lat_rings + 1):
        lat = -PI / 2 + (li / lat_rings) * PI
        cos_lat = math.cos(lat)
        sin_lat = math.sin(lat)
        lon_count = max(1, js_round(abs(cos_lat) * lon_density))
        for lj in range(lon_count):
            lon = (lj / lon_count) * 2 * PI
            px, py, z = pt(cos_lat * math.cos(lon), sin_lat, cos_lat * math.sin(lon))
            depth = (z + 1) / 2
            d = angle_delta(lon + t * spin, scan)
            boost = math.exp(-(d * d) / 0.18) * max(0.0, z)
            dots.append([px, py, z, (r_base + r_depth * depth + r_boost * boost) * rs,
                         ink_far - ink_span * depth,
                         dim_base + (1 - dim_base) * min(1.0, boost)])
    return finalize_frame(dots, [], _o(o, "rMin", 0.3))


def frame_rubik(size: float, t: float, o: Opts) -> Frame:
    cx = cy = size / 2
    R = (size / 2) * 0.82
    pt = make_proj(t * 0.55, 0.35 + 0.1 * math.sin(t * 0.9), cx, cy, R)
    rs = radius_scale(size, _o(o, "rsPow", 0.6))
    move_count = int(_o(o, "moveCount", 14))
    moves = _make_moves(move_count)
    amount, active = _solve_cycle(t, move_count, 0.42, 1.2)
    r_base, r_depth, r_active = _o(o, "rBase", 0.6), _o(o, "rDepth", 1.7), _o(o, "rActive", 0.3)
    ink_far, ink_span = _o(o, "inkFar", 0.62), _o(o, "inkSpan", 0.54)

    dots: List[list] = []
    lat_rings = int(_o(o, "latRings", 15))
    lon_density = _o(o, "lonDensity", 40)
    for li in range(lat_rings + 1):
        lat = -PI / 2 + (li / lat_rings) * PI
        cos_lat = math.cos(lat)
        sin_lat = math.sin(lat)
        lon_count = max(1, js_round(abs(cos_lat) * lon_density))
        for lj in range(lon_count):
            lon = (lj / lon_count) * 2 * PI
            x, y, z, in_active = _apply_moves(cos_lat * math.cos(lon), sin_lat, cos_lat * math.sin(lon),
                                              moves, amount, active)
            px, py, zr = pt(x, y, z)
            depth = (zr + 1) / 2
            dots.append([px, py, zr, (r_base + r_depth * depth + (r_active if in_active else 0)) * rs,
                         ink_far - ink_span * depth - (0.14 if in_active else 0), 1.0])
    return finalize_frame(dots, [], _o(o, "rMin", 0.3))


def frame_wave(size: float, t: float, o: Opts) -> Frame:
    cx = cy = size / 2
    R = (size / 2) * 0.874
    pt = make_proj(t * 0.18, 0.38, cx, cy, 1)
    rs = radius_scale(size, _o(o, "rsPow", 0.6))
    r_base, r_depth = _o(o, "rBase", 0.6), _o(o, "rDepth", 1.7)

    dots: List[list] = []
    rings = int(_o(o, "rings", 15))
    lon_density = _o(o, "lonDensity", 40)
    for ri in range(rings + 1):
        lat = -PI / 2 + (ri / rings) * PI
        cos_lat = math.cos(lat)
        sin_lat = math.sin(lat)
        w = 0.62 * math.sin(t * 2.1 - ri * 0.52) + 0.38 * math.sin(t * 1.27 + ri * 0.83)
        rr = R * (0.88 + 0.105 * w)
        lon_count = max(1, js_round(abs(cos_lat) * lon_density))
        crest = max(0.0, w)
        for lj in range(lon_count):
            lon = (lj / lon_count) * 2 * PI
            px, py, z = pt(cos_lat * math.cos(lon) * rr, sin_lat * rr, cos_lat * math.sin(lon) * rr)
            depth = (z / R + 1) / 2
            dots.append([px, py, z, (r_base + r_depth * depth) * (1 + 0.4 * crest) * rs,
                         0.66 - 0.56 * depth - 0.1 * crest, 1.0])
    return finalize_frame(dots, [], _o(o, "rMin", 0.3))


# --------------------------------------------------------------------------- web

def frame_web(size: float, t: float, o: Opts) -> Frame:
    cx = cy = size / 2
    R = (size / 2) * 0.8 * _o(o, "spread", 1)
    pt = make_proj(t * 0.12, 0.32, cx, cy, R)
    rs = radius_scale(size, _o(o, "rsPow", 0.6))
    node_n = int(_o(o, "nodeN", 30))
    thr = _o(o, "thr", 0.72)
    node_r = _o(o, "nodeR", 1.4)
    node_rd = _o(o, "nodeRDepth", 1.8)
    line_w = _o(o, "lineW", 0.8)

    nodes = []
    for i in range(node_n):
        d = fib_dir(i, node_n)
        x = d[0] + 0.3 * (vnoise(i * 0.31 + 9, t * 0.24) - 0.5) * 2
        y = d[1] + 0.3 * (vnoise(i * 0.53 + 27, t * 0.21) - 0.5) * 2
        z = d[2] + 0.3 * (vnoise(i * 0.77 + 55, t * 0.27) - 0.5) * 2
        ln = math.sqrt(x * x + y * y + z * z)
        nodes.append((x / ln, y / ln, z / ln))

    lines: List[Line] = []
    dots: List[list] = []
    for i in range(node_n):
        for j in range(i + 1, node_n):
            dx = nodes[i][0] - nodes[j][0]
            dy = nodes[i][1] - nodes[j][1]
            dz = nodes[i][2] - nodes[j][2]
            dist = math.sqrt(dx * dx + dy * dy + dz * dz)
            if dist >= thr:
                continue
            x1, y1, z1 = pt(*nodes[i])
            x2, y2, z2 = pt(*nodes[j])
            depth = ((z1 + z2) / 2 + 1) / 2
            lines.append((x1, y1, x2, y2, 0.42, (1 - dist / thr) * (0.3 + 0.55 * depth),
                          max(0.6, line_w * rs)))

    for i in range(node_n):
        px, py, z = pt(*nodes[i])
        depth = (z + 1) / 2
        pulse = 1 + 0.25 * math.sin(t * 1.4 + i * 2.7)
        dots.append([px, py, z, (node_r + node_rd * depth) * pulse * rs, 0.55 - 0.45 * depth, 1.0])

    signals = int(_o(o, "signals", 5))
    for s in range(signals):
        seg = _floor(t * 0.55 + s * 7.31)
        a = int(_floor(hash_d(seg, s * 3.1 + 1.7) * node_n))
        b = int(_floor(hash_d(seg, s * 5.7 + 4.2) * node_n))
        if a == b:
            continue
        f = frac(t * 0.55 + s * 7.31)
        x = lerp(nodes[a][0], nodes[b][0], f)
        y = lerp(nodes[a][1], nodes[b][1], f)
        z = lerp(nodes[a][2], nodes[b][2], f)
        ln = max(1e-6, math.sqrt(x * x + y * y + z * z))
        px, py, zr = pt(x / ln, y / ln, z / ln)
        depth = (zr + 1) / 2
        dots.append([px, py, zr, (node_r * 1.5 + node_rd * depth) * rs, 0.05, 0.5 + 0.5 * depth])
    return finalize_frame(dots, lines, _o(o, "rMin", 0.3))


# -------------------------------------------------------------------------- braid

def frame_braid(size: float, t: float, o: Opts) -> Frame:
    cx = cy = size / 2
    R = (size / 2) * 0.76
    pt = make_proj(t * 0.4, 0.3, cx, cy, 1)
    rs = radius_scale(size, _o(o, "rsPow", 0.6))

    dots: List[list] = []
    ghost_n = int(_o(o, "ghostN", 150))
    for i in range(ghost_n):
        d = fib_dir(i, ghost_n)
        px, py, z = pt(d[0] * R, d[1] * R, d[2] * R)
        depth = (z / R + 1) / 2
        dots.append([px, py, z, 0.8 * rs, 0.78, 0.1 + 0.22 * depth])

    strand_n = int(_o(o, "strandN", 52))
    turns = _o(o, "turns", 3)
    r_base, r_depth = _o(o, "rBase", 1.2), _o(o, "rDepth", 1.8)
    for s in range(3):
        phase = (s / 3) * 2 * PI
        for i in range(strand_n):
            u = (frac(i / strand_n + t * 0.045) * 2 - 1) * 0.96
            surf = math.sqrt(max(0.0, 1 - u * u))
            end_fade = min(1.0, (1 - abs(u)) / 0.1)
            a = u * PI * turns + phase
            weave = 1 + 0.075 * math.sin(u * PI * turns * 2 + phase * 2 + t * 0.8)
            rr = surf * R * weave
            px, py, zr = pt(math.cos(a) * rr, u * R * weave, math.sin(a) * rr)
            depth = (zr / R + 1) / 2
            dots.append([px, py, zr, (r_base + r_depth * depth) * rs, 0.55 - 0.45 * depth,
                         end_fade * (0.45 + 0.55 * depth)])
    return finalize_frame(dots, [], _o(o, "rMin", 0.3))


# ------------------------------------------------------------------------- ribbon

def frame_ribbon(size: float, t: float, o: Opts) -> Frame:
    cx = cy = size / 2
    R = (size / 2) * 0.78
    spin = _o(o, "spin", 1)
    cam_tilt = 0.3
    pt = make_proj(t * 0.1 * spin, cam_tilt, cx, cy, 1)
    rs = radius_scale(size, _o(o, "rsPow", 0.6))
    face_on = bool(_o(o, "faceOn", 0))

    dots: List[list] = []
    ghost_n = int(_o(o, "ghostN", 150))
    for i in range(ghost_n):
        d = fib_dir(i, ghost_n)
        px, py, z = pt(d[0] * R, d[1] * R, d[2] * R)
        depth = (z / R + 1) / 2
        dots.append([px, py, z, 0.8 * rs, 0.78, 0.1 + 0.22 * depth])

    ya = t * 0.24 * spin
    ta = -cam_tilt if face_on else 0.55 + 0.3 * math.sin(t * 0.18) * spin
    ux = math.cos(ya)
    uy = 0.0
    uz = math.sin(ya)
    vx = -uz * math.sin(ta)
    vy = math.cos(ta)
    vz = ux * math.sin(ta)
    nx = uy * vz - uz * vy
    ny = uz * vx - ux * vz
    nz = ux * vy - uy * vx

    wob_mul = _o(o, "wobMul", 1)
    wob_amp = 0.23 * wob_mul
    base_r = R / (1 + 0.85 * wob_amp) if face_on else R

    base_lanes = _o(o, "lanes", 5)
    segs = int(_o(o, "segs", 88))
    lanes = max(1, js_round(base_lanes * _o(o, "bandMul", 1)))
    r_base, r_depth = _o(o, "rBase", 1.1), _o(o, "rDepth", 1.7)
    for w in range(lanes):
        lane_off = (w - (lanes - 1) / 2) * 0.075
        edge = abs(w - (lanes - 1) / 2) / max(1, (lanes - 1) / 2)
        for k in range(segs):
            a = (k / segs) * 2 * PI
            wob = (0.16 * math.sin(a * 3 - t * 1.7 + w * 0.22) + 0.07 * math.sin(a * 5 + t * 1.1)) * wob_mul
            radial = 1 + wob if face_on else 1
            off = lane_off if face_on else lane_off + wob
            ca, sa = math.cos(a), math.sin(a)
            x = ux * ca + vx * sa + nx * off
            y = uy * ca + vy * sa + ny * off
            z = uz * ca + vz * sa + nz * off
            ln = math.sqrt(x * x + y * y + z * z)
            rr = base_r * radial
            px, py, zr = pt((x / ln) * rr, (y / ln) * rr, (z / ln) * rr)
            depth = (zr / R + 1) / 2
            dots.append([px, py, zr, (r_base + r_depth * depth) * (1 - 0.25 * edge) * rs,
                         0.52 - 0.44 * depth + 0.18 * edge, 0.4 + 0.6 * depth])
    return finalize_frame(dots, [], _o(o, "rMin", 0.3))


# -------------------------------------------------------------------------- morph

def _smooth_e(x: float) -> float:
    return x * x * (3 - 2 * x)


def _poly_path(verts):
    n = len(verts)
    seg_len = []
    total = 0.0
    for i in range(n):
        a = verts[i]
        b = verts[(i + 1) % n]
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        seg_len.append(ln)
        total += ln

    def path(f: float):
        target = f * total
        i = 0
        while target > seg_len[i] and i < n - 1:
            target -= seg_len[i]
            i += 1
        a = verts[i]
        b = verts[(i + 1) % n]
        ff = min(1.0, target / seg_len[i]) if seg_len[i] else 0.0
        return (a[0] + (b[0] - a[0]) * ff, a[1] + (b[1] - a[1]) * ff)

    return path


def _circle(f: float):
    a = -PI / 2 + f * 2 * PI
    return (math.cos(a) * 0.24, math.sin(a) * 0.24)


_TRIANGLE = _poly_path([(0.0, -0.26), (0.24, 0.16), (-0.24, 0.16)])
_SQUARE = _poly_path([(0, -0.2), (0.2, -0.2), (0.2, 0.2), (-0.2, 0.2), (-0.2, -0.2)])
_CYCLE = [_circle, _TRIANGLE, _SQUARE]
_HOLD = 1.4
_MORPH = 0.9
_SEG = _HOLD + _MORPH


def frame_morph(size: float, t: float, o: Opts) -> Frame:
    K = len(_CYCLE)
    tc = t % (_SEG * K)
    shape = o.get("shape")
    held = int(_floor(shape)) if shape is not None and 0 <= shape < K else -1
    k = held if held >= 0 else int(_floor(tc / _SEG))
    local = (t % _SEG) if held >= 0 else tc - k * _SEG
    m = 0.0 if held >= 0 else (_smooth_e((local - _HOLD) / _MORPH) if local > _HOLD else 0.0)
    sprd = _o(o, "spread", 1)

    p_a = _CYCLE[k]
    p_b = p_a if held >= 0 else _CYCLE[(k + 1) % K]
    M = 160
    pts = []
    for i in range(M):
        f = i / M
        a = p_a(f)
        b = p_b(f)
        pts.append(((a[0] + (b[0] - a[0]) * m) * sprd, (a[1] + (b[1] - a[1]) * m) * sprd))
    seg_len = []
    total = 0.0
    for i in range(M):
        a = pts[i]
        b = pts[(i + 1) % M]
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        seg_len.append(ln)
        total += ln

    n = max(6, js_round(34 * _o(o, "iconD", 1)))
    re = _o(o, "rDot", 0.021) * 1.35 * sprd
    pulse = 1 + 0.02 * math.sin(local * 3.1)

    dots: List[list] = []
    c2 = size / 2
    seg = 0
    acc = 0.0
    for k2 in range(n):
        target = (k2 / n) * total
        while acc + seg_len[seg] < target and seg < M - 1:
            acc += seg_len[seg]
            seg += 1
        a = pts[seg]
        b = pts[(seg + 1) % M]
        f = min(1.0, (target - acc) / seg_len[seg]) if seg_len[seg] else 0.0
        x = (a[0] + (b[0] - a[0]) * f) * pulse
        y = (a[1] + (b[1] - a[1]) * f) * pulse
        dots.append([c2 + x * size, c2 + y * size, 0.0, max(0.35, re * size), 0.1, 1.0])
    return finalize_frame(dots, [], _o(o, "rMin", 0.25))


# ------------------------------------------------------------------------ presets

STATES = ("working", "searching", "solving", "listening", "connecting",
          "weaving", "composing", "breathing", "shaping")

STATE_TO_MODE = {
    "working": "orbits", "searching": "globe", "solving": "rubik", "listening": "wave",
    "connecting": "web", "weaving": "braid", "composing": "ribbon", "breathing": "ring",
    "shaping": "morph",
}

MODE_FRAMES: Dict[str, Callable[[float, float, Opts], Frame]] = {
    "orbits": frame_orbits, "globe": frame_globe, "rubik": frame_rubik, "wave": frame_wave,
    "web": frame_web, "braid": frame_braid, "ribbon": frame_ribbon, "ring": frame_ribbon,
    "morph": frame_morph,
}

_COUNT_PAIRS = (("latRings", "lonDensity"), ("rings", "lonDensity"), ("lanes", "segs"))
_COUNT_KEYS = ("orbitN", "ghostN", "nodeN", "strandN", "signals")
_RADIUS_KEYS = ("rBase", "rDepth", "rActive", "rDot", "ghostR", "partR", "partRDepth", "nodeR", "nodeRDepth")

BASE_PROFILES: Dict[str, Opts] = {
    "globe": dict(latRings=17, lonDensity=44, rBase=0.6, rDepth=1.7, rBoost=1.0, inkFar=0.62,
                  inkSpan=0.54, rsPow=0.6, rMin=0.3),
    "orbits": dict(orbitN=12, ghostN=40, ghostR=0.9, ghostA=0.5, particles=3, partR=1.2,
                   partRDepth=1.6, rsPow=0.6, rMin=0.3),
    "rubik": dict(latRings=15, lonDensity=40, moveCount=14, rBase=0.6, rDepth=1.7, rActive=0.3,
                  inkFar=0.62, inkSpan=0.54, rsPow=0.6, rMin=0.3),
    "wave": dict(rings=15, lonDensity=40, rBase=0.6, rDepth=1.7, rsPow=0.6, rMin=0.3),
    "web": dict(nodeN=30, thr=0.72, signals=5, nodeR=1.4, nodeRDepth=1.8, lineW=0.8, rsPow=0.6, rMin=0.3),
    "braid": dict(strandN=52, turns=3.0, ghostN=150, rBase=1.2, rDepth=1.8, rsPow=0.6, rMin=0.3),
    "ribbon": dict(lanes=5, segs=88, ghostN=150, rBase=1.1, rDepth=1.7, rsPow=0.6, rMin=0.3),
    "ring": dict(lanes=5, segs=88, ghostN=0, faceOn=1, rBase=1.1, rDepth=1.7, rsPow=0.6, rMin=0.3),
    "morph": dict(rDot=0.021, iconD=1, rMin=0.25),
}

# (speed, count, size, extra) для размеров 64 / 32 / 20
PRESETS: Dict[str, Dict[int, Tuple[float, float, float, Opts]]] = {
    "orbits": {64: (1.885, 1, 1, {}), 32: (2.9072, 0.4251, 1.6849, {}), 20: (3.9, 0.238, 2.4, {})},
    "globe": {
        64: (2.015, 0.42, 1.15, dict(scanMul=4.08, dimBase=0.45)),
        32: (2.3803, 0.1839, 1.4769, dict(scanMul=4.2301, dimBase=0.45)),
        20: (2.665, 0.105, 1.75, dict(scanMul=4.335, dimBase=0.45)),
    },
    "rubik": {64: (1.82, 0.35, 1.05, {}), 32: (1.8964, 0.1537, 1.4951, {}), 20: (1.95, 0.088, 1.9, {})},
    "wave": {64: (4.388, 0.341, 1, {}), 32: (4.1512, 0.169, 1.3232, {}), 20: (3.998, 0.105, 1.6, {})},
    "web": {64: (3.315, 1.35, 0.95, {}), 32: (5.0104, 0.4942, 1.2571, {}), 20: (6.63, 0.25, 1.52, {})},
    "braid": {64: (1.625, 0.5, 1, {}), 32: (2.2234, 0.2056, 1.2011, {}), 20: (2.75, 0.1125, 1.36, {})},
    "ribbon": {
        64: (2.34, 0.25, 0.85, dict(spin=0, bandMul=3.9, wobMul=1)),
        32: (2.7776, 0.0969, 0.9766, dict(spin=0, bandMul=4.49, wobMul=1)),
        20: (3.12, 0.051, 1.073, dict(spin=0, bandMul=4.94, wobMul=1)),
    },
    "ring": {
        64: (3.24, 0.25, 0.956, dict(spin=0, bandMul=3.627, wobMul=0.368)),
        32: (3.5517, 0.0678, 1.31, dict(spin=0, bandMul=3.8265, wobMul=0.4751)),
        20: (3.78, 0.028, 1.622, dict(spin=0, bandMul=3.968, wobMul=0.565)),
    },
    "morph": {
        64: (2.405, 0.702, 0.395, dict(spread=1.45)),
        32: (2.2057, 0.5937, 0.6916, dict(spread=1.45)),
        20: (2.08, 0.53, 1.011, dict(spread=1.45)),
    },
}


def scale_counts(opts: Opts, scale: float) -> Opts:
    out = dict(opts)
    done = set()
    rt = math.sqrt(scale)
    for a, b in _COUNT_PAIRS:
        va, vb = out.get(a), out.get(b)
        if va is not None and vb is not None and a not in done and b not in done:
            out[a] = max(2, js_round(va * rt))
            out[b] = max(2, js_round(vb * rt))
            done.add(a)
            done.add(b)
    for k in _COUNT_KEYS:
        v = out.get(k)
        if v is not None and v != 0 and k not in done:
            out[k] = max(1, js_round(v * scale))
    v = out.get("iconD")
    if v is not None:
        out["iconD"] = max(0.02, v * scale)
    return out


def scale_radii(opts: Opts, scale: float) -> Opts:
    out = dict(opts)
    for k in _RADIUS_KEYS:
        v = out.get(k)
        if v is not None:
            out[k] = v * scale
    out["rSizeMul"] = out.get("rSizeMul", 1) * scale
    return out


_cache: Dict[Tuple[str, int], Tuple[str, float, Opts]] = {}


def resolve_preset(state: str, size: int) -> Tuple[str, float, Opts]:
    """(state, 64|32|20) -> (mode, speed, opts)."""
    key = (state, size)
    hit = _cache.get(key)
    if hit:
        return hit
    mode = STATE_TO_MODE[state]
    speed, count, sz, extra = PRESETS[mode][size]
    opts = dict(BASE_PROFILES[mode])
    if count != 1:
        opts = scale_counts(opts, count)
    if sz != 1:
        opts = scale_radii(opts, sz)
    opts.update(extra)
    res = (mode, speed, opts)
    _cache[key] = res
    return res


def nearest_preset_size(px: float) -> int:
    """Ближайший настроенный размер (64/32/20) для произвольного размера в пикселях."""
    if px >= 48:
        return 64
    if px >= 26:
        return 32
    return 20


def make_frame(state: str, size: float, t: float, preset_size: Optional[int] = None,
               extra: Optional[Opts] = None) -> Frame:
    """Удобная обёртка: кадр состояния в момент t (в «пресетных» секундах, т.е. уже *speed)."""
    mode, _speed, opts = resolve_preset(state, preset_size or nearest_preset_size(size))
    if extra:
        opts = {**opts, **extra}
    return MODE_FRAMES[mode](size, t, opts)
