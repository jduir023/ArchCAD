"""FAIL 9: Open/Save dialogs are sized sanely and centered, not maximized."""
from tests._offscreen import app
from pathlib import Path
from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QMainWindow, QFileDialog


def test_fail9_open_dialog_sized_and_centered():
    qapp = app()
    from canvas import file_dialog_geometry, prepare_file_dialog, choose_file_path
    import canvas
    import mainwindow as mw

    host = QMainWindow()
    host.setGeometry(80, 60, 1280, 720)
    host.show()
    qapp.processEvents()

    geo = file_dialog_geometry(host)
    frame = host.frameGeometry()
    if frame.width() < 2:
        frame = host.geometry()
    assert 480 <= geo.width() <= 900, geo
    assert 360 <= geo.height() <= 640, geo
    assert geo.width() < frame.width()
    assert geo.height() < frame.height()
    # Centered over the host, with a little slack for integer division
    cx, cy = geo.center().x(), geo.center().y()
    hx, hy = frame.center().x(), frame.center().y()
    assert abs(cx - hx) <= 2, (geo, frame)
    assert abs(cy - hy) <= 2, (geo, frame)

    dlg = prepare_file_dialog(host, 'Open Project', 'DennCad Files (*.acad);;All Files (*)')
    assert dlg.testOption(QFileDialog.Option.DontUseNativeDialog)
    assert not (dlg.windowState() & Qt.WindowState.WindowMaximized)
    g = dlg.geometry()
    assert g.width() == geo.width() and g.height() == geo.height()
    assert g.x() == geo.x() and g.y() == geo.y()
    dlg.close()

    # Call sites in owned modules use the helper, including save dialogs.
    assert 'choose_file_path(' in Path(canvas.__file__).read_text(encoding='utf-8')
    src_c = Path(canvas.__file__).read_text(encoding='utf-8')
    src_m = Path(mw.__file__).read_text(encoding='utf-8')
    assert src_c.count('getOpenFileName') == 0
    assert src_c.count('getSaveFileName') == 0
    assert src_m.count('getOpenFileName') == 0
    assert src_m.count('getSaveFileName') == 0
    assert src_c.count('choose_file_path(') >= 3
    assert src_m.count('choose_file_path(') >= 3

    host.close()
    qapp.processEvents()
    print('test_fail9_open_dialog_sized_and_centered: PASS')


if __name__ == '__main__':
    test_fail9_open_dialog_sized_and_centered()
