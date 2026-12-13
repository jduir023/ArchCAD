"""cp-3d-roof (Code Prince): eave overhang, fly rafters and lookouts in the
3D Framing view, drawn from roof_hardware_points' optional keys
(docs/roof-geometry-schema.md).

CPU / offscreen only. No GPU, no window, no picks.
Run from the repo root:  python -m pytest tests/test_cp_3d_roof_hw.py -q
"""
from __future__ import annotations

import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import roof_hardware_data as rhd
import viewer3d_roof_hw as hw
from viewer3d import build_model
from viewer3d_quick import SHELL_PARTS, QuickViewer3DWidget

REQUIRED = ('overhang_in', 'ties', 'laterals', 'diagonals', 'gable_braces')
NEW_PARTS = ('eave', 'barge', 'lookout')
FACES_PER_BOARD = 6
PLATE = 96.0
PITCH = 6
EAVE = 18.0
POLE = {'col_in': 96, 'girt_in': 36, 'truss_in': 48, 'face': 5.5}

# Face digests from the merge base 41114d8 (cq-3d5 2c1f226 + qb-roof
# 9d83782), before this change. A spec without the optional keys must
# draw exactly these faces.
# B3 merge (e77f5c1): only the 'foundation' / 'pole' / 'footing' faces changed against the
# pre-merge integ pins (b3: slab pad at grade, pole footings not drawn below grade, -108 pole
# barn faces); fascia, soffit and roof_frame faces are byte-identical to the pre-merge pins.
BASE_DIGESTS = {
    # cq-fix-integ pin: two passed rows meet here. CQ-21 B4 (b9d4d18) moves only roof_frame
    # (truss chords/stations like the takeoff); QB-A01 (27e7779) moves only non-roof faces
    # (rake soffit + eave-end returns, +8). Checked: integ roof_frame == B4 roof_frame and
    # integ non-roof == B5 non-roof, byte for byte, on all three gables. e0 has no eave so
    # QB-A01 adds nothing there and it equals the B4 pin. Was B4 (2582,'f9e02333')/(2052,
    # '3b6b76ba')/(2318,'47ad94cf'); B5 (2590,'baf69bb4')/(2060,'13b5dcf5')/(2318,'6086b9e0').
    'gable_30x40_e18': (2590, 'b13c11dd96a1f58946bd4856ad6a5510d5d9f0ee01a39ed0a623885e7c03ccd1'),
    'gable_24x30_e24': (2060, '703e448b9e7c9de1f4e20a21dee503a6bb14278cf4a46e99ebd1f2a99a7e0deb'),
    'gable_30x40_e0': (2318, '8eef30479409fb6225d7bbf019a9753c044ca562e73805d23769b0de79e688b7'),
    'hip_30x40_e18': (1392, 'c686113c11cc7bb9e55e73ef8f5764be7286428a59dd0c06271a52b6e347d9c3'),
    'pole_30x40_e18': (1809, '4d47735b30daa77adedceec2845261db0086c5161d591c11c0ccefbf4c7d8a52'),  # t929u pole corner trim 6 in reveal (was 'b2dbddea'); # QB-A01 rake soffit + eave-end returns (+8); was (1909, '51bd10a4'), + rat guard (CQ t792u)
}
# Everything except roof_frame on the truss gables: identical to the pre-B4 base plus
# QB-A01's rake soffit + eave-end returns (cq-fix-integ pin: equals cq-fix-b5 27e7779's
# non-roof faces exactly; was e18 (1406,'85b7b398'), e24 (1146,'73563b41')). e0 unchanged.
BASE_NONROOF = {
    'gable_30x40_e18': (1414, 'cec584b3bc5c280968d3b02b53488d4c2d563947b614cf84dd3d54900153ef5f'),
    'gable_24x30_e24': (1154, '653ca6fe9bf8b20568cd404945d0131a95bee7a079e39cf7623165795fac7756'),
    'gable_30x40_e0': (1394, 'eaeb865c566275061437c7e0cab872fa4c7987eb51e680a4136b1c004b5bee43'),
}
# CQ rend-frame (df4269c): hip roofs now draw their rafters (viewer3d._build_plane_frame).
# Everything that is not roof_frame stays byte-identical to the base above; the full hip
# model including the rafters is pinned here.
HIP_FRAMED_DIGEST = (1992, '9063d135acbabe56affeb7f09f23782d728dffbe4ff55eaa601f4465b2715561')  # B3 16:06 clip at grade; -24 edge faces


def _base_view(name, faces):
    """The faces the base digest covers: the hip rafters (new in CQ rend-frame) are left out
    and pinned separately in HIP_FRAMED_DIGEST."""
    if name.startswith('hip'):
        assert (len(faces), _digest(faces)) == HIP_FRAMED_DIGEST
        return [f for f in faces if f.get('m') != 'roof_frame']
    return faces
CASES = {
    'gable_30x40_e18': dict(w=360, h=480, eave=18.0),
    'gable_24x30_e24': dict(w=288, h=360, eave=24.0),
    'gable_30x40_e0': dict(w=360, h=480, eave=0.0),
    'hip_30x40_e18': dict(w=360, h=480, eave=18.0, style='hip'),
    'pole_30x40_e18': dict(w=360, h=480, eave=18.0, structure='pole', pole=POLE),
}


def _r(o):
    if isinstance(o, float):
        return round(o, 4)
    if isinstance(o, (list, tuple)):
        return [_r(x) for x in o]
    if isinstance(o, dict):
        return {k: _r(v) for k, v in sorted(o.items())}
    return o


# Hook metadata (CP r12 frame_tag/axis/origin/pid) is not geometry.
_HOOK_KEYS = frozenset({'frame_tag', 'frame_key', 'axis', 'origin', 'pid'})


def _digest(faces):
    slim = [{k: v for k, v in f.items() if k not in _HOOK_KEYS} for f in faces]
    blob = json.dumps(_r(slim), sort_keys=True, default=str).encode()
    return hashlib.sha256(blob).hexdigest()


def _faces(w=360, h=480, eave=EAVE, structure='stick', style='gable', pole=None,
           roof_framing='truss'):
    """Truss roof unless a test asks for stick (or None = missing)."""
    room = [{'type': 'room', 'x': 0, 'y': 0, 'w': w, 'h': h, 'label': 'Main'}]
    return build_model(
        room, wall_height_in=PLATE, roof_pitch=PITCH, include_roof=True,
        roof_style=style, ground=False, eave_in=eave, foundation='slab',
        stories=1, structure=structure, pole=pole, roof_framing=roof_framing)


def _required_only(**kw):
    raw = rhd.roof_hardware_points(**kw)
    return {k: raw[k] for k in REQUIRED}


class _Provider:
    """Swap the viewer's provider for one test and record raw output."""

    def __init__(self, fn):
        self.fn = fn
        self.raw = []

    def __call__(self, **kw):
        out = self.fn(**kw)
        self.raw.append(out)
        return out

    def __enter__(self):
        self.prev = hw._PROVIDER
        hw.set_roof_hardware_provider(self)
        return self

    def __exit__(self, *exc):
        hw.set_roof_hardware_provider(self.prev)
        return False


def _boards(faces, part):
    n = sum(1 for f in faces if f.get('part') == part)
    assert n % FACES_PER_BOARD == 0, (part, n)
    return n // FACES_PER_BOARD


def _end_chord_top(faces, y=0.0):
    """Highest unparted roof_frame vertex on the gable-end truss line."""
    zs = []
    for f in faces:
        if f.get('m') != 'roof_frame' or f.get('part'):
            continue
        vs = f.get('v') or []
        if vs and all(abs(v[1] - y) <= 0.76 for v in vs):
            zs.extend(v[2] for v in vs)
    return max(zs)


# ---------------------------------------------------------------- isolation

def test_cache_location_is_not_the_owners_denncad_folder():
    """QStandardPaths CacheLocation must not be the owner's
    %LOCALAPPDATA%\\DennTech\\DennCad for any test run."""
    from PySide6.QtCore import QCoreApplication, QStandardPaths
    import d3d_shader_cache as dsc
    owner_local = dsc._real_user_localappdata() or os.environ.get(
        'DENNCAD_OWNER_LOCALAPPDATA', '')
    assert owner_local
    owner_dc = os.path.normcase(os.path.abspath(
        os.path.join(owner_local, 'DennTech', 'DennCad')))
    org, app = QCoreApplication.organizationName(), QCoreApplication.applicationName()
    QCoreApplication.setOrganizationName('DennTech')
    QCoreApplication.setApplicationName('DennCad')
    try:
        loc = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.CacheLocation)
    finally:
        QCoreApplication.setOrganizationName(org)
        QCoreApplication.setApplicationName(app)
    loc_n = os.path.normcase(os.path.abspath(loc))
    assert loc_n != owner_dc and not loc_n.startswith(owner_dc + os.sep), loc
    local_n = os.path.normcase(os.path.abspath(os.environ.get('LOCALAPPDATA', '')))
    assert local_n != owner_dc and not local_n.startswith(owner_dc + os.sep)


# ------------------------------------------------------------ 30x40 gable

def test_30x40_gable_raw_keys_counts():
    with _Provider(rhd.roof_hardware_points) as spy:
        _faces()
    assert len(spy.raw) == 1
    raw = spy.raw[0]
    assert len(raw['barge_lines']) == 4
    assert len(raw['lookouts']) == 40  # OWNER6 (GC P1-S7): 24 in along each rake, eave edge to ridge
    assert len(raw['subfascia_runs']) == 2
    # 40 ft at 24 in: 21 truss lines, a plumb-cut tail on each eave.
    assert len(raw['tail_ends']) == 2 * 21
    assert raw['gable_mode'] == 'dropped'
    assert raw['laterals'] and raw['diagonals'] and raw['gable_braces']
    assert rhd.gable_lookout_count(360.0) == 32   # legacy call (no eave/pitch)
    assert rhd.gable_lookout_count(360.0, EAVE, PITCH) == 40  # OWNER6 (GC P1-S7): 24 in along each rake, eave edge to ridge


def test_30x40_gable_draws_4_barges_32_lookouts_2_subfascia_4_returns():
    faces = _faces()
    assert _boards(faces, 'barge') == 4
    assert _boards(faces, 'lookout') == 40  # OWNER6 (GC P1-S7): 24 in along each rake, eave edge to ridge
    # Part 'eave' = 2 subfascia runs + 4 corner returns.
    assert _boards(faces, 'eave') == 2 + 4
    spec = hw.resolve_roof_hardware(
        (0.0, 0.0, 360.0, 480.0), PLATE, PITCH, EAVE,
        [i * 24.0 for i in range(21)], along_y=True, roof_framing='truss')
    m = hw.overhang_members(spec, PLATE, PITCH, (0.0, 0.0, 360.0, 480.0))
    assert (len(m['barge']), len(m['lookout']), len(m['subfascia']),
            len(m['return'])) == (4, 40, 2, 4)
    # Ties and bracing are still drawn (required schema).
    assert any(f.get('part') == 'tie' for f in faces)
    assert any(f.get('part') == 'brace' for f in faces)


def _members_30x40(**prov_kw):
    bb = (0.0, 0.0, 360.0, 480.0)
    stations = [i * 24.0 for i in range(21)]
    raw = rhd.roof_hardware_points(bb=bb, plate_z=PLATE, pitch=PITCH,
                                   eave_in=EAVE, stations=stations, **prov_kw)
    spec = hw.normalize_roof_hardware(raw, plate_z=PLATE, eave_in=EAVE)
    return spec, hw.overhang_members(spec, PLATE, PITCH, bb)


def test_barge_runs_at_pitch_from_eave_corner_to_ridge():
    _spec, m = _members_30x40()
    z_heel = PLATE + 3.5
    rise = 180.0 * PITCH / 12.0
    z_tail = z_heel - EAVE * PITCH / 12.0
    for b in m['barge']:
        (x0, y0, z0), (x1, y1, z1) = b['p0'], b['p1']
        assert (b['w'], b['d']) == (1.5, 5.5)
        # Eave corner at the overhang, ridge at mid-span.
        assert x0 in (-EAVE, 360.0 + EAVE)
        assert x1 == pytest.approx(180.0)
        # Outer face flush with the rake line, 18 in past the gable wall.
        assert y0 == pytest.approx(y1)
        assert min(abs(y0 - (-EAVE + 0.75)), abs(y0 - (480.0 + EAVE - 0.75))) < 1e-9
        # On the rafter-top plane: tail top at the eave, truss peak at ridge.
        assert z0 == pytest.approx(z_tail)
        assert z1 == pytest.approx(z_heel + rise)
        assert (z1 - z0) / abs(x1 - x0) == pytest.approx(PITCH / 12.0)


def test_subfascia_on_tail_ends_with_returns_at_corners():
    spec, m = _members_30x40()
    z_tail = PLATE + 3.5 - EAVE * PITCH / 12.0
    xs = sorted(b['p0'][0] for b in m['subfascia'])
    assert xs == [pytest.approx(-EAVE - 0.75), pytest.approx(360.0 + EAVE + 0.75)]
    for b in m['subfascia']:
        assert (b['w'], b['d']) == (1.5, 5.5)
        assert b['p0'][2] == pytest.approx(z_tail) and b['p1'][2] == pytest.approx(z_tail)
        ys = sorted((b['p0'][1], b['p1'][1]))
        # Corner to corner: out by the overhang at each gable end.
        assert ys == [pytest.approx(-EAVE), pytest.approx(480.0 + EAVE)]
    for t in spec['tail_ends']:
        assert t['x'] in (-EAVE, 360.0 + EAVE)
    assert len(m['return']) == 4
    for b in m['return']:
        (x0, y0, z0), (x1, y1, z1) = b['p0'], b['p1']
        assert z0 == pytest.approx(z1) == pytest.approx(z_tail)
        assert abs(x1 - x0) == pytest.approx(EAVE)
        assert x0 in (-EAVE, 360.0 + EAVE)


def test_tails_have_plumb_cut_end_faces():
    faces = _faces()
    plumb = [f for f in faces if f.get('m') == 'roof_frame' and not f.get('part')
             and all(abs(v[0] - (-EAVE)) < 1e-6 for v in f['v'])]
    # One vertical end face per truss tail on that eave.
    assert len(plumb) >= 21
    for f in plumb:
        zs = [v[2] for v in f['v']]
        assert max(zs) - min(zs) > 4.0


def test_lookouts_24_oc_flat_on_the_roof_plane():
    _spec, m = _members_30x40()
    z_heel = PLATE + 3.5
    xs = sorted({round(b['p0'][0], 6) for b in m['lookout']})
    # OWNER6: 10 per rake (ceil(221.4 / 24)), spread evenly from each end
    # wall line to the ridge (18 in plan, 20.1 in on the slope).
    assert xs == sorted([i * 18.0 for i in range(10)] + [360.0 - i * 18.0 for i in range(10)])
    for b in m['lookout']:
        (x0, y0, z0), (x1, y1, z1) = b['p0'], b['p1']
        assert (b['w'], b['d']) == (3.5, 1.5)
        assert x0 == x1 and z0 == z1
        expect = z_heel + min(x0, 360.0 - x0) * PITCH / 12.0
        assert z0 == pytest.approx(expect)
        # From the first inside truss to the inside face of the barge.
        assert y0 in (24.0, 456.0)
        assert y1 == pytest.approx(-EAVE + 1.5) or y1 == pytest.approx(480.0 + EAVE - 1.5)


def test_dropped_gable_truss_sits_under_the_lookouts():
    peak = PLATE + 3.5 + 180.0 * PITCH / 12.0
    with _Provider(_required_only):
        old = _faces()
    new = _faces()
    assert _end_chord_top(old) == pytest.approx(peak)
    assert _end_chord_top(new) == pytest.approx(peak - hw.LOOKOUT_D)
    assert _end_chord_top(new, y=480.0) == pytest.approx(peak - hw.LOOKOUT_D)
    # Interior trusses keep full height.
    assert _end_chord_top(new, y=240.0) == pytest.approx(peak)


def test_outlooker_mode_keeps_the_end_truss_full_height():
    peak = PLATE + 3.5 + 180.0 * PITCH / 12.0

    def outlooker(**kw):
        return rhd.roof_hardware_points(gable_mode='outlooker', **kw)

    with _Provider(outlooker):
        faces = _faces()
    assert _end_chord_top(faces) == pytest.approx(peak)
    assert _boards(faces, 'lookout') == 40  # OWNER6 (GC P1-S7): 24 in along each rake, eave edge to ridge


def test_new_parts_stream_after_the_shell():
    for part in NEW_PARTS:
        assert part not in SHELL_PARTS
        assert not QuickViewer3DWidget._part_is_wall(part)
        assert not QuickViewer3DWidget._part_is_roof(part)


def test_zero_overhang_draws_no_eave_members():
    faces = _faces(eave=0.0)
    assert not any(f.get('part') in NEW_PARTS for f in faces)
    n, dig = BASE_DIGESTS['gable_30x40_e0']
    assert (len(faces), _digest(faces)) == (n, dig)


# --------------------------------------------------------------------- hip

def test_hip_has_no_barges_or_lookouts():
    bb = (0.0, 0.0, 360.0, 480.0)
    stations = [i * 24.0 for i in range(21)]
    raw = rhd.roof_hardware_points(bb=bb, plate_z=PLATE, pitch=PITCH, eave_in=EAVE,
                                   stations=stations, truss_type='hip')
    assert raw['barge_lines'] == [] and raw['lookouts'] == []
    assert len(raw['subfascia_runs']) == 4
    spec = hw.resolve_roof_hardware(bb, PLATE, PITCH, EAVE, stations,
                                    along_y=True, roof_style='hip')
    assert spec['barge_lines'] == [] and spec['lookouts'] == []
    m = hw.overhang_members(spec, PLATE, PITCH, bb)
    assert (len(m['barge']), len(m['lookout']), len(m['return'])) == (0, 0, 0)
    assert len(m['subfascia']) == 4
    assert spec['gable_braces'] == []


def test_hip_clears_rakes_even_from_a_provider_without_hip_support():
    def strict(*, bb, plate_z, pitch, eave_in, stations, along_y, spacing_in):
        return rhd.roof_hardware_points(bb=bb, plate_z=plate_z, pitch=pitch,
                                        eave_in=eave_in, stations=stations,
                                        along_y=along_y, spacing_in=spacing_in)

    spec = hw.resolve_roof_hardware((0.0, 0.0, 360.0, 480.0), PLATE, PITCH, EAVE,
                                    [0.0, 240.0, 480.0], provider=strict,
                                    roof_style='hip')
    assert spec['barge_lines'] == [] and spec['lookouts'] == []


def test_hip_model_draws_no_barges_or_lookouts_and_is_unchanged():
    faces = _faces(style='hip')
    assert not any(f.get('part') in ('barge', 'lookout') for f in faces)
    n, dig = BASE_DIGESTS['hip_30x40_e18']
    faces = _base_view('hip_30x40_e18', faces)
    assert (len(faces), _digest(faces)) == (n, dig)


# ---------------------------------------------------------------- old file

def test_normalize_without_optional_keys_keeps_five_keys():
    raw = _required_only(bb=(0, 0, 360, 480), plate_z=PLATE, pitch=PITCH,
                         eave_in=EAVE, stations=[0.0, 240.0, 480.0])
    spec = hw.normalize_roof_hardware(raw, plate_z=PLATE, eave_in=EAVE)
    assert tuple(spec) == REQUIRED
    assert not hw.has_overhang_keys(spec)
    m = hw.overhang_members(spec, PLATE, PITCH, (0, 0, 360, 480))
    assert all(v == [] for v in m.values())
    fb = hw.fallback_roof_hardware((0, 0, 360, 480), PLATE, PITCH, EAVE,
                                   [0.0, 240.0, 480.0])
    assert tuple(hw.normalize_roof_hardware(fb, PLATE, EAVE)) == REQUIRED


@pytest.mark.parametrize('name', ['gable_30x40_e18', 'gable_24x30_e24',
                                  'gable_30x40_e0', 'hip_30x40_e18',
                                  'pole_30x40_e18'])
def test_old_file_keys_absent_renders_identical_to_base(name):
    with _Provider(_required_only):
        faces = _faces(**CASES[name])
    assert not any(f.get('part') in NEW_PARTS for f in faces)
    n, dig = BASE_DIGESTS[name]
    faces = _base_view(name, faces)
    assert (len(faces), _digest(faces)) == (n, dig)


def test_local_fallback_renders_identical_to_base():
    with _Provider(lambda **_kw: None):
        faces = _faces()
    n, dig = BASE_DIGESTS['gable_30x40_e18']
    assert (len(faces), _digest(faces)) == (n, dig)


def test_pole_barn_is_unchanged():
    faces = _faces(**CASES['pole_30x40_e18'])
    n, dig = BASE_DIGESTS['pole_30x40_e18']
    assert (len(faces), _digest(faces)) == (n, dig)


def test_new_model_only_adds_faces_after_the_base_frame():
    """With the keys present the base faces keep their order; the new
    boards are 42 x 6 faces and only the two end top chords move down."""
    with _Provider(_required_only):
        old = _faces()
    new = _faces()
    added = [f for f in new if f.get('part') in NEW_PARTS]
    assert len(added) == (4 + 40 + 2 + 4) * FACES_PER_BOARD  # OWNER6 (GC P1-S7): 24 in along each rake, eave edge to ridge
    kept = [f for f in new if f.get('part') not in NEW_PARTS]
    assert len(kept) == len(old)
    moved = sum(1 for a, b in zip(old, kept) if a != b)
    # Two end trusses x two top chords x 6 faces each.
    assert moved == 2 * 2 * FACES_PER_BOARD


# ------------------------------------------------------------ stick gable

def _brace_free(faces):
    return [f for f in faces if f.get('part') != 'brace']


def test_viewer_reads_roof_framing_like_the_estimator():
    import estimator as est
    values = [None, '', '  ', 'truss', 'Trusses', 'stick', 'Stick-built',
              'stick built', 'rafter', 'Rafters', 'stick-built (rafters)',
              'bogus', 0, 1]
    for v in values:
        assert hw.normalize_roof_framing(v) == est.normalize_roof_framing(v), v
    blobs = [{}, {'items': []}, {'estimator': {}},
             {'estimator': {'roof_framing': None}},
             {'estimator': {'roof_framing': 'truss'}},
             {'estimator': {'roof_framing': 'stick'}},
             {'roof_framing': 'truss'}, {'items': [], 'roof_framing': 'truss'},
             None, []]
    for b in blobs:
        assert hw.roof_framing_from_acad(b) == est.roof_framing_from_acad(b), b
    assert hw.ROOF_FRAMING_WHEN_MISSING == est.ROOF_FRAMING_WHEN_MISSING == 'stick'


def test_missing_roof_framing_is_stick():
    stick = _faces(roof_framing='stick')
    for missing in (None, {}, {'estimator': {}}, {'items': []}):
        assert _digest(_faces(roof_framing=missing)) == _digest(stick)
    truss = _faces(roof_framing={'estimator': {'roof_framing': 'trusses'}})
    assert _digest(truss) == _digest(_faces(roof_framing='truss'))
    assert _digest(truss) != _digest(stick)


def test_30x40_stick_gable_counts():
    with _Provider(rhd.roof_hardware_points) as spy:
        faces = _faces(roof_framing='stick')
    raw = spy.raw[0]
    assert raw['gable_mode'] is None
    assert len(raw['barge_lines']) == 4
    assert len(raw['lookouts']) == 40  # OWNER6 (GC P1-S7): 24 in along each rake, eave edge to ridge
    assert len(raw['subfascia_runs']) == 2
    # CQ-21 B4: rafters at the takeoff's rafter spacing (16 in): 40 ft -> 31 lines.
    assert len(raw['tail_ends']) == 2 * 31
    assert len(raw['ties']) == 2 * 31
    # Stick-built: no truss laterals, diagonals or gable braces (schema).
    assert raw['laterals'] == [] and raw['diagonals'] == [] and raw['gable_braces'] == []
    assert _boards(faces, 'barge') == 4
    assert _boards(faces, 'lookout') == 40  # OWNER6 (GC P1-S7): 24 in along each rake, eave edge to ridge
    assert _boards(faces, 'eave') == 2 + 4
    assert any(f.get('part') == 'tie' for f in faces)
    assert not any(f.get('part') == 'brace' for f in faces)


def test_stick_gable_end_rafter_is_dropped_under_the_lookouts():
    """Stick gable-end rafters drop one lookout depth so outriggers notch over them."""
    import viewer3d_roof_hw as _hw
    peak = PLATE + 3.5 + 180.0 * PITCH / 12.0
    faces = _faces(roof_framing='stick')
    assert _end_chord_top(faces) == pytest.approx(peak - _hw.LOOKOUT_D)
    assert _end_chord_top(faces, y=480.0) == pytest.approx(peak - _hw.LOOKOUT_D)
    assert _end_chord_top(faces, y=240.0) == pytest.approx(peak)


def test_stick_lookouts_sit_over_the_gable_end_wall_and_rafter():
    bb = (0.0, 0.0, 360.0, 480.0)
    stations = [i * 24.0 for i in range(21)]
    spec = hw.resolve_roof_hardware(bb, PLATE, PITCH, EAVE, stations,
                                    along_y=True, roof_framing='stick')
    assert spec['gable_mode'] is None
    m = hw.overhang_members(spec, PLATE, PITCH, bb)
    assert len(m['lookout']) == 40  # OWNER6 (GC P1-S7): 24 in along each rake, eave edge to ridge
    z_heel = PLATE + 3.5
    for b in m['lookout']:
        (x0, y0, z0), (x1, y1, z1) = b['p0'], b['p1']
        end_y = 0.0 if y1 < 240.0 else 480.0
        # Runs from the first inside rafter across the gable-end line.
        assert min(y0, y1) < end_y < max(y0, y1)
        # Top on the gable-end rafter's top at that point (roof plane).
        rafter_top = z_heel + min(x0, 360.0 - x0) * PITCH / 12.0
        assert z0 == pytest.approx(rafter_top) and z1 == pytest.approx(rafter_top)
        # Bottom is above the gable-end wall's top plate.
        assert z0 - b['d'] >= PLATE - 1e-9


def test_stick_old_file_is_base_minus_truss_bracing_only():
    """Keys absent + stick: truss laterals / diagonals / gable braces go away
    (schema). Since CQ-21 B4 stick is no longer "truss minus bracing": rafters
    sit at the takeoff's rafter spacing (16 in) as 2x6 pairs with ceiling joists
    and no truss webs, plus the viewer-only ridge board and collar ties. Truss
    stays pinned (BASE_DIGESTS) and its non-roof faces match the old base."""
    import viewer3d as v3
    for name in ('gable_30x40_e18', 'gable_24x30_e24', 'gable_30x40_e0'):
        with _Provider(_required_only):
            truss = _faces(**CASES[name], roof_framing='truss')
            t_counts = dict(v3.last_framing_counts())
            stick = _faces(**CASES[name], roof_framing='stick')
            s_counts = dict(v3.last_framing_counts())
        n, dig = BASE_DIGESTS[name]
        assert (len(truss), _digest(truss)) == (n, dig)
        bare = [f for f in truss if f.get('m') != 'roof_frame']
        assert (len(bare), _digest(bare)) == BASE_NONROOF[name]
        assert not any(f.get('part') in NEW_PARTS for f in stick)
        assert not any(f.get('part') == 'brace' for f in stick)
        assert any(f.get('part') == 'ridge_board' for f in stick)
        assert any(f.get('part') == 'collar' for f in stick)
        length = CASES[name]['h']
        from roof_hardware_data import station_count    # B4b row 7: ceil
        assert t_counts.get('truss') == station_count(length, 24), t_counts
        assert s_counts.get('rafter') == 2 * station_count(length, 16), s_counts
        assert not s_counts.get('truss'), s_counts


# ------------------------------------------------- mainwindow 3D build path

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _doc_with(tmp_path, name, estimator):
    """Copy Garage_30x40.acad (30x40 gable, no estimator block) and set the
    estimator block (None = leave it missing)."""
    with open(os.path.join(_ROOT, 'Garage_30x40.acad'), encoding='utf-8') as f:
        data = json.load(f)
    data.pop('estimator', None)
    if estimator is not None:
        data['estimator'] = estimator
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding='utf-8')
    return str(path)


@pytest.mark.parametrize('estimator, framing, mode', [
    ({'roof_framing': 'truss'}, 'truss', 'dropped'),
    ({'roof_framing': 'Trusses'}, 'truss', 'dropped'),
    ({'roof_framing': 'stick'}, 'stick', None),
    ({'roof_framing': ''}, 'stick', None),
    ({}, 'stick', None),
    (None, 'stick', None),
])
def test_mainwindow_3d_build_passes_document_roof_framing(tmp_path, estimator,
                                                          framing, mode):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    import mainwindow as mw
    app = QApplication.instance() or QApplication([])
    path = _doc_with(tmp_path, 'doc.acad', estimator)
    win = mw.MainWindow()
    try:
        assert win._canvas.open_project(path)
        app.processEvents()
        calls = []

        def spy(**kw):
            out = rhd.roof_hardware_points(**kw)
            calls.append((kw.get('roof_framing'), out.get('gable_mode')))
            return out

        with _Provider(spy):
            for rich in (False, True):
                faces = win._build_3d_faces('gable', rich=rich)[0]
                assert _boards(faces, 'barge') == 4
                assert _boards(faces, 'lookout') == 36  # OWNER6 (GC P1-S7): 24 in along each rake, eave edge to ridge (pitch 4)
        assert calls and all(c == (framing, mode) for c in calls), calls
    finally:
        try:
            win.close()
        except Exception:
            pass
        app.processEvents()
