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
