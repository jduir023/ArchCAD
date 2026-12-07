# -*- coding: utf-8 -*-
"""
DennCad round 3 (items 1 and 2) — walls from the rooms, rafters from the
drawn roof, hip-roof truss names, and the list header's real footprint.

Wren's int-r2 walk of 4b90405: on the drawing path the wall trades were built
from the few drawn wall segments (32 sheathing sheets, 168 sf insulation) and
on the entered path from boxes (102 sheets, +15%). Hand: ~89 sheets and
~2,100 sf. Rafters read "provided 2x12" for 13.5' and 11' runs, the hip roof
listed "End wall trusses", and the header said "52x66" (the box around
everything drawn) for a 28x40 house with a 24x24 garage.

Run:  python test_r3_walls_roof_header.py   (or: python -m pytest test_r3_walls_roof_header.py)
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from estimator import (EstimatorSettings, MaterialEstimator,  # noqa: E402
                       describe_estimate, describe_footprint)
import test_takeoff_accuracy as T  # noqa: E402


def _walls_only(**kw):
    base = {k: False for k in EstimatorSettings.__dataclass_fields__
            if k.startswith('include_')}
    base.update(include_walls=True, include_drywall=True, include_insulation=True,
                waste_pct=0, ceiling_ht_ft=8, num_stories=1,
                building_type='building')
    base.update(kw)
    return EstimatorSettings(**base)


def _sf(rep, *subs):
    ln = T._first(rep, *subs)
    assert ln is not None, subs
    sf = float(re.match(r'(\d+) sqft', ln.notes).group(1))
    # r4 item 5: wall sheathing also covers the rim band (same band as the
    # siding). These checks are about the wall outline, so take it back out.
    band = re.search(r'includes (\d+) sqft rim band', ln.notes)
    return sf - (float(band.group(1)) if band else 0.0)


TWO_ROOMS = [
    {'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 240, 'label': 'Living'},
    {'type': 'room', 'x': 240, 'y': 0, 'w': 240, 'h': 240, 'label': 'Bedroom'},
]
STUB = [{'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 120, 'y2': 0}]


def _studs_with_jacks(rep):
    # port1h: the jacks cut to length are on the cripple and jack lines; the
    # hand counts below are all studs, so add them back (+ 10%).
    import math
    cut = sum(int(c.qty) for c in rep.cut_lines if 'jack stud' in c.description)
    return T._q(rep, 'stud ×') + math.ceil(cut * 1.1)


def _wall_keys(rep):
    return {
        'wall_drywall_sheets': T._q(rep, 'drywall walls'),
        'studs': _studs_with_jacks(rep),
        'plate_pcs': T._q(rep, 'plate ×'),
    }


# ── Item 1: walls come from the rooms ────────────────────────────────────────

def test_one_drawn_stub_still_gets_the_whole_room_outline():
    # Two 20x20 rooms side by side and a single 10' wall drawn: the walls are
    # the 40x20 outline (120 lf) plus the shared 20' partition, not the stub.
    rep = MaterialEstimator().run([dict(i) for i in TWO_ROOMS + STUB], _walls_only())
    assert _sf(rep, 'osb wall sheathing') == 1005   # OWNER6 (GC): OSB covers the plates too (was 120 * 8)
    assert _sf(rep, 'batt insulation', 'r-13') == 120 * 8


def test_shared_partition_is_counted_once_with_two_faces():
    rep = MaterialEstimator().run([dict(i) for i in TWO_ROOMS + STUB], _walls_only())
    # exterior 120 lf x 8 one face + the 20' shared wall x 8 two faces
    assert _sf(rep, 'drywall walls') == 120 * 8 + 20 * 8 * 2


def test_walls_only_plan_keeps_its_drawn_walls():
    walls = [{'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 480, 'y2': 0},
             {'type': 'wall', 'x1': 480, 'y1': 0, 'x2': 480, 'y2': 360},
             {'type': 'wall', 'x1': 480, 'y1': 360, 'x2': 0, 'y2': 360},
             {'type': 'wall', 'x1': 0, 'y1': 360, 'x2': 0, 'y2': 0}]
    rep = MaterialEstimator().run(walls, _walls_only())
    assert _sf(rep, 'osb wall sheathing') == 1173   # OWNER6 (GC): OSB covers the plates too (was 140 * 8)


def test_entered_rows_add_a_partition_allowance_to_drywall_only():
    s = _walls_only(building_sections=[{'label': 'Main', 'width_ft': 40,
                                        'length_ft': 20}])
    rep = MaterialEstimator().run([], s)
    assert _sf(rep, 'osb wall sheathing') == 1005   # OWNER6 (GC): OSB covers the plates too (was 120 * 8)
    assert _sf(rep, 'batt insulation', 'r-13') == 120 * 8
    # 0.10 lf of partition per sf of floor: 80 lf x 8 ft x 2 faces
    assert _sf(rep, 'drywall walls') == 120 * 8 + 80 * 8 * 2


def test_wren_sheathing_and_insulation_within_10pct_on_both_paths():
    for path, rep in (('drawing', T.drawing_report()),
                      ('entered', T.entered_report(True)),
                      ('entered untagged', T.entered_report(False))):
        k = T.key_lines(rep)
        assert abs(T.off_pct(k['wall_sheathing_sheets'], 100)) <= 10, (path, k)
        assert abs(T.off_pct(k['wall_insulation_sf'], 2100)) <= 10, (path, k)


def test_drawing_and_entered_wall_framing_agree():
    d = _wall_keys(T.drawing_report())
    e = _wall_keys(T.entered_report(True))
    # qb-r10 item 11: the drawing leaves 8 bad openings unframed (24 kings
    # + 22 jacks - 12 field studs they had replaced = 34, + 10% = 38 studs);
    # the entered rows still frame all 19 openings.
    # qb-r12: jacks are max(R602.7(1) NJ, the r10 row). qb-r13: the entered
    # path splits unplaced openings by entered wall length and applies NJ
    # only to the exterior share: 643 - 575 = 68 (was 85 when every opening
    # was treated as exterior).
    # OWNER7 (GC re-check): kings/jacks and wall-T studs are counted as drawn, so
    # the entered path (603) is within 5 studs of the drawing (598).
    gap = {'studs': 5}
    for key in d:
        assert abs(d[key] - (e[key] - gap.get(key, 0))) <= 0.05 * d[key], (key, d[key], e[key])


def test_wall_framing_near_an_itemized_count_of_the_walls():
    # Not Wren's numbers: QB's own count of the same walls. Ext 112 + 132 lf,
    # garage 72, house-garage 24, partitions 73 + 100 = 513 lf at 8 ft.
    # Studs: drawing 522 + 10% = 575 after qb-r12 NJ jacks (was 564 on the
    # r10 row alone). Plates 513 x 3 / 16' + 10% = 106 pcs; wall drywall
    # ~158 sheets after openings. Entered frames all 19 openings, 643 studs
    # after qb-r13 (NJ only on exterior openings).
    hand = {'plate_pcs': 106, 'wall_drywall_sheets': 158}
    for rep, studs in ((T.drawing_report(), 575), (T.entered_report(True), 643)):
        k = _wall_keys(rep)
        assert abs(T.off_pct(k['studs'], studs)) <= 10, ('studs', k['studs'], studs)
        for key, want in hand.items():
            assert abs(T.off_pct(k[key], want)) <= 10, (key, k[key], want)


# ── Item 2: rafters, hip names, header ───────────────────────────────────────

def _stick():
    s = T._settings(T._sections(False), roof_framing='stick')
    return MaterialEstimator().run([dict(i) for i in T.WREN_HOUSE], s)


def test_stick_rafters_are_sized_from_the_drawn_roof_runs():
    # r4 item 4: Wren's roof is a hip, so the hips (one size deeper) and the
    # jacks are their own lines; the commons are sized from the drawn runs.
    rafters = [ln for ln in _stick().lines if 'rafter ×' in ln.description.lower()
               and 'hip' not in ln.description.lower()
               and 'jack' not in ln.description.lower()]
    assert rafters
    assert all(ln.description.startswith('2x6 ') for ln in rafters), \
        [ln.description for ln in rafters]
    notes = ' '.join(ln.notes for ln in rafters)
    assert '13.5 ft run' in notes and '11.0 ft run' in notes, notes


def test_hip_roof_has_hip_girders_not_gable_ends():
    rep = T.drawing_report()
    descs = [ln.description.lower() for ln in rep.lines]
    assert not any('gable-end' in d or 'end wall truss' in d for d in descs)
    girders = [ln for ln in rep.lines if 'hip girder roof truss' in ln.description.lower()]
    assert sorted(int(ln.qty) for ln in girders) == [2, 2]
    jacks = [ln for ln in rep.lines if 'hip jack / step-down set' in ln.description.lower()]
    assert sorted(int(ln.qty) for ln in jacks) == [2, 2]
    assert all(ln.unit == 'set' for ln in jacks)
    # Prince's checker counts 'roof truss' / 'gable-end truss' lines: still 34.
    assert T.key_lines(rep)['roof_trusses'] == 34


def test_gable_roof_keeps_gable_end_trusses():
    s = T._settings(T._sections(False), truss_type='common')
    rep = MaterialEstimator().run([dict(i) for i in T.WREN_HOUSE], s)
    descs = [ln.description.lower() for ln in rep.lines]
    assert sum('gable-end truss' in d for d in descs) == 2
    assert not any('hip girder' in d or 'hip jack' in d for d in descs)
    assert T.key_lines(rep)['roof_trusses'] == 34


def test_hip_lines_on_the_owner_list():
    text = T.drawing_report().render_list().split('\n')
    for want in ("2-28' 6/12 hip girder trusses", "2-28' 6/12 hip jack/step-down sets",
                 "2-24' 6/12 hip girder trusses", "2-24' 6/12 hip jack/step-down sets"):
        assert want in text, want
    assert not any('end wall trusses' in ln for ln in text)


def test_header_names_the_real_footprint():
    rooms = [dict(i) for i in T.WREN_HOUSE]
    fp = describe_footprint(rooms, 'two-story house')
    assert fp == '28x40 two-story house + 24x24 garage', fp
    line = describe_estimate(52, 66, 'two-story house', 9, 10, footprint=fp)
    assert line.startswith('28x40 two-story house + 24x24 garage'), line
    assert '52x66' not in line
    # Without a footprint the old box text is unchanged.
    assert describe_estimate(52, 66, 'two-story house', 9, 10).startswith(
        '52x66 two-story house')


def test_header_for_an_l_shaped_house_reads_area_and_outline():
    rooms = [{'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 240, 'label': 'Main'},
             {'type': 'room', 'x': 0, 'y': 240, 'w': 240, 'h': 240, 'label': 'Bedroom'}]
    assert describe_footprint(rooms, 'house') == '1,200 sf house (40x40 outline)'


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
            print(f'  FAIL  {name}\n        {exc!r}')
    print(f'\n  {len(tests) - failed}/{len(tests)} passed')
    sys.exit(1 if failed else 0)
