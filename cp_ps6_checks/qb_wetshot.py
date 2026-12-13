"""QB dry / wet before-after on the real GPU (qb-rend-veg, QB-15x15).  Holds F:\\ArchCAD-gpu.lock
for the whole run and uses the same isolation as qb_vegprof.py / qb_gencheck.py:
_iso.isolate() + _guard.pre_qt() before Qt, _guard.post_qapp() + _iso.assert_isolated() before
the MainWindow.  Renders the built-in polebarn (no .acad opened) dry and wet (look['wet']), each
settled over the same instant, at an oblique and an eye-level view.  HDR (main_fbo after
decal_lot, before tonemap) luminance is sampled at points derived from the plan's drive / walk /
sidewalk rects; the tonemapped frames are saved as .npy for PNGs elsewhere (no Pillow here).

    .venv-rend\\Scripts\\python.exe cp_ps6_checks\\qb_wetshot.py --out <dir> [--repo <tree>] [--tag after]

--repo runs another checkout's renderer code (e.g. a git-archive export of the base) under this
harness.  Prints one JSON line prefixed WETSHOT.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _iso  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--repo', default=str(HERE.parent))
ap.add_argument('--out', required=True)
ap.add_argument('--tag', default='after')
ap.add_argument('--tier', default='high')
ap.add_argument('--settle', type=int, default=8)
ARGS = ap.parse_args()
TAG = 'qb-wetshot'

import _guard  # noqa: E402
_guard.acquire_gpu_lock(TAG)
ROOT = _iso.isolate(TAG)
_guard.pre_qt(ROOT)
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
REPO = str(Path(ARGS.repo).resolve())
OUT = Path(ARGS.out).resolve()
OUT.mkdir(parents=True, exist_ok=True)
_iso.use_tree(REPO)
os.chdir(REPO)

from tests._offscreen import app as _app  # noqa: E402
APP = _app()
_guard.post_qapp(APP, ROOT)
_iso.assert_isolated(APP)

import numpy as np  # noqa: E402
import moderngl  # noqa: E402
from mainwindow import MainWindow  # noqa: E402
import scene3d  # noqa: E402
import viewer3d_denngl as vd  # noqa: E402
from denngl_passes._headless import HeadlessRenderer  # noqa: E402

FT = 12.0
W, H = 960, 540
win = MainWindow()
try:
    win._start_pole()
    APP.processEvents()
    faces = win._build_3d_faces('gable', rich=True)[0]
finally:
    win.close()
    win.deleteLater()
sc = scene3d.build_scene(faces)
sc.scatter = vd._ground_scatter(sc)
ctx = moderngl.create_standalone_context(require=330)
r = HeadlessRenderer(ctx, W, H, tier=ARGS.tier)
r.load_scene(sc)
props = next(p for p in r.passes if p.name == 'props_lot')
last = next((p for p in r.passes if p.name == 'decal_lot'), props)
cap = {}
fbo = ctx.framebuffer([ctx.renderbuffer((W, H), 4, dtype='f4') for _ in range(4)])
orig = last._run


def run(frame):
    out = orig(frame)
    ctx.copy_framebuffer(fbo, frame.targets['main_fbo'])
    cap['hdr'] = np.frombuffer(fbo.read(components=4, attachment=0, dtype='f4'), 'f4').reshape(H, W, 4)[::-1, :, :3].astype('f8')
    return out


last._run = run


def shot(wet, eye, tgt, n):
    for _k in range(n):                             # same instant: no wind / jitter step
        fr = r.make_frame(eye=eye, target=tgt, hour=13.0, t=0.0)
        fr.frame_index = 0
        fr.targets = dict(fr.targets, look={'wet': float(wet)})
        r.render(fr)
    return cap['hdr'].copy(), np.asarray(r.read_rgb()).copy(), fr.targets['_cp_view']


shot(0.0, (0.0, -2000.0, 1500.0), (0.0, 0.0, 0.0), 1)
site = props._site_cache['site']
hard = site.hard or {}
f = np.asarray(hard.get('front') or (0.0, -1.0), 'f8')
s = np.array((-f[1], f[0]))
c = np.asarray(site.center, 'f8')
gz = float(site.ground_z)
e1 = c + f * 55 * FT + s * 25 * FT
e2 = c + f * 85 * FT + s * 10 * FT
t2 = c + f * 10 * FT
VIEWS = {'oblique': ((e1[0], e1[1], gz + 30 * FT), (c[0], c[1], gz)),
         'eye': ((e2[0], e2[1], gz + 6 * FT), (t2[0], t2[1], gz + 5 * FT))}


def grid(rect, nx, ny, z):
    x0, y0, x1, y1 = min(rect[0], rect[2]), min(rect[1], rect[3]), max(rect[0], rect[2]), max(rect[1], rect[3])
    return [(x0 + (x1 - x0) * (i + 0.5) / nx, y0 + (y1 - y0) * (j + 0.5) / ny, z) for i in range(nx) for j in range(ny)]


pts = {}
if hard.get('drive'):
    pts['drive'] = grid(hard['drive'], 4, 8, gz + 5.0)
for w_ in hard.get('walks') or ():
    pts.setdefault('walk', []).extend(grid(w_, 2, 3, gz + 5.0))
if hard.get('sidewalk'):
    pts['sidewalk'] = grid(hard['sidewalk'], 12, 1, gz + 5.0)


def _mat(fv, tgt):
    """The view-projection orientation that puts the camera target at the screen centre."""
    vp = np.asarray(fv.view_proj, 'f8')
    w = np.array(__import__('quick_frame').to_quick(tgt) + (1.0,))
    best = None
    for M in (vp, vp.T):
        cl = M @ w
        if cl[3] > 0:
            n = cl[:3] / cl[3]
            d = abs(n[0]) + abs(n[1])
            if best is None or d < best[0]:
                best = (d, M)
    return best[1]


def px(M, x, y, z):
    cl = M @ np.array((x, z, -y, 1.0))
    if cl[3] <= 1.0:                                  # behind / at the near plane
        return None
    n = cl[:3] / cl[3]
    if abs(n[0]) > 0.98 or abs(n[1]) > 0.98 or not (-1.0 < n[2] < 1.0):
        return None
    return int((n[0] * 0.5 + 0.5) * W), int((1 - (n[1] * 0.5 + 0.5)) * H)


def lum(im, q):
    u, v = q
    p = im[max(v - 2, 0):v + 3, max(u - 2, 0):u + 3]
    return float((0.2126 * p[..., 0] + 0.7152 * p[..., 1] + 0.0722 * p[..., 2]).mean())


res = {}
shots = {}
for wet_ in (0.0, 1.0):                               # every dry view first: no wet exposure carry-over
    for name, (eye, tgt) in VIEWS.items():
        shots[name, wet_] = shot(wet_, eye, tgt, ARGS.settle)
for name, (eye, tgt) in VIEWS.items():
    dry, ldr_d, fv = shots[name, 0.0]
    wet, ldr_w, _ = shots[name, 1.0]
    M = _mat(fv, tgt)
    np.save(OUT / f'{ARGS.tag}_{name}_dry.npy', ldr_d)
    np.save(OUT / f'{ARGS.tag}_{name}_wet.npy', ldr_w)
    row = {}
    for k, P in pts.items():
        vals = []
        for p in P:
            q = px(M, *p)
            if q is not None:
                a, b = lum(dry, q), lum(wet, q)
                if a > 1e-6:
                    vals.append((round(a, 5), round(b, 5)))
        if vals:
            rr = [b / a for a, b in vals]
            row[k] = {'n': len(vals), 'wet_dry_median': round(float(np.median(rr)), 4),
                      'min': round(float(min(rr)), 4), 'max': round(float(max(rr)), 4), 'raw': vals}
    row['frame_wet_dry'] = round(float(ldr_w.mean() / max(ldr_d.mean(), 1e-6)), 4)
    row['finite'] = bool(np.isfinite(wet).all())
    res[name] = row
print('WETSHOT ' + json.dumps({'repo': REPO, 'tag': ARGS.tag, 'tier': ARGS.tier,
                               'gl': ctx.info.get('GL_RENDERER', ''), **res}), flush=True)
r.release()
ctx.release()
_guard.release_gpu_lock()
print('DONE', flush=True)
