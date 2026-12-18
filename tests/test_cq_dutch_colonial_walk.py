"""Regression tests for Wren's Dutch Colonial Gambrel walk (Dec 17, 2026).

Covers:
  1. Room floor (elev_in) inheritance: 1st floor -> Add floor+ > 2nd Floor -> draw 2nd
     floor (elev 96) -> Add floor+ > Basement -> draw Basement (elev 0) -> All floors ->
     draw Porch and Deck (elev 0); switching back to 2nd floor gives 96 and 1st floor 0.
  2. The 3D model of that reproduced plan builds the Porch, Deck and Basement at their
     proper ground / basement heights (not 8 ft up), matching the dutch-colonial preset.
  3. Preset #16 "Dutch Colonial" is bundled in assets/presets, listed in
     File > House presets (16 total) and opens as an unsaved template without
     changing last_file_dir.
"""
from __future__ import annotations

import copy
import json

import pytest
from PySide6.QtCore import QPointF, QPoint, Qt, QEvent
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import canvas as canvas_mod
import drawing_library
import viewer3d as v3


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv('DENNCAD_DEFAULTS', str(tmp_path / 'defaults.json'))
    monkeypatch.setattr(canvas_mod, 'remember_file_dir', lambda p: None)
    for n in ('information', 'warning', 'critical', 'question'):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    from mainwindow import MainWindow
    w = MainWindow()
    w.resize(1600, 900)
    w.show()
    qapp.processEvents()
    yield w
    try:
        dlg = getattr(w, '_viewer3d_dialog', None)
        if dlg is not None:
            dlg.close()
    except Exception:
        pass
    w._canvas._undo_stack.setClean()
    w._est_settings_dirty = False
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _mouse(cv, typ, pos, button, buttons):
    p = QPointF(pos)
    g = QPointF(cv.viewport().mapToGlobal(QPoint(int(p.x()), int(p.y()))))
    return QMouseEvent(typ, p, g, button, buttons, Qt.KeyboardModifier.NoModifier)


def _drag_room(cv, x0, y0, x1, y1):
    from canvas import TOOL_ROOM
    from items import RoomItem
    cv.set_tool(TOOL_ROOM)
    before = {id(i) for i in cv.scene().items()}
    L, NB = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    a, b = cv.mapFromScene(QPointF(x0, y0)), cv.mapFromScene(QPointF(x1, y1))
    cv.mousePressEvent(_mouse(cv, QEvent.Type.MouseButtonPress, a, L, L))
    cv.mouseMoveEvent(_mouse(cv, QEvent.Type.MouseMove, b, NB, L))
    cv.mouseReleaseEvent(_mouse(cv, QEvent.Type.MouseButtonRelease, b, L, NB))
    app().processEvents()
    new = [i for i in cv.scene().items() if isinstance(i, RoomItem) and id(i) not in before]
    assert len(new) == 1, f"room drag made {len(new)} rooms"
    return new[0]


def _elev(room):
    return float(room.elev_in or 0.0)


def _reproduce(win):
    """Wren's repro: 1st floor, 2nd floor, Basement, All floors, Porch, Deck."""
    cv = win._canvas
    first = _drag_room(cv, -204, -144, 204, 144)
    assert first.story == 1 and _elev(first) == 0.0
    assert win._act_add_floor(2) == 2
    app().processEvents()
    second = _drag_room(cv, -204, -144, 204, 144)
    assert second.story == 2 and _elev(second) == 96.0
    assert win._act_add_floor(0) == 0
    app().processEvents()
    basement = _drag_room(cv, -204, -144, 204, 144)
    win._set_work_floor('all')
    app().processEvents()
    porch = _drag_room(cv, -120, 144, 120, 228)
    deck = _drag_room(cv, -144, -264, 48, -144)
    porch.kind, porch.deck_height_in = 'Porch', 36.0
    deck.kind, deck.deck_height_in = 'Deck', 36.0
    return {'first': first, 'second': second, 'basement': basement, 'porch': porch, 'deck': deck}


# -- Bug 1: Room elev_in inheritance when adding Basement after 2nd Floor --

def test_basement_after_second_floor_draws_at_zero(win):
    r = _reproduce(win)
    assert r['basement'].story == 0
    assert _elev(r['basement']) == 0.0, "Basement inherited the 2nd floor's 8 ft"


def test_porch_and_deck_in_all_floors_draw_at_zero_on_first_floor(win):
    cv = win._canvas
    r = _reproduce(win)
    assert cv._plan_floor is None
    assert cv._elev_story == 1 and cv._elev_floor_in == 0.0
    for key in ('porch', 'deck'):
        assert r[key].story == 1, f"{key} drawn on story {r[key].story}"
        assert _elev(r[key]) == 0.0, f"{key} inherited the 2nd floor's 8 ft"


def test_switching_back_to_second_and_first_floor_sets_draw_elevation(win):
    cv = win._canvas
    _reproduce(win)
    win._set_work_floor(2)
    app().processEvents()
    assert cv._elev_story == 2 and cv._elev_floor_in == 96.0
    assert win._elev_floor.value() == 96.0
    up = _drag_room(cv, -204, -144, 0, 0)
    assert up.story == 2 and _elev(up) == 96.0
    win._set_work_floor(1)
    app().processEvents()
    assert cv._elev_story == 1 and cv._elev_floor_in == 0.0
    low = _drag_room(cv, 300, 300, 420, 420)
    assert low.story == 1 and _elev(low) == 0.0
    win._set_work_floor(2)
    win._set_work_floor(0)
    app().processEvents()
    assert cv._elev_story == 0 and cv._elev_floor_in == 0.0
    base = _drag_room(cv, 300, 300, 420, 420)
    assert base.story == 0 and _elev(base) == 0.0


def test_show_floor_combo_and_design_story_combo_reset_elevation(win):
    cv = win._canvas
    # Design tab "Show" combo straight to the 2nd floor, then back to All floors
    j = win._cmb_plan_floor.findData(2)
    win._cmb_plan_floor.setCurrentIndex(j)
    app().processEvents()
    assert cv._elev_story == 2 and cv._elev_floor_in == 96.0
    win._cmb_plan_floor.setCurrentIndex(0)
    app().processEvents()
    assert cv._elev_story == 1 and cv._elev_floor_in == 0.0
    # Design tab Elevation story combo: 2nd floor -> Basement / 1st floor
    win._cmb_elev_story.setCurrentIndex(1)
    assert cv._elev_floor_in == 96.0
    win._cmb_elev_story.setCurrentIndex(2)
    assert cv._elev_story == 0 and cv._elev_floor_in == 0.0
    win._cmb_elev_story.setCurrentIndex(1)
    assert cv._elev_floor_in == 96.0
    win._cmb_elev_story.setCurrentIndex(0)
    assert cv._elev_story == 1 and cv._elev_floor_in == 0.0


def test_new_plan_after_second_floor_work_draws_at_zero(win):
    cv = win._canvas
    win._act_add_floor(2)
    app().processEvents()
    assert cv._elev_floor_in == 96.0
    cv._undo_stack.setClean()
    win._est_settings_dirty = False
    cv.new_project()
    win._after_plan_loaded(False)
    app().processEvents()
    assert cv._elev_story == 1 and cv._elev_floor_in == 0.0


# -- 3D: Porch, Deck and Basement at proper heights --

def _build(items):
    return v3.build_model(copy.deepcopy(items), wall_height_in=96.0, roof_pitch=6,
                          roof_style='gambrel', foundation='basement', stories=2,
                          rich=True, walkout='rear')


def _mat_z(faces, mat):
    zs = [v[2] for f in faces if f.get('m') == mat for v in f['v']]
    assert zs, f"no {mat} faces"
    return min(zs), max(zs)


def test_reproduced_plan_3d_porch_deck_basement_not_raised(win):
    _reproduce(win)
    items = win._scene_dicts_for_3d()
    rooms = [d for d in items if d.get('type') == 'room']
    for d in rooms:
        if d.get('_story', 1) != 2:
            assert d.get('elev_in') in (None, 0, 0.0), d
    faces = _build(items)
    preset = json.loads(drawing_library.house_preset_path('dutch-colonial.acad').read_text(encoding='utf-8'))
    preset_faces = _build(preset['items'])
    for mat in ('porch', 'deck', 'rail', 'floor'):
        got, want = _mat_z(faces, mat), _mat_z(preset_faces, mat)
        assert got == pytest.approx(want, abs=0.5), f"{mat} z {got} vs preset {want}"
    assert _mat_z(faces, 'porch')[1] < 48.0
    assert _mat_z(faces, 'deck')[1] < 48.0
    assert _mat_z(faces, 'floor')[0] == pytest.approx(-96.0, abs=0.5)


# -- Preset #16: Dutch Colonial --

def test_dutch_colonial_preset_listed_and_opens_as_template(win, monkeypatch):
    remembered = []
    monkeypatch.setattr(canvas_mod, 'remember_file_dir', lambda p: remembered.append(p))
    found = drawing_library.list_house_presets()
    names = [(label, p.name) for label, p in found]
    assert ('Dutch Colonial', 'dutch-colonial.acad') in names
    assert len(found) == 16
    path = drawing_library.house_preset_path('dutch-colonial.acad')
    data = json.loads(path.read_text(encoding='utf-8'))
    assert data['estimator']['roof_style_3d'] == 'gambrel'
    menu = win._house_presets_menu
    pairs = [(a.text(), a.data()) for a in menu.actions()]
    assert ('Dutch Colonial', 'dutch-colonial.acad') in pairs
    assert len(pairs) == 16
    assert win._open_preset('dutch-colonial.acad')
    assert win._canvas.project_path is None
    items = win._scene_dicts_for_3d()
    assert len([d for d in items if d.get('type') == 'room']) == 5
    assert not remembered


# -- Owner catch: Gambrel fly rafters and rake boards on both gable ends --

def _gambrel_faces(bb=(0.0, 0.0, 408.0, 288.0), ridge=None, eave=16.0, pitch=6.0):
    return v3._roof_faces(bb, 192.0, pitch, 'gambrel', eave, 1, ridge=ridge)


def _rake_boards(faces):
    return [f for f in faces if f.get('part') == 'rake_fascia' and f.get('fly_rafter')]


@pytest.mark.parametrize('ridge', [None, 'y', 'x'])
def test_gambrel_rake_boards_and_fly_rafters_on_both_gable_ends(ridge):
    faces = _gambrel_faces(ridge=ridge)
    along_y = ridge != 'x'
    ia = 1 if along_y else 0          # coordinate along the ridge
    isx = 0 if along_y else 1         # coordinate across the ridge
    lo, hi = (0.0, 288.0) if along_y else (0.0, 408.0)
    r = v3._rake_overhang(16.0)
    assert r > 1.0
    # the roof runs past both gable end walls by the gable rake overhang
    roofs = [f for f in faces if f.get('m') == 'roof']
    a_vals = [v[ia] for f in roofs for v in f['v']]
    assert min(a_vals) == pytest.approx(lo - r, abs=0.01)
    assert max(a_vals) == pytest.approx(hi + r, abs=0.01)
    boards = _rake_boards(faces)
    # 4 profile segments (lower steep + upper shallow, both sides) per gable end
    assert len(boards) == 8
    for end_a, sgn in ((lo - r, -1), (hi + r, 1)):
        end_boards = [f for f in boards if all(abs(v[ia] - end_a) < 0.01 for v in f['v'])]
        assert len(end_boards) == 4, f"gable end at {end_a}: {len(end_boards)} rake boards"
        # slopes present: steep lower (> 0.6 rise/run) and shallow upper (< 0.6)
        slopes = []
        for f in end_boards:
            ss = [v[isx] for v in f['v']]
            zs = [v[2] for v in f['v']]
            slopes.append((max(zs) - min(zs)) / max(max(ss) - min(ss), 1e-6))
        assert sum(1 for k in slopes if k > 0.6) == 2
        assert sum(1 for k in slopes if k < 0.6) == 2
        # boards hang below the shingle plane by the fascia depth, never above it
        for f in end_boards:
            assert max(v[2] for v in f['v']) - min(v[2] for v in f['v']) >= v3.FASCIA_H - 0.01
    soffits = [f for f in faces if f.get('part') == 'rake_soffit']
    assert len(soffits) == 8
    # gable end walls stay on the wall line (the overhang is roof + fly rafter only)
    for f in faces:
        if f.get('m') == 'gable':
            assert all(abs(v[ia] - lo) < 0.01 or abs(v[ia] - hi) < 0.01 for v in f['v'])


def test_dutch_colonial_preset_gambrel_has_rakes_both_ends(win):
    assert win._open_preset('dutch-colonial.acad')
    items = win._scene_dicts_for_3d()
    faces = v3.build_model(copy.deepcopy(items), wall_height_in=96.0, roof_pitch=6,
                           roof_style='gambrel', foundation='basement', stories=2,
                           rich=True, walkout='rear')
    boards = _rake_boards(faces)
    assert len(boards) == 8
    ys = sorted({round(sum(v[1] for v in f['v']) / len(f['v'])) for f in boards})
    assert len(ys) == 2 and ys[0] < -144.0 and ys[1] > 144.0


def test_tied_gambrel_wing_end_gets_no_rake_past_partner_ridge():
    pcs = v3._wing_roof_pieces(copy.deepcopy(__import__('json').loads(
        drawing_library.house_preset_path('french-country.acad').read_text(encoding='utf-8'))['items']),
        96.0, 6.0, 18.0) or []
    fs = v3._tied_shape_wing_faces(pcs, 96.0, 6.0, 18.0, 'gambrel', 1)
    assert fs
    rear = [f for f in fs if f.get('_piece_idx') == 1]
    rear_roof = [f for f in rear if f.get('m') == 'roof']
    assert rear_roof
    top = max(v[2] for f in rear_roof for v in f['v'])
    # nothing of the rear wing sticks above the main gambrel ridge
    all_top = max(v[2] for f in fs if f.get('m') == 'roof' for v in f['v'])
    assert top <= all_top + 0.5
    # the rear wing's tied (north) end carries no fly rafter inside the main roof
    tied_boards = [f for f in _rake_boards(rear) if max(v[1] for v in f['v']) > -280.0]
    assert not tied_boards
    # its outer (south) gable end keeps its rake boards
    assert [f for f in _rake_boards(rear) if max(v[1] for v in f['v']) <= -280.0]
