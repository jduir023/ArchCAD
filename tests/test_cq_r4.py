"""cq-r4: Documents\\DennCad default, distinct storey count, foundation save, stack pick."""
from tests._offscreen import app
from pathlib import Path
import json
import tempfile

from PySide6.QtWidgets import QMainWindow


HOUSE = Path(r"E:\Moved-from-C\C\Users\Jduir\wren-walk\denncad-20261127\wren-test-house-20261127.acad")


def _house_story_pattern():
    """1st-floor items (no _story key) plus _story:2 items; no basement."""
    if HOUSE.is_file():
        return json.loads(HOUSE.read_text(encoding="utf-8"))["items"]
    items = []
    for i in range(4):
        items.append({"type": "room", "x": 0, "y": i * 10, "w": 240, "h": 180,
                      "id": "r1-%d" % i})
        items.append({"type": "room", "x": 0, "y": i * 10, "w": 240, "h": 180,
                      "id": "r2-%d" % i, "_story": 2})
    for i in range(6):
        items.append({"type": "wall", "x1": 0, "y1": 0, "x2": 120, "y2": 0,
                      "wall_type": "exterior_6", "id": "w1-%d" % i})
        items.append({"type": "wall", "x1": 0, "y1": 0, "x2": 120, "y2": 0,
                      "wall_type": "exterior_6", "id": "w2-%d" % i, "_story": 2})
    return items


def test_cq_r4_dialogs_default_to_documents_denncad():
    qapp = app()
    import canvas
    from canvas import (
        app_source_dir, default_file_dir, default_projects_dir,
        prepare_file_dialog, _is_app_source_dir,
    )

    app_dir = app_source_dir()
    samples = app_dir / "samples"
    projects = Path(default_projects_dir())
    assert projects.name == "DennCad" or _is_app_source_dir(projects) is False
    assert projects.is_dir()
    assert not _is_app_source_dir(projects)
    assert _is_app_source_dir(app_dir)
    assert _is_app_source_dir(samples)
    assert _is_app_source_dir(str(samples))

    prev = canvas._LAST_FILE_DIR
    settings = canvas.QSettings(canvas._FILE_DIR_ORG, canvas._FILE_DIR_APP)
    prev_stored = settings.value(canvas._FILE_DIR_KEY, "", type=str)
    try:
        canvas._LAST_FILE_DIR = None
        settings.remove(canvas._FILE_DIR_KEY)
        folder = Path(default_file_dir()).resolve()
        assert folder == projects.resolve(), (folder, projects)
        assert not _is_app_source_dir(folder)

        host = QMainWindow()
        host.setGeometry(80, 60, 1280, 720)
        host.show()
        qapp.processEvents()
        for start in ("", str(app_dir), str(samples)):
            dlg = prepare_file_dialog(
                host, "Open Project", "DennCad Files (*.acad);;All Files (*)",
                start_dir=start)
            shown = Path(dlg.directory().absolutePath()).resolve()
            assert not _is_app_source_dir(shown), shown
            assert shown == projects.resolve(), (start, shown, projects)
            dlg.close()
        host.close()
        qapp.processEvents()
    finally:
        canvas._LAST_FILE_DIR = prev
        if prev_stored:
            settings.setValue(canvas._FILE_DIR_KEY, prev_stored)
        else:
            settings.remove(canvas._FILE_DIR_KEY)

    print("test_cq_r4_dialogs_default_to_documents_denncad: PASS")


def test_cq_r4_storey_count_from_item_stories():
    app()
    from viewer3d import (
        build_model, story_count_from_items, _storey_count, Viewer3DWidget,
    )

    items = _house_story_pattern()
    stories = set()
    from viewer3d import _item_story, _STORY_ITEM_TYPES
    for d in items:
        if d.get("type") in _STORY_ITEM_TYPES:
            stories.add(_item_story(d, 1))
    assert 0 not in stories
    assert 1 in stories and 2 in stories
    assert story_count_from_items(items) == 2, stories

    # Roof / piers (the default Wren saw) must not turn this into 3 storeys.
    faces = build_model(items, include_roof=True, foundation="piers", stories=2)
    assert _storey_count(faces, items) == 2
    assert _storey_count(faces) == 2

    wid = Viewer3DWidget()
    wid.set_model(faces, items=items)
    line = wid._hud()["line"]
    assert "3 storey" not in line, line
    assert "2 storey" in line, line

    # Basement counts only when _story 0 items exist.
    with_b = items + [{"type": "room", "x": 0, "y": 0, "w": 120, "h": 96,
                       "id": "rb", "_story": 0}]
    assert story_count_from_items(with_b) == 3
    only_first = [d for d in items if d.get("_story") not in (2, 0)]
    # first-floor-only slice still has unstoryed items -> 1
    assert story_count_from_items(only_first) == 1

    print("test_cq_r4_storey_count_from_item_stories: PASS")


def test_cq_r4_foundation_saved_and_auto_basement():
    qapp = app()
    from mainwindow import MainWindow
    from items import RoomItem
    from canvas import FOUNDATION_KEYS

    w = MainWindow()
    qapp.processEvents()

    # Old file, no basement, no foundation key: keep current (estimator) default.
    with tempfile.TemporaryDirectory() as td:
        bare = Path(td) / "old.acad"
        bare.write_text(json.dumps({
            "version": 2,
            "items": [{"type": "room", "x": 0, "y": 0, "w": 120, "h": 96,
                       "id": "r1"}],
        }), encoding="utf-8")
        assert w._canvas.open_project(str(bare))
        assert w._canvas._project_foundation is None
        _faces, _st, fdn, _h, _p = w._build_3d_faces()
        assert fdn != "basement"

        # File with basement items and no key: auto-select Basement.
        path_b = Path(td) / "with-basement.acad"
        path_b.write_text(json.dumps({
            "version": 2,
            "items": [{"type": "room", "x": 0, "y": 0, "w": 120, "h": 96,
                       "id": "rb", "_story": 0}],
        }), encoding="utf-8")
        assert w._canvas.open_project(str(path_b))
        assert w._canvas._project_foundation == "basement"
        _faces, _st, fdn, _h, _p = w._build_3d_faces()
        assert fdn == "basement"

        # Save writes the key; reopen restores it even if we change items later.
        out = Path(td) / "saved.acad"
        w._canvas.project_path = str(out)
        assert w._canvas.save_project()
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data.get("foundation") == "basement"

        # Explicit slab is restored as the 3D key and still blocks the basement
        # auto-select, but the drawn foundation is the takeoff's (CQ-06, B4: the
        # Materials page wins; default Posts -> piers).
        path_s = Path(td) / "explicit-slab.acad"
        path_s.write_text(json.dumps({
            "version": 2,
            "foundation": "slab",
            "items": [{"type": "room", "x": 0, "y": 0, "w": 120, "h": 96,
                       "id": "rb", "_story": 0}],
        }), encoding="utf-8")
        assert w._canvas.open_project(str(path_s))
        assert w._canvas._project_foundation == "slab"
        _faces, _st, fdn, _h, _p = w._build_3d_faces()
        assert fdn != "basement"
        assert fdn == "piers", fdn

        # Changing the remembered 3D choice is what Save writes.
        w._canvas._project_foundation = "crawl"
        w._canvas.project_path = str(Path(td) / "crawl.acad")
        assert w._canvas.save_project()
        data = json.loads(Path(td, "crawl.acad").read_text(encoding="utf-8"))
        assert data.get("foundation") == "crawl"
        assert data["foundation"] in FOUNDATION_KEYS

    w._canvas.new_project()
    assert w._canvas._project_foundation is None
    w.close()
    qapp.processEvents()
    print("test_cq_r4_foundation_saved_and_auto_basement: PASS")


def test_cq_r4_dead_center_prefers_active_floor_or_cycles():
    qapp = app()
    from mainwindow import MainWindow
    from items import RoomItem

    w = MainWindow()
    qapp.processEvents()
    first = RoomItem(240, 180)
    first.story = 1
    first.setPos(0, 0)
    other = RoomItem(200, 160)
    other.story = 1
    other.setPos(10, 10)
    basement = RoomItem(120, 96)
    basement.story = 0
    basement.setPos(40, 40)
    w._canvas.scene().addItem(first)
    w._canvas.scene().addItem(other)
    w._canvas.scene().addItem(basement)
    qapp.processEvents()

    # Dead-centre stack: largest/later rooms on top, basement underneath.
    stack = [first, other, basement]

    # All floors (default): first click keeps the topmost; repeat click cycles.
    assert w._cmb_plan_floor.currentText() == "All floors"
    assert w._canvas._plan_floor is None
    first.setSelected(False)
    other.setSelected(False)
    basement.setSelected(False)
    assert w._canvas._pick_stacked_item(stack) is None
    first.setSelected(True)
    assert w._canvas._pick_stacked_item(stack) is other
    first.setSelected(False)
    other.setSelected(True)
    assert w._canvas._pick_stacked_item(stack) is basement

    # Active floor Basement: a buried basement room is preferred immediately.
    w._cmb_plan_floor.setCurrentText("Basement")
    qapp.processEvents()
    assert w._canvas._plan_floor == 0
    first.setSelected(False)
    other.setSelected(False)
    basement.setSelected(False)
    pick = w._canvas._pick_stacked_item(stack)
    assert pick is basement, pick
    assert w._canvas._item_plan_visible(basement)
    assert not w._canvas._item_plan_visible(first)
    assert not w._canvas._item_plan_visible(other)

    w._cmb_plan_floor.setCurrentText("All floors")
    qapp.processEvents()
    assert w._canvas._plan_floor is None
    assert w._canvas._item_plan_visible(first)
    assert w._canvas._item_plan_visible(basement)

    w.close()
    qapp.processEvents()
    print("test_cq_r4_dead_center_prefers_active_floor_or_cycles: PASS")


if __name__ == "__main__":
    test_cq_r4_dialogs_default_to_documents_denncad()
    test_cq_r4_storey_count_from_item_stories()
    test_cq_r4_foundation_saved_and_auto_basement()
    test_cq_r4_dead_center_prefers_active_floor_or_cycles()
