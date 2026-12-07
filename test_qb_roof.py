# -*- coding: utf-8 -*-
"""
DennCad qb-roof (Nov 29 2026): truss hurricane ties and bracing, stick-built
roof option, and the plan-inch roof hardware schema the 3D viewer calls.

Run:  python -m pytest test_qb_roof.py
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from code_checks_irc import check_stick_roof_framing  # noqa: E402
from estimator import (  # noqa: E402
    CEILING_JOIST_CENTER_BEARING_NOTE, RAFTER_OVERHANG_DEFAULT_FT,
    RAFTER_OVERHANG_UI_INIT_IN, rafter_overhang_from_acad,
    put_rafter_overhang, room_ceiling_combo_state,
    CodeChecker, CodeReport, EstimatorSettings, MaterialEstimator,
    ROOF_FRAMING_NEW_DEFAULT, ROOF_FRAMING_WHEN_MISSING,
    STICK_ROOF_STYLE_NEW_DEFAULT, STICK_ROOF_STYLE_WHEN_MISSING,
    ceiling_joist_stock_ft, ceiling_joists_have_center_bearing,
    normalize_roof_framing, normalize_stick_roof_style,
    put_roof_framing, put_stick_roof_style, roof_framing_from_acad,
    room_ceiling_type, stick_listed_rafter_size, stick_roof_style_from_acad,
    write_ceiling_type,
)
from roof_hardware_data import (  # noqa: E402
    LATERAL_OC_IN, RIDGE_2X8_DEPTH_IN, RIDGE_TYPE_2X8, RIDGE_TYPE_LVL,
    hardware_run_length_in, plumb_cut_depth_in, ridge_needs_engineered,
    gable_lookout_count, ridge_type_for_stick, roof_hardware_points,
    truss_stations_in,
)


def _rect(w_ft, l_ft, label='Main'):
    return [{'type': 'room', 'x': 0, 'y': 0, 'w': w_ft * 12, 'h': l_ft * 12,
             'label': label}]


def _settings(**kw):
    base = dict(include_roof=True, include_roofing=False, include_trim=False,
                include_siding=False, include_walls=False,
                include_substructure=False, include_decking=False,
                include_hardware=False, include_concrete=False,
                include_drywall=False, include_insulation=False,
                include_flooring=False, include_doors_windows=False,
                include_finish=False, include_electrical=False,
                include_plumbing=False, include_hvac=False,
                include_fixtures=False, building_type='building',
                roof_pitch=4, rafter_spacing=16, rafter_overhang_ft=1.5,
                waste_pct=10.0)
    base.update(kw)
    return EstimatorSettings(**base)


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in (ln.category + ' ' + ln.description + ' '
                                 + ln.notes).lower()
                   for s in subs)]


def _descs(rep, *subs):
    return [ln.description for ln in _lines(rep, *subs)]


def _fallback_like(bb, plate_z, pitch, eave_in, stations, along_y=True):
    """Reference layout matching cq-3d5 viewer3d_roof_hw.fallback_roof_hardware."""
    minx, miny, maxx, maxy = (float(v) for v in bb)
    z_plate = float(plate_z)
    z_chord = z_plate + 3.5
    pitch = max(1.0, float(pitch or 4))
    eave = max(0.0, float(eave_in or 0.0))
    stations = [float(s) for s in (stations or [])]
    ties, laterals, diagonals, gable_braces = [], [], [], []
    if len(stations) < 1:
        return {'overhang_in': eave, 'ties': ties, 'laterals': laterals,
                'diagonals': diagonals, 'gable_braces': gable_braces}
    if along_y:
        a0, a1 = minx, maxx
        mid = (minx + maxx) / 2.0
        rise = ((maxx - minx) / 2.0) * (pitch / 12.0)
        for y in stations:
            ties.append({'x': minx, 'y': y, 'z': z_plate})
            ties.append({'x': maxx, 'y': y, 'z': z_plate})

        def span_pt(a, b):
            return a, b
    else:
        a0, a1 = miny, maxy
        mid = (miny + maxy) / 2.0
        rise = ((maxy - miny) / 2.0) * (pitch / 12.0)
        for x in stations:
            ties.append({'x': x, 'y': miny, 'z': z_plate})
            ties.append({'x': x, 'y': maxy, 'z': z_plate})

        def span_pt(a, b):
            return b, a

    y0, y1 = stations[0], stations[-1]
    xs = []
    x = a0 + LATERAL_OC_IN
    while x <= a1 - 18.0:
        xs.append(x)
        x += LATERAL_OC_IN
    if not xs and (a1 - a0) >= 96.0:
        xs.append((a0 + a1) / 2.0)
    for a in xs:
        x1, yA = span_pt(a, y0)
        x2, yB = span_pt(a, y1)
        laterals.append({'x1': x1, 'y1': yA, 'x2': x2, 'y2': yB, 'z': z_chord})
    chain = [a0] + xs + [a1]
    for i in range(len(chain) - 1):
        a, b = chain[i], chain[i + 1]
        if abs(b - a) < 24.0:
            continue
        x1, yA = span_pt(a, y0)
        x2, yB = span_pt(b, y1)
        diagonals.append({'x1': x1, 'y1': yA, 'z1': z_chord,
                          'x2': x2, 'y2': yB, 'z2': z_chord})
    z_peak = z_chord + rise
    if len(stations) >= 2 and rise >= 4.0:
        interior = stations[1]
        gx, gy = span_pt(mid, stations[0])
        ix, iy = span_pt(mid, interior)
        gable_braces.append({'x1': gx, 'y1': gy, 'z1': z_peak,
                             'x2': ix, 'y2': iy, 'z2': z_chord})
        if stations[-1] != stations[0]:
            interior2 = stations[-2]
            gx2, gy2 = span_pt(mid, stations[-1])
            ix2, iy2 = span_pt(mid, interior2)
            gable_braces.append({'x1': gx2, 'y1': gy2, 'z1': z_peak,
                                 'x2': ix2, 'y2': iy2, 'z2': z_chord})
    return {'overhang_in': eave, 'ties': ties, 'laterals': laterals,
            'diagonals': diagonals, 'gable_braces': gable_braces}


def test_schema_matches_viewer_fallback_30x40():
    bb = (0.0, 0.0, 360.0, 480.0)
    stations = truss_stations_in(480.0, 24.0)
    kwargs = dict(bb=bb, plate_z=96.0, pitch=4, eave_in=18.0,
                  stations=stations, along_y=True, spacing_in=24.0)
    got = roof_hardware_points(**kwargs)
    exp = _fallback_like(bb, 96.0, 4, 18.0, stations, True)
    assert list(got)[:5] == ['overhang_in', 'ties', 'laterals', 'diagonals',
                             'gable_braces']
    assert 'ridge_type' not in got
    assert got['overhang_in'] == exp['overhang_in'] == 18.0
    assert got['ties'] == exp['ties']
    assert len(got['ties']) == 2 * 21
    assert got['laterals'] == exp['laterals']
    assert len(got['laterals']) == 2  # 120" and 240" on a 360" span
    assert got['diagonals'] == exp['diagonals']
    assert len(got['diagonals']) == 3
    assert got['gable_braces'] == exp['gable_braces']
    assert len(got['gable_braces']) == 2
    # Types
    assert isinstance(got['overhang_in'], float)
    assert all(set(p) == {'x', 'y', 'z'} for p in got['ties'])
    assert all(set(r) == {'x1', 'y1', 'x2', 'y2', 'z'} for r in got['laterals'])
    assert all(set(r) == {'x1', 'y1', 'z1', 'x2', 'y2', 'z2'}
               for r in got['diagonals'] + got['gable_braces'])


def test_schema_along_x_and_short_span_mid_lateral():
    bb = (0.0, 0.0, 480.0, 96.0)  # 8 ft span along Y
    stations = truss_stations_in(480.0, 24.0)
    got = roof_hardware_points(
        bb=bb, plate_z=0.0, pitch=6, eave_in=12.0, stations=stations,
        along_y=False, spacing_in=24.0)
    exp = _fallback_like(bb, 0.0, 6, 12.0, stations, False)
    # Compare only the required keys; optional eave/barge/lookout keys are
    # extra and must not change the viewer fallback values.
    for k in ('overhang_in', 'ties', 'laterals', 'diagonals', 'gable_braces'):
        assert got[k] == exp[k]
    assert len(got['laterals']) == 1  # mid-span fallback, span == 96"


def test_stick_schema_adds_ridge_type_only():
    bb = (0.0, 0.0, 288.0, 288.0)
    stations = truss_stations_in(288.0, 16.0)
    got = roof_hardware_points(
        bb=bb, plate_z=96.0, pitch=4, eave_in=18.0, stations=stations,
        along_y=True, spacing_in=16.0, roof_framing='stick')
    assert got['laterals'] == [] and got['diagonals'] == [] and got['gable_braces'] == []
    assert len(got['ties']) == 2 * len(stations)
    assert got['ridge_type'] == RIDGE_TYPE_2X8
    vaulted = roof_hardware_points(
        bb=bb, plate_z=96.0, pitch=4, eave_in=18.0, stations=stations,
        along_y=True, spacing_in=16.0, roof_framing='stick',
        cathedral_ceiling=True)
    assert vaulted['ridge_type'] == RIDGE_TYPE_LVL


def test_ridge_type_triggers_plumb_cut_and_cathedral():
    assert plumb_cut_depth_in('2x6', 4) < RIDGE_2X8_DEPTH_IN
    assert plumb_cut_depth_in('2x6', 12) > RIDGE_2X8_DEPTH_IN
    assert not ridge_needs_engineered(4, cathedral=False)
    assert ridge_needs_engineered(4, cathedral=True)
    assert ridge_needs_engineered(12, cathedral=False)
    assert ridge_type_for_stick(4, cathedral=False) == RIDGE_TYPE_2X8
    assert ridge_type_for_stick(12, cathedral=False) == RIDGE_TYPE_LVL
    assert ridge_type_for_stick(4, cathedral=True) == RIDGE_TYPE_LVL


def test_truss_ties_two_per_truss_plus_nails():
    items = _rect(30, 40)
    s = _settings(roof_framing='truss', truss_type='fink', truss_spacing_in=24)
    rep = MaterialEstimator().run(items, s)
    ties = _lines(rep, 'Hurricane tie / truss clip (Simpson H2.5A)')
    assert len(ties) == 1
    # floor(40*12/24)+1 = 21 trusses, 2 ties each
    assert ties[0].qty == 42
    assert '2 per truss' in ties[0].notes
    nails = _lines(rep, 'Teco / connector nails')
    assert nails and nails[0].qty == max(1, math.ceil(42 * 8 / 100))


def test_truss_bracing_stock_and_gable():
    items = _rect(30, 40)
    s = _settings(roof_framing='truss', truss_type='fink', truss_spacing_in=24)
    rep = MaterialEstimator().run(items, s)
    laterals = _lines(rep, 'bottom-chord lateral')
    diags = _lines(rep, 'diagonal truss brace')
    gables = _lines(rep, 'gable brace')
    assert laterals and diags and gables
    for ln in laterals + diags + gables:
        assert '10/12/16' in ln.notes or 'BCSI' in ln.notes
        # stock is 10, 12 or 16, never 8
        assert any(f"× {n}'" in ln.description or f"x {n}'" in ln.description.lower()
                   for n in (10, 12, 16))
        assert "× 8'" not in ln.description
    # Hip: no gable brace
    hip = MaterialEstimator().run(
        items, _settings(roof_framing='truss', truss_type='hip',
                         truss_spacing_in=24))
    assert not _lines(hip, 'gable brace')
    assert _lines(hip, 'bottom-chord lateral')
    assert _lines(hip, 'Hurricane tie / truss clip (Simpson H2.5A)')


def _stick_rep(w, l, **kw):
    return MaterialEstimator().run(
        _rect(w, l), _settings(roof_framing='stick', **kw))


def test_stick_30x40_and_24x24_takeoffs():
    a = _stick_rep(30, 40, roof_pitch=4)
    b = _stick_rep(24, 24, roof_pitch=4)
    # 30x40: (40*12/16 + 1) * 2 = 62 rafters; 24x24: (24*12/16 + 1)*2 = 38
    # 15 ft run @ 16" requires 2x8; 12 ft run stays 2x6.
    ra = _lines(a, '2x8 rafter')
    rb = _lines(b, '2x6 rafter')
    assert ra and ra[0].qty == 62
    assert rb and rb[0].qty == 38
    assert not _lines(a, '2x6 rafter') or all('2x8' in ln.description for ln in _lines(a, 'rafter') if 'barge' not in ln.description.lower() and 'hip' not in ln.description.lower() and 'jack' not in ln.description.lower() and 'ceiling' not in ln.description.lower())
    # 2x8 rafter plumb cut at 4/12 is deeper than a 2x8 ridge, so 30x40 lists LVL.
    assert _lines(a, 'engineered ridge beam (LVL)')
    assert not _lines(a, '2x8 ridge board')
    assert _lines(b, '2x8 ridge board')
    # Each joist line is two 16 ft boards lapped over center (not one
    # 30 ft / 24 ft run nested as 16+12+8). 31 and 19 lines respectively.
    ja = _lines(a, '2x6 ceiling joist')
    jb = _lines(b, '2x6 ceiling joist')
    assert len(ja) == 1 and ja[0].qty == 62 and '16' in ja[0].description
    assert 'two boards lapped over the center bearing' in ja[0].notes
    assert len(jb) == 1 and jb[0].qty == 38 and '14' in jb[0].description  # B3 GC 11:32: 12.25 ft -> 14 ft stock
    # 24x24 (2x6 rafters) still uses fewest purchased feet of 2x8 ridge:
    # 27 lf -> 1-16 + 1-12.
    rb = list(_lines(b, '2x8 ridge board'))
    def _ridge(rep_lines):
        return {(ln.description, ln.qty) for ln in rep_lines}
    assert any('16' in d and q == 1 for d, q in _ridge(rb))
    assert any('12' in d and q == 1 for d, q in _ridge(rb))
    assert sum(q for _d, q in _ridge(rb)) == 2
    assert _lines(a, '2x6 subfascia (gutter board)') or _lines(a, 'gutter board')
    assert _lines(a, '1x6 fascia')
    assert any('gutter board' in (ln.description + ' ' + ln.notes).lower()
               for ln in _lines(a, 'subfascia'))
    assert _lines(a, '2x6 barge rafter') and _lines(a, '2x4 lookout')
    ties_a = _lines(a, 'Hurricane tie (Simpson H2.5A)')
    assert ties_a and ties_a[0].qty == 62
    assert '1 per rafter' in ties_a[0].notes
    # 15 ft run is sized up to 2x8 (table max listed); 12 ft stays 2x6.
    assert not any('R802.4.1(1) requires' in w or 'past Table R802.4.1' in w
                   for w in a.warnings + b.warnings)
    # Bare plans have no center bearing under the joist lap.
    assert any(CEILING_JOIST_CENTER_BEARING_NOTE in w for w in a.warnings)
    assert any(CEILING_JOIST_CENTER_BEARING_NOTE in w for w in b.warnings)
    # B2 F8: the warning cites 2024 IRC R802.5, never TODO or the 2021 edition
    assert any('2024 IRC R802.5' in w for w in a.warnings)
    assert any('2024 IRC R802.5' in w for w in b.warnings)
    assert not any('TODO' in w for w in a.warnings + b.warnings)
    assert not any('2021 IRC' in w for w in a.warnings + b.warnings)


def test_stick_lvl_triggers():
    # (a) plumb cut deeper than 2x8
    steep = _stick_rep(24, 24, roof_pitch=12)
    assert _lines(steep, 'engineered ridge beam (LVL)')
    assert not _lines(steep, '2x8 ridge board')
    assert any('plumb cut' in w.lower() or 'R802.3' in w for w in steep.warnings)
    # (b) cathedral / no joists or ties
    cath = _stick_rep(24, 24, roof_pitch=4, cathedral_ceiling=True)
    assert _lines(cath, 'engineered ridge beam (LVL)')
    assert not _lines(cath, '2x6 ceiling joist')
    assert not _lines(cath, '2x8 ridge board')
    assert any('cathedral' in w.lower() for w in cath.warnings)
    # size is not invented
    desc = _lines(cath, 'engineered ridge beam (LVL)')[0]
    assert 'size by LVL supplier or licensed PE' in desc.notes
    assert '2x10' not in desc.description and '2-ply' not in desc.notes.lower()


def test_code_checks_stick_rows():
    items = _rect(24, 24)
    s = _settings(roof_framing='stick', roof_pitch=12, cathedral_ceiling=False)
    report = CodeReport()
    check_stick_roof_framing(report, items, s)
    elems = [i.element for i in report.issues]
    assert any('R802.3' in e for e in elems)
    s2 = _settings(roof_framing='stick', roof_pitch=4)
    report2 = CodeReport()
    check_stick_roof_framing(report2, items, s2)
    assert any('R802.5' in i.element for i in report2.issues)
    # Truss path adds no stick rows
    report3 = CodeReport()
    check_stick_roof_framing(
        report3, items, _settings(roof_framing='truss', truss_type='fink'))
    assert report3.issues == []


def test_default_truss_takeoff_only_bracing_lines_change():
    """Wren-style truss takeoff: ties unchanged; only bracing lines move."""
    # Reproduce the first wren roof mass: 28 ft span x 40 ft, hip, 6/12, 24"
    items = _rect(28, 40)
    s = _settings(roof_framing='truss', truss_type='hip', roof_pitch=6,
                  truss_spacing_in=24, rafter_overhang_ft=2.0)
    rep = MaterialEstimator().run(items, s)
    ties = _lines(rep, 'Hurricane tie / truss clip (Simpson H2.5A)')
    assert ties and '2 per truss' in ties[0].notes
    # 21 trusses
    assert ties[0].qty == 42
    nails = _lines(rep, 'Teco / connector nails')
    assert nails and nails[0].qty == max(1, math.ceil(42 * 8 / 100))
    # Old continuous-lateral / every-4th wording is gone
    assert not _lines(rep, 'continuous lateral truss bracing')
    assert not _lines(rep, 'diagonal stabilizer brace')
    assert _lines(rep, 'bottom-chord lateral')
    assert _lines(rep, 'diagonal truss brace')
    assert not _lines(rep, 'gable brace')  # hip


def _takeoff_blob(rep):
    return '\n'.join(f'{ln.category}|{ln.description}|{ln.qty!r}|{ln.unit}|{ln.notes}'
                     for ln in rep.lines)


def test_old_acad_without_roof_framing_maps_to_stick_and_matches_d7bd24f():
    """An old .acad has no roof_framing field. At d7bd24f the Roof page and
    EstimatorSettings both defaulted to stick, so a missing field maps to
    stick and the takeoff stays byte-identical to the d7bd24f pin (kyle2
    and garage did not include roof framing, so no bracing-line swap).
    """
    assert ROOF_FRAMING_WHEN_MISSING == 'stick'
    assert normalize_roof_framing(None) == 'stick'
    assert normalize_roof_framing('') == 'stick'
    assert roof_framing_from_acad({}) == 'stick'
    assert roof_framing_from_acad({'version': 1, 'items': [], 'layers': []}) == 'stick'
    assert roof_framing_from_acad({'estimator': {}}) == 'stick'
    assert roof_framing_from_acad({'estimator': {'concrete_supply': 'auto'}}) == 'stick'

    kyle = os.path.join(HERE, 'kyle2.acad')
    assert os.path.isfile(kyle), kyle
    with open(kyle, encoding='utf-8') as fh:
        data = json.load(fh)
    assert 'estimator' not in data and 'roof_framing' not in json.dumps(data)
    framing = roof_framing_from_acad(data)
    assert framing == 'stick'

    # Same constructor d7bd24f used, plus the mapped field (explicit stick).
    items = [dict(i) for i in data['items']]
    s = EstimatorSettings(foundation_type='slab', roof_framing=framing)
    # Class default is still stick, so omitting the field matches too.
    s_default = EstimatorSettings(foundation_type='slab')
    assert s.roof_framing == s_default.roof_framing == 'stick'
    rep = MaterialEstimator().run(items, s)
    blob = _takeoff_blob(rep)
    digest = hashlib.sha256(blob.encode('utf-8')).hexdigest()
    # kyle2_slab PINNED_DIGESTS value is unchanged from d7bd24f
    # (include_roof is False). Inlined so this test does not import the
    # rest of the pin suite.
    assert digest == '7f272301d2472a4aa1d895842ba01b022ed1d0c7152c55037c176c7dcb66fedb'  # OWNER7 GC-check-MERGE-ALLACC fixes (was 2185cda104650a90...); OWNER6 GC-check-OWNER5 fixes (was 97ff2561a5c96644...); B2 cq-fix-b2: one door/window line per size, unit-size + RO note, house category names in the CSV (CP-UI-048/049/050); was 63c1051f1933cf4d...
    assert digest == hashlib.sha256(
        _takeoff_blob(MaterialEstimator().run(items, s_default)).encode('utf-8')
    ).hexdigest()

    # A file that actually records trusses uses truss, not the missing default.
    truss_file = put_roof_framing(dict(data), 'truss')
    assert roof_framing_from_acad(truss_file) == 'truss'


def test_new_drawing_defaults_to_trusses_and_round_trips():
    """A new drawing, the Roof page, and a newly saved file all use Trusses."""
    assert ROOF_FRAMING_NEW_DEFAULT == 'truss'
    assert EstimatorSettings.roof_framing == 'stick'  # missing-field / class default
    # Model + saved file for a new drawing:
    saved = put_roof_framing({'version': 1, 'items': [], 'layers': []},
                             ROOF_FRAMING_NEW_DEFAULT)
    assert saved['estimator']['roof_framing'] == 'truss'
    assert roof_framing_from_acad(saved) == 'truss'
    # Settings built the way the Roof page does for a new drawing.
    s = EstimatorSettings(roof_framing=roof_framing_from_acad(saved))
    assert s.roof_framing == 'truss'
    # Save / load round-trip of stick and truss, including after a JSON dump.
    for value in ('truss', 'stick'):
        data = put_roof_framing({'version': 1, 'items': []}, value)
        raw = json.dumps(data)
        loaded = json.loads(raw)
        assert roof_framing_from_acad(loaded) == value
        s2 = EstimatorSettings(roof_framing=roof_framing_from_acad(loaded))
        assert s2.roof_framing == value
    # Re-saving a loaded old file (no field) must not silently flip to truss
    # unless the caller asks for the new-drawing default.
    old = {'version': 1, 'items': []}
    assert roof_framing_from_acad(old) == 'stick'
    resaved = put_roof_framing(old, roof_framing_from_acad(old))
    assert resaved['estimator']['roof_framing'] == 'stick'



def test_stick_ignores_truss_hip_setting():
    """A leftover Hip truss type must not turn a stick roof into a hip."""
    items = _rect(30, 40)
    leaked = _stick_rep(30, 40, truss_type='hip')
    gable = _stick_rep(30, 40, truss_type='fink', stick_roof_style='gable')
    # Gable takeoff: barges and lookouts, no hip jack / hip rafter lines.
    assert _lines(leaked, '2x6 barge rafter')
    assert _lines(leaked, '2x4 lookout')
    assert not _lines(leaked, 'hip rafter')
    assert not _lines(leaked, 'hip jack')
    # Same lines as an explicit gable, including the full eave+overhang ridge
    # (43 lf), not the hip L-W ridge.
    assert _takeoff_blob(leaked) == _takeoff_blob(gable)
    # 30x40 lists an LVL ridge (2x8 rafter plumb cut exceeds a 2x8 board).
    ridge = _lines(leaked, 'engineered ridge beam (LVL)') or _lines(leaked, '2x8 ridge board')
    assert ridge and all('43 lf ridge' in ln.notes or '43 lf' in ln.notes or '43' in ln.description for ln in ridge)


def test_stick_roof_style_defaults_to_gable_and_round_trips():
    """Gable is the new-drawing and missing-field default; hip persists."""
    assert STICK_ROOF_STYLE_WHEN_MISSING == 'gable'
    assert STICK_ROOF_STYLE_NEW_DEFAULT == 'gable'
    assert EstimatorSettings.stick_roof_style == 'gable'
    assert normalize_stick_roof_style(None) == 'gable'
    assert stick_roof_style_from_acad({}) == 'gable'
    assert stick_roof_style_from_acad({'version': 1, 'items': []}) == 'gable'
    assert stick_roof_style_from_acad({'estimator': {}}) == 'gable'
    # New drawing / save:
    saved = put_stick_roof_style({'version': 1, 'items': []},
                                 STICK_ROOF_STYLE_NEW_DEFAULT)
    assert saved['estimator']['stick_roof_style'] == 'gable'
    assert stick_roof_style_from_acad(saved) == 'gable'
    s = EstimatorSettings(roof_framing='stick',
                          stick_roof_style=stick_roof_style_from_acad(saved))
    assert s.stick_roof_style == 'gable'
    # Save / load round-trip, including after a JSON dump.
    for value in ('gable', 'hip'):
        data = put_stick_roof_style({'version': 1, 'items': []}, value)
        loaded = json.loads(json.dumps(data))
        assert stick_roof_style_from_acad(loaded) == value
        s2 = EstimatorSettings(stick_roof_style=stick_roof_style_from_acad(loaded))
        assert s2.stick_roof_style == value
    # Explicit hip on the stick setting *does* produce a hip (truss type still ignored).
    hip = _stick_rep(30, 40, truss_type='fink', stick_roof_style='hip')
    assert not _lines(hip, '2x6 barge rafter')
    assert not _lines(hip, '2x4 lookout')
    # Re-saving a loaded old file (no field) stays gable.
    old = {'version': 1, 'items': []}
    resaved = put_stick_roof_style(old, stick_roof_style_from_acad(old))
    assert resaved['estimator']['stick_roof_style'] == 'gable'


def test_ceiling_joist_stock_past_16_is_a_note_not_a_size():
    assert ceiling_joist_stock_ft(30) == 16
    assert ceiling_joist_stock_ft(24) == 14  # B3 GC 11:32: 14 ft is stock
    assert ceiling_joist_stock_ft(24, [8, 10, 12, 16]) == 16
    assert ceiling_joist_stock_ft(32) is None  # 16 + 0.25 lap
    # A 36 ft span would have been invented as 18+18 or 16+12+8; it is not.
    # B4b row 8: the ridge runs the long side, so a 36 ft span is 36 x 48;
    # stations are ceil(L/s)+1 (row 7).
    rep = _stick_rep(36, 48, roof_pitch=4)
    js = _lines(rep, '2x6 ceiling joist')
    assert js and js[0].qty == 2 * (math.ceil(48 * 12 / 16 - 1e-9) + 1)
    assert '16' not in js[0].description or 'ceiling joist' == js[0].description
    # No invented 18 ft stock in the description.
    assert all('18' not in ln.description for ln in js)
    assert any('past 16' in w.lower() or 'past 16' in ln.notes
               for ln in js for w in (rep.warnings or [ln.notes]))



def test_truss_roof_has_no_ceiling_joists():
    """A truss roof does not list a separate ceiling-joist takeoff."""
    rep = MaterialEstimator().run(
        _rect(30, 40), _settings(roof_framing='truss', truss_type='fink'))
    assert not _lines(rep, 'ceiling joist')


def test_overhang_default_is_named_constant_and_missing_loads_as_before():
    """1.5 ft is not 1/2/3; it stays the class default so nothing changes."""
    assert RAFTER_OVERHANG_DEFAULT_FT == 1.5
    assert EstimatorSettings.rafter_overhang_ft == RAFTER_OVERHANG_DEFAULT_FT
    # Roof page / new drawings open at 18 in (Custom), not 24 in.
    assert RAFTER_OVERHANG_UI_INIT_IN == 18
    assert RAFTER_OVERHANG_UI_INIT_IN == int(RAFTER_OVERHANG_DEFAULT_FT * 12)
    # An in-memory settings object (pins) is still the class default.
    s = EstimatorSettings()
    assert s.rafter_overhang_ft == 1.5
    # Preset values 1, 2, 3 and a custom 1.5 all survive a settings object.
    for feet in (1.0, 1.5, 2.0, 3.0):
        assert EstimatorSettings(rafter_overhang_ft=feet).rafter_overhang_ft == feet


def test_overhang_persists_in_estimator_blob_and_missing_stays_legacy():
    """Old files with no field keep the legacy 2 ft (24 in) eave; a save
    writes the value; round-trip. (Owner rule: new roofs 1.5 ft only.)"""
    old = {'version': 1, 'items': []}
    assert 'estimator' not in old
    assert rafter_overhang_from_acad(old) == 2.0
    assert rafter_overhang_from_acad({'estimator': {}}) == 2.0
    # Writing 1.5 (a new drawing) and a user-picked 2 ft both round-trip.
    saved = put_rafter_overhang(old, RAFTER_OVERHANG_DEFAULT_FT)
    assert saved['estimator']['rafter_overhang_ft'] == 1.5
    assert rafter_overhang_from_acad(saved) == 1.5
    picked = put_rafter_overhang(saved, 2.0)
    assert rafter_overhang_from_acad(picked) == 2.0
    # Reloading a blob that still has no field keeps the legacy 2 ft.
    assert rafter_overhang_from_acad({'estimator': {'roof_framing': 'truss'}}) == 2.0
    # An in-memory settings object (pins, no file) still defaults to 1.5.
    assert EstimatorSettings().rafter_overhang_ft == 1.5


def test_room_ceiling_combo_state_load_and_visibility():
    """Headless stand-in for the Properties Ceiling combo.

    Selecting a room shows the combo and reads ceiling_type (absent = Flat).
    Selecting a roof (or anything else) hides it. Does not write the field.
    """
    room = {'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Main'}
    vis, val = room_ceiling_combo_state(room)
    assert vis is True and val == 'flat'
    assert 'ceiling_type' not in room  # load must not write
    cath = dict(room, ceiling_type='cathedral')
    vis, val = room_ceiling_combo_state(cath)
    assert vis is True and val == 'cathedral'
    roof = {'type': 'roof', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'pitch': 4}
    vis, val = room_ceiling_combo_state(roof)
    assert vis is False and val == 'flat'
    # After a roof, a room is visible again and still absent=flat.
    vis, val = room_ceiling_combo_state(room)
    assert vis is True and val == 'flat'
    assert room_ceiling_combo_state(None) == (False, 'flat')


def test_stick_rafters_size_up_to_2x8_only():
    assert stick_listed_rafter_size('2x6') == '2x6'
    assert stick_listed_rafter_size('2x8') == '2x8'
    assert stick_listed_rafter_size('2x10') == '2x8'
    assert stick_listed_rafter_size('2x12') == '2x8'
    assert stick_listed_rafter_size('2x12+') == '2x8'
    # A run past 2x8 still lists 2x8 (no invented 2x10) and keeps a PE note.
    # 18 ft @ 16" requires 2x10 (36 ft span: 36 x 48, ridge on the long side).
    wide = _stick_rep(36, 48, roof_pitch=4)
    rafters = [ln for ln in wide.lines
               if '2x8 rafter' in ln.description.lower()
               and 'barge' not in ln.description.lower()]
    assert rafters and all('2x8 rafter' in ln.description for ln in rafters)
    assert all('2x10' not in ln.description and '2x12' not in ln.description
               for ln in rafters)
    assert any('R802.4' in w or '2x10' in w for w in wide.warnings)


def test_ceiling_type_absent_means_flat_and_is_not_written():
    """Old files have no ceiling_type; absent is flat; only cathedral is written."""
    old = {'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Main'}
    assert 'ceiling_type' not in old
    assert room_ceiling_type(old) == 'flat'
    out = write_ceiling_type(dict(old), room_ceiling_type(old))
    assert 'ceiling_type' not in out
    # JSON round-trip of an old file does not grow the field.
    blob = json.loads(json.dumps({'version': 1, 'items': [old]}))
    assert 'ceiling_type' not in blob['items'][0]
    resaved = {'version': 1, 'items': [write_ceiling_type(dict(it),
               room_ceiling_type(it)) for it in blob['items']]}
    assert 'ceiling_type' not in resaved['items'][0]
    # Cathedral is written, and loads back.
    cath = write_ceiling_type(dict(old), 'cathedral')
    assert cath['ceiling_type'] == 'cathedral'
    loaded = json.loads(json.dumps(cath))
    assert room_ceiling_type(loaded) == 'cathedral'
    # Back to flat drops the field.
    assert 'ceiling_type' not in write_ceiling_type(loaded, 'flat')


def test_per_room_cathedral_skips_joists_and_fires_lvl():
    """Joists only for non-cathedral rooms; LVL when rooms under the ridge are cathedral."""
    # Global cathedral still works (existing LVL test). One cathedral room
    # among two: joists only for the flat room; LVL still fires.
    items = [
        {'type': 'room', 'x': 0, 'y': 0, 'w': 288, 'h': 288, 'label': 'Living',
         'ceiling_type': 'cathedral'},
        {'type': 'room', 'x': 288, 'y': 0, 'w': 288, 'h': 288, 'label': 'Bed'},
    ]
    rep = MaterialEstimator().run(items, _settings(roof_framing='stick', roof_pitch=4))
    js = _lines(rep, '2x6 ceiling joist')
    # Only the 24x24 Bed: 19 lines * 2 boards.
    assert js and sum(ln.qty for ln in js) == 38
    assert _lines(rep, 'engineered ridge beam (LVL)')
    # Global flag still suppresses every joist.
    g = _stick_rep(24, 24, roof_pitch=4, cathedral_ceiling=True)
    assert not [ln for ln in g.lines if 'ceiling joist' in ln.description.lower()]
    assert _lines(g, 'engineered ridge beam (LVL)')


def test_ceiling_joists_warn_without_center_bearing():
    """Bare 30x40 warns; a center wall or house Cantilever does not."""
    bare = _stick_rep(30, 40, roof_pitch=4)
    assert any(CEILING_JOIST_CENTER_BEARING_NOTE in w for w in bare.warnings)
    assert any(CEILING_JOIST_CENTER_BEARING_NOTE in (ln.notes or '')
               for ln in _lines(bare, 'ceiling joist'))
    # Center bearing wall under the mid-span lap (x = 15 ft = 180 in).
    items = _rect(30, 40)
    items.append({'type': 'wall', 'x1': 180, 'y1': 0, 'x2': 180, 'y2': 480,
                  'wall_type': 'interior'})
    walled = MaterialEstimator().run(items, _settings(roof_framing='stick', roof_pitch=4))
    assert not any(CEILING_JOIST_CENTER_BEARING_NOTE in w for w in walled.warnings)
    assert all(CEILING_JOIST_CENTER_BEARING_NOTE not in (ln.notes or '')
               for ln in _lines(walled, 'ceiling joist'))
    # House-floor Cantilever (one center beam) when substructure is on a crawl.
    cant = _stick_rep(30, 40, roof_pitch=4, include_substructure=True,
                      foundation_type='concrete_wall')
    assert not any(CEILING_JOIST_CENTER_BEARING_NOTE in w for w in cant.warnings)
    # Code check carries the same sentence.
    report = CodeReport()
    check_stick_roof_framing(report, _rect(30, 40),
                             _settings(roof_framing='stick', include_roof=True))
    texts = ' '.join(f'{i.check} {i.element} {i.required} {i.provided} {getattr(i, "message", "")}'
                     for i in report.issues)
    # The exact owner/GC sentence is on the R802.3.2 row.
    assert any(CEILING_JOIST_CENTER_BEARING_NOTE in (
        getattr(i, 'check', '') + ' ' + getattr(i, 'required', '') + ' ' +
        getattr(i, 'provided', '') + ' ' + getattr(i, 'found', '') + ' ' +
        str(i.__dict__)) for i in report.issues)



if __name__ == '__main__':
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith('test_') and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f'  PASS  {name}')
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f'  FAIL  {name}\n        {exc}')
    print(f'\n  {len(tests) - failed}/{len(tests)} passed')
    sys.exit(1 if failed else 0)

def _opt_keys(got):
    return {k: got[k] for k in ('tail_ends', 'subfascia_runs', 'barge_lines',
                                'lookouts', 'gable_mode')}


def test_schema_optional_keys_gable_and_hip_truss_and_stick():
    """Gable and hip, truss and stick: tuple shapes, counts, hip has no rakes."""
    bb = (0.0, 0.0, 360.0, 480.0)  # 30 ft span, 40 ft eave
    eave = 18.0
    plate = 96.0
    truss_st = truss_stations_in(480.0, 24.0)
    stick_st = truss_stations_in(480.0, 16.0)
    span = 360.0
    want_looks = gable_lookout_count(span, eave, 4)   # OWNER6 (GC P1-S7): 24" along each rake
    assert want_looks == 36

    cases = [
        ('truss-gable', dict(stations=truss_st, spacing_in=24.0,
                             roof_framing='truss'), 'dropped', False),
        ('truss-hip', dict(stations=truss_st, spacing_in=24.0,
                           roof_framing='truss', truss_type='hip'),
         'dropped', True),
        ('stick-gable', dict(stations=stick_st, spacing_in=16.0,
                             roof_framing='stick'), None, False),
        ('stick-hip', dict(stations=stick_st, spacing_in=16.0,
                           roof_framing='stick', stick_roof_style='hip'),
         None, True),
    ]
    for name, kw, mode, hip in cases:
        got = roof_hardware_points(
            bb=bb, plate_z=plate, pitch=4, eave_in=eave, along_y=True, **kw)
        # Required keys stay first and unchanged in type.
        assert list(got)[:5] == ['overhang_in', 'ties', 'laterals',
                                 'diagonals', 'gable_braces']
        assert got['overhang_in'] == eave
        assert got['gable_mode'] is mode
        st = kw['stations']
        assert len(got['tail_ends']) == 2 * len(st)
        assert all(isinstance(p, tuple) and len(p) == 3 for p in got['tail_ends'])
        assert all(p[2] == plate for p in got['tail_ends'])
        n_sub = 4 if hip else 2
        assert len(got['subfascia_runs']) == n_sub, name
        for run in got['subfascia_runs']:
            assert isinstance(run, tuple) and len(run) == 2
            assert all(isinstance(pt, tuple) and len(pt) == 3 for pt in run)
            assert run[0][2] == run[1][2] == plate
        if hip:
            assert got['barge_lines'] == []
            assert got['lookouts'] == []
        else:
            assert len(got['barge_lines']) == 4, name
            for run in got['barge_lines']:
                assert isinstance(run, tuple) and len(run) == 2
                (xe, ye, ze), (xr, yr, zr) = run
                assert ze == plate
                assert zr > ze  # at roof pitch, up to the ridge
            assert len(got['lookouts']) == want_looks, name
            for run in got['lookouts']:
                assert isinstance(run, tuple) and len(run) == 2
                assert all(isinstance(pt, tuple) and len(pt) == 3 for pt in run)
        if not hip:
            # Corners of the eave subfascia meet the barge eave points.
            barge_eaves = {run[0] for run in got['barge_lines']}
            sub_pts = {pt for run in got['subfascia_runs'] for pt in run}
            assert barge_eaves <= sub_pts, name


def test_schema_overhang_keys_cross_check_takeoff_counts():
    """Schema barge / lookout / eave-subfascia counts match the takeoff."""
    # 30x40, 1.5 ft overhang, pitch 4. Span is the short side (30 ft).
    looks_want = gable_lookout_count(30 * 12, 18.0, 4)   # OWNER6: rake rule, as the list
    # Stick gable takeoff.
    stick = _stick_rep(30, 40)
    look_lines = [ln for ln in stick.lines
                  if 'lookout' in ln.description.lower()
                  and 'outrigger' not in ln.description.lower()]
    # B3 GC-A13: lookouts are nested into stock boards; the note keeps the
    # piece count that must match the 3D schema.
    import re as _re
    assert look_lines and int(_re.search(r'(\d+) lookouts', look_lines[0].notes).group(1)) == looks_want
    barge_lines = [ln for ln in stick.lines
                   if 'barge rafter' in ln.description.lower()]
    # Four barges, possibly nested into stock boards: total pieces cover 4 runs.
    assert barge_lines and int(sum(ln.qty for ln in barge_lines)) >= 4
    bb = (0.0, 0.0, 360.0, 480.0)
    st_stick = truss_stations_in(480.0, 16.0)
    spec_s = roof_hardware_points(
        bb=bb, plate_z=0.0, pitch=4, eave_in=18.0, stations=st_stick,
        along_y=True, spacing_in=16.0, roof_framing='stick')
    assert len(spec_s['barge_lines']) == 4
    assert len(spec_s['lookouts']) == looks_want
    assert len(spec_s['subfascia_runs']) == 2
    # Each eave run is building length + 2 * overhang = 40 + 3 = 43 ft.
    def _run_ft(run):
        (x1, y1, _z1), (x2, y2, _z2) = run
        return ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 / 12.0
    assert all(abs(_run_ft(r) - 43.0) < 1e-6 for r in spec_s['subfascia_runs'])

    # Truss gable: same lookout formula (2x4 gable outrigger / lookout).
    truss = MaterialEstimator().run(
        _rect(30, 40), _settings(roof_framing='truss', truss_type='fink',
                                 rafter_overhang_ft=1.5))
    tlook = [ln for ln in truss.lines
             if 'lookout' in ln.description.lower()]
    assert tlook and int(_re.search(r'(\d+) outriggers', tlook[0].notes).group(1)) == looks_want
    st_truss = truss_stations_in(480.0, 24.0)
    spec_t = roof_hardware_points(
        bb=bb, plate_z=0.0, pitch=4, eave_in=18.0, stations=st_truss,
        along_y=True, spacing_in=24.0, roof_framing='truss')
    assert len(spec_t['lookouts']) == looks_want
    assert len(spec_t['barge_lines']) == 4
    assert spec_t['gable_mode'] == 'dropped'

    # Hip: no barges or lookouts in the schema or the takeoff.
    hip = MaterialEstimator().run(
        _rect(30, 40), _settings(roof_framing='truss', truss_type='hip',
                                 rafter_overhang_ft=1.5))
    assert not [ln for ln in hip.lines if 'barge rafter' in ln.description.lower()]
    assert not [ln for ln in hip.lines if 'lookout' in ln.description.lower()]
    spec_h = roof_hardware_points(
        bb=bb, plate_z=0.0, pitch=4, eave_in=18.0, stations=st_truss,
        along_y=True, spacing_in=24.0, roof_framing='truss', truss_type='hip')
    assert spec_h['barge_lines'] == [] and spec_h['lookouts'] == []
    assert len(spec_h['subfascia_runs']) == 4
