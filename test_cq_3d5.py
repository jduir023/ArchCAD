"""cq-3d5: 3D truss tails, hurricane ties, and truss bracing.

CPU / offscreen only. No GPU, launch-probe, picks, or soak.
"""
from __future__ import annotations

from viewer3d import build_model
from viewer3d_quick import SHELL_PARTS
from viewer3d_quick import QuickViewer3DWidget
import viewer3d_roof_hw as hw


ROOM = [{'type': 'room', 'x': 0, 'y': 0, 'w': 288, 'h': 360, 'label': 'Main'}]


def _faces(eave_in=24.0, pitch=6, structure='stick', pole=None, roof_framing=None):
    return build_model(
        ROOM, wall_height_in=96.0, roof_pitch=pitch, include_roof=True,
        roof_style='gable', ground=False, eave_in=eave_in, foundation='slab',
        stories=1, structure=structure, pole=pole, roof_framing=roof_framing)


def _xs(faces, material='roof_frame'):
    xs = []
    for f in faces:
        if f.get('m') != material:
            continue
        if f.get('part') in ('tie', 'brace'):
            continue
        for v in f.get('v') or []:
            xs.append(v[0])
    return xs


def test_truss_tails_extend_by_roof_overhang():
    eave = 24.0
    faces = _faces(eave_in=eave, pitch=6)
    xs = _xs(faces)
    assert xs, 'expected roof_frame sticks'
    assert min(xs) <= 0.0 - eave + 1.0
    assert max(xs) >= 288.0 + eave - 1.0
    # Bottom chords still sit on the plate (wall to wall), so some
    # roof_frame verts remain at the walls.
    assert min(xs) < -eave + 2.0


def test_truss_tails_stop_at_the_wall_when_overhang_is_zero():
    faces = _faces(eave_in=0.0, pitch=6)
    xs = _xs(faces)
    assert xs
    assert min(xs) >= -1.0
    assert max(xs) <= 288.0 + 1.0


def test_pole_barn_truss_tails_use_the_same_overhang():
    eave = 18.0
    faces = _faces(eave_in=eave, structure='pole',
                   pole={'col_in': 96, 'girt_in': 36, 'truss_in': 48, 'face': 5.5})
    xs = _xs(faces)
    assert xs
    assert min(xs) <= 0.0 - eave + 1.0
    assert max(xs) >= 288.0 + eave - 1.0


def test_two_hurricane_ties_per_truss_and_bracing_present():
    # Truss bracing is drawn for trusses; stick-built roofs (the missing
    # roof_framing default) have ties only (cp-3d-roof).
    faces = _faces(eave_in=16.0, roof_framing='truss')
    ties = [f for f in faces if f.get('part') == 'tie']
    braces = [f for f in faces if f.get('part') == 'brace']
    assert ties, 'expected hurricane ties'
    assert braces, 'expected laterals, diagonals, or a gable brace'
    # 2 bearings per truss; 24 ft span along Y at ~24 in, so many trusses.
    # Count distinct plan points of tie faces, not faces (each tie is a box).
    pts = set()
    for f in ties:
        xs = [v[0] for v in f['v']]
        ys = [v[1] for v in f['v']]
        pts.add((round(sum(xs) / len(xs), 0), round(sum(ys) / len(ys), 0)))
    assert len(pts) >= 4 and len(pts) % 2 == 0


def test_adapter_uses_provider_schema_as_drawn():
    def provider(**_kw):
        return {
            'overhang_in': 12.0,
            'ties': [{'x': 0.0, 'y': 10.0, 'z': 96.0},
                     {'x': 288.0, 'y': 10.0, 'z': 96.0}],
            'laterals': [{'x1': 120.0, 'y1': 0.0, 'x2': 120.0, 'y2': 360.0, 'z': 99.5}],
            'diagonals': [{'x1': 0.0, 'y1': 0.0, 'z1': 99.5,
                           'x2': 120.0, 'y2': 360.0, 'z2': 99.5}],
            'gable_brace': {'x1': 144.0, 'y1': 0.0, 'z1': 168.0,
                            'x2': 144.0, 'y2': 24.0, 'z2': 99.5},
        }

    prev = hw.get_roof_hardware_provider()
    hw.set_roof_hardware_provider(provider)
    try:
        faces = _faces(eave_in=16.0)
        ties = [f for f in faces if f.get('part') == 'tie']
        braces = [f for f in faces if f.get('part') == 'brace']
        assert ties and braces
        # Only the two provided bearings are drawn.
        ys = []
        for f in ties:
            ys.extend(v[1] for v in f['v'])
        mid_y = sum(ys) / len(ys)
        assert abs(mid_y - 10.0) < 3.0
    finally:
        hw.set_roof_hardware_provider(prev)


def test_fallback_schema_has_two_ties_per_station_and_ten_ft_laterals():
    bb = (0.0, 0.0, 288.0, 360.0)
    stations = [0.0, 120.0, 240.0, 360.0]
    spec = hw.fallback_roof_hardware(bb, 96.0, 6, 16.0, stations, along_y=True)
    assert spec['overhang_in'] == 16.0
    assert len(spec['ties']) == 8
    assert all('x' in t and 'y' in t and 'z' in t for t in spec['ties'])
    xs = sorted(run['x1'] for run in spec['laterals'])
    assert xs == [120.0, 240.0]
    assert spec['diagonals'] and spec['gable_braces']
    # About 10 ft o.c.
    assert xs[1] - xs[0] == 120.0


def test_ties_and_bracing_stream_after_walls_and_roof():
    """Ties and braces are not shell parts and do not count as wall or roof."""
    assert 'tie' not in SHELL_PARTS and 'brace' not in SHELL_PARTS
    assert not QuickViewer3DWidget._part_is_wall('tie')
    assert not QuickViewer3DWidget._part_is_wall('brace')
    assert not QuickViewer3DWidget._part_is_roof('tie')
    assert not QuickViewer3DWidget._part_is_roof('brace')
    faces = _faces(eave_in=16.0)
    for f in faces:
        if f.get('part') in ('tie', 'brace'):
            part = f['part']
            assert part not in SHELL_PARTS
            assert not part.startswith('wall') and not part.startswith('roof')


def test_normalize_accepts_singular_gable_brace():
    out = hw.normalize_roof_hardware({
        'overhang_in': 12,
        'ties': [(0, 0, 96)],
        'gable_brace': {'x1': 1, 'y1': 2, 'z1': 3, 'x2': 4, 'y2': 5, 'z2': 6},
    })
    assert out['overhang_in'] == 12.0
    assert out['ties'] == [{'x': 0.0, 'y': 0.0, 'z': 96.0}]
    assert len(out['gable_braces']) == 1
    assert out['gable_braces'][0]['z2'] == 6.0
