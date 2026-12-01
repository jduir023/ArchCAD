"""CP round 11: (1) gen:twostory's dusk wall facing away from the sun fell from 122 to 99 with r10's FACADE_AWAY
.55; it now gets .85 of the dusk facade fill (~115) while the sun side keeps all of it.  (2) The dark sliver at
the right end of gen:twostory's ridge is viewer3d's ridge cap (CQ's file, not changed here): one tilted 6 in
plank whose low edge floats 1.5 in over the near slope and whose high edge stands 4 in over the far slope, so
it shows as a dark wedge past the gable peak with sky under it; the test below pins that and checks the
proposed two-sided cap.  (3) Window glass: the rooms behind the panes are lit like the yard, so a pane read as
an open hole; a vertical pane now shows GLASS_INTERIOR of the room and the Fresnel sky reflection carries
it.  Plans with openings for the shots: cp_open_plans.  Unit checks + GL NaN guards (GL with CP_GL_TESTS=1)."""
from __future__ import annotations

import math
import os
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from denngl_passes import look as LK  # noqa: E402

NAN = float('nan')
BAD = (NAN, float('inf'), -float('inf'), None, 'x', -3.0)


def _src(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def _app():
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


# ---- (1) away wall: more of the dusk facade fill ------------------------------------------------

def test_r11_facade_away_lifted_fill_stays_3():
    assert LK.FACADE_FILL == pytest.approx(3.0)
    assert 0.8 <= LK.FACADE_AWAY <= 0.9                                       # r10 .55 took the away wall 122 -> 99
    assert LK.facade_away(1.0) == pytest.approx(LK.FACADE_AWAY)
    assert LK.facade_away(0.0) == 0.0 and LK.facade_away(1.0, {'facade_fill': False}) == 0.0
    for b in BAD:
        v = LK.facade_away(1.0, {'facade_away_k': b})
        assert math.isfinite(v) and v == pytest.approx(LK.FACADE_AWAY)
        assert LK.facade_away(b) in (0.0, pytest.approx(LK.FACADE_AWAY))


# ---- (2) ridge cap (viewer3d, CQ's file): pinned + proposed fix ----------------------------------

def _twostory_roof():
    _app()
    import viewer3d as v3
    from tests._general_plans import plan_items
    faces = v3.build_model(plan_items('twostory'))
    roof = [np.asarray(f['v'], float) for f in faces if f['m'] == 'roof']
    ridge = [np.asarray(f['v'], float) for f in faces if f['m'] == 'ridge']
    return roof, ridge


def _roof_z(roof, x, y):
    """Height of the gable roof surface (top of the two slopes) at plan (x, y): the slope under x."""
    zs = []
    for q in roof:
        x0, x1 = q[:, 0].min(), q[:, 0].max()
        if not (x0 - 1e-6 <= x <= x1 + 1e-6):
            continue
        hi = q[q[:, 2] >= q[:, 2].max() - 1e-6]; lo = q[q[:, 2] <= q[:, 2].min() + 1e-6]
        xh, zh, xl, zl = hi[:, 0].mean(), hi[:, 2].mean(), lo[:, 0].mean(), lo[:, 2].mean()
        zs.append(zl + (zh - zl) * (x - xl) / (xh - xl))
    return max(zs)


def _proposed_ridge_cap(roof, plank, c=5.0, lift_edge=0.15, lift_ridge=1.0):
    """The fix proposed to CQ for viewer3d._roof_gable / _span_gable: replace the tilted plank with two strips,
    one on each slope (outer edge c in down the slope on the roof + lift_edge, inner edge at the ridge +
    lift_ridge), same ends as the plank."""
    z0 = plank[:, 2].min()
    xr = plank[:, 0].mean()
    y0, y1 = plank[:, 1].min(), plank[:, 1].max()
    out = []
    for sg in (-1.0, 1.0):
        xe = xr + sg * c
        ze = _roof_z(roof, xe, y0) + lift_edge
        out.append(np.array([(xe, y0, ze), (xe, y1, ze), (xr, y1, z0 + lift_ridge), (xr, y0, z0 + lift_ridge)]))
    return out


def test_r11_ridge_plank_pinned_and_proposed_cap_sits_on_both_slopes():
    roof, ridge = _twostory_roof()
    assert len(roof) == 2 and ridge
    if len(ridge) >= 2:                      # CQ landed the two-sided cap: it must lie on the slopes
        for q in ridge:
            assert all(0.0 < p[2] - _roof_z(roof, p[0], p[1]) <= 1.0 + 1e-6 for p in q)
        return
    plank = ridge[0]
    gaps = [p[2] - _roof_z(roof, p[0], p[1]) for p in plank]
    # today (viewer3d): one edge 1.5 in over the near slope, the other 4 in over the far slope = the dark
    # wedge with sky under it at the gable end (CQ v12-twostory-dusk-eye)
    assert max(gaps) > 3.0 and min(gaps) > 1.0
    cap = _proposed_ridge_cap(roof, plank)
    for q in cap:
        g = [p[2] - _roof_z(roof, p[0], p[1]) for p in q]
        assert all(0.0 < x <= 1.0 + 1e-6 for x in g)                           # on the slope, no gap to see sky through
        assert q[:, 1].min() == pytest.approx(plank[:, 1].min()) and q[:, 1].max() == pytest.approx(plank[:, 1].max())
    assert max(q[:, 2].max() for q in cap) <= plank[:, 2].min() + 1.0 + 1e-6   # nothing stands above the ridge line + 1 in


# ---- (3) window glass: rooms darker than outdoors ------------------------------------------------

def test_r11_glass_interior_defaults_knobs_bad_inputs():
    assert LK.LOOK_DEFAULTS['glass_interior'] is True and LK.LOOK_DEFAULTS['glass_interior_k'] == 0.0
    assert 0.15 <= LK.GLASS_INTERIOR <= 0.5
    assert LK.glass_interior() == pytest.approx(LK.GLASS_INTERIOR)
    assert LK.glass_interior({'glass_interior': False}) == 1.0
    assert LK.glass_interior(LK.look_options({'look': {'glass_interior': 'off'}})) == 1.0
    assert LK.glass_interior({'glass_interior_k': 0.6}) == pytest.approx(0.6)
    assert LK.glass_interior({'glass_interior_k': 5.0}) == pytest.approx(1.0)
    lo = LK.look_options({'look': {'glass_interior_k': '9'}})
    assert lo['glass_interior_k'] == 1.0
    for b in BAD:
        v = LK.glass_interior({'glass_interior_k': b})
        assert math.isfinite(v) and v == pytest.approx(LK.GLASS_INTERIOR)
        assert LK.look_options({'look': {'glass_interior_k': b}})['glass_interior_k'] in (0.0, 1.0)


def test_r11_glass_interior_wired():
    g = _src('shaders/glass.frag.glsl')
    assert 'uniform float u_interior_dim;' in g
    assert '(u_interior_dim > 0.0 && !bad_f(u_interior_dim)) ? min(u_interior_dim, 1.0) : 1.0' in g
    assert 'vec3 trans = behind * absorb * u_transmission * mix(1.0, idim, vpane);' in g
    assert 'fresnel_dielectric(NoV, u_ior)' in g and 'env_specular(v_world, R, u_roughness)' in g   # sky reflection kept
    py = _src('denngl_passes/glass.py')
    assert "set_all(p, {'u_interior_dim': glass_interior(getattr(frame, 'look', None))})" in py


def test_r11_open_plan_has_windows_doors_with_frame_depth_and_sills():
    _app()
    import viewer3d as v3
    from cp_open_plans import plan_items
    items = plan_items('twostory_open')
    assert sum(d['type'] == 'window' for d in items) >= 8 and sum(d['type'] == 'door' for d in items) == 2
    assert all(d.get('_story', 1) == 1 for d in items if d['type'] in ('window', 'door'))
    faces = v3.build_model(items, rich=True)
    mats = {f['m'] for f in faces}
    assert {'glass', 'frame', 'sill', 'door', 'trim'} <= mats
    det = {f.get('detail') for f in faces}
    assert {'win_frame', 'win_sash', 'casing', 'win_sill', 'glass'} <= det
    # west wall (plan x = 0, outside = -x) window at y 5..8 ft: glass recessed behind the casing, sill proud of the wall
    near = lambda f: all(-12.0 <= p[0] <= 12.0 and 5 * 12 - 6 <= p[1] <= 8 * 12 + 6 for p in f['v'])
    glass = [f for f in faces if f['m'] == 'glass' and near(f)]
    casing = [f for f in faces if f.get('detail') == 'casing' and near(f)]
    sill = [f for f in faces if f.get('detail') == 'win_sill' and near(f)]
    assert glass and casing and sill
    wall = [f for f in faces if f['m'] == 'wall_ext' and near(f)]
    assert wall
    wx = min(p[0] for f in wall for p in f['v'])                               # outside face of the wall
    gx = min(p[0] for f in glass for p in f['v'])
    cx = min(p[0] for f in casing for p in f['v'])
    sx = min(p[0] for f in sill for p in f['v'])
    assert gx - wx >= 1.0 and gx - cx >= 2.0                                   # frame depth: the pane sits in the opening
    assert sx <= wx - 1.0                                                      # the sill stands >= 1 in proud (casts the sill shadow)


# ---- GL --------------------------------------------------------------------------------------------

from test_cp_nan_guard import ctx, _set, _finite, _prog, _bind_samplers, _quad_mesh, _draw_mesh, _cam_uniforms  # noqa: E402,F401


def test_r11_gl_glass_interior_dims_vertical_panes_only_and_is_finite(ctx):
    """u_interior_dim: the room seen through a vertical pane is dimmed to that share, a flat pane (skylight /
    floor quad here) is unchanged; reflection kept (output > 0 with a black room); hostile values finite."""
    pg = _prog(ctx, 'glass')
    keep = _bind_samplers(ctx, pg, 'glass', value=0.5)
    vbo, ibo = _quad_mesh(ctx)
    _set(pg, **_cam_uniforms())
    _set(pg, u_base_color=(0.9, 0.95, 0.95), u_roughness=0.03, u_ior=1.52, u_thickness=0.25, u_transmission=0.9,
         u_refract_px=6.0, u_window_glow=(0.0, 0.0, 0.0), u_ibl_intensity=1.0)
    _set(pg, u_interior_dim=0.0)
    full = _draw_mesh(ctx, pg, vbo, ibo, 1)
    _set(pg, u_interior_dim=LK.GLASS_INTERIOR)
    dim = _draw_mesh(ctx, pg, vbo, ibo, 1)
    _finite(full[..., :3], 0.0, 60000.0); _finite(dim[..., :3], 0.0, 60000.0)
    cov = full[..., 3] > 0.5
    lf, ld = full[..., :3].sum(-1), dim[..., :3].sum(-1)
    changed = cov & (ld < lf * 0.9)
    same = cov & np.isclose(ld, lf, rtol=1e-4, atol=1e-6)
    assert changed.sum() > 0.05 * cov.sum() and same.sum() > 0.05 * cov.sum()   # wall dimmed, floor pane untouched
    assert (ld[cov] <= lf[cov] + 1e-5).all()
    _set(pg, u_interior_dim=1.0)
    assert np.allclose(_draw_mesh(ctx, pg, vbo, ibo, 1), full, rtol=1e-5, atol=1e-6)   # 1 = off = pre-r11
    for bad in (NAN, float('inf'), -float('inf'), 1e30, -5.0, 1e-30):
        _set(pg, u_interior_dim=bad)
        a = _draw_mesh(ctx, pg, vbo, ibo, 1)
        _finite(a[..., :3], 0.0, 60000.0)
        if bad != bad or bad in (float('inf'), -float('inf'), -5.0):
            assert np.allclose(a, full, rtol=1e-5, atol=1e-6)                   # bad / off -> full room
    for t in keep + [vbo, ibo]:
        t.release()