# -*- coding: utf-8 -*-
"""cq-r14: keep deck height on parse/range error; floor-plan tooltip hyphens."""
from __future__ import annotations

from mainwindow import (
    DECK_HEIGHT_RANGE_ERR,
    parse_deck_height_in,
)
from items import RoomItem
from tests._offscreen import app


def _window():
    qapp = app()
    from mainwindow import MainWindow
    w = MainWindow()
    qapp.processEvents()
    return qapp, w


def _close(qapp, w):
    w.close()
    qapp.processEvents()


def _porch(w):
    room = RoomItem(180, 120)
    room.label = "Front Porch"
    w._canvas.scene().addItem(room)
    room.setSelected(True)
    w._on_selection_changed([room])
    return room


def _is_error_style(box) -> bool:
    sheet = box.styleSheet() or ""
    return "c04040" in sheet.lower() or "red" in sheet.lower() or "border" in sheet.lower()


def test_cq_r14_junk_over_stored_height_is_not_deleted():
    qapp, w = _window()
    try:
        porch = _porch(w)
        w._prop_deck_height.setText("4' 6\"")
        w._prop_commit_deck_height()
        qapp.processEvents()
        assert abs(porch.deck_height_in - 54.0) < 0.01
        before = w._canvas._undo_stack.count()

        w._prop_deck_height.setText("abc")
        w._prop_commit_deck_height()
        qapp.processEvents()
        assert abs(porch.deck_height_in - 54.0) < 0.01
        assert porch.to_dict()["deck_height_in"] == porch.deck_height_in
        assert w._prop_deck_height.text() == "abc"
        assert _is_error_style(w._prop_deck_height)
        msg = w._status.currentMessage() or ""
        assert "Cannot read deck height" in msg
        assert "abc" in msg
        assert w._canvas._undo_stack.count() == before
    finally:
        _close(qapp, w)
    print("test_cq_r14_junk_over_stored_height_is_not_deleted: PASS")


def test_cq_r14_height_over_20_ft_is_rejected():
    inches, err = parse_deck_height_in("48")
    assert inches is None and err == DECK_HEIGHT_RANGE_ERR
    inches, err = parse_deck_height_in("400")
    assert inches is None and err == DECK_HEIGHT_RANGE_ERR
    inches, err = parse_deck_height_in("20")
    assert inches == 240.0 and err is None
    inches, err = parse_deck_height_in('240"')
    assert inches == 240.0 and err is None

    qapp, w = _window()
    try:
        porch = _porch(w)
        w._prop_deck_height.setText("4' 6\"")
        w._prop_commit_deck_height()
        qapp.processEvents()
        assert abs(porch.deck_height_in - 54.0) < 0.01
        before = w._canvas._undo_stack.count()

        for raw in ("48", "400"):
            w._prop_deck_height.setText(raw)
            w._prop_commit_deck_height()
            qapp.processEvents()
            assert abs(porch.deck_height_in - 54.0) < 0.01, raw
            assert porch.to_dict()["deck_height_in"] == porch.deck_height_in
            assert w._prop_deck_height.text() == raw
            assert _is_error_style(w._prop_deck_height)
            assert (w._status.currentMessage() or "") == DECK_HEIGHT_RANGE_ERR
            assert w._canvas._undo_stack.count() == before
    finally:
        _close(qapp, w)
    print("test_cq_r14_height_over_20_ft_is_rejected: PASS")


if __name__ == "__main__":
    test_cq_r14_junk_over_stored_height_is_not_deleted()
    test_cq_r14_height_over_20_ft_is_rejected()
