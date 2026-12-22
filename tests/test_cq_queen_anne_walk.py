"""Regression tests for Wren Walk #35 - Queen Anne Victorian.

Walk #35 on 6f671f3 found two HIGH roof bugs on the two-story Queen Anne
Victorian (9 ft walls, 8/12 Hip, 18 in overhang, asymmetric L footprint with a
1-story 6 ft x 10 ft east sun bay at x 120..192, y -72..48):
1. A slot in the front hip slope where the main wing meets the recessed east
   wing: the Hip was solved from the Story-1 rooms (L + sun bay), and the bay
   bent the straight skeleton so neighbouring roof planes met in plan at
   different heights (vertical gaps up to ~32 in).
2. The sun bay had no Story-1 roof; the upper Hip roof ran over it at the
   2nd-story plate.
The upper Hip is now solved from the top-story rooms, and each 1-story
projection gets its own Hip at the Story-1 plate, cut at the upper-story wall.

Also bundles Preset #34 "Queen Anne Victorian" (assets/presets/queen-anne-victorian.acad,
Wren's bytes unchanged).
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
PRESET_PATH = ROOT / "assets" / "presets" / "queen-anne-victorian.acad"
PRESET_SHA256 = "EE6D5EC0B5945F94E2A35BAC733E4BE85CB42A86EE8FC185309636EC988846B8"

# sun bay (inches)
BAY = (120.0, -72.0, 192.0, 48.0)
STORY1_PLATE = 108.0


@pytest.fixture
def win(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "ini"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: None)
    w = mainwindow.MainWindow()
    w._confirm_save_discard_cancel = lambda *a, **k: True
    yield w
    w.close()


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance()


def _faces(win, style="hip"):
    assert win._canvas.open_project(str(PRESET_PATH), as_template=True)
    _app().processEvents()
    return win._build_3d_faces(style, rich=True)[0]


def _hits(faces, x, y, pred):
    out = []
    for f in faces:
        if not pred(f):
            continue
        vs = f["v"]
        for k in range(1, len(vs) - 1):
            a, b, c = vs[0], vs[k], vs[k + 1]
            d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            if abs(d) < 1e-9:
                continue
            l1 = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / d
            l2 = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / d
            l3 = 1 - l1 - l2
            if l1 >= -1e-7 and l2 >= -1e-7 and l3 >= -1e-7:
                out.append(l1 * a[2] + l2 * b[2] + l3 * c[2])
    return out


def _z_on_boundary(vs, x, y):
    n = len(vs)
    for k in range(n):
        a, b = vs[k], vs[(k + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        if L2 < 1e-9:
            continue
        t = ((x - a[0]) * dx + (y - a[1]) * dy) / L2
        if t < -1e-6 or t > 1 + 1e-6:
            continue
        if abs(a[0] + t * dx - x) < 0.05 and abs(a[1] + t * dy - y) < 0.05:
            return a[2] + t * (b[2] - a[2])
    return None


def _edge_mismatches(roofs, tol=0.5):
    """Points where two roof faces share a plan edge but not its height."""
    bad = []
    for i, f in enumerate(roofs):
        vs = f["v"]
        n = len(vs)
        for k in range(n):
            a, b = vs[k], vs[(k + 1) % n]
            L = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
            if L < 1.0:
                continue
            steps = int(L / 2)
            for s in range(1, steps):
                t = s / steps
                x, y, z = (a[q] + t * (b[q] - a[q]) for q in range(3))
                for j, g in enumerate(roofs):
                    if j == i:
                        continue
                    zz = _z_on_boundary(g["v"], x, y)
                    if zz is not None and abs(zz - z) > tol:
                        bad.append((round(x, 1), round(y, 1), round(z, 1), round(zz, 1)))
    return bad


# -- Preset #34 ---------------------------------------------------------------

def test_preset_34_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 9428
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Queen Anne Victorian", "queen-anne-victorian.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) == 55, names
    assert "Queen Anne Victorian" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Queen Anne Victorian", "queen-anne-victorian.acad") in pairs
    assert len(pairs) == 55


def test_preset_34_opens(win):
    assert win._open_preset("queen-anne-victorian.acad")
    _app().processEvents()
    items = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    assert items["estimator"]["roof_style_3d"] == "hip"
    dicts = [it.to_dict() for it in win._canvas.scene().items() if hasattr(it, "to_dict")]
    rooms = [d for d in dicts if d.get("type") == "room"]
    assert any(d.get("_story") == 2 for d in rooms)
    bay = [d for d in rooms if abs(float(d["x"]) - 120.0) < 0.1 and abs(float(d["w"]) - 72.0) < 0.1
           and d.get("_story", 1) == 1]
    assert bay, "east sun bay room"


# -- Bug 1: front hip slope closed ---------------------------------------------

def test_bug1_upper_hip_planes_meet_at_same_height(win):
    faces = _faces(win)
    upper = [f for f in faces if f.get("m") == "roof" and int(f.get("lift") or 0) == 3]
    assert len(upper) >= 6
    bad = _edge_mismatches(upper)
    assert not bad, bad[:10]


def test_bug1_front_hip_slope_has_no_opening(win):
    faces = _faces(win)
    upper = lambda f: f.get("m") == "roof" and int(f.get("lift") or 0) == 3
    # Story-2 roof outline with the 18 in overhang: L, x -186..138, y -162..138,
    # minus the recessed front-east corner x > 18, y > 90.
    missing = []
    y = -159.0
    while y < 138.0:
        x = -183.0
        while x < 138.0:
            inside = not (x > 18.0 and y > 90.0)
            if inside and not _hits(faces, x + 0.37, y + 0.41, upper):
                missing.append((x, y))
            x += 6.0
        y += 6.0
    assert not missing, missing[:10]
    # the front slope of the main wing (y 24..138) is one continuous surface:
    # neighbouring samples 3 in apart never jump in height
    jumps = []
    for x in range(-180, 18, 3):
        prev = None
        yy = 30.0
        while yy < 136.0:
            zs = _hits(faces, x + 0.5, yy, upper)
            z = max(zs) if zs else None
            if prev is not None and z is not None and abs(z - prev) > 3.0 * (8.0 / 12.0) + 0.5:
                jumps.append((x, yy, prev, z))
            prev = z
            yy += 3.0
    assert not jumps, jumps[:10]


# -- Bug 2: sun bay roof ---------------------------------------------------------

def test_bug2_sun_bay_has_story1_roof(win):
    faces = _faces(win)
    low = [f for f in faces if f.get("m") == "roof" and int(f.get("lift") or 0) == 2]
    assert low, "sun bay needs a Story-1 roof"
    missing = []
    x = BAY[0] + 3.0
    while x < BAY[2]:
        y = BAY[1] + 3.0
        while y < BAY[3]:
            zs = _hits(low, x, y, lambda f: True)
            if not zs or max(zs) < 100.0 or max(zs) > STORY1_PLATE + 48.0:
                missing.append((x, y, zs))
            y += 6.0
        x += 6.0
    assert not missing, missing[:10]
    # nothing of the upper roof covers the bay beyond the upper eave overhang (x 138)
    upper = lambda f: f.get("m") == "roof" and int(f.get("lift") or 0) == 3
    assert not _hits(faces, 160.0, -12.0, upper)
    assert not _hits(faces, 185.0, 30.0, upper)


def test_bug2_sun_bay_roof_ties_into_upper_wall(win):
    faces = _faces(win)
    low = [f for f in faces if f.get("m") in ("roof", "fascia") and int(f.get("lift") or 0) == 2]
    # the lower roof stops at the Story-2 east wall x = 120 (no overhang inside)
    assert min(v[0] for f in low for v in f["v"]) >= 120.0 - 0.1
    # where it meets that wall the roof is at the Story-1 plate (108), not the eave
    zs = _hits(low, 120.5, -12.0, lambda f: f.get("m") == "roof")
    assert zs and abs(max(zs) - STORY1_PLATE) < 1.0, zs
    # ridge of the bay hip: 36 in half-span at 8/12 = +24 in over the plate
    top = max(v[2] for f in low if f.get("m") == "roof" for v in f["v"])
    assert abs(top - (STORY1_PLATE + 24.0)) < 1.0, top
    # lower roof framing sits under the bay roof, none left at the upper plate over it
    fr = [f for f in faces if f.get("m") == "roof_frame"
          and min(v[0] for v in f["v"]) > 140.0]
    assert fr, "bay roof framing"
    assert max(v[2] for f in fr for v in f["v"]) < 150.0


def test_bug2_no_upper_hip_posts_needed_over_bay(win):
    faces = _faces(win)
    # no roof face at the upper eave height (204) over the outer part of the bay
    high = [f for f in faces if f.get("m") == "roof"
            and min(v[0] for v in f["v"]) > 140.0 and min(v[2] for v in f["v"]) > 150.0]
    assert not high
