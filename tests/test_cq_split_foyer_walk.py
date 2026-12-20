
"""Regression tests for Wren Walk #32 - Split-Foyer Bi-Level.

Walk #32 on 1a27394:
1. On the 2-story gable (1.5 ft overhang) with a protruding front split foyer,
   the front eave-corner downspouts hung at the soffit line set by the
   protruding foyer (~37 in out in the yard from the recessed front wall) and
   only had the short leader out to the gutter. Each downspout shaft now goes
   back to the exterior wall face directly behind it, with a leader out to
   the gutter.
2. Building > Stone accent "Lower-level stone" only dressed exposed basement
   walls, so on Concrete Pad (Slab) nothing showed. With no exposed basement
   walls it now draws a 3 ft stone band on the ground-floor outside walls.

Also bundles Preset #31 "Split-Foyer Bi-Level"
(assets/presets/split-foyer-bilevel.acad).
"""
from __future__ import annotations

import hashlib
import json
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "split-foyer-bilevel.acad"
PRESET_SHA256 = "9055983D5FA9F5327BABD886A04611EF3CEFCBE39D0FE379E6342F5AC748F90B"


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


def _faces(win, preset, rich=None):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    assert win._open_preset(preset)
    if rich is None:
        win._act_show_3d()
        for _ in range(5):
            app.processEvents()
        dlg = win._viewer3d_dialog
        try:
            return list(dlg._view._faces)
        finally:
            dlg.close()
    return list(win._build_3d_faces(rich=rich)[0])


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
    import scene3d
    sc = scene3d.build_scene(faces, mode="exterior")
    out = []
    for m in sc.meshes:
        if m.part != "gutter":
            continue
        for P in _components(m):
            if P[:, 1].max() - P[:, 1].min() < 40.0:
                continue
            foot = P[P[:, 1] < P[:, 1].min() + 1.0]
            top = P[P[:, 1] > P[:, 1].max() - 3.5]
            out.append({
                "foot": (foot[:, 0].min(), foot[:, 0].max(), foot[:, 2].min(), foot[:, 2].max()),
                "top": (top[:, 0].min(), top[:, 0].max(), top[:, 2].min(), top[:, 2].max()),
            })
    return out


def _wall_lines(faces):
    segs = []
    for f in faces:
        if f.get("m") != "wall_ext" or f.get("side") not in ("ext", None):
            continue
        if f.get("part") == "lower_stone":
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


# -- Preset #31 ---------------------------------------------------------------

def test_preset_31_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 10804
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Split-Foyer Bi-Level", "split-foyer-bilevel.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) == 38, names
    assert "Split-Foyer Bi-Level" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Split-Foyer Bi-Level", "split-foyer-bilevel.acad") in pairs
    assert len(pairs) == 38


def test_preset_31_opens_unsaved_as_split_foyer_bilevel(win, monkeypatch):
    calls = []
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: calls.append(a))
    assert win._open_preset("split-foyer-bilevel.acad")
    assert win._canvas.project_path is None
    assert not calls
    est = json.loads(PRESET_PATH.read_text(encoding="utf-8"))["estimator"]
    assert est["building_type_label"] == "House - Two Story"
    assert est["foundation_label"] == "Concrete Pad (Slab)"
    assert est["stick_roof_style"] == "gable"
    assert est["stone_accent"] == "lower"
    assert win._plan_bldg_get("stone_accent") == "lower"


# -- bug 1: downspouts on a stepped footprint hug the wall behind them --------

def test_b1_split_foyer_downspouts_hug_the_recessed_front_wall(win):
    faces = _faces(win, "split-foyer-bilevel.acad")
    walls = [f for f in faces if f.get("m") == "wall_ext" and f.get("part") != "lower_stone"]
    # Recessed front wall of the main body vs the protruding foyer front.
    front_main = 145.75
    foyer_front = 181.75
    assert max(p[1] for f in walls for p in f["v"]) == pytest.approx(foyer_front, abs=0.1)
    fas = [f for f in faces if f.get("m") == "fascia"]
    fy1 = max(p[1] for f in fas for p in f["v"])

    spouts = _downspouts(faces)
    assert len(spouts) == 4, len(spouts)
    segs = _wall_lines(faces)
    front = [s for s in spouts if s["foot"][2] > 0.0]
    assert len(front) == 2
    for s in spouts:
        gap = _gap_to_wall(s["foot"], segs)
        assert gap == pytest.approx(1.0, abs=0.26), (
            f"downspout foot {s['foot']} is {gap:.2f} in off the wall")
    for s in front:
        x0, x1, y0, y1 = s["foot"]
        # On the recessed front wall line, not out at the foyer / eave line.
        assert y0 == pytest.approx(front_main + 1.0, abs=0.3), s["foot"]
        assert y1 < foyer_front - 24.0
        assert y1 < fy1 - 40.0
        # Leader from the shaft out to the gutter at the front eave.
        tx0, tx1, ty0, ty1 = s["top"]
        assert ty1 - ty0 >= 40.0, s["top"]
        assert ty0 <= y0 + 0.01 and abs(ty1 - fy1) <= 4.0, s["top"]


@pytest.mark.parametrize("preset,count", [
    ("spanish-mission-villa.acad", 8),
    ("prairie-hip-ranch.acad", None),
    ("carriage-house-adu.acad", 4),
    ("timber-mountain-lodge.acad", None),
])
def test_b1_other_presets_downspouts_stay_at_the_wall(win, preset, count):
    if not (ROOT / "assets" / "presets" / preset).is_file():
        pytest.skip(preset)
    faces = _faces(win, preset)
    spouts = _downspouts(faces)
    assert spouts
    if count is not None:
        assert len(spouts) == count, len(spouts)
    segs = _wall_lines(faces)
    gaps = [_gap_to_wall(s["foot"], segs) for s in spouts]
    if preset == "prairie-hip-ranch.acad":
        # Prairie Hip Ranch (3D window faces): downspout foot gaps to the
        # nearest wall, identical on 1a27394 and after this batch.
        got = sorted(round(float(g), 2) for g in gaps)
        assert len(got) == 24, got
        assert sum(1 for g in got if g <= 4.6) == 21, got
        assert [g for g in got if g > 4.6] == [16.25, 28.75, 40.5], got
        return
    for s, gap in zip(spouts, gaps):
        assert 0.5 <= gap <= 4.0, (preset, s["foot"], gap)


# -- bug 2: Lower-level stone band on the ground floor (slab) -----------------

def _stone(faces):
    return [f for f in faces if f.get("part") == "lower_stone"]


@pytest.mark.parametrize("rich", [False, True])
def test_b2_lower_level_stone_band_on_ground_floor_walls(win, rich):
    faces = _faces(win, "split-foyer-bilevel.acad", rich=rich)
    st = _stone(faces)
    assert st, "Lower-level stone band missing"
    for f in st:
        zs = [p[2] for p in f["v"]]
        assert min(zs) >= -0.01 and max(zs) <= 36.01
        fin = f.get("finish") or {}
        assert fin.get("wainscot_material") == "stone_veneer"
        assert fin.get("lower_stone_band")
        assert f.get("rgb")
    # Proud of the siding face (wall faces at +-217.75 / 205.75, -145.75, 181.75),
    # clear of it (no z-fighting) and not floating away from it.
    xs = [p[0] for f in st for p in f["v"]]
    ys = [p[1] for f in st for p in f["v"]]
    assert min(xs) == pytest.approx(-217.75 - 1.25, abs=0.05)
    assert max(xs) == pytest.approx(205.75 + 1.25, abs=0.05)
    assert min(ys) == pytest.approx(-145.75 - 1.25, abs=0.05)
    assert max(ys) == pytest.approx(181.75 + 1.25, abs=0.05)
    # Garage door opening (9 ft, front-left wall y=145.75) stays clear.
    for f in st:
        vs = f["v"]
        if min(p[1] for p in vs) > 145.8 and max(p[1] for p in vs) < 147.1:
            cx = (min(p[0] for p in vs) + max(p[0] for p in vs)) / 2.0
            assert not (-180.0 < cx < -84.0), "stone band across the garage door"


def test_b2_lower_level_stone_band_is_stone_in_quick_3d(win):
    import scene3d
    faces = _faces(win, "split-foyer-bilevel.acad", rich=True)
    sc = scene3d.build_scene(faces, mode="exterior")
    mats = [m.material for m in sc.meshes if m.part == "wainscot"]
    assert any(k.startswith("wain:stone_veneer") for k in mats), mats


def test_b2_no_stone_band_when_accent_is_off(win):
    assert win._open_preset("split-foyer-bilevel.acad")
    win._plan_bldg_set("stone_accent", None)
    for rich in (False, True):
        faces = win._build_3d_faces(rich=rich)[0]
        assert not _stone(faces)



