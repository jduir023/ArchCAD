"""FAIL 2: Post resize handles, Properties size, undo, save/open."""
from tests._offscreen import app
from PySide6.QtCore import QPointF
from pathlib import Path
import tempfile


def test_fail2_post_resize_properties_undo_roundtrip():
    qapp = app()
    from mainwindow import MainWindow
    from items import PostItem, _GeomResizeCmd

    w = MainWindow()
    qapp.processEvents()
    post = PostItem(3.5)
    post.setPos(0, 0)
    w._canvas.scene().addItem(post)
    post.setSelected(True)
    w._on_selection_changed(w._canvas.scene().selectedItems())
    qapp.processEvents()

    assert not w._prop_size_frame.isHidden()
    assert abs(w._prop_w.value() - 3.5) < 1e-6
    assert abs(w._prop_h.value() - 3.5) < 1e-6
    pts = post._handle_points()
    assert len(pts) == 4
    assert post._hit_handle(pts[2]) == 3

    w._prop_w.setValue(5.5)
    w._prop_commit_wh()
    qapp.processEvents()
    assert abs(post.post_size - 5.5) < 1e-6
    assert '5.50' in w._prop_info.text() or '5.5' in w._prop_info.text()
    w._canvas._undo_stack.undo()
    assert abs(post.post_size - 3.5) < 1e-6
    w._canvas._undo_stack.redo()
    assert abs(post.post_size - 5.5) < 1e-6

    post.prepareGeometryChange()
    post.post_size = 8.0
    post.update()
    post.setSelected(True)
    old = post._geom_state()
    post.prepareGeometryChange()
    post._resize_from_handle(3, QPointF(6.0, 6.0))
    post.update()
    new = post._geom_state()
    w._canvas._undo_stack.push(_GeomResizeCmd(post, old, new, 'Resize post'))
    assert abs(post.post_size - 12.0) < 0.51, post.post_size
    w._canvas._undo_stack.undo()
    assert abs(post.post_size - 8.0) < 1e-6, post.post_size

    with tempfile.TemporaryDirectory() as td:
        path = str(Path(td) / 'post.acad')
        w._canvas.project_path = path
        assert w._canvas.save_project()
        w._canvas.new_project()
        assert not any(isinstance(i, PostItem) for i in w._canvas.scene().items())
        assert w._canvas.open_project(path)
        posts = [i for i in w._canvas.scene().items() if isinstance(i, PostItem)]
        assert len(posts) == 1
        assert abs(posts[0].post_size - 8.0) < 1e-6

    w.close()
    qapp.processEvents()
    print('test_fail2_post_resize_properties_undo_roundtrip: PASS')


if __name__ == '__main__':
    test_fail2_post_resize_properties_undo_roundtrip()
