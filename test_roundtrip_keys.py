"""Numeric wall keys keep their loaded JSON type on save (int stays int)."""
from __future__ import annotations

from items import WallItem
from metal_palette import WallFinish, json_keep_num, is_json_int, validate_wall_finish


def test_json_keep_num():
    assert is_json_int(108) is True
    assert is_json_int(108.0) is False
    assert is_json_int(True) is False
    assert json_keep_num(108.0, True) == 108 and type(json_keep_num(108.0, True)) is int
    assert type(json_keep_num(108.0, False)) is float
    assert type(json_keep_num(108.5, True)) is float


def test_wall_height_int_stays_int_float_stays_float():
    base = {
        'type': 'wall', 'id': 1,
        'x1': 0.0, 'y1': 0.0, 'x2': 120.0, 'y2': 0.0,
        'wall_type': 'exterior_6',
    }
    w = WallItem.from_dict(dict(base, height_in=108))
    out = w.to_dict()
    assert out['height_in'] == 108
    assert type(out['height_in']) is int

    w2 = WallItem.from_dict(dict(base, height_in=108.0))
    out2 = w2.to_dict()
    assert out2['height_in'] == 108.0
    assert type(out2['height_in']) is float


def test_wainscot_height_int_stays_int():
    base = {
        'type': 'wall', 'id': 2,
        'x1': 0.0, 'y1': 0.0, 'x2': 120.0, 'y2': 0.0,
        'wall_type': 'exterior_6',
        'height_in': 108,
        'cladding': 'metal',
        'wainscot': 'metal',
        'wainscot_height_in': 36,
        'thickness_in': 5.5,
    }
    out = WallItem.from_dict(base).to_dict()
    assert type(out['height_in']) is int
    assert type(out['wainscot_height_in']) is int
    assert out['wainscot_height_in'] == 36
    assert type(out['thickness_in']) is float

    base_f = dict(base, height_in=108.0, wainscot_height_in=36.0)
    out_f = WallItem.from_dict(base_f).to_dict()
    assert type(out_f['height_in']) is float
    assert type(out_f['wainscot_height_in']) is float


def test_finish_default_does_not_claim_int():
    # Missing / invalid height gets a default; that default is a float.
    f = validate_wall_finish({'wainscot': 'metal', 'height_in': 108}, wall_height_in=108.0)
    d = f.to_dict()
    assert 'wainscot_height_in' in d
    assert type(d['wainscot_height_in']) is float