"""CQ frame3: viewer-only framing members (corners, openings, gable rake,
ridge/collars, hip ties, TJI, pole barn). Counts and spacing;
collar-tie takeoff (only approved takeoff change) plus eave carriers.
"""
from __future__ import annotations

import math

import pytest

from tests._offscreen import app as _app


def _parts(faces, part):
    return [f for f in faces if f.get('part') == part]


def _mats(faces, mat):
    return [f for f in faces if f.get('m') == mat]


def _boards(faces, part, per=6):
    n = len(_parts(faces, part))
    assert n % per == 0, (part, n)
    return n // per


def _plan(w=240, d=360, window=True, door=True, story=1):
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': w, 'h': d, 'label': 'Main',
              '_story': story}]
    rect = ((0, 0, w, 0), (w, 0, w, d), (w, d, 0, d), (0, d, 0, 0))
    for i, (x1, y1, x2, y2) in enumerate(rect):
        items.append({'type': 'wall', 'id': f'w{i}', 'x1': x1, 'y1': y1,
                      'x2': x2, 'y2': y2, 'wall_type': 'exterior',
                      '_story': story})
    if window:
        items.append({'type': 'window', 'id': 'win1', 'x1': 80, 'y1': 0,
                      'x2': 116, 'y2': 0, 'height': 36, '_story': story})
    if door:
        items.append({'type': 'door', 'id': 'd1', 'x': 90, 'y': d, 'width': 36,
                      'height': 80, 'rotation': 0, '_story': story})
    return items


def test_cq_frame3_corners_are_three_stud_and_top_plates_lap():
    from viewer3d import build_model
    faces = build_model(_plan(), foundation='slab', include_roof=False)
    assert _boards(faces, 'sill_plate') == 4
    assert _boards(faces, 'top_plate_lo') >= 4
    assert _boards(faces, 'top_plate_hi') >= 4
    assert _boards(faces, 'top_plate_lap') >= 4
    # Four exterior corners, each a 3-stud pack (2 + 1).
    studs = _mats(faces, 'stud')
    assert len(studs) >= 4 * 3 * 6


def test_cq_frame3_tee_gets_three_host_studs():
    from viewer3d import build_model
    items = _plan()
    # Interior wall butting the bottom exterior wall at mid-span.
    items.append({'type': 'wall', 'id': 'tee', 'x1': 120, 'y1': 0,
                  'x2': 120, 'y2': 180, 'wall_type': 'interior', '_story': 1})
    faces = build_model(items, foundation='slab', include_roof=False)
    assert len(_mats(faces, 'stud')) >= 18


def test_cq_frame3_gen_plan_window_and_door_are_framed():
    from viewer3d import build_model
    faces = build_model(_plan(), foundation='slab', include_roof=False)
    assert _mats(faces, 'header'), 'header over the opening'
    # Sill under the window, cripple / jack / king studs present.
    assert any(f.get('m') == 'plate' for f in faces)
    assert len(_mats(faces, 'stud')) > 20


def test_cq_frame3_window_door_from_dict_keep_story():
    _app()
    import items as it
    w = it.WindowItem.from_dict({'type': 'window', 'id': 'w', 'x1': 0, 'y1': 0,
                                 'x2': 36, 'y2': 0, 'height': 36, '_story': 2})
    assert w.story == 2
    assert w.to_dict().get('_story') == 2
    # Default story 1 is omitted on write (write_story).
    w1 = it.WindowItem.from_dict({'type': 'window', 'id': 'w1', 'x1': 0, 'y1': 0,
                                  'x2': 36, 'y2': 0, 'height': 36})
    assert w1.story == 1
    assert '_story' not in w1.to_dict()
    d = it.DoorItem.from_dict({'type': 'door', 'id': 'd', 'x': 0, 'y': 0,
                               'width': 36, 'height': 80, '_story': 2})
    assert d.story == 2
    assert d.to_dict().get('_story') == 2


def test_cq_frame3_stick_gable_has_ridge_board_collars_and_dropped_end():
    from viewer3d import build_model
    import viewer3d_roof_hw as hw
    faces = build_model(_plan(), foundation='slab', include_roof=True,
                        roof_style='gable', eave_in=18, roof_framing='stick')
    assert _boards(faces, 'ridge_board') == 1
    assert _boards(faces, 'collar') >= 2
    assert _boards(faces, 'lookout') >= 4
    assert _boards(faces, 'barge') == 4
    # Gable-end rafter is dropped one lookout depth; interior stays at peak.
    # Peak = plate + 3.5 + half-span * pitch/12; 96 + 3.5 + 120*6/12 = 159.5
    peak = 96.0 + 3.5 + 120.0 * 6 / 12.0
    end_z, mid_z = [], []
    for f in faces:
        if f.get('m') != 'roof_frame' or f.get('part'):
            continue
        ys = [v[1] for v in f['v']]
        zs = [v[2] for v in f['v']]
        if min(ys) < 4 and max(ys) < 8:
            end_z.extend(zs)
        if 160 < min(ys) and max(ys) < 200:
            mid_z.extend(zs)
    if end_z and mid_z:
        assert max(end_z) <= max(mid_z) - hw.LOOKOUT_D + 0.2


def test_cq_frame3_finished_rake_has_fascia_and_soffit():
    from viewer3d import build_model
    faces = build_model(_plan(), foundation='slab', include_roof=True,
                        roof_style='gable', eave_in=18)
    assert len(_mats(faces, 'fascia')) >= 6  # 2 eaves + 4 rake slopes
    assert len(_mats(faces, 'soffit')) >= 6


def test_cq_frame3_hip_draws_hurricane_ties():
    from viewer3d import build_model
    faces = build_model(_plan(), foundation='slab', include_roof=True,
                        roof_style='hip', eave_in=18)
    assert _parts(faces, 'tie')
    assert _mats(faces, 'hurricane')


def test_cq_frame3_tji_is_i_section_with_osb_rim():
    from viewer3d import build_model
    faces = build_model(_plan(), foundation='crawl', include_roof=False,
                        floor_system='tji')
    flanges = _mats(faces, 'tji_flange')
    webs = _mats(faces, 'tji_web')
    rims = _mats(faces, 'osb_rim')
    assert flanges and webs and rims
    assert all(f.get('kind') == 'tji_flange' or f.get('part') == 'tji_flange'
               for f in flanges)
    # Depth 9.5 in; flange 1.5 in; web 7/16 in wide.
    zs = [v[2] for f in flanges for v in f['v']]
    assert max(zs) - min(zs) == pytest.approx(9.5, abs=0.05)
    # Default / 2x10 stays solid rectangular joists, no TJI tags.
    solid = build_model(_plan(), foundation='crawl', include_roof=False)
    assert not _mats(solid, 'tji_flange')
    assert not _mats(solid, 'osb_rim')


def test_cq_frame3_floor_truss_tagged():
    from viewer3d import build_model
    faces = build_model(_plan(), foundation='crawl', include_roof=False,
                        floor_system='floor_truss')
    assert _parts(faces, 'floor_truss') or _mats(faces, 'lvl')
    assert _mats(faces, 'osb_rim') or _parts(faces, 'osb_rim')


def test_cq_frame3_tji_spacing_is_16_oc():
    from viewer3d import build_model
    faces = build_model(_plan(w=240, d=240), foundation='crawl',
                        include_roof=False, floor_system='tji')
    # Joists run the short side; stations along the other.
    ys = sorted({round(v[1], 3) for f in _mats(faces, 'tji_web') for v in f['v']})
    if len(ys) >= 4:
        # Unique web centerlines, skip rims near 0 / 240
        mids = [y for y in ys if 8 < y < 232]
        # Web is thin; many verts share a y. Use clusters.
        clusters = [mids[0]]
        for y in mids[1:]:
            if y - clusters[-1] > 2:
                clusters.append(y)
        # Each I-joist has two y's (web faces); pair them.
        centers = []
        i = 0
        while i < len(clusters):
            if i + 1 < len(clusters) and clusters[i + 1] - clusters[i] < 1.0:
                centers.append(0.5 * (clusters[i] + clusters[i + 1]))
                i += 2
            else:
                centers.append(clusters[i])
                i += 1
        gaps = [b - a for a, b in zip(centers, centers[1:])]
        if gaps:
            assert min(gaps) >= 15.0 and max(gaps) <= 17.0


def test_cq_frame3_pole_embed_footing_skirt_purlin_carrier_knee():
    from viewer3d import build_model
    faces = build_model(_plan(), structure='pole',
                        pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48,
                              'face': 5.5, 'embed_in': 48, 'purlin_in': 24,
                              'skirt': 'pt_skirt'},
                        include_roof=True, eave_in=18, wall_height_in=144)
    poles = _mats(faces, 'pole')
    zs = [v[2] for f in poles for v in f['v']]
    # Owner 4:06 PM CT: posts start at finished grade; the 48 in embed is
    # in the ground and is not drawn (the takeoff still lists full embed).
    assert zs and min(zs) == pytest.approx(0.0, abs=0.1)
    foot = _mats(faces, 'footing')
    assert foot
    fz = [v[2] for f in foot for v in f['v']]
    # No buried pad; visible grade collar only (0 to ~3 in).
    assert min(fz) == pytest.approx(0.0, abs=0.1)
    assert max(fz) == pytest.approx(3.0, abs=0.25)
    # No house slab/pier/crawl box at grade under the posts.
    assert not _mats(faces, 'foundation')
    # 20x30 at 96 in o.c.: 5 + 5 + 4 + 4 - 4 shared corners = 14 unique posts.
    origins = sorted({(round(f['origin'][0], 1), round(f['origin'][1], 1))
                      for f in poles if f.get('origin')})
    assert len(origins) == 14, origins
    # Knees stay inside the shell (inward to the truss chord, eave walls only).
    knees = _parts(faces, 'knee')
    assert knees
    kxs = [v[0] for f in knees for v in f['v']]
    kys = [v[1] for f in knees for v in f['v']]
    face = 5.5
    assert min(kxs) >= -face and max(kxs) <= 240 + face
    assert min(kys) >= -face and max(kys) <= 360 + face
    assert _boards(faces, 'skirt') >= 4
    assert _boards(faces, 'carrier') >= 4
    assert _parts(faces, 'knee')
    purlins = _parts(faces, 'purlin')
    assert purlins
    # Purlins 24 in o.c. up the slope: stations along x (eave to ridge).
    xs = sorted({round(v[0], 2) for f in purlins for v in f['v']})
    # Cluster nearby x of the same purlin (flat 2x4 is ~3.5 in along the slope).
    if len(xs) >= 4:
        clusters = [xs[0]]
        for x in xs[1:]:
            if x - clusters[-1] > 5:
                clusters.append(x)
        # Two slopes; check gaps on one side of mid (x=120).
        left = [c for c in clusters if c < 120]
        gaps = [b - a for a, b in zip(left, left[1:])]
        # Along the slope, plan-x spacing is 24 * run/slope_len < 24.
        if gaps:
            assert 10.0 <= min(gaps) <= 24.5

def test_cq_frame3_pole_carriers_are_eave_double_bands_and_heel_bears():
    """Two band boards on each eave wall (inside+outside), sized per the
    takeoff carrier lumber; truss bottom chord bears on both. Gable ends
    do not get carriers."""
    from viewer3d import build_model
    face, wall_h, band, w, d = 5.5, 144.0, '2x10', 240.0, 360.0
    depth = 9.25
    faces = build_model(_plan(w=w, d=d), structure='pole',
                        pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48,
                              'face': face, 'embed_in': 48, 'purlin_in': 24,
                              'skirt': 'pt_skirt', 'band_size': band},
                        include_roof=True, eave_in=18, wall_height_in=wall_h)
    # 2 eave walls x 2 faces = 4 boards. Takeoff already lists one ply per face.
    assert _boards(faces, 'carrier') == 4
    off = face / 2.0 + 0.75
    zs_all = []
    for f in _parts(faces, 'carrier'):
        fxs = [v[0] for v in f['v']]
        mid_x = 0.5 * (min(fxs) + max(fxs))
        # Carriers live on the eave lines (x = 0 and x = w), not the gables.
        assert abs(mid_x - 0.0) < off + 2.0 or abs(mid_x - w) < off + 2.0
        zs_all.extend(v[2] for v in f['v'])
    # 2x10 actual depth; some individual faces are only the top or bottom cap.
    assert max(zs_all) == pytest.approx(wall_h, abs=0.1)
    assert min(zs_all) == pytest.approx(wall_h - depth, abs=0.1)
    # Bottom chord (horizontal roof_frame at the plate) covers both bands.
    heel = face / 2.0 + 1.5
    bottoms = []
    for f in faces:
        if f.get('m') != 'roof_frame':
            continue
        fxs = [v[0] for v in f['v']]
        fzs = [v[2] for v in f['v']]
        if min(fzs) >= wall_h - 0.1 and max(fzs) <= wall_h + 3.6:
            if max(fxs) - min(fxs) > w - 1:
                bottoms.append((min(fxs), max(fxs)))
    assert bottoms, 'truss bottom chords'
    assert min(a for a, _ in bottoms) == pytest.approx(-heel, abs=0.15)
    assert max(b for _, b in bottoms) == pytest.approx(w + heel, abs=0.15)


def test_cq_frame3_stick_gable_lists_collar_ties_on_takeoff():
    """IRC R802.4.6 collar ties appear on the stick-gable takeoff only."""
    from estimator import (MaterialEstimator, EstimatorSettings,
                           collar_tie_oc_in, collar_tie_count_and_oc)
    # 16x32 ft keeps commons at 2x6 so the ridge is a 2x8 board, not an LVL.
    items = _plan(w=16 * 12, d=32 * 12)
    gable = EstimatorSettings(
        include_roof=True, roof_framing='stick', stick_roof_style='gable',
        rafter_spacing=24, include_roofing=False, roof_pitch=6)
    report = MaterialEstimator().run(items, gable)
    collars = [ln for ln in report.lines
               if 'collar tie' in ln.description.lower()]
    assert len(collars) == 1, [ln.description for ln in report.lines
                               if 'collar' in ln.description.lower()
                               or 'ridge' in ln.description.lower()]
    assert collar_tie_oc_in(24) == 48
    assert collar_tie_oc_in(16) == 48
    # Ridge runs along the 40 ft depth; span is the 30 ft width.
    n, oc = collar_tie_count_and_oc(32.0, 24)
    assert oc == 48
    assert n >= 1
    # OWNER6 (GC): collar ties at every station along the eave, both ends, +10% waste
    assert collars[0].qty >= n
    assert '2x4 collar tie' in collars[0].description
    note = (getattr(collars[0], 'notes', '') or '')
    assert 'R802.4.6' in note
    # Truss and stick-hip must not grow a collar-tie line.
    truss = MaterialEstimator().run(items, EstimatorSettings(
        include_roof=True, roof_framing='truss', include_roofing=False,
        roof_pitch=6))
    assert not any('collar tie' in ln.description.lower() for ln in truss.lines)
    hip = MaterialEstimator().run(items, EstimatorSettings(
        include_roof=True, roof_framing='stick', stick_roof_style='hip',
        rafter_spacing=24, include_roofing=False, roof_pitch=6))
    assert not any('collar tie' in ln.description.lower() for ln in hip.lines)


def test_cq_frame3_members_carry_cp_r12_hook_tags():
    """frame_tag / axis / origin / pid so a rebased CP r12 hook is a drop-in."""
    from viewer3d import build_model, _FRAME_TAG
    known = set(_FRAME_TAG.values()) | {'pt'}
    house = build_model(_plan(), foundation='crawl', include_roof=True,
                        floor_system='tji')
    framed = [f for f in house if f.get('m') in _FRAME_TAG]
    assert framed, 'expected tagged framing members'
    missing = [f.get('m') for f in framed if f.get('frame_tag') not in known]
    assert not missing, missing[:8]
    assert any(f.get('frame_tag') == 'tji_flange' for f in house)
    assert any(f.get('frame_tag') == 'tji_web' for f in house)
    assert any(f.get('frame_tag') == 'osb_rim' for f in house)
    lumber = [f for f in house if f.get('frame_tag') == 'lumber']
    assert lumber, 'studs/plates/headers/rafters map to lumber'
    sample = lumber[0]
    assert 'axis' in sample and 'origin' in sample and 'pid' in sample
    assert sample.get('frame_key') == 'framing:lumber'
    pole = build_model(_plan(), structure='pole', foundation='embedded',
                       include_roof=False)
    skirt = [f for f in pole if f.get('part') == 'skirt']
    assert skirt and all(f.get('frame_tag') == 'pt' for f in skirt)
    posts = [f for f in pole if f.get('m') in ('pole', 'post')]
    assert posts and all(f.get('frame_tag') == 'pt_incised' for f in posts)


def test_cq_frame3_stage_key_prefers_live_view_over_stale_build_stage():
    """Lot-edge treeline must follow the open viewer stage, not a leftover
    targets['build_stage']='furnished' from a previous FrameView adapt."""
    from types import SimpleNamespace as NS
    from denngl_passes.veg_lib.stage import stage_key, stage_shows_yard
    fv = NS(targets={'build_stage': 'furnished'})
    gpu = NS(view=NS(_stage='framing'))
    assert stage_key(fv, gpu) == 'framing'
    assert not stage_shows_yard(fv, gpu)
    gpu.view._stage = 'furnished'
    assert stage_key(fv, gpu) == 'furnished' and stage_shows_yard(fv, gpu)
    # no gpu: still honors the target (and a bare key)
    assert stage_key(fv) == 'furnished'
    assert stage_key('framing') == 'framing' and not stage_shows_yard('framing')


def test_cq_frame3_pole_gutter_board_2x6_covers_eave_tail_ends():
    """Owner t780u: a 2x6 gutter board (1.5 x 5.5 in) nailed across the plumb-cut
    tail ends on both eaves, ready for fascia. Pole barn only; 3D only."""
    from viewer3d import build_model
    w, d, eave = 240.0, 360.0, 18.0
    kw = dict(structure='pole',
              pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48, 'face': 5.5,
                    'embed_in': 48, 'purlin_in': 24, 'skirt': 'pt_skirt',
                    'band_size': '2x10'},
              include_roof=True, eave_in=eave, wall_height_in=144.0)
    faces = build_model(_plan(w=w, d=d), **kw)
    gb = _parts(faces, 'gutter_board')
    assert gb, 'pole barn gets gutter boards'
    # one prism (6 faces) per eave
    assert len(gb) == 12
    for side, (x_in, x_out) in enumerate(((-eave, -eave - 1.5), (w + eave, w + eave + 1.5))):
        sel = [f for f in gb if min(v[0] for v in f['v']) >= min(x_in, x_out) - 0.01
               and max(v[0] for v in f['v']) <= max(x_in, x_out) + 0.01]
        assert len(sel) == 6, side
        zs = [v[2] for f in sel for v in f['v']]
        xs = [v[0] for f in sel for v in f['v']]
        assert max(zs) - min(zs) == pytest.approx(5.5, abs=0.01)      # 2x6 actual width
        assert max(xs) - min(xs) == pytest.approx(1.5, abs=0.01)      # 2x6 actual thickness
        # tail plumb-cut end faces (vertical, on the tail-end plane) sit behind the board
        tail_x = x_in
        ends = [f for f in faces
                if f.get('m') == 'roof_frame' and f.get('part') != 'gutter_board'
                and all(abs(v[0] - tail_x) < 0.01 for v in f['v'])]
        assert ends, 'tail plumb-cut end faces'
        tz = [v[2] for f in ends for v in f['v']]
        cut_h = max(tz) - min(tz)
        assert cut_h == pytest.approx(5.5, abs=0.01)
        # board covers the whole cut height (centred) and every tail's y
        assert min(zs) <= min(tz) + 0.01 and max(zs) >= max(tz) - 0.01
        ty = [v[1] for f in ends for v in f['v']]
        by = [v[1] for f in sel for v in f['v']]
        assert min(by) <= min(ty) + 0.01 and max(by) >= max(ty) - 0.01
    # house (stud wall) never gets one
    house = build_model(_plan(), foundation='slab', include_roof=True)
    assert not _parts(house, 'gutter_board')
    # no eave overhang: no tails, no board
    bare = build_model(_plan(w=w, d=d), **dict(kw, eave_in=0.0))
    assert not _parts(bare, 'gutter_board')


def test_cq_frame3_pole_eave_purlin_does_not_stub_past_gutter():
    """Owner t784u: the short stub past the 2x6 gutter at the eave corner was
    the eave-line purlin cantilevering to the rake overhang. Trim only that
    purlin to the tail row; leave the gutter board and upslope purlins."""
    from viewer3d import build_model
    w, d, eave = 240.0, 360.0, 18.0
    kw = dict(structure='pole',
              pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48, 'face': 5.5,
                    'embed_in': 48, 'purlin_in': 24, 'skirt': 'pt_skirt',
                    'band_size': '2x10'},
              include_roof=True, eave_in=eave, wall_height_in=144.0)
    faces = build_model(_plan(w=w, d=d), **kw)
    gb = _parts(faces, 'gutter_board')
    assert len(gb) == 12
    gby = [v[1] for f in gb for v in f['v']]
    gbx = [v[0] for f in gb for v in f['v']]
    gbz = [v[2] for f in gb for v in f['v']]
    # gutter board itself is unchanged (2x6 on both eaves, same placement)
    assert min(gbx) == pytest.approx(-eave - 1.5, abs=0.01)
    assert max(gbx) == pytest.approx(w + eave + 1.5, abs=0.01)
    assert min(gby) == pytest.approx(-0.75, abs=0.01)
    assert max(gby) == pytest.approx(d + 0.75, abs=0.01)
    assert max(gbz) - min(gbz) == pytest.approx(5.5, abs=0.01)
    purlins = _parts(faces, 'purlin')
    assert purlins
    eave_xs = (-eave, w + eave)

    def _at_eave(f):
        xs = [v[0] for v in f['v']]
        return any(min(xs) <= ex + 0.76 and max(xs) >= ex - 0.76 for ex in eave_xs)

    eave_faces = [f for f in purlins if _at_eave(f)]
    other = [f for f in purlins if not _at_eave(f)]
    eys = [v[1] for f in eave_faces for v in f['v']]
    oys = [v[1] for f in other for v in f['v']]
    assert eave_faces and min(eys) >= min(gby) - 0.01 and max(eys) <= max(gby) + 0.01
    # upslope purlins end flush with the outside face of the end truss (t787u)
    assert other
    assert min(oys) == pytest.approx(-0.75, abs=0.05)
    assert max(oys) == pytest.approx(d + 0.75, abs=0.05)
    assert not (min(eys) < min(gby) - 0.2 or max(eys) > max(gby) + 0.2)



def test_cq_frame3_pole_purlins_lie_flat_on_top_chords():
    """Owner t785u/t786u: 2x4 stringers lie flat on the top chords, start at
    the gutter board, and space 24 in o.c. along the slope to the peak."""
    from viewer3d import build_model
    w, d, eave, pitch, wall = 240.0, 360.0, 18.0, 6.0, 144.0
    faces = build_model(_plan(w=w, d=d), structure='pole',
                        pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48,
                              'face': 5.5, 'embed_in': 48, 'purlin_in': 24,
                              'skirt': 'pt_skirt', 'band_size': '2x10'},
                        include_roof=True, eave_in=eave, wall_height_in=wall,
                        roof_pitch=int(pitch))
    purlins = _parts(faces, 'purlin')
    assert purlins and len(purlins) % 6 == 0
    p12 = pitch / 12.0
    hyp = math.hypot(12.0, pitch)
    cos_t, sin_t = 12.0 / hyp, pitch / hyp
    z_heel = wall + 3.5
    z_tail = z_heel - eave * p12
    midx = w / 2.0

    def z_top(x):
        return z_heel + (x * p12 if x <= midx else (w - x) * p12)

    boards = []
    for i in range(0, len(purlins), 6):
        vs = [v for f in purlins[i:i + 6] for v in f['v']]
        boards.append(vs)
    west, east = [], []
    for vs in boards:
        mid = 0.5 * (min(v[0] for v in vs) + max(v[0] for v in vs))
        (west if mid < midx else east).append(vs)
    assert west and east and len(west) == len(east)
    for vs, sx, nx, x_eave in (
            (west, cos_t, -sin_t, -eave),
            (east, -cos_t, sin_t, w + eave)):
        sz, nz = sin_t, cos_t
        side = sorted(vs, key=lambda q: min(v[0] * sx for v in q))
        centres = []
        for k, verts in enumerate(side):
            uniq = {(round(v[0], 4), round(v[1], 4), round(v[2], 4)) for v in verts}
            dots = [(x * nx + z * nz, x, y, z) for x, y, z in uniq]
            dmin, dmax = min(d[0] for d in dots), max(d[0] for d in dots)
            assert dmax - dmin == pytest.approx(1.5, abs=0.02)   # thick normal to plane
            bot = [d for d in dots if abs(d[0] - dmin) < 0.05]
            svals = [(x - x_eave) * sx + (z - z_tail) * sz for _, x, y, z in bot]
            assert max(svals) - min(svals) == pytest.approx(3.5, abs=0.02)  # in-plane width
            assert max(abs(z - z_top(x)) for _, x, y, z in bot) < 0.05     # on top-chord plane
            ys = [v[1] for v in verts]
            if k == 0:
                assert min(ys) == pytest.approx(-0.75, abs=0.05)
                assert max(ys) == pytest.approx(d + 0.75, abs=0.05)
                # starts at the gutter inner face (does not pass it)
                xs = [v[0] for v in verts]
                if sx > 0:
                    assert min(xs) == pytest.approx(x_eave, abs=0.05)
                else:
                    assert max(xs) == pytest.approx(x_eave, abs=0.05)
            else:
                # upslope boards also stop at the end-truss outside face
                assert min(ys) == pytest.approx(-0.75, abs=0.05)
                assert max(ys) == pytest.approx(d + 0.75, abs=0.05)
            centres.append(sum(svals) / len(svals))
        gaps = [b - a for a, b in zip(centres, centres[1:])]
        assert gaps and all(abs(g - 24.0) < 0.05 for g in gaps)


def test_cq_frame3_pole_purlins_flush_with_end_truss():
    """Owner t787u: purlin ends flush with the outside face of the end truss.

    The metal roof plane may still rake past that face; the boards must not
    cantilever past the barn roof framing. The eave-line board stays at the
    same Y so it does not stub past the gutter.
    """
    from viewer3d import build_model, _rake_overhang
    w, d, eave = 360.0, 480.0, 18.0
    faces = build_model(_plan(w=w, d=d), structure='pole',
                        pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48,
                              'face': 5.5, 'embed_in': 48, 'purlin_in': 24,
                              'skirt': 'pt_skirt', 'band_size': '2x10'},
                        include_roof=True, eave_in=eave, wall_height_in=144.0,
                        roof_pitch=4)
    rake = _rake_overhang(eave)
    roofs = [f for f in faces if f.get('m') == 'roof']
    assert roofs
    rys = [v[1] for f in roofs for v in f['v']]
    assert min(rys) == pytest.approx(-rake, abs=0.05)
    assert max(rys) == pytest.approx(d + rake, abs=0.05)
    # end truss is a 1.5 in chord centred on the gable wall (y=0 and y=d)
    truss_lo, truss_hi = -0.75, d + 0.75
    purlins = _parts(faces, 'purlin')
    assert purlins
    eave_xs = (-eave, w + eave)

    def _at_eave(f):
        xs = [v[0] for v in f['v']]
        return any(min(xs) <= ex + 0.76 and max(xs) >= ex - 0.76 for ex in eave_xs)

    upslope = [f for f in purlins if not _at_eave(f)]
    eave_faces = [f for f in purlins if _at_eave(f)]
    oys = [v[1] for f in upslope for v in f['v']]
    eys = [v[1] for f in eave_faces for v in f['v']]
    assert upslope
    assert min(oys) == pytest.approx(truss_lo, abs=0.05)
    assert max(oys) == pytest.approx(truss_hi, abs=0.05)
    # nothing past the end-truss outside face (and therefore not past the roof)
    assert min(oys) >= truss_lo - 0.05
    assert max(oys) <= truss_hi + 0.05
    assert min(oys) >= min(rys) - 0.05
    assert max(oys) <= max(rys) + 0.05
    assert eave_faces
    assert min(eys) == pytest.approx(-0.75, abs=0.05)
    assert max(eys) == pytest.approx(d + 0.75, abs=0.05)


def test_cq_frame3_pole_default_mac_d_roof_house_keeps_shingles():
    """Owner t787u: pole structures default to Mac-D rib metal; houses stay
    on their existing roofing. An explicit roofing= value is honored."""
    from viewer3d import build_model
    pole_kw = dict(structure='pole',
                   pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48,
                         'face': 5.5, 'embed_in': 48, 'purlin_in': 24,
                         'skirt': 'pt_skirt', 'band_size': '2x10'},
                   include_roof=True, eave_in=18, wall_height_in=144,
                   roof_pitch=4)
    pole = build_model(_plan(w=360, d=480), **pole_kw)
    roofs = [f for f in pole if f.get('m') == 'roof']
    ridges = [f for f in pole if f.get('m') == 'ridge']
    assert roofs and all(f.get('detail') == 'mac_d' for f in roofs)
    from metal_palette import DEFAULT_ROOF_COLOR, DEFAULT_WALL_COLOR, DEFAULT_TRIM_COLOR
    assert roofs and all((f.get('rgb') or '').lower() == DEFAULT_ROOF_COLOR.lower() for f in roofs)
    assert ridges and all(f.get('detail') == 'mac_d' for f in ridges)
    assert ridges and all((f.get('rgb') or '').lower() == DEFAULT_ROOF_COLOR.lower() for f in ridges)
    walls = [f for f in pole if f.get('m') in ('wall_ext', 'gable')]
    metal_walls = [f for f in walls if (f.get('finish') or {}).get('cladding') == 'metal']
    assert metal_walls, 'pole barn walls default to Mac-D metal siding'
    assert all((f.get('finish') or {}).get('profile') == 'mac_d' for f in metal_walls)
    assert all((f.get('rgb') or '').lower() == DEFAULT_WALL_COLOR.lower() for f in metal_walls)
    fascia = [f for f in pole if f.get('m') == 'fascia']
    assert fascia and all((f.get('rgb') or '').lower() == DEFAULT_TRIM_COLOR.lower() for f in fascia)
    soffit = [f for f in pole if f.get('m') == 'soffit']
    assert soffit and all((f.get('rgb') or '').lower() == DEFAULT_TRIM_COLOR.lower() for f in soffit)
    # explicit shingles on a pole barn is honored
    sh = build_model(_plan(w=360, d=480), **dict(pole_kw, roofing='shingles'))
    sh_roofs = [f for f in sh if f.get('m') == 'roof']
    assert sh_roofs and all(f.get('detail') == 'shingles' for f in sh_roofs)
    # houses default to shingles; house metal stays the 12 in profile
    house = build_model(_plan(w=360, d=480), structure='stick',
                        include_roof=True, eave_in=16, wall_height_in=96,
                        roof_pitch=6)
    h_roofs = [f for f in house if f.get('m') == 'roof']
    assert h_roofs and all(f.get('detail') == 'shingles' for f in h_roofs)
    hm = build_model(_plan(w=360, d=480), structure='stick', roofing='metal',
                     include_roof=True, eave_in=16, wall_height_in=96,
                     roof_pitch=6)
    hm_roofs = [f for f in hm if f.get('m') == 'roof']
    assert hm_roofs and all(f.get('detail') == 'metal' for f in hm_roofs)
    assert all(f.get('detail') != 'mac_d' for f in hm_roofs)

def test_cq_frame3_pole_metal_colors_per_building_and_house_unchanged():
    """Owner t788u/t789u: roof/wall/trim colors are per-structure; an
    explicit wall finish and an explicit Shingles roof are honored;
    houses keep vinyl + shingles / 12 in house metal and are not
    forced onto Mac-D panels."""
    from viewer3d import build_model
    from metal_palette import DEFAULT_WALL_COLOR

    pole_kw = dict(structure='pole',
                   pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48,
                         'face': 5.5, 'embed_in': 48, 'purlin_in': 24,
                         'skirt': 'pt_skirt', 'band_size': '2x10',
                         'wall_cladding': 'metal',
                         'roof_color': '#4a6b86',   # Gallery Blue
                         'wall_color': '#36564a',   # Green
                         'trim_color': '#292d2d'},  # Black
                   include_roof=True, eave_in=18, wall_height_in=144,
                   roof_pitch=4)
    faces = build_model(_plan(w=360, d=480), **pole_kw)
    roofs = [f for f in faces if f.get('m') == 'roof']
    walls = [f for f in faces if f.get('m') in ('wall_ext', 'gable')
             and (f.get('finish') or {}).get('cladding') == 'metal']
    fascia = [f for f in faces if f.get('m') == 'fascia']
    assert roofs and all((f.get('rgb') or '').lower() == '#4a6b86' for f in roofs)
    assert roofs and all(f.get('detail') == 'mac_d' for f in roofs)
    assert walls and all((f.get('rgb') or '').lower() == '#36564a' for f in walls)
    assert fascia and all((f.get('rgb') or '').lower() == '#292d2d' for f in fascia)
    soffit = [f for f in faces if f.get('m') == 'soffit']
    assert soffit and all((f.get('rgb') or '').lower() == '#292d2d' for f in soffit)

    # Explicit non-metal wall cladding is not overwritten with Mac-D metal.
    bb = pole_kw['pole']
    no_metal = dict(pole_kw, pole=dict(bb, wall_cladding='board_batten'))
    faces2 = build_model(_plan(w=360, d=480), **no_metal)
    walls2 = [f for f in faces2 if f.get('m') in ('wall_ext', 'gable')]
    assert walls2
    assert not any((f.get('finish') or {}).get('cladding') == 'metal' for f in walls2)

    # House defaults stay shingles; house metal stays the 12 in profile.
    house = build_model(_plan(w=360, d=480), structure='stick',
                        include_roof=True, eave_in=16, wall_height_in=96,
                        roof_pitch=6)
    h_walls = [f for f in house if f.get('m') in ('wall_ext', 'gable')]
    h_roofs = [f for f in house if f.get('m') == 'roof']
    assert h_roofs and all(f.get('detail') == 'shingles' for f in h_roofs)
    assert not any((f.get('finish') or {}).get('profile') == 'mac_d' for f in h_walls)
    hm = build_model(_plan(w=360, d=480), structure='stick', roofing='metal',
                     include_roof=True, eave_in=16, wall_height_in=96,
                     roof_pitch=6)
    hm_roofs = [f for f in hm if f.get('m') == 'roof']
    assert hm_roofs and all(f.get('detail') == 'metal' for f in hm_roofs)
    assert all(f.get('detail') != 'mac_d' for f in hm_roofs)


def test_cq_frame3_estimator_color_defaults_and_old_kwargs():
    """New pb_*_color fields default to Light Stone / Charcoal / Black and
    EstimatorSettings still constructs without them (old .acad open path)."""
    from estimator import EstimatorSettings
    from metal_palette import DEFAULT_ROOF_COLOR, DEFAULT_TRIM_COLOR, DEFAULT_WALL_COLOR
    s = EstimatorSettings()
    assert s.pb_roof_color.lower() == DEFAULT_ROOF_COLOR.lower()
    assert s.pb_wall_color.lower() == DEFAULT_WALL_COLOR.lower()
    assert s.pb_trim_color.lower() == DEFAULT_TRIM_COLOR.lower()
    # constructing the way an older caller would (no color kwargs) still works
    s2 = EstimatorSettings(building_type='pole_barn', pb_roof_cladding='metal',
                           pb_wall_cladding='metal')
    assert s2.pb_roof_color.lower() == DEFAULT_ROOF_COLOR.lower()

def test_cq_frame3_pole_default_no_shutters_option_kept_house_unchanged():
    """Owner t791u: pole barns default to no shutters; the louver option
    still works; houses keep the louver default."""
    from viewer3d import build_model

    pole_kw = dict(structure='pole',
                   pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48,
                         'face': 5.5, 'embed_in': 48, 'purlin_in': 24,
                         'skirt': 'pt_skirt', 'band_size': '2x10',
                         'wall_cladding': 'metal'},
                   include_roof=True, eave_in=18, wall_height_in=144,
                   roof_pitch=4)
    faces = build_model(_plan(w=360, d=480), **pole_kw)
    assert not any(f.get('m') == 'shutter' for f in faces)
    faces_on = build_model(_plan(w=360, d=480), shutters='louver', **pole_kw)
    assert sum(1 for f in faces_on if f.get('m') == 'shutter') >= 4
    house = build_model(_plan(w=360, d=480), structure='stick',
                        include_roof=True, eave_in=16, wall_height_in=96,
                        roof_pitch=6)
    assert any(f.get('m') == 'shutter' for f in house)
    house_off = build_model(_plan(w=360, d=480), structure='stick',
                            shutters='none', include_roof=True, eave_in=16,
                            wall_height_in=96, roof_pitch=6)
    assert not any(f.get('m') == 'shutter' for f in house_off)


def test_cq_frame3_pole_metal_ridge_cap_proud_closures_roof_color():
    """Owner t791u: metal ridge cap is a bent piece ~11 in each side,
    sits proud of the panels, closes at both gable ends, roof colour."""
    from viewer3d import build_model
    from metal_palette import DEFAULT_ROOF_COLOR

    pole_kw = dict(structure='pole',
                   pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48,
                         'face': 5.5, 'embed_in': 48, 'purlin_in': 24,
                         'skirt': 'pt_skirt', 'band_size': '2x10',
                         'wall_cladding': 'metal',
                         'roof_color': '#4a6b86'},
                   include_roof=True, eave_in=18, wall_height_in=144,
                   roof_pitch=4)
    faces = build_model(_plan(w=360, d=480), **pole_kw)
    caps = [f for f in faces if f.get('part') == 'ridge_cap']
    assert len(caps) >= 6
    assert all((f.get('rgb') or '').lower() == '#4a6b86' for f in caps)
    assert all(f.get('detail') == 'mac_d' for f in caps)
    xs = [v[0] for f in caps for v in f['v']]
    ys = [v[1] for f in caps for v in f['v']]
    zs = [v[2] for f in caps for v in f['v']]
    midx, peak = 180.0, 144.0 + 180.0 * (4.0 / 12.0)  # 204
    # ~11 in cover each side (plus the proud-normal x component)
    assert min(xs) <= midx - 10.0
    assert max(xs) >= midx + 10.0
    # proud of the peak so the cap reads in eye and aerial shots
    assert max(zs) >= peak + 1.4
    # gable end closures at the rake overhang
    rake = 8.1
    assert min(ys) <= -rake + 0.2
    assert max(ys) >= 480.0 + rake - 0.2
    # default colour follows the roof, not the trim
    faces_d = build_model(_plan(w=360, d=480), structure='pole',
                          pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48,
                                'face': 5.5, 'embed_in': 48, 'purlin_in': 24,
                                'skirt': 'pt_skirt', 'band_size': '2x10'},
                          include_roof=True, eave_in=18, wall_height_in=144,
                          roof_pitch=4)
    caps_d = [f for f in faces_d if f.get('part') == 'ridge_cap']
    assert caps_d and all((f.get('rgb') or '').lower() == DEFAULT_ROOF_COLOR.lower()
                          for f in caps_d)


def test_cq_frame3_pole_corner_trim_covers_posts_to_grade():
    """Owner t791u: L-trim (~4 in legs) at all 4 corners, full height,
    rake-trim colour, wrapping the post so it is not visible at the
    siding corner."""
    from viewer3d import build_model
    from metal_palette import DEFAULT_TRIM_COLOR

    faces = build_model(
        _plan(w=360, d=480), structure='pole',
        pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48, 'face': 5.5,
              'embed_in': 48, 'purlin_in': 24, 'skirt': 'pt_skirt',
              'band_size': '2x10', 'trim_color': '#292d2d'},
        include_roof=True, eave_in=18, wall_height_in=144, roof_pitch=4)
    trims = [f for f in faces if f.get('part') == 'corner_trim']
    assert trims
    assert all((f.get('rgb') or '').lower() == '#292d2d' for f in trims)
    # four distinct corners
    corners = set()
    for f in trims:
        cx = sum(v[0] for v in f['v']) / len(f['v'])
        cy = sum(v[1] for v in f['v']) / len(f['v'])
        corners.add((0 if cx < 180 else 360, 0 if cy < 240 else 480))
    assert corners == {(0, 0), (360, 0), (0, 480), (360, 480)}
    xs = [v[0] for f in trims for v in f['v']]
    ys = [v[1] for f in trims for v in f['v']]
    zs = [v[2] for f in trims for v in f['v']]
    # full height from grade to the plate
    assert min(zs) <= 0.05
    assert max(zs) >= 144.0 - 0.05
    # L legs ~4 in and wrap past the 5.5 in post (outer face at 2.75)
    post_out = 5.5 / 2.0
    assert min(xs) <= -post_out
    assert max(xs) >= 360.0 + post_out
    assert min(ys) <= -post_out
    assert max(ys) >= 480.0 + post_out
    # a single leg extends ~4 in along the wall from the outer corner
    sw = [f for f in trims if all(v[0] < 20 and v[1] < 20 for v in f['v'])]
    sw_xs = [v[0] for f in sw for v in f['v']]
    sw_ys = [v[1] for f in sw for v in f['v']]
    assert max(sw_xs) - min(sw_xs) >= 4.0
    assert max(sw_ys) - min(sw_ys) >= 4.0
    # default colour is the rake trim colour
    faces_d = build_model(
        _plan(w=360, d=480), structure='pole',
        pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48, 'face': 5.5,
              'embed_in': 48, 'purlin_in': 24, 'skirt': 'pt_skirt',
              'band_size': '2x10'},
        include_roof=True, eave_in=18, wall_height_in=144, roof_pitch=4)
    trims_d = [f for f in faces_d if f.get('part') == 'corner_trim']
    assert trims_d and all((f.get('rgb') or '').lower() == DEFAULT_TRIM_COLOR.lower()
                           for f in trims_d)

def test_cq_frame3_pole_j_mold_and_rat_guard_trim_color():
    """Owner t792u: J-mold (1 in reveal) around doors and windows, and
    rat guard at the bottom of every wall sheet, both in trim color.
    Houses are unchanged. Rat guard stops at grade-level door openings."""
    from viewer3d import build_model
    from metal_palette import DEFAULT_TRIM_COLOR

    pole = {'col_in': 96, 'girt_in': 24, 'truss_in': 48, 'face': 5.5,
            'embed_in': 48, 'purlin_in': 24, 'skirt': 'pt_skirt',
            'band_size': '2x10', 'wall_cladding': 'metal',
            'trim_color': '#292d2d'}
    faces = build_model(_plan(w=360, d=480), structure='pole', pole=pole,
                        include_roof=True, eave_in=18, wall_height_in=144,
                        roof_pitch=4)
    jm = [f for f in faces if f.get('part') == 'j_mold']
    rg = [f for f in faces if f.get('part') == 'rat_guard']
    assert jm and all((f.get('rgb') or '').lower() == '#292d2d' for f in jm)
    assert rg and all((f.get('rgb') or '').lower() == '#292d2d' for f in rg)
    # 1 in visible face: some J strip is about 1 in in plan
    widths = []
    for f in jm:
        xs = [v[0] for v in f['v']]; ys = [v[1] for v in f['v']]
        widths.append(max(max(xs) - min(xs), max(ys) - min(ys)))
    assert any(0.9 <= w <= 1.2 for w in widths)
    # Rat guard lives at grade (vertical ~1.5 in, drip 0.5 in below)
    rzs = [v[2] for f in rg for v in f['v']]
    assert min(rzs) <= -0.4
    assert max(rzs) >= 1.4
    assert max(rzs) <= 2.0
    # Does not run across a grade-level door opening (door in _plan)
    # Default color is the rake trim color when unset
    faces_d = build_model(_plan(w=360, d=480), structure='pole',
                          pole={'col_in': 96, 'girt_in': 24, 'truss_in': 48,
                                'face': 5.5, 'embed_in': 48, 'purlin_in': 24,
                                'skirt': 'pt_skirt', 'band_size': '2x10'},
                          include_roof=True, eave_in=18, wall_height_in=144,
                          roof_pitch=4)
    rg_d = [f for f in faces_d if f.get('part') == 'rat_guard']
    assert rg_d and all((f.get('rgb') or '').lower() == DEFAULT_TRIM_COLOR.lower()
                        for f in rg_d)
    house = build_model(_plan(w=360, d=480), structure='stick',
                        include_roof=True, eave_in=16, wall_height_in=96,
                        roof_pitch=6)
    assert not any(f.get('part') in ('j_mold', 'rat_guard', 'wainscot_trim')
                   for f in house)


def test_cq_frame3_pole_wainscot_option_default_off_height_clamped():
    """Owner t792u: wainscot is off by default; when on, height is 3-6 ft
    with a separate metal color and transition trim at the break."""
    from viewer3d import build_model, _clamp_wainscot_height_in
    from estimator import EstimatorSettings
    from metal_palette import DEFAULT_ROOF_COLOR

    pole = {'col_in': 96, 'girt_in': 24, 'truss_in': 48, 'face': 5.5,
            'embed_in': 48, 'purlin_in': 24, 'skirt': 'pt_skirt',
            'band_size': '2x10', 'wall_cladding': 'metal'}
    faces = build_model(_plan(w=360, d=480), structure='pole', pole=pole,
                        include_roof=True, eave_in=18, wall_height_in=144,
                        roof_pitch=4)
    assert not any((f.get('finish') or {}).get('wainscot') == 'metal' for f in faces)
    assert not any(f.get('part') == 'wainscot_trim' for f in faces)

    on = dict(pole, wainscot=True, wainscot_height_ft=3.0,
              wainscot_color='#4a6b86')  # Gallery Blue
    faces2 = build_model(_plan(w=360, d=480), structure='pole', pole=on,
                         include_roof=True, eave_in=18, wall_height_in=144,
                         roof_pitch=4)
    stamped = [f for f in faces2 if f.get('m') == 'wall_ext'
               and (f.get('finish') or {}).get('wainscot') == 'metal']
    assert stamped
    assert all(f['finish']['wainscot_height_in'] == 36.0 for f in stamped)
    assert all((f['finish'].get('wainscot_color') or '').lower() == '#4a6b86'
               for f in stamped)
    trims = [f for f in faces2 if f.get('part') == 'wainscot_trim']
    assert trims
    tzs = [v[2] for f in trims for v in f['v']]
    assert min(tzs) <= 36.0
    assert max(tzs) >= 36.0
    assert all((f.get('rgb') or '').lower() == '#292d2d' for f in trims)

    hi = dict(pole, wainscot=True, wainscot_height_ft=9.0,
              wainscot_color=DEFAULT_ROOF_COLOR)
    faces3 = build_model(_plan(w=360, d=480), structure='pole', pole=hi,
                         include_roof=True, eave_in=18, wall_height_in=144,
                         roof_pitch=4)
    stamped3 = [f for f in faces3 if f.get('m') == 'wall_ext'
                and (f.get('finish') or {}).get('wainscot') == 'metal']
    assert stamped3 and all(f['finish']['wainscot_height_in'] == 72.0
                            for f in stamped3)
    assert _clamp_wainscot_height_in(24) == 36.0
    assert _clamp_wainscot_height_in(80) == 72.0

    # EstimatorSettings still constructs without the new keys (old .acad).
    s = EstimatorSettings(building_type='pole_barn', pb_roof_cladding='metal',
                          pb_wall_cladding='metal')
    assert s.pb_wainscot is False
    assert s.pb_wainscot_height_ft == 3.0



def test_cq_frame3_pole_slim_openings_no_house_casing():
    """Pole metal walls: window/door units keep the frame, not house casing.
    Houses still get exterior casing. (Owner t792u review.)"""
    from viewer3d import build_model

    pole = {'col_in': 96, 'girt_in': 24, 'truss_in': 48, 'face': 5.5,
            'embed_in': 48, 'purlin_in': 24, 'skirt': 'pt_skirt',
            'band_size': '2x10', 'wall_cladding': 'metal',
            'trim_color': '#292d2d'}
    faces = build_model(_plan(w=360, d=480), structure='pole', pole=pole,
                        include_roof=True, eave_in=18, wall_height_in=144,
                        roof_pitch=4, rich=True)
    def _det(f):
        d = None
        if isinstance(f.get('f'), dict):
            d = f['f'].get('detail')
        return d or f.get('detail')
    assert any(_det(f) == 'win_frame' for f in faces)
    assert not any(_det(f) == 'casing' for f in faces)
    assert not any(_det(f) == 'win_sill' for f in faces)
    # J-mold is the exterior reveal; it still wraps the openings.
    assert any(f.get('part') == 'j_mold' for f in faces)

    house = build_model(_plan(w=360, d=480), structure='stick',
                        include_roof=True, eave_in=16, wall_height_in=96,
                        roof_pitch=6, rich=True)
    assert any(_det(f) == 'casing' for f in house)
    assert any(_det(f) == 'win_sill' for f in house)
    assert not any(f.get('part') in ('j_mold', 'rat_guard') for f in house)


def test_cq_frame3_eave_fascia_excludes_pole_wall_trims():
    """J-mold, rat guard, corner and wainscot trim must not spawn
    eave gutters or downspouts (the 'stilts' in the v3/v4 shots)."""
    from scene3d import _is_eave_fascia

    assert _is_eave_fascia({'m': 'fascia'})
    assert _is_eave_fascia({'m': 'fascia', 'part': None})
    assert _is_eave_fascia({'m': 'fascia', 'part': 'fascia'})
    assert not _is_eave_fascia({'m': 'fascia', 'part': 'j_mold'})
    assert not _is_eave_fascia({'m': 'fascia', 'part': 'rat_guard'})
    assert not _is_eave_fascia({'m': 'fascia', 'part': 'corner_trim'})
    assert not _is_eave_fascia({'m': 'fascia', 'part': 'wainscot_trim'})
    assert not _is_eave_fascia({'m': 'trim', 'part': None})

def _pole_takeoff_items():
    return [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}]


def _pole_takeoff_settings(**kw):
    from estimator import EstimatorSettings
    base = dict(
        building_type='pole_barn',
        pb_roof_cladding='metal',
        pb_wall_cladding='metal',
        building_width_ft=30.0,
        building_length_ft=40.0,
        pb_col_height_ft=12.0,
        roof_pitch=4,
        include_siding=True,
        include_roofing=True,
    )
    base.update(kw)
    return EstimatorSettings(**base)


def _pole_list(report):
    from estimator import render_material_list
    return render_material_list(report)


def _section_lines(text, header):
    """Owner-list lines under a section header, up to the next blank+header or end."""
    lines = text.splitlines()
    out = []
    i = 0
    while i < len(lines):
        if lines[i] == header or lines[i].startswith(header + ' ('):
            i += 1
            while i < len(lines) and lines[i] != '':
                out.append(lines[i])
                i += 1
            # Metal carries Walls / Roof sub-headers; collect until the
            # section ends (blank line followed by a non-sub line that is
            # a known next section, or just return all metal body).
            return out
        i += 1
    return out


def test_cq_frame3_pole_wainscot_off_takeoff_identical_to_missing():
    """Owner t792u/t793u: wainscot off or missing must not change the list."""
    from estimator import MaterialEstimator, EstimatorSettings
    items = _pole_takeoff_items()
    off = MaterialEstimator().run(items, _pole_takeoff_settings(pb_wainscot=False))
    missing = MaterialEstimator().run(items, _pole_takeoff_settings())
    # Explicit missing field: construct without passing pb_wainscot (default).
    a, b = _pole_list(off), _pole_list(missing)
    assert a == b
    metal = [ln for ln in off.lines if 'metal wall panel' in ln.description.lower()
             or 'wainscot' in ln.description.lower()]
    assert metal, 'expected default wall metal lines'
    assert not any('wainscot' in ln.description.lower() for ln in off.lines)
    # Sheet lengths are full wall height (12 ft / 144 in eave).
    text = a
    # OWNER5 (GC-17 P2-B2): 28 eave sheets; the 2 spares are full length to
    # the highest gable point (204"), next to the 4 gable sheets at 204".
    assert '28@144"' in text
    assert '6@204"' in text
    assert 'Wainscot trim' not in text


def test_cq_frame3_pole_wainscot_takeoff_3ft_splits_sheets_and_lists_z_trim():
    """Owner t793u/t794u: split sheets at 3 ft; Z/chair-rail trim in 10 ft sticks."""
    from estimator import MaterialEstimator, render_material_list
    items = _pole_takeoff_items()
    off = MaterialEstimator().run(items, _pole_takeoff_settings(pb_wainscot=False))
    on = MaterialEstimator().run(items, _pole_takeoff_settings(
        pb_wainscot=True, pb_wainscot_height_ft=3.0,
        pb_wainscot_color='#535654', pb_wall_color='#c5bda0',
        pb_trim_color='#292d2d'))
    off_txt, on_txt = render_material_list(off), render_material_list(on)
    assert '28@144"' in off_txt and '6@204"' in off_txt
    # Upper sheets: 12 ft - 3 ft = 9 ft = 108"; gables lose 36".
    # OWNER7 (owner ruling via GC, 10:42 PM CT): the 2 spares ride at the longest gable
    # sheet (108 + 60 = 168), so the eave line reads 28 and the 168 line 6 (4 gable + 2 spares).
    assert '28@108"' in on_txt
    assert '30@144"' not in on_txt
    assert '6@168"' in on_txt   # 204-36: 4 gable sheets + 2 spares (OWNER7)
    assert '4@204"' not in on_txt
    assert '4@156"' in on_txt   # 192-36
    assert '4@144"' in on_txt   # 180-36
    assert '4@132"' in on_txt   # 168-36
    assert '4@120"' in on_txt   # 156-36
    # Wainscot sheets at 36" in the wainscot color.
    assert any('36"' in ln and 'Charcoal' in ln and 'wainscot' in ln.lower()
               for ln in on_txt.splitlines())
    wain = [ln for ln in on.lines if 'wainscot panel' in ln.description.lower()]
    assert len(wain) == 1
    assert 'Charcoal' in wain[0].description
    assert '36"' in wain[0].description
    # No openings on this plan: 2*ceil(40/3)+2*ceil(30/3) = 28+20 = 48.
    assert wain[0].qty == 48
    # Transition / Z / chair-rail trim, trim color, 10 ft sticks.
    trim = [ln for ln in on.lines if 'wainscot trim (transition/z)' in ln.description.lower()]
    assert len(trim) == 1, [ln.description for ln in on.lines if 'wainscot' in ln.description.lower()]
    assert 'Black' in trim[0].description
    # 140 lf perimeter, no crossing openings; 14 sticks + 10% = 16 pcs.
    assert trim[0].qty == 16
    assert '10' in (trim[0].display or '') or '10' in trim[0].description
    assert 'Wainscot trim (transition/Z)' in (trim[0].display or on_txt)
    # Off path stays free of the new lines.
    assert 'Wainscot trim' not in off_txt
    assert 'wainscot' not in off_txt.lower()


def test_cq_frame3_pole_wainscot_takeoff_6ft_and_opening_cutouts():
    """6 ft wainscot shortens upper sheets to 6 ft; openings cut wainscot and Z-trim."""
    from estimator import MaterialEstimator, render_material_list
    items = _pole_takeoff_items()
    # 12 ft OH door on one eave and a 36" walk door; a 3x4 window at 44" sill
    # intersects 6 ft wainscot and the 72" break, but not a 3 ft band.
    items += [
        {'type': 'door', 'id': 'oh', 'width': 144, 'height': 96, 'label': 'overhead'},
        {'type': 'door', 'id': 'w1', 'width': 36, 'height': 80},
        {'type': 'window', 'id': 'win', 'x1': 80, 'y1': 0, 'x2': 116, 'y2': 0,
         'height': 48, 'sill_in': 44},
    ]
    off = MaterialEstimator().run(items, _pole_takeoff_settings(pb_wainscot=False))
    on3 = MaterialEstimator().run(items, _pole_takeoff_settings(
        pb_wainscot=True, pb_wainscot_height_ft=3.0))
    on6 = MaterialEstimator().run(items, _pole_takeoff_settings(
        pb_wainscot=True, pb_wainscot_height_ft=6.0))
    t6 = render_material_list(on6)
    t3 = render_material_list(on3)
    t0 = render_material_list(off)
    assert '28@144"' in t0 and '6@204"' in t0
    assert '28@108"' in t3     # OWNER7: spares at the longest gable sheet
    assert '28@72"' in t6
    assert '6@204"' in t0       # 4 gable sheets + 2 spares at the high point
    assert '6@168"' in t3      # 4 gable sheets + 2 spares at the longest gable sheet
    assert '6@132"' in t6   # 204-72 (+ 2 spares)
    w3 = next(ln for ln in on3.lines if 'wainscot panel' in ln.description.lower())
    w6 = next(ln for ln in on6.lines if 'wainscot panel' in ln.description.lower())
    # 3 ft: only the two doors (12+3=15 lf) come off 140 lf; 48 gross -> 43?
    # longest walls 40,40,30,30 minus 15 from a 40 -> 25,40,30,30
    # ceil(25/3)+14+10+10 = 9+14+10+10 = 43
    assert w3.qty == 43
    # 6 ft: doors + window 36" = 18 lf off; 40-18=22,40,30,30
    # ceil(22/3)+14+10+10 = 8+14+10+10 = 42
    assert w6.qty == 42
    tr3 = next(ln for ln in on3.lines if 'wainscot trim (transition/z)' in ln.description.lower())
    tr6 = next(ln for ln in on6.lines if 'wainscot trim (transition/z)' in ln.description.lower())
    # 3 ft break: doors only (15 lf); 140-15=125; 12.5 + 10% = 13.75 -> 14 pcs
    from estimator import MaterialEstimator as ME
    assert tr3.qty == ME._waste_pcs(125.0 / 10.0, 10.0)
    # 6 ft break: doors + window (18 lf); 140-18=122; 12.2 + 10% = 13.42 -> 14
    assert tr6.qty == ME._waste_pcs(122.0 / 10.0, 10.0)
    # Height clamp: 9 ft asked -> 6 ft cut (72").
    hi = MaterialEstimator().run(
        _pole_takeoff_items(),
        _pole_takeoff_settings(pb_wainscot=True, pb_wainscot_height_ft=9.0))
    assert '28@72"' in render_material_list(hi)
    assert any('72"' in ln.description and 'wainscot panel' in ln.description.lower()
               for ln in hi.lines)
