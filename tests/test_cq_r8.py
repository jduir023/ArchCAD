"""cq-r8: 3D follows a later estimator foundation change; live preset blurb."""
from tests._offscreen import app
from pathlib import Path
from items import RoomItem


def _fdn_z(faces):
    zs = []
    for f in faces:
        if f.get("m") != "foundation":
            continue
        for v in f.get("v") or ():
            zs.append(v[2])
    return (min(zs), max(zs)) if zs else None


WREN = Path(r"E:\Moved-from-C\C\Users\Jduir\wren-walk\denncad-20261127\wren-test-house-20261127.acad")
if not WREN.is_file():
    WREN = Path(__file__).resolve().parents[1] / "test_data" / "wren-test-house-20261127.acad"


def test_cq_r8_estimator_foundation_updates_3d_after_first_open():
    qapp = app()
    from mainwindow import MainWindow
    from viewer3d import build_model

    w = MainWindow()
    qapp.processEvents()
    r = RoomItem(240, 192)
    r.story = 1
    r.setPos(0, 0)
    w._canvas.scene().addItem(r)
    qapp.processEvents()
    assert w._canvas._project_foundation is None

    w._est_foundation.setCurrentText("Poured Concrete Wall")
    qapp.processEvents()
    w._act_show_3d()
    qapp.processEvents()
    dlg = w._viewer3d_dialog
    assert dlg is not None
    assert dlg._fdn.currentData() == "poured"
    assert dlg._fdn.currentText() == "Poured wall"
    line = dlg._view._hud()["line"]
    assert "Poured wall" in line, line
    # First open must not stamp the estimator pick as a saved/explicit key.
    assert w._canvas._project_foundation is None
    poured_z = _fdn_z(dlg._view._faces)
    dlg.close()
    qapp.processEvents()

    # Change the estimator foundation and reopen 3D: header and geometry follow.
    w._est_foundation.setCurrentText("Concrete Pad (Slab)")
    qapp.processEvents()
    assert w._canvas._project_foundation is None
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "slab", fdn

    w._act_show_3d()
    qapp.processEvents()
    dlg = w._viewer3d_dialog
    assert dlg._fdn.currentData() == "slab"
    assert "Slab" in dlg._fdn.currentText()
    line = dlg._view._hud()["line"]
    assert "Slab" in line, line
    assert "Poured wall" not in line, line
    slab_z = _fdn_z(dlg._view._faces)
    assert slab_z is not None and poured_z is not None
    assert slab_z[0] > poured_z[0], (slab_z, poured_z)  # slab is shallower
    dlg.close()
    qapp.processEvents()

    # An explicit 3D choice still wins until the estimator combo changes.
    w._est_foundation.setCurrentText("Poured Concrete Wall")
    qapp.processEvents()
    w._act_show_3d()
    qapp.processEvents()
    dlg = w._viewer3d_dialog
    idx = dlg._fdn.findData("crawl")
    assert idx >= 0
    dlg._fdn.setCurrentIndex(idx)
    qapp.processEvents()
    assert w._canvas._project_foundation == "crawl"
    assert dlg._fdn.currentData() == "crawl"
    dlg.close()
    qapp.processEvents()
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "crawl", fdn

    # Changing the estimator combo clears that 3D choice so 3D follows it.
    w._est_foundation.setCurrentText("Concrete Pad (Slab)")
    qapp.processEvents()
    assert w._canvas._project_foundation is None
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "slab", fdn

    # CQ-06 (B4): a file-saved non-3D-only key no longer overrides the
    # estimator combo (the takeoff is the contract).
    w._canvas._project_foundation = "piers"
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "slab", fdn

    w.close()
    qapp.processEvents()
    print("test_cq_r8_estimator_foundation_updates_3d_after_first_open: PASS")


def test_cq_r8_preset_blurb_follows_current_drawing():
    qapp = app()
    from mainwindow import MainWindow

    w = MainWindow()
    qapp.processEvents()
    text = w._est_preset_desc.text()
    assert "116" not in text, text
    assert "walls 9 ft" not in text, text
    assert "walls 8 ft" in text, text

    # Browsing a preset must not replace the hint with its canned dimensions.
    # The first house preset is the 116x50 indent.
    w._est_preset_cat.setCurrentIndex(0)
    w._est_preset_sel.setCurrentIndex(0)
    qapp.processEvents()
    text = w._est_preset_desc.text()
    assert "116" not in text, text
    from PySide6.QtCore import Qt
    tip = w._est_preset_sel.itemData(0, Qt.ItemDataRole.ToolTipRole)
    assert tip and "116" in tip

    assert WREN.is_file(), WREN
    assert w._canvas.open_project(str(WREN))
    qapp.processEvents()
    w._est_bldg_type.setCurrentText("House - Two Story")
    qapp.processEvents()
    text = w._est_preset_desc.text()
    assert "28x40 two-story house + 24x24 garage" in text, text
    assert "116" not in text, text
    assert "52x66" not in text, text

    w._est_ceil_ht.setValue(9.0)
    qapp.processEvents()
    text = w._est_preset_desc.text()
    assert "walls 9 ft" in text, text
    assert "28x40 two-story house + 24x24 garage" in text, text

    w._est_foundation.setCurrentText("Concrete Pad (Slab)")
    qapp.processEvents()
    text = w._est_preset_desc.text()
    assert "Concrete Pad (Slab)" in text, text

    w.close()
    qapp.processEvents()
    print("test_cq_r8_preset_blurb_follows_current_drawing: PASS")


if __name__ == "__main__":
    test_cq_r8_estimator_foundation_updates_3d_after_first_open()
    test_cq_r8_preset_blurb_follows_current_drawing()
