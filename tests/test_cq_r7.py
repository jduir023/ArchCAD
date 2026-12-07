"""cq-r7: 3D follows estimator poured wall; '&' in button/action labels."""
from tests._offscreen import app
from pathlib import Path
import json
import tempfile

from items import RoomItem


def _fdn_z(faces):
    zs = []
    for f in faces:
        if f.get("m") != "foundation":
            continue
        for v in f.get("v") or ():
            zs.append(v[2])
    return (min(zs), max(zs)) if zs else None


def test_cq_r7_3d_follows_estimator_poured_wall():
    qapp = app()
    from mainwindow import MainWindow
    from viewer3d import build_model, FOUNDATIONS
    from canvas import FOUNDATION_KEYS

    assert ("Poured wall", "poured") in FOUNDATIONS
    assert "poured" in FOUNDATION_KEYS

    # Geometry: poured is a frost/crawl wall on a spread footing, not a
    # short crawl stem and not an 8 ft basement.
    room = {"type": "room", "x": 0, "y": 0, "w": 240, "h": 192, "id": "r1"}
    crawl = build_model([room], foundation="crawl", stories=1, include_roof=False)
    poured = build_model([room], foundation="poured", stories=1, include_roof=False)
    cz = _fdn_z(crawl)
    pz = _fdn_z(poured)
    assert cz is not None and pz is not None, (cz, pz)
    # Owner 4:06 PM CT: 3D draws nothing below finished grade. Crawl
    # shows the above-grade stem only: grade (crawl height + floor depth,
    # B4b row 9, -40 with the 9.25 in floor + 30 in crawl default) up to the
    # sill at -1.5. Poured shows the wall from grade (-32) up to the sill; the
    # 42 in spread footing is not drawn.
    assert cz[0] == -40.0 and cz[1] == -1.5, cz
    assert pz[0] == -32.0, pz
    assert pz[1] >= 6, pz                   # wall reaches the sill above grade
    assert pz[1] > cz[1], (pz, cz)          # poured wall is above the crawl sill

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
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "poured", fdn

    w._act_show_3d()
    qapp.processEvents()
    dlg = w._viewer3d_dialog
    assert dlg is not None
    assert dlg._fdn.currentData() == "poured"
    assert dlg._fdn.currentText() == "Poured wall"
    line = dlg._view._hud()["line"]
    assert "Poured wall" in line, line
    assert "Crawlspace" not in line, line
    dlg.close()
    qapp.processEvents()

    # Footer & CMU still maps to crawl when nothing is saved.
    w._canvas._project_foundation = None
    w._est_foundation.setCurrentText("Footer & CMU Block")
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "crawl", fdn

    # Slab combo still maps to slab.
    w._est_foundation.setCurrentText("Concrete Pad (Slab)")
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "slab", fdn

    # Basement auto-select is unchanged when there is no saved choice.
    w._canvas._project_foundation = None
    w._est_foundation.setCurrentText("Poured Concrete Wall")
    basement = RoomItem(240, 192)
    basement.story = 0
    basement.setPos(300, 0)
    w._canvas.scene().addItem(basement)
    qapp.processEvents()
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "basement", fdn

    # CQ-06 (B4): the estimator type wins over a saved non-3D-only key; the
    # saved key still blocks the basement auto-select.
    w._canvas._project_foundation = "slab"
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "poured", fdn
    w._canvas._project_foundation = "grade"
    _faces, _st, fdn, _h, _p = w._build_3d_faces()
    assert fdn == "grade", fdn   # 3D-only kinds still win

    # The new key round-trips on save / open.
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "poured.acad"
        w._canvas._project_foundation = "poured"
        w._canvas.project_path = str(path)
        assert w._canvas.save_project()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data.get("foundation") == "poured"
        w._canvas.new_project()
        qapp.processEvents()
        assert w._canvas.open_project(str(path))
        assert w._canvas._project_foundation == "poured"
        _faces, _st, fdn, _h, _p = w._build_3d_faces()
        assert fdn == "poured", fdn

    w.close()
    qapp.processEvents()
    print("test_cq_r7_3d_follows_estimator_poured_wall: PASS")


def test_cq_r7_button_labels_escape_ampersand():
    qapp = app()
    from mainwindow import MainWindow, _qt_amp
    from estimator import MaterialReport

    assert _qt_amp("Concrete & Footings") == "Concrete && Footings"
    assert _qt_amp("All") == "All"
    assert _qt_amp("Doors & Windows") == "Doors && Windows"

    w = MainWindow()
    qapp.processEvents()
    report = MaterialReport()
    report.add("Concrete & Footings", '1/2"x10" anchor bolt', 8, "each")
    report.add("Doors & Windows", "3-0x6-8 prehung door", 1, "ea")
    report.add("Lumber", "2x6x16 stud", 12, "ea")
    w._estimator_report = report
    w._est_cat_combo.blockSignals(True)
    w._est_cat_combo.clear()
    w._est_cat_combo.addItems(["All"] + report.categories())
    w._est_cat_combo.blockSignals(False)
    w._est_rebuild_result_chips()
    qapp.processEvents()

    labels = []
    for i in range(w._est_chip_lay.count()):
        widget = w._est_chip_lay.itemAt(i).widget()
        if widget is not None:
            labels.append(widget.text())
    assert any("Concrete && Footings" in lab for lab in labels), labels
    assert any("Doors && Windows" in lab for lab in labels), labels
    # Raw single '&' would be eaten as a mnemonic and show as '_'.
    assert not any(
        "Concrete & Footings" == lab or lab.startswith("Concrete _")
        for lab in labels
    ), labels

    # Layer names used as QAction text are escaped the same way.
    w._canvas.get_layers()  # ensure default layer exists
    # Inject a layer name with an ampersand if the API allows; otherwise
    # check the helper used at the menu site.
    from inspect import getsource
    src = getsource(w._context_menu) if hasattr(w, "_context_menu") else ""
    # The canvas context-menu builder calls _qt_amp(layer['name']).
    import mainwindow as mw_mod
    text = Path(mw_mod.__file__).read_text(encoding="utf-8")
    assert "_qt_amp(layer['name'])" in text

    w.close()
    qapp.processEvents()
    print("test_cq_r7_button_labels_escape_ampersand: PASS")


if __name__ == "__main__":
    test_cq_r7_3d_follows_estimator_poured_wall()
    test_cq_r7_button_labels_escape_ampersand()
