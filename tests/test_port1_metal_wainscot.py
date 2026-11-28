# -*- coding: utf-8 -*-
"""Port item 5: metal panel siding, 21 metal colors, wainscot (Plan Studio)."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from tests._offscreen import app
from items import WallItem
from canvas import CADCanvas
from metal_palette import WallFinish, METAL_COLORS, METAL_COLORS_BY_NAME

ROOT = Path(__file__).resolve().parents[1]
GALV = METAL_COLORS_BY_NAME['galvalume']
CHAR = METAL_COLORS_BY_NAME['charcoal']


def _canvas():
    app()
    return CADCanvas()


def test_metal_wainscot_round_trip_and_info():
    app()
    w = WallItem(0, 0, 240, 0, 'exterior_6')
    w.height_in = 120.0
    w.set_finish(WallFinish(cladding='metal', color=GALV, wainscot='metal',
                            wainscot_height_in=42.0, wainscot_color=CHAR))
    d = w.to_dict()
    assert d['cladding'] == 'metal' and d['color'] == GALV
    assert d['wainscot'] == 'metal' and d['wainscot_height_in'] == 42.0
    assert d['wainscot_color'] == CHAR
    w2 = WallItem.from_dict(d)
    assert w2.finish == w.finish
    info = w2.info_str()
    assert 'Vertical metal' in info and 'Metal wainscoting' in info and 'Charcoal' in info


def test_stone_wainscot_height_clamped_to_wall():
    w = WallItem.from_dict({'type': 'wall', 'id': 's', 'x1': 0, 'y1': 0, 'x2': 10, 'y2': 0,
                            'wall_type': 'exterior_6', 'height_in': 96,
                            'wainscot': 'stone', 'wainscot_height_in': 200,
                            'stone_style': 'fieldstone'})
    assert w.finish.wainscot == 'stone' and w.finish.stone_style == 'fieldstone'
    assert w.finish.wainscot_height_in == 36.0


def test_plan_studio_keys_import():
    w = WallItem.from_dict({'type': 'wall', 'id': 'u', 'x1': 0, 'y1': 0, 'x2': 10, 'y2': 0,
                            'wall_type': 'exterior_6', 'material': 'metal',
                            'baseType': 'metal', 'baseHeight': 4, 'baseColor': 'Black'})
    assert w.finish.cladding == 'metal' and w.finish.wainscot == 'metal'
    assert w.finish.wainscot_height_in == 48.0
    assert w.finish.wainscot_color == METAL_COLORS_BY_NAME['black']


def test_save_and_reopen_keeps_wainscot():
    c = _canvas()
    w = WallItem(0, 0, 240, 0, 'exterior_6')
    w.set_finish(WallFinish(cladding='metal', color=GALV, wainscot='stone',
                            wainscot_height_in=30.0, stone_style='limestone'))
    c.scene().addItem(w)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'wain.acad')
        c.project_path = path
        assert c.save_project()
        c2 = _canvas()
        assert c2.open_project(path)
        w2 = [i for i in c2.scene().items() if isinstance(i, WallItem)][0]
        assert w2.finish == w.finish


def test_properties_metal_and_wainscot_rows_with_undo():
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        c = win._canvas
        w = WallItem(0, 0, 240, 0, 'exterior_6')
        c.scene().addItem(w)
        w.setSelected(True)
        win._on_selection_changed([w])
        assert win._prop_wclad.findData('metal') == 1
        assert win._prop_wcolor.count() == len(METAL_COLORS) + 1 == 22
        assert win._prop_wwain_h.isHidden() and win._prop_wstone.isHidden()
        win._prop_wclad.setCurrentIndex(win._prop_wclad.findData('metal'))
        win._prop_wcolor.setCurrentIndex(win._prop_wcolor.findData(GALV))
        win._prop_wwain.setCurrentIndex(win._prop_wwain.findData('metal'))
        assert w.finish.wainscot == 'metal' and w.finish.wainscot_height_in == 36.0
        assert not win._prop_wwain_h.isHidden() and not win._prop_wwain_c.isHidden()
        win._prop_wwain_h.setValue(48.0)
        win._prop_wwain_c.setCurrentIndex(win._prop_wwain_c.findData(CHAR))
        assert w.finish == WallFinish(cladding='metal', color=GALV, wainscot='metal',
                                      wainscot_height_in=48.0, wainscot_color=CHAR)
        win._prop_wwain.setCurrentIndex(win._prop_wwain.findData('stone'))
        assert not win._prop_wstone.isHidden() and win._prop_wwain_c.isHidden()
        assert w.finish.wainscot_color is None
        c._undo_stack.undo()
        assert w.finish.wainscot == 'metal' and w.finish.wainscot_color == CHAR
        win._on_selection_changed([w])
        assert win._prop_wwain_h.value() == 48.0
        for _ in range(5):
            c._undo_stack.undo()
        assert w.finish == WallFinish()
        assert not ({'cladding', 'wainscot', 'color'} & set(w.to_dict()))
    finally:
        win.close()
