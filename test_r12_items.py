# -*- coding: utf-8 -*-
"""
DennCad qb-r12 (CQ, Nov 28 2026 5:00 AM) on top of ffbd47b, with Prince's
cp-r10 daa3b05 merged.

1) Headers in exterior bearing walls are sized by building width from IRC
   2021 Table R602.7(1): ground snow (30 psf unless the job sets one), the
   roof span as building width, and the floors above. A header past the
   table's dimensional rows goes to an LVL. Non-bearing walls, interior
   bearing walls and the pole barn keep their own rules.
2) A cased opening in a bearing wall takes the same 1" rough-opening
   allowance and the same header rule as a door.
3) MaterialEstimator._plan_span([]) is (0, 0) instead of raising.

TABLE SOURCE. The table is code_tables.HEADER_R602_7_1 /
header_span_r602_7_1 (Prince, cp-r10 daa3b05). It is imported, never copied.
Its source is the 2021 IRC chapter 6 Table R602.7(1), "Girder spans and
header spans for exterior bearing walls", No. 2 Douglas fir-larch, hem-fir,
Southern pine, spruce-pine-fir, from up.codes (Virginia, 2021 IRC ch. 6).
qb-r12 read that table independently (and the Colorado copy of the same
chapter) and all 75 rows x 9 cells matched code_tables cell for cell.
Table widths are 12 / 24 / 36 ft (CQ's brief said 20 / 28 / 36; the printed
table has 12 / 24 / 36) and snow columns 30 / 50 / 70 psf.

Rows used below, as header_span_r602_7_1(size, plies, width_ft, snow, row)
returns them (span in inches, NJ jacks a side):
  roof_ceiling, 30 psf  (width 12 / 24 / 36 ft)
    2-2x6   72 / 55 / 46 in (6-0, 4-7, 3-10)  NJ 1
    2-2x8   91 / 69 / 58 in (7-7, 5-9, 4-10)  NJ 1 / 1 / 2
    2-2x10 108 / 82 / 69 in (9-0, 6-10, 5-9)  NJ 1 / 2 / 2
    2-2x12 127 / 97 / 82 in (10-7, 8-1, 6-10) NJ 2
    3-2x12 158 / 121 / 102 in (13-2, 10-1, 8-6)
  roof_ceiling, 50 psf, 24 ft: 2-2x6 47, 2-2x8 60, 2-2x10 71, 2-2x12 83 in
  roof_ceiling_1_clear_floor, 30 psf, 24 ft: 2-2x6 40, 2-2x8 51,
    2-2x10 60, 2-2x12 71, 3-2x12 89 in
Widths between the columns are interpolated per Table R602.7(1) footnote 3
(the printed 2021 IRC, up.codes Virginia and Colorado copies of chapter 6,
read 2026-11-28): "Building width is measured perpendicular to the ridge.
For widths between those shown, spans are permitted to be interpolated."
20 ft at 30 psf, roof and ceiling: 2-2x6 60.67, 2-2x8 76.33, 2-2x10 90.67,
2-2x12 107 in.

Run:  python -m pytest test_r12_items.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import estimator as M  # noqa: E402
from estimator import MaterialEstimator, EstimatorSettings  # noqa: E402
import code_tables as CT  # noqa: E402
import test_material_list_format as F  # noqa: E402


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _cuts(rep, *subs):
    """Per-opening header cuts (port1g: the board lines are nested job-wide,
    so the per-opening size, plies and note live in report.cut_lines)."""
    return [ln for ln in rep.cut_lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def W(x1, y1, x2, y2):
    return dict(type='wall', x1=x1, y1=y1, x2=x2, y2=y2)


def _house(width_ft, extra, **kw):
    """A rectangle width_ft wide (the short side) and width_ft + 10 deep, one
    room, the openings in `extra`. Windows sit on the bottom wall."""
    x, y = width_ft * 12, (width_ft + 10) * 12
    items = [W(0, 0, x, 0), W(x, 0, x, y), W(x, y, 0, y), W(0, y, 0, 0),
             dict(type='room', x=0, y=0, w=x, h=y, label='Living'),
             dict(type='door', x=x / 2 + 60, y=0, width=36, height=80)]
    items += [dict(e) for e in extra]
    return MaterialEstimator().run(items, EstimatorSettings(**kw)), y


def _win(unit, y):
    return dict(type='window', x1=24, y1=y, x2=24 + unit, y2=y)


def _window_header(unit, width_ft, **kw):
    rep, y = _house(width_ft, [], **kw)
    rep, y = _house(width_ft, [_win(unit, y)], **kw)
    return [ln for ln in _cuts(rep, 'header', '(window)')][0]


def _door_header(unit, width_ft, **kw):
    rep, y = _house(width_ft, [dict(type='door', x=20, y=0, width=unit,
                                    height=80)], **kw)
    return [ln for ln in _cuts(rep, 'header', '(door)')
            if ln.notes.startswith(f'{unit}" opening')][0]


def _cased(unit, y):
    k = M.CASED_OPENING_KEYS
    return {'type': k['type'], 'x': 24, 'y': y, k['width']: unit, k['wall']: 4.5}


# -- the table is imported, with the rows quoted above ------------------------

def test_table_rows_are_the_quoted_ones():
    f = CT.header_span_r602_7_1
    for size, plies, row in (('2x6', 2, (72, 55, 46)), ('2x8', 2, (91, 69, 58)),
                             ('2x10', 2, (108, 82, 69)),
                             ('2x12', 2, (127, 97, 82)),
                             ('2x12', 3, (158, 121, 102))):
        got = [f(size, plies, w, 30, 'roof_ceiling')[0] for w in (12, 24, 36)]
        assert got == [float(v) for v in row], (size, plies, got)
    assert f('2x8', 2, 24, 30) == (69.0, 1)
    assert f('2x10', 2, 24, 30) == (82.0, 2)          # CQ: 6'10" at 24 ft
    assert [f(s, 2, 24, 50)[0] for s in ('2x6', '2x8', '2x10', '2x12')] == \
        [47.0, 60.0, 71.0, 83.0]
    assert [f(s, p, 24, 30, 'roof_ceiling_1_clear_floor')[0]
            for s, p in (('2x6', 2), ('2x8', 2), ('2x10', 2), ('2x12', 2),
                         ('2x12', 3))] == [40.0, 51.0, 60.0, 71.0, 89.0]
    assert [round(f(s, 2, 20, 30)[0], 2) for s in ('2x6', '2x8', '2x10', '2x12')] \
        == [60.67, 76.33, 90.67, 107.0]


def test_estimator_holds_no_copy_of_the_table():
    src = open(os.path.join(HERE, 'estimator.py'), encoding='utf-8').read()
    assert 'header_span_r602_7_1' in src
    assert 'HEADER_R602_7_1 =' not in src and "'2-2x10': (" not in src


# -- item 1: headers by building width -----------------------------------------

def test_cq_example_24ft_30psf_2x10_spans_6_10():
    # 2-2x10 at 24 ft, 30 psf, roof and ceiling: 82" (6'-10"). 81" unit = 82"
    # RO fits; 82" unit = 83" RO does not and steps up to 2-2x12 (97").
    ok = _window_header(81, 24)
    assert ok.description.startswith('2x10 header') and ok.qty == 2, ok
    assert 'R602.7(1)' in ok.notes and '24 ft wide' in ok.notes, ok.notes
    up = _window_header(82, 24)
    assert up.description.startswith('2x12 header') and up.qty == 2, up


def test_allowed_span_drops_as_width_goes_up():
    # A 72" window (73" RO), 30 psf, one story (roof and ceiling):
    #   12 ft: 2-2x8 91"   20 ft: 2-2x8 76.33"   24 ft: 2-2x8 69 -> 2-2x10 82"
    #   36 ft: 2-2x10 69 -> 2-2x12 82"
    got = [_window_header(72, w).description.split(' ')[0]
           for w in (12, 20, 24, 36)]
    assert got == ['2x8', '2x8', '2x10', '2x12'], got


def test_72_door_on_36ft_building_is_over_the_2x10_limit():
    # 2-2x10 at 36 ft = 69"; the door's RO is 73". Next size: 2-2x12 (82").
    h = _door_header(72, 36)
    assert h.description.startswith('2x12 header') and h.qty == 2, h


def test_past_2x12_goes_to_3_ply_then_lvl():
    # 96" unit = 97" RO at 36 ft: 2-2x12 82" is short, 3-2x12 is 102".
    # A 2x4 wall cannot take 3 plies (3 x 1-1/2" > 3-1/2"): LVL.
    lvl = _window_header(96, 36)
    assert 'LVL' in lvl.description and 'R602.7(1)' in lvl.notes, lvl
    # A 2x6 wall takes the third ply: tripled 2x12, 102" >= 97".
    tri = _window_header(96, 36, stud_size='2x6')
    assert tri.description.startswith('2x12 header') and tri.qty == 3, tri
    assert 'tripled' in tri.notes, tri.notes
    # 5 ft past that (120" unit) is an LVL in either wall.
    big = _window_header(120, 36, stud_size='2x6')
    assert 'LVL' in big.description, big


def test_lvl_when_the_table_has_no_value():
    # Past 36 ft wide, past 70 psf: no value in R602.7(1), so an LVL
    # and the note says why.
    wide = _window_header(36, 40)
    assert 'LVL' in wide.description and 'past 2024 IRC Table R602.7(1)' in wide.notes  # B3 9:26
    snow = _window_header(36, 24, ground_snow_psf=75)
    assert 'LVL' in snow.description and '70 psf' in snow.notes, snow.notes


def test_ground_snow_default_30_and_step_up_to_the_next_column():
    # 73" RO at 24 ft, roof and ceiling: 30 psf 2-2x10 82" fits.
    # 50 psf: 2-2x8 60", 2-2x10 71" short, 2-2x12 83" -> 2x12.
    base = _window_header(72, 24).description.split(' ')[0]
    assert base == '2x10'
    assert _window_header(72, 24, ground_snow_psf=20).description.startswith('2x10')
    assert _window_header(72, 24, ground_snow_psf=30).description.startswith('2x10')
    # 31 psf steps UP to the 50 psf column.
    assert _window_header(72, 24, ground_snow_psf=31).description.startswith('2x12')
    assert _window_header(72, 24, ground_snow_psf=50).description.startswith('2x12')


def test_floors_above_use_the_clear_span_rows():
    # num_stories 2, walls on the 1st floor: one clear-span floor above.
    # 24 ft, 30 psf: 2-2x10 60", 2-2x12 71", 3-2x12 89". A 58" RO (57" unit)
    # fits 2-2x10; 61" RO needs 2-2x12; 73" RO needs a 3rd ply (2x6 wall).
    assert _window_header(57, 24, num_stories=2).description.startswith('2x10')
    assert _window_header(60, 24, num_stories=2).description.startswith('2x12')
    tri = _window_header(72, 24, num_stories=2, stud_size='2x6')
    assert tri.description.startswith('2x12') and tri.qty == 3, tri
    assert 'LVL' in _window_header(72, 24, num_stories=2).description


def test_header_length_and_jacks_keep_the_ro_basis():
    # Unit + 1" = RO; header = RO + 1-1/2" per jack at each end. At 24 ft,
    # one story, 72" (73" RO): 2-2x10 NJ 2 equals the r10 row, 79" header.
    h = _window_header(72, 24)
    assert h.notes.endswith('73" RO, 79" header'), h.notes


def test_interpolation_is_permitted_by_footnote_3():
    # Footnote 3 of IRC 2021 Table R602.7(1): "Building width is measured
    # perpendicular to the ridge. For widths between those shown, spans are
    # permitted to be interpolated." A 72" window (73" RO) at 20 ft, 30 psf,
    # roof and ceiling: 2-2x8 spans 76.33", so a 2x8 is allowed (stepping
    # up to the 24 ft column would have forced a 2x10, 82").
    assert '2x8' in _window_header(72, 20).description


def test_jacks_are_max_of_table_nj_and_r10():
    # 60" window (61" RO = 5.08 ft): r10 is 2 jacks a side (4 total).
    # At 28 ft, two stories (one clear-span floor), 2-2x12: header_span
    # interpolates 24 ft (71", NJ 2) and 36 ft (59", NJ 3) -> NJ 3.
    # Jacks per side = max(3, 2) = 3; header 61 + 6 x 1.5 = 70". Kings
    # stay on the r10 row (4).
    h = _window_header(60, 28, num_stories=2)
    assert h.description.startswith('2x12 header') and '3 jacks a side' in h.notes
    assert '61" RO, 70" header' in h.notes, h.notes
    # Kings stay on the r10 row (61" is 5.08 ft: 4 kings, 4 jacks);
    # jacks rise to 3 a side.
    assert M._jacks_both_ends(61, 3) == (4, 6)
    assert M._jacks_both_ends(61, 1) == (4, 4)   # NJ below the r10 row
    assert M._jacks_both_ends(37, 2) == (2, 4)   # NJ above the r10 row



def test_over_36_ft_list_note():
    # kyle2 roofs span 50 ft; the list carries this exact note once.
    note = ('building width over 36 ft: headers sized as LVL; '
            'verify with supplier/PE')
    assert note == M.MaterialEstimator._WIDE_BUILDING_NOTE
    r40 = _window_header(36, 40)
    # _window_header returns the header line; run the house for warnings.
    rep, y = _house(40, [_win(36, 0)])
    rep, y = _house(40, [_win(36, y)])
    assert note in rep.warnings
    assert rep.warnings.count(note) == 1
    assert note in rep.render_list()
    # Under 36 ft, no note.
    rep, y = _house(24, [_win(36, 0)])
    rep, y = _house(24, [_win(36, y)])
    assert note not in rep.warnings


# -- item 2: cased openings in bearing walls -----------------------------------

def test_cased_opening_in_a_bearing_wall_uses_ro_and_the_table():
    # 96" cased opening = 97" RO. Before: 2-2x10 on the 96" itself.
    # At 24 ft, 30 psf: 2-2x12 97" fits exactly -> 2x12. At 36 ft the 2x4
    # wall has no dimensional header for 97": LVL.
    for width, want in ((24, '2x12'), (36, 'LVL')):
        rep, y = _house(width, [])
        rep, y = _house(width, [_cased(96, y)])
        hdr = _cuts(rep, 'header', '(cased opening)')
        assert len(hdr) == 1, hdr
        assert want in hdr[0].description, (width, hdr[0])
        assert '97" RO' in hdr[0].notes and '106" header' in hdr[0].notes, hdr[0].notes
        assert 'R602.7(1)' in hdr[0].notes


def test_cased_opening_jacks_follow_the_rough_opening():
    # 36" cased: 37" RO -> (2,2); 42" cased: 43" RO = 3.58 ft -> (2,2) (OWNER7).
    import re

    def kj(extra):
        rep, y = _house(24, extra)
        m = re.search(r'(\d+) king \+ (\d+) jack', _lines(rep, 'stud ×')[0].notes)
        cut = sum(int(c.qty) for c in rep.cut_lines if 'jack stud' in c.description)
        return int(m.group(1)), int(m.group(2)) + cut
    base = kj([])
    rep, y = _house(24, [])
    for unit, want in ((36, (2, 2)), (42, (2, 2)), (96, (4, 6))):   # OWNER7: 1 king a side to 5 ft
        rep, y = _house(24, [_cased(unit, y)])
        got = kj([_cased(unit, y)])
        assert (got[0] - base[0], got[1] - base[1]) == want, (unit, got, base)


# -- not touched ---------------------------------------------------------------

def test_header_spec_rows_for_interior_bearing_walls_are_unchanged():
    assert M._header_spec(48) == ('2x6', 2, 'doubled 2x6')
    assert M._header_spec(49) == ('2x8', 2, 'doubled 2x8')
    assert M._header_spec(73) == ('2x10', 2, 'doubled 2x10')
    assert M._header_spec(97)[0] == '1-3/4x9-1/4 LVL'


def test_pole_barn_headers_stay_as_built():
    rep = MaterialEstimator().run(
        [dict(type='room', x=0, y=0, w=360, h=480, label='Barn'),
         dict(type='door', x=60, y=0, width=72, height=84),
         dict(type='door', x=200, y=0, width=144, height=96),
         dict(type='door', x=40, y=480, width=36, height=80),
         dict(type='window', x1=100, y1=480, x2=136, y2=480)],
        EstimatorSettings(building_type='pole_barn'))
    hdr = {ln.description: ln for ln in rep.lines
           if 'header' in ln.description.lower()}
    assert not any('R602.7(1)' in ln.notes for ln in hdr.values()), hdr
    # 2x10 sandwich on 6'-10' doors, 2x12 over 10', doubled 2x6 on walk
    # doors and windows (owner, 3:30 AM).
    assert "2x10 header × 8' (garage door, sandwich)" in hdr
    assert "2x12 header × 14' (garage door, sandwich)" in hdr  # B3 GC 11:32: 14 ft is stock (was 16)
    # qb-gc3 fix 8: the walk door and window 2x6 header plies (4 x 3.5 ft)
    # nest into one board (B3 GC 11:32: 14 ft, was 16 ft).
    assert "2x6 header × 14' (door & window)" in hdr
    assert int(hdr["2x6 header × 14' (door & window)"].qty) == 1


# -- _plan_span of nothing --------------------------------------------------------

def test_plan_span_of_no_rooms_is_zero_not_a_crash():
    assert MaterialEstimator._plan_span([]) == (0.0, 0.0)
    walls_only = [W(0, 0, 240, 0), W(240, 0, 240, 240), W(240, 240, 0, 240),
                  W(0, 240, 0, 0)]
    from estimator import CodeChecker, KY_DEFAULTS
    CodeChecker().run(walls_only, EstimatorSettings(), KY_DEFAULTS.copy())


def test_kyle2_caps_and_bases_are_one_line_of_64_on_crawl():
    # Two same-name cap (and base) lines of 32 and 16 become one line of 48
    # (qb-gc3 owner default B: 32 first-floor girder posts, was 48 + 16 = 64).
    # Slab keeps the 16 upper-floor line only. The over-36 ft list note is
    # present once (kyle2 roofs span 50 ft).
    note = M.MaterialEstimator._WIDE_BUILDING_NOTE
    for name, rep in F._scenarios():
        if not name.startswith('kyle2_'):
            continue
        caps = [ln for ln in rep.lines
                if ln.description == 'Simpson 3-ply-on-6x6 post cap (cantilever-to-post)']   # B3 GC-A31
        bases = [ln for ln in rep.lines
                 if ln.description == 'Simpson CB66 cantilever post base']
        want = 18 if name.endswith('_slab') else 52     # UX2-4a: posts at the table spacing
        assert len(caps) == 1 and int(caps[0].qty) == want, (name, caps)
        assert len(bases) == 1 and int(bases[0].qty) == want, (name, bases)
        assert note in rep.warnings and rep.warnings.count(note) == 1
        assert note in rep.render_list()
