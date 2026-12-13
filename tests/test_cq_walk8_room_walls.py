"""cq-walk8 (owner pt942u walk item 3/4/5): room-tool walls in 3D.

A wall-tool wall added to a room-tool plan must not wipe out the room walls,
shared room edges are one wall, and openings on room edges still bind.
"""
import viewer3d as v3


def _rooms():
    return [
        {'type': 'room', 'id': 'r1', 'x': 0, 'y': 0, 'w': 240, 'h': 144, 'label': 'Living'},
        {'type': 'room', 'id': 'r2', 'x': 240, 'y': 0, 'w': 144, 'h': 144, 'label': 'Bed'},
        {'type': 'room', 'id': 'r3', 'x': 0, 'y': 144, 'w': 384, 'h': 120, 'label': 'Kitchen'},
    ]


def _walls(items):
    return v3._build_walls([], items, 96.0, 192, 132)


def test_room_only_shared_edges_merge():
    walls = _walls(_rooms())
    # One wall per shared edge: total = perimeter + one x=240 run + one y=144 run.
    total = sum(w['seg'][0] for w in walls)
    assert abs(total - (2 * (384 + 264) + 144 + 384)) < 1.0
    inner = sum(w['seg'][0] for w in walls if not w['ext'])
    assert abs(inner - (144 + 384)) < 1.0
    # No two collinear walls overlap (no double wall).
    for i, a in enumerate(walls):
        for b in walls[i + 1:]:
            if a['x1'] == a['x2'] == b['x1'] == b['x2']:
                lo = max(min(a['y1'], a['y2']), min(b['y1'], b['y2']))
                hi = min(max(a['y1'], a['y2']), max(b['y1'], b['y2']))
                assert hi - lo < 1.0
            if a['y1'] == a['y2'] == b['y1'] == b['y2']:
                lo = max(min(a['x1'], a['x2']), min(b['x1'], b['x2']))
                hi = min(max(a['x1'], a['x2']), max(b['x1'], b['x2']))
                assert hi - lo < 1.0


def test_single_room_edges_unchanged():
    walls = _walls([{'type': 'room', 'id': 'r', 'x': 0, 'y': 0, 'w': 120, 'h': 96}])
    assert [(w['x1'], w['y1'], w['x2'], w['y2']) for w in walls] == [
        (0, 0, 120, 0), (120, 0, 120, 96), (120, 96, 0, 96), (0, 96, 0, 0)]
    assert all(w['ext'] for w in walls)


def test_wall_tool_wall_keeps_room_walls():
    items = _rooms() + [{'type': 'wall', 'id': 'w1', 'x1': 384, 'y1': 0, 'x2': 384,
                         'y2': 264, 'wall_type': 'exterior'}]
    walls = _walls(items)
    drawn = [w for w in walls if w['t'] != 3.5]
    implied = [w for w in walls if w['t'] == 3.5]
    assert len(drawn) == 1
    # The drawn east wall replaces the east room edge; the rest stay.
    assert not any(abs(w['x1'] - 384) < 1 and abs(w['x2'] - 384) < 1 for w in implied)
    assert abs(sum(w['seg'][0] for w in implied) - (384 + 264 + 384 + 144 + 384)) < 1.0


def test_openings_on_room_edges_bind_with_wall_tool_wall():
    items = _rooms() + [
        {'type': 'wall', 'id': 'w1', 'x1': 384, 'y1': 0, 'x2': 384, 'y2': 264,
         'wall_type': 'exterior'},
        {'type': 'window', 'id': 'n1', 'x1': 60, 'y1': 0, 'x2': 96, 'y2': 0, 'height': 48},
        {'type': 'door', 'id': 'd1', 'x': 100, 'y': 264, 'width': 36, 'rotation': 0},
    ]
    walls = _walls(items)
    kinds = sorted(op['kind'] for w in walls for op in w['ops'])
    assert kinds == ['door', 'window']


def test_walled_plan_rooms_add_nothing():
    # Rooms drawn inside wall-tool walls: the walls are the walls.
    items = [
        {'type': 'room', 'id': 'r', 'x': 3, 'y': 3, 'w': 234, 'h': 138, 'label': 'Shed'},
        {'type': 'wall', 'id': 'a', 'x1': 0, 'y1': 0, 'x2': 240, 'y2': 0, 'wall_type': 'exterior'},
        {'type': 'wall', 'id': 'b', 'x1': 240, 'y1': 0, 'x2': 240, 'y2': 144, 'wall_type': 'exterior'},
        {'type': 'wall', 'id': 'c', 'x1': 240, 'y1': 144, 'x2': 0, 'y2': 144, 'wall_type': 'exterior'},
        {'type': 'wall', 'id': 'd', 'x1': 0, 'y1': 144, 'x2': 0, 'y2': 0, 'wall_type': 'exterior'},
    ]
    assert len(_walls(items)) == 4


def test_open_porch_room_gets_no_walls_once_walls_drawn():
    items = _rooms() + [
        {'type': 'wall', 'id': 'w1', 'x1': 384, 'y1': 0, 'x2': 384, 'y2': 264,
         'wall_type': 'exterior'},
        {'type': 'room', 'id': 'p', 'x': 0, 'y': 264, 'w': 384, 'h': 96, 'label': 'Front Porch'},
    ]
    walls = _walls(items)
    assert not any(min(w['y1'], w['y2']) > 265 for w in walls)


def test_build_model_room_plan_plus_wall_has_room_walls():
    items = _rooms() + [{'type': 'wall', 'id': 'w1', 'x1': 384, 'y1': 0, 'x2': 384,
                         'y2': 264, 'wall_type': 'exterior'}]
    faces = v3.build_model(items, include_roof=False)
    xs = [p[0] for f in faces if f['m'] in ('wall_ext', 'wall_int') for p in f['v']]
    ys = [p[1] for f in faces if f['m'] in ('wall_ext', 'wall_int') for p in f['v']]
    assert min(xs) < 5 and max(xs) > 380 and min(ys) < 5 and max(ys) > 260
