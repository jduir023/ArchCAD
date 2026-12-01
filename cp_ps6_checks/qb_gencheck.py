"""QB gen-plans check (qb-rend-veg): CQ's yard placement rules (tests/test_cq_rend_general.check)
over read-only copies of a folder of gen-*.acad plans, at several tiers.  CPU only (no GPU, so
no F:\\ArchCAD-gpu.lock).

Isolation exactly as live_ps6.py, before any Qt import that touches settings and before
load_plan: _iso.isolate() redirects USERPROFILE, HOME, LOCALAPPDATA, APPDATA, TEMP and TMP into
.cp_scratch/iso/<tag>; _guard.pre_qt() installs tests/_iso_settings.py (every QSettings form ->
INI, never the registry) and fails unless the env is outside the real profile; after the
QApplication, _guard.post_qapp() and _iso.assert_isolated() check the Qt locations and QSettings
again before the MainWindow exists.  The source plans are hashed before and after (must match).

    .venv-rend\\Scripts\\python.exe cp_ps6_checks\\qb_gencheck.py --plans <dir> [--tiers medium,high,ultra]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _iso  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--plans', required=True, help='folder with gen-*.acad (read only, never modified)')
ap.add_argument('--tiers', default='medium,high,ultra')
ARGS = ap.parse_args()
TAG = 'qb-gencheck'
SRC = Path(ARGS.plans).resolve()

import _guard  # noqa: E402  (hard isolation guard)
ROOT = _iso.isolate(TAG)
_guard.pre_qt(ROOT)   # QSettings -> INI (tests/_iso_settings.py), env not in the real profile
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
_iso.use_tree()


def _hashes(paths):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


src = sorted(SRC.glob('gen-*.acad'))
before = _hashes(src)
work = Path(ROOT) / 'plans'
work.mkdir(parents=True, exist_ok=True)
copies = []
for p in src:
    q = work / p.name
    shutil.copyfile(p, q)
    copies.append(q)

from tests._offscreen import app as _app  # noqa: E402  (first QApplication, after the guard)
APP = _app()
_guard.post_qapp(APP, ROOT)   # hard-fail: Qt locations / QSettings in the real profile or HKCU
_iso.assert_isolated(APP)

import tests.test_cq_rend_general as G  # noqa: E402
from tests._general_plans import PLANS, plan_opts  # noqa: E402

bad = 0
for q in copies:
    name = q.stem[4:]
    faces, _o = G.load_plan('fixture:' + str(q))
    opts = plan_opts(name) if name in PLANS else {}
    for tier in [t for t in ARGS.tiers.split(',') if t]:
        fails, info = G.check(faces, opts, tier=tier)
        bad += bool(fails)
        print('ROW ' + json.dumps({'plan': q.name, 'tier': tier, 'fails': fails[:4], 'beds': info.get('beds'),
                                   'plants': info.get('plants'), 'ac': 'ac' in (info.get('props') or [])}), flush=True)
after = _hashes(src)
print('SOURCE_UNCHANGED', before == after, flush=True)
print('DONE plans=%d failing_rows=%d' % (len(copies), bad), flush=True)
sys.exit(0 if before == after else 2)
