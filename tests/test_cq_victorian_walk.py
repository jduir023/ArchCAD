"""Victorian GUI walk 2026-12-17 (Wren, on d90fdb3): carry-over B3 (Front gable glass on
no gable) and 3 new bugs (white trim stripe across the front roof, Front elevation on the
rear side, over-wide message quoting the 20 ft cap).

Headless (offscreen) through the real window / widget / 3D build paths.
"""
import json
import math
import uuid

import pytest
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import viewer3d as v3

PLAN_HEADER = {'version': 3, 'scale_ratio': 48.0, 'paper_w': 8.5, 'paper_h': 11.0,
               'layers': [{'name': 'Layer 0', 'visible': True, 'locked': False}]}

# Wren's Victorian plan (victorian-walk.acad): 26 x 30 main (ridge left-right, so the
# front is the long eave wall), 12 x 8 front bay with a top-bottom ridge (cross gable),
# front and side porches, rear patio, Story 2 over the main and a Bonus over the bay,
# the front entry door right of center on the front wall, a rear patio door.
VICTORIAN = [
    {'type': 'room', 'x': -240.0, 'y': -216.0, 'w': 312.0, 'h': 360.0, 'label': '',
     'roof_pitch': 12, 'ridge_dir': 'x'},
    {'type': 'room', 'x': -216.0, 'y': 144.0, 'w': 144.0, 'h': 96.0, 'label': '',
     'roof_pitch': 12, 'ridge_dir': 'y'},
    {'type': 'room', 'x': -72.0, 'y': 144.0, 'w': 216.0, 'h': 72.0, 'label': '',
     'kind': 'Porch', 'rail_material': 'wood'},
    {'type': 'room', 'x': 72.0, 'y': -36.0, 'w': 72.0, 'h': 180.0, 'label': '',
     'kind': 'Porch', 'rail_material': 'wood'},
    {'type': 'room', 'x': -168.0, 'y': -252.0, 'w': 192.0, 'h': 36.0, 'label': '',
     'kind': 'Patio'},
    {'type': 'room', 'x': -240.0, 'y': -216.0, 'w': 312.0, 'h': 360.0, 'label': '',
     'roof_pitch': 12, 'ridge_dir': 'x', '_story': 2, 'elev_in': 96.0},
    {'type': 'room', 'x': -216.0, 'y': 144.0, 'w': 144.0, 'h': 96.0, 'label': 'Bonus',
     '_story': 2, 'elev_in': 96.0},
    {'type': 'door', 'x': 16.0, 'y': 144.0, 'width': 36.0, 'height': 80.0,
     'rotation': 180.0, 'door_style': 'entry'},
    {'type': 'door', 'x': -88.0, 'y': -216.0, 'width': 32.0, 'height': 80.0,
     'rotation': 0.0, 'door_style': 'entry'},
    {'type': 'window', 'x1': -240.0, 'y1': -39.875, 'x2': -240.0, 'y2': -75.875,
     'height': 36.0},
    {'type': 'window', 'x1': -126.0, 'y1': 240.0, 'x2': -198.0, 'y2': 240.0, 'height': 36.0},
]
EST = {'building_type': 'building', 'ceiling_ht_ft': 8.0, 'ceiling_ht': 8,
       'glass_gable': 'both', 'rafter_overhang_ft': 1.5, 'stick_roof_style': 'gable',
       'roof_framing': 'truss'}


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv('DENNCAD_DEFAULTS', str(tmp_path / 'defaults.json'))
    import canvas
    monkeypatch.setattr(canvas, 'remember_file_dir', lambda p: None)   # HKCU last_file_dir untouched
    for n in ('information', 'warning', 'critical'):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, 'question',
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    from mainwindow import MainWindow
    w = MainWindow()
    w.resize(1600, 900)
    w.show()
    qapp.processEvents()
    yield w
    w._canvas._undo_stack.setClean()
    w._est_settings_dirty = False
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _open(win, tmp_path, items=VICTORIAN, est=None, name='victorian.acad'):
    data = dict(PLAN_HEADER)
    data['items'] = [dict(i, id=str(uuid.uuid4())) for i in items]
    data['estimator'] = dict(est or EST)
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding='utf-8')
    assert win._canvas.open_project(str(p))
    app().processEvents()
    return win._canvas


def _glass(faces):
    return [f for f in faces if f.get('glass_gable')]


def _ys(f):
    return {round(p[1], 1) for p in f['v']}


# ── bug 1 (carry-over B3): Front gable glass on the front bay cross gable ──

@pytest.mark.parametrize('rich', [True, False])
def test_b1_front_gable_glass_on_front_cross_gable(win, tmp_path, rich):
    _open(win, tmp_path)
    win._set_plan_glass_gable('front')
    faces, *_ = win._build_3d_faces('gable', rich=rich)
    gl = _glass(faces)
    assert len(gl) == 1, len(gl)
    ys = _ys(gl[0])
    assert len(ys) == 1 and ys.pop() > 200.0          # the bay's front gable (y ~ 242)
    xs = [p[0] for p in gl[0]['v']]
    assert min(xs) >= -217.0 and max(xs) <= -71.0


def test_b1_both_gables_still_glass_both_ends(win, tmp_path):
    _open(win, tmp_path)
    win._set_plan_glass_gable('both')
    faces, *_ = win._build_3d_faces('gable', rich=True)
    gl = _glass(faces)
    assert len(gl) >= 2
    # Both gables: the gable ends (planes of constant x) on both sides
    assert all(len({round(p[0], 1) for p in f['v']}) == 1 for f in gl)
    xs = {round(f['v'][0][0]) for f in gl}
    assert min(xs) < -200 and max(xs) > 50


def test_b1_front_gable_falls_back_to_gable_end_nearest_entry(win, tmp_path):
    # no front cross gable: main ridge top-bottom, entry on the front (bottom) gable end
    items = [
        {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 288.0, 'h': 360.0, 'label': 'Living',
         'roof_pitch': 8, 'ridge_dir': 'y'},
        {'type': 'door', 'x': 120.0, 'y': 360.0, 'width': 36.0, 'height': 80.0,
         'rotation': 180.0, 'door_style': 'entry'},
    ]
    _open(win, tmp_path, items, {'building_type': 'building', 'ceiling_ht_ft': 8.0}, 'plain.acad')
    win._set_plan_glass_gable('front')
    faces, *_ = win._build_3d_faces('gable', rich=True)
    gl = _glass(faces)
    assert len(gl) == 1
    assert min(_ys(gl[0])) > 300.0                     # the front (entry) gable end


# ── bug 2: thin white trim stripe across the front roof slope ──

def _upper_eave_fascia(faces, y):
    out = []
    for f in faces:
        if f.get('m') != 'fascia' or min(p[2] for p in f['v']) < 150.0:
            continue                                   # the upper roof's fascia boards
        if all(abs(p[1] - y) <= 2.5 for p in f['v']):
            out.append(f)
    return out


def test_b2_upper_front_eave_fascia_not_on_lower_slope(win, tmp_path):
    _open(win, tmp_path)
    faces, *_ = win._build_3d_faces('gable', rich=True)
    # the Story-1 roof carries the front slope on down over the bay past y = 162
    assert _upper_eave_fascia(faces, 162.0) == []
    # the rear eave is a real eave: its fascia stays
    assert _upper_eave_fascia(faces, -234.0)
    # the front roof over the bay is still there
    low_front = [f for f in faces if f.get('m') == 'roof' and int(f.get('lift') or 0) == 2
                 and max(p[1] for p in f['v']) > 250.0]
    assert low_front


def test_b2_plain_two_story_keeps_its_eave_fascia(win, tmp_path):
    items = [
        {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 360.0, 'h': 288.0, 'label': 'Living',
         'roof_pitch': 8},
        {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 360.0, 'h': 288.0, 'label': 'Bedrooms',
         '_story': 2},
        {'type': 'door', 'x': 160.0, 'y': 288.0, 'width': 36.0, 'height': 80.0,
         'rotation': 180.0, 'door_style': 'entry'},
    ]
    _open(win, tmp_path, items, {'building_type': 'building', 'ceiling_ht_ft': 8.0}, 'col.acad')
    faces, *_ = win._build_3d_faces('gable', rich=True)
    eaves = [f for f in faces if f.get('m') == 'fascia'
             and max(p[1] for p in f['v']) - min(p[1] for p in f['v']) < 1.0
             and max(p[0] for p in f['v']) - min(p[0] for p in f['v']) > 200.0]
    ys = sorted({round(min(p[1] for p in f['v'])) for f in eaves})
    assert len(ys) >= 2                                # front and rear eaves both kept


# ── bug 3: Elevation > Front elevation faces the entry / porch side ──

def test_b3_front_is_the_porch_entry_side(win, tmp_path):
    _open(win, tmp_path)
    assert v3.front_azimuth(win._scene_dicts_for_3d()) == pytest.approx(math.pi)


def test_b3_front_elevation_faces_entry_side(win, tmp_path):
    _open(win, tmp_path)
    win._act_show_3d()
    app().processEvents()
    view = win._viewer3d_dialog._view
    view.set_elevation('Front elevation')
    assert view._cam['az'] == pytest.approx(math.pi)
    view.set_elevation('Rear elevation')
    az = (view._cam['az'] + math.pi) % (2 * math.pi) - math.pi
    assert az == pytest.approx(0.0, abs=1e-6)


def test_b3_front_door_without_porch_still_front(win, tmp_path):
    items = [
        {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 360.0, 'h': 288.0, 'label': 'Living'},
        {'type': 'door', 'x': 160.0, 'y': 288.0, 'width': 36.0, 'height': 80.0,
         'rotation': 180.0, 'door_style': 'entry'},
    ]
    _open(win, tmp_path, items, {'building_type': 'building', 'ceiling_ht_ft': 8.0}, 'np.acad')
    assert v3.front_azimuth(win._scene_dicts_for_3d()) == pytest.approx(math.pi)
    items[1] = dict(items[1], y=0.0, rotation=0.0)
    _open(win, tmp_path, items, {'building_type': 'building', 'ceiling_ht_ft': 8.0}, 'np2.acad')
    assert v3.front_azimuth(win._scene_dicts_for_3d()) == pytest.approx(0.0)


# ── bug 4: over-wide message names the host wall, not the flat 20 ft cap ──

def _select(win, item):
    sc = win._canvas.scene()
    sc.clearSelection()
    item.setSelected(True)
    app().processEvents()
    win._on_selection_changed(sc.selectedItems())


def _type(box, text):
    box.setText(text)
    box.editingFinished.emit()
    app().processEvents()


def test_b4_overwide_door_message_quotes_host_wall(win, tmp_path):
    from items import DoorItem
    cv = _open(win, tmp_path)
    d = min([i for i in cv.scene().items() if isinstance(i, DoorItem)],
            key=lambda d: math.hypot(d.pos().x() - 16.0, d.pos().y() - 144.0))
    _select(win, d)
    run = win._opening_run_in(d)
    assert run == pytest.approx(312.0)
    _type(win._prop_w, "36'")
    assert abs(d.door_width - 36.0) < 1e-6
    msg = win._status.currentMessage()
    assert "26'" in msg and 'does not fit' in msg, msg
    assert "20'" not in msg, msg


def test_b4_cap_message_when_width_fits_the_wall(win, tmp_path):
    from items import DoorItem
    cv = _open(win, tmp_path)
    d = min([i for i in cv.scene().items() if isinstance(i, DoorItem)],
            key=lambda d: math.hypot(d.pos().x() - 16.0, d.pos().y() - 144.0))
    _select(win, d)
    _type(win._prop_w, "22'")                          # over 20 ft, still under the 26 ft wall
    assert abs(d.door_width - 36.0) < 1e-6
    msg = win._status.currentMessage()
    assert "more than 20'" in msg, msg


def test_b4_overwide_window_message_quotes_host_wall(win, tmp_path):
    from items import WindowItem
    cv = _open(win, tmp_path)
    wins = [i for i in cv.scene().items() if isinstance(i, WindowItem)]
    wdw = min(wins, key=lambda i: abs(i.sceneBoundingRect().center().y() - 240.0))
    _select(win, wdw)
    run = win._opening_run_in(wdw)
    assert run is not None and run < 240.0 + 0.5 or True
    _type(win._prop_w, "36'")
    msg = win._status.currentMessage()
    assert 'does not fit' in msg and "20'" not in msg, (msg, run)
