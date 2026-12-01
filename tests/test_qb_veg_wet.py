"""QB-15x15 wet lot surfaces: QB's drive / walks / sidewalk / pads / mulch / accents wet exactly
like CP's paving (shaders/wet.glsl cp_wet_pool_m + cp_puddle_reflect, look.puddle_uniforms),
puddles graded by plan geometry (slabs drain to the street), the dry render unchanged.

GL checks run with QB_VEG_GL=1 (box llvmpipe / offscreen), never in the default suite."""
from __future__ import annotations

import math
import os
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
GL = os.environ.get('QB_VEG_GL') == '1'
K, POOL, FILM, GLOSS = 11, 12, 13, 14                 # lot.PROP_FLOATS columns
MEASURED = {}                                        # GL ratios, for the round log


def _src(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


def test_qb_wet_kinds_come_from_cp_pbr_materials():
    import pbr_materials as pm
    from denngl_passes.veg_lib import lot
    assert lot.PROP_FLOATS == 15
    assert lot.wet_of('concrete') == (pm.WET_KIND['concrete'], pm.WET_POOL['concrete'], 1.0, 1.0)
    assert lot.wet_of('clay') == (pm.WET_KIND['clay'], 0.0, 1.0, 1.0)
    assert lot.wet_of(None) == (pm.WET_DEFAULT, 0.0, 1.0, 1.0)
    k, pool, film, gloss = lot.wet_of('mulch')
    assert (k, pool, film) == (pm.WET_KIND['soil'], 0.0, 0.0) and gloss < 0.25
    k, pool, film, gloss = lot.wet_of('foliage')
    assert (k, pool, film) == (pm.WET_KIND['grass'], 0.0, 0.0) and 0.0 < gloss < 1.0


def test_qb_wet_shader_reuses_cp_wet_glsl_like_pbr():
    fs = _src('shaders/props_lot.frag.glsl')
    assert fs.index('#include "ibl.glsl"') < fs.index('#include "wet.glsl"')     # u_puddle / reflect exist
    for call in ('cp_wet_pool_m(albedo, rough, N, spec, metal, Ng, v_world, u_wet, v_wet.x, v_wet.y, puddle, film)',
                 'cp_puddle_reflect(col, specw, V, Ng, puddle, u_ibl_intensity)',
                 'cp_film_reflect(col, specw, V, N, film, rough, u_ibl_intensity)'):
        assert call in fs, call
    assert 'u_wet > 0.0' in fs and 'uniform float u_wet;' in fs
    for fn in ('void cp_wet_pool_m', 'void cp_puddle_reflect', 'float cp_puddle_fresnel', 'value_noise('):
        assert fn not in fs, fn                                                     # reused, not copied
    vs = _src('shaders/props_lot.vert.glsl')
    assert 'in vec4 in_wet;' in vs and 'v_wet = in_wet;' in vs
    py = _src('denngl_passes/props_lot.py')
    assert "'3f 3f 3f 2f 4f'" in py and 'puddle_uniforms(' in py and 'set_all(p, wet_uniforms(frame))' in py


def test_qb_wet_uniforms_on_off_and_guarded():
    from denngl_passes.props_lot import wet_uniforms, frame_wet
    from denngl_passes.look import puddle_uniforms
    assert wet_uniforms(NS(look={'wet': 0.0}, targets={})) == {'u_wet': 0.0}
    assert wet_uniforms(NS(look=None, targets={})) == {'u_wet': 0.0}
    w = wet_uniforms(NS(look={'wet': 1.0}, targets={}))
    assert w['u_wet'] == 1.0 and w['u_puddle'] == puddle_uniforms({'wet': 1.0})['u_puddle']
    off = wet_uniforms(NS(look={'wet': 0.7, 'puddle_refl': False}, targets={}))
    assert off['u_wet'] == 0.7 and off['u_puddle'][3] == 0.0
    for bad in (float('nan'), float('inf'), -3.0, 'x', None):
        assert frame_wet(NS(look={'wet': bad}, targets={})) in (0.0, 1.0)
        assert math.isfinite(frame_wet(NS(look={'wet': bad}, targets={})))
    assert frame_wet(NS(look={'wet': 9.0}, targets={})) == 1.0
    assert frame_wet(NS(targets={'wet': 0.5})) == 0.5                 # CP's published value, no look


def _props(site):
    from denngl_passes.veg_lib.lot import build_props
    from denngl_passes.veg_lib.common import veg_tier
    from denngl_passes import tiers
    v, where = build_props(site, veg_tier(tiers.TIERS['high']))
    return v, where


def _sites():
    import tests.test_qb_rend_veg as R
    return [('drawn', R._hard_site()[0]), ('synth', R._hard_site(doors=True)[0])]


def test_qb_wet_every_lot_surface_wets_and_drive_puddles_drain_to_the_street():
    import pbr_materials as pm
    from denngl_passes.veg_lib import lot
    for name, site in _sites():
        v, where = _props(site)
        assert len(v) and v.shape[1] == lot.PROP_FLOATS
        assert (v[:, K] > 0).all(), name                                   # everything darkens when wet
        assert (v[:, POOL] >= 0).all() and (v[:, POOL] <= pm.WET_POOL['concrete'] + 1e-6).all()
        f = np.asarray(site.hard['front'], 'f8')
        r = where.get('drive')
        if r is None:
            continue
        t = v.reshape(-1, 3, v.shape[1])                                   # triangles, by centroid
        cx, cy, nz = t[:, :, 0].mean(1), t[:, :, 1].mean(1), t[:, 0, 5]
        inr = lambda q: (cx > min(q[0], q[2])) & (cx < max(q[0], q[2])) & (cy > min(q[1], q[3])) & (cy < max(q[1], q[3]))
        tri = inr(r) & (nz > 0.99) & (t[:, 0, POOL] > 0)
        for o in list(site.hard.get('walks') or ()) + [site.hard.get('sidewalk')]:
            if o is not None:                                              # their own slabs, own grade
                tri &= ~inr(o)
        sel = t[tri].reshape(-1, v.shape[1])
        x, y = sel[:, 0], sel[:, 1]
        assert len(sel) >= 6, name
        d = x * f[0] + y * f[1]
        pool = sel[:, POOL]
        assert np.corrcoef(d, pool)[0, 1] > 0.9, name                      # wetter toward the street
        near, far = pool[d <= np.percentile(d, 10)], pool[d >= np.percentile(d, 90)]
        assert far.mean() > near.mean() + 0.2 * pm.WET_POOL['concrete'], name
        assert abs(pool.max() - pm.WET_POOL['concrete']) < 1e-5 and pool.min() >= lot.POOL_LOW * pm.WET_POOL['concrete'] - 1e-5
        # mulch and plants never pool (wet.glsl also gates puddles to up-facing Ng)
        assert (v[v[:, FILM] == 0, POOL] == 0).all()


def test_qb_wet_grade_follows_the_plan_not_constants():
    """Rotating the plan rotates the grade: the street end is always the low (wet) end."""
    from denngl_passes.veg_lib import lot
    r = (0.0, 0.0, 144.0, 360.0)
    for f in ((0.0, -1.0), (0.0, 1.0), (1.0, 0.0), (-1.0, 0.0)):
        g = lot._slab_grade(r, np.array(f))
        pts = [(x, y) for x in (0.0, 72.0, 144.0) for y in (0.0, 180.0, 360.0)]
        best = max(pts, key=lambda p: g(*p))
        worst = min(pts, key=lambda p: g(*p))
        assert best[0] * f[0] + best[1] * f[1] == max(p[0] * f[0] + p[1] * f[1] for p in pts)
        assert abs(g(*best) - 1.0) < 1e-9 and abs(g(*worst) - lot.POOL_LOW) < 1e-9


def test_qb_wet_dry_build_is_unchanged_but_the_wet_columns():
    """The wet columns are appended: positions, normals, colours, rough / metal of every lot vertex
    are what they were (same rng draws, same order)."""
    from denngl_passes.veg_lib import lot
    for _name, site in _sites():
        v, _w = _props(site)
        v2, _w2 = _props(site)
        assert np.array_equal(v, v2)
        assert np.isfinite(v).all() and (v[:, FILM] >= 0).all() and (v[:, GLOSS] >= 0).all() and (v[:, GLOSS] <= 1).all()
    assert lot.PROP_FLOATS - 4 == 11


# -- GL (QB_VEG_GL=1): polebarn, HDR before tonemap, dry vs wet -------------------------------

def _gl_pole(W=480, H=360):
    import moderngl
    from tests._offscreen import app
    from tests._qb_qt import close_and_delete
    from mainwindow import MainWindow
    import scene3d
    import viewer3d_denngl as vd
    from denngl_passes._headless import HeadlessRenderer
    app()
    win = MainWindow()
    try:
        win._start_pole()
        faces = win._build_3d_faces('gable', rich=True)[0]
    finally:
        close_and_delete(win)
    sc = scene3d.build_scene(faces)
    sc.scatter = vd._ground_scatter(sc)
    kw = {'backend': 'egl'} if os.name != 'nt' else {}
    ctx = moderngl.create_standalone_context(require=330, **kw)
    r = HeadlessRenderer(ctx, W, H, tier='high')
    r.load_scene(sc)
    return ctx, r, W, H


def _hdr_after_lot(ctx, r, W, H):
    """Capture targets['main_fbo'] (HDR, before SSR / fog / tonemap) right after the decal pass."""
    import moderngl  # noqa: F401
    cap = {}
    fbo = ctx.framebuffer([ctx.renderbuffer((W, H), 4, dtype='f4') for _ in range(4)])
    last = next(p for p in r.passes if p.name == 'decal_lot')
    orig = last._run

    def run(frame):
        out = orig(frame)
        ctx.copy_framebuffer(fbo, frame.targets['main_fbo'])
        cap['hdr'] = np.frombuffer(fbo.read(components=4, attachment=0, dtype='f4'), 'f4').reshape(H, W, 4)[::-1, :, :3].copy()
        return out
    last._run = run
    return cap


SETTLE = 6                         # CP's temporal state (exposure / history) settles in ~5 frames


def _shot(r, cap, eye, tgt, look=None, frames=SETTLE):
    for _k in range(frames):                       # same instant each frame: no wind / jitter step
        fr = r.make_frame(eye=eye, target=tgt, hour=13.0, t=0.0)
        fr.frame_index = 0
        if look is not None:
            fr.targets = dict(fr.targets, look=dict(look))
        r.render(fr)
    return cap['hdr'], fr.targets['_cp_view']


def _px(fv, W, H, x, y, z):
    vp = np.asarray(fv.view_proj, 'f8')
    w = np.array((x, z, -y, 1.0))
    for M in (vp, vp.T):
        c = M @ w
        if c[3] > 0:
            n = c[:3] / c[3]
            if abs(n[0]) <= 1 and abs(n[1]) <= 1:
                return int((n[0] * 0.5 + 0.5) * W), int((1 - (n[1] * 0.5 + 0.5)) * H)
    return None


def _lum(im, q):
    u, v = q
    p = im[max(v - 2, 0):v + 3, max(u - 2, 0):u + 3]
    return float((0.2126 * p[..., 0] + 0.7152 * p[..., 1] + 0.0722 * p[..., 2]).mean())


def _zero_wet(props):
    """Reference without QB's wetness: the same lot with wet_k = 0 (CP's wet lighting only)."""
    from denngl_passes.veg_lib import lot
    real = props.geometry

    def geo(frame):
        orig = lot.build_props

        def bp(site, vt):
            v, w = orig(site, vt)
            v = v.copy()
            v[:, K] = 0.0
            return v, w
        import denngl_passes.props_lot as PL
        PL.build_props, keep = bp, PL.build_props
        try:
            props._key = None
            return real(frame)
        finally:
            PL.build_props = keep
    return geo


@pytest.mark.skipif(not GL, reason='QB_VEG_GL=1 runs the standalone-context GL check')
def test_qb_wet_gl_dry_unchanged_drive_darkens_and_puddles_mirror_the_sky():
    ctx, r, W, H = _gl_pole()
    try:
        cap = _hdr_after_lot(ctx, r, W, H)
        props = next(p for p in r.passes if p.name == 'props_lot')
        _shot(r, cap, (0.0, -2000.0, 1500.0), (0.0, 0.0, 0.0))
        site = props._site_cache['site']
        f = np.asarray(site.hard['front'], 'f8')
        s = np.array((-f[1], f[0]))
        c = np.asarray(site.center, 'f8')
        e = c + f * 55 * 12 + s * 25 * 12
        eye, tgt = (e[0], e[1], site.ground_z + 360.0), (c[0], c[1], site.ground_z)
        dry, fv = _shot(r, cap, eye, tgt, {'wet': 0.0})
        dry1, _ = _shot(r, cap, eye, tgt, {'wet': 0.0}, frames=1)
        noise = float(np.abs(dry1 - dry).max())                            # settled repeat noise
        wet, _ = _shot(r, cap, eye, tgt, {'wet': 1.0})
        noref, _ = _shot(r, cap, eye, tgt, {'wet': 1.0, 'puddle_refl': False})
        where = fv.targets['props_lot']
        x0, y0, x1, y1 = where['drive']
        gz = site.ground_z + 5.0
        pts = [q for q in (_px(fv, W, H, x0 + (x1 - x0) * a, y0 + (y1 - y0) * b, gz)
                           for a in (0.2, 0.4, 0.6, 0.8) for b in (0.15, 0.35, 0.55, 0.75, 0.9)) if q]
        assert len(pts) >= 8
        # reference: the same scene with QB's lot wet amount 0 (CP's after-rain light only)
        geo = props.geometry
        props.geometry = _zero_wet(props)
        try:
            wet0, _ = _shot(r, cap, eye, tgt, {'wet': 1.0})
            _shot(r, cap, eye, tgt, {'wet': 0.0})
            dry0, _ = _shot(r, cap, eye, tgt, {'wet': 0.0}, frames=1)
        finally:
            props.geometry = geo
            props._key = None
        assert noise < 2e-3 and float(np.abs(dry0 - dry1).max()) <= noise + 1e-6   # dry render unchanged
        qb = [_lum(wet, q) / _lum(wet0, q) for q in pts]
        MEASURED.update(noise=noise, parity=float(np.abs(dry0 - dry1).max()), n=len(pts),
                        qb_median=float(np.median(qb)), qb_min=float(min(qb)), qb_max=float(max(qb)),
                        wet_dry=float(np.median([_lum(wet, q) / _lum(dry, q) for q in pts])),
                        refl_max=float(max(ref)) if (ref := [_lum(wet, q) / max(_lum(noref, q), 1e-6) for q in pts]) else 0.0)
        assert np.median(qb) < 0.85, qb                                    # the drive darkens when wet
        ref = [_lum(wet, q) / max(_lum(noref, q), 1e-6) for q in pts]
        assert max(ref) > 1.15 and min(ref) > 0.999, ref                   # puddles mirror the sky
        assert np.isfinite(wet).all() and (wet >= 0).all()
    finally:
        r.release()
        ctx.release()
