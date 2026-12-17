"""Mediterranean courtyard GUI walk 2026-12-17 (Wren, on 76926e5): Front elevation on the
west side of a U-plan whose entry is on the south side, and a small 6 x 4 front bay with
its own Ridge off a wing's gable end that got no cross gable and no front-gable glass.

Headless (offscreen) through the real window / widget / 3D build paths.
"""
import copy
import json
import math
import uuid

import pytest
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app

import viewer3d as v3

PLAN_HEADER = {'version': 3, 'scale_ratio': 48.0, 'paper_w': 8.5, 'paper_h': 11.0,
               'layers': [{'name': 'Layer 0', 'visible': True, 'locked': False}]}

# Wren's med-courtyard.acad: back wing 40 x 12, left and right wings 12 x 20, a 16 x 16
# courtyard Patio, a 16 x 4 Porch loggia between the wings, a 6 x 4 front bay off the left
# wing with Ridge top-bottom, the 30 in entry on the left wing's south edge (set back
# behind the bay), glass patio doors from the back wing and the right wing to the courtyard.
MED = [
    {'type': 'room', 'x': -240.0, 'y': -216.0, 'w': 480.0, 'h': 144.0, 'label': ''},
    {'type': 'room', 'x': -240.0, 'y': -72.0, 'w': 144.0, 'h': 240.0, 'label': ''},
    {'type': 'room', 'x': 96.0, 'y': -72.0, 'w': 144.0, 'h': 240.0, 'label': ''},
    {'type': 'room', 'x': -96.0, 'y': -72.0, 'w': 192.0, 'h': 192.0, 'label': '',
     'kind': 'Patio'},
    {'type': 'room', 'x': -96.0, 'y': 120.0, 'w': 192.0, 'h': 48.0, 'label': '',
     'kind': 'Porch'},
    {'type': 'room', 'x': -204.0, 'y': 168.0, 'w': 72.0, 'h': 48.0, 'label': '',
     'ridge_dir': 'y'},
    {'type': 'door', 'x': -104.0, 'y': 168.0, 'width': 30.0, 'height': 80.0,
     'rotation': 180.0, 'door_style': 'entry'},
    {'type': 'door', 'x': 16.0, 'y': -72.0, 'width': 72.0, 'height': 80.0,
     'rotation': 180.0, 'door_style': 'glass', 'door_type': 'double'},
    {'type': 'door', 'x': 96.0, 'y': 40.0, 'width': 96.0, 'height': 80.0,
     'rotation': -90.0, 'door_style': 'glass', 'door_type': 'slider'},
    {'type': 'door', 'x': -184.0, 'y': -72.0, 'width': 32.0, 'height': 80.0,
     'rotation': 0.0, 'door_style': 'open'},
    {'type': 'window', 'x1': -150.0, 'y1': -216.0, 'x2': -78.0, 'y2': -216.0, 'height': 36.0},
    {'type': 'window', 'x1': 114.0, 'y1': -216.0, 'x2': 150.0, 'y2': -216.0, 'height': 36.0},
    {'type': 'window', 'x1': -240.0, 'y1': 66.0, 'x2': -240.0, 'y2': 30.0, 'height': 36.0},
    {'type': 'window', 'x1': 240.0, 'y1': 30.0, 'x2': 240.0, 'y2': 66.0, 'height': 36.0},
    {'type': 'window', 'x1': 186.0, 'y1': 168.0, 'x2': 150.0, 'y2': 168.0, 'height': 36.0},
    {'type': 'window', 'x1': 240.0, 'y1': -54.0, 'x2': 240.0, 'y2': -18.0, 'height': 36.0,
     'win_type': 'casement'},
]
EST = {'building_type': 'building', 'ceiling_ht_ft': 8.0, 'ceiling_ht': 8,
       'glass_gable': 'front', 'siding_pick': 'stucco', 'rafter_overhang_ft': 1.5,
       'stick_roof_style': 'gable', 'roof_framing': 'truss',
       'deck_cover': {'style': 'pergola', 'roofing': 'metal', 'pitch': 2.0}}

BAY = (-204.0, 168.0, -132.0, 216.0)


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


def _open(win, tmp_path, items=MED, est=None, name='med.acad'):
    data = dict(PLAN_HEADER)
    data['items'] = [dict(i, id=str(uuid.uuid4())) for i in items]
    data['estimator'] = dict(est or EST)
    p = tmp_path / name
    p.write_text(json.dumps(data), encoding='utf-8')
    assert win._canvas.open_project(str(p))
    app().processEvents()
    return win._canvas


def _norm(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def _eye_plan(az):
    """Plan (x, y) direction from the model centre to the camera at azimuth az."""
    return (-math.sin(az), -math.cos(az))


# ── bug 1: Front elevation faces the entry / porch (south) side of the U-plan ──

def test_b1_front_azimuth_is_the_south_entry_side(win, tmp_path):
    _open(win, tmp_path)
    items = win._scene_dicts_for_3d()
    assert v3.front_azimuth(items) == pytest.approx(math.pi)
    # and it does not depend on the order the scene hands the items over
    assert v3.front_azimuth(list(reversed(items))) == pytest.approx(math.pi)
    assert v3.front_azimuth(sorted(items, key=lambda d: str(d.get('type')))) == pytest.approx(math.pi)


def test_b1_scene_order_put_the_courtyard_slider_first(win, tmp_path):
    # the courtyard slider (west-facing, into the Patio) came before the entry door
    _open(win, tmp_path)
    doors = [d for d in win._scene_dicts_for_3d() if d.get('type') == 'door']
    styles = [d.get('door_style') for d in doors]
    assert 'entry' in styles and 'glass' in styles


def test_b1_four_elevations_around_the_entry_side(win, tmp_path):
    _open(win, tmp_path)
    win._act_show_3d()
    app().processEvents()
    view = win._viewer3d_dialog._view
    want = {'Front elevation': (0.0, 1.0), 'Rear elevation': (0.0, -1.0)}
    got = {}
    for name in ('Front elevation', 'Rear elevation', 'Left elevation', 'Right elevation'):
        view.set_elevation(name)
        got[name] = _eye_plan(view._cam['az'])
    fx, fy = got['Front elevation']
    assert fy > 0.99 and abs(fx) < 1e-6, got          # camera on the south (entry) side
    rx, ry = got['Rear elevation']
    assert ry < -0.99 and abs(rx) < 1e-6, got         # opposite side
    for name in ('Left elevation', 'Right elevation'):
        ex, ey = got[name]
        assert abs(ex) > 0.99 and abs(ey) < 1e-6, (name, got)   # 90 degrees to the sides
    assert got['Left elevation'][0] * got['Right elevation'][0] < 0
    assert want


def test_b1_default_corner_view_is_turned_to_the_front(win, tmp_path):
    _open(win, tmp_path)
    win._act_show_3d()
    app().processEvents()
    dlg = win._viewer3d_dialog
    assert dlg._view.front_az() == pytest.approx(math.pi)
    az, _el = v3.camera_view('Corner', dlg._view.front_az())
    ex, ey = _eye_plan(az)
    assert ey > 0.3                                   # the default view looks from the front side


def test_b1_plain_plans_keep_their_front(win, tmp_path):
    items = [
        {'type': 'room', 'x': 0.0, 'y': 0.0, 'w': 360.0, 'h': 288.0, 'label': 'Living'},
        {'type': 'door', 'x': 160.0, 'y': 288.0, 'width': 36.0, 'height': 80.0,
         'rotation': 180.0, 'door_style': 'entry'},
        {'type': 'door', 'x': 100.0, 'y': 0.0, 'width': 72.0, 'height': 80.0,
         'rotation': 0.0, 'door_style': 'glass', 'door_type': 'slider'},
        {'type': 'room', 'x': 60.0, 'y': -96.0, 'w': 240.0, 'h': 96.0, 'label': '',
         'kind': 'Patio'},
    ]
    _open(win, tmp_path, items, {'building_type': 'building', 'ceiling_ht_ft': 8.0}, 'plain.acad')
    sd = win._scene_dicts_for_3d()
    assert v3.front_azimuth(sd) == pytest.approx(math.pi)
    assert v3.front_azimuth(list(reversed(sd))) == pytest.approx(math.pi)


# ── bug 2: the 6 x 4 front bay with its own Ridge gets its own gable ──

def _bay_pieces(items):
    pcs = v3._wing_roof_pieces(items, 96.0, 6.0, 18.0) or []
    return pcs, [p for p in pcs if p.get('_bay')]


def test_b2_wing_pieces_split_the_bay_out():
    pcs, bays = _bay_pieces(copy.deepcopy(MED))
    assert len(bays) == 1
    b = bays[0]
    assert (b['x'], b['y'], b['w'], b['h']) == pytest.approx((-204.0, 168.0, 72.0, 48.0))
    assert b['ridge'] == 'y'
    left = [p for p in pcs if not p.get('_bay') and p['x'] == -240.0 and p['y'] == -72.0]
    assert len(left) == 1 and left[0]['h'] == pytest.approx(240.0)   # wing pulled back to y=168


@pytest.mark.parametrize('style', ['gable', 'hip'])
@pytest.mark.parametrize('rich', [True, False])
def test_b2_bay_has_its_own_front_gable(win, tmp_path, style, rich):
    _open(win, tmp_path)
    faces, *_ = win._build_3d_faces(style, rich=rich)
    front = []
    for f in faces:
        vs = f.get('v') or ()
        if f.get('m') not in ('gable', 'glass') or len(vs) != 3:
            continue
        ys = [p[1] for p in vs]
        xs = [p[0] for p in vs]
        if max(ys) - min(ys) < 0.5 and min(ys) > 200.0 and min(xs) >= BAY[0] - 4 and max(xs) <= BAY[2] + 4:
            front.append(f)
    assert len(front) == 1, [(f['m'], f['v']) for f in front]
    # no full-width wing gable across the bay front
    wide = [f for f in faces if f.get('m') == 'gable' and len(f.get('v') or ()) == 3
            and max(p[1] for p in f['v']) - min(p[1] for p in f['v']) < 0.5
            and min(p[1] for p in f['v']) > 200.0
            and max(p[0] for p in f['v']) - min(p[0] for p in f['v']) > 100.0]
    assert wide == []


@pytest.mark.parametrize('style', ['gable', 'hip'])
@pytest.mark.parametrize('rich', [True, False])
def test_b2_front_gable_glass_on_the_bay(win, tmp_path, style, rich):
    _open(win, tmp_path)
    win._set_plan_glass_gable('front')
    faces, *_ = win._build_3d_faces(style, rich=rich)
    gl = [f for f in faces if f.get('glass_gable')]
    assert len(gl) == 1, len(gl)
    ys = {round(p[1], 1) for p in gl[0]['v']}
    assert len(ys) == 1 and ys.pop() > 200.0
    xs = [p[0] for p in gl[0]['v']]
    assert min(xs) >= BAY[0] - 4 and max(xs) <= BAY[2] + 4


def test_b2_bay_without_ridge_keeps_the_old_roof():
    items = copy.deepcopy(MED)
    for d in items:
        d.pop('ridge_dir', None)
    pcs, bays = _bay_pieces(items)
    assert bays == []
    left = [p for p in pcs if p['x'] == -240.0 and p['y'] == -72.0]
    assert len(left) == 1 and left[0]['h'] == pytest.approx(288.0)
