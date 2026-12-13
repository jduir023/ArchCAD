"""Fixed demo scene for compile/goldens/perf checks (CP).  Not used by the app.

A 24x16 ft box house (lap siding, brick wainscot, shingle gable roof, glass window,
OSB + lumber + metal bits) on a lawn with a concrete drive and a soil bed,
plus a grass ScatterSpec (120x120 ft lawn) and a 280x280 ft grass-card area.  Built in plan space (inches, Z up) and emitted
in the Quick Y-up frame like scene3d.MeshSpec.verts (STRIDE_F = 14: pos, nrm, uv in repeats of
the MaterialSpec tile, tangent, binormal).  The grass ScatterSpec stays in plan coordinates.
Real scenes come from scene3d.build_scene(); this one is a fixed golden/perf fixture.
"""
from __future__ import annotations

import numpy as np

from .grass_scatter import LocalScatterSpec

FT = 12.0


def quad(p0, p1, p3, tile=(48.0, 48.0)):
    """Rectangle from corner p0 along edge u=(p1-p0) and v=(p3-p0). Returns verts (4,14), idx (6,)."""
    p0, p1, p3 = (np.asarray(x, 'f8') for x in (p0, p1, p3))
    u, v = p1 - p0, p3 - p0
    n = np.cross(u, v)
    n /= np.linalg.norm(n)
    lu, lv = np.linalg.norm(u), np.linalg.norm(v)
    t, b = u / lu, v / lv
    pts = [p0, p1, p1 + v, p3]
    uvs = [(0, 0), (lu / tile[0], 0), (lu / tile[0], lv / tile[1]), (0, lv / tile[1])]
    verts = np.array([[*p, *n, *uv, *t, *b] for p, uv in zip(pts, uvs)], 'f4')
    return verts, np.array([0, 1, 2, 0, 2, 3], 'u4')


def tri(p0, p1, p2, tile=(48.0, 48.0)):
    p0, p1, p2 = (np.asarray(x, 'f8') for x in (p0, p1, p2))
    u = p1 - p0
    n = np.cross(u, p2 - p0)
    n /= np.linalg.norm(n)
    t = u / np.linalg.norm(u)
    b = np.cross(n, t)
    uv = lambda p: (np.dot(p - p0, t) / tile[0], np.dot(p - p0, b) / tile[1])
    verts = np.array([[*p, *n, *uv(p), *t, *b] for p in (p0, p1, p2)], 'f4')
    return verts, np.array([0, 1, 2], 'u4')


def box(lo, hi, tile=(48.0, 48.0), skip=()):
    x0, y0, z0 = lo
    x1, y1, z1 = hi
    faces = {
        '-y': ((x0, y0, z0), (x1, y0, z0), (x0, y0, z1)), '+y': ((x1, y1, z0), (x0, y1, z0), (x1, y1, z1)),
        '-x': ((x0, y1, z0), (x0, y0, z0), (x0, y1, z1)), '+x': ((x1, y0, z0), (x1, y1, z0), (x1, y0, z1)),
        '+z': ((x0, y0, z1), (x1, y0, z1), (x0, y1, z1)), '-z': ((x0, y1, z0), (x1, y1, z0), (x0, y0, z0)),
    }
    return [quad(*f, tile=tile) for k, f in faces.items() if k not in skip]


def merge(parts):
    vs, ids, off = [], [], 0
    for v, i in parts:
        vs.append(v)
        ids.append(i + off)
        off += len(v)
    return np.concatenate(vs), np.concatenate(ids)


def to_quick_verts(v):
    """Plan (x, y, z) Z-up -> Quick frame (x, z, -y) for position, normal, tangent, binormal."""
    v = v.copy()
    for a in (0, 3, 8, 11):
        x, y, z = v[:, a].copy(), v[:, a + 1].copy(), v[:, a + 2].copy()
        v[:, a], v[:, a + 1], v[:, a + 2] = x, z, __import__('quick_frame').QZ * y
    return v


def build():
    """-> dict material_key -> (verts, idx, MaterialSpec-like dict), grass spec, bounds."""
    W, D, H = 24 * FT, 16 * FT, 9 * FT
    x0, y0 = -W / 2, -D / 2
    m = {}
    m['grass'] = ({'key': 'grass', 'base': '#5a6b44', 'roughness': 0.92, 'tile': (96.0, 96.0)},
                  [quad((-150 * FT, -150 * FT, 0), (150 * FT, -150 * FT, 0), (-150 * FT, 150 * FT, 0), (96.0, 96.0))])
    m['concrete:#b9b4aa'] = ({'key': 'concrete:#b9b4aa', 'base': '#b9b4aa', 'roughness': 0.93, 'tile': (48.0, 48.0)},
                             [quad((W / 2 + 2, -6 * FT, 0.3), (W / 2 + 14 * FT, -6 * FT, 0.3), (W / 2 + 2, 6 * FT, 0.3)),
                              *box((x0 - 2, y0 - 2, 0), (x0 + W + 2, y0 + D + 2, 8), skip=('-z', '+z'))])
    m['soil'] = ({'key': 'soil', 'base': '#ffffff', 'roughness': 0.95, 'tile': (60.0, 60.0)},
                 [quad((x0, y0 - 30, 0.2), (x0 + 10 * FT, y0 - 30, 0.2), (x0, y0 - 2, 0.2))])
    walls = []
    win = (x0 + 4 * FT, x0 + 9 * FT, 36.0, 84.0)          # front wall window x range, z range
    for (a, b, c) in (((x0, y0, 8), (x0 + W, y0, 8), (x0, y0, H)), ((x0 + W, y0 + D, 8), (x0, y0 + D, 8), (x0 + W, y0 + D, H)),
                      ((x0, y0 + D, 8), (x0, y0, 8), (x0, y0 + D, H)), ((x0 + W, y0, 8), (x0 + W, y0 + D, 8), (x0 + W, y0, H))):
        if a[1] == y0 and b[1] == y0:   # front wall with a window opening
            walls += [quad((x0, y0, 36), (win[0], y0, 36), (x0, y0, H)), quad((win[1], y0, 36), (x0 + W, y0, 36), (win[1], y0, H)),
                      quad((win[0], y0, win[3]), (win[1], y0, win[3]), (win[0], y0, H))]
        else:
            walls.append(quad(a, b, c))
    m['siding:lap'] = ({'key': 'siding:lap', 'base': '#d9d4c6', 'albedo': 'lap:6:bottom', 'roughness': 0.6, 'tile': (48.0, 48.0)}, walls)
    m['siding:brick'] = ({'key': 'siding:brick', 'base': '#ffffff', 'albedo': 'brick', 'roughness': 0.9, 'tile': (32.0, 32.0)},
                         [quad((x0, y0 - 0.1, 8), (x0 + W, y0 - 0.1, 8), (x0, y0 - 0.1, 36))])
    # gable roof along X, 6/12 pitch, 12" overhang
    ov, rise = 12.0, (D / 2 + 12.0) * 0.5
    ridge = (y0 + D / 2, H + rise)
    m['shingle:#4a4a4f'] = ({'key': 'shingle:#4a4a4f', 'base': '#4a4a4f', 'roughness': 0.82, 'tile': (48.0, 48.0)},
                            [quad((x0 - ov, y0 - ov, H), (x0 + W + ov, y0 - ov, H), (x0 - ov, ridge[0], ridge[1])),
                             quad((x0 + W + ov, y0 + D + ov, H), (x0 - ov, y0 + D + ov, H), (x0 + W + ov, ridge[0], ridge[1]))])
    m['paint:#e8e4da'] = ({'key': 'paint:#e8e4da', 'base': '#e8e4da', 'roughness': 0.62, 'tile': (48.0, 48.0)},
                          [tri((x0, y0, H), (x0, ridge[0], ridge[1]), (x0, y0 + D, H)),
                           tri((x0 + W, y0 + D, H), (x0 + W, ridge[0], ridge[1]), (x0 + W, y0, H))])
    m['osb'] = ({'key': 'osb', 'base': '#d8b56a', 'roughness': 0.85, 'tile': (48.0, 48.0)},
                [quad((x0 - 6 * FT, y0 - 8 * FT, 1), (x0 - 2 * FT, y0 - 8 * FT, 1), (x0 - 6 * FT, y0 - 8 * FT, 97))])
    m['lumber:#c9a46c'] = ({'key': 'lumber:#c9a46c', 'base': '#c9a46c', 'roughness': 0.8, 'tile': (48.0, 12.0)},
                           box((x0 - 6 * FT, y0 - 8 * FT - 3.5, 0), (x0 - 6 * FT + 1.5, y0 - 8 * FT, 96)) +
                           box((x0 - 2 * FT - 1.5, y0 - 8 * FT - 3.5, 0), (x0 - 2 * FT, y0 - 8 * FT, 96)))
    m['metalroof:#7d8a94'] = ({'key': 'metalroof:#7d8a94', 'base': '#7d8a94', 'roughness': 0.4, 'metalness': 0.15, 'tile': (48.0, 48.0)},
                              box((x0 + W + 4 * FT, y0 + D - 4 * FT, 0), (x0 + W + 10 * FT, y0 + D + 2 * FT, 72)))
    m['hardware:#b8bcc2'] = ({'key': 'hardware:#b8bcc2', 'base': '#b8bcc2', 'roughness': 0.25, 'metalness': 1.0, 'tile': (24.0, 24.0)},
                             box((win[0] - 2, y0 - 2.5, 34), (win[1] + 2, y0 - 0.5, 36)))
    glass = ({'key': 'glass', 'base': '#2e4a56', 'roughness': 0.03, 'opacity': 0.55, 'tile': (48.0, 48.0)},
             [quad((win[0], y0 + 1.5, win[2]), (win[1], y0 + 1.5, win[2]), (win[0], y0 + 1.5, win[3]))])
    # window jambs/sill so the opening reads
    m['trimpaint:#f4f1ea'] = ({'key': 'trimpaint:#f4f1ea', 'base': '#f4f1ea', 'roughness': 0.55, 'tile': (48.0, 48.0)},
                              box((win[0] - 3, y0 - 1, win[2] - 1.5), (win[1] + 3, y0 + 4, win[2])) +
                              box((win[0] - 3, y0 - 1, win[3]), (win[1] + 3, y0 + 4, win[3] + 3)) +
                              box((win[0] - 3, y0 - 1, win[2]), (win[0], y0 + 4, win[3])) +
                              box((win[1], y0 - 1, win[2]), (win[1] + 3, y0 + 4, win[3])))
    grass = LocalScatterSpec(ground_poly=[(-60 * FT, -60 * FT), (60 * FT, -60 * FT), (60 * FT, 60 * FT), (-60 * FT, 60 * FT)],
                             exclude_polys=[[(x0 - 3, y0 - 3), (x0 + W + 3, y0 - 3), (x0 + W + 3, y0 + D + 3), (x0 - 3, y0 + D + 3)],
                                            [(W / 2, -6 * FT - 2), (W / 2 + 14 * FT + 2, -6 * FT - 2), (W / 2 + 14 * FT + 2, 6 * FT + 2), (W / 2, 6 * FT + 2)],
                                            [(x0 - 2, y0 - 32), (x0 + 10 * FT + 2, y0 - 32), (x0 + 10 * FT + 2, y0 - 2), (x0 - 2, y0 - 2)],
                                            [(W / 2 + 4 * FT - 2, D / 2 - 4 * FT - 2), (W / 2 + 10 * FT + 2, D / 2 - 4 * FT - 2),
                                             (W / 2 + 10 * FT + 2, D / 2 + 2 * FT + 2), (W / 2 + 4 * FT - 2, D / 2 + 2 * FT + 2)]],
                             z=0.0, density_per_ft2=30.0, seed=7,
                             params={'card_poly': [(-140 * FT, -140 * FT), (140 * FT, -140 * FT), (140 * FT, 140 * FT),
                                                   (-140 * FT, 140 * FT)]})
    def q(v, i):
        return to_quick_verts(v), i
    return {
        'opaque': {k: (spec, *q(*merge(parts))) for k, (spec, parts) in m.items()},
        'glass': {'glass': (glass[0], *q(*merge(glass[1])))},
        'grass': grass,
        # Quick frame: (x, z, -y)
        'probe_box': ((x0 - 30 * FT, 0.0, -(y0 + D + 30 * FT)), (x0 + W + 30 * FT, 40 * FT, -(y0 - 30 * FT))),
        'center': (0.0, 60.0, 0.0), 'radius': 50 * FT,
    }
