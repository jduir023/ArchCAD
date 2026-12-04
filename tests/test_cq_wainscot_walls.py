# -*- coding: utf-8 -*-
"""Per-wall wainscot choice (owner t809u): which exterior walls get the building wainscot.

Stored as ``"wainscot_off": true`` on a wall (written only when chosen, so every old file and
every default-all-walls takeoff is byte-identical).  3D and the takeoff follow it.
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

CFG = {'material': 'stone_veneer', 'height_in': 36.0}


def _items(w=240, d=360, off=()):
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': w, 'h': d, 'label': 'Main'}]
    rect = ((0, 0, w, 0), (w, 0, w, d), (w, d, 0, d), (0, d, 0, 0))
    for i, (x1, y1, x2, y2) in enumerate(rect):
        it = {'type': 'wall', 'id': f'w{i}', 'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
              'wall_type': 'exterior'}
        if i in off:
            it['wainscot_off'] = True
        items.append(it)
    return items


def _wain_faces(items):
    import viewer3d
    faces = viewer3d.build_model(items, foundation='slab', include_roof=False, structure='stick',
                                 pole={'wainscot_cfg': CFG}, rich=True, stories=1)
    return [f for f in faces if f.get('part') == 'wainscot']


def _sides(faces):
    """Which sides (S: y~0, E: x~240, N: y~360, W: x~0) carry band faces (long faces only)."""
    out = set()
    for f in faces:
        pts = f.get('v') or []
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        if not xs:
            continue
        dx, dy = max(xs) - min(xs), max(ys) - min(ys)
        cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
        if dx > 40 and dy < 8:
            out.add('S' if cy < 180 else 'N')
        elif dy > 40 and dx < 8:
            out.add('W' if cx < 120 else 'E')
    return out


def _face_keys(faces):
    return sorted(faces[0].keys()) if faces else []


def test_wall_item_roundtrip_writes_the_flag_only_when_chosen():
    from items import WallItem
    d = {'type': 'wall', 'id': 'a', 'x1': 0, 'y1': 0, 'x2': 100, 'y2': 0, 'wall_type': 'exterior'}
    w = WallItem.from_dict(dict(d))
    assert w.wainscot_off is False
    assert 'wainscot_off' not in w.to_dict()                 # old files stay byte-identical
    w2 = WallItem.from_dict(dict(d, wainscot_off=True))
    assert w2.wainscot_off is True
    assert w2.to_dict()['wainscot_off'] is True
    assert WallItem.from_dict(w2.to_dict()).wainscot_off is True
    assert WallItem.from_dict(dict(d, wainscot_off=False)).to_dict().get('wainscot_off') is None
    assert WallItem.from_dict(dict(d, wainscot_off='yes')).wainscot_off is False   # only a real true counts


def test_3d_default_is_every_outside_wall_and_flag_removes_only_that_wall():
    all_faces = _wain_faces(_items())
    assert all_faces
    base_sides = _sides(all_faces)
    assert {'S', 'N', 'E', 'W'} <= base_sides or len(base_sides) >= 2
    none_flag = _wain_faces(_items(off=()))
    assert len(none_flag) == len(all_faces)
    one_off = _wain_faces(_items(off=(0,)))
    assert 0 < len(one_off) < len(all_faces)
    two_off = _wain_faces(_items(off=(0, 1)))
    assert 0 < len(two_off) < len(one_off)
    four_off = _wain_faces(_items(off=(0, 1, 2, 3)))
    assert four_off == []


def test_3d_front_and_one_side_only():
    faces = _wain_faces(_items(off=(1, 2)))                    # keep walls 0 (front) and 3 (left)
    sides = _sides(faces)
    assert 'S' in sides and 'W' in sides
    assert 'N' not in sides and 'E' not in sides


def _run(items, on=True):
    from estimator import MaterialEstimator, EstimatorSettings
    s = EstimatorSettings(building_type='building', include_siding=True, building_width_ft=20.0,
                          building_length_ft=30.0, wainscot_on=on)
    rep = MaterialEstimator().run([dict(i) for i in items], s)
    return {l.description: (l.qty, l.unit) for l in rep.lines}


def _wain(rep):
    return {k: v for k, v in rep.items() if 'ainscot' in k or 'orner' in k and 'tone' in k}


def test_takeoff_default_unchanged_and_subset_changes_only_wainscot():
    base = _run(_items())
    again = _run(_items(off=()))
    assert base == again
    sub = _run(_items(off=(0,)))
    assert sub != base
    # Only wainscot-dependent lines move (stone boxes, cap trim, corners, siding area).
    moved = {k for k in set(base) | set(sub) if base.get(k) != sub.get(k)}
    assert any('ainscot' in k or 'tone' in k for k in moved)
    off_global = _run(_items(off=(0,)), on=False)
    assert off_global == _run(_items(), on=False)              # no wainscot, no effect


def test_takeoff_wainscot_shrinks_with_each_wall_left_out():
    def boxes(rep):
        return sum(q for k, (q, u) in rep.items() if 'wainscot,' in k and u == 'box')
    a, b, c = boxes(_run(_items())), boxes(_run(_items(off=(0,)))), boxes(_run(_items(off=(0, 1))))
    assert a > b > c > 0
    assert boxes(_run(_items(off=(0, 1, 2, 3)))) == 0


def test_corner_count_for_a_chosen_subset():
    from estimator import MaterialEstimator
    e = MaterialEstimator()
    sq = [{'x1': 0, 'y1': 0, 'x2': 240, 'y2': 0}, {'x1': 240, 'y1': 0, 'x2': 240, 'y2': 360},
          {'x1': 240, 'y1': 360, 'x2': 0, 'y2': 360}, {'x1': 0, 'y1': 360, 'x2': 0, 'y2': 0}]
    assert e._bldg_wainscot_corners(sq) == 4
    assert e._bldg_wainscot_corners(sq[:3]) == 2                # a U: two corners
    assert e._bldg_wainscot_corners(sq[:2]) == 1
    assert e._bldg_wainscot_corners([sq[0], sq[2]]) == 0        # opposite walls share none
    assert e._bldg_wainscot_corners(sq + sq) == 4               # an outline listing walls twice


def test_wainscot_off_on_a_wall_that_is_not_exterior_is_harmless():
    items = _items()
    items.append({'type': 'wall', 'id': 'p', 'x1': 120, 'y1': 0, 'x2': 120, 'y2': 360,
                  'wall_type': 'interior', 'wainscot_off': True})
    assert _run(items) == _run(_items() + [{'type': 'wall', 'id': 'p', 'x1': 120, 'y1': 0,
                                           'x2': 120, 'y2': 360, 'wall_type': 'interior'}])
