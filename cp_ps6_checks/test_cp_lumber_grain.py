"""CP 8.7 (CQ-authorised): rough-framing lumber UVs run u along each face's longest edge, so
the CC0 wood grain (along u) follows the member on studs, plates, headers and sloped rafters.
Other materials keep the world-planar axes."""
import math

import numpy as np
import pytest

import scene3d
import viewer3d as v3


def _box(c, half, rot_y=0.0, rot_z=0.0):
    """8 corners of an oriented box (model space, z up) -> 6 quads (outward winding)."""
    hx, hy, hz = half
    cy, sy, cz, sz = math.cos(rot_y), math.sin(rot_y), math.cos(rot_z), math.sin(rot_z)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    R = Rz @ Ry
    P = lambda x, y, z: tuple(np.asarray(c) + R @ np.array([x * hx, y * hy, z * hz]))
    quads = [
        [P(-1, -1, -1), P(-1, 1, -1), P(1, 1, -1), P(1, -1, -1)],
        [P(-1, -1, 1), P(1, -1, 1), P(1, 1, 1), P(-1, 1, 1)],
        [P(-1, -1, -1), P(1, -1, -1), P(1, -1, 1), P(-1, -1, 1)],
        [P(-1, 1, -1), P(-1, 1, 1), P(1, 1, 1), P(1, 1, -1)],
        [P(-1, -1, -1), P(-1, -1, 1), P(-1, 1, 1), P(-1, 1, -1)],
        [P(1, -1, -1), P(1, 1, -1), P(1, 1, 1), P(1, -1, 1)],
    ]
    return R, quads


def _emit_box(mat, c, half, **rot):
    R, quads = _box(c, half, **rot)
    b = scene3d._Bucket()
    for q in quads:
        n = scene3d._normal(q)
        assert n is not None
        scene3d._emit(b, q, n, (48.0, 48.0), mat)
    long_axis = R[:, int(np.argmax(half))]                   # member length direction (model)
    return np.asarray(b.rows, 'f8'), long_axis


def _quick(v):                                               # model -> Quick: the one shared map
    import quick_frame
    return np.array(quick_frame.to_quick(v))


MEMBERS = {
    'stud 2x4 x 92': ('stud', (100.0, 50.0, 46.0), (0.75, 1.75, 46.0), {}),
    'plate 2x4 x 16ft': ('plate', (0.0, 0.0, 0.75), (96.0, 1.75, 0.75), {}),
    'header 2x10 on y': ('header', (0.0, 0.0, 80.0), (0.75, 30.0, 4.625), {}),
    'rafter 6/12 at 30 deg plan': ('roof_frame', (0.0, 0.0, 120.0), (70.0, 0.75, 2.75), {'rot_y': -0.4636, 'rot_z': 0.5236}),
    'girt on a pole barn': ('girt', (10.0, 0.0, 60.0), (120.0, 0.75, 1.75), {'rot_z': 1.2}),
}


@pytest.mark.parametrize('name', sorted(MEMBERS))
def test_lumber_grain_runs_along_the_member(name):
    mat, c, half, rot = MEMBERS[name]
    assert mat in v3._FRAMING
    rows, axis = _emit_box(mat, c, half, **rot)
    q = _quick(axis)
    long_faces = 0
    for r in rows[::1]:
        t = r[8:11]
        assert abs(np.linalg.norm(t) - 1.0) < 1e-6
        assert abs(np.dot(t, r[3:6])) < 1e-6                 # tangent in the face plane
    # the 4 long faces (front side rows only: 4 corners each, then 4 back rows) carry the grain
    for f in range(6):
        front = rows[f * 8:f * 8 + 4]
        n = front[0, 3:6]
        if abs(np.dot(n, q)) > 0.5:                          # end grain face: any in-plane axis
            continue
        long_faces += 1
        assert abs(np.dot(front[0, 8:11], q)) > 0.999, (name, f, front[0, 8:11], q)
        # u grows along the member (grain), v spans only the member's face width
        p = front[:, :3]
        du = np.ptp(front[:, 6]) * 48.0
        assert du == pytest.approx(np.ptp(p @ q), abs=1e-3)
    assert long_faces == 4


def test_tangent_frame_is_consistent_for_normal_maps():
    rows, _ = _emit_box('stud', (0.0, 0.0, 46.0), (0.75, 1.75, 46.0))
    for f in range(6):
        fr = rows[f * 8]
        n, t, b = fr[3:6], fr[8:11], fr[11:14]
        assert abs(np.dot(t, b)) < 1e-6 and abs(np.dot(b, n)) < 1e-6
        assert np.dot(np.cross(n, t), b) > 0.999                # right-handed (b = n x t)


def test_non_framing_keeps_world_planar_axes():
    q = [(0, 0, 0), (96, 0, 0), (96, 0, 12), (0, 0, 12)]       # a short, wide wall strip
    n = scene3d._normal(q)
    a = scene3d._Bucket()
    scene3d._emit(a, q, n, (48.0, 48.0), 'wall_ext')
    al, up = scene3d._axes(n, 'wall_ext')
    # the tangent lies on the u axis; since the bump fix it points -u (the reflected plan -> world
    # map keeps the binormal along +v and flips the tangent to stay right-handed)
    assert np.allclose(np.asarray(a.rows)[0, 8:11], -_quick(al))
    tall = [(0, 0, 0), (12, 0, 0), (12, 0, 96), (0, 0, 96)]    # tall and narrow: walls still u = horizontal
    b = scene3d._Bucket()
    scene3d._emit(b, tall, scene3d._normal(tall), (48.0, 48.0), 'wall_ext')
    assert abs(np.asarray(b.rows)[0, 9]) < 1e-9                 # quick y (up) component of u is 0
