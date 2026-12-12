# -*- coding: utf-8 -*-
"""OWNER7 (GC-check-MERGE-ALLACC-f9cb14c): fixes for the 9 FAILs, on synthetic
drawings built here (no saved drawings), estimator only (no Qt)."""
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (HERE, os.path.dirname(HERE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from estimator import EstimatorSettings, MaterialEstimator  # noqa: E402


def _lines(rep, *subs):
    return [l for l in rep.lines if all(s.lower() in l.description.lower() for s in subs)]


def _q(rep, *subs):
    return sum(float(l.qty) for l in _lines(rep, *subs))


def _stock(rep, *subs):
    out = {}
    for l in _lines(rep, *subs):
        m = re.search(r"× (\d+)'", l.description)
        if m:
            out[int(m.group(1))] = out.get(int(m.group(1)), 0) + int(l.qty)
    return out


# -- deck -------------------------------------------------------------------

def _deck(w_ft=16, d_ft=12, stair_x=120, deck_h=42.0, **kw):
    """A deck on the front of a 24 x 24 ft house, 3 posts, a straight stair on
    the front edge and a guard drawn along it."""
    items = [
        {'type': 'room', 'x': 0.0, 'y': -288.0, 'w': 288.0, 'h': 288.0, 'label': 'House'},
        {'type': 'room', 'x': 48.0, 'y': 0.0, 'w': w_ft * 12.0, 'h': d_ft * 12.0,
         'label': 'Deck', 'deck_height_in': deck_h},
        {'type': 'wall', 'x1': 0.0, 'y1': -288.0, 'x2': 288.0, 'y2': -288.0, 'wall_type': 'exterior_6'},
        {'type': 'wall', 'x1': 288.0, 'y1': -288.0, 'x2': 288.0, 'y2': 0.0, 'wall_type': 'exterior_6'},
        {'type': 'wall', 'x1': 288.0, 'y1': 0.0, 'x2': 0.0, 'y2': 0.0, 'wall_type': 'exterior_6'},
        {'type': 'wall', 'x1': 0.0, 'y1': 0.0, 'x2': 0.0, 'y2': -288.0, 'wall_type': 'exterior_6'},
        {'type': 'joist_fill', 'x': 48.0, 'y': 0.0, 'w': w_ft * 12.0, 'h': d_ft * 12.0,
         'spacing': 16.0, 'direction': 'v', 'label': '', 'blocking_rows': 0, 'beam_size': ''},
        {'type': 'post', 'x': 48.0, 'y': d_ft * 12.0 - 12, 'size': 5.5},
        {'type': 'post', 'x': 48.0 + w_ft * 6.0, 'y': d_ft * 12.0 - 12, 'size': 5.5},
        {'type': 'post', 'x': 48.0 + w_ft * 12.0, 'y': d_ft * 12.0 - 12, 'size': 5.5},
        {'type': 'fixture', 'fixture_type': 'st_straight', 'x': float(stair_x),
         'y': d_ft * 12.0, 'w': 36.0, 'h': 36.0, 'rotation': 0.0},
    ]
    return MaterialEstimator().run(items, EstimatorSettings(building_type='deck', **kw))


def test_deck_footing_concrete_carries_the_ten_percent_waste():
    rep = _deck()
    bags = _lines(rep, 'footing 80 lb')
    assert len(bags) == 1
    # merge with cq-fix-integ: footings follow the half-span tributary rule
    # (R507.3.1 note e): 2 x 14 in + 1 x 18 in on this deck, x 3.5 ft, + 10%.
    cuft = (2 * math.pi * (14 / 24.0) ** 2 + math.pi * 0.75 ** 2) * 3.5 * 1.1
    assert int(bags[0].qty) == math.ceil(cuft / 0.60)
    assert '10% waste' in bags[0].notes


def test_deck_guard_runs_beside_the_stair_share_a_board():
    rep = _deck()
    posts = _q(rep, 'guard post ×')
    rails = _stock(rep, 'guard rail ×')
    cap = _stock(rep, 'rail cap ×')
    # every rail row holds every run: bought feet cover the guard length twice
    guard_lf = float(re.search(r'(\d+) lf of 36" guard', _lines(rep, 'guard post ×')[0].notes).group(1))
    assert sum(s * n for s, n in rails.items()) >= 2 * guard_lf - 1e-6
    assert sum(s * n for s, n in cap.items()) >= guard_lf - 1e-6
    # the rail cap is one row of the rail boards
    assert {s: n * 2 for s, n in cap.items()} == rails
    assert posts >= 1


def test_deck_two_short_runs_that_fit_one_board_are_one_board():
    # 16 x 12 deck, stair at x = 120 in: front runs of 7 + 6 ft beside the stair
    rep = _deck()
    assert _stock(rep, 'guard rail ×') == {12: 4, 14: 2}
    assert _stock(rep, 'rail cap ×') == {12: 2, 14: 1}


# -- home: cantilever stock, posts, pads, ceiling beam, studs, downspouts ---

def _home_items(with_roof=True):
    F = 12.0
    rooms = [('Living', 0, 0, 22, 16), ('Kitchen', 22, 0, 14, 16), ('Bedroom 1', 36, 0, 12, 16),
             ('Dining', 0, 16, 20, 16), ('Hall', 20, 16, 28, 4), ('Bath', 20, 20, 8, 12),
             ('Bedroom 2', 28, 20, 10, 12), ('Bedroom 3', 38, 20, 10, 12),
             ('Laundry', 0, 32, 8, 16), ('Den', 8, 32, 12, 16)]
    items = [{'type': 'room', 'x': x * F, 'y': y * F, 'w': w * F, 'h': h * F, 'label': l}
             for l, x, y, w, h in rooms]

    def wall(a, b, c, d, t='exterior_6'):
        return {'type': 'wall', 'x1': float(a), 'y1': float(b), 'x2': float(c),
                'y2': float(d), 'wall_type': t}
    items += [wall(0, 0, 576, 0), wall(576, 0, 576, 384), wall(576, 384, 240, 384),
              wall(240, 384, 240, 576), wall(240, 576, 0, 576), wall(0, 576, 0, 0)]
    items += [wall(*c, 'interior') for c in (
        (432, 0, 432, 192), (240, 192, 576, 192), (240, 240, 576, 240),
        (240, 240, 240, 384), (0, 384, 240, 384), (336, 240, 336, 384),
        (456, 240, 456, 384), (96, 384, 96, 576))]
    if with_roof:
        items += [{'type': 'roof', 'x': 0.0, 'y': 0.0, 'w': 576.0, 'h': 384.0,
                   'label': '', 'pitch': 6, 'ridge': 'x'},
                  {'type': 'roof', 'x': 0.0, 'y': 384.0, 'w': 240.0, 'h': 192.0,
                   'label': '', 'pitch': 6, 'ridge': 'y'}]
    return items


def _home(extra=(), **kw):
    s = dict(floor_system='2x10', foundation_type='footer_block', include_roof=True,
             include_roofing=True, roof_pitch=6, rafter_overhang_ft=1.0,
             ground_snow_psf=30.0, door_count=0, window_count=0)
    s.update(kw)
    items = _home_items() + list(extra)
    return MaterialEstimator().run(items, EstimatorSettings(**s))


def test_beam_plies_break_on_posts():
    cover = MaterialEstimator._beam_cover_on_posts
    stock = [8, 10, 12, 14, 16]
    posts48 = [0, 8, 16, 24, 32, 40, 48]
    assert cover(48.0, posts48, stock) == {16: 3}
    assert cover(20.0, [0, 8, 16, 20], stock) == {8: 1, 12: 1}
    # a joint is never between posts: 24 ft on 8 ft posts is 16 + 8, not 12 + 12
    assert cover(24.0, [0, 8, 16, 24], stock) == {8: 1, 16: 1}


def test_home_cantilever_stock_posts_and_pads():
    rep = _home()
    # 3 plies: B1 48 ft = 3 x 16', B2 20 ft = 8' + 12', joints on posts
    # UX2-4a: posts at the 7.58 ft table spacing, so the ply joints land on a different grid
    assert _stock(rep, '3-ply 2x10 cantilever ×') == {16: 6, 14: 6, 8: 6}
    # one LVL ceiling beam (kitchen joists run across the ridge), 8 posts
    assert len(_lines(rep, 'LVL dropped ceiling beam')) == 1
    assert _stock(rep, 'PT 6x6 post') == {8: 3}
    posts = _lines(rep, 'PT 6x6 post')[0]
    assert '9 posts' in posts.notes and '10 cut pieces' in posts.notes   # UX2-4a: was 8 / 9
    pad = _lines(rep, 'footing pad')[0]
    assert abs(float(pad.qty) - 2.31) < 0.01, pad.qty
    for part in ('3 at 26" x 26" x 11"', '4 at 30" x 30" x 13"', '2 at 32" x 32" x 14"',
                 'R403.1.1', 'R401.4.1(1)', 'licensed PE'):
        assert part in pad.notes, (part, pad.notes)
    assert 'R507.3.1' not in pad.notes
    # a pad is at least as thick as it projects past the 5-1/2" post
    for side, thick in ((26, 11), (30, 13), (32, 14)):
        assert thick >= (side - 5.5) / 2.0
    # UX2-4a: the posts are at the table spacing, so no past-table estimate warning (the pad note
    # above still says a licensed PE sizes the beams and pads)
    assert not any('R602.7(2)' in w for w in rep.warnings)


def test_home_labels_say_cantilever_not_girder():
    from code_tables import KY_DEFAULTS
    from estimator import CodeChecker
    s = EstimatorSettings(floor_system='2x10', foundation_type='footer_block',
                          include_roof=True, roof_pitch=6, rafter_overhang_ft=1.0)
    chk = CodeChecker().run(_home_items(), s, KY_DEFAULTS.copy())
    rows = [i for i in chk.issues if i.element.startswith(('Girder', 'Cantilever'))]
    assert rows and all(r.location.lower().startswith('crawl space cantilever') for r in rows)
    assert all(r.check.startswith('Dropped floor Cantilever') for r in rows)
    assert not [i for i in chk.issues if 'girder' in (i.element + i.location + i.check + i.required).lower()]
    rep = _home()
    for l in rep.lines:
        if 'hip girder' not in l.description.lower():
            assert 'girder' not in l.description.lower(), l.description


def test_home_ceiling_joists_run_across_the_ridge_and_one_lvl_is_listed():
    # Kitchen is 14 x 16 ft under an E-W gable: joists run N-S (16 ft, across
    # the ridge), so no beam stands at the open Living/Kitchen line.
    rep = _home()
    lvl = _lines(rep, 'LVL dropped ceiling beam')
    assert [l.description for l in lvl] == ["LVL dropped ceiling beam × 20'"]


def test_home_studs_one_king_a_side_and_interior_branch_ends_2x4():
    wins = [{'type': 'window', 'x1': 100.0, 'y1': 0.0, 'x2': 148.0, 'y2': 0.0, 'height': 36.0},
            {'type': 'window', 'x1': 300.0, 'y1': 0.0, 'x2': 348.0, 'y2': 0.0, 'height': 36.0}]
    rep = _home(extra=wins)
    ext = [l for l in rep.lines if '2x6 stud ×' in l.description][0]
    inn = [l for l in rep.lines if '2x4 stud ×' in l.description
           and 'gable' not in l.description][0]
    # two 48 in windows: 1 king a side = 4 kings (was 8)
    assert '4 king + ' in ext.notes and '18 at wall-T' in ext.notes, ext.notes
    # the two interior branch ends at (20, 32) are 2x4 studs
    assert '21 at wall-T' in inn.notes, inn.notes
    # a 48 in window (49 in RO): 1 king a side below 140 mph, 2 only above
    from estimator import _opening_trimmers
    assert _opening_trimmers(49.0, 115) == (2, 2)
    assert _opening_trimmers(49.0, 150) == (4, 2)
    assert _opening_trimmers(37.0) == (2, 2)


def test_home_downspouts_use_the_eave_run_net_of_the_ell():
    rep = _home()
    ds = _lines(rep, 'downspout')[0]
    assert int(ds.qty) == 5 and '5 downspouts' in ds.notes, ds.notes


def test_cmu_note_does_not_cite_the_room_area_section():
    rep = _home()
    cmu = _lines(rep, 'CMU concrete block')[0]
    assert 'R304.1' not in cmu.notes and 'R317.1' in cmu.notes and 'R408' in cmu.notes
    assert not [l for l in rep.lines if 'R304.1' in (l.notes or '')]


def test_pole_barn_spare_sheets_are_the_longest_gable_sheet():
    s = EstimatorSettings(
        building_type='pole_barn', building_sections=[dict(label='Main', width_ft=30, length_ft=40)],
        pb_col_height_ft=16)
    rep = MaterialEstimator().run([], s)
    spare = _lines(rep, 'wall panel, spare')
    assert [(l.description, int(l.qty)) for l in spare] == [
        ('Metal wall panel, spare × 252"', 2)]
    assert 'longest gable sheet' in spare[0].notes


def test_ux2_4c_pole_barn_spares_stay_at_the_full_peak_with_centered_overhead_doors():
    """UX2-4c (owner + GC 2, Dec 12 2026): 2 spare full-height sheets, always cut at the full gable
    peak, even when overhead doors are centered on both gable ends (they trim the peak sheets)."""
    def _run(doors):
        items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}] + doors
        s = EstimatorSettings(building_type='pole_barn', pb_col_height_ft=12,
                              building_sections=[dict(label='Main', width_ft=30, length_ft=40)])
        return MaterialEstimator().run(items, s)

    def _door(y):
        return {'type': 'door', 'id': 'oh%d' % y, 'x': 120, 'y': y, 'width': 120, 'height': 96,
                'rotation': 0, 'door_style': 'overhead'}
    plain = _lines(_run([]), 'wall panel, spare')
    both = _run([_door(0), _door(480)])
    spare = _lines(both, 'wall panel, spare')
    assert [(l.description, int(l.qty)) for l in plain] == [('Metal wall panel, spare × 204"', 2)]
    assert [(l.description, int(l.qty)) for l in spare] == [('Metal wall panel, spare × 204"', 2)]
    # the doors really did trim the peak gable sheets (over-door cuts exist), so the spares are
    # the only 204 in sheets left
    assert _lines(both, 'over the overhead door')
    assert not [l for l in _lines(both, 'gable end × 204"') if 'over the overhead' not in l.description]
