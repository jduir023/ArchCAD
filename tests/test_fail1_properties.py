"""FAIL 1: Properties dock min height, tabified with Estimator, heading refresh."""
from tests._offscreen import app


def test_fail1_properties_dock_and_heading():
    qapp = app()
    from mainwindow import MainWindow
    from items import RoomItem

    w = MainWindow()
    w.resize(1280, 720)
    qapp.processEvents()

    prop = w._properties_dock
    est = w._estimator_dock
    assert prop is not None and est is not None
    assert prop.minimumHeight() >= 280, prop.minimumHeight()
    tabs = w.tabifiedDockWidgets(prop)
    assert est in tabs, f'Estimator not tabified with Properties: {tabs}'

    room = RoomItem(120, 144)
    w._canvas.scene().addItem(room)
    room.setSelected(True)
    w._on_selection_changed(w._canvas.scene().selectedItems())
    qapp.processEvents()
    before = w._prop_info.text()
    assert 'No selection' not in before
    w._prop_w.setValue(240)
    w._prop_h.setValue(180)
    w._prop_commit_wh()
    qapp.processEvents()
    after = w._prop_info.text()
    assert after != before, (before, after)
    assert '20' in after or '240' in after, after
    w.close()
    qapp.processEvents()
    print('test_fail1_properties_dock_and_heading: PASS')


if __name__ == '__main__':
    test_fail1_properties_dock_and_heading()
