# -*- coding: utf-8 -*-
"""
DennCad qb-gc3 (Nov 29 2026): GC's 10 estimator fixes and the owner's five
defaults (GC transcript, owner answers 1-5 and "All 10 fixes plus my
answers, with code warnings").

  A  house girder 3-ply 2x10, posts every 8 ft; past Table R602.7(2) is a
     warning, not a change.          B  one center beam up to 40 ft, 2x10
     joists at 16" lapping over it; a joist-table warning only.
  C  wall metal: the 2 spare sheets replace the 10% (unchanged).
  D  wall sheet = wall height (16 ft wall: 192").
  E  flat stringers / furring on metal siding only, none over OSB.
  1  2x12 and 12" o.c. floor options     2  baths drawn or named only
  3  overhead door jamb posts footed; no grid post in the opening
  4  house metal roof ridge cap, closures, screws by the box
  5  metal walls: metal trim, no vinyl   6  10% on footing, CMU, mudsill
  7  Prefer 2-ply on house girders       8  pole barn headers/sills nested
  9  freestanding deck: no ledger, posts under beams
  10 purlin size per supplier/PE note

Run:  python -m pytest test_qb_gc3.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import EstimatorSettings, MaterialEstimator  # noqa: E402
from test_qb_port1f import go, house  # noqa: E402
from test_qb_port1_takeoff import W  # noqa: E402
import test_takeoff_accuracy as T  # noqa: E402

CHAR = '#535654'


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _q(rep, *subs):
    return sum(float(ln.qty) for ln in _lines(rep, *subs))


def _h30x40(openings=True):
    walls = [W(0, 0, 360, 0), W(360, 0, 360, 480), W(360, 480, 0, 480), W(0, 480, 0, 0)]
    items = walls + [dict(type='room', x=0, y=0, w=360, h=480, label='Main')]
    if openings:
        items += [dict(type='door', x=150, y=0, width=36, height=80),
                  dict(type='window', x1=40, y1=0, x2=76, y2=0),
                  dict(type='window', x1=200, y1=480, x2=236, y2=480)]
    return items


def _metal(items):
    out = []
    for it in items:
        d = dict(it)
        if it.get('type') == 'wall':
            d['cladding'] = 'metal'
            d['color'] = CHAR
        out.append(d)
    return out


def _metal_house(**kw):
    return go(_metal(_h30x40()), roof_pitch=4, roofing_type='metal', roof_framing='truss',
              truss_type='fink', include_siding=True, include_roofing=True,
              include_trim=True, include_roof=True, **kw)


def _barn(openings, eave=16, **kw):
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}]
    s = dict(building_type='pole_barn', pb_col_height_ft=eave, pb_col_spacing_ft=8,
             pb_truss_spacing_ft=8, include_roofing=True,
             building_sections=[{'label': 'Barn', 'width_ft': 30, 'length_ft': 40}])
    s.update(kw)
    return MaterialEstimator().run(items + list(openings), EstimatorSettings(**s))


OH2 = [dict(type='door', x=96, y=0, width=168, height=168, door_style='overhead'),
       dict(type='door', x=96, y=480, width=168, height=168, door_style='overhead')]


# -- A / B / 7: house girder and one center beam -----------------------------

def test_house_girder_is_3ply_2x10_with_posts_tightened_to_the_table():
    rep = go(_h30x40())
    g = _lines(rep, '-ply', 'cantilever ×')
    assert {ln.description.split(' cantilever')[0] for ln in g} == {'3-ply 2x10'}
    # UX2-4a (owner + GC 2, Dec 12 2026): posts never past Table R602.7(2); 30 ft table width
    # reads 7'-4" (7.33 ft), so the 8 ft setting is tightened, not kept.
    assert "max 7'-4\"" in g[0].notes and 'Posts tightened from 8 ft to 7.33 ft' in g[0].notes
    assert 'Posts about every 7.33 ft (7 under each cantilever)' in g[0].notes
    assert 'Code warning; not changed' not in g[0].notes
    assert not any('is past IRC Table R602.7(2)' in w for w in rep.warnings)


def test_one_center_beam_up_to_40ft_warns_on_the_joist_table():
    rep = go(_h30x40())
    assert '1 dropped cantilever' in _lines(rep, '-ply', 'cantilever ×')[0].notes
    assert int(_q(rep, '6x6 post ×')) == 7            # 40 ft / 7.33 ft table spacing: 6 bays
    assert int(_q(rep, '2x10 joist ×')) == 64            # 2 x 15 ft bays, lapped
    assert any('15.0 ft bay each side of the center beam' in w
               and 'the table wants 2x12' in w for w in rep.warnings)
    m = MaterialEstimator()
    s = EstimatorSettings(foundation_type='footer_block')
    assert m._floor_beam_lines(40 * 12.0, '2x10', 16, s) == 1
    assert m._floor_beam_lines(41 * 12.0, '2x10', 16, s) == 2


def test_prefer_2ply_picks_a_2ply_girder_and_tightens_posts():
    rep = go(house(), prefer_2ply_beams=True)
    g = _lines(rep, '-ply', 'cantilever ×')
    assert g and all(ln.description.startswith('2-ply 2x12') for ln in g)
    assert 'Prefer 2-ply: the posts are tightened' in g[0].notes
    assert int(_q(rep, '4x4 post ×')) == 8      # 2-ply girder keeps 4x4 (GC-A31 is 3-ply only)


# -- 1: 2x12 and 12" o.c. floor options ---------------------------------------

def test_2x12_and_12oc_floor_systems():
    m = MaterialEstimator()
    assert m._floor_system_key(EstimatorSettings(floor_system='2x12')) == '2x12'
    assert m._floor_system_key(EstimatorSettings(floor_system='2x12_12')) == '2x12'
    assert m._floor_system_key(EstimatorSettings(floor_system='2x10_12')) == '2x10'
    r12 = go(_h30x40(), floor_system='2x12')
    j = _lines(r12, '2x12 joist ×')
    assert [(ln.description, int(ln.qty)) for ln in j] == [("2x12 joist × 16'", 64)]
    assert 'Bay-length pieces lap over the cantilever' in j[0].notes
    assert _lines(r12, '2x12 rim joist') and not _lines(r12, '2x10 joist ×')
    assert not any('Floor joists:' in w for w in r12.warnings)     # 2x12 fits 15 ft
    oc = go(_h30x40(), floor_system='2x10_12')
    assert '12" o.c.' in _lines(oc, '2x10 joist ×')[0].notes
    assert _q(oc, '2x10 joist ×') > _q(go(_h30x40()), '2x10 joist ×')


# -- 2: baths -----------------------------------------------------------------

def test_baths_are_drawn_or_named_only():
    rep = go(_h30x40())
    pipe = _lines(rep, 'drain pipe 3"')[0]
    assert '(1 bath est.; no bathroom drawn or named' in pipe.notes
    assert any('no bathroom is drawn or named' in w for w in rep.warnings)
    named = go(_h30x40() + [dict(type='room', x=0, y=0, w=96, h=96, label='Bath'),
                            dict(type='room', x=264, y=0, w=96, h=96, label='Master Bath')])
    assert '(2 bath est.)' in _lines(named, 'drain pipe 3"')[0].notes


# -- 3 / 8 / 10 / D: pole barn -------------------------------------------------

def test_overhead_door_jamb_posts_get_holes_and_grid_posts_leave_the_opening():
    rep = _barn(OH2)
    # OWNER7 (GC re-check): 12 columns (6 grid posts left out in the doors) + 4
    # jambs = 16 holes; the column base bracket line is gone on purpose (the
    # uplift anchor / footing pad is one per embedded column).
    assert int(_q(rep, 'column ×')) == 12
    holes = _lines(rep, 'post hole concrete')[0]
    assert int(holes.qty) == 16 and '12 wall posts + 4 overhead door jamb posts' in holes.notes
    assert not _lines(rep, 'column base bracket')
    assert int(_q(rep, 'column uplift anchor')) == 16
    assert int(_q(rep, 'garage door jamb post')) == 4
    plain = _barn([])
    assert int(_q(plain, 'column ×')) == int(_q(plain, 'post hole concrete')) == 18


def test_barn_headers_and_sills_nest_into_stock_boards():
    win = [dict(type='window', x1=0, y1=y, x2=0, y2=y + 36, height=36) for y in (126, 222, 318)]
    rep = _barn(win + [dict(type='door', x=0, y=24, width=36, height=80)])
    hdr = {ln.description: int(ln.qty) for ln in _lines(rep, '2x6 header ×')}
    assert hdr == {"2x6 header × 14' (door & window)": 2}, hdr    # 8 x 3.5 ft = 28 lf (B3 GC 11:32: 14 ft is stock, was 16 ft)
    sill = {ln.description: int(ln.qty) for ln in _lines(rep, 'window sill ×')}
    assert sill == {"2x4 window sill × 10'": 1}, sill            # 3 x 3 ft


def test_wall_sheet_is_the_wall_height_and_purlins_are_2x4_at_24_with_pe_note():
    rep = _barn([])
    assert [ln.description for ln in _lines(rep, "metal wall panel (3'")] == [
        "Metal wall panel (3' wide × 16' tall)"]
    assert '\n28@192"\n' in rep.render_list() or '\n30@192"\n' in rep.render_list()
    p = _lines(rep, 'purlin')[0]
    # Owner 8:35 PM CT: purlins stay 2x4 at 24" plus the supplier/PE note.
    assert p.description == '2x4 purlin (roof nailer)'
    assert p.notes.startswith('860 lf @ 24" o.c.')
    assert 'Purlin size and spacing per supplier/PE for the 8 ft truss spacing' in p.notes
    # C: the 2 spare sheets stand in for the waste (no extra 10%).
    assert int(_q(rep, 'wall panel, spare')) == 2


# -- 4 / 5 / E: metal-clad house -----------------------------------------------

def test_house_metal_roof_has_ridge_cap_closures_and_boxed_screws():
    rep = _metal_house()
    assert _lines(rep, 'ridge cap (metal')
    assert _lines(rep, 'inside closure strip') and _lines(rep, 'outside closure strip')
    sc = _lines(rep, 'metal roofing screws w/ neoprene washer (250-ct box)')
    assert sc and sc[0].unit == 'boxes' and '1 screw per sqft' in sc[0].notes
    assert not _lines(rep, 'metal roofing screws (1 lb box)')


def test_all_metal_walls_get_metal_trim_and_no_vinyl():
    rep = _metal_house()
    for word in ('vinyl siding', 'vinyl j-channel', 'vinyl starter', 'corner post'):
        assert not _lines(rep, word), word
    corner = _lines(rep, 'outside corner trim (metal')
    assert corner and corner[0].display.endswith('outside corner trim (metal)')
    assert '@' in corner[0].display and '"' in corner[0].display
    assert _lines(rep, 'base trim (metal') and _lines(rep, 'j-mold (metal')
    assert _lines(rep, 'house wrap') or _lines(rep, 'housewrap')


def test_stringers_are_metal_only_and_not_over_osb():
    sheathed = _metal_house()
    assert _lines(sheathed, '7/16" OSB wall sheathing')
    assert not _lines(sheathed, 'stringer') and not _lines(sheathed, 'siding nailer')
    bare = _metal_house(include_walls=False)
    s = _lines(bare, 'flat stringer / furring')
    assert s and not _lines(bare, 'siding nailer')
    assert not _lines(go(_h30x40(), include_walls=False), 'stringer')


# -- 6: waste on footing concrete, CMU and mudsill ------------------------------

def test_footing_cmu_and_mudsill_take_10pct():
    rep = go(_h30x40())
    ftg = _lines(rep, 'footing concrete (ready-mix)')
    assert any('+ 10% waste' in ln.notes for ln in ftg if not ln.description.lower().startswith('cantilever'))
    cmu = _lines(rep, 'cmu concrete block')[0]
    assert int(cmu.qty) == 693 and '+ 10% waste' in cmu.notes  # B3 GC 14:53: 6 courses at 24 in floor (was 462)
    sill = _lines(rep, 'mudsill')
    assert all('140 lf perimeter + 10% waste = 154 lf in stock boards' in ln.notes for ln in sill)
    assert sum(int(ln.qty) * int(ln.description.split('(')[1].split(' ft')[0]) for ln in sill) >= 154


# -- 9: freestanding deck ------------------------------------------------------

def test_freestanding_deck_has_no_ledger_and_posts_only_under_beams():
    s = T._settings([{'label': 'Deck', 'width_ft': 12, 'length_ft': 16}], building_type='deck',
                    num_stories=1, foundation_type='posts', floor_system='', roof_framing='stick',
                    include_roof=False, include_roofing=False)
    rep = MaterialEstimator().run([], s)
    assert not _lines(rep, 'ledger')
    beam = _lines(rep, '-ply', 'cantilever beam ×')
    assert 'Freestanding, no ledger: one more 2-2x10 beam line' in beam[0].notes
    assert int(_q(rep, '-ply', 'cantilever beam ×')) == 4       # 2 lines x 2 plies x 16'
    assert int(_q(rep, '4x4 post ×')) == 6 == int(_q(rep, 'sonotube tube form'))
    assert int(_q(rep, 'bc post cap')) == 6


def test_past_table_post_spacing_is_an_error_and_the_takeoff_uses_the_table_spacing():
    # UX2-4a (owner + GC 2, Dec 12 2026): a drawn post spacing past Table R602.7(2) is an ERROR
    # (no owner-default WARN); the takeoff and plan use the table maximum instead.
    from code_tables import KY_DEFAULTS
    from estimator import CodeChecker
    room = [{'type': 'room', 'id': 'm', 'x': 0, 'y': 0, 'w': 492, 'h': 720,
             'label': 'Main'}]

    def rows(sp):
        kw = dict(foundation_type='footer_block', building_type='building',
                  num_stories=1, post_spacing_x_ft=sp, post_spacing_y_ft=sp)
        rep = MaterialEstimator().run([dict(i) for i in room], EstimatorSettings(**kw))
        chk = CodeChecker().run([dict(i) for i in room], EstimatorSettings(**kw),
                                KY_DEFAULTS.copy())
        return rep, [i for i in chk.issues
                     if i.element.startswith(('Girder', 'Cantilever'))]

    rep8, r8 = rows(8)
    assert [(r.severity, r.provided) for r in r8] == [('ERROR', '8 ft between posts (drawn)')]
    assert r8[0].required.startswith('max 7\'-7" (13.7 ft tributary'), r8[0].required
    assert r8[0].required.endswith('3-ply 2x10, one floor); the drawn 8 ft post spacing is past '
                                   'the table, so the takeoff and plan use 7.58 ft'), r8[0].required
    assert 'unbraced 2x8, 2x10 or 2x12 uses x0.70' in r8[0].check
    assert any('3-ply 2x10 cantilever' in ln.description for ln in rep8.lines)
    _rep10, r10 = rows(10)
    assert [(r.severity, r.provided) for r in r10] == [('ERROR', '10 ft between posts (drawn)')]


def test_every_deck_beam_has_posts_no_more_than_8ft_apart():
    # Owner 8:27 PM CT: "we still need posts every 8 ft". Every deck beam
    # (the one opposite the ledger, a freestanding deck's back beam, and
    # supplier/PE beams) gets posts no more than 8 ft apart, even where
    # Table R507.5 would let them spread farther.
    from test_r15_items import _house_and_deck
    M = MaterialEstimator
    assert M._deck_posts_per_beam(16, 9.4) == 3      # 8 ft
    assert M._deck_posts_per_beam(20, 10.75) == 4    # 6'-8" (was 3 at 10 ft)
    assert M._deck_posts_per_beam(26, None) == 5     # PE beam: 6'-6" (was 3)
    assert M._posts_per_beam(20, 10.75) == 3         # table helper unchanged

    def deck(w, length):
        s = T._settings([{'label': 'Deck', 'width_ft': w, 'length_ft': length}],
                        building_type='deck', num_stories=1, foundation_type='posts',
                        floor_system='', roof_framing='stick', include_roof=False,
                        include_roofing=False)
        return MaterialEstimator().run([], s)

    # Freestanding standalone decks: 2 beam lines, same post count each.
    for w, length, per_beam in ((12, 16, 3), (16, 24, 4), (12, 20, 4), (10, 26, 5)):
        rep = deck(w, length)
        beam = _lines(rep, 'cantilever beam ×')[0]
        assert f'({per_beam} posts under each beam)' in beam.notes, beam.notes
        assert '2 beam lines in all' in beam.notes
        assert length / (per_beam - 1) <= 8.0
        assert int(_q(rep, 'post ×')) == 2 * per_beam

    def house_deck(hx=0, **kw):
        s = T._settings([], post_height_ft=3.0, num_stories=1, **kw)
        items = _house_and_deck(312, 144, hx=hx)
        return MaterialEstimator().run(items, s)

    def deck_posts(rep):
        return [ln for ln in rep.lines if 'Deck' in (ln.category or '')
                and 'post ×' in ln.description and 'guard' not in ln.description]

    # 26 ft attached deck: one beam opposite the ledger, 5 posts (6'-6").
    att = deck_posts(house_deck())
    assert int(att[0].qty) == 5 and att[0].notes.startswith('5 per beam')
    # Freestanding house deck: 2 beams (one where the ledger would be).
    free = deck_posts(house_deck(hx=600))
    assert int(free[0].qty) == 10 and free[0].notes.startswith('5 per beam')
    # Supplier/PE beam (snow over 40 psf): still posts every 8 ft, noted.
    pe = deck_posts(house_deck(ground_snow_psf=50))
    assert int(pe[0].qty) == 5
    assert pe[0].notes.endswith('Posts no more than 8 ft apart (owner rule).')

