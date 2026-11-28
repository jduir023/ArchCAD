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
    return int(ln.qty), int(m.group(1)), int(m.group(2))


def test_entered_wren_studs_within_10pct_of_r3():
    # r3 entered studs were 591. After r12 every unplaced opening was
    # treated as exterior (28 ft, NJ applied): 660 studs, 62 king, 96 jack
    # (+11.7%). qb-r13 splits by entered wall length.
    qty, kings, jacks = _kings_jacks(T.entered_report(True))
    assert kings == 62
    assert jacks == 80
    assert qty == 643
    assert abs(T.off_pct(qty, 591)) <= 10, (qty, T.off_pct(qty, 591))


def test_drawn_wren_studs_unchanged():
    qty, kings, jacks = _kings_jacks(T.drawing_report())
    assert (qty, kings, jacks) == (575, 38, 46)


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
