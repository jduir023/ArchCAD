"""qb-r13 blockers (CQ 5:51 AM): entered-path studs, LVL list format.

1) Entered-path openings have no plan position. Use each opening's wall
   type when it is known; otherwise split interior/exterior from the
   entered walls and apply Table R602.7(1) NJ only to exterior bearing
   openings. Wren entered studs must stay within 10% of the r3 count 591.
   The drawing path is unchanged.

2) Owner list format for an LVL header is a label line "LVL header" and
   then '4-1-3/4"x9-1/4"x8''. One format check for every depth in the
   estimator's LVL ladder.
"""
import math
import re

import test_takeoff_accuracy as T
from estimator import (MaterialEstimator, MaterialReport, EstimatorSettings,
                       list_fields, _lvl_header_spec)


def _stud_line(rep):
    return next(ln for ln in rep.lines
                if 'stud ×' in ln.description
                and 'jack' not in ln.description.lower())


def _kings_jacks(rep):
    ln = _stud_line(rep)
    m = re.search(r'(\d+) king \+ (\d+) jack', ln.notes or '')
    assert m, ln.notes
    # port1h: jacks cut shorter than the stud are on the cripple and jack
    # lines; the stud count here is the old one, line qty + those jacks + 10%.
    cut = sum(int(c.qty) for c in rep.cut_lines if 'jack stud' in c.description)
    return (int(ln.qty) + math.ceil(cut * 1.1), int(m.group(1)),
            int(m.group(2)) + cut)


def test_entered_wren_studs_within_10pct_of_r3():
    # r3 entered studs were 591. After r12 every unplaced opening was
    # treated as exterior (28 ft, NJ applied): 660 studs, 62 king, 96 jack
    # (+11.7%). qb-r13 splits by entered wall length.
    qty, kings, jacks = _kings_jacks(T.entered_report(True))
    # OWNER7 (GC re-check): GC's rule gives about 600 studs. The entered path no
    # longer double counts kings/jacks (62/80 -> 58/58) or wall-T studs (96 -> 51).
    assert kings == 58
    assert jacks == 58
    assert qty == 603
    assert qty <= 660, qty                 # the band, never 681
    assert abs(T.off_pct(qty, 591)) <= 10, (qty, T.off_pct(qty, 591))


def test_drawn_wren_studs_unchanged():
    qty, kings, jacks = _kings_jacks(T.drawing_report())
    assert (qty, kings, jacks) == (598, 36, 46)   # OWNER7: 1 king a side at the 48 in. window (GC re-check)


def test_opening_wall_type_is_used_when_known():
    est = MaterialEstimator()
    assert est._opening_own_role({'wall_type': 'interior'}) == 'int'
    assert est._opening_own_role({'wall_type': 'exterior'}) == 'ext'
    assert est._opening_own_role({'exterior': False}) == 'int'
    # All-interior specs: no table NJ (r10 jacks only).
    doors = [{'width_in': 72, 'height_in': 80, 'qty': 1, 'wall_type': 'interior'}]
    wins = [{'width_in': 60, 'height_in': 36, 'qty': 1, 'wall_type': 'interior'}]
    s = T._settings(T._sections(True), door_specs=doors, window_specs=wins,
                    door_count=1, window_count=1)
    rep = MaterialEstimator().run([], s)
    notes = ' '.join(ln.notes or '' for ln in rep.lines if 'header' in ln.description.lower())
    assert 'R602.7(1)' not in notes
    # All-exterior specs still use the table.
    doors[0]['wall_type'] = 'exterior'
    wins[0]['wall_type'] = 'exterior'
    s = T._settings(T._sections(True), door_specs=doors, window_specs=wins,
                    door_count=1, window_count=1)
    rep = MaterialEstimator().run([], s)
    notes = ' '.join(ln.notes or '' for ln in rep.lines if 'header' in ln.description.lower())
    assert 'R602.7(1)' in notes


# LVL ladder depths in _lvl_header_spec / _header_spec: 9-1/4, 11-7/8, 14, 16.
_LVL_LADDER = (
    ("1-3/4x9-1/4 LVL header × 8' (door)", 4, '1-3/4"x9-1/4"x8\''),
    ("1-3/4x11-7/8 LVL header × 10' (door)", 2, '1-3/4"x11-7/8"x10\''),
    ("1-3/4x14 LVL header × 12' (door)", 3, '1-3/4"x14"x12\''),
    ("1-3/4x16 LVL header × 16' (door)", 3, '1-3/4"x16"x16\''),
)


def test_lvl_header_owner_format_for_every_ladder_depth():
    # The unfixed lumber regex printed '4-4x9x8 1-3/ -1/4 lvl header'.
    for desc, qty, size in _LVL_LADDER:
        fields = list_fields('Walls', desc, qty, 'pcs', style='house')
        assert fields.get('list_label') == 'LVL header', (desc, fields)
        assert fields['display'] == f'{qty}-{size}', (desc, fields['display'])
        assert '4x9x8' not in fields['display']
        assert '1-3/ -' not in fields['display']
    # Every depth _lvl_header_spec can emit is in the ladder above.
    depths = set()
    for opening_in in (73, 121, 145, 193, 240):
        mem, plies, note, nj = _lvl_header_spec(opening_in, 'why')
        depths.add(mem)
    assert depths == {
        '1-3/4x9-1/4 LVL',
        '1-3/4x11-7/8 LVL',
        '1-3/4x14 LVL',
        '1-3/4x16 LVL',
    }


def test_lvl_header_renders_label_then_count_size():
    r = MaterialReport(list_style='house')
    r.add('Walls', "1-3/4x9-1/4 LVL header × 8' (door)", 4, 'pcs')
    text = r.render_list()
    assert '\nLVL header\n4-1-3/4"x9-1/4"x8\'\n' in text or text.endswith(
        'LVL header\n4-1-3/4"x9-1/4"x8\'')
    assert '4-4x9x8' not in text


def test_lvl_header_label_prints_once_for_two_lengths():
    # Two LVL lengths in one list: the label is printed once, then both
    # length lines under it (same grouped-label style as Anchor bolts).
    r = MaterialReport(list_style='house')
    r.add('Walls', "1-3/4x9-1/4 LVL header × 8' (door)", 4, 'pcs')
    r.add('Walls', "1-3/4x11-7/8 LVL header × 10' (door)", 2, 'pcs')
    text = r.render_list()
    assert text.count('LVL header\n') == 1
    assert "LVL header\n4-1-3/4\"x9-1/4\"x8'\n2-1-3/4\"x11-7/8\"x10'" in text
    # CSV is the takeoff rows; include label-row checks only if it has them.
    import csv
    import io
    rows = list(csv.reader(io.StringIO(r.to_csv())))
    label_rows = [row for row in rows if any((c or '').strip() == 'LVL header' for c in row)]
    if label_rows:
        assert len(label_rows) == 1
        joined = '\n'.join(','.join(row) for row in rows)
        assert "4-1-3/4\"x9-1/4\"x8'" in joined or "1-3/4x9-1/4 LVL header" in joined
        assert "2-1-3/4\"x11-7/8\"x10'" in joined or "1-3/4x11-7/8 LVL header" in joined


# ── GC flags (CQ 5:47 AM / int-r12) ─────────────────────────────────────────

def test_header_source_is_irc_2021_table_and_ky_note():
    # Official KY sources, read 2026-11-28 (do not invent an edition):
    # DHBC https://dhbc.ky.gov/newstatic_info.aspx?static_id=328
    #   "HBC adopted the 2018 Kentucky Building Code ("KBC") and the 2018
    #   Kentucky Residential Code ("KRC"). The codes are based on the 2015
    #   International Building Code and the 2015 International Residential
    #   Code, both with Kentucky amendments."
    # 815 KAR 7:125 https://apps.legislature.ky.gov/Law/kar/titles/815/007/125/
    #   The 2015 IRC is the mandatory state residential code, except that
    #   the Kentucky amendments in the 2018 KRC supersede any conflicting
    #   provision. The 2018 KRC Third Edition, August 2024 (eff. 12-3-2024)
    #   still sits on the 2015 IRC.
    rep = T.drawing_report()
    notes = ' '.join(ln.notes or '' for ln in rep.lines if 'header' in ln.description.lower()
                     and 'R602.7(1)' in (ln.notes or ''))
    assert '2024 IRC Table R602.7(1)' in notes  # B3 9:26: 2024 only
    assert MaterialEstimator._KY_JURISDICTION_NOTE in rep.warnings
    # B3 (owner 2026-12-06 7:22): national model code, 2024 IRC, not a state code.
    assert MaterialEstimator._KY_JURISDICTION_NOTE == (
        'Code basis: 2024 IRC (national model code); confirm with the local building official.')
    # kyle2 keeps the LVL / PE over-36 note.
    import json, os
    here = os.path.dirname(os.path.abspath(T.__file__))
    with open(os.path.join(here, 'kyle2.acad'), encoding='utf-8') as fh:
        k = json.load(fh)['items']
    krep = MaterialEstimator().run([dict(i) for i in k], EstimatorSettings())
    assert MaterialEstimator._WIDE_BUILDING_NOTE in krep.warnings
    assert any('size per LVL maker span table or PE' in (ln.notes or '')
               for ln in krep.lines if 'LVL' in ln.description)


def test_interior_cased_opening_uses_r602_7_2_via_code_tables():
    from code_tables import max_girder_span_in
    from estimator import _interior_header_spec
    # Quoted table values used below (code_tables.max_girder_span_in, no copy).
    assert max_girder_span_in(2, '2x6', 24, 1) == 52.0
    assert max_girder_span_in(2, '2x8', 24, 1) == 65.0
    assert max_girder_span_in(2, '2x10', 24, 1) == 78.0
    size, plies, note, nj = _interior_header_spec(49, 24, 1, False)
    assert (size, plies, nj) == ('2x6', 2, None)
    assert '2024 IRC Table R602.7(2)' in note  # B3 9:26
    assert 'preliminary, verify with the building department or a PE' in note
    assert "spans 4'-4\"" in note
    # A 48" cased opening on an interior bearing wall of a 24 ft box.
    walls = [
        {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 288, 'y2': 0, '_wkind': 'ext'},
        {'type': 'wall', 'x1': 288, 'y1': 0, 'x2': 288, 'y2': 288, '_wkind': 'ext'},
        {'type': 'wall', 'x1': 288, 'y1': 288, 'x2': 0, 'y2': 288, '_wkind': 'ext'},
        {'type': 'wall', 'x1': 0, 'y1': 288, 'x2': 0, 'y2': 0, '_wkind': 'ext'},
        {'type': 'wall', 'x1': 144, 'y1': 0, 'x2': 144, 'y2': 288, '_wkind': 'int'},
    ]
    room = {'type': 'room', 'x': 0, 'y': 0, 'w': 288, 'h': 288, 'label': 'Main'}
    k = __import__('estimator', fromlist=['CASED_OPENING_KEYS']).CASED_OPENING_KEYS
    co = {'type': k['type'], 'x': 144, 'y': 72, k['width']: 48, k['wall']: 4.5}
    # A roof over the box so building width is the 24 ft span.
    roof = {'type': 'roof', 'x': 0, 'y': 0, 'w': 288, 'h': 288}
    s = EstimatorSettings(include_walls=True, include_doors_windows=True,
                          num_stories=1, roof_framing='stick')
    # Only the trades we need.
    for name in EstimatorSettings.__dataclass_fields__:
        if name.startswith('include_'):
            setattr(s, name, name in ('include_walls', 'include_doors_windows',
                                      'include_trim'))
    s.num_stories = 1
    s.roof_framing = 'stick'
    s.stud_spacing = 16
    s.stud_size = '2x4'
    s.ceiling_ht_ft = 8
    s.waste_pct = 10
    rep = MaterialEstimator().run([room, *walls, co, roof], s)
    hdr = [ln for ln in rep.cut_lines if 'cased opening' in ln.description
           and 'header' in ln.description]
    assert hdr and hdr[0].description.startswith('2x6 header'), hdr
    assert '2024 IRC Table R602.7(2)' in hdr[0].notes  # B3 9:26
    assert 'preliminary, verify with the building department or a PE' in hdr[0].notes
    # Estimator does not copy the span table.
    src = open(__import__('estimator', fromlist=['__file__']).__file__, encoding='utf-8').read()
    assert 'GIRDER_R602_7_2_SPANS_IN' not in src
    assert 'max_girder_span_in' in src


def test_unframed_openings_keep_unit_hardware_casing_and_warning():
    rep = T.drawing_report()
    assert sum(1 for m in rep.warnings if m.endswith('not framed.')) == 8
    qty, kings, jacks = _kings_jacks(rep)
    assert (qty, kings, jacks) == (598, 36, 46)   # framing still skips the 8; OWNER7 1 king a side at 48 in.
    assert int(T._q(rep, 'pre-hung door unit')) == 10
    assert int(T._q(rep, 'window unit')) == 9
    assert int(T._q(rep, 'window lock')) == 9
    assert int(T._q(rep, 'exterior entry lockset')) + int(T._q(rep, 'door lever/knob')) == 10


def test_deck_post_shortfall_warns_without_changing_the_count():
    # Wren's attached deck is one dropped beam: 3 posts by the table, 4
    # drawn, so no shortfall (the 4 vs 6 figure assumed two beams).
    rep = T.drawing_report()
    posts = [ln for ln in rep.lines if 'drawn posts' in (ln.notes or '')]
    assert posts and int(posts[0].qty) == 4
    assert not any('drawn deck posts' in w and 'beam table wants' in w
                   for w in rep.warnings)
    # A 20 x 12 attached deck (one dropped beam) with one drawn post;
    # the beam table wants 4. Slab would skip the house-deck take-off.
    deck = {'type': 'room', 'x': 0, 'y': 288, 'w': 240, 'h': 144, 'label': 'Rear Deck'}
    house = {'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 288, 'label': 'Main'}
    walls = [
        {'type': 'wall', 'x1': 0, 'y1': 0, 'x2': 240, 'y2': 0},
        {'type': 'wall', 'x1': 240, 'y1': 0, 'x2': 240, 'y2': 288},
        {'type': 'wall', 'x1': 240, 'y1': 288, 'x2': 0, 'y2': 288},
        {'type': 'wall', 'x1': 0, 'y1': 288, 'x2': 0, 'y2': 0},
    ]
    post = {'type': 'post', 'x': 120, 'y': 432, 'size': 3.5}
    s = T._settings([], post_height_ft=3.0, num_stories=1)
    rep = MaterialEstimator().run([house, deck, *walls, post], s)
    dposts = [ln for ln in rep.lines if 'drawn posts' in (ln.notes or '')]
    assert dposts and int(dposts[0].qty) == 1
    hits = [w for w in rep.warnings if '1 drawn deck posts' in w and 'beam table wants' in w]
    assert hits, [w for w in rep.warnings if 'post' in w.lower() or 'deck' in w.lower()]
    assert 'Count is the 1 drawn posts' in hits[0]
    # 20 ft beam at a 12 ft joist span. qb-gc3 owner (posts no more than
    # 8 ft apart): 2-2x10 on 4 posts (was 3-2x12 on 3 at 10 ft). One drawn
    # post is still short; the count stays 1.
    assert '4 per beam' in hits[0]


def test_n5_rounding_note_shows_the_net():
    rep = T.drawing_report()
    inn = next(ln for ln in rep.lines if 'Inside corner post' in ln.description)
    assert int(inn.qty) == 2
    assert 'net 1, rounded up to 2 with 10% waste' in inn.notes
    out = next(ln for ln in rep.lines if 'Outside corner post' in ln.description)
    assert int(out.qty) == 10
    assert 'net 9, rounded up to 10 with 10% waste' in out.notes
    hw = next(ln for ln in rep.lines if 'Housewrap / Tyvek' in ln.description)
    assert int(hw.qty) == 4
    assert 'net 3.27 rolls, rounded up to 4 with 10% waste' in hw.notes  # OWNER6: wrap covers the plates (2678 sqft); qb-port1d: 2560 sqft (was 3.09 at 2528)
