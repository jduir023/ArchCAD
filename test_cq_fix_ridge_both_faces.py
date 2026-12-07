# -*- coding: utf-8 -*-
"""Owner ruling (Dec 6 2026, 9:17 PM CT) on the off-centre ridge: BOTH slopes
keep the drawn pitch and the eave heights differ (the short side's eave sits
higher). One shared geometry (roof_hardware_data.gable_roof_geometry) feeds
the takeoff (rafters, sheets, trusses, low-slope check), Code Check and 3D."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest

import viewer3d
from estimator import MaterialEstimator
from roof_hardware_data import gable_roof_geometry
import test_takeoff_accuracy as T
import test_cq_fix_b4f_all_drawings as G
import test_cq_fix_b4g_reardeck_lowslope as B

STICK_B = G.STICK_B
rises = MaterialEstimator._gable_panel_rises_in


def test_centred_gable_sheets_are_unchanged():
    # 28 ft wall, 6/12, ridge in the middle: min(c, span - c) x pitch, the
    # sheet [12, 15] holds the ridge (14 ft)
    r = rises(28.0, 6.0, 3.0)
    assert r[0] == 18 and r[4] == 84 and r[5] == 78 and r[-1] == 6
    assert r == rises(28.0, 6.0, 3.0, 0.5)


def test_off_centre_gable_sheets_follow_each_faces_own_run():
    # ridge at 0.3 of 28 ft = 8.4 ft from the left, drawn 6/12 on both faces:
    # peak 19.6 ft x 0.5 = 9.8 ft above the plate (117.6 in -> 118 in sheet),
    # the left (short) face starts 5.6 ft up (67.2 in), the right is 0 at the end
    r = rises(28.0, 6.0, 3.0, 0.3)
    assert max(r) == 118
    assert r[0] == 86           # sheet [0, 3] tops out at x = 3: 9.8 - 5.4 x .5 = 7.1 ft
    assert r[-1] == 6           # sheet [27, 28] tops out at x = 27: 0.5 ft
    # ridge at 0.7 (19.6 ft): the first sheet is on the long face
    r7 = rises(28.0, 6.0, 3.0, 0.7)
    assert max(r7) == 118 and r7[0] == 18


def test_gable_geometry_peak_and_eave_rise():
    g = gable_roof_geometry(41.0, ridge_at=16 / 41, pitch=4.0, ov1_ft=1.0, ov2_ft=1.0)
    assert g['pitch1'] == pytest.approx(4.0) and g['pitch2'] == pytest.approx(4.0)
    assert g['rise'] * 12 == pytest.approx(100.0)            # 25 ft x 4/12
    assert g['eave_rise1'] * 12 == pytest.approx(36.0)       # (25 - 16) x 4/12
    assert g['eave_rise2'] == pytest.approx(0.0)
    assert g['len1'] == pytest.approx(17.0 * (1 + (4 / 12) ** 2) ** 0.5)
    assert g['len2'] == pytest.approx(26.0 * (1 + (4 / 12) ** 2) ** 0.5)


def _main_piece(ridge_at=0.3, pitch=4):
    est = MaterialEstimator()
    s = T._settings(T._sections(False), **STICK_B)
    lay = est.piece_roof_frame_layout(G.plan_gable_house(40, 28, ridge_at, pitch=pitch), s)
    return [x for x in lay if x['label'] == 'Main'][0], s


def test_piece_layout_carries_each_faces_eave_rise():
    p, _s = _main_piece()
    assert p['pitch1'] == pytest.approx(4.0) and p['pitch2'] == pytest.approx(4.0)
    assert p['rise_in'] == pytest.approx(19.6 * 4.0)               # 19.6 ft x 4/12 = 78.4 in
    assert p['eave_in1'] == pytest.approx((19.6 - 8.4) * 4.0, abs=0.01)   # 44.8 in
    assert p['eave_in2'] == pytest.approx(0.0)


def test_takeoff_rafters_are_cut_to_each_faces_run_at_the_drawn_pitch():
    rep, _s = G.run(G.plan_gable_house(40, 28, 0.3, pitch=4), **STICK_B)
    ov = float(_main_piece()[0]['ov_in']) / 12.0     # the drawn piece's own overhang
    fac = (1 + (4 / 12.0) ** 2) ** 0.5
    want = sorted([(8.4 + ov) * fac, (19.6 + ov) * fac])
    stock = sorted({int(l.description.split('\u00d7')[1].strip().rstrip("'"))
                    for l in rep.lines
                    if l.category == 'Roof Framing' and ' rafter \u00d7' in l.description
                    and 'barge' not in l.description
                    and 'drawn roof piece "Main"' in (l.notes or '')})
    assert len(stock) == 2, stock
    for st, w in zip(stock, want):
        assert w - 1e-6 <= st < w + 2.01, (stock, want)


def test_three_d_roof_holds_the_drawn_pitch_with_unequal_eaves():
    items = G.plan_gable_house(40, 28, 0.3, pitch=4)
    s = T._settings(T._sections(False), **STICK_B)
    faces = viewer3d.build_model([dict(i) for i in items], est_settings=s,
                                 floor_system=s.floor_system,
                                 roof_framing=s.roof_framing, include_roof=True,
                                 roof_style='gable', foundation='footer_block')
    roof = [f for f in faces if f['m'] == 'roof' and max(v[0] for v in f['v']) < 520]
    assert len(roof) == 2
    for f in roof:
        ys = [v[1] for v in f['v']]
        zs = [v[2] for v in f['v']]
        assert (max(zs) - min(zs)) / (max(ys) - min(ys)) == pytest.approx(4 / 12.0, abs=1e-3)
    peak = max(v[2] for f in roof for v in f['v'])
    mins = sorted(min(v[2] for v in f['v']) for f in roof)
    assert peak - 108.0 == pytest.approx(19.6 * 4.0, abs=0.5)
    # the short (low-edge) face's eave is 11.2 ft x 4/12 = 44.8 in. higher
    assert mins[1] - mins[0] == pytest.approx(44.8, abs=0.5)
    # the gable ends close the raised eave: plate, heel (plate + 44.8), peak
    caps = [f for f in faces if f['m'] == 'gable' and max(v[0] for v in f['v']) < 520]
    assert caps
    assert any(abs(v[2] - (108.0 + 44.8)) < 0.5 for f in caps for v in f['v'])


def test_roof_item_peak_and_info_follow_the_long_run():
    from items import RoofItem
    r = RoofItem(672, 492, 4)
    r.plate_in = 216
    r.ridge = 'x'
    r.ridge_at = 192 / 492
    # peak = plate + the longer run (300 in.) x 4/12 = 316 in. (not the 192 in. low edge)
    assert abs(r.peak_inches() - 316) < 0.6
    info = r.info_str()
    assert 'Short-side eave' in info and 'Far slope' not in info
    r.ridge_at = 0.5
    assert abs(r.peak_inches() - (216 + 246 * 4 / 12.0)) < 0.6
    assert 'Short-side eave' not in r.info_str()


def test_kyle2_raised_eave_is_a_taller_wall_nested_into_stock():
    """GC 10:40 PM Dec 6 2026: the 36 in. under kyle2's Upper roof short eave
    is a taller wall, not a separate knee wall. Upper wall at y=108 (56 lf,
    108 in. drawn) is 144 in.: studs cut 139.5 in. from 12 ft stock, its two
    corner posts at 12 ft, plates unchanged, +168 sqft OSB / wrap / siding /
    insulation nested into the regular lines."""
    import json
    from estimator import CodeChecker
    items = [dict(i) for i in json.load(open(B.KYLE2, encoding='utf-8'))['items']]
    rep, s = G.run([dict(i) for i in items], **STICK_B)
    est = MaterialEstimator()
    est._knee_eave_bands = est._raised_eave_bands(items, s)
    lf, area, bands = est._knee_eave_summary()
    assert len(bands) == 1
    assert bands[0]['height_in'] == pytest.approx(36.0)
    assert bands[0]['length_ft'] == pytest.approx(56.0)
    assert area == pytest.approx(168.0)
    # only the floor-2 wall carries the eave; the floor-1 wall on the same line does not
    at108 = [w for w in items if w.get('type') == 'wall' and w['y1'] == 108.0
             and w['y2'] == 108.0 and w['x1'] == 360.0]
    assert sorted(round(est._knee_rise_in_on_wall(w), 6) for w in at108) == [0.0, 36.0]
    # plates are unchanged: same run as the walls, no extra band line
    plates = [l for l in rep.lines if l.category == 'Wall / Rail Framing'
              and 'plate' in l.description]
    assert plates and all('taller wall' not in (l.notes or '')
                          and '544 lf run' in (l.notes or '') for l in plates)
    # studs: 12' stock for the wall (144 - 3 plates x 1.5 = 139.5 in.)
    # (merge: the drawn walls frame as 2x6 on the allacc side, so the 12' line is 2x6)
    s12 = next(l for l in rep.lines if l.category == 'Wall / Rail Framing'
               and l.description == "2x6 stud \u00d7 12'")
    assert '41 field + 6 at exterior corners' in s12.notes   # 2 corners x 3 studs
    assert "studs cut 139.5 in. from 12' stock" in s12.notes
    assert '56 lf wall is 144 in. tall (108 in. + 36 in.' in s12.notes
    # (gable-end studs are their own 8' line, cut to the rake, from the allacc side)
    assert not any('stud' in l.description and "8'" in l.description
                   and 'gable-end' not in l.description
                   for l in rep.lines if l.category == 'Wall / Rail Framing')
    osb = next(l for l in rep.lines if 'OSB wall sheathing' in l.description)
    assert '168 sqft of taller wall' in (osb.notes or '')
    sid = [l for l in rep.lines if l.category == 'Exterior Finish'
           and ('siding' in l.description.lower() or 'Vinyl' in l.description)]
    assert sid and any('168 sqft of taller wall' in (l.notes or '') for l in sid)
    batt = next(l for l in rep.lines if l.description.startswith('Batt insulation'))
    assert '168 sqft of taller wall' in (batt.notes or '')
    wrap = next(l for l in rep.lines if l.description.startswith('Housewrap'))
    assert '168 sqft of taller wall' in (wrap.notes or '')
    # siding corner posts are as tall as the wall at that corner (2 inside corners x 2 stacked)
    inside = next(l for l in rep.lines if l.description.startswith('Inside corner post'))
    assert 'net 4' in inside.notes
    # no knee wall, no trim
    assert not any('knee' in (l.description + (l.notes or '')).lower()
                   for l in rep.lines if l.category in ('Wall / Rail Framing', 'Exterior Finish'))
    # R602.3 stud-height flag: takeoff warning and a Code Check row on that wall
    assert any('past the 10 ft laterally unsupported height' in w and 'R602.3(5)' in w
               and '2x6 bearing studs' in w and 'does not apply' in w
               and '41-50 ft' in w
               for w in rep.warnings)
    assert not any('2x4 bearing studs' in w and 'R602.3(5)' in w for w in rep.warnings)
    assert not any('may follow R602.3.1' in w for w in rep.warnings)
    assert not any('.;' in w for w in rep.warnings)          # one sentence, then the next
    fb = [l for l in rep.lines if 'fireblocking' in l.description]
    assert len(fb) == 1 and fb[0].description == "2x6 fireblocking (mid-height row) × 10'"
    assert int(fb[0].qty) == 6
    assert 'R302.11.1' in (fb[0].notes or '')
    assert not any('2x4 fireblocking' in l.description for l in rep.lines)
    cr = CodeChecker().run([dict(i) for i in items], s)
    row = [i for i in cr.issues if i.element == 'Stud height R602.3(5)'
           and 'raised short-side eave' in i.location]
    assert len(row) == 1 and row[0].severity == 'WARN'
    assert '144 in. tall' in row[0].check and '139.5 in.' in row[0].check
    assert 'supplier or PE' in row[0].check
    assert '10 ft for 2x4 and 2x6' in row[0].check
    assert 'does not apply' in row[0].check and '41-50 ft' in row[0].check


def test_centred_ridge_has_no_taller_wall():
    items = G.plan_gable_house(40, 28, 0.5, pitch=4)
    s = T._settings(T._sections(False), **STICK_B)
    est = MaterialEstimator()
    bands = est._raised_eave_bands(items, s)
    assert bands == []
    rep, _s = G.run(items, **STICK_B)
    assert not any('taller wall' in (l.notes or '') for l in rep.lines)


def _kyle2_items():
    import json
    return [dict(i) for i in json.load(open(B.KYLE2, encoding='utf-8'))['items']]


def _tops_on_wall_y108(faces):
    """{stud top z: count} for the studs drawn on the story-2 wall line y = 108."""
    tops = {}
    for f in faces:
        if f['m'] != 'stud':
            continue
        zs = [v[2] for v in f['v']]
        if max(zs) - min(zs) > 0.01:
            continue
        xs = [v[0] for v in f['v']]
        ys = [v[1] for v in f['v']]
        if 100 <= min(ys) <= 116 and 100 <= max(ys) <= 116 \
                and 355 <= min(xs) and max(xs) <= 1040:
            tops.setdefault(round(zs[0], 1), set()).add(
                tuple(round(c, 1) for c in (min(xs), min(ys), max(xs), max(ys))))
    return {z: len(v) for z, v in tops.items()}


@pytest.mark.parametrize('preset', ['A', 'B', 'C'])
def test_kyle2_taller_wall_3d_and_list_share_one_raised_wall(preset):
    """Wren gate 4 (b7d8849): the list framed 12 ft studs (139.5 in.) on the 56 lf
    wall under the raised eave on B and C, but 3D drew story-height studs and left
    36 in. unframed, and preset A (hip trusses) had the eave in 3D with no taller-wall
    list line. Both now read MaterialEstimator.raised_wall_rises."""
    from estimator import CodeChecker
    items = _kyle2_items()
    kw = G.PRESETS[preset]
    rep, s = G.run([dict(i) for i in items], **kw)
    # list: 41 field + 6 corner studs (+10% waste = 52) at 12 ft, cut 139.5 in.
    # merge: drawn exterior walls frame as 2x6, same cut and count
    s12 = next(l for l in rep.lines if l.description == "2x6 stud \u00d7 12'")
    assert s12.qty == 52 and '41 field + 6 at exterior corners' in s12.notes
    assert "studs cut 139.5 in. from 12' stock" in s12.notes
    assert any('past the 10 ft laterally unsupported height' in w and 'R602.3(5)' in w
               for w in rep.warnings)
    assert [l.description for l in rep.lines if '168 sqft of taller wall' in (l.notes or '')]
    cr = CodeChecker().run([dict(i) for i in items], s)
    row = [i for i in cr.issues if i.element == 'Stud height R602.3(5)'
           and 'raised short-side eave' in i.location]
    assert len(row) == 1 and row[0].severity == 'WARN'
    # 3D: the same wall, drawn 144 in. tall with 139.5 in. studs (z 109.5 to 249);
    # the 8 shorter studs are the two story-2 side walls' 108 in. corner studs
    faces = viewer3d.build_model(
        [dict(i) for i in items], est_settings=s, floor_system=s.floor_system,
        roof_framing=s.roof_framing, include_roof=True,
        roof_style='hip' if kw.get('roof_framing') == 'stick' else 'gable',
        foundation='footer_block')
    tops = _tops_on_wall_y108(faces)
    assert tops.get(249.0) == 47            # 41 field + 6 corner = the list's 47 before waste
    assert tops.get(213.0) == 8             # side-wall corner studs, 108 in. walls
    assert 249.0 - 109.5 == 139.5           # the list's cut length
    # the wall skin reaches the heel and no separate flat eave panel is drawn
    wall_top = max(max(v[2] for v in f['v']) for f in faces
                   if f['m'] == 'wall_ext' and all(abs(v[1] - 108) < 4 for v in f['v']))
    assert wall_top == pytest.approx(252.0)
    assert not [f for f in faces if f['m'] == 'gable'
                and all(abs(v[1] - 108) < 1 for v in f['v'])
                and max(v[2] for v in f['v']) > 200]


def test_centred_ridge_3d_wall_stays_story_height():
    items = G.plan_gable_house(40, 28, 0.5, pitch=4)
    s = T._settings(T._sections(False), **STICK_B)
    assert MaterialEstimator().raised_wall_rises(items, s) == {}
    faces = viewer3d.build_model(
        [dict(i) for i in items], est_settings=s, floor_system=s.floor_system,
        roof_framing=s.roof_framing, include_roof=True, roof_style='hip',
        foundation='footer_block')
    zs = [max(v[2] for v in f['v']) for f in faces if f['m'] == 'wall_ext']
    assert zs and max(zs) == pytest.approx(108.0)


def test_ridge_drawn_past_the_piece_has_no_raised_eave():
    """The indent preset's 56x9 front piece has its ridge past the piece
    (ridge_at 300/108): one slope into the taller wall, as 3D draws it. Only
    the Upper roof's short-side eave is a taller wall (36 in.)."""
    items = _kyle2_items()
    front = next(d for d in items if d.get('type') == 'roof'
                 and abs(float(d['y'])) < 1 and abs(float(d['h']) - 108) < 1
                 and abs(float(d['x']) - 360) < 1)
    front.update({'ridge': 'x', 'ridge_at': 300 / 108.0, 'pitch': 4})
    s = T._settings(T._sections(False), **STICK_B)
    bands = MaterialEstimator()._raised_eave_bands(items, s)
    assert [(b['label'], round(b['height_in'], 1)) for b in bands] == [('Upper roof', 36.0)]
    rises = MaterialEstimator().raised_wall_rises(items, s)
    assert sorted(round(v, 1) for v in rises.values()) == [36.0]
