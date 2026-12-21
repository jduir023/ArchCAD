
"""Regression tests for Wren Walk #31 - Two-Story Spanish Mission Stucco Villa.

Walk #31 on 387b933: on the two-story Hip roof with a 2 ft (24 in) eave
overhang the corner downspouts dropped straight down from the outer corner of
the overhang, ~24 in out in mid-air from the stucco wall corners. A hip roof
builds no eave soffit, so scene3d found no wall line and hung the downspouts at
the fascia. Hip eaves now take the wall line from the exterior wall behind the
fascia, so each downspout runs down the wall corner with a leader back out to
the gutter (as on the plain gable).

Also bundles Preset #30 "Spanish Mission Stucco Villa"
(assets/presets/spanish-mission-villa.acad) and covers the optional
DENNCAD_SETTINGS_INI QSettings isolation (main.apply_settings_ini_override).
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import subprocess
import sys

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "spanish-mission-villa.acad"
PRESET_SHA256 = "D71B9483B890D287CB8EA12623DCACFB9EC79B63FDD770A065AC213DA97847BE"
GABLE_PRESET = "carriage-house-adu.acad"     # plain gable, 1.5 ft overhang, soffit-based setback


@pytest.fixture
def win(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "ini"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: None)
    w = mainwindow.MainWindow()
    yield w
    w.close()


def _faces(win, preset):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    assert win._open_preset(preset)
    win._act_show_3d()
    for _ in range(5):
        app.processEvents()
    dlg = win._viewer3d_dialog
    try:
        return list(dlg._view._faces)
    finally:
        dlg.close()


def _components(mesh):
    import numpy as np
    A = np.asarray(mesh.verts)[:, 0:3].astype(float)      # Quick 3D: (x, height, plan y)
    idx = np.asarray(mesh.index).reshape(-1, 3)
    n = len(A)
    par = list(range(n))

    def f(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    pos = {}
    for i, p in enumerate(A):
        k = tuple(np.round(p, 2))
        if k in pos:
            par[f(i)] = f(pos[k])
        else:
            pos[k] = i
    for t in idx:
        par[f(t[0])] = f(t[1])
        par[f(t[1])] = f(t[2])
    comps = {}
    for i in range(n):
        comps.setdefault(f(i), []).append(i)
    return [A[ids] for ids in comps.values()]


def _downspouts(faces):
    """[{foot: (x0, x1, y0, y1), top: (x0, x1, y0, y1)}] for every downspout."""
    import scene3d
    sc = scene3d.build_scene(faces, mode="exterior")
    out = []
    for m in sc.meshes:
        if m.part != "gutter":
            continue
        for P in _components(m):
            if P[:, 1].max() - P[:, 1].min() < 40.0:
                continue                                   # gutter run, not a downspout
            foot = P[P[:, 1] < P[:, 1].min() + 1.0]
            top = P[P[:, 1] > P[:, 1].max() - 3.5]
            out.append({
                "foot": (foot[:, 0].min(), foot[:, 0].max(), foot[:, 2].min(), foot[:, 2].max()),
                "top": (top[:, 0].min(), top[:, 0].max(), top[:, 2].min(), top[:, 2].max()),
            })
    return out


def _wall_lines(faces):
    """Plan segments of vertical exterior wall faces: ('x', x, y0, y1) or ('y', y, x0, x1)."""
    segs = []
    for f in faces:
        if f.get("m") != "wall_ext" or f.get("side") not in ("ext", None):
            continue
        vs = f["v"]
        if max(p[2] for p in vs) - min(p[2] for p in vs) < 6.0 or max(p[2] for p in vs) < 60.0:
            continue
        xs = [p[0] for p in vs]
        ys = [p[1] for p in vs]
        if max(xs) - min(xs) < 1.0:
            segs.append(("x", sum(xs) / len(xs), min(ys), max(ys)))
        elif max(ys) - min(ys) < 1.0:
            segs.append(("y", sum(ys) / len(ys), min(xs), max(xs)))
    return segs


def _gap_to_wall(rect, segs):
    x0, x1, y0, y1 = rect
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    best = float("inf")
    for axis, c, a, b in segs:
        if axis == "x" and a - 1.0 <= cy <= b + 1.0:
            best = min(best, max(x0 - c, c - x1, 0.0))
        elif axis == "y" and a - 1.0 <= cx <= b + 1.0:
            best = min(best, max(y0 - c, c - y1, 0.0))
    return best


# -- Preset #30 ---------------------------------------------------------------

def test_preset_30_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 10207
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Spanish Mission Stucco Villa", "spanish-mission-villa.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) == 43, names
    assert "Spanish Mission Stucco Villa" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Spanish Mission Stucco Villa", "spanish-mission-villa.acad") in pairs
    assert len(pairs) == 43


def test_preset_30_opens_unsaved_as_two_story_hip_villa(win, monkeypatch):
    calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: calls.append(a))
    assert win._open_preset("spanish-mission-villa.acad")
    assert win._canvas.project_path is None
    assert not calls
    raw = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    est = raw["estimator"]
    assert est["building_type_label"] == "House - Two Story"
    assert est["rafter_overhang_ft"] == 2.0
    faces = _faces(win, "spanish-mission-villa.acad")
    assert faces
    assert not any(f.get("m") == "soffit" for f in faces), "hip roof: no eave soffit"


# -- bug 1: hip corner downspouts hug the wall corners ------------------------

def test_b1_spanish_mission_hip_downspouts_run_down_the_wall_corners(win):
    faces = _faces(win, "spanish-mission-villa.acad")
    walls = [f for f in faces if f.get("m") == "wall_ext"]
    wx0 = min(p[0] for f in walls for p in f["v"])
    wx1 = max(p[0] for f in walls for p in f["v"])
    wy0 = min(p[1] for f in walls for p in f["v"])
    wy1 = max(p[1] for f in walls for p in f["v"])
    fas = [f for f in faces if f.get("m") == "fascia"]
    fx0 = min(p[0] for f in fas for p in f["v"])
    fy0 = min(p[1] for f in fas for p in f["v"])
    fx1 = max(p[0] for f in fas for p in f["v"])
    fy1 = max(p[1] for f in fas for p in f["v"])
    # 2 ft overhang: the hip fascia / gutter sits ~22 in outside the stucco face.
    assert wx0 - fx0 > 20.0 and wy0 - fy0 > 20.0

    spouts = _downspouts(faces)
    assert len(spouts) == 8, len(spouts)
    segs = _wall_lines(faces)
    for s in spouts:
        x0, x1, y0, y1 = s["foot"]
        gap = _gap_to_wall(s["foot"], segs)
        assert 1.0 <= gap <= 4.0, f"downspout foot {s['foot']} is {gap:.2f} in off the wall"
        # Not out at the eave edge: the shaft is well inside the fascia line.
        assert x0 > fx0 + 12.0 and y0 > fy0 + 12.0, s["foot"]
        # Near a house corner (within ~12 in along the wall).
        near_x = min(abs(x0 - wx0), abs(x1 - wx1)) <= 12.0
        near_y = min(abs(y0 - wy0), abs(y1 - wy1)) <= 12.0
        assert near_x or near_y, s["foot"]
        # Leader / soffit-offset segment: the top of the downspout reaches from
        # the wall-hugging shaft back out to the gutter at the eave edge.
        tx0, tx1, ty0, ty1 = s["top"]
        reach = max(tx1 - tx0, ty1 - ty0)
        assert reach >= 18.0, f"no return leader from the gutter to the shaft: top {s['top']}"
        assert tx0 <= x0 + 0.01 and tx1 >= x1 - 0.01 and ty0 <= y0 + 0.01 and ty1 >= y1 - 0.01
        # Outer end of the leader sits at (just past) one of the fascia / gutter lines.
        ends = (abs(tx0 - fx0), abs(tx1 - fx1), abs(ty0 - fy0), abs(ty1 - fy1))
        assert min(ends) <= 4.0, f"leader does not reach the gutter: {s['top']}"


def test_b1_gable_preset_downspouts_unchanged_at_the_wall(win):
    faces = _faces(win, GABLE_PRESET)
    spouts = _downspouts(faces)
    assert len(spouts) == 4, len(spouts)
    segs = _wall_lines(faces)
    for s in spouts:
        gap = _gap_to_wall(s["foot"], segs)
        assert gap == pytest.approx(1.0, abs=0.26), (s["foot"], gap)
        tx0, tx1, ty0, ty1 = s["top"]
        assert max(tx1 - tx0, ty1 - ty0) >= 12.0, s["top"]


# -- optional DENNCAD_SETTINGS_INI isolation ----------------------------------

_PROBE = r"""
import json, os, sys
sys.path.insert(0, sys.argv[1])
import main
from PySide6.QtCore import QSettings
import store_license
s = QSettings()
r = store_license._review_settings()
print(json.dumps({"fmt": int(s.format().value), "file": s.fileName(),
                  "rfmt": int(r.format().value), "rfile": r.fileName(),
                  "dir": str(main.settings_ini_dir())}))
"""


def _run_probe(tmp_path, env_value):
    script = tmp_path / "probe_settings.py"
    script.write_text(_PROBE, encoding="utf-8")
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env.pop("DENNCAD_RENDERER", None)
    if env_value is None:
        env.pop("DENNCAD_SETTINGS_INI", None)
    else:
        env["DENNCAD_SETTINGS_INI"] = str(env_value)
    cp = subprocess.run([sys.executable, str(script), str(ROOT)], env=env, cwd=str(ROOT),
                        capture_output=True, text=True, timeout=180)
    assert cp.returncode == 0, cp.stderr
    return json.loads(cp.stdout.strip().splitlines()[-1])


def test_settings_ini_env_isolates_qsettings(tmp_path):
    from PySide6.QtCore import QSettings
    ini_dir = tmp_path / "walk_settings"
    res = _run_probe(tmp_path, ini_dir)
    assert ini_dir.is_dir()
    assert res["fmt"] == QSettings.Format.IniFormat.value
    assert res["rfmt"] == QSettings.Format.IniFormat.value
    assert pathlib.Path(res["file"]).resolve().is_relative_to(ini_dir.resolve()), res
    assert pathlib.Path(res["rfile"]).resolve().is_relative_to(ini_dir.resolve()), res
    assert "\\registry\\" not in res["file"].lower() and "\\registry\\" not in res["rfile"].lower()


def test_settings_ini_env_accepts_ini_file_path(tmp_path):
    ini_dir = tmp_path / "walk_ini"
    res = _run_probe(tmp_path, ini_dir / "DennCad.ini")
    assert ini_dir.is_dir()
    assert pathlib.Path(res["file"]).resolve().is_relative_to(ini_dir.resolve()), res


def test_settings_ini_env_unset_keeps_default_format(tmp_path):
    res = _run_probe(tmp_path, None)
    assert res["dir"] == "None"
    res2 = _run_probe(tmp_path, "   ")
    assert res2["dir"] == "None"
    assert res["fmt"] == res2["fmt"]
