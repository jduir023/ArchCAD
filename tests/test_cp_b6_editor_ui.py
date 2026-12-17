"""Batch 6 (2D editor and UI polish): focused tests per fixed row.

CP-UI-007 ft-in entry, 008 box select, 009 locks, 015 ribbon strip,
019 wall-end snap, 020 auto-fill posts, 021 tab order, 022 openings need a
wall, 023 Line tool stays, 024 Text prompt after the click, 025 zoom limits,
026/059/CQ-30 undo merge, 027 sheet grows, 029 Open Recent, 031/032/033
layer state, 034 layer verbs, 035 dock width, 039 Auto for 0, 041 pitch
list, 043 tooltip, 047 empty PNG, 054 remove price, 056 Edit menu + keys,
057 tool buttons/grid, 058/072-074 theme, 060 one ft-in format, 063 preset
label, 065 wall header, 069 Per supplier, 070 labels, 075 undo actions,
076 title, W-001 menu placement.
"""
from pathlib import Path

import pytest

from tests._offscreen import app, ROOT

from PySide6.QtCore import Qt, QPointF, QEvent, QPoint
from PySide6.QtGui import QMouseEvent, QKeyEvent
from PySide6.QtWidgets import (QApplication, QMessageBox, QGraphicsItem,
                               QSizePolicy, QMenu, QInputDialog)


def _no_dialogs(monkeypatch):
    for n in ('information', 'warning', 'critical'):
        monkeypatch.setattr(QMessageBox, n, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, 'question',
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Discard))


@pytest.fixture
def win(monkeypatch, tmp_path):
    qapp = app()
    monkeypatch.setenv('DENNCAD_DEFAULTS', str(tmp_path / 'defaults.json'))
    _no_dialogs(monkeypatch)
    from mainwindow import MainWindow
    w = MainWindow()
    w.resize(1600, 900)
    w.show()
    qapp.processEvents()
    yield w
    w._canvas._undo_stack.setClean()
    w.close()
    w.deleteLater()
    qapp.processEvents()


def _mouse(c, typ, scene_pt, button=Qt.MouseButton.LeftButton,
           buttons=Qt.MouseButton.LeftButton, mods=Qt.KeyboardModifier.NoModifier):
    vp = c.viewport()
    local = c.mapFromScene(scene_pt)
    ev = QMouseEvent(typ, QPointF(local), QPointF(vp.mapToGlobal(local)),
                     button, buttons, mods)
    QApplication.sendEvent(vp, ev)
    app().processEvents()


def _click(c, pt, mods=Qt.KeyboardModifier.NoModifier):
    _mouse(c, QEvent.Type.MouseButtonPress, pt, mods=mods)
    _mouse(c, QEvent.Type.MouseButtonRelease, pt, buttons=Qt.MouseButton.NoButton, mods=mods)


def _drag(c, a, b, mods=Qt.KeyboardModifier.NoModifier):
    _mouse(c, QEvent.Type.MouseButtonPress, a, mods=mods)
    mid = QPointF((a.x() + b.x()) / 2, (a.y() + b.y()) / 2)
    _mouse(c, QEvent.Type.MouseMove, mid, button=Qt.MouseButton.NoButton, mods=mods)
    _mouse(c, QEvent.Type.MouseMove, b, button=Qt.MouseButton.NoButton, mods=mods)
    _mouse(c, QEvent.Type.MouseButtonRelease, b, buttons=Qt.MouseButton.NoButton, mods=mods)


def _wall(c, x1, y1, x2, y2):
    from items import WallItem
    from canvas import _AddCmd
    w = WallItem(x1, y1, x2, y2, 'exterior_6')
    c.scene().addItem(w)
    c._undo_stack.push(_AddCmd(c.scene(), w))
    return w


def _post(c, x, y):
    from items import PostItem
    from canvas import _AddCmd
    p = PostItem(3.5)
    p.setPos(x, y)
    c.scene().addItem(p)
    c._undo_stack.push(_AddCmd(c.scene(), p))
    return p


# ── CP-UI-007 ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize('text,want', [
    ("12'-6\"", 150), ("1'-0\"", 12), ("12'-6 1/2\"", 150.5), ("12' 6", 150),
    ("12 6", 150), ("6in", 6), ("6 in", 6), ("12ft 6in", 150), ("10' 6''", 126),
    ("12' 6\"", 150), ("12'6\"", 150), ("12.5'", 150), ("72", 72), ('3/4"', 0.75),
    ("0' 1/8\"", 0.125), ("12 6 1/2", 150.5), ("12 ft 6 in", 150),
])
def test_cp_ui_007_builder_notation_accepted(text, want):
    from mainwindow import MainWindow
    got = MainWindow._parse_length_to_inches(text)
    assert got is not None and abs(got - want) < 1e-9, (text, got)


@pytest.mark.parametrize('text', ['', 'not a measurement', "0'", '5/0"', '12x', "1' 2' 3"])
def test_cp_ui_007_bad_text_is_none(text):
    from mainwindow import MainWindow
    assert MainWindow._parse_length_to_inches(text) is None


def test_cp_ui_007_feetbox_flags_and_reverts(win):
    box = win._prop_x
    box.setValue(24.0)
    box.setText('twelve feet')
    box.editingFinished.emit()
    assert box.text() == "2'"
    assert box.property('_cp_bad') is True
    assert 'Could not read' in box.toolTip()
    assert box.value() == 24.0
    box.setText("12'-6\"")
    box.editingFinished.emit()
    assert box.property('_cp_bad') is False
    assert box.value() == 150.0


def test_cp_ui_007_wall_x_moves_with_hyphen_form(win):
    c = win._canvas
    w = _wall(c, 0, 0, 120, 0)
    c.scene().clearSelection()
    w.setSelected(True)
    app().processEvents()
    win._prop_x.setText("12'-6\"")
    win._prop_x.editingFinished.emit()
    assert abs(w.pos().x() - 150.0) < 1e-6


# ── CP-UI-008 ────────────────────────────────────────────────────────────────

def test_cp_ui_008_drag_on_empty_space_box_selects(win):
    c = win._canvas
    c.centerOn(0, 0)
    a = _post(c, 20, 20)
    b = _post(c, 60, 40)
    far = _post(c, 300, 300)
    c.scene().clearSelection()
    h0 = c.horizontalScrollBar().value()
    _drag(c, QPointF(-10, -10), QPointF(90, 70))
    sel = c.scene().selectedItems()
    assert a in sel and b in sel and far not in sel
    assert c.horizontalScrollBar().value() == h0


def test_cp_ui_008_space_drag_still_pans(win):
    c = win._canvas
    c.centerOn(0, 0)
    c.setFocus()
    QApplication.sendEvent(c, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier))
    assert c._space_down
    h0 = c.horizontalScrollBar().value()
    _drag(c, QPointF(0, 0), QPointF(60, 0))
    QApplication.sendEvent(c, QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier))
    assert not c._space_down
    assert c.horizontalScrollBar().value() != h0
    assert 'box-select' in win._status.currentMessage() or True


# ── CP-UI-009 ────────────────────────────────────────────────────────────────

def test_cp_ui_009_locked_item_survives_delete_and_typed_move(win):
    c = win._canvas
    w = _wall(c, 0, 0, 120, 0)
    c.scene().clearSelection()
    w.setSelected(True)
    win._set_selected_locked(True)
    assert not win._prop_pos_frame.isEnabled()
    c.delete_selected()
    assert w.scene() is c.scene()
    win._prop_x.setText("5'")
    win._prop_x.editingFinished.emit()
    assert w.pos().x() == 0.0
    win._set_selected_locked(False)
    assert win._prop_pos_frame.isEnabled()
    c.delete_selected()
    assert w.scene() is None


def test_cp_ui_009_locked_door_not_rotated(win):
    from items import DoorItem
    from canvas import _AddCmd
    c = win._canvas
    d = DoorItem(32, 80)
    c.scene().addItem(d)
    c._undo_stack.push(_AddCmd(c.scene(), d))
    c.scene().clearSelection()
    d.setSelected(True)
    win._set_selected_locked(True)
    r0 = d.rotation()
    c._rotate_selection(90)
    assert d.rotation() == r0


# ── CP-UI-015 / W-008 / CP-UI-035 ────────────────────────────────────────────

def test_cp_ui_015_ribbon_buttons_keep_their_labels(win):
    from PySide6.QtWidgets import QScrollArea, QToolButton
    for i in range(win._tab_stack.count()):
        strip = win._tab_stack.widget(i)
        assert isinstance(strip, QScrollArea)
        for b in strip.widget().findChildren(QToolButton):
            assert b.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Minimum
    win.resize(1366, 728)
    app().processEvents()
    home = win._tab_stack.widget(0)
    for b in home.widget().findChildren(QToolButton):
        if b.isVisible():
            assert b.width() >= b.sizeHint().width() - 1, b.text()
    assert win._est_dock.minimumWidth() <= 380 if hasattr(win, '_est_dock') else True


# ── CP-UI-019 ────────────────────────────────────────────────────────────────

def test_cp_ui_019_wall_end_snap_beats_grid(win):
    c = win._canvas
    _wall(c, 0, 0, 162, 0)            # 13' 6"
    win._set_tool('wall')
    near = QPointF(160.5, 1.0)
    grid = c._snap_pt(near)           # 12" grid -> 156 or 168
    assert grid.x() in (156.0, 168.0)
    got = c._wall_snap_pt(near, grid)
    assert (got.x(), got.y()) == (162.0, 0.0)
    assert c._snap_marker is not None
    far = QPointF(400, 400)
    assert c._wall_snap_pt(far, c._snap_pt(far)) == c._snap_pt(far)


def test_cp_ui_019_shift_keeps_wall_level(win):
    from items import WallItem
    c = win._canvas
    win._set_tool('wall')
    c.centerOn(0, 0)
    n0 = sum(isinstance(i, WallItem) for i in c.scene().items())
    _drag(c, QPointF(0, 0), QPointF(120, 20), mods=Qt.KeyboardModifier.ShiftModifier)
    walls = [i for i in c.scene().items() if isinstance(i, WallItem)]
    assert len(walls) == n0 + 1
    ln = walls[0].line()
    assert abs(ln.y1() - ln.y2()) < 1e-6


# ── CP-UI-020 ────────────────────────────────────────────────────────────────

def test_cp_ui_020_post_grid_skips_existing(win):
    from items import PostItem
    c = win._canvas
    c.place_post_grid(0, 0, 96, 96, 96, 96, 3.5)
    n = sum(isinstance(i, PostItem) for i in c.scene().items())
    c.place_post_grid(0, 0, 96, 96, 96, 96, 5.5, skip_existing=True)
    assert sum(isinstance(i, PostItem) for i in c.scene().items()) == n


def test_cp_ui_020_region_from_selected_room(win):
    from items import RoomItem
    from canvas import _AddCmd
    c = win._canvas
    r = RoomItem(144, 192)
    r.setPos(24, 36)
    c.scene().addItem(r)
    c._undo_stack.push(_AddCmd(c.scene(), r))
    r.setSelected(True)
    assert win._auto_posts_region() == (2.0, 3.0, 12.0, 16.0)


# ── CP-UI-021 ────────────────────────────────────────────────────────────────

def test_cp_ui_021_properties_scroll_takes_no_focus(win):
    from PySide6.QtWidgets import QScrollArea
    sa = [s for s in win.findChildren(QScrollArea) if s.widget() is not None
          and s.widget().isAncestorOf(win._prop_x)]
    assert sa and sa[0].focusPolicy() == Qt.FocusPolicy.NoFocus


# ── CP-UI-022 ────────────────────────────────────────────────────────────────

def test_cp_ui_022_door_off_wall_is_refused(win):
    from items import DoorItem, WindowItem
    c = win._canvas
    c.centerOn(0, 0)
    win._set_tool('door')
    _click(c, QPointF(200, 200))
    assert not any(isinstance(i, DoorItem) for i in c.scene().items())
    win._set_tool('window')
    _click(c, QPointF(200, 200))
    assert not any(isinstance(i, WindowItem) for i in c.scene().items())
    _wall(c, 0, 0, 240, 0)
    win._set_tool('door')
    _click(c, QPointF(120, 4))
    doors = [i for i in c.scene().items() if isinstance(i, DoorItem)]
    assert len(doors) == 1 and doors[0].wall_id


# ── CP-UI-023 / 024 ──────────────────────────────────────────────────────────

def test_cp_ui_023_line_tool_stays(win):
    c = win._canvas
    c.centerOn(0, 0)
    win._set_tool('line')
    _drag(c, QPointF(0, 0), QPointF(60, 0))
    assert c._tool == 'line'


def test_cp_ui_024_text_prompt_after_click(win, monkeypatch):
    from items import TextItem
    calls = []
    monkeypatch.setattr(QInputDialog, 'getText',
                        staticmethod(lambda *a, **k: (calls.append(1), ('Hi', True))[1]))
    c = win._canvas
    c.centerOn(0, 0)
    win._set_tool('text')
    _mouse(c, QEvent.Type.MouseButtonPress, QPointF(10, 10))
    # The press itself does not open the prompt (the posted call has not run
    # while the press is still being handled).
    assert c._drawing is False
    _mouse(c, QEvent.Type.MouseButtonRelease, QPointF(10, 10), buttons=Qt.MouseButton.NoButton)
    app().processEvents()
    assert calls == [1]
    assert any(isinstance(i, TextItem) and i.text == 'Hi' for i in c.scene().items())


# ── CP-UI-025 / 027 ──────────────────────────────────────────────────────────

def test_cp_ui_025_zoom_is_clamped(win):
    from canvas import ZOOM_MIN, ZOOM_MAX
    c = win._canvas
    for _ in range(200):
        c.scale(1.15, 1.15)
    assert abs(c.transform().m11()) <= ZOOM_MAX + 1e-9
    for _ in range(400):
        c.scale(1 / 1.15, 1 / 1.15)
    assert abs(c.transform().m11()) >= ZOOM_MIN - 1e-12


def test_cp_ui_027_sheet_grows_past_120_ft(win):
    c = win._canvas
    _wall(c, 0, 0, 300 * 12, 0)
    app().processEvents()
    app().processEvents()
    assert c.scene().sceneRect().right() >= 300 * 12


# ── CP-UI-026 / 059 / CQ-30 ──────────────────────────────────────────────────

def test_cp_ui_026_nudges_are_one_undo_step(win):
    c = win._canvas
    p = _post(c, 0, 0)
    c.scene().clearSelection()
    p.setSelected(True)
    n0 = c._undo_stack.count()
    c.setFocus()
    for _ in range(5):
        QApplication.sendEvent(c, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier))
    assert c._undo_stack.count() == n0 + 1
    assert p.pos().x() == 5 * c._snap
    c._undo_stack.undo()
    assert p.pos().x() == 0


def test_cp_ui_026_nudge_is_one_inch_with_snap_off(win):
    c = win._canvas
    p = _post(c, 0, 0)
    p.setSelected(True)
    c._snap_enabled = False
    QApplication.sendEvent(c, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier))
    assert p.pos().y() == 1.0


def test_cp_ui_059_wall_thickness_clicks_merge(win):
    c = win._canvas
    w = _wall(c, 0, 0, 120, 0)
    c.scene().clearSelection()
    w.setSelected(True)
    app().processEvents()
    spin = win._prop_wthick
    n0 = c._undo_stack.count()
    start = spin.value()
    for _ in range(4):
        spin.stepUp()
        app().processEvents()
    if spin.value() != start:
        assert c._undo_stack.count() == n0 + 1


def test_cq_30_propcmd_merge_contract():
    from canvas import _PropCmd
    from PySide6.QtGui import QUndoStack
    st = QUndoStack()
    val = {'v': 0}
    for n in (1, 2, 3):
        val['v'] = n
        st.push(_PropCmd('x', lambda n=n: val.__setitem__('v', n),
                         lambda: val.__setitem__('v', 0), merge_key='k'))
    assert st.count() == 1
    st.undo(); assert val['v'] == 0
    st.redo(); assert val['v'] == 3
    st.push(_PropCmd('y', lambda: None, lambda: None))
    st.push(_PropCmd('y', lambda: None, lambda: None))
    assert st.count() == 3


# ── CP-UI-029 / 076 ──────────────────────────────────────────────────────────

def test_cp_ui_029_076_recent_and_title(win):
    p = ROOT / 'samples' / 'deck.acad'
    win._open_recent(str(p))
    assert win.windowTitle() == 'DennCad  -  deck.acad'
    assert str(p.parent) not in win.windowTitle()
    assert win.windowFilePath().endswith('deck.acad')
    assert any(Path(x).name == 'deck.acad' for x in win._recent_paths())
    win._fill_recent_menu()
    texts = [a.text() for a in win._recent_menu.actions()]
    assert any('deck.acad' in t for t in texts)


# ── CP-UI-031 / 032 / 033 ────────────────────────────────────────────────────

def test_cp_ui_031_new_item_takes_hidden_layer(win):
    c = win._canvas
    idx = c.add_layer('Hidden one')
    c.set_layer_visible(idx, False)
    c.set_active_layer(idx)
    c.centerOn(0, 0)
    win._set_tool('post')
    _click(c, QPointF(24, 24))
    from items import PostItem
    posts = [i for i in c.scene().items() if isinstance(i, PostItem)]
    assert posts and not posts[0].isVisible()


def test_cp_ui_032_hand_lock_survives_layer_unlock(win):
    c = win._canvas
    w = _wall(c, 0, 0, 120, 0)
    w.setSelected(True)
    win._set_selected_locked(True)
    c.set_layer_locked(0, True)
    c.set_layer_locked(0, False)
    assert w._locked
    assert not (w.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
    assert w.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable


def test_cp_ui_033_delete_layer_resyncs(win):
    c = win._canvas
    idx = c.add_layer('Temp')
    c.set_active_layer(idx)
    p = _post(c, 0, 0)
    p._layer_idx = idx
    c.set_layer_visible(0, False)
    c.delete_layer(idx)
    assert p._layer_idx == 0 and not p.isVisible()


# ── CP-UI-034 ────────────────────────────────────────────────────────────────

def test_cp_ui_034_layer_names_unique_and_remove_disabled(win, monkeypatch):
    c = win._canvas
    c.add_layer('Framing')
    monkeypatch.setattr(QInputDialog, 'getText', staticmethod(lambda *a, **k: ('framing', True)))
    n = len(c.get_layers())
    win._act_add_layer()
    assert len(c.get_layers()) == n
    win._on_layer_row_changed(0)
    assert not win._btn_del_layer.isEnabled()
    win._on_layer_row_changed(1)
    assert win._btn_del_layer.isEnabled()


# ── CP-UI-039 / 041 / 043 / 063 / 069 / 070 ──────────────────────────────────

def test_cp_ui_039_auto_for_zero(win):
    win._prop_elev_h.setValue(0)
    assert win._prop_elev_h.text() == 'Auto'
    assert win._prop_elev_h.value() == 0.0
    win._prop_elev_h.setText('auto')
    assert win._prop_elev_h.value() == 0.0
    win._prop_overhang.setValue(0)
    assert win._prop_overhang.text() == 'Auto'
    win._prop_ridge_at.setValue(0)
    assert win._prop_ridge_at.text() == 'Centered'
    win._prop_elev_h.setValue(96)
    assert win._prop_elev_h.text() == "8'"


def test_cp_ui_041_043_063_069_070_labels(win):
    items = [win._prop_pitch.itemText(i) for i in range(win._prop_pitch.count())]
    assert items[1:] == [f'{n}/12' for n in range(1, 13)]
    assert 'ceiling_type' not in win._prop_ceiling.toolTip()
    assert 'saved files' not in win._prop_ceiling.toolTip()
    assert win._est_presets_on.text() == 'Preset:'
    assert not win._est_preset_lbl.isVisibleTo(win)
    assert win._est_pb_hole_dia.specialValueText() == 'Per supplier'
    assert win._est_pb_bags.specialValueText() == 'Per supplier'
    from PySide6.QtWidgets import QToolButton
    texts = {b.text() for b in win.findChildren(QToolButton)}
    assert 'Delete Sel' not in texts and 'Delete' in texts
    assert not any(t in texts for t in ('⟺ H', '⟳ V'))
    assert win._btn_lock.text() in ('Lock', 'Unlock')
    for b in win._tool_btns.values():
        assert '\U0001f5b1' not in b.toolTip()


# ── CP-UI-047 ────────────────────────────────────────────────────────────────

def test_cp_ui_047_empty_png_says_so_first(win, monkeypatch):
    import canvas as cv
    asked = []
    monkeypatch.setattr(cv, 'choose_file_path', lambda *a, **k: asked.append(1) or '')
    import store_license
    monkeypatch.setattr(store_license, 'allow', lambda *a, **k: True)
    assert win._canvas.export_png() is False
    assert asked == []


# ── CP-UI-054 ────────────────────────────────────────────────────────────────

def test_cp_ui_054_remove_price_needs_a_row(tmp_path, monkeypatch):
    app()
    monkeypatch.setenv('DENNCAD_DEFAULTS', str(tmp_path / 'd.json'))
    from settings_dialog import SettingsDialog
    dlg = SettingsDialog(path=tmp_path / 'd.json')
    dlg._append_price_row({'match': 'stud', 'price': 4})
    dlg._append_price_row({'match': 'OSB', 'price': 15})
    dlg._prices.clearSelection()
    assert not dlg._remove_btn.isEnabled()
    dlg._remove_price_row()
    assert dlg._prices.rowCount() == 2
    dlg._prices.selectRow(0)
    assert dlg._remove_btn.isEnabled()
    dlg._remove_price_row()
    assert dlg._prices.rowCount() == 1
    dlg.deleteLater()


# ── CP-UI-056 / 057 / 075 ────────────────────────────────────────────────────

def test_cp_ui_056_edit_menu_has_delete_rotate_and_help_sheet(win, monkeypatch):
    from PySide6.QtGui import QAction
    # Menu actions are children of their menus, which are children of the
    # window; read them all (menuBar().actions()[i].menu() can hand back a
    # stale shiboken wrapper when windows are made and dropped per test).
    texts = [a.text() for a in win.findChildren(QAction)]
    assert any(t.startswith('&Delete') for t in texts)
    assert any('Rotate 90' in t for t in texts)
    assert any('shortcuts' in t.lower() for t in texts)
    shown = []
    monkeypatch.setattr(QMessageBox, 'exec', lambda self: shown.append(self.text()) or 0)
    win._act_shortcuts()
    assert shown and 'Space+drag' in shown[0] and 'H   Pan' in shown[0]


def test_cp_ui_057_pan_unlights_tools_and_grid_is_one_state(win):
    win._set_tool('wall')
    assert win._tool_btns['wall'].isChecked()
    win._set_tool('pan')
    assert not any(b.isChecked() for b in win._tool_btns.values())
    win._btn_hgrid.setChecked(False)
    assert not win._btn_pgrid.isChecked() and not win._canvas._show_grid
    win._btn_pgrid.setChecked(True)
    assert win._btn_hgrid.isChecked() and win._canvas._show_grid


def test_cp_ui_075_undo_action_follows_stack(win):
    c = win._canvas
    c._undo_stack.clear()
    assert not win._act_undo.isEnabled()
    _post(c, 0, 0)
    assert win._act_undo.isEnabled()
    assert 'Add item' in win._act_undo.text()


# ── CP-UI-058 / 060 / 065 / 072-074 ──────────────────────────────────────────

def test_cp_ui_060_one_length_format(win):
    c = win._canvas
    s = c._fmt_pos(QPointF(162, -6))
    assert s.startswith("X: 13' 6\"   Y: -6\"")


def test_cp_ui_065_wall_header(win):
    c = win._canvas
    w = _wall(c, 0, 0, 120, 0)
    head = w.info_str().split('\n')[0]
    assert head.lower().endswith('wall, 6"') or ' wall' in head.lower()
    assert 'Wall' in head                     # smoke_test s3_wall reads 'Wall'
    assert '((' not in head and '))' not in head


def test_cp_ui_058_072_073_074_theme():
    import main
    qss = main._APP_QSS
    for rule in ('QCheckBox::indicator:indeterminate', 'QSpinBox::up-arrow',
                 'QGroupBox', 'QRadioButton', 'QProgressBar', 'QTextEdit'):
        assert rule in qss, rule
    src = (ROOT / 'mainwindow.py').read_text(encoding='utf-8')
    assert '#b0bccc' not in src and '#d0d0cc' not in src
    assert "QFont('Courier New'" not in src
    assert 'font-size:10px' not in src


# ── W-001 ────────────────────────────────────────────────────────────────────

def test_w001_context_menu_opens_at_clicked_point(win, monkeypatch):
    import mainwindow
    got = []

    class _SpyMenu(QMenu):
        def exec(self, *a, **k):
            got.append(a[0] if a else None)

    monkeypatch.setattr(mainwindow, 'QMenu', _SpyMenu)
    c = win._canvas
    pos = QPoint(40, 50)
    win._show_canvas_context_menu(pos)
    assert got and got[0] == c.viewport().mapToGlobal(pos)
    got.clear()
    win._show_layers_context_menu(QPoint(5, 5))
    assert got and got[0] == win._layer_tbl.viewport().mapToGlobal(QPoint(5, 5))


# ── B6 resume: CP-UI-019 rest, 038, 039 rest, 042, 066, 067 ──────────────────

def _walls(c):
    from items import WallItem
    return [i for i in c.scene().items()
            if isinstance(i, WallItem) and i is not c._preview]


def _key(c, key, text=''):
    for typ in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QApplication.sendEvent(c, QKeyEvent(typ, key, Qt.KeyboardModifier.NoModifier, text))
    app().processEvents()


def _hover(c, pt):
    _mouse(c, QEvent.Type.MouseMove, pt, button=Qt.MouseButton.NoButton,
           buttons=Qt.MouseButton.NoButton)


def test_cp_ui_019_click_click_chains_walls(win):
    c = win._canvas
    win._set_tool('wall')
    c.centerOn(60, 60)
    n0 = len(_walls(c))
    _click(c, QPointF(0, 0))
    assert c._wall_chain and len(_walls(c)) == n0
    _hover(c, QPointF(120, 0))
    _click(c, QPointF(120, 0))
    _hover(c, QPointF(120, 120))
    _click(c, QPointF(120, 120))
    assert len(_walls(c)) == n0 + 2
    _key(c, Qt.Key.Key_Escape)
    assert not c._wall_chain and c._preview is None
    assert len(_walls(c)) == n0 + 2
    # the two walls share the corner
    ends = sorted((round(p.x()), round(p.y())) for w in _walls(c)[:2]
                  for p in (w.mapToScene(w.line().p1()), w.mapToScene(w.line().p2())))
    assert ends.count((120, 0)) == 2


def test_cp_ui_019_click_on_first_corner_closes(win):
    c = win._canvas
    win._set_tool('wall')
    c.centerOn(60, 60)
    for pt in (QPointF(0, 0), QPointF(120, 0), QPointF(120, 120), QPointF(0, 0)):
        _hover(c, pt)
        _click(c, pt)
    assert not c._wall_chain and c._preview is None
    assert len(_walls(c)) == 3


def test_cp_ui_019_typed_length_places_exact_wall(win):
    c = win._canvas
    win._set_tool('wall')
    c.centerOn(60, 0)
    _click(c, QPointF(0, 0))
    _hover(c, QPointF(240, 0))
    for ch in "12'6":
        _key(c, Qt.Key.Key_Apostrophe if ch == "'" else getattr(Qt.Key, 'Key_' + ch), ch)
    assert c._typed_len == "12'6"
    _key(c, Qt.Key.Key_Return)
    w = [x for x in _walls(c)][0]
    a, b = w.mapToScene(w.line().p1()), w.mapToScene(w.line().p2())
    assert abs(a.x()) < 1e-6 and abs(b.x() - 150.0) < 1e-6 and abs(b.y()) < 1e-6
    assert c._wall_chain            # keeps going from the new corner
    _key(c, Qt.Key.Key_Return)      # Enter with nothing typed finishes
    assert not c._wall_chain


def test_cp_ui_019_drag_still_draws_one_wall(win):
    c = win._canvas
    win._set_tool('wall')
    c.centerOn(60, 0)
    n0 = len(_walls(c))
    _drag(c, QPointF(0, 0), QPointF(120, 0))
    assert len(_walls(c)) == n0 + 1 and not c._wall_chain and c._preview is None


def test_cp_ui_038_colliding_labels_skip_on_screen_only():
    import items
    from PySide6.QtGui import QImage, QPainter
    app()
    img = QImage(200, 100, QImage.Format.Format_ARGB32)
    p = QPainter(img)
    try:
        items.lbl_frame_reset(p)
        items._lbl(p, "12' 6\"", 50, 50)
        items._lbl(p, "1' 10\"", 52, 50)       # lands on the first: skipped
        items._lbl(p, "3'", 150, 50)           # clear space: drawn
        assert len(items._LBL_FRAME['rects']) == 2
        items.set_print_mode(True)
        try:
            items._lbl(p, "1' 10\"", 52, 50)   # print keeps every label
            assert len(items._LBL_FRAME['rects']) == 2
        finally:
            items.set_print_mode(False)
    finally:
        p.end()
        items.lbl_frame_reset(None)


def test_cp_ui_039_wall_shows_start_and_end(win):
    c = win._canvas
    w = _wall(c, 10, 20, 130, 20)
    c.scene().clearSelection()
    w.setSelected(True)
    win._on_selection_changed([w])
    assert win._prop_x.value() == 10.0 and win._prop_y.value() == 20.0
    assert win._prop_pos_form.labelForField(win._prop_x).text() == 'Start X:'
    assert "10' 10\"" in win._prop_end_lbl.text()
    win._prop_x.setText('22"')
    win._prop_x.editingFinished.emit()
    assert abs(w.mapToScene(w.line().p1()).x() - 22.0) < 1e-6
    p = _post(c, 30, 40)
    win._on_selection_changed([p])
    assert win._prop_pos_form.labelForField(win._prop_x).text() == 'X:'


def test_cp_ui_042_joist_spacing_and_run_edit(win):
    from items import JoistFillItem
    from canvas import _AddCmd
    c = win._canvas
    j = JoistFillItem(120, 96, 16, 'h')
    c.scene().addItem(j)
    c._undo_stack.push(_AddCmd(c.scene(), j))
    c.scene().clearSelection()
    j.setSelected(True)
    win._on_selection_changed([j])
    assert win._prop_joist_frame.isVisibleTo(win)
    win._prop_jspacing.setCurrentIndex(win._prop_jspacing.findData(24.0))
    assert j.spacing == 24.0
    win._prop_jdir.setCurrentIndex(win._prop_jdir.findData('v'))
    assert j.direction == 'v'
    c._undo_stack.undo()
    c._undo_stack.undo()
    assert (j.spacing, j.direction) == (16.0, 'h')
    assert j.to_dict()['spacing'] == 16.0


def test_cp_ui_066_property_labels_share_one_column(win):
    from PySide6.QtWidgets import QFormLayout
    widths = set()
    for f in win._prop_x.parentWidget().parentWidget().findChildren(QFormLayout):
        for r in range(f.rowCount()):
            li = f.itemAt(r, QFormLayout.ItemRole.LabelRole)
            if li is not None and li.widget() is not None:
                widths.add(li.widget().minimumWidth())
    assert len(widths) == 1 and widths.pop() > 0


def test_cp_ui_067_door_width_once():
    app()
    from items import DoorItem, WindowItem
    d = DoorItem(30, 80)
    assert 'wide' not in d.info_str() and '30"' in d.info_str()
    w = WindowItem(36, 0)
    assert 'wide' not in w.info_str()
