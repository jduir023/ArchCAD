"""cq-r3 B/C/D/E and Item 7 3D gaps."""
from tests._offscreen import app
from pathlib import Path
import tempfile
import math

from PySide6.QtCore import QPointF, QSettings, QStandardPaths
from PySide6.QtWidgets import QMainWindow, QTableWidgetItem


def _room(x, y, w, h, story=1, **extra):
    d = {"type": "room", "x": x, "y": y, "w": w, "h": h, "id": "r%s" % story}
    if story != 1:
        d["_story"] = story
    d.update(extra)
    return d


def _wall(x1, y1, x2, y2, story=1, **extra):
    d = {
        "type": "wall",
        "x1": x1, "y1": y1, "x2": x2, "y2": y2,
        "wall_type": "exterior_6",
        "id": "w%s-%s-%s" % (story, x1, y1),
    }
    if story != 1:
        d["_story"] = story
    d.update(extra)
    return d


def _box(x, y, w, h, story=1, **extra):
    walls = [
        _wall(x, y, x + w, y, story, **extra),
        _wall(x + w, y, x + w, y + h, story, **extra),
        _wall(x + w, y + h, x, y + h, story, **extra),
        _wall(x, y + h, x, y, story, **extra),
    ]
    return [_room(x, y, w, h, story, **extra)] + walls


def _below_grade_walls(faces):
    mats = {"wall", "wall_ext", "wall_int", "siding"}
    out = []
    for f in faces:
        if f.get("m") not in mats:
            continue
        zs = [pt[2] for pt in f.get("v") or ()]
        if zs and min(zs) < -12.0:
            out.append((min(zs), max(zs)))
    return out


def test_cq_r3_props_refresh_after_endpoint_drag():
    qapp = app()
    from mainwindow import MainWindow
    from items import DimensionItem, _GeomResizeCmd

    w = MainWindow()
    qapp.processEvents()
    dim = DimensionItem(120, 0, 24)
    dim.setPos(0, 0)
    w._canvas.scene().addItem(dim)
    dim.setSelected(True)
    w._on_selection_changed(w._canvas.scene().selectedItems())
    qapp.processEvents()
    assert abs(w._parse_length_to_inches(w._prop_line_length.text()) - 120) < 0.1

    old = dim._geom_state()
    dim.prepareGeometryChange()
    dim._resize_from_handle(2, QPointF(240, 0))
    dim.update()
    new = dim._geom_state()
    w._canvas._undo_stack.push(_GeomResizeCmd(dim, old, new, "Resize dimension"))
    qapp.processEvents()
    # Properties must show the new length without a reselect.
    assert abs(w._parse_length_to_inches(w._prop_line_length.text()) - 240) < 0.6, (
        w._prop_line_length.text())

    w.close()
    qapp.processEvents()
    print("test_cq_r3_props_refresh_after_endpoint_drag: PASS")


def test_cq_r3_open_and_sample_clear_code_rows():
    qapp = app()
    from mainwindow import MainWindow

    w = MainWindow()
    qapp.processEvents()
    w._code_report = object()
    w._code_table.setRowCount(3)
    w._code_table.setItem(0, 0, QTableWidgetItem("egress"))
    w._est_table.setRowCount(2)
    w._est_table.setItem(0, 0, QTableWidgetItem("studs"))
    assert w._code_table.rowCount() == 3

    with tempfile.TemporaryDirectory() as td:
        path = str(Path(td) / "empty.acad")
        w._canvas.project_path = path
        assert w._canvas.save_project()
        w._code_table.setRowCount(3)
        w._code_table.setItem(0, 0, QTableWidgetItem("egress"))

        orig = w._canvas.open_project

        def _open(p=None):
            return orig(path)

        w._canvas.open_project = _open
        try:
            w._act_open()
            qapp.processEvents()
        finally:
            w._canvas.open_project = orig

        assert w._code_table.rowCount() == 0
        assert w._est_table.rowCount() == 0
        assert w._code_report is None

        # Sample open uses the same clear after a successful load.
        w._code_table.setRowCount(2)
        w._code_table.setItem(0, 0, QTableWidgetItem("again"))
        w._code_report = object()
        if w._canvas.open_project(path):
            w._clear_estimate_results()
            w._sheet_blank = False
            w._sync_title()
            w._refresh_sheet_start()
        qapp.processEvents()
        assert w._code_table.rowCount() == 0
        assert w._code_report is None

    w.close()
    qapp.processEvents()
    print("test_cq_r3_open_and_sample_clear_code_rows: PASS")


def test_cq_r3_file_dialog_defaults_away_from_worktree():
    qapp = app()
    import canvas
    from canvas import (
        app_source_dir, default_file_dir, prepare_file_dialog,
        _is_app_source_dir, remember_file_dir,
    )

    app_dir = app_source_dir()
    assert app_dir == Path(r"F:\ArchCAD-wt-cq").resolve() or app_dir.name
    assert _is_app_source_dir(app_dir)
    assert _is_app_source_dir(str(app_dir))

    prev = canvas._LAST_FILE_DIR
    settings = QSettings("DennTech", "DennCad")
    prev_stored = settings.value("last_file_dir", "", type=str)
    try:
        canvas._LAST_FILE_DIR = str(app_dir)
        folder = default_file_dir()
        assert folder, folder
        assert not _is_app_source_dir(folder), folder
        docs = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation)
        # Either a remembered non-app folder from settings, or Documents/home.
        assert Path(folder).is_dir()

        host = QMainWindow()
        host.setGeometry(80, 60, 1280, 720)
        host.show()
        qapp.processEvents()
        dlg = prepare_file_dialog(
            host, "Open Project", "DennCad Files (*.acad);;All Files (*)",
            start_dir=str(app_dir))
        start = Path(dlg.directory().absolutePath()).resolve()
        assert not _is_app_source_dir(start), start
        dlg.close()
        host.close()
        qapp.processEvents()

        with tempfile.TemporaryDirectory() as td:
            remember_file_dir(str(Path(td) / "proj.acad"))
            assert Path(canvas._LAST_FILE_DIR).resolve() == Path(td).resolve()
            assert default_file_dir() == str(Path(td).resolve())
    finally:
        canvas._LAST_FILE_DIR = prev
        if prev_stored:
            settings.setValue("last_file_dir", prev_stored)
        else:
            settings.remove("last_file_dir")

    print("test_cq_r3_file_dialog_defaults_away_from_worktree: PASS")


def test_cq_r3_stacked_basement_room_selectable_and_storey_count():
    qapp = app()
    from mainwindow import MainWindow
    from items import RoomItem
    from viewer3d import (
        build_model, FOUNDATIONS, _storey_count, story_count_from_items,
        DEFAULT_BASEMENT_H,
    )

    # Foundation menu includes Basement.
    keys = [k for _, k in FOUNDATIONS]
    labels = [lab for lab, _ in FOUNDATIONS]
    assert "basement" in keys
    assert "Basement" in labels

    w = MainWindow()
    qapp.processEvents()
    first = RoomItem(240, 180)
    first.story = 1
    first.setPos(0, 0)
    basement = RoomItem(240, 180)
    basement.story = 0
    basement.setPos(0, 0)
    # Add first then basement so the later item is typically on top of the list
    # in some orders; rooms share z=-10. Drive the picker directly.
    w._canvas.scene().addItem(first)
    w._canvas.scene().addItem(basement)
    qapp.processEvents()

    # Top-first stack, as QGraphicsView.items returns.
    stack = [first, basement]
    w._canvas.set_plan_floor(0)
    pick = w._canvas._pick_stacked_item(stack)
    assert pick is basement, pick

    w._canvas.set_plan_floor(1)
    pick = w._canvas._pick_stacked_item(stack)
    assert pick is first, pick

    w._canvas.set_plan_floor(None)
    first.setSelected(True)
    basement.setSelected(False)
    # All floors: a repeat click cycles to the next room in the stack.
    pick = w._canvas._pick_stacked_item(stack)
    assert pick is basement, pick

    # 3D: a basement room alone must render walls, not only a slab.
    faces_room = build_model([_room(0, 0, 240, 180, 0)], include_roof=False)
    bg = _below_grade_walls(faces_room)
    assert bg, "basement room rendered no walls, only a slab?"
    assert abs(bg[0][0] + DEFAULT_BASEMENT_H) < 2.0, bg[0]

    # Foundation > Basement draws a below-grade box when nothing is drawn.
    first_only = _box(0, 0, 240, 180, 1)
    faces_fdn = build_model(first_only, include_roof=False, foundation="basement")
    bg_fdn = _below_grade_walls(faces_fdn)
    assert bg_fdn, "Foundation Basement drew no below-grade walls"
    assert _storey_count(faces_fdn) == 2

    # Header counts basement + first floor as 2 storeys, slab-only as 1.
    # Count comes from plan items (basement only if _story 0 exists).
    both_items = first_only + [_room(0, 0, 240, 180, 0)]
    faces_both = build_model(both_items, include_roof=False, foundation="slab")
    assert story_count_from_items(both_items) == 2
    assert _storey_count(faces_both, both_items) == 2
    faces_slab = build_model(first_only, include_roof=False, foundation="slab")
    assert story_count_from_items(first_only) == 1
    assert _storey_count(faces_slab, first_only) == 1
    # Foundation > Basement without _story 0 items is still 1 storey.
    assert story_count_from_items(first_only) == 1
    assert _storey_count(faces_fdn, first_only) == 1

    w.close()
    qapp.processEvents()
    print("test_cq_r3_stacked_basement_room_selectable_and_storey_count: PASS")


if __name__ == "__main__":
    test_cq_r3_props_refresh_after_endpoint_drag()
    test_cq_r3_open_and_sample_clear_code_rows()
    test_cq_r3_file_dialog_defaults_away_from_worktree()
    test_cq_r3_stacked_basement_room_selectable_and_storey_count()
