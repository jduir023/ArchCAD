"""Regression tests for Wren Walk #33 - Wrap-Around Porch Farmhouse.

Walk #33 on fde0cee:
1. Fixtures / symbol windows / symbol doors placed from the Elements panel
   while the Floor switcher was on the 2nd floor saved no _story / elev_in, so
   they defaulted to the 1st floor and never showed on the Story-2 walls in 3D.
   They now get the active floor stamped like rooms, decks and walls.
2. The Front Covered Deck and Left Side Covered Deck of the L-shaped
   wrap-around porch share the seam x = -168, y = 144..240. The front deck drew
   its railing (and its stair flight) across that seam, and the two awning
   roofs met with a step in the corner square. The shared seam is now open
   (railing and the stair onto the other deck left off) and the awnings are
   mitred on the 45-degree line from the inside corner.

Also bundles Preset #32 "Wrap-Around Porch Farmhouse"
(assets/presets/wrap-around-porch-farmhouse.acad, Wren's bytes unchanged: its
Story-2 fixtures were saved before bug 1 was fixed and carry no _story).
"""
from __future__ import annotations

import hashlib
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_PATH = ROOT / "assets" / "presets" / "wrap-around-porch-farmhouse.acad"
PRESET_SHA256 = "C8740033C37564B1E5F9B5E99DEEAE292E17D3A3518DA7C6E7F6050D68828971"


@pytest.fixture
def win(tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "ini"))
    monkeypatch.setattr(canvas_mod, "remember_file_dir", lambda *a, **k: None)
    w = mainwindow.MainWindow()
    # Placing fixtures marks the plan modified; never block close on the save prompt.
    w._confirm_save_discard_cancel = lambda *a, **k: True
    w.resize(1400, 900)
    w.show()
    yield w
    w.close()


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance()


def _open(win):
    assert win._open_preset("wrap-around-porch-farmhouse.acad")
    _app().processEvents()
    cv = win._canvas
    cv.fitInView(cv.scene().itemsBoundingRect(), __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.AspectRatioMode.KeepAspectRatio)
    _app().processEvents()
    return cv


def _faces(win, rich):
    return list(win._build_3d_faces(rich=rich)[0])


def _bb(f):
    vs = f["v"]
    xs = [v[0] for v in vs]
    ys = [v[1] for v in vs]
    zs = [v[2] for v in vs]
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def _click(cv, x, y):
    from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    L, NB = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    vp = cv.mapFromScene(QPointF(x, y))

    def ev(typ, button, buttons):
        p = QPointF(vp)
        g = QPointF(cv.viewport().mapToGlobal(QPoint(int(p.x()), int(p.y()))))
        return QMouseEvent(typ, p, g, button, buttons, Qt.KeyboardModifier.NoModifier)

    cv.mousePressEvent(ev(QEvent.Type.MouseButtonPress, L, L))
    cv.mouseReleaseEvent(ev(QEvent.Type.MouseButtonRelease, L, NB))
    _app().processEvents()


def _place_fixture(win, key, x, y):
    from fixtures import FixtureItem
    cv = win._canvas
    before = {id(i) for i in cv.scene().items()}
    cv._fixture_type = key
    cv.set_tool(canvas_mod.TOOL_FIXTURE)
    _click(cv, x, y)
    new = [i for i in cv.scene().items() if id(i) not in before and isinstance(i, FixtureItem)]
    assert len(new) == 1, (key, len(new))
    return new[0]


# -- Preset #32 ---------------------------------------------------------------

def test_preset_32_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 10237
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("Wrap-Around Porch Farmhouse", "wrap-around-porch-farmhouse.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) == 50, names
    assert "Wrap-Around Porch Farmhouse" in names
    pairs = [(a.text(), a.data()) for a in win._house_presets_menu.actions()]
    assert ("Wrap-Around Porch Farmhouse", "wrap-around-porch-farmhouse.acad") in pairs
    assert len(pairs) == 50


def test_preset_32_opens(win):
    cv = _open(win)
    dicts = [it.to_dict() for it in cv.scene().items() if hasattr(it, "to_dict")]
    decks = [d for d in dicts if d.get("kind") == "Deck"]
    assert len(decks) == 2
    assert sum(1 for d in dicts if d.get("_story") == 2 and d.get("type") == "room") == 4


# -- bug 1: Story-2 fixtures / openings ---------------------------------------

def test_bug1_story2_fixtures_get_story_and_elevation(win):
    from fixtures import FixtureItem
    cv = _open(win)
    win._set_work_floor(2)
    _app().processEvents()
    assert cv._elev_story == 2 and float(cv._elev_floor_in) == 96.0
    placed = {
        "w_dh_24": _place_fixture(win, "w_dh_24", -84.0, 144.0),
        "d_single_24": _place_fixture(win, "d_single_24", -108.0, 0.0),
        "toilet": _place_fixture(win, "toilet", 24.0, -100.0),
    }
    for key, it in placed.items():
        d = it.to_dict()
        assert d.get("_story") == 2, (key, d)
        assert d.get("elev_in") == 96.0, (key, d)
    # save / reload keeps the floor
    again = FixtureItem.from_dict(placed["toilet"].to_dict())
    assert again.story == 2 and again.elev_in == 96.0


def test_bug1_story1_fixtures_unchanged(win):
    cv = _open(win)
    win._set_work_floor(1)
    _app().processEvents()
    it = _place_fixture(win, "toilet", 24.0, -100.0)
    d = it.to_dict()
    assert "_story" not in d and "elev_in" not in d, d


def _zr(faces, mat, x0, x1, y0, y1):
    zs = []
    for f in faces:
        if f.get("m") != mat:
            continue
        b = _bb(f)
        cx, cy = (b[0] + b[1]) / 2.0, (b[2] + b[3]) / 2.0
        if x0 < cx < x1 and y0 < cy < y1:
            zs += [b[4], b[5]]
    return (min(zs), max(zs)) if zs else None


STORY2_IDS = ("1d9c4570", "f0ce3fac", "b144f297")   # rear window, full-bath WC, interior door


def _tag_story2(win):
    from fixtures import FixtureItem
    n = 0
    for it in win._canvas.scene().items():
        if isinstance(it, FixtureItem) and it.item_id[:8] in STORY2_IDS:
            it.story = 2
            it.elev_in = 96.0
            n += 1
    return n


@pytest.mark.parametrize("rich", [True, False])
def test_bug1_story2_fixtures_render_at_story2_height(win, rich):
    _open(win)
    saved = _faces(win, rich)
    assert _zr(saved, "plumb", 20, 46, -122, -88)[0] == pytest.approx(0.0, abs=0.5)
    assert _tag_story2(win) == 3
    faces = _faces(win, rich)
    wc = _zr(faces, "plumb", 20, 46, -122, -88)
    assert wc[0] == pytest.approx(96.0, abs=0.5), wc
    # Foursquare walk (#36): this interior door symbol now binds to its wall and is
    # drawn as a real door opening (leaf z 96.6..175.8) instead of a furniture fixture.
    door = _zr(faces, "door", -110, -83, -3, 3)
    assert door is not None and door[0] == pytest.approx(96.0, abs=1.0), door
    # the duplicated south window: one stays on Story 1, the tagged one moves up
    glass = []
    for f in faces:
        if f.get("m") == "glass":
            b = _bb(f)
            if -86 < (b[0] + b[1]) / 2.0 < -60 and b[3] < -160:
                glass.append(b[4])
    assert glass and max(glass) > 130.0, glass
    # the other rear windows stay on Story 1
    low = [_bb(f)[4] for f in faces if f.get("m") == "glass" and _bb(f)[3] < -160]
    assert low and min(low) < 60.0, low


def test_bug1_placed_story2_window_symbol_renders_upstairs(win):
    cv = _open(win)
    win._set_work_floor(2)
    _app().processEvents()
    # rear wall: the front wall's porch side draws no glass pane in 3D
    it = _place_fixture(win, "w_dh_24", -30.0, -168.0)
    x = it.pos().x()
    for rich in (True, False):
        faces = _faces(win, rich)
        glass = [_bb(f)[4] for f in faces if f.get("m") == "glass"
                 and x - 2 < (_bb(f)[0] + _bb(f)[1]) / 2.0 < x + 26 and (_bb(f)[2] + _bb(f)[3]) / 2.0 < -160]
        assert glass and min(glass) > 130.0, (rich, glass)
    assert glass and min(glass) > 130.0, glass


def test_bug1_story2_cased_opening_gets_story(win):
    from PySide6.QtCore import QPointF
    from items import CasedOpeningItem
    cv = _open(win)
    win._set_work_floor(2)
    _app().processEvents()
    assert cv._opening_hit(QPointF(-108.0, 0.0)) is not None
    before = {id(i) for i in cv.scene().items()}
    cv.set_tool(canvas_mod.TOOL_DOOR)
    cv._opening_kind = "cased"
    _click(cv, -108.0, 0.0)
    new = [i for i in cv.scene().items() if id(i) not in before and isinstance(i, CasedOpeningItem)]
    assert len(new) == 1
    assert new[0].to_dict().get("_story") == 2, new[0].to_dict()
    # story 1 stays the default (no _story key)
    win._set_work_floor(1)
    _app().processEvents()
    before = {id(i) for i in cv.scene().items()}
    cv.set_tool(canvas_mod.TOOL_DOOR)
    cv._opening_kind = "cased"
    _click(cv, -60.0, 0.0)
    new1 = [i for i in cv.scene().items() if id(i) not in before and isinstance(i, CasedOpeningItem)]
    assert len(new1) == 1
    assert "_story" not in new1[0].to_dict(), new1[0].to_dict()


# -- bug 2: wrap-around porch seam --------------------------------------------

def _seam_rails(faces):
    out = []
    for f in faces:
        if f.get("m") != "rail":
            continue
        b = _bb(f)
        if b[0] > -172 and b[1] < -164 and b[2] > 147 and b[3] < 237:
            out.append(b)
    return out


def _outer_rails(faces):
    front = side = 0
    for f in faces:
        if f.get("m") != "rail":
            continue
        b = _bb(f)
        if b[2] > 237 and b[3] < 243 and b[0] > -160:
            front += 1
        if -266 < b[0] and b[1] < -261:
            side += 1
    return front, side


@pytest.mark.parametrize("rich", [True, False])
def test_bug2_shared_seam_railing_removed(win, rich):
    _open(win)
    faces = _faces(win, rich)
    assert _seam_rails(faces) == []
    front, side = _outer_rails(faces)
    assert front > 50 and side > 50, (front, side)
    # the front deck stair that landed on the side deck is gone
    steps = [f for f in faces if f.get("m") == "deck" and _bb(f)[0] < -168.5
             and _bb(f)[1] <= -168.0 and 160 < _bb(f)[2] and _bb(f)[3] < 220 and _bb(f)[4] < -6]
    assert steps == []


def _roof_z_at(faces, x, y, owner):
    """Height of the awning roof plane of `owner` ('side' / 'front') at (x, y)."""
    best = None
    for f in faces:
        if f.get("m") != "roof" or f.get("detail") != "metal":
            continue
        vs = [tuple(float(c) for c in v[:3]) for v in f["v"]]
        if max(v[2] for v in vs) > 120 or min(v[2] for v in vs) < 90:
            continue
        if max(v[2] for v in vs) - min(v[2] for v in vs) < 0.3:
            continue          # vertical edge faces
        # top face: higher of the two skins
        if not _inside_xy(vs, x, y):
            continue
        z = _plane_z(vs, x, y)
        if z is None:
            continue
        best = z if best is None else max(best, z)
    return best


def _inside_xy(vs, x, y):
    n = len(vs)
    inside = False
    for i in range(n):
        x0, y0 = vs[i][0], vs[i][1]
        x1, y1 = vs[(i + 1) % n][0], vs[(i + 1) % n][1]
        if (y0 > y) != (y1 > y):
            xi = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if x < xi:
                inside = not inside
    # vertical faces have no area in plan
    area = abs(sum(vs[i][0] * vs[(i + 1) % n][1] - vs[(i + 1) % n][0] * vs[i][1] for i in range(n)))
    return inside and area > 1.0


def _plane_z(vs, x, y):
    p0 = vs[0]
    for i in range(1, len(vs) - 1):
        p1, p2 = vs[i], vs[i + 1]
        d = (p1[0] - p0[0]) * (p2[1] - p0[1]) - (p2[0] - p0[0]) * (p1[1] - p0[1])
        if abs(d) < 1e-9:
            continue
        a = ((x - p0[0]) * (p2[1] - p0[1]) - (p2[0] - p0[0]) * (y - p0[1])) / d
        b = ((p1[0] - p0[0]) * (y - p0[1]) - (x - p0[0]) * (p1[1] - p0[1])) / d
        return p0[2] + a * (p1[2] - p0[2]) + b * (p2[2] - p0[2])
    return None


@pytest.mark.parametrize("rich", [True, False])
def test_bug2_awning_roofs_miter_without_step(win, rich):
    _open(win)
    faces = _faces(win, rich)
    # corner square x -264..-168, y 144..240; mitre from (-168, 144) to (-264, 240)
    # side-roof side of the mitre (near the outer left edge): covered
    assert _roof_z_at(faces, -250.0, 160.0, "side") is not None
    # front-roof side of the mitre (near the outer front edge): covered by the
    # extended front awning, at the front awning's height for that y
    z_front = _roof_z_at(faces, -200.0, 230.0, "front")
    assert z_front is not None
    z_front_ref = _roof_z_at(faces, -100.0, 230.0, "front")
    assert z_front_ref is not None and abs(z_front - z_front_ref) < 0.05, (z_front, z_front_ref)
    # along the mitre both planes agree: sample points on the diagonal
    for t in (0.25, 0.5, 0.8):
        x = -168.0 - 96.0 * t
        y = 144.0 + 96.0 * t
        za = _roof_z_at(faces, x - 3.0, y + 3.0, "x")   # front side (up-left)
        zb = _roof_z_at(faces, x + 3.0, y - 3.0, "x")   # side side (down-right)
        assert za is not None and zb is not None, (t, za, zb)
        assert abs(za - zb) < 0.3, (t, za, zb)
    # the old step: at the seam x=-168, y=220 the front roof edge was ~1.3 in
    # above the side roof; now nothing of the side roof sits there below it.
