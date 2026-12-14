"""Bump frame: the tangent is the normal map's u axis and the binormal its v axis, so on every
face T must point along +u (dU/dpos) and B along +v (dV/dpos), with N outward.  The cq-walk10
plan -> world mirror makes (n, t, b) left-handed; that is carried by the sign of the stored
binormal and rebuilt by the shader (material.glsl sample_surface), like glTF's tangent.w, so
the UVs are never mirrored.  Flipping either vector (walk10: B, 61b5672: T) inverts the bump
on one channel."""
import numpy as np
import pytest

import scene3d
from denngl_passes import framing_mat as FM


def _shader_frame(n, t, b):
    """numpy twin of material.glsl sample_surface: the Tn / Bn the normal map is read in."""
    n = n / np.linalg.norm(n)
    tn = t - n * float(n @ t)
    tn = tn / np.linalg.norm(tn)
    c = np.cross(n, tn)
    bn = c * (-1.0 if float(c @ b) < 0.0 else 1.0)
    return tn, bn


def _grad(P, V):
    M = P[1:] - P[0]
    g = np.linalg.lstsq(M, V[1:] - V[0], rcond=None)[0]
    return g / (np.linalg.norm(g) or 1.0)


WALLS = {
    'south': ([(0, 0, 0), (240, 0, 0), (240, 0, 96), (0, 0, 96)], (0, -1, 0)),
    'north': ([(240, 180, 0), (0, 180, 0), (0, 180, 96), (240, 180, 96)], (0, 1, 0)),
    'east': ([(240, 0, 0), (240, 180, 0), (240, 180, 96), (240, 0, 96)], (1, 0, 0)),
    'west': ([(0, 180, 0), (0, 0, 0), (0, 0, 96), (0, 180, 96)], (-1, 0, 0)),
    'roof slope': ([(0, 0, 96), (240, 0, 96), (240, 90, 141), (0, 90, 141)], (0, -0.447, 0.894)),
    'floor': ([(0, 0, 0), (240, 0, 0), (240, 180, 0), (0, 180, 0)], (0, 0, 1)),
}


@pytest.mark.parametrize('name', sorted(WALLS))
@pytest.mark.parametrize('mat', ['wall_ext', 'gable', 'joist', 'roof'])
def test_scene3d_tangent_along_plus_u_binormal_along_plus_v(name, mat):
    vs, n = WALLS[name]
    b = scene3d._Bucket()
    scene3d._emit(b, vs, n, (48.0, 48.0), mat)
    R = np.asarray(b.rows, float)
    for side, rows in (('front', R[:len(vs)]), ('back', R[len(vs):2 * len(vs)])):
        gu = _grad(rows[:, :3], rows[:, 6])
        gv = _grad(rows[:, :3], rows[:, 7])
        nn, t, bn = rows[0, 3:6], rows[0, 8:11], rows[0, 11:14]
        t = t / (np.linalg.norm(t) or 1.0)
        bn = bn / (np.linalg.norm(bn) or 1.0)
        assert float(gu @ t) > 0.999, (name, mat, side, gu, t)
        assert float(gv @ bn) > 0.999, (name, mat, side, gv, bn)
        tn, bs = _shader_frame(nn, t, bn)           # what the shader reads the normal map in
        assert float(gu @ tn) > 0.999 and float(gv @ bs) > 0.999, (name, mat, side)


class _B:
    def __init__(self):
        self.rows, self.idx, self.faces = [], [], 0


MEMBERS = {
    'joist along x': ((0, 0, 48), (192, 0, 48)),
    'joist along y': ((0, 0, 48), (0, 192, 48)),
    'post': ((10, 10, 0), (10, 10, 96)),
    'rafter': ((0, 0, 96), (0, 120, 156)),
}


@pytest.mark.parametrize('name', sorted(MEMBERS))
def test_framing_mat_tangent_along_plus_u_binormal_along_plus_v(name):
    p0, p1 = MEMBERS[name]
    b = _B()
    FM.emit_member(b, p0, p1, 1.5, 5.5, member_id=name)
    R = np.asarray(b.rows, float)
    checked = 0
    for f in range(6):
        q = R[4 * f:4 * f + 4]
        gu = _grad(q[:, :3], q[:, 6])
        gv = _grad(q[:, :3], q[:, 7])
        nn, t, bn = q[0, 3:6], q[0, 8:11], q[0, 11:14]
        t = t / (np.linalg.norm(t) or 1.0)
        bn = bn / (np.linalg.norm(bn) or 1.0)
        if abs(float(np.dot(nn, t))) < 0.5:          # side faces: tangent across the normal
            assert float(gu @ t) > 0.999, (name, f, gu, t)
            assert float(gv @ bn) > 0.999, (name, f, gv, bn)
            tn, bs = _shader_frame(nn, t, bn)
            assert float(gu @ tn) > 0.999 and float(gv @ bs) > 0.999, (name, f)
            checked += 1
    assert checked >= 4
