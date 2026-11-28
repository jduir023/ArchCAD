"""FAIL 7: Basement story in combos, stamp, save/load, estimator and 3D."""
from tests._offscreen import app
from pathlib import Path
import tempfile


def test_fail7_basement_story_save_load_and_panels():
    qapp = app()
    from items import (
        RoomItem, WallItem, RoofItem, parse_story, story_to_index,
        index_to_story, STORY_LABELS,
    )
    from mainwindow import MainWindow

    assert STORY_LABELS[0] == '1st floor'
    assert STORY_LABELS[1] == '2nd floor'
    assert 'Basement' in STORY_LABELS
    assert index_to_story(0) == 1
    assert index_to_story(1) == 2
    assert index_to_story(2) == 0
    assert story_to_index(0) == 2
    assert parse_story(None, 1) == 1
    assert parse_story(0, 1) == 0

    # Old files default to 1st floor; explicit 0 stays basement.
    r = RoomItem(120, 120)
    d = r.to_dict()
    assert '_story' not in d
    old = RoomItem.from_dict({'id': 'a', 'w': 120, 'h': 120, 'x': 0, 'y': 0})
    assert old.story == 1
    r.story = 0
    d0 = r.to_dict()
    assert d0['_story'] == 0
    loaded = RoomItem.from_dict(d0)
    assert loaded.story == 0
    assert 'Basement' in loaded.info_str()
    r2 = RoomItem.from_dict({**d0, '_story': 2})
    assert r2.story == 2

    w = MainWindow()
    qapp.processEvents()
    labels = [w._cmb_elev_story.itemText(i) for i in range(w._cmb_elev_story.count())]
    prop_labels = [w._prop_story.itemText(i) for i in range(w._prop_story.count())]
    assert labels == list(STORY_LABELS)
    assert prop_labels == list(STORY_LABELS)
    assert w._cmb_elev_story.currentIndex() == 0
    assert w._canvas._elev_story == 1

    room = RoomItem(144, 144)
    room.story = 0
    room.setPos(0, 0)
    w._canvas.scene().addItem(room)
    room.setSelected(True)
    w._on_selection_changed(w._canvas.scene().selectedItems())
    qapp.processEvents()
    assert w._prop_story.currentIndex() == 2
    assert 'Basement' in w._prop_info.text()

    # Stamp from the Design combo
    w._cmb_elev_story.setCurrentIndex(2)
    qapp.processEvents()
    assert w._canvas._elev_story == 0
    wall = WallItem(0, 0, 144, 0)
    w._canvas._apply_draw_elev(wall)
    assert wall.story == 0

    # 2nd-floor index is still 1 (smoke tests depend on this)
    w._cmb_elev_story.setCurrentIndex(1)
    qapp.processEvents()
    assert w._canvas._elev_story == 2

    with tempfile.TemporaryDirectory() as td:
        path = str(Path(td) / 'basement.acad')
        w._canvas.project_path = path
        assert w._canvas.save_project()
        w._canvas.new_project()
        assert w._canvas.open_project(path)
        rooms = [i for i in w._canvas.scene().items() if isinstance(i, RoomItem)]
        assert len(rooms) == 1
        assert rooms[0].story == 0

    # Estimator and 3D should not crash on a basement room
    rooms[0].setSelected(True)
    est_error = None
    try:
        w._act_calculate_materials()
        qapp.processEvents()
    except Exception as exc:
        est_error = exc
    assert est_error is None, f'estimator crashed on basement: {est_error!r}'

    face_error = None
    try:
        w._build_3d_faces('gable')
    except Exception as exc:
        face_error = exc
    assert face_error is None, f'3D crashed on basement: {face_error!r}'

    w.close()
    qapp.processEvents()
    print('test_fail7_basement_story_save_load_and_panels: PASS')


if __name__ == '__main__':
    test_fail7_basement_story_save_load_and_panels()
