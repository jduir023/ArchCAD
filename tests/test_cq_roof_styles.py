"""P2-1: the 3D Roof pick of shed / flat / gambrel / mansard shapes the drawn roof pieces
(a drawing with drawn roofs used to show the gable or hip whatever was picked). Shared
build_model code, so Quick and DennGL show the same shape."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest

import viewer3d

PLATE = 96.0


def _items():
    def room(i, x, y, w, h):
        return {'type': 'room', 'id': i, 'x': x, 'y': y, 'w': w, 'h': h, 'label': 'Room'}
    return [room('m', 0, 0, 576, 384), room('a', 0, 384, 240, 192),
            {'type': 'roof', 'id': 'r1', 'x': 0, 'y': 0, 'w': 576, 'h': 384, 'pitch': 6, 'ridge': 'x'},
            {'type': 'roof', 'id': 'r2', 'x': 0, 'y': 384, 'w': 240, 'h': 192, 'pitch': 6,
             'ridge': 'y', 'ridge_at': 0.5}]


def _build(style):
    return viewer3d.build_model(_items(), include_roof=True, roof_style=style, foundation='crawl',
                                stories=1)


def _roof(faces):
    return [f for f in faces if f.get('m') == 'roof']


def _is_flat(f):
    zs = [p[2] for p in f['v']]
    return max(zs) - min(zs) < 0.5


def test_shed_is_one_sloping_plane_per_piece():
    faces = _build('shed')
    roof = _roof(faces)
    assert len(roof) == 2 and not any(_is_flat(f) for f in roof)
    assert not [f for f in faces if f.get('m') == 'ridge']
    # Hillside walk (Dec 16): the high wall and side triangles are closed in (plumb walls)
    for f in faces:
        if f.get('m') == 'gable':
            xs = {round(p[0], 3) for p in f['v']}
            ys = {round(p[1], 3) for p in f['v']}
            assert len(xs) == 1 or len(ys) == 1


def test_flat_roof_is_level_on_every_piece():
    roof = _roof(_build('flat'))
    assert len(roof) == 2 and all(_is_flat(f) for f in roof)
    assert all(abs(f['v'][0][2] - PLATE) < 12 for f in roof)


def test_gambrel_has_a_steep_and_a_shallow_slope_each_side():
    faces = _build('gambrel')
    roof = _roof(faces)
    main_roof = [f for f in roof if f.get('part') != 'eave_skirt']
    assert len(main_roof) == 8                             # 4 main planes per piece
    assert len(roof) == 12                                 # + 2 flared eave skirts per piece
    slopes = set()
    for f in roof:
        (x0, y0, z0), (x1, y1, z1) = f['v'][0], f['v'][2]
        run = max(abs(x1 - x0), abs(y1 - y0))
        slopes.add(round(abs(z1 - z0) / run, 2))
    assert len(slopes) >= 2                                # break in the slope
    assert [f for f in faces if f.get('m') == 'gable']     # gambrel end walls


def test_mansard_has_four_steep_sides_and_a_flat_top_per_piece():
    roof = _roof(_build('mansard'))
    flats = [f for f in roof if _is_flat(f)]
    assert len(flats) == 2
    assert len(roof) - len(flats) == 8                     # 4 sloping sides per piece
    assert all(max(p[2] for p in f['v']) > PLATE + 30 for f in flats)


@pytest.mark.parametrize('style', ['shed', 'flat', 'gambrel', 'mansard'])
def test_each_style_differs_from_gable_and_hip(style):
    key = lambda fs: sorted((f['m'], round(min(p[2] for p in f['v'])), round(max(p[2] for p in f['v'])))
                            for f in fs if f.get('m') in ('roof', 'ridge', 'gable'))
    got = key(_build(style))
    assert got != key(_build('gable')) and got != key(_build('hip'))


def test_gable_and_hip_picks_are_unchanged_on_drawn_roofs():
    a = _build('gable')
    b = _build('hip')
    assert len(_roof(a)) == len(_roof(b)) >= 4             # still the drawn gable pieces
