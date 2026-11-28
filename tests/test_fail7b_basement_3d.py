"""FAIL 7b: Basement story renders below grade in 3D; old files unchanged."""
from tests._offscreen import app


def _room(x, y, w, h, story=1, **extra):
    d = {'type': 'room', 'x': x, 'y': y, 'w': w, 'h': h, 'id': f'r{story}'}
    if story != 1:
        d['_story'] = story
    d.update(extra)
    return d


def _wall(x1, y1, x2, y2, story=1, **extra):
    d = {
        'type': 'wall', 'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
        'wall_type': 'exterior_6', 'id': f'w{story}-{x1}-{y1}',
    }
    if story != 1:
        d['_story'] = story
    d.update(extra)
    return d


def _box(x, y, w, h, story=1, **extra):
    walls = [
        _wall(x, y, x + w, y, story, **extra),
        _wall(x + w, y, x + w, y + h, story, **extra),
        _wall(x + w, y + h, x, y + h, story, **extra),
        _wall(x, y + h, x, y, story, **extra),
    ]
    return [_room(x, y, w, h, story, **extra)] + walls


def _sig(faces, skip=()):
    rows = []
    for f in faces:
        m = f.get('m')
        if m in skip:
            continue
        zs = [v[2] for v in f.get('v', ())]
        if not zs:
            continue
        verts = tuple((round(v[0], 2), round(v[1], 2), round(v[2], 2))
                      for v in f.get('v', ()))
        rows.append((m, int(f.get('lift', 1) or 0), verts))
    return sorted(rows)


def _z_range(faces, materials, lift=None):
    zs = []
    for f in faces:
        if f.get('m') not in materials:
            continue
        if lift is not None and int(f.get('lift', 1) or 0) != lift:
            continue
        zs.extend(v[2] for v in f.get('v', ()))
    return (min(zs), max(zs)) if zs else None


def test_fail7b_basement_renders_below_grade():
    app()
    from viewer3d import (
        build_model, _item_z0, _item_height, _story_keeps, _prepare,
        DEFAULT_BASEMENT_H,
    )

    wall_h = 108.0  # 9 ft first floor, so basement must not inherit this
    first = _box(0, 0, 240, 180, 1)

    # Old files with no _story, and explicit 1st floor, must match.
    bare = [{k: v for k, v in d.items() if k != '_story'} for d in first]
    faces_bare = build_model(bare, wall_height_in=wall_h, foundation='slab',
                             stories=1, include_roof=True)
    faces_first = build_model(first, wall_height_in=wall_h, foundation='slab',
                              stories=1, include_roof=True)
    assert _sig(faces_bare) == _sig(faces_first)
    wr = _z_range(faces_first, {'wall_ext', 'wall_int', 'siding'}, lift=1)
    assert wr is not None
    assert abs(wr[0]) < 1.0, wr
    assert abs(wr[1] - wall_h) < 2.0, wr
    # No first-floor shell below the usual slab.
    for f in faces_first:
        if f.get('m') in ('wall_ext', 'wall_int', 'siding', 'floor', 'ceiling'):
            if min(v[2] for v in f['v']) < -1.0:
                raise AssertionError(f'old file grew a below-grade {f.get("m")}')

    # Helpers: default 8 ft basement, item height wins, 0 elev is ignored.
    b = {'type': 'wall', '_story': 0}
    assert abs(_item_z0(b, wall_h) + DEFAULT_BASEMENT_H) < 1e-6
    assert abs(_item_height(b, wall_h) - DEFAULT_BASEMENT_H) < 1e-6
    tall = {'type': 'wall', '_story': 0, 'height_in': 120}
    assert abs(_item_z0(tall, wall_h) + 120) < 1e-6
    assert abs(_item_height(tall, wall_h) - 120) < 1e-6
    assert abs(_item_z0({'type': 'wall', '_story': 0, 'elev_in': 0}, wall_h)
               + DEFAULT_BASEMENT_H) < 1e-6
    assert abs(_item_z0({'type': 'wall', '_story': 1}, wall_h)) < 1e-6

    prepared, _n = _prepare([{'type': 'room', 'x': 0, 'y': 0, 'w': 10, 'h': 10,
                              '_story': 0}], 1)
    assert prepared[0]['_story'] == 0

    # Combined model: basement below grade, first floor unchanged.
    basement = _box(0, 0, 240, 180, 0)
    faces = build_model(first + basement, wall_height_in=wall_h,
                        foundation='slab', stories=1, include_roof=True)
    b_walls = _z_range(faces, {'wall_ext', 'wall_int', 'siding'}, lift=0)
    assert b_walls is not None, 'no basement walls in the 3D model'
    assert abs(b_walls[0] + DEFAULT_BASEMENT_H) < 2.0, b_walls
    assert abs(b_walls[1]) < 2.0, b_walls  # up to first-floor deck
    f_walls = _z_range(faces, {'wall_ext', 'wall_int', 'siding'}, lift=1)
    assert f_walls is not None
    assert abs(f_walls[0]) < 1.0, f_walls
    assert abs(f_walls[1] - wall_h) < 2.0, f_walls
    b_floor = _z_range(faces, {'floor'}, lift=0)
    assert b_floor is not None
    assert abs(b_floor[0] + DEFAULT_BASEMENT_H) < 2.0, b_floor
    b_ceil = _z_range(faces, {'ceiling'}, lift=0)
    assert b_ceil is not None
    assert abs(b_ceil[1]) < 2.0, b_ceil  # under the first-floor deck

    # Custom basement wall height
    tall_faces = build_model(
        first + _box(0, 0, 240, 180, 0, height_in=120),
        wall_height_in=wall_h, foundation='slab', stories=1, include_roof=False)
    tw = _z_range(tall_faces, {'wall_ext', 'wall_int', 'siding'}, lift=0)
    assert tw is not None and abs(tw[0] + 120) < 2.0 and abs(tw[1]) < 2.0, tw

    # Existing isolate behaviour, plus basement isolate.
    assert _story_keeps('ground', 1, 1, 2)
    assert _story_keeps('wall_ext', 1, 1, 2)
    assert not _story_keeps('wall_ext', 2, 1, 2)
    assert not _story_keeps('roof', 1, 1, 2)
    assert _story_keeps('roof', 1, 2, 2)
    assert _story_keeps('joist', 2, 0, 2)
    assert _story_keeps('wall_ext', 0, 0, 2)
    assert _story_keeps('wall_ext', 0, -1, 2)
    assert not _story_keeps('wall_ext', 1, -1, 2)
    assert not _story_keeps('roof', 1, -1, 2)

    # Elevations/stages still build: roof on/off, a couple of styles, foundations.
    for style, fdn, roof in (
            ('gable', 'slab', True),
            ('hip', 'crawl', True),
            ('shed', 'piers', False),
    ):
        out = build_model(first + basement, wall_height_in=wall_h,
                          roof_style=style, foundation=fdn,
                          include_roof=roof, stories=1)
        assert out, (style, fdn, roof)
        bw = _z_range(out, {'wall_ext', 'wall_int', 'siding'}, lift=0)
        assert bw is not None and bw[0] < -80, (style, fdn, bw)

    print('test_fail7b_basement_renders_below_grade: PASS')


if __name__ == '__main__':
    test_fail7b_basement_renders_below_grade()
