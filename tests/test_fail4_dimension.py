"""FAIL 4: Dimension endpoint handles, Properties length, undo, save/open."""
from tests._offscreen import app
from PySide6.QtCore import QPointF
from pathlib import Path
import tempfile
import math


def test_fail4_dimension_resize_properties_undo_roundtrip():
    qapp = app()
    from mainwindow import MainWindow
    from items import DimensionItem, _GeomResizeCmd, _ft

    w = MainWindow()
    qapp.processEvents()
    dim = DimensionItem(120, 0, 24)
    dim.setPos(0, 0)
    w._canvas.scene().addItem(dim)
    dim.setSelected(True)
    w._on_selection_changed(w._canvas.scene().selectedItems())
    qapp.processEvents()

    assert w._prop_size_frame.isHidden()
    assert not w._prop_line_frame.isHidden()
    assert abs(w._parse_length_to_inches(w._prop_line_length.text()) - 120) < 0.1

    pts = dim._handle_points()
    assert len(pts) == 2
    assert dim._hit_handle(pts[0]) == 1
    assert dim._hit_handle(pts[1]) == 2

    w._prop_line_length.setText(_ft(16))  # 16 ft = 192 in
    w._prop_commit_line_length()
    qapp.processEvents()
    assert abs(math.hypot(dim.dx, dim.dy) - 192) < 0.05, (dim.dx, dim.dy)
    w._canvas._undo_stack.undo()
    assert abs(math.hypot(dim.dx, dim.dy) - 120) < 0.05
    w._canvas._undo_stack.redo()
    assert abs(math.hypot(dim.dx, dim.dy) - 192) < 0.05

    # Drag p2 to 240,0; p1 stays
    old = dim._geom_state()
    dim.prepareGeometryChange()
    dim._resize_from_handle(2, QPointF(240, 0))
    dim.update()
    new = dim._geom_state()
    w._canvas._undo_stack.push(_GeomResizeCmd(dim, old, new, 'Resize dimension'))
    assert abs(dim.dx - 240) < 0.51 and abs(dim.dy) < 0.51
    assert abs(dim.pos().x()) < 0.51
    w._canvas._undo_stack.undo()
    assert abs(dim.dx - 192) < 0.05

    # Drag p1 so p2 stays at 192,0
    dim._apply_geom({'x': 0, 'y': 0, 'dx': 192, 'dy': 0})
    old = dim._geom_state()
    dim.prepareGeometryChange()
    dim._resize_from_handle(1, QPointF(48, 0))  # local 48,0 -> scene 48; p2 stays 192
    dim.update()
    new = dim._geom_state()
    w._canvas._undo_stack.push(_GeomResizeCmd(dim, old, new, 'Resize dimension'))
    assert abs(dim.pos().x() - 48) < 0.51
    assert abs(dim.pos().x() + dim.dx - 192) < 0.51
    w._canvas._undo_stack.undo()
    assert abs(dim.pos().x()) < 0.05 and abs(dim.dx - 192) < 0.05

    with tempfile.TemporaryDirectory() as td:
        path = str(Path(td) / 'dim.acad')
        w._canvas.project_path = path
        assert w._canvas.save_project()
        w._canvas.new_project()
        assert w._canvas.open_project(path)
        found = [i for i in w._canvas.scene().items() if isinstance(i, DimensionItem)]
        assert len(found) == 1
        assert abs(found[0].dx - 192) < 0.05
        assert abs(found[0].dy) < 0.05

    w.close()
    qapp.processEvents()
    print('test_fail4_dimension_resize_properties_undo_roundtrip: PASS')


if __name__ == '__main__':
    test_fail4_dimension_resize_properties_undo_roundtrip()
