"""cq-r3 A: changing a wall Story combo to Basement or 2nd must not crash."""
from tests._offscreen import app
from items import WallItem, story_to_index, index_to_story


def test_cq_r3_wall_story_combo_does_not_crash():
    qapp = app()
    from mainwindow import MainWindow

    w = MainWindow()
    qapp.processEvents()
    wall = WallItem(0, 0, 240, 0)
    wall.setPos(0, 0)
    w._canvas.scene().addItem(wall)
    wall.setSelected(True)
    w._on_selection_changed(w._canvas.scene().selectedItems())
    qapp.processEvents()

    assert w._prop_elev_frame is not None
    assert not w._prop_elev_frame.isHidden()
    assert wall.story == 1
    assert w._prop_story.currentIndex() == story_to_index(1)

    def _flush_until(pred, steps=20):
        for _ in range(steps):
            qapp.processEvents()
            if pred():
                return True
        return False

    # Basement (combo index 2 -> story 0)
    w._prop_story.setCurrentIndex(story_to_index(0))
    assert _flush_until(lambda: wall.story == 0), wall.story
    assert wall.story == 0
    assert index_to_story(w._prop_story.currentIndex()) == 0

    # 2nd floor (combo index 1 -> story 2)
    w._prop_story.setCurrentIndex(story_to_index(2))
    assert _flush_until(lambda: wall.story == 2), wall.story
    assert wall.story == 2

    # And back to 1st, still no crash.
    w._prop_story.setCurrentIndex(story_to_index(1))
    assert _flush_until(lambda: wall.story == 1), wall.story
    assert wall.story == 1

    w.close()
    qapp.processEvents()
    print("test_cq_r3_wall_story_combo_does_not_crash: PASS")


if __name__ == "__main__":
    test_cq_r3_wall_story_combo_does_not_crash()
