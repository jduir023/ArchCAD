"""QB foliage CPU profile on the real GPU (qb-rend-veg, QB-15x13).  Holds F:\\ArchCAD-gpu.lock
for the whole run (one GPU run at a time) and uses the same isolation as qb_gencheck.py /
live_ps6.py: _iso.isolate() + _guard.pre_qt() before Qt, _guard.post_qapp() +
_iso.assert_isolated() before the MainWindow.  Wraps VegPrePass._run, VegPlantsPass._run and
shadow_casters with perf_counter over N frames: a static camera, then an orbit.

    .venv-rend\\Scripts\\python.exe cp_ps6_checks\\qb_vegprof.py [--repo <tree>] [--plan gen:house_garage] [--frames 120]

--repo runs another checkout's renderer code (e.g. a git-archive export of an older commit)
under this harness, for before/after numbers.  Prints one JSON line prefixed VEGPROF.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import _iso  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--repo', default=str(HERE.parent))
ap.add_argument('--plan', default='gen:house_garage')
ap.add_argument('--frames', type=int, default=120)
ap.add_argument('--tier', default='high')
ap.add_argument('--stage', default='furnished',
                help='viewer3d build stage: framing or furnished (finished)')
ARGS = ap.parse_args()
TAG = 'qb-vegprof'

import _guard  # noqa: E402
_guard.acquire_gpu_lock(TAG)
ROOT = _iso.isolate(TAG)
_guard.pre_qt(ROOT)
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
REPO = str(Path(ARGS.repo).resolve())
_iso.use_tree(REPO)
os.chdir(REPO)

from tests._offscreen import app as _app  # noqa: E402
APP = _app()
_guard.post_qapp(APP, ROOT)
_iso.assert_isolated(APP)

import moderngl  # noqa: E402
from mainwindow import MainWindow  # noqa: E402
import scene3d  # noqa: E402
import viewer3d_denngl as vd  # noqa: E402
from denngl_passes._headless import HeadlessRenderer  # noqa: E402

win = MainWindow()
try:
    if ARGS.plan.startswith('gen:'):
        from tests._general_plans import plan_items
        win._canvas.new_project()
        win._canvas.paste_items(plan_items(ARGS.plan[4:]), 0.0, 0.0)
        APP.processEvents()
    else:
        raise SystemExit('only gen:<name> plans (no .acad is opened here)')
    faces = win._build_3d_faces('gable', rich=True)[0]
finally:
    win.close()
    win.deleteLater()
sc = scene3d.build_scene(faces, filters={'stage': ARGS.stage})
sc.scatter = vd._ground_scatter(sc)
ctx = moderngl.create_standalone_context(require=330)
r = HeadlessRenderer(ctx, 640, 360, tier=ARGS.tier)
r.load_scene(sc)
acc = {}


def wrap(obj, name, key):
    f = getattr(obj, name)

    def w(*a, **k):
        t = time.perf_counter()
        out = f(*a, **k)
        acc[key] = acc.get(key, 0.0) + time.perf_counter() - t
        return out
    setattr(obj, name, w)


plants = None
for p in r.passes:
    if p.name == 'veg_pre':
        wrap(p, '_run', 'pre')
    if p.name == 'veg_plants':
        wrap(p, '_run', 'plants')
        plants = p
cls = type(plants)
f0 = cls.shadow_casters


def sc_w(self, *a, **k):
    t = time.perf_counter()
    out = f0(self, *a, **k)
    acc['shadow'] = acc.get('shadow', 0.0) + time.perf_counter() - t
    return out


cls.shadow_casters = sc_w
cx, cy = 400.0, 300.0


def cam(k, orbit):
    a = (k * 0.02 if orbit else 0.0) + 0.6
    return (cx + math.cos(a) * 1300, cy + math.sin(a) * 1300 - 200, 260.0), (cx, cy, 80.0)


N = ARGS.frames
res = {}
for mode in ('static', 'orbit'):
    for k in range(10):
        e, t = cam(k, mode == 'orbit')
        fr = r.make_frame(eye=e, target=t, hour=16.0, t=k / 30.0, stage=ARGS.stage)
        fr.frame_index = k
        r.render(fr)
    acc.clear()
    up0 = plants.uploads
    for k in range(N):
        e, t = cam(k + 10, mode == 'orbit')
        fr = r.make_frame(eye=e, target=t, hour=16.0, t=(k + 10) / 30.0, stage=ARGS.stage)
        fr.frame_index = k + 10
        r.render(fr)
    res[mode] = {k: round(v / N * 1000, 4) for k, v in acc.items()}
    res[mode]['total_ms'] = round(sum(acc.values()) / N * 1000, 4)
    res[mode]['uploads_per_frame'] = round((plants.uploads - up0) / N, 3)
    res[mode]['drawn'] = dict(plants.drawn)
print('VEGPROF ' + json.dumps({'repo': REPO, 'plan': ARGS.plan, 'tier': ARGS.tier, 'stage': ARGS.stage,
                               'frames': N, 'gl': ctx.info.get('GL_RENDERER', ''), **res}), flush=True)
r.release()
ctx.release()
_guard.release_gpu_lock()
print('DONE', flush=True)
