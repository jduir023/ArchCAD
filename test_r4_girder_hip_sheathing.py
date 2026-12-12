# -*- coding: utf-8 -*-
"""
DennCad round 4 (CQ, Nov 27 2026 11:23 PM) on top of int-r4 d4c1fe0.

1) '768-snap tie' printed with no unit or space.
2) The 2-ply girder printed on two loose lines (2-2x10x8, 4-2x10x16).
3) House floor lines follow the Cantilever section header (cq-gc1).
4) A stick-framed hip roof took off gable members (full ridge board, no
   hips, no jacks).
5) Wall sheathing left out the rim band the siding counts.

Run:  python test_r4_girder_hip_sheathing.py   (or: python -m pytest test_r4_girder_hip_sheathing.py)
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from estimator import EstimatorSettings, MaterialEstimator  # noqa: E402
import test_takeoff_accuracy as T  # noqa: E402

_CACHE = {}


def wren():
    if 'w' not in _CACHE:
        with open(T.ACAD, encoding='utf-8') as fh:
            items = json.load(fh)['items']
        _CACHE['w'] = MaterialEstimator().run(items, T._settings(T._sections(False)))
    return _CACHE['w']


def stick():
    if 's' not in _CACHE:
        s = T._settings(T._sections(False), roof_framing='stick')
        _CACHE['s'] = MaterialEstimator().run([dict(i) for i in T.WREN_HOUSE], s)
    return _CACHE['s']


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(x.lower() in ln.description.lower() for x in subs)]


def _block(text, header):
    for chunk in text.split('\n\n'):
        lines = chunk.split('\n')
        if any(l.startswith(header) for l in lines[:2]):
            return lines
    return []


# ── 1: snap ties ─────────────────────────────────────────────────────────────

def test_snap_ties_have_a_unit_and_spacing():
    text = wren().render_list()
    assert '\n460 snap ties 8" wall\n' in text     # r5: 12" x 24" layout
    assert '460-snap' not in text
    ln = _lines(wren(), 'snap tie')[0]
    assert ln.unit == 'each' and ln.category == 'Concrete & Footings'


# ── 2 + 3: one girder group, named girder in the report too ─────────────────

def test_house_girder_is_one_group_named_girder():
    rep = wren()
    descs = [ln.description.lower() for ln in rep.lines]
    house = [d for d in descs if 'hip girder' not in d
             and 'with the girder' not in d]
    assert any('cantilever' in d for d in house)
    assert not any('girder' in d for d in house), \
        [d for d in house if 'girder' in d]
    # qb-gc3 owner default A: 3-ply 2x10 with posts every 8 ft (Table
    # R602.7(2) max 7'-7" at the 28 ft table width: a code warning, kept).
    g = _lines(rep, '3-ply 2x10 cantilever')
    assert sorted((ln.description, int(ln.qty)) for ln in g) == [
        ("3-ply 2x10 cantilever × 10'", 3), ("3-ply 2x10 cantilever × 16'", 6)]    # UX2-4a: 7.58 ft posts
    assert len({ln.subsection for ln in g}) == 1
    # r5 item 9 / r6 item 3: plain Floor header (no girder parenthetical);
    # Girder and Joists and subfloor are plain sub-headers, Metal style.
    text = rep.render_list()
    assert "\nFloor\n\nCantilever\n" in text, text
    assert 'Floor (' not in text
    floor = _block(text, 'Cantilever')
    assert floor[1:5] == ['3-2x10x10 3-ply cantilever', '6-2x10x16 3-ply cantilever',
                          '3-2x10x14 blocking at cantilever', '7-6x6x8 treated post'], floor  # B3 GC 11:32: 14 ft stock  # qb-r9: deck posts off; B3 GC-A13 nesting, GC-A31 6x6 PT
    assert '\n\nJoists and subfloor\n' in text
    assert _lines(rep, 'blocking at cantilever') and _lines(rep, 'nails (cantilever plies)')


def test_deck_and_porch_keep_the_cantilever_beam():
    for bt in ('deck', 'porch'):
        r = MaterialEstimator().run([], EstimatorSettings(
            building_type=bt, waste_pct=0,
            building_sections=[{'label': 'M', 'width_ft': 12, 'length_ft': 37}]))
        assert _lines(r, 'cantilever beam'), bt
        assert not _lines(r, 'girder'), bt


# ── 4: stick-framed hip roof ─────────────────────────────────────────────────

def test_stick_hip_roof_has_hips_jacks_and_a_short_ridge():
    rep = stick()
    hips = _lines(rep, 'hip rafter')
    assert sorted((ln.description, int(ln.qty)) for ln in hips) == [
        ("2x8 hip rafter × 20'", 4), ("2x8 hip rafter × 24'", 4)]
    # r5 item 10: the drawn roof outlines. House roof 27x38: ridge 11 ft
    # (one 12' board). Garage roof 22x23: a 1 ft ridge (one 8' board).
    ridge = _lines(rep, 'ridge board')
    assert sorted((ln.description, int(ln.qty)) for ln in ridge) == [
        ("2x8 ridge board × 12'", 1), ("2x8 ridge board × 8'", 1)]
    # Jacks: 16" o.c. from each corner, both sides of each of 4 hips.
    # House run 13.5 ft -> 10 per side (80); garage run 11 ft -> 8 per side (64).
    jacks = _lines(rep, 'jack rafter')
    assert all(ln.description.startswith('2x6 jack rafter') for ln in jacks)
    jnotes = ' '.join(ln.notes for ln in jacks)
    assert '80 jacks: 10 per side' in jnotes and '64 jacks: 8 per side' in jnotes, jnotes
    total = sum(int(ln.qty) for ln in jacks)
    assert 144 * 1.1 <= total <= 144 * 1.1 + len(jacks), total   # +10% waste per stock
    # Commons: 9 each side along the 11 ft ridge + 2 kings (was 22 on the
    # 28x40 walls); garage 1 each side + 2 kings.
    commons = [ln for ln in _lines(rep, 'rafter ×')
               if 'hip' not in ln.description and 'jack' not in ln.description]
    notes = ' '.join(ln.notes for ln in commons)
    # B3 (GC B4-7): stations ceil(L/s)+1: 10 a side + 2 kings = 22; the
    # garage's 1 ft ridge is 2 a side + 2 kings = 6.
    assert '22 commons' in notes and '6 commons' in notes, notes
    assert 'L 38 - W 27' in ' '.join(ln.notes for ln in ridge)
    assert not _lines(rep, 'outrigger')


def test_gable_stick_roof_is_unchanged():
    # Owner 2x8 rafter cap plus LVL ridge when the plumb cut is over
    # 7.25" (f6c919d). A 40x30 shop at 6/12 and 16" o.c. lists 2x8
    # rafters and an engineered LVL ridge, not a 2x10 ridge board.
    r = MaterialEstimator().run(
        [{'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'label': 'Shop'}],
        EstimatorSettings(building_type='building', roof_framing='stick',
                          include_roof=True, roof_pitch=6, waste_pct=0))
    assert not _lines(r, 'hip rafter') and not _lines(r, 'jack rafter')
    assert not _lines(r, 'ridge board')
    lvl = _lines(r, 'engineered ridge beam')
    assert lvl and all('lvl' in ln.description.lower() for ln in lvl)
    ov = EstimatorSettings().rafter_overhang_ft
    # B4b row 8: the ridge runs the 40 ft side; 40 ft + both overhangs
    # (43 lf at the 1.5 ft default; was 33 with the ridge on the short side).
    want = 40 + 2 * ov
    assert abs(want - 43) < 0.01, want
    # GC-check-INTEG roof-on #3: the 43 lf ridge is listed as supplier LVL
    # lengths (2 x 22 ft), spliced only over a post or bearing wall.
    assert [(ln.description, ln.qty) for ln in lvl] == [
        ("engineered ridge beam (LVL) × 22'", 2)], [
        (ln.description, ln.qty) for ln in lvl]
    assert all('43 lf ridge' in (ln.notes or '') for ln in lvl)
    assert all('spliced only over a post or bearing' in (ln.notes or '')
               for ln in lvl)
    assert all('size by LVL supplier or licensed PE' in (ln.notes or '')
               for ln in lvl)
    assert any('7.25' in (ln.notes or '') for ln in lvl)
    commons = [ln for ln in _lines(r, 'rafter ×')
               if 'hip' not in ln.description.lower()
               and 'barge' not in ln.description.lower()
               and 'jack' not in ln.description.lower()]
    assert commons and all(ln.description.startswith('2x8 rafter') for ln in commons)


def test_drawn_roof_piece_with_a_set_ridge_stays_gable():
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'label': 'Shop'},
             {'type': 'roof', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'ridge': 'x',
              'pitch': 6}]
    r = MaterialEstimator().run(items, EstimatorSettings(
        building_type='building', roof_framing='stick', include_roof=True,
        roof_pitch=6, waste_pct=0))
    assert not _lines(r, 'hip rafter')
    plain = [dict(items[0]), {k: v for k, v in items[1].items() if k != 'ridge'}]
    r2 = MaterialEstimator().run(plain, EstimatorSettings(
        building_type='building', roof_framing='stick', include_roof=True,
        roof_pitch=6, waste_pct=0))
    assert _lines(r2, 'hip rafter'), 'a plain roof piece opens as a hip in 3D'


# ── 5: wall sheathing covers the rim band, same as the siding ───────────────

def _band(ln):
    m = re.search(r'includes (\d+) sqft rim band', ln.notes or '')
    return int(m.group(1)) if m else 0


def test_wall_sheathing_includes_the_siding_band():
    for name, rep in (('drawing', T.drawing_report()),
                      ('entered', T.entered_report(True))):
        sh = _lines(rep, 'osb wall sheathing')[0]
        sd = _lines(rep, 'vinyl siding')[0]
        assert _band(sh) > 0 and _band(sh) == _band(sd), (name, sh.notes, sd.notes)
        k = T.key_lines(rep)
        assert abs(T.off_pct(k['wall_sheathing_sheets'], 100)) <= 10, (name, k)
    assert T.key_lines(T.drawing_report())['wall_sheathing_sheets'] == 100   # OWNER7: OSB 100 (GC re-check)


def test_single_story_slab_has_no_band():
    r = MaterialEstimator().run(
        [{'type': 'room', 'x': 0, 'y': 0, 'w': 480, 'h': 360, 'label': 'Living'}],
        EstimatorSettings(building_type='building', foundation_type='slab',
                          waste_pct=0))
    sh = _lines(r, 'osb wall sheathing')
    assert sh and _band(sh[0]) == 0


if __name__ == '__main__':
    fails = 0
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith('test_')]
    for name, fn in tests:
        try:
            fn()
            print(f'  PASS  {name}')
        except AssertionError as e:
            fails += 1
            print(f'  FAIL  {name}: {e}')
    print(f'{len(tests) - fails}/{len(tests)} passed')
    sys.exit(1 if fails else 0)
