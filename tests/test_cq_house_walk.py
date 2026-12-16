"""Owner house click-through Dec 16, 2026 (Wren shots 146-176 on a9cb2c3)."""
import pytest
from PySide6.QtCore import QPointF, QPoint, Qt, QEvent
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QMessageBox

from tests._offscreen import app


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv('DENNCAD_DEFAULTS', str(tmp_path / 'defaults.json'))
    for n in ('information', 'warning', 'critical'):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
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


def _mouse(cv, typ, pos, button, buttons):
    p = QPointF(pos)
    g = QPointF(cv.viewport().mapToGlobal(QPoint(int(p.x()), int(p.y()))))
    return QMouseEvent(typ, p, g, button, buttons, Qt.KeyboardModifier.NoModifier)


def _drag(cv, a, b, button=Qt.MouseButton.LeftButton):
    NB = Qt.MouseButton.NoButton
    cv.mousePressEvent(_mouse(cv, QEvent.Type.MouseButtonPress, a, button, button))
    steps = 6
    for i in range(1, steps + 1):
        p = QPointF(a.x() + (b.x() - a.x()) * i / steps, a.y() + (b.y() - a.y()) * i / steps)
        cv.mouseMoveEvent(_mouse(cv, QEvent.Type.MouseMove, p, NB, button))
    cv.mouseReleaseEvent(_mouse(cv, QEvent.Type.MouseButtonRelease, b, button, NB))
    app().processEvents()


# 1. Pan tool drag moves the canvas
def test_pan_tool_drag_moves_the_canvas(win):
    from canvas import TOOL_PAN
    cv = win._canvas
    cv.set_tool(TOOL_PAN)
    for _ in range(4):
        cv.scale(2.0, 2.0)
    app().processEvents()
    h, v = cv.horizontalScrollBar(), cv.verticalScrollBar()
    h.setValue((h.minimum() + h.maximum()) // 2)
    v.setValue((v.minimum() + v.maximum()) // 2)
    h0, v0 = h.value(), v.value()
    _drag(cv, QPointF(400, 300), QPointF(300, 220))
    # the view follows the hand: dragged 100 px left / 80 px up (whole-pixel steps)
    assert abs(h.value() - (h0 + 100)) <= 6 and abs(v.value() - (v0 + 80)) <= 6, (h0, v0, h.value(), v.value())
    assert cv._tool == TOOL_PAN
    assert not cv.scene().items() or not any(it.isSelected() for it in cv.scene().items())

# 2. Style... works on a Room (and a Deck)
def test_style_dialog_colors_a_room_saves_and_undoes(win, monkeypatch):
    from PySide6.QtWidgets import QDialog, QPushButton
    from items import RoomItem
    cv = win._canvas
    room = RoomItem(144, 120)
    room.label = 'Bed'
    cv.scene().addItem(room)
    cv.scene().clearSelection()
    room.setSelected(True)
    seen = {}

    def fake_exec(dlg):
        btns = [b for b in dlg.findChildren(QPushButton) if hasattr(b, '_hex')]
        seen['n'] = len(btns)
        btns[0]._hex = '#aa3311'      # Room fill
        btns[1]._hex = '#22cc44'      # Room border
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog, 'exec', fake_exec)
    infos = []
    monkeypatch.setattr(QMessageBox, 'information',
                        staticmethod(lambda *a, **k: infos.append(a)))
    win._act_style_dialog()
    assert not infos and seen['n'] == 2
    assert room.fill_color == '#aa3311' and room.border_color == '#22cc44'
    assert room.brush().color().red() == 0xaa and room.brush().color().alpha() < 255
    assert room.pen().color().name() == '#22cc44'
    d = room.to_dict()
    assert d['fill'] == '#aa3311' and d['border'] == '#22cc44'
    back = RoomItem.from_dict(d)
    assert back.fill_color == '#aa3311' and back.pen().color().name() == '#22cc44'
    cv._undo_stack.undo()
    assert room.fill_color is None and room.border_color is None
    assert 'fill' not in room.to_dict()

# 3. Refresh 3D / F5 clears the out-of-date banner; a checked awning renders
HOUSE = {'type': 'room', 'id': 'h', 'x': 0, 'y': 0, 'w': 360, 'h': 240, 'label': 'Living'}
DECK = {'type': 'room', 'id': 'd', 'x': 60, 'y': 240, 'w': 192, 'h': 144, 'label': '',
        'kind': 'Deck', 'deck_height_in': 30}
COVER = {'style': 'awning', 'roofing': 'metal', 'pitch': 2.0}


def _cover_faces(faces):
    return [f for f in faces if f.get('detail') in ('coverpost', 'coverrafter')]


def test_awning_renders_over_a_deck_tool_deck():
    app()
    import viewer3d
    bare = viewer3d.build_model([HOUSE, DECK], include_roof=True)
    assert not _cover_faces(bare)
    faces = viewer3d.build_model([HOUSE, DECK], include_roof=True,
                                 pole={'deck_cover': dict(COVER)})
    cov = _cover_faces(faces)
    assert cov
    ys = [p[1] for f in cov for p in f['v']]
    assert min(ys) >= 240 - 1 and max(ys) <= 240 + 144 + 40      # over the deck, off the house
    pg = viewer3d.build_model([HOUSE, DECK], include_roof=True,
                              pole={'deck_cover': {'style': 'pergola'}})
    assert [f for f in pg if f.get('detail') == 'coverpost']


def _scene_house_and_deck(win):
    from items import RoomItem
    h = RoomItem(360, 240); h.label = 'Living'
    d = RoomItem(192, 144); d.kind = 'Deck'; d.deck_height_in = 30; d.setPos(60, 240)
    for it in (h, d):
        win._canvas.scene().addItem(it)
    app().processEvents()
    return h, d


def test_refresh_3d_clears_the_banner_and_a_cover_pick_rebuilds(win):
    _scene_house_and_deck(win)
    win._act_show_3d()
    app().processEvents()
    dlg = win._viewer3d_dialog
    assert dlg is not None
    lab = dlg._denncad_stale_label
    win._mark_3d_stale()
    assert win._3d_is_stale() and lab.isVisibleTo(dlg)
    win._refresh_3d_now()                       # same plan: still rebuilds and clears
    assert not win._3d_is_stale() and not lab.isVisibleTo(dlg)
    assert not _cover_faces(dlg._view._faces)
    win._set_deck_opts(cover='awning', cover_roofing='metal')   # 3D right-click pick
    app().processEvents()
    assert _cover_faces(dlg._view._faces)
    assert not win._3d_is_stale() and not lab.isVisibleTo(dlg)
    k1 = dlg._denncad_primed_key
    win._set_deck_opts(cover='none')
    app().processEvents()
    assert not _cover_faces(dlg._view._faces) and dlg._denncad_primed_key != k1
    dlg.close()
    win._est_settings_dirty = False             # no Save prompt on close

# 4. Tab / Alt-click cycles overlapping items (upper deck over the 1st-floor deck)
def test_tab_and_alt_click_cycle_overlapping_decks(win, monkeypatch):
    from PySide6.QtGui import QKeyEvent
    from items import RoomItem
    from canvas import TOOL_SELECT
    cv = win._canvas
    cv.set_tool(TOOL_SELECT)
    low = RoomItem(192, 144); low.kind = 'Deck'; low.story = 1; low.setPos(0, 0)
    up = RoomItem(192, 144); up.kind = 'Deck'; up.story = 2; up.setPos(0, 0)
    for it in (low, up):
        cv.scene().addItem(it)
    app().processEvents()
    vp = cv.mapFromScene(QPointF(96, 72))
    stack = [it for it in cv._selectable_stack(vp) if it in (low, up)]
    assert len(stack) == 2
    cv.scene().clearSelection()
    picks = [cv.cycle_pick(vp) for _ in range(3)]
    assert picks[0] is not picks[1] and picks[2] is picks[0]
    assert {picks[0], picks[1]} == {low, up}
    assert cv.scene().selectedItems() == [picks[2]]
    # Tab key at the cursor
    monkeypatch.setattr(cv, '_cursor_view_pos', lambda: vp)
    before = cv.scene().selectedItems()[0]
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Tab, Qt.KeyboardModifier.NoModifier)
    assert cv.event(ev) is True
    after = cv.scene().selectedItems()
    assert len(after) == 1 and after[0] is not before
    # Alt-click
    ALT = Qt.KeyboardModifier.AltModifier
    L = Qt.MouseButton.LeftButton
    g = QPointF(cv.viewport().mapToGlobal(vp))
    cur = cv.scene().selectedItems()[0]
    cv.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, QPointF(vp), g, L, L, ALT))
    cv.mouseReleaseEvent(QMouseEvent(QEvent.Type.MouseButtonRelease, QPointF(vp), g, L,
                                     Qt.MouseButton.NoButton, ALT))
    app().processEvents()
    sel = cv.scene().selectedItems()
    assert len(sel) == 1 and sel[0] is not cur and sel[0] in (low, up)
    assert low.pos() == QPointF(0, 0) and up.pos() == QPointF(0, 0)    # a pick, not a move

# 5. Deck cover / awning in plan Properties and the plan right-click menu (same data as 3D)
def _menu_titles(menu):
    out = []
    for a in menu.actions():
        out.append(a.text())
        if a.menu() is not None:
            out.extend('>' + t for t in _menu_titles(a.menu()))
    return out


def _capture_menu(win, monkeypatch, pos, during=None):
    import mainwindow
    from PySide6.QtWidgets import QMenu
    got = {}

    class _Menu(QMenu):                 # PySide's QMenu.exec cannot be patched on the class
        def exec(self, *a, **k):
            got['menu'] = self
            got['titles'] = _menu_titles(self)
            if during is not None:
                during(self, got)
            return None
    monkeypatch.setattr(mainwindow, 'QMenu', _Menu)
    win._show_canvas_context_menu(pos)
    return got


def test_deck_cover_in_plan_properties_and_right_click(win, monkeypatch):
    import deck_cover
    h, d = _scene_house_and_deck(win)
    cv = win._canvas
    cv.scene().clearSelection()
    d.setSelected(True)
    app().processEvents()
    cov = win._prop_deck_cover
    assert cov.isVisibleTo(win) and cov.currentIndex() == 0
    i = [c[0] for c in deck_cover.CHOICES].index('Awning, shingle roof')
    cov.setCurrentIndex(i)
    cov.activated.emit(i)
    assert win._deck_opt('cover') == 'awning' and win._deck_opt('cover_roofing') == 'shingles'
    # the plan menu on the deck shows the same pick, and changing it there updates Properties
    def during(menu, got):
        sub = next(a.menu() for a in menu.actions() if a.text().startswith('Deck cover'))
        acts = {a.text(): a for a in sub.actions()}
        got['checked'] = [t for t, a in acts.items() if a.isChecked()]
        acts['Pergola (open slats)'].trigger()
    got = _capture_menu(win, monkeypatch, cv.mapFromScene(QPointF(150, 300)), during)
    assert 'Deck cover (awning / pergola)' in got['titles']
    assert got['checked'] == ['Awning, shingle roof']
    assert win._deck_opt('cover') == 'pergola'
    assert cov.currentText() == 'Pergola (open slats)'
    # 3D builds from the same data
    faces, *_ = win._build_3d_faces('gable')
    assert [f for f in faces if f.get('detail') == 'coverpost']
    # a plain room shows no cover row and no cover menu
    cv.scene().clearSelection()
    h.setSelected(True)
    app().processEvents()
    assert not cov.isVisibleTo(win)
    got = _capture_menu(win, monkeypatch, cv.mapFromScene(QPointF(30, 30)))
    assert not cov.isVisibleTo(win)
    # item 8 puts Deck cover in the plan right-click menu for every selection
    assert 'Deck cover (awning / pergola)' in got['titles']


def test_room_right_click_offers_style(win, monkeypatch):
    from items import RoomItem
    room = RoomItem(144, 120)
    win._canvas.scene().addItem(room)
    win._canvas.scene().clearSelection()
    room.setSelected(True)
    got = _capture_menu(win, monkeypatch, win._canvas.mapFromScene(QPointF(70, 60)))
    assert any(t.startswith('St&yle') for t in got['titles'])

# 6. Room Properties wall height + Garage preset (9-15 ft, 10 ft default)
def test_room_height_field_and_garage_preset(win):
    from items import RoomItem
    cv = win._canvas
    g = RoomItem(288, 288)
    cv.scene().addItem(g)
    cv.scene().clearSelection()
    g.setSelected(True)
    app().processEvents()
    pre = win._prop_room_preset
    assert pre.isVisibleTo(win) and win._prop_h_row.isVisibleTo(win)
    assert pre.currentText() == 'House walls (Auto)'
    labels = [pre.itemText(i) for i in range(pre.count())]
    garage = [t for t in labels if t.startswith('Garage')]
    assert garage[0].startswith('Garage 9 ft') and garage[-1].startswith('Garage 15 ft')
    assert [t for t in garage if 'default' in t] == ['Garage 10 ft  (default)']
    i = labels.index('Garage 10 ft  (default)')
    pre.setCurrentIndex(i)
    pre.activated.emit(i)
    assert g.height_in == 120.0 and g.label == 'Garage'
    assert g.to_dict()['height_in'] == 120.0
    assert RoomItem.from_dict(g.to_dict()).height_in == 120.0
    assert abs(win._prop_elev_h.value() - 120.0) < 0.01
    cv._undo_stack.undo()
    assert g.height_in is None and g.label == ''
    # typed height in the Height field
    win._prop_elev_h.setValue(132.0)
    win._prop_commit_elev()
    for _ in range(3):
        app().processEvents()
    assert g.height_in == 132.0
    # a deck has no wall height row
    d = RoomItem(120, 96); d.kind = 'Deck'; d.setPos(400, 0)
    cv.scene().addItem(d)
    cv.scene().clearSelection()
    d.setSelected(True)
    app().processEvents()
    assert not pre.isVisibleTo(win) and not win._prop_h_row.isVisibleTo(win)


def test_garage_walls_follow_the_room_height_in_3d_and_takeoff():
    app()
    import viewer3d
    from estimator import MaterialEstimator
    garage = {'type': 'room', 'id': 'g', 'x': 0, 'y': 0, 'w': 288, 'h': 288,
              'label': 'Garage', 'height_in': 120.0}
    faces = viewer3d.build_model([garage], include_roof=True, wall_height_in=96)
    zs = [p[2] for f in faces if f.get('m') == 'roof' for p in f['v']]
    assert min(zs) >= 120.0 - 24.0          # the roof sits on 10 ft walls, not 8 ft
    base = viewer3d.build_model([dict(garage, height_in=None)], include_roof=True,
                                wall_height_in=96)
    zb = [p[2] for f in base if f.get('m') == 'roof' for p in f['v']]
    assert abs((min(zs) - min(zb)) - 24.0) < 1.0
    # take-off: walls built from the room carry its height
    house = {'type': 'room', 'id': 'h', 'x': 288, 'y': 0, 'w': 360, 'h': 288, 'label': 'Living'}
    est = MaterialEstimator()
    model = est._building_model([house, garage], [], True, 1)
    walls = est._walls_from_rooms(model)
    tall = [w for w in walls if w.get('height_in') == 120.0]
    short = [w for w in walls if not w.get('height_in')]
    assert tall and short
    # the garage's own outer walls (x = 0 edge) are 10 ft; the house's far wall is not
    assert any(abs(w['x1']) < 0.1 and abs(w['x2']) < 0.1 for w in tall)
    assert not any(abs(w['x1'] - 648) < 0.1 and abs(w['x2'] - 648) < 0.1 for w in tall)
    plain = est._walls_from_rooms(est._building_model([house, dict(garage, height_in=None)], [], True, 1))
    assert not any(w.get('height_in') for w in plain)

# 7. Floor switch on the toolbar ghosts the floor below
def test_floor_switch_ghosts_the_floor_below(win):
    from items import RoomItem
    cv = win._canvas
    down = RoomItem(240, 192); down.story = 1
    up = RoomItem(144, 120); up.story = 2; up.setPos(24, 24)
    for it in (down, up):
        cv.scene().addItem(it)
    app().processEvents()
    tb = win._tb_floor
    assert win._house_toolbar.isVisibleTo(win)
    i2 = tb.findData(2)
    tb.setCurrentIndex(i2)
    tb.activated.emit(i2)
    app().processEvents()
    assert cv._plan_floor == 2
    assert down.isVisible() and down.opacity() < 0.5
    assert not (down.flags() & down.GraphicsItemFlag.ItemIsSelectable)
    assert up.isVisible() and up.opacity() == 1.0
    assert up.flags() & up.GraphicsItemFlag.ItemIsSelectable
    assert cv._elev_story == 2                   # new rooms go on the 2nd floor
    # a click over both picks the upstairs room, never the ghost
    vp = cv.mapFromScene(QPointF(60, 60))
    assert [it for it in cv._selectable_stack(vp) if it in (down, up)] == [up]
    i1 = tb.findData(1)
    tb.setCurrentIndex(i1)
    tb.activated.emit(i1)
    app().processEvents()
    assert not up.isVisible() and down.isVisible() and down.opacity() == 1.0
    assert down.flags() & down.GraphicsItemFlag.ItemIsSelectable
    ia = tb.findData('all')
    tb.setCurrentIndex(ia)
    tb.activated.emit(ia)
    app().processEvents()
    assert cv._plan_floor is None and up.isVisible() and down.isVisible()
    assert down.opacity() == 1.0 and up.opacity() == 1.0
    # the Design ribbon Show combo and the toolbar stay in step
    win._cmb_plan_floor.setCurrentIndex(win._cmb_plan_floor.findData(2))
    assert tb.currentData() == 2

# 8. House toolbar + plan right-click carry items 3-7; toolbar floats and remembers
def test_house_toolbar_and_right_click_have_items_3_to_7(win, monkeypatch):
    import mainwindow
    h, d = _scene_house_and_deck(win)
    tb = win._house_toolbar
    from PySide6.QtWidgets import QToolButton
    labels = [b.text() for b in tb.findChildren(QToolButton)] + [a.text() for a in tb.actions()]
    for want in ('Refresh 3D', 'Next overlap', 'Deck cover', 'Room walls'):
        assert want in labels, labels
    assert win._tb_floor.count() == 3
    got = _capture_menu(win, monkeypatch, win._canvas.mapFromScene(QPointF(30, 30)))
    for want in ('Refresh 3D  (F5)', 'Pick next overlapping item  (Tab / Alt-click)',
                 'Deck cover (awning / pergola)', 'Room walls (Garage 9-15 ft)', 'Floor'):
        assert want in got['titles'], (want, got['titles'])
    # toolbar buttons act: deck cover from the toolbar button menu
    m = win._tb_btn_cover.menu()
    m.aboutToShow.emit()
    next(a for a in m.actions() if a.text() == 'Awning, metal roof').trigger()
    assert win._deck_opt('cover') == 'awning'
    assert win._prop_deck_cover.currentText() == 'Awning, metal roof'
    # room walls from the toolbar: Garage 10 ft on the selected room
    win._canvas.scene().clearSelection()
    h.setSelected(True)
    m = win._tb_btn_walls.menu()
    m.aboutToShow.emit()
    assert m.isEnabled()
    next(a for a in m.actions() if a.text().startswith('Garage 10 ft')).trigger()
    assert h.height_in == 120.0


def test_house_toolbar_floats_and_remembers_where_it_was_left(win, monkeypatch, tmp_path):
    import mainwindow
    from PySide6.QtCore import QSettings
    from mainwindow import MainWindow
    ini = str(tmp_path / 'tb.ini')
    monkeypatch.setattr(mainwindow, 'QSettings',
                        lambda *a, **k: QSettings(ini, QSettings.Format.IniFormat))
    tb = win._house_toolbar
    assert tb.isMovable() and tb.isFloatable() and not tb.isFloating()
    win._float_house_toolbar()
    app().processEvents()
    assert tb.isFloating()
    tb.move(140, 160)
    app().processEvents()
    left = tb.geometry().getRect()
    win._save_house_toolbar_pos()
    w2 = MainWindow()
    w2.resize(1600, 900)
    w2.show()
    app().processEvents()
    tb2 = w2._house_toolbar
    assert tb2.isFloating() and tb2.geometry().getRect() == left
    w2._dock_house_toolbar()
    app().processEvents()
    assert not tb2.isFloating()
    w2._canvas._undo_stack.setClean()
    w2._est_settings_dirty = False
    w2.close()
    w3 = MainWindow()
    w3.show()
    app().processEvents()
    assert not w3._house_toolbar.isFloating()
    w3._canvas._undo_stack.setClean()
    w3._est_settings_dirty = False
    w3.close()
    w3.deleteLater()
    w2.deleteLater()

# 9. Starter-house wizard: beds, baths, stories, garage -> editable rooms
def test_starter_house_wizard_makes_editable_rooms(win, monkeypatch):
    from PySide6.QtWidgets import QDialog, QSpinBox, QComboBox
    import floorplan as starter_house
    from items import RoomItem
    cv = win._canvas
    plan = starter_house.layout(3, 2, 2, '2')
    labels = [d['label'] for d in plan]
    assert sum(1 for l in labels if l.startswith('Bedroom')) == 3
    assert sum(1 for l in labels if l.startswith('Bath')) == 2
    assert 'Garage' in labels
    assert {d['story'] for d in plan if d['label'].startswith('Bedroom')} == {2}
    assert [d for d in plan if d['label'] == 'Garage'][0]['height_in'] == 120.0
    # rooms on one floor do not overlap
    for st in (1, 2):
        rs = [d for d in plan if d['story'] == st]
        for i, a in enumerate(rs):
            for b in rs[i + 1:]:
                ox = min(a['x'] + a['w'], b['x'] + b['w']) - max(a['x'], b['x'])
                oy = min(a['y'] + a['h'], b['y'] + b['h']) - max(a['y'], b['y'])
                assert ox <= 0.01 or oy <= 0.01, (a, b)

    def fake_exec(dlg):
        spins = dlg.findChildren(QSpinBox)
        spins[0].setValue(4)
        spins[1].setValue(2)
        for c in dlg.findChildren(QComboBox):
            if c.findData(2) >= 0 and c.findText('2 stories') >= 0:
                c.setCurrentIndex(c.findText('2 stories'))
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(QDialog, 'exec', fake_exec)
    made = win._act_starter_house()
    assert made and all(isinstance(r, RoomItem) for r in made)
    assert sum(1 for r in made if r.label.startswith('Bedroom')) == 4
    assert any(r.label == 'Garage' and r.height_in == 120.0 for r in made)
    assert all(r.flags() & r.GraphicsItemFlag.ItemIsMovable for r in made)
    n = len(made)
    cv._undo_stack.undo()
    assert not [it for it in cv.scene().items() if isinstance(it, RoomItem)]
    cv._undo_stack.redo()
    assert len([it for it in cv.scene().items() if isinstance(it, RoomItem)]) == n
    # a second starter house lands beside the first, not on top of it
    right = max(r.sceneBoundingRect().right() for r in made)
    more = win._add_starter_house(2, 1, 1, 'none')
    assert min(r.sceneBoundingRect().left() for r in more) >= right
    # toolbar and right-click offer it
    from PySide6.QtWidgets import QToolButton
    assert 'Starter house' in [b.text() for b in win._house_toolbar.findChildren(QToolButton)]
    got = _capture_menu(win, monkeypatch, cv.mapFromScene(QPointF(-500, -500)))
    assert 'Starter house…' in got['titles']
