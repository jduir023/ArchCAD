# -*- coding: utf-8 -*-
"""cq-r15: snow-load label visible at small sizes; over-20-ft status echoes input."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from mainwindow import (
    GROUND_SNOW_TIP,
    deck_height_range_err,
    parse_deck_height_in,
)
from tests._offscreen import app
from tests.test_cq_r14 import _close, _is_error_style, _porch, _window


def _label_text_fits(lbl: QLabel) -> bool:
    """True when the label's text is fully inside its contents rect."""
    text = lbl.text() or ""
    r = lbl.contentsRect()
    flags = int(lbl.alignment())
    if lbl.wordWrap():
        flags |= int(Qt.TextFlag.TextWordWrap)
    br = lbl.fontMetrics().boundingRect(r, flags, text)
    return br.width() <= r.width() and br.height() <= r.height() and r.width() > 0 and r.height() > 0


def _prepare_foundation_page(w, qapp, width, height):
    """Lay out the Foundation page at a small window size.

    MainWindow's shipped minimum is 1100x700, so the test drops that (and
    the estimator dock's 480px floor) long enough to hit 800x420 / 1024x576.
    """
    w.setMinimumSize(0, 0)
    dock = getattr(w, "_estimator_dock", None)
    if dock is not None:
        dock.setMinimumSize(0, 0)
        dock.setMinimumWidth(0)
        dock.show()
        dock.raise_()
    w.show()
    # Layout minimums exceed 800x420; fixed size is required to actually land
    # on Wren's walk sizes (plain resize snaps back to the hint).
    w.setFixedSize(width, height)
    qapp.processEvents()
    w._est_show_page("foundation")
    if hasattr(w, "_est_sec_substructure"):
        w._est_sec_substructure.set_expanded(True)
        w._est_sec_substructure.show()
    w._est_ground_snow_row.show()
    w._est_ground_snow_lbl.show()
    # Force a layout pass on the scroll page that holds the row.
    row = w._est_ground_snow_row
    parent = row.parent()
    while parent is not None:
        parent.updateGeometry()
        parent = parent.parent()
    qapp.processEvents()


def test_cq_r15_ground_snow_label_not_clipped_at_small_sizes():
    qapp, w = _window()
    try:
        lbl = w._est_ground_snow_lbl
        assert isinstance(lbl, QLabel)
        assert lbl.text() == "Ground snow load (psf)"
        assert lbl.wordWrap()
        assert lbl.toolTip() == GROUND_SNOW_TIP
        assert "Ground snow load" in GROUND_SNOW_TIP
        for width, height in ((800, 420), (1024, 576)):
            _prepare_foundation_page(w, qapp, width, height)
            assert w.width() == width and w.height() == height, (w.width(), w.height())
            assert _label_text_fits(lbl), (
                f"clipped at {width}x{height}: text={lbl.text()!r} "
                f"contents={lbl.contentsRect()} "
                f"size={lbl.size()} hint={lbl.sizeHint()}"
            )
            assert lbl.text() == "Ground snow load (psf)"
    finally:
        _close(qapp, w)
    print("test_cq_r15_ground_snow_label_not_clipped_at_small_sizes: PASS")


def test_cq_r15_over_20_ft_status_echoes_typed_value():
    assert deck_height_range_err("400") == (
        'Porch height "400" is over 20 ft; enter feet-inches like 4\'6"'
    )
    inches, err = parse_deck_height_in("400")
    assert inches is None and err == deck_height_range_err("400")
    inches, err = parse_deck_height_in("48")
    assert inches is None and err == deck_height_range_err("48")
    inches, err = parse_deck_height_in("21")
    assert inches is None and err == deck_height_range_err("21")

    qapp, w = _window()
    try:
        porch = _porch(w)
        w._prop_deck_height.setText("4' 6\"")
        w._prop_commit_deck_height()
        qapp.processEvents()
        assert abs(porch.deck_height_in - 54.0) < 0.01
        for raw in ("400", "48", "25'"):
            w._prop_deck_height.setText(raw)
            w._prop_commit_deck_height()
            qapp.processEvents()
            msg = w._status.currentMessage() or ""
            assert msg == deck_height_range_err(raw), msg
            assert f'Porch height "{raw}"' in msg
            assert "over 20 ft" in msg
            assert "4'6\"" in msg
            assert _is_error_style(w._prop_deck_height)
            assert abs(porch.deck_height_in - 54.0) < 0.01
            assert w._prop_deck_height.text() == raw
    finally:
        _close(qapp, w)
    print("test_cq_r15_over_20_ft_status_echoes_typed_value: PASS")


def test_cq_r15_close_denncad_matches_hyphen_window_title():
    qapp, w = _window()
    try:
        title = w.windowTitle()
        assert title.startswith("DennCad  -  "), title
        assert "\u2014" not in title
        helper = Path(__file__).resolve().parents[1] / "close_denncad.py"
        src = helper.read_text(encoding="utf-8")
        assert "MAIN_TITLE_PREFIX" in src
        assert "DennCad  -" in src
        assert "\u2014" not in src
        ns = {}
        exec(compile(src.split("user32 =")[0] + "\n", str(helper), "exec"), ns)
        # Re-read prefix from the file without running EnumWindows.
        prefix = None
        for line in src.splitlines():
            if "MAIN_TITLE_PREFIX" in line and "=" in line and "DennCad" in line:
                prefix = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
        assert prefix == "DennCad  -"
        assert title.startswith(prefix)
    finally:
        _close(qapp, w)
    print("test_cq_r15_close_denncad_matches_hyphen_window_title: PASS")


if __name__ == "__main__":
    test_cq_r15_ground_snow_label_not_clipped_at_small_sizes()
    test_cq_r15_over_20_ft_status_echoes_typed_value()
    test_cq_r15_close_denncad_matches_hyphen_window_title()
