# -*- coding: utf-8 -*-
"""Port item 6: door styles + swing hand + in/out (Premier Plan Studio).

Defaults (interior, left, in) serialize and paint exactly as before, so old
.acad files and their takeoff are unchanged.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage, QPainter, QColor

from tests._offscreen import app
from items import DoorItem, WallItem
from canvas import CADCanvas

ROOT = Path(__file__).resolve().parents[1]
WREN = ROOT / 'test_data' / 'wren-test-house-20261127.acad'
BASE_KEYS = {'type', 'id', 'x', 'y', 'width', 'height', 'rotation'}


def _canvas():
    app()
    return CADCanvas()


def _render(item) -> QImage:
    r = item.boundingRect()
    img = QImage(int(r.width()) + 2, int(r.height()) + 2, QImage.Format.Format_ARGB32)
    img.fill(QColor(255, 255, 255, 0))
    p = QPainter(img)
    p.translate(-r.left() + 1, -r.top() + 1)
    item.paint(p, None)
    p.end()
    return img

def _image_bytes(img: QImage) -> bytes:
    """Pixel bytes of a QImage. PySide6 constBits() is a memoryview."""
    buf = img.constBits()
    n = img.sizeInBytes()
    if isinstance(buf, memoryview):
        return bytes(buf[:n])
    return bytes(memoryview(buf)[:n])


def test_default_door_dict_unchanged():
    d = DoorItem(36)
    assert d.door_style == 'interior' and d.swing == 'left' and d.direction == 'in'
    assert set(d.to_dict()) == BASE_KEYS


def test_style_keys_written_only_when_set_and_round_trip():
    d = DoorItem(72, 84)
    d.set_style('storefront', 'right', 'out')
    dd = d.to_dict()
    assert dd['door_style'] == 'storefront' and dd['swing'] == 'right'
    assert dd['direction'] == 'out'
    d2 = DoorItem.from_dict(dd)
    assert d2.style_state() == ('storefront', 'right', 'out')
    d.set_style('interior', 'left', 'in')
    assert set(d.to_dict()) == BASE_KEYS


def test_bad_values_fall_back_to_defaults():
    d = DoorItem.from_dict({'type': 'door', 'id': 'x', 'x': 0, 'y': 0,
                            'door_style': 'bogus', 'swing': 'up', 'direction': 'sideways'})
    assert d.style_state() == ('interior', 'left', 'in')
    # Plan Studio spelling is accepted too.
    d = DoorItem.from_dict({'type': 'door', 'id': 'y', 'x': 0, 'y': 0, 'doorStyle': 'glass'})
    assert d.door_style == 'glass'


def test_every_style_paints_and_hand_direction_change_the_drawing():
    app()
    base = DoorItem(36)
    img0 = _render(base)
    seen = set()
    for style in ('interior', 'entry', 'glass', 'storefront', 'overhead', 'open'):
        for swing in ('left', 'right'):
            for direction in ('in', 'out'):
                d = DoorItem(36)
                d.set_style(style, swing, direction)
                img = _render(d)
                assert not img.isNull()
                seen.add(_image_bytes(img))
    assert len(seen) > 12
    # Defaults render the same as a fresh door.
    d = DoorItem(36)
    d.set_style('interior', 'left', 'in')
    assert _render(d) == img0
    r = DoorItem(36)
    r.set_style(swing='right')
    assert _render(r) != img0


def test_out_swing_bounding_rect_covers_other_side():
    d = DoorItem(36)
    assert d.boundingRect().bottom() < 36
    d.set_style(direction='out')
    assert d.boundingRect().bottom() >= 36 + 4


def test_save_and_reopen_keeps_style():
    c = _canvas()
    c.scene().addItem(WallItem(0, 0, 240, 0, 'exterior_6'))
    d = DoorItem(120, 96)
    d.set_style('overhead', direction='out')
    d.setPos(60, 0)
    c.scene().addItem(d)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'styles.acad')
        c.project_path = path
        assert c.save_project()
        raw = json.loads(Path(path).read_text(encoding='utf-8'))
        dd = [i for i in raw['items'] if i['type'] == 'door'][0]
        assert dd['door_style'] == 'overhead' and dd['direction'] == 'out'
        assert 'swing' not in dd
        c2 = _canvas()
        assert c2.open_project(path)
        d2 = [i for i in c2.scene().items() if isinstance(i, DoorItem)][0]
        assert d2.style_state() == ('overhead', 'left', 'out')
        assert (d2.door_width, d2.door_height) == (120.0, 96.0)


def test_old_file_doors_load_with_default_style_and_same_dicts():
    raw = json.loads(WREN.read_text(encoding='utf-8'))
    c = _canvas()
    assert c.open_project(str(WREN))
    doors = [i for i in c.scene().items() if isinstance(i, DoorItem)]
    assert doors
    for d in doors:
        assert d.style_state() == ('interior', 'left', 'in')
        assert not ({'door_style', 'swing', 'direction'} & set(d.to_dict()))
    assert not any('door_style' in d for d in raw['items'])


def test_paste_keeps_style():
    c = _canvas()
    d = DoorItem(36)
    d.set_style('glass', 'right')
    c.scene().addItem(d)
    d2 = DoorItem.from_dict(d.to_dict())
    assert d2.style_state() == ('glass', 'right', 'in')


def test_ribbon_style_offers_preset_and_new_doors_take_it():
    app()
    from mainwindow import MainWindow, _DOOR_W_IN
    win = MainWindow()
    try:
        c = win._canvas
        assert c._door_width == 32 and c._door_style == 'interior'
        i = win._cmb_door_style.findData('overhead')
        win._cmb_door_style.setCurrentIndex(i)
        assert c._door_style == 'overhead'
        assert (c._door_width, c._door_height) == (120, 96.0)
        assert _DOOR_W_IN[win._cmb_door.currentIndex()] == 120
        win._cmb_door_style.setCurrentIndex(win._cmb_door_style.findData('entry'))
        assert (c._door_width, c._door_height) == (36, 80.0)
        # A width picked after the style is kept.
        win._cmb_door.setCurrentIndex(_DOOR_W_IN.index(30))
        assert c._door_width == 30 and c._door_style == 'entry'
        win._cmb_opening_kind.setCurrentIndex(1)
        assert win._cmb_door_style.isHidden()
    finally:
        win.close()


def test_properties_style_swing_direction_undo():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        d = DoorItem(36)
        c.scene().addItem(d)
        d.setSelected(True)
        win._on_selection_changed([d])
        assert not win._prop_dstyle_frame.isHidden()
        assert not win._prop_dswing.isHidden()
        win._prop_dswing.setCurrentIndex(win._prop_dswing.findData('right'))
        assert d.swing == 'right'
        win._prop_dstyle.setCurrentIndex(win._prop_dstyle.findData('overhead'))
        assert d.door_style == 'overhead' and d.door_width == 36   # size kept
        assert win._prop_dswing.isHidden() and not win._prop_ddir.isHidden()
        c._undo_stack.undo()
        assert d.style_state() == ('interior', 'right', 'in')
        c._undo_stack.undo()
        assert d.style_state() == ('interior', 'left', 'in')
        c._undo_stack.redo()
        assert d.swing == 'right'
        w = WallItem(0, 300, 100, 300, 'exterior_6')
        c.scene().addItem(w)
        win._on_selection_changed([w])
        assert win._prop_dstyle_frame.isHidden()
    finally:
        win.close()
