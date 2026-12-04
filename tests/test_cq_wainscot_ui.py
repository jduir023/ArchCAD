"""Wainscot per-wall UI: right-click submenu, dock combo, undo/redo (owner t809u)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.test_cq_wainscot import _make_window


def _house(w):
    from items import WallItem
    pts = [(0, 0), (480, 0), (480, 360), (0, 360)]
    walls = []
    for i in range(4):
        a, b = pts[i], pts[(i + 1) % 4]
        it = WallItem(a[0], a[1], b[0], b[1], 'exterior_6')
        w._canvas.scene().addItem(it)
        walls.append(it)
    inner = WallItem(240, 0, 240, 360, 'interior')
    w._canvas.scene().addItem(inner)
    return walls, inner


def _select(w, items):
    w._canvas.scene().clearSelection()
    for i in items:
        i.setSelected(True)


def test_selected_only_undo_redo_and_menu():
    from PySide6.QtWidgets import QMenu
    w = _make_window()
    walls, inner = _house(w)
    assert all(not x.wainscot_off for x in walls)
    assert w._est_wain_scope.currentData() == 'all'
    _select(w, walls[:2])
    w._wain_only_selected()
    assert [x.wainscot_off for x in walls] == [False, False, True, True]
    assert not inner.wainscot_off          # interior walls are never touched
    assert w._est_wain_scope.currentData() == 'selected'
    assert '2 of 4' in w._est_wain_scope.itemText(1)
    w._canvas._undo_stack.undo()
    assert all(not x.wainscot_off for x in walls)
    assert w._est_wain_scope.currentData() == 'all'
    w._canvas._undo_stack.redo()
    assert [x.wainscot_off for x in walls] == [False, False, True, True]
    # toggle the selected ones off, then Apply to all, then Clear
    _select(w, [walls[0]])
    w._wain_set_selected(False)
    assert walls[0].wainscot_off
    w._wain_all()
    assert all(not x.wainscot_off for x in walls)
    w._wain_none()
    assert all(x.wainscot_off for x in walls) and not inner.wainscot_off
    w._canvas._undo_stack.undo()
    assert all(not x.wainscot_off for x in walls)
    # menu shape
    m = QMenu()
    _select(w, [walls[0]])
    w._add_wainscot_menu(m, [walls[0]])
    sub_act = [a for a in m.actions() if a.menu()][0]
    sub = sub_act.menu()
    texts = [a.text() for a in sub.actions() if a.text()]
    assert 'Wainscot on this wall' in texts and 'Apply to all walls' in texts
    chk = [a for a in sub.actions() if a.text() == 'Wainscot on this wall'][0]
    assert chk.isChecked()
    chk.trigger()
    assert walls[0].wainscot_off
    m2 = QMenu()
    w._add_wainscot_menu(m2, [])
    assert not m2.actions()


def test_dock_combo_applies_selection():
    w = _make_window()
    walls, _inner = _house(w)
    _select(w, walls[1:3])
    w._est_wain_scope.setCurrentIndex(1)
    w._est_on_wain_scope()
    assert [x.wainscot_off for x in walls] == [True, False, False, True]
    w._est_wain_scope.setCurrentIndex(0)
    w._est_on_wain_scope()
    assert all(not x.wainscot_off for x in walls)

