"""cq-walk9 (owner pt942u items 2/4): the 3D is the 2D plan, not its mirror.

Plan Y runs down the sheet, so the world frame takes plan Y as +Z (quick_frame).
"""
import math

import numpy as np

import quick_frame as qf
import scene3d
import edit3d


class _View:
    def __init__(self, **cam):
        base = {'az': math.pi, 'el': 0.35, 'center': (168.0, 60.0, 40.0), 'dist': 1500.0,
                'scale': 1.0, 'panx': 0.0, 'pany': 0.0}
        base.update(cam)
        self._cam = base

    def _wh(self):
        return 800, 600

    def width(self):
        return 800

    def height(self):
        return 600


def test_plan_to_world_is_a_reflection():
    m = np.array([qf.to_quick(v) for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]).T
    # Plan (x right, y down the sheet, z up) is left-handed: the true map flips handedness.
    assert round(float(np.linalg.det(m))) == -1
    for p in ((3.0, -7.0, 2.0), (120.0, 48.0, 96.0)):
        assert np.allclose(qf.from_quick(qf.to_quick(p)), p)
    assert scene3d.to_quick((1, 2, 3)) == qf.to_quick((1, 2, 3))
    assert edit3d.from_quick((1, 2, 3)) == qf.from_quick((1, 2, 3))


def test_east_bump_is_on_the_right_seen_from_the_south():
    v = _View()                                   # az = pi: eye down the sheet (south)
    cp = scene3d.camera_params(v._cam, 800, 600)
    assert qf.from_quick(cp['eye'])[1] > 60.0     # the eye is south of the plan centre
    east = edit3d.screen_point(v, 330.0, 30.0, 40.0)
    west = edit3d.screen_point(v, 10.0, 30.0, 40.0)
    assert east[0] > west[0] + 50


def test_seen_from_the_north_east_is_on_the_left():
    v = _View(az=0.0)
    east = edit3d.screen_point(v, 330.0, 30.0, 40.0)
    west = edit3d.screen_point(v, 10.0, 30.0, 40.0)
    assert east[0] < west[0] - 50


def test_pick_ray_round_trips_the_plan_point():
    v = _View(az=2.4, el=0.6)
    for p in ((300.0, 100.0), (-40.0, 250.0)):
        sx, sy = edit3d.screen_point(v, p[0], p[1], 0.0)
        got = edit3d.plan_point_on_z(v, sx, sy, 0.0)
        assert got is not None and abs(got[0] - p[0]) < 0.5 and abs(got[1] - p[1]) < 0.5


def test_pan_moves_content_with_the_mouse():
    a = edit3d.screen_point(_View(), 168.0, 60.0, 40.0)
    b = edit3d.screen_point(_View(panx=50.0, pany=30.0), 168.0, 60.0, 40.0)
    assert abs((b[0] - a[0]) - 50.0) < 1.0 and abs((b[1] - a[1]) - 30.0) < 1.0


def test_emitted_front_faces_wind_counter_clockwise_in_the_world():
    bucket = scene3d._Bucket()
    vs = [(0.0, 0.0, 0.0), (120.0, 0.0, 0.0), (120.0, 0.0, 96.0), (0.0, 0.0, 96.0)]
    n = (0.0, -1.0, 0.0)                          # faces up the sheet (north)
    scene3d._emit(bucket, vs, n, (48.0, 48.0), 'wall_ext')
    rows, idx = bucket.rows, bucket.idx
    for k in range(0, len(idx), 3):
        a, b, c = (np.array(rows[i][:3]) for i in idx[k:k + 3])
        geo = np.cross(b - a, c - a)
        assert float(geo @ np.array(rows[idx[k]][3:6])) > 0.0


def test_lopsided_plan_east_bump_world_side():
    import viewer3d as v3
    items = [{'type': 'room', 'id': 'a', 'x': 0, 'y': 0, 'w': 240, 'h': 120, 'label': 'Living'},
             {'type': 'room', 'id': 'b', 'x': 240, 'y': 0, 'w': 96, 'h': 60, 'label': 'Bump'}]
    faces = v3.build_model(items, include_roof=False)
    sc = scene3d.build_scene(faces)
    pts = np.array([qf.from_quick(r[:3]) for m in sc.meshes if getattr(m, 'verts', None) is not None
                    for r in np.asarray(m.verts).reshape(-1, 14)[:, :3]
                    if True]) if False else None
    # The bump's walls sit east (x > 240) and north (plan y < 60): world z = plan y.
    bump = [f for f in faces if f.get('m') == 'wall_ext'
            and min(p[0] for p in f['v']) > 245]
    assert bump
    for f in bump:
        for p in f['v']:
            q = qf.to_quick(p)
            assert q[0] > 240 and q[2] <= 61.0 + 8.0
