"""Ranch walk 2026-12-16 (Wren, Room tool only, on 7bd5aa3): follow-up fixes."""
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import viewer3d as v3


def _room(label, x, y, w, h, **kw):
    d = {'type': 'room', 'label': label, 'x': x, 'y': y, 'w': w, 'h': h}
    d.update(kw)
    return d


def _ranch():
    """The craftsman ranch Wren drew: an L house, a 12 ft garage, a bonus room over it."""
    return [
        _room('Living', -372, -132, 204, 204, height_in=108.0),
        _room('Kitchen/Dining', -168, -132, 168, 204),
        _room('Laundry', 0, -60, 84, 132),
        _room('Garage', 84, -204, 396, 276, height_in=144.0),
        _room('Master Bedroom', -372, 72, 168, 144),
        _room('Master Bath', -204, 72, 96, 144),
        _room('Bath 2', -108, 72, 84, 144),
        _room('Bedroom 2', -372, 216, 156, 144),
        _room('Bedroom 3', -216, 216, 156, 144),
        _room('Front Porch', -372, -204, 372, 72, kind='Porch'),
        _room('Bonus Room', 144, -192, 288, 252, _story=2, elev_in=144.0),
    ]


def _roof_faces(faces):
    return [f for f in faces if f.get('m') == 'roof' and len(f.get('v') or ()) >= 3]


def test_item1_wing_roofs_garage_and_bonus_plates():
    pieces = v3._wing_roof_pieces(_ranch(), 96.0, 6.0, 12.0)
    assert pieces, 'an L ranch with a garage gets roofs per wing'
    plates = sorted({round(p['plate_in']) for p in pieces})
    assert 96 in plates and 144 in plates and 240 in plates, plates
    house = [p for p in pieces if round(p['plate_in']) == 96]
    assert len(house) >= 2                       # main wing + the laundry wing
    main, wing = house[0], house[1]
    assert main['ridge'] != wing['ridge']        # cross gable: valleys, not one box gable
    # no wing covers the empty notch behind the garage
    for p in pieces:
        if p['_story'] == 1:
            assert not (p['x'] < 300 < p['x'] + p['w'] and p['y'] < 300 < p['y'] + p['h'])


def test_item1_one_rectangle_keeps_the_plain_gable():
    rect = [_room('A', 0, 0, 240, 360), _room('B', 240, 0, 120, 360)]
    assert v3._wing_roof_pieces(rect, 96.0, 6.0, 12.0) is None


def test_item1_model_roofs_cover_bonus_room_and_skip_the_notch():
    faces = v3.build_model(_ranch(), include_roof=True)
    roofs = _roof_faces(faces)
    assert roofs
    over_bonus = [f for f in roofs
                  if min(p[0] for p in f['v']) <= 150 and max(p[0] for p in f['v']) >= 426
                  and min(p[2] for p in f["v"]) >= 220.0]
    assert over_bonus                            # the bonus room has its own roof on top
    assert max(p[2] for f in over_bonus for p in f['v']) > 240.0
    for f in roofs:
        cx = sum(p[0] for p in f['v']) / len(f['v'])
        cy = sum(p[1] for p in f['v']) / len(f['v'])
        assert not (60 < cx < 460 and 120 < cy < 340), (cx, cy)   # the L's empty notch


def test_item1_garage_gets_a_front_overhead_door():
    doors = v3._auto_garage_doors(_ranch())
    assert len(doors) == 1
    d = doors[0]
    assert d['door_style'] == 'overhead' and d['width'] == 192.0 and d['height'] == 84.0
    assert d['y'] == -204 and d['rotation'] == 0.0     # the street (front) wall
    assert 84 < d['x'] and d['x'] + d['width'] < 480
    # a garage that already has an overhead door keeps it (no second door)
    items = _ranch() + [{'type': 'door', 'x': 200, 'y': -204, 'width': 108, 'height': 84,
                         'rotation': 0, 'door_style': 'overhead'}]
    assert v3._auto_garage_doors(items) == []
    # any door drawn in the garage walls (a 6 ft service door) means no auto door
    items = _ranch() + [{'type': 'door', 'x': 300, 'y': -204, 'width': 72, 'height': 80,
                         'rotation': 0}]
    assert v3._auto_garage_doors(items) == []
    # a door inside another room does not count
    items = _ranch() + [{'type': 'door', 'x': -300, 'y': 72, 'width': 36, 'rotation': 0}]
    assert len(v3._auto_garage_doors(items)) == 1
    # small garage wall -> 9 ft door
    small = [_room('Garage', 0, 0, 150, 240)]
    assert v3._auto_garage_doors(small)[0]['width'] == 108.0
    faces = v3.build_model(_ranch(), include_roof=False)
    assert any(f.get('m') == 'door' and all(abs(p[1] + 204) < 12 for p in f['v'])
               and max(p[0] for p in f['v']) - min(p[0] for p in f['v']) > 150
               for f in faces if f.get('v'))



# -- Qt window tests ---------------------------------------------------------------------

import pytest


@pytest.fixture
def win():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    import mainwindow
    w = mainwindow.MainWindow()
    w.resize(1100, 760)
    w.move(300, 120)
    w.show()
    app.processEvents()
    yield w
    w._est_settings_dirty = False
    try:
        w._canvas._undo_stack.setClean()
    except Exception:
        pass
    w.close()
    w.deleteLater()
    app.processEvents()


def _capture_dialog(monkeypatch, on_exec):
    import mainwindow
    from PySide6.QtWidgets import QDialog

    class Dlg(QDialog):
        def exec(self):
            return on_exec(self)

    monkeypatch.setattr(mainwindow, 'QDialog', Dlg)


def test_item2_starter_wizard_opens_centered_over_the_app(win, monkeypatch):
    seen = {}

    def on_exec(dlg):
        seen['center'] = dlg.frameGeometry().center()
        return 0

    _capture_dialog(monkeypatch, on_exec)
    assert win._act_starter_house() == []
    c, wc = seen['center'], win.frameGeometry().center()
    assert abs(c.x() - wc.x()) <= 2 and abs(c.y() - wc.y()) <= 2, (c, wc)


def test_item3_garage_wall_height_is_one_number(win, monkeypatch):
    import floorplan
    import mainwindow
    from PySide6.QtWidgets import QComboBox, QLabel
    assert mainwindow.GARAGE_DEFAULT_FT is floorplan.GARAGE_DEFAULT_FT
    assert floorplan.GARAGE_WALL_IN == floorplan.GARAGE_DEFAULT_FT * 12
    g = [d for d in floorplan.layout(3, 2, 1, '2') if d['label'] == 'Garage'][0]
    assert g['height_in'] == floorplan.GARAGE_WALL_IN
    # the Properties preset marks the same default
    pre = win._prop_room_preset
    i = pre.findData(float(floorplan.GARAGE_DEFAULT_FT * 12))
    assert i >= 0 and '(default)' in pre.itemText(i)
    seen = {}

    def on_exec(dlg):
        note = dlg.findChild(QLabel, 'starter_note').text()
        gw = dlg.findChild(QComboBox, 'starter_garage_walls')
        seen['default_note'] = note
        gw.setCurrentIndex(gw.findData(144.0))
        seen['note12'] = dlg.findChild(QLabel, 'starter_note').text()
        return 1

    _capture_dialog(monkeypatch, on_exec)
    made = win._act_starter_house()
    ft = floorplan.GARAGE_DEFAULT_FT
    assert f'gets {ft} ft walls' in seen['default_note'], seen
    assert '12 ft walls' in seen['note12']
    garage = [r for r in made if r.label == 'Garage'][0]
    assert garage.height_in == 144.0                  # what the note said


def test_item4_save_as_keeps_a_typed_extension_and_maps_dcad():
    import canvas
    assert canvas.normalize_save_path('C:/a/house.acad') == ('C:/a/house.acad', '')
    assert canvas.normalize_save_path('C:/a/house.ACAD')[0] == 'C:/a/house.ACAD'
    p, note = canvas.normalize_save_path('C:/a/ranch-7bd5aa3.dcad')
    assert p == str(canvas._Path('C:/a/ranch-7bd5aa3.acad')) and '.acad' in note
    assert canvas.normalize_save_path('C:/a/house')[0] == 'C:/a/house.acad'


def test_item4_save_as_dcad_writes_acad_and_says_so(win, monkeypatch, tmp_path):
    import canvas
    typed = tmp_path / 'ranch.dcad'
    monkeypatch.setattr(canvas, 'choose_file_path', lambda *a, **k: str(typed))
    monkeypatch.setattr(canvas, 'remember_file_dir', lambda p: None)
    assert win._canvas.save_project(force_dialog=True)
    assert (tmp_path / 'ranch.acad').is_file()
    assert not (tmp_path / 'ranch.dcad.acad').exists() and not typed.exists()
    assert win._canvas.project_path.endswith('ranch.acad')
    assert '.acad' in win.statusBar().currentMessage()


def test_item4_save_as_starts_in_the_active_profile(monkeypatch, tmp_path):
    from PySide6.QtCore import QSettings
    import canvas
    fmt0 = QSettings.defaultFormat()
    probe = QSettings(QSettings.Format.IniFormat, QSettings.Scope.UserScope, 'p', 'q').fileName()
    ini0 = str(canvas._Path(probe).parent.parent)
    prof = tmp_path / 'profile'
    iso = prof / 'AppData' / 'Roaming' / 'DennCad-test-settings'
    monkeypatch.setattr(canvas, '_LAST_FILE_DIR', None)
    try:
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(iso))
        start = canvas._Path(canvas.default_file_dir())
        assert start == (prof / 'Documents' / 'DennCad').resolve(), start
        # the last-used folder is kept in the profile's INI, read back from there
        work = tmp_path / 'jobs'
        work.mkdir()
        canvas.remember_file_dir(str(work / 'a.acad'))
        monkeypatch.setattr(canvas, '_LAST_FILE_DIR', None)
        assert canvas._Path(canvas.default_file_dir()) == work.resolve()
        ini = canvas._file_dir_settings().fileName()
        assert iso.resolve() in canvas._Path(ini).resolve().parents, ini
        assert 'last_file_dir' in open(ini).read()
    finally:
        QSettings.setDefaultFormat(fmt0)
        QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, ini0)


def test_item5_upper_floor_stands_on_the_room_below():
    items = [_room('Garage', 0, 0, 288, 264, height_in=144.0),
             _room('House', -360, 0, 360, 264),
             _room('Bonus', 24, 12, 240, 240, _story=2),
             _room('Upstairs', -360, 0, 360, 264, _story=2)]
    assert v3.floor_elevation_below(items[2], items, 96.0) == 144.0
    assert v3.floor_elevation_below(items[3], items, 96.0) == 96.0
    faces = v3.build_model(items, include_roof=False)
    # the bonus room's floor and walls start at 12 ft, the house's upstairs at 8 ft
    floors = [f for f in faces if f.get('m') == 'floor' and f.get('v')
              and all(30 <= p[0] <= 260 and 20 <= p[1] <= 240 for p in f['v'])]
    assert floors and max(p[2] for f in floors for p in f['v']) >= 143.0
    walls = [f for f in faces if f.get('m') == 'wall_ext' and f.get('v')
             and all(20 <= p[0] <= 270 and 8 <= p[1] <= 256 for p in f['v'])]
    assert walls and min(p[2] for f in walls for p in f['v'] if p[2] > 100) >= 143.0
    # an elevation typed on the room still wins
    items[2]['elev_in'] = 120.0
    v3._upper_floor_elevations(items, 96.0)
    assert items[2]['elev_in'] == 120.0


def test_item6_orbit_drag_turns_at_a_normal_rate():
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtCore import QEvent
    QApplication.instance() or QApplication([])
    w = v3.Viewer3DWidget()
    w.resize(800, 500)
    az0 = float(w._cam['az'])

    def ev(t, x, y, btn=Qt.MouseButton.LeftButton):
        return QMouseEvent(t, QPointF(x, y), QPointF(x, y), btn, btn, Qt.KeyboardModifier.NoModifier)

    w.mousePressEvent(ev(QEvent.Type.MouseButtonPress, 100, 200))
    for x in range(110, 310, 10):
        w.mouseMoveEvent(ev(QEvent.Type.MouseMove, x, 200))
    w.mouseReleaseEvent(ev(QEvent.Type.MouseButtonRelease, 300, 200))
    turned = abs(float(w._cam['az']) - az0)
    import math
    # Tudor walk bug 8 (Dec 17) supersedes the ranch walk's half turn: a CAD feel of about
    # 0.45 degrees per pixel, so a 200 px drag turns about 90 degrees (still a real turn).
    assert 75.0 <= math.degrees(turned) <= 105.0, math.degrees(turned)
    assert 0.0061 <= w.ORBIT_RAD_PER_PX <= 0.0088
    w.deleteLater()


def test_item6_submenus_survive_a_diagonal_move():
    from PySide6.QtWidgets import QApplication, QStyle
    QApplication.instance() or QApplication([])
    import qt_compat
    st = qt_compat.menu_style('Fusion')
    assert st.styleHint(QStyle.StyleHint.SH_Menu_SloppySubMenus)
    assert st.styleHint(QStyle.StyleHint.SH_Menu_SubMenuSloppyCloseTimeout) >= 1500
    assert st.styleHint(QStyle.StyleHint.SH_Menu_SubMenuPopupDelay) >= 250
    assert st.styleHint(QStyle.StyleHint.SH_Menu_SubMenuUniDirectionFailCount) >= 3
    assert st.baseStyle().name().lower() == 'fusion'        # same look, only the hints
    import pathlib
    src = (pathlib.Path(qt_compat.__file__).parent / 'main.py').read_text(encoding='utf-8')
    assert "menu_style('Fusion')" in src
