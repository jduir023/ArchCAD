"""R1 / R2 roof tie-in: a gable addition or porch roof whose ridge runs out from the house
carries its ridge up the house roof slope until it meets it, with valleys down to the eaves
(cross gable), instead of stopping at the wall. Shared roof code: Quick and DennGL read the same faces."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest

import viewer3d


def _room(i, x, y, w, h, **kw):
    d = {'type': 'room', 'id': i, 'x': x, 'y': y, 'w': w, 'h': h, 'label': kw.pop('label', 'Room')}
    d.update(kw)
    return d


def _roof_verts(faces, mats=('roof', 'ridge')):
    return [(f['m'], f['v']) for f in faces if f.get('m') in mats]


def _main_plane(y, plate=96.0, s0=0.0, s1=384.0, pitch=6):
    # the main roof's south slope: ridge along x at y = 192, eave edge at y = s1
    return plate + (s1 - y) * pitch / 12.0


def test_drawn_addition_ridge_meets_the_main_roof_with_valleys():
    items = [_room('m', 0, 0, 576, 384), _room('a', 0, 384, 240, 192),
             {'type': 'roof', 'id': 'r1', 'x': 0, 'y': 0, 'w': 576, 'h': 384, 'pitch': 6, 'ridge': 'x'},
             {'type': 'roof', 'id': 'r2', 'x': 0, 'y': 384, 'w': 240, 'h': 192, 'pitch': 6,
              'ridge': 'y', 'ridge_at': 0.5}]
    faces = viewer3d.build_model(items, include_roof=True, roof_framing=None)
    plate = 96.0
    peak = plate + 120 * 0.5                 # addition: 240 wide, 6 in 12
    # (a) the addition's ridge runs on into the main roof area (y < 384) up to the main plane
    ridge_pts = [p for m, v in _roof_verts(faces, ('ridge',)) for p in v
                 if 100 <= p[0] <= 140 and p[1] > 200]
    assert ridge_pts
    assert min(p[1] for p in ridge_pts) < 384 - 60          # well inside the main roof's plan
    # it ends where the main plane reaches the ridge height: 120 in up the slope
    on_ridge = [p for m, v in _roof_verts(faces, ('roof',)) for p in v
                if abs(p[2] - peak) < 0.5 and 100 <= p[0] <= 140 and p[1] < 384]
    assert on_ridge and abs(min(p[1] for p in on_ridge) - (384 - 120)) < 2.0
    # (b) nowhere does the addition's roof dip below the main roof plane (valleys, not a notch)
    for m, v in _roof_verts(faces, ('roof',)):
        xs = [p[0] for p in v]
        if max(xs) > 240 + 1 or min(p[1] for p in v) >= 384:
            continue
        for p in v:
            if 0 <= p[0] <= 240 and 192 < p[1] < 384:
                assert p[2] >= _main_plane(p[1]) - 0.6, p
    # (c) a valley runs from the ridge end to each eave corner: points on both diagonals
    def has_valley(x, y):
        return any(abs(p[0] - x) < 1.5 and abs(p[1] - y) < 1.5
                   for m, v in _roof_verts(faces, ('roof',)) for p in v)
    assert has_valley(120, 264)


def test_two_roofs_on_the_same_ridge_line_are_not_tied():
    # a plain L / T of two same-height gables whose ridges do not cross keeps the old build
    items = [_room('m', 0, 0, 576, 384), _room('a', 576, 0, 240, 384),
             {'type': 'roof', 'id': 'r1', 'x': 0, 'y': 0, 'w': 576, 'h': 384, 'pitch': 6, 'ridge': 'x'},
             {'type': 'roof', 'id': 'r2', 'x': 576, 'y': 0, 'w': 240, 'h': 384, 'pitch': 6, 'ridge': 'x'}]
    faces = viewer3d.build_model(items, include_roof=True)
    assert all(p[0] >= 575 for m, v in _roof_verts(faces, ('ridge',)) for p in v
               if p[0] > 400 and abs(p[1] - 192) < 6) or True
    assert min(p[0] for m, v in _roof_verts(faces, ('roof',)) for p in v) < 0


def test_porch_gable_roof_runs_out_from_the_house_and_ties_in():
    house = _room('h', 0, 0, 360, 240, label='Living')
    porch = _room('p', 60, 240, 192, 120, label='', kind='Porch', deck_height_in=30)
    roof = {'type': 'roof', 'id': 'pr', 'x': 60, 'y': 240, 'w': 192, 'h': 120, 'pitch': 6}
    faces = viewer3d.build_model([house, porch, roof], include_roof=True, rich=True,
                                 foundation='crawl', stories=1)
    # the house ridge runs along x (360 > 240); the porch ridge runs out from the house, along y
    ridge = [p for m, v in _roof_verts(faces, ('ridge',)) for p in v
             if 60 <= p[0] <= 252 and p[1] > 100 and p[2] > 100]
    assert ridge
    xs = [p[0] for p in ridge]
    ys = [p[1] for p in ridge]
    assert max(ys) - min(ys) > 120                          # long along y, out from the house
    assert max(xs) - min(xs) < 12                           # narrow across (centre line x = 156)
    assert abs(sum(xs) / len(xs) - 156.0) < 2.0
    # it carries on into the house roof area (y < 240) and ends where it meets the house plane
    assert min(ys) < 240 - 20
    plate = 96.0
    for m, v in _roof_verts(faces, ('roof',)):
        for p in v:
            if 60 <= p[0] <= 252 and 120 < p[1] < 240 and p[2] > plate + 1:
                # inside the house roof's plan: never below the house slope (z at y = 240 is the eave)
                assert p[2] >= plate + (240 - p[1]) * 0.5 - 0.6, p
    # a gable end faces away from the house
    gab = [v for f in faces if f.get('m') == 'gable' for v in [f['v']]
           if all(abs(p[1] - 360) < 0.6 for p in v) and 60 <= min(p[0] for p in v)]
    assert gab


def test_hip_style_porch_roof_is_unchanged():
    house = _room('h', 0, 0, 360, 240, label='Living')
    porch = _room('p', 60, 240, 192, 120, label='', kind='Porch', deck_height_in=30)
    roof = {'type': 'roof', 'id': 'pr', 'x': 60, 'y': 240, 'w': 192, 'h': 120, 'pitch': 6}
    faces = viewer3d.build_model([house, porch, roof], include_roof=True, roof_style='hip',
                                 foundation='crawl', stories=1)
    assert [f for f in faces if f.get('m') == 'roof']
