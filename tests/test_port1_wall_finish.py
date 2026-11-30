# -*- coding: utf-8 -*-
"""Port item 4: per-wall thickness, color and cladding (Premier Plan Studio).

A wall with no overrides serializes and paints as before; old files load
with an empty finish.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from PySide6.QtGui import QColor

from tests._offscreen import app
from items import WallItem, CasedOpeningItem
from canvas import CADCanvas
from metal_palette import WallFinish, METAL_COLORS_BY_NAME

ROOT = Path(__file__).resolve().parents[1]
WREN = ROOT / 'test_data' / 'wren-test-house-20261127.acad'
FINISH_KEYS = {'cladding', 'color', 'thickness_in', 'wainscot',
               'wainscot_height_in', 'wainscot_color', 'stone_style'}
RED = METAL_COLORS_BY_NAME['red']


def _canvas():
    app()
    return CADCanvas()


def test_default_wall_dict_unchanged_and_thickness_from_type():
    app()
    w = WallItem(0, 0, 120, 0, 'exterior_6')
    assert not (FINISH_KEYS & set(w.to_dict()))
    assert w.thickness_in() == 6.0 and w.pen().widthF() == 6.0
    assert w.pen().color() == w.type_color()


def test_override_thickness_color_cladding_round_trip():
    app()
    w = WallItem(0, 0, 120, 0, 'exterior_6')
    w.set_finish(WallFinish(thickness_in=10.0, color=RED, cladding='stone'))
    assert w.thickness_in() == 10.0 and w.type_thickness_in() == 6.0
    assert w.pen().widthF() == 10.0
    assert w.pen().color() == QColor(RED)
    d = w.to_dict()
    assert d['thickness_in'] == 10.0 and d['color'] == RED and d['cladding'] == 'stone'
    assert 'wainscot' not in d
    w2 = WallItem.from_dict(d)
    assert w2.finish == w.finish and w2.thickness_in() == 10.0
    assert 'Natural stone' in w2.info_str() and 'Red' in w2.info_str()


def test_bad_values_are_ignored_and_colors_snap_to_palette():
    w = WallItem.from_dict({'type': 'wall', 'id': 'a', 'x1': 0, 'y1': 0, 'x2': 10,
                            'y2': 0, 'wall_type': 'interior', 'thickness_in': 60,
                            'cladding': 'glass', 'color': '#ff0000'})
    assert w.finish.thickness_in is None and w.thickness_in() == 4.0
    assert w.finish.cladding is None
    assert w.finish.color == METAL_COLORS_BY_NAME['bright red']


def test_cased_opening_follows_thickness_override():
    c = _canvas()
    w = WallItem(0, 0, 240, 0, 'interior')
    c.scene().addItem(w)
    co = CasedOpeningItem(36, 4.0)
    co.setPos(100, 0)
    c.scene().addItem(co)
    w.set_finish(WallFinish(thickness_in=8.0))
    assert co.wall_thickness_in == 8.0


def test_save_and_reopen_keeps_finish():
    c = _canvas()
    w = WallItem(0, 0, 240, 0, 'exterior_6')
    w.set_finish(WallFinish(thickness_in=8.0, color=RED))
    c.scene().addItem(w)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'finish.acad')
        c.project_path = path
        assert c.save_project()
        raw = json.loads(Path(path).read_text(encoding='utf-8'))
        wd = [i for i in raw['items'] if i['type'] == 'wall'][0]
        assert wd['thickness_in'] == 8.0 and wd['color'] == RED
        c2 = _canvas()
        assert c2.open_project(path)
        w2 = [i for i in c2.scene().items() if isinstance(i, WallItem)][0]
        assert w2.finish == WallFinish(thickness_in=8.0, color=RED)


def test_old_file_walls_load_with_empty_finish_and_same_keys():
    raw = json.loads(WREN.read_text(encoding='utf-8'))
    c = _canvas()
    assert c.open_project(str(WREN))
    walls = [i for i in c.scene().items() if isinstance(i, WallItem)]
    assert walls
    for w in walls:
        assert w.finish == WallFinish()
        assert not (FINISH_KEYS & set(w.to_dict()))


def test_properties_thickness_color_cladding_with_undo():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        w = WallItem(0, 0, 240, 0, 'exterior_6')
        c.scene().addItem(w)
        w.setSelected(True)
        win._on_selection_changed([w])
        assert not win._prop_wfin_frame.isHidden()
        assert win._prop_wthick.value() == win._prop_wthick.minimum()
        assert '6"' in win._prop_wthick.specialValueText()
        win._prop_wthick.setValue(10.0)
        assert w.thickness_in() == 10.0
        win._prop_wcolor.setCurrentIndex(win._prop_wcolor.findData(RED))
        assert w.finish.color == RED
        win._prop_wclad.setCurrentIndex(win._prop_wclad.findData('siding'))
        assert w.finish.cladding == 'siding'
        assert win._prop_wcolor.count() == 22
        c._undo_stack.undo()
        assert w.finish.cladding is None and w.finish.color == RED
        c._undo_stack.undo()
        c._undo_stack.undo()
        assert w.finish == WallFinish()
        win._prop_wthick.setValue(win._prop_wthick.minimum())
        assert w.finish == WallFinish()
    finally:
        win.close()
