"""CQ-21 Batch 4b: stick hip roofs in 3D carry the takeoff's members
(commons, king commons, hips, jacks), per roof mass."""
import os
import sys
from dataclasses import replace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import viewer3d
from viewer3d import framing_layout as fl
from estimator import EstimatorSettings, MaterialEstimator


def _room(x, y, w, h, label='Living', **kw):
    return dict(type='room', label=label, x=float(x), y=float(y), w=float(w), h=float(h), **kw)


def _settings(**kw):
    base = dict(building_type='building', waste_pct=0, roof_framing='stick',
                stick_roof_style='hip', include_roof=True)
    base.update(kw)
    return EstimatorSettings(**base)


def _roof_takeoff(items, s):
    r = MaterialEstimator().run([dict(i) for i in items], s)
    out = {}
    for l in r.lines:
        d = l.description.lower()
        if 'roof' not in l.category.lower() or 'rafter ×' not in d:
            continue
        if any(k in d for k in ('fly', 'barge', 'valley')):
            continue
        k = 'jack_rafter' if 'jack' in d else 'hip_rafter' if 'hip' in d else 'rafter'
        out[k] = out.get(k, 0) + int(round(float(l.qty)))
    return out


def _build(items, s):
    faces = viewer3d.build_model(items, est_settings=s, floor_system=s.floor_system,
                                 roof_framing=s.roof_framing, include_roof=True,
                                 roof_style='hip', foundation='slab')
    c = viewer3d.last_framing_counts()
    return faces, {k: c.get(k, 0) for k in ('rafter', 'hip_rafter', 'jack_rafter')}


CASES = {
    'long': [_room(0, 0, 336, 480)],
    'narrow': [_room(0, 0, 240, 360)],
    'square': [_room(0, 0, 360, 360)],
    'wide': [_room(0, 0, 480, 300)],
}


@pytest.mark.parametrize('name', sorted(CASES))
@pytest.mark.parametrize('sp', [16, 24])
def test_hip_members_match_takeoff(name, sp):
    items = CASES[name]
    s = _settings(rafter_spacing=sp)
    tk = _roof_takeoff(items, s)
    _faces, d3 = _build(items, s)
    assert tk.get('hip_rafter') == 4, tk
    assert d3 == {k: tk.get(k, 0) for k in d3}, (d3, tk)


def test_hip_layout_is_the_takeoff_rule():
    s = _settings(rafter_spacing=16)
    lay = fl.hip_layout((0, 0, 336, 480), 14.0, s)
    assert lay['W'] == 336 and lay['L'] == 480 and lay['ridge'] == 144
    assert len(lay['commons']) == 144 // 16 + 1 and lay['kings'] == 2 and lay['hips'] == 4
    assert lay['jacks'] == [16.0 * i for i in range(1, 11)]          # 10 * 16 < 168
    sq = fl.hip_layout((0, 0, 360, 360), 15.0, s)
    assert sq['ridge'] == 0 and sq['commons'] == [] and sq['kings'] == 4


def test_hip_frame_tops_sit_on_the_roof_plane():
    """Every member's top centre is PLANE_TOP over the hip sheathing, like the
    plane frame, and the members stay inside the eave line."""
    s = _settings(rafter_spacing=16)
    plate, eave, pitch = 96.0, 12.0, 6.0
    shell = viewer3d._hip_roof_faces([(0.0, 0.0, 240.0, 360.0, pitch)], plate, eave, 1)
    faces = []
    groups = [{'box': (0.0, 0.0, 240.0, 360.0), 'run_ft': 10.0, 'hip': True, 'pitch': pitch}]
    viewer3d._build_hip_stick_frame(faces, groups, plate, pitch, eave)
    planes = []
    import numpy as np
    for f in shell:
        v = np.array(f['v'][:3], float)
        n = np.cross(v[1] - v[0], v[2] - v[0])
        if abs(n[2]) > 1e-6:
            planes.append((v[0], n))

    def shell_z(x, y):
        # Hip roof = the lowest of its planes over a point.
        return min(o[2] - (n[0] * (x - o[0]) + n[1] * (y - o[1])) / n[2] for o, n in planes)

    tops = [f for f in faces if f.get('m') == 'roof_frame'][0::6]   # top face first
    # B4b: hip boards and the ridge board are drawn once, by the plane frame.
    assert len(tops) == 2 * 9 + 2 + 8 * 7              # commons (B3 stations ceil(L/s)+1: 9 a side), kings, jacks
    for f in tops:
        c = [sum(p[i] for p in f['v']) / len(f['v']) for i in range(3)]
        assert -eave - 1 <= c[0] <= 240 + eave + 1 and -eave - 1 <= c[1] <= 360 + eave + 1
        assert abs(c[2] - (shell_z(c[0], c[1]) + viewer3d.PLANE_TOP)) < 0.75, c


def test_two_mass_hip_frames_each_mass():
    items = [_room(0, 0, 336, 480), _room(336, 0, 288, 288, label='Garage')]
    s = _settings(rafter_spacing=16)
    groups = fl.roof_groups(items, s)
    tk = _roof_takeoff(items, s)
    _faces, d3 = _build(items, s)
    assert len(groups) == 2 and tk.get('hip_rafter') == 8, (groups, tk)
    assert d3 == {k: tk.get(k, 0) for k in d3}, (d3, tk)


def test_no_rooms_gives_no_groups():
    assert fl.roof_groups([], _settings()) == []


def test_preset_swatch_stylesheet_parses():
    src = open(viewer3d.__file__, encoding='utf-8').read()
    assert "padding:4px 10px;}}'" not in src
