"""Regression tests for Wren Walk #36 - American Foursquare.

Walk #36 on 16597c8 found, on the two-story American Foursquare (28' x 28' box,
full-width 28' x 8' south front porch, y 168..264):
1. HIGH: every south-wall opening (Story 1 entry door + 2 windows, 2 Story 2
   windows) was missing in 3D Furnished and Framing. The openings are library
   symbols (fixtures w_dh_30 / w_dh_24 / d_single_24). _plan_groups sent any
   fixture within 8 in of a deck / porch to the deck group, and only Window /
   Door tool items were exempt, so the symbols never reached the house walls.
   The south walls themselves were exterior on both stories (Wren's guess was
   not the cause). Also, swing door symbols placed with their top edge on the
   wall put their wall line (bottom edge) 24 in off the wall, so they never
   bound; they now bind by the symbol edge nearest a parallel wall.
2. MEDIUM: the service mast / meter stood at the porch-roof front edge
   (138, 279.8), 14 in past the railing. The porch roof framing (cover_frame)
   was not part of the deck keep-out; it is now.

Also bundles Preset #35 "American Foursquare" (assets/presets/american-foursquare.acad,
Wren's bytes unchanged).
"""
from __future__ import annotations

import hashlib
import pathlib

import pytest

import canvas as canvas_mod
import drawing_library
import mainwindow

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESET_DIR = ROOT / "assets" / "presets"
PRESET_PATH = PRESET_DIR / "american-foursquare.acad"
PRESET_SHA256 = "2F3D6F7617F1487FFBCF7F48AD6D24187B561DABBEA1719A327DCC26DA31BD07"

SOUTH_Y = 168.0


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
    w.resize(1400, 900)
    w.show()
    yield w
    w.close()


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance()


def _open(win, fn):
    assert win._open_preset(fn)
    _app().processEvents()
    return win._build_3d_faces("hip", rich=True)[0]


def _bbox(f):
    vs = f["v"]
    return tuple(g(v[i] for v in vs) for i in range(3) for g in (min, max))


def _openings(faces):
    groups = {}
    for f in faces:
        if f.get("part") == "opening" and f.get("uid") is not None:
            groups.setdefault(f["uid"], []).append(f)
    out = []
    for uid, fs in groups.items():
        bs = [_bbox(f) for f in fs]
        bb = (min(b[0] for b in bs), max(b[1] for b in bs), min(b[2] for b in bs),
              max(b[3] for b in bs), min(b[4] for b in bs), max(b[5] for b in bs))
        mats = {f.get("m") for f in fs}
        kind = "door" if "door" in mats else ("window" if "glass" in mats else "other")
        out.append({"uid": uid, "bb": bb, "kind": kind, "mats": mats})
    return out


def _on_wall(bb, axis, c, tol=6.0):
    lo, hi = (bb[2], bb[3]) if axis == "h" else (bb[0], bb[1])
    return lo >= c - tol and hi <= c + tol


def _headers(faces):
    out = []
    for f in faces:
        if f.get("m") == "header":
            out.append(_bbox(f))
    return out


def _scene(win, fn):
    from scene3d import build_scene
    from denngl_passes.frame_view import scene_scatter
    from denngl_passes.veg_lib import common

    faces = _open(win, fn)
    sc = build_scene(faces, None, "exterior", {"stage": "furnished", "style": "shaded", "framing": True,
                                               "fixtures": True, "roof_off": False})
    sc.scatter = list(scene_scatter(sc))
    return sc, common.site_from_scene(sc)


# -- Preset #35 ---------------------------------------------------------------

def test_preset_35_bundled_and_listed(win):
    assert PRESET_PATH.is_file()
    data = PRESET_PATH.read_bytes()
    assert len(data) == 7270
    assert hashlib.sha256(data).hexdigest().upper() == PRESET_SHA256
    assert ("American Foursquare", "american-foursquare.acad") in drawing_library.HOUSE_PRESETS
    presets = drawing_library.list_house_presets()
    names = [n for n, _p in presets]
    assert len(presets) == 53, names
    assert "American Foursquare" in names


def test_preset_35_opens(win):
    faces = _open(win, "american-foursquare.acad")
    assert len(faces) > 1000
    cv = win._canvas
    dicts = [it.to_dict() for it in cv.scene().items() if hasattr(it, "to_dict")]
    decks = [d for d in dicts if d.get("kind") == "Deck"]
    assert len(decks) == 1
    assert abs(float(decks[0]["w"]) - 336.0) < 1.0 and abs(float(decks[0]["h"]) - 96.0) < 1.0


# -- Walk #36 bug 1: south-wall openings beside the full-width porch -----------

def test_south_windows_render_on_both_stories(win):
    ops = _openings(_open(win, "american-foursquare.acad"))
    south = [o for o in ops if o["kind"] == "window" and _on_wall(o["bb"], "h", SOUTH_Y)]
    north = [o for o in ops if o["kind"] == "window" and _on_wall(o["bb"], "h", -SOUTH_Y)]
    s1 = [o for o in south if o["bb"][4] < 96.0]
    s2 = [o for o in south if o["bb"][4] >= 96.0]
    assert len(s1) == 2, south
    assert len(s2) == 2, south
    assert len(north) == 4, north
    for o in south:
        assert "glass" in o["mats"]


def test_south_entry_door_renders(win):
    ops = _openings(_open(win, "american-foursquare.acad"))
    doors = [o for o in ops if o["kind"] == "door"]
    south = [o for o in doors if _on_wall(o["bb"], "h", SOUTH_Y)]
    north = [o for o in doors if _on_wall(o["bb"], "h", -SOUTH_Y)]
    assert len(south) == 1, doors
    assert len(north) == 1, doors
    assert south[0]["bb"][0] < 60.0 < south[0]["bb"][1]


def test_south_openings_have_framing_headers(win):
    hdr = _headers(_open(win, "american-foursquare.acad"))
    south = [h for h in hdr if h[2] >= SOUTH_Y - 6.0 and h[3] <= SOUTH_Y + 6.0]
    # one header (6 faces) per south opening: door + 2 windows on Story 1, 2 windows on Story 2
    spans = {(round(h[0], 0), round(h[1], 0), h[4] < 96.0) for h in south if h[1] - h[0] > 4.0}
    s1 = [s for s in spans if s[2]]
    s2 = [s for s in spans if not s[2]]
    assert len(s1) == 3, sorted(spans)
    assert len(s2) == 2, sorted(spans)


def test_south_walls_are_exterior_on_both_stories(win):
    import viewer3d
    cap = {}
    orig = viewer3d._implied_walls_from_rooms

    def spy(items, wall_h, drawn=None):
        out = orig(items, wall_h, drawn)
        cap["walls"] = out
        return out

    viewer3d._implied_walls_from_rooms = spy
    try:
        _open(win, "american-foursquare.acad")
    finally:
        viewer3d._implied_walls_from_rooms = orig
    south = [w for w in cap["walls"] if abs(w["y1"] - SOUTH_Y) < 0.5 and abs(w["y2"] - SOUTH_Y) < 0.5]
    assert {w["story"] for w in south} == {1, 2}
    assert all(w["ext"] for w in south), south
    ops = {(w["story"], o["kind"]) for w in south for o in w["ops"]}
    assert (1, "door") in ops and (1, "window") in ops and (2, "window") in ops, ops


def test_opening_symbols_stay_with_house_next_to_decks():
    import viewer3d
    assert viewer3d._opening_symbol_fixture({"type": "fixture", "fixture_type": "w_dh_30"})
    assert viewer3d._opening_symbol_fixture({"type": "fixture", "fixture_type": "d_single_24"})
    assert not viewer3d._opening_symbol_fixture({"type": "fixture", "fixture_type": "sofa_3"})
    assert not viewer3d._opening_symbol_fixture({"type": "room", "kind": "Deck"})


# -- Walk #36 bug 2: service mast / meter off the porch roof and railing -------

def test_foursquare_service_mast_off_porch(win):
    from denngl_passes.veg_lib import lot as L
    _sc, site = _scene(win, "american-foursquare.acad")
    assert site is not None
    drop = L.service_drop(site)
    assert drop is not None
    f = drop["face"]
    assert not L.drop_on_deck(site, drop)
    assert L.deck_dist(site, f[0], f[1]) > L.DECK_DROP_CLEAR
    # was (138, 279.8) on the porch-roof front edge; now on the rear wall, clear of the porch
    assert f[1] < 0.0, tuple(f)
    # was (-208, -176): on the rear foundation line but 37 in past the NW corner.
    # Now on the real rear wall face, between its corners.
    assert abs(f[1] - (-171.0)) < 3.0 and f[3] < -0.5, tuple(f)
    assert -169.8 < f[0] < 169.8, tuple(f)
    assert L.ext_wall_dist(site, f[0], f[1]) <= L.EXT_WALL_NEAR, tuple(f)
    assert L.drop_on_ext_wall(site, drop)
    m = drop["meter"]
    assert L.ext_wall_dist(site, float(m[0]), float(m[1])) <= L.EXT_WALL_NEAR + 3.0


def _wall_span_ok(site, f):
    from denngl_passes.veg_lib import lot as L
    # within EXT_WALL_NEAR of a real exterior wall face and inside that face's span
    # (the distance is clamped to the face ends)
    return L.ext_wall_dist(site, f[0], f[1]) <= L.EXT_WALL_NEAR


def test_aframe_cabin_service_mast_on_east_wall_span(win):
    from denngl_passes.veg_lib import lot as L
    _sc, site = _scene(win, "modern-aframe-cabin.acad")
    drop = L.service_drop(site)
    f = drop["face"]
    assert _wall_span_ok(site, f), (tuple(f), L.ext_wall_dist(site, f[0], f[1]))


@pytest.mark.parametrize("fn", [fn for _n, fn in drawing_library.HOUSE_PRESETS])
def test_every_preset_service_mast_on_exterior_wall_within_span(win, fn):
    from denngl_passes.veg_lib import lot as L
    _sc, site = _scene(win, fn)
    if site is None:
        pytest.skip("no site")
    drop = L.service_drop(site)
    if drop is None:
        pytest.skip("no service drop")
    f = drop["face"]
    assert site.ext_wall_runs, fn
    d = L.ext_wall_dist(site, f[0], f[1])
    assert d <= L.EXT_WALL_NEAR, (fn, tuple(round(v, 1) for v in f), round(d, 1))
    assert L.deck_dist(site, f[0], f[1]) > L.DECK_DROP_CLEAR, (fn, tuple(round(v, 1) for v in f))
    assert L._opening_dist(site, f[0], f[1]) >= L.DROP_ON_OPENING, (fn, tuple(round(v, 1) for v in f))


def test_aframe_service_mast_still_off_front_deck(win):
    from denngl_passes.veg_lib import lot as L
    _sc, site = _scene(win, "modern-aframe-cabin.acad")
    drop = L.service_drop(site)
    f = drop["face"]
    assert f[2] > 0.5 and f[0] > 168.0, tuple(f)
    assert L.deck_dist(site, f[0], f[1]) > L.DECK_DROP_CLEAR


@pytest.mark.parametrize("fn", [fn for _n, fn in drawing_library.HOUSE_PRESETS])
def test_every_preset_service_mast_clear_of_decks_and_porch_roofs(win, fn):
    from denngl_passes.veg_lib import lot as L
    _sc, site = _scene(win, fn)
    if site is None:
        pytest.skip("no site")
    drop = L.service_drop(site)
    if drop is None:
        pytest.skip("no service drop")
    f = drop["face"]
    assert not L.drop_on_deck(site, drop), (fn, tuple(round(v, 1) for v in f), L.deck_dist(site, f[0], f[1]))
