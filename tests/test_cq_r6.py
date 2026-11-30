"""cq-r6: unsaved Save/Discard/Cancel on Open/Sample/New, and section story."""
from tests._offscreen import app
from pathlib import Path
import tempfile

from PySide6.QtWidgets import QMessageBox, QTableWidgetItem
from items import RoomItem
from canvas import _AddCmd


def _dirty(w, room=None):
    """Put a room on the sheet and mark the undo stack dirty."""
    if room is None:
        room = RoomItem(120, 96)
        room.setPos(0, 0)
    w._canvas.scene().addItem(room)
    w._canvas._undo_stack.push(_AddCmd(w._canvas.scene(), room))
    assert not w._canvas._undo_stack.isClean()
    return room


def test_cq_r6_open_sample_new_prompt_save_discard_cancel():
    qapp = app()
    from mainwindow import MainWindow

    w = MainWindow()
    qapp.processEvents()
    asked = []

    def _stub(result):
        def _question(*a, **k):
            asked.append((a, k))
            return result
        return staticmethod(_question)

    orig = QMessageBox.question

    # Clean Open does not prompt.
    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Cancel)
    try:
        with tempfile.TemporaryDirectory() as td:
            empty = str(Path(td) / "empty.acad")
            w._canvas.project_path = empty
            assert w._canvas.save_project()
            assert w._canvas._undo_stack.isClean()
            opened = []
            real_open = w._canvas.open_project

            def _open(path=None):
                opened.append(path)
                return real_open(empty)

            w._canvas.open_project = _open
            try:
                w._act_open()
                qapp.processEvents()
            finally:
                w._canvas.open_project = real_open
            assert asked == [], "clean Open should not prompt"
            assert opened == [None] or opened == [empty] or len(opened) == 1
    finally:
        QMessageBox.question = orig

    # Dirty Open + Cancel leaves the drawing in place.
    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Cancel)
    try:
        room = _dirty(w)
        opened = []
        real_open = w._canvas.open_project

        def _open(path=None):
            opened.append(path)
            return False

        w._canvas.open_project = _open
        try:
            w._act_open()
            qapp.processEvents()
        finally:
            w._canvas.open_project = real_open
        assert asked, "dirty Open should prompt"
        assert opened == []
        assert room.scene() is w._canvas.scene()
        assert not w._canvas._undo_stack.isClean()
    finally:
        QMessageBox.question = orig

    # Dirty Open + Discard proceeds and clears Code Check rows.
    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Discard)
    try:
        w._code_table.setRowCount(2)
        w._code_table.setItem(0, 0, QTableWidgetItem("egress"))
        w._code_report = object()
        with tempfile.TemporaryDirectory() as td:
            dest = str(Path(td) / "other.acad")
            # A tiny empty project to open after discard.
            other = MainWindow()
            qapp.processEvents()
            other._canvas.project_path = dest
            assert other._canvas.save_project()
            other.close()
            qapp.processEvents()
            real_open = w._canvas.open_project

            def _open(path=None):
                return real_open(dest)

            w._canvas.open_project = _open
            try:
                w._act_open()
                qapp.processEvents()
            finally:
                w._canvas.open_project = real_open
            assert asked
            assert w._code_table.rowCount() == 0
            assert w._code_report is None
            assert w._canvas._undo_stack.isClean()
            rooms = [i for i in w._canvas.scene().items() if isinstance(i, RoomItem)]
            assert rooms == []
    finally:
        QMessageBox.question = orig

    # Dirty Open + Save writes the current file, then opens.
    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Save)
    try:
        w._canvas.new_project()
        qapp.processEvents()
        with tempfile.TemporaryDirectory() as td:
            cur = str(Path(td) / "current.acad")
            nxt = str(Path(td) / "next.acad")
            w._canvas.project_path = cur
            room = _dirty(w, RoomItem(144, 120))
            # Prepare next as an empty saved project.
            other = MainWindow()
            qapp.processEvents()
            other._canvas.project_path = nxt
            assert other._canvas.save_project()
            other.close()
            qapp.processEvents()
            real_open = w._canvas.open_project

            def _open(path=None):
                return real_open(nxt)

            w._canvas.open_project = _open
            try:
                w._act_open()
                qapp.processEvents()
            finally:
                w._canvas.open_project = real_open
            assert asked
            # Current drawing was saved before the open.
            assert Path(cur).is_file()
            from canvas import CADCanvas
            probe = MainWindow()
            qapp.processEvents()
            assert probe._canvas.open_project(cur)
            saved_rooms = [i for i in probe._canvas.scene().items()
                           if isinstance(i, RoomItem)]
            assert len(saved_rooms) == 1
            probe.close()
            qapp.processEvents()
            assert w._canvas.project_path == nxt
            assert w._canvas._undo_stack.isClean()
    finally:
        QMessageBox.question = orig

    # Sample open + Cancel does not load the sample.
    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Cancel)
    try:
        w._canvas.new_project()
        qapp.processEvents()
        room = _dirty(w)
        w._open_sample("garage.acad")
        qapp.processEvents()
        assert asked
        assert room.scene() is w._canvas.scene()
    finally:
        QMessageBox.question = orig

    # Sample open + Discard loads the sample.
    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Discard)
    try:
        w._open_sample("garage.acad")
        qapp.processEvents()
        assert asked
        rooms = [i for i in w._canvas.scene().items() if isinstance(i, RoomItem)]
        assert rooms, "sample garage should have loaded"
        assert w._canvas._undo_stack.isClean()
    finally:
        QMessageBox.question = orig

    # New + Cancel keeps the drawing; New + Discard clears it.
    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Cancel)
    try:
        w._canvas.new_project()
        qapp.processEvents()
        room = _dirty(w)
        w._act_new()
        qapp.processEvents()
        assert asked
        assert room.scene() is w._canvas.scene()
    finally:
        QMessageBox.question = orig

    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Discard)
    try:
        w._act_new()
        qapp.processEvents()
        assert asked
        rooms = [i for i in w._canvas.scene().items() if isinstance(i, RoomItem)]
        assert rooms == []
        assert w._canvas._undo_stack.isClean()
    finally:
        QMessageBox.question = orig

    # Recent-files helper (no recents menu yet) uses the same prompt.
    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Cancel)
    try:
        room = _dirty(w)
        w._open_recent(r"C:\no-such-file.acad")
        qapp.processEvents()
        assert asked
        assert room.scene() is w._canvas.scene()
    finally:
        QMessageBox.question = orig

    w.close()
    qapp.processEvents()
    print("test_cq_r6_open_sample_new_prompt_save_discard_cancel: PASS")


def test_start_pole_prompts_like_file_new():
    """_start_pole replaces the sheet, but Cancel must not drop unsaved work.

    The Pole barn control is a Start-a-plan action. History shows the
    old merge-into-current behavior was the estimator preset path
    keeping operator items, not a deliberate "add a barn to this site."
    """
    qapp = app()
    from mainwindow import MainWindow
    from items import PostItem, RoomItem, RoofItem, WallItem

    w = MainWindow()
    qapp.processEvents()
    asked = []

    def _stub(result):
        def _question(*a, **k):
            asked.append((a, k))
            return result
        return staticmethod(_question)

    orig = QMessageBox.question

    def _structure(win):
        return [i for i in win._canvas.scene().items()
                if isinstance(i, (RoomItem, RoofItem, WallItem, PostItem))]

    # Clean sheet: no prompt, loads the 30x40 shop/office pole barn.
    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Cancel)
    try:
        w._canvas.new_project()
        qapp.processEvents()
        assert w._canvas._undo_stack.isClean()
        w._start_pole()
        qapp.processEvents()
        assert asked == [], "clean Start pole barn should not prompt"
        assert _structure(w), "pole barn preset should draw structure"
    finally:
        QMessageBox.question = orig

    # Dirty + Cancel leaves the user's room and does not load the barn.
    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Cancel)
    try:
        w._canvas.new_project()
        qapp.processEvents()
        room = _dirty(w, RoomItem(144, 120))
        before = list(_structure(w))
        w._start_pole()
        qapp.processEvents()
        assert asked, "dirty Start pole barn should prompt like File > New"
        title = asked[0][0][1] if asked and asked[0][0] else ""
        assert title == "Unsaved Changes"
        msg = asked[0][0][2] if asked and len(asked[0][0]) > 2 else ""
        assert "starting a pole barn plan" in msg
        assert room.scene() is w._canvas.scene()
        assert not w._canvas._undo_stack.isClean()
        assert list(_structure(w)) == before
    finally:
        QMessageBox.question = orig

    # Dirty + Discard replaces the sheet with the pole barn.
    asked.clear()
    QMessageBox.question = _stub(QMessageBox.StandardButton.Discard)
    try:
        w._start_pole()
        qapp.processEvents()
        assert asked
        got = _structure(w)
        rooms = [i for i in got if isinstance(i, RoomItem)]
        walls = [i for i in got if isinstance(i, WallItem)]
        assert len(rooms) == 4 and len(walls) == 9, (
            "discard should load the 30x40 shop/office pole barn, got "
            "rooms=%s walls=%s" % (len(rooms), len(walls)))
    finally:
        QMessageBox.question = orig

    w.close()
    qapp.processEvents()
    print("test_start_pole_prompts_like_file_new: PASS")


def test_cq_r6_est_get_sections_passes_room_story_including_basement():
    qapp = app()
    from mainwindow import MainWindow

    w = MainWindow()
    qapp.processEvents()
    first = RoomItem(144, 120)
    first.story = 1
    first.setPos(0, 0)
    basement = RoomItem(144, 96)
    basement.story = 0
    basement.setPos(200, 0)
    second = RoomItem(120, 120)
    second.story = 2
    second.setPos(0, 200)
    for r in (first, basement, second):
        w._canvas.scene().addItem(r)
    qapp.processEvents()
    w._act_calculate_materials()
    qapp.processEvents()

    secs = w._est_get_sections()
    stories = [s.get("story") for s in secs if "story" in s]
    assert 0 in stories, secs
    assert 1 in stories, secs
    assert 2 in stories, secs
    # Basement must stay 0; never coerced with `or 1`.
    basement_secs = [s for s in secs if s.get("story") == 0]
    assert len(basement_secs) == 1, secs
    assert basement_secs[0]["story"] is not None
    assert basement_secs[0]["story"] == 0
    assert 0 or 1 == 1  # document why `or 1` would have been wrong

    # A row with no linked room has no story key (harmless for the estimator).
    w._est_add_section_row("Unlinked", 20, 30, source_id=None)
    secs2 = w._est_get_sections()
    unlinked = [s for s in secs2 if s["label"] == "Unlinked"]
    assert len(unlinked) == 1
    assert "story" not in unlinked[0]

    w.close()
    qapp.processEvents()
    print("test_cq_r6_est_get_sections_passes_room_story_including_basement: PASS")


if __name__ == "__main__":
    test_cq_r6_open_sample_new_prompt_save_discard_cancel()
    test_start_pole_prompts_like_file_new()
    test_cq_r6_est_get_sections_passes_room_story_including_basement()
