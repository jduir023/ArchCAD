"""FAIL 3: JoistFill resize handles, Properties size, undo, save/open."""
from tests._offscreen import app
from PySide6.QtCore import QPointF
from pathlib import Path
import tempfile


def test_fail3_joist_resize_properties_undo_roundtrip():
    qapp = app()
    from mainwindow import MainWindow
    from items import JoistFillItem, _GeomResizeCmd

    w = MainWindow()
    qapp.processEvents()
    joist = JoistFillItem(120, 96)
    joist.setPos(10, 20)
    w._canvas.scene().addItem(joist)
    joist.setSelected(True)
    w._on_selection_changed(w._canvas.scene().selectedItems())
    qapp.processEvents()

    assert not w._prop_size_frame.isHidden()
    assert abs(w._prop_w.value() - 120) < 1e-6
    assert abs(w._prop_h.value() - 96) < 1e-6
    pts = joist._handle_points()
    assert len(pts) == 4
    assert joist._hit_handle(pts[2]) == 3

    w._prop_w.setValue(180)
    w._prop_h.setValue(144)
    w._prop_commit_wh()
    qapp.processEvents()
    assert abs(joist.w - 180) < 1e-6 and abs(joist.h - 144) < 1e-6
    w._canvas._undo_stack.undo()
    assert abs(joist.w - 120) < 1e-6 and abs(joist.h - 96) < 1e-6
    w._canvas._undo_stack.redo()
    assert abs(joist.w - 180) < 1e-6 and abs(joist.h - 144) < 1e-6

    # SE handle: keep origin, grow to 200 x 160
    joist.prepareGeometryChange()
    joist.w, joist.h = 180, 144
    joist.setPos(10, 20)
    joist.update()
    old = joist._geom_state()
    joist.prepareGeometryChange()
    joist._resize_from_handle(3, QPointF(200, 160))
    joist.update()
    new = joist._geom_state()
    w._canvas._undo_stack.push(_GeomResizeCmd(joist, old, new, 'Resize joist fill'))
    assert abs(joist.w - 200) < 0.51 and abs(joist.h - 160) < 0.51, (joist.w, joist.h, joist.pos())
    assert abs(joist.pos().x() - 10) < 0.51 and abs(joist.pos().y() - 20) < 0.51
    w._canvas._undo_stack.undo()
    assert abs(joist.w - 180) < 1e-6 and abs(joist.h - 144) < 1e-6
    assert abs(joist.pos().x() - 10) < 1e-6

    with tempfile.TemporaryDirectory() as td:
        path = str(Path(td) / 'joist.acad')
        w._canvas.project_path = path
        assert w._canvas.save_project()
        w._canvas.new_project()
        assert w._canvas.open_project(path)
        found = [i for i in w._canvas.scene().items() if isinstance(i, JoistFillItem)]
        assert len(found) == 1
        assert abs(found[0].w - 180) < 1e-6 and abs(found[0].h - 144) < 1e-6
        assert abs(found[0].pos().x() - 10) < 1e-6

    w.close()
    qapp.processEvents()
    print('test_fail3_joist_resize_properties_undo_roundtrip: PASS')


if __name__ == '__main__':
    test_fail3_joist_resize_properties_undo_roundtrip()
