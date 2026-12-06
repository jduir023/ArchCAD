"""cq-r5 I: first 3D open of an unsaved basement drawing auto-selects Basement."""
from tests._offscreen import app
from items import RoomItem, WallItem


def test_cq_r5_live_unsaved_basement_auto_selects_foundation():
    qapp = app()
    from mainwindow import MainWindow

    w = MainWindow()
    qapp.processEvents()
    # Brand-new unsaved drawing: no project path, no saved foundation.
    assert w._canvas.project_path is None
    assert w._canvas._project_foundation is None

    room = RoomItem(144, 120)
    room.story = 0
    room.setPos(0, 0)
    wall = WallItem(0, 0, 144, 0)
    wall.story = 0
    wall.setPos(0, 0)
    w._canvas.scene().addItem(room)
    w._canvas.scene().addItem(wall)
    qapp.processEvents()

    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "basement", fdn

    # Opening the 3D dialog shows Basement but does not stamp that
    # auto-select as an explicit/saved key (cq-r8).
    w._act_show_3d()
    qapp.processEvents()
    dlg = w._viewer3d_dialog
    assert dlg is not None
    assert dlg._fdn.currentData() == "basement"
    assert w._canvas._project_foundation is None
    dlg.close()
    qapp.processEvents()

    # An explicit user/saved choice is not overridden by live basement items.
    w._canvas._project_foundation = "piers"
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "piers", fdn
    # CQ-06 (B4): a saved non-3D-only key draws the takeoff's foundation
    # (Materials default Posts), still never the basement auto-select.
    w._canvas._project_foundation = "slab"
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "piers", fdn

    # No basement items and no saved choice keeps the estimator default
    # (not forced to Basement).
    w._canvas.new_project()
    qapp.processEvents()
    assert w._canvas._project_foundation is None
    r1 = RoomItem(144, 120)
    r1.story = 1
    r1.setPos(0, 0)
    w._canvas.scene().addItem(r1)
    qapp.processEvents()
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn != "basement", fdn

    w.close()
    qapp.processEvents()
    print("test_cq_r5_live_unsaved_basement_auto_selects_foundation: PASS")


if __name__ == "__main__":
    test_cq_r5_live_unsaved_basement_auto_selects_foundation()
