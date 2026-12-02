"""QB tree before / after shots on the real GPU (qb-rend-veg, QB-15x16).  Holds F:\\ArchCAD-gpu.lock
for the whole run, same isolation as qb_vegprof.py / qb_wetshot.py (_iso.isolate + _guard.pre_qt
before Qt, _guard.post_qapp + _iso.assert_isolated before the MainWindow).  Renders a generated
plan (or the built-in polebarn; no .acad is opened) from views framed on the plan's own plants:
the back yard at eye level, an aerial, and a far view where the trees are impostor cards.
Frames are saved as .npy (no Pillow on the PC).

    .venv-rend\\Scripts\\python.exe cp_ps6_checks\\qb_vegshot.py --out <dir> [--repo <tree>] [--tag after] [--plan gen:house_garage|pole]

Prints one JSON line prefixed VEGSHOT (plants, near / far drawn per view).

Windows: this script forces QT_QPA_PLATFORM=offscreen (no on-screen window).  Owner
rule 2026-12-01: any window that did open on Alpha-Omega would go on the primary /
center or left monitor, never the right (see live_ps6.place, already in the tree)."""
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
ap.add_argument('--plan', default='gen:house_garage',
                help='gen:<name> (house_garage, twostory, ...) or pole')
ap.add_argument('--tier', default='high')
ap.add_argument('--hour', type=float, default=15.0)
ap.add_argument('--sky', default='', help='sky name, e.g. dusk (v11-style eye view)')
ap.add_argument('--stage', default='furnished',
                help='viewer3d build stage: framing, sheathing, exterior, drywall, furnished')
ARGS = ap.parse_args()
TAG = 'qb-vegshot'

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

import math  # noqa: E402
import numpy as np  # noqa: E402
import moderngl  # noqa: E402
from mainwindow import MainWindow  # noqa: E402
import scene3d  # noqa: E402
import viewer3d_denngl as vd  # noqa: E402
from denngl_passes._headless import HeadlessRenderer  # noqa: E402

FT = 12.0
W, H = 1280, 720
win = MainWindow()
try:
    if ARGS.plan == 'pole':
        win._start_pole()
    elif ARGS.plan.startswith('gen:'):
        from tests._general_plans import plan_items
        win._canvas.new_project()
        win._canvas.paste_items(plan_items(ARGS.plan[4:]), 0.0, 0.0)
    else:
        raise SystemExit('only gen:<name> or pole (no .acad is opened here)')
    APP.processEvents()
    faces = win._build_3d_faces('gable', rich=True)[0]
finally:
    win.close()
    win.deleteLater()
sc = scene3d.build_scene(faces, filters={'stage': ARGS.stage})
sc.scatter = vd._ground_scatter(sc)
ctx = moderngl.create_standalone_context(require=330)
r = HeadlessRenderer(ctx, W, H, tier=ARGS.tier)
r.load_scene(sc)
pl = next(p for p in r.passes if p.name == 'veg_plants')


def shot(eye, tgt, n=8, hour=None, sky=''):
    hour = ARGS.hour if hour is None else hour
    for _k in range(n):                           # same instant: settled exposure / history
        fr = r.make_frame(eye=eye, target=tgt, hour=hour, sky=sky, t=0.0, stage=ARGS.stage)
        fr.frame_index = 0
        r.render(fr)
    return np.asarray(r.read_rgb()).copy(), dict(pl.drawn)


shot((0.0, -2000.0, 1500.0), (0.0, 0.0, 0.0), 1)
inst = np.asarray(pl.inst)
near = inst[inst[:, 8] < 8]
tall = near[near[:, 8] != 2]
site = pl._site_cache.get('site') if isinstance(pl._site_cache, dict) else None
if site is None:
    from denngl_passes.veg_lib.common import site_from_scene
    site = site_from_scene(sc)
hx0, hy0, hx1, hy1 = site.house
hc = np.array(((hx0 + hx1) / 2, (hy0 + hy1) / 2))
tc = tall[:, :2].mean(0) if len(tall) else hc + (0, 300)
d = tc - hc
d = d / max(np.linalg.norm(d), 1e-6)
s = np.array((-d[1], d[0]))
gz = float(site.ground_z)
back = tc + d * 60 * FT + s * 15 * FT
air = hc - d * 90 * FT - s * 60 * FT
far = hc + d * 260 * FT + s * 80 * FT
VIEWS = {'backyard_eye': ((back[0], back[1], gz + 6 * FT), (tc[0], tc[1], gz + 14 * FT), ARGS.hour, ARGS.sky),
         'aerial': ((air[0], air[1], gz + 70 * FT), (tc[0], tc[1], gz), ARGS.hour, ARGS.sky),
         'far_cards': ((far[0], far[1], gz + 12 * FT), (hc[0], hc[1], gz + 12 * FT), ARGS.hour, ARGS.sky)}
# v11-style dusk eye: street/front corner, looking at the wall that takes the service drop
# (or the front-right corner if the drop is off / the --repo tree is older than QB-15x17).
# Always recorded with sky='dusk'.
drop = None
try:
    from denngl_passes.veg_lib.lot import service_drop as _drop
    drop = _drop(site) if site is not None else None
except Exception:
    drop = None
if drop is not None:
    att = drop['attach']
    fx, fy, nx, ny = drop['face']
    # stand off the front corner, pole side, eye height, looking at the attachment
    px, py = drop['pole']
    along = np.array((-ny, nx))
    eye_xy = np.array((fx, fy)) + np.array((nx, ny)) * 28 * FT + along * (12 * FT) * np.sign(
        (px - fx) * along[0] + (py - fy) * along[1] or 1.0)
    tgt_xy = np.array((fx, fy)) + np.array((nx, ny)) * 2 * FT
    ez = gz + 6 * FT
    tz = max(float(att[2]) - 4 * FT, gz + 10 * FT)
    VIEWS['dusk_eye'] = ((float(eye_xy[0]), float(eye_xy[1]), ez),
                         (float(tgt_xy[0]), float(tgt_xy[1]), tz), 18.0, 'dusk')
elif site is not None:
    f = np.asarray(site.front, 'f8')
    side = np.array((-f[1], f[0]))
    hx0, hy0, hx1, hy1 = site.house
    hc = np.array(((hx0 + hx1) / 2, (hy0 + hy1) / 2))
    corner = hc + f * ((hy1 - hy0 + hx1 - hx0) * 0.25) + side * ((hx1 - hx0) * 0.35)
    eye_xy = corner + f * 28 * FT + side * 18 * FT
    VIEWS['dusk_eye'] = ((float(eye_xy[0]), float(eye_xy[1]), gz + 6 * FT),
                         (float(hc[0] + f[0] * 8 * FT), float(hc[1] + f[1] * 8 * FT), gz + 14 * FT),
                         18.0, 'dusk')
res = {'plants': int(len(inst)), 'near_tall': int(len(tall)), 'cols': int(inst.shape[1])}
for name, (eye, tgt, hour, sky) in VIEWS.items():
    img, drawn = shot(eye, tgt, hour=hour, sky=sky)
    np.save(OUT / f'{ARGS.tag}_{name}.npy', img)
    res[name] = drawn
print('VEGSHOT ' + json.dumps({'repo': REPO, 'tag': ARGS.tag, 'plan': ARGS.plan, 'tier': ARGS.tier,
                               'sky': ARGS.sky, 'stage': ARGS.stage, 'gl': ctx.info.get('GL_RENDERER', ''), **res}), flush=True)
r.release()
ctx.release()
_guard.release_gpu_lock()
print('DONE', flush=True)
