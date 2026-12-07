# -*- coding: utf-8 -*-
"""
DennCad qb-port1f: the house floor's cantilever (center beam), the joist
table, drywall sheets and thickness.

Owner words (GC transcript Nov 28 and 1:21 AM CT Nov 29, see the vault note
OWNER-WORDING.md): joists always span the shortest width of the structure
and the cantilever runs the other way, down the middle; the house Girder
section is called Cantilever; drywall is 4x8, 4x10 and 4x12 with 5/8" on
ceilings framed 24" o.c., 1/2" at 16" o.c. and 1/2" on walls, and the
thickness can be overridden.
Estimator only (no Qt).
"""
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import EstimatorSettings, MaterialEstimator
import test_takeoff_accuracy as T
from test_qb_port1_takeoff import W
from code_tables import max_girder_span_in, min_floor_joist


def R(x, y, w, h, label):
    return dict(type='room', x=x, y=y, w=w, h=h, label=label)


# A 27 x 45 ft 3 bed / 2 bath: 324 x 540 in, rooms fill the rectangle.
ROOMS = [R(0, 0, 324, 180, 'Living'), R(0, 180, 180, 144, 'Kitchen'),
         R(180, 180, 144, 96, 'Bath 1'), R(180, 276, 144, 48, 'Hall'),
         R(0, 324, 162, 216, 'Bed 1'), R(162, 324, 162, 108, 'Bed 2'),
         R(162, 432, 108, 108, 'Bed 3'), R(270, 432, 54, 108, 'Bath 2')]
EXT = [W(0, 0, 324, 0), W(324, 0, 324, 540), W(324, 540, 0, 540),
       W(0, 540, 0, 0)]
INT = [W(0, 324, 324, 324), W(162, 324, 162, 540), W(162, 432, 324, 432),
       W(270, 432, 270, 540), W(180, 180, 180, 324), W(180, 276, 324, 276)]
OPEN = [dict(type='door', x=150, y=0, width=36, height=80),
        dict(type='door', x=100, y=324, width=30, height=80),
        dict(type='window', x1=20, y1=0, x2=56, y2=0),
        dict(type='window', x1=20, y1=540, x2=56, y2=540),
        dict(type='window', x1=324, y1=60, x2=324, y2=96),
        dict(type='window', x1=0, y1=400, x2=0, y2=436)]


def house(rotate=False):
    items = [dict(i) for i in EXT + INT + ROOMS + OPEN]
    if not rotate:
        return items
    out = []
    for i in items:                       # swap x and y: a 45 x 27 plan
        d = dict(i)
        for a, b in (('x', 'y'), ('x1', 'y1'), ('x2', 'y2'), ('w', 'h')):
            if a in d and b in d:
                d[a], d[b] = d[b], d[a]
        out.append(d)
    return out


def go(items, **kw):
    kw.setdefault('num_stories', 1)
    kw.setdefault('building_type', 'building')
    kw.setdefault('foundation_type', 'footer_block')
    kw.setdefault('floor_system', '2x10')
    return MaterialEstimator().run(items, T._settings([], **kw))


def lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s in ln.description.lower() for s in subs)]


def beam(rep):
    """The cantilever plies lines, e.g. 3-ply 2x12 cantilever x 16 ft stock."""
    return [ln for ln in rep.lines
            if re.match(r"\d-ply \S+ cantilever × ", ln.description)]


def qty(rep, *subs):
    return sum(float(ln.qty) for ln in lines(rep, *subs))


def stock_lf(rep, *subs):
    """Total feet of the stock boards on the lines (qty x the x N' length)."""
    tot = 0.0
    for ln in (beam(rep) if subs == ('cantilever ×',) else lines(rep, *subs)):
        m = re.search(r"× (\d+)'", ln.description)
        tot += float(ln.qty) * int(m.group(1))
    return tot


# ── item 2: one cantilever down the long side ────────────────────────────────

def test_rooms_filling_the_footprint_are_one_floor_and_one_beam():
    rep = go(house())
    g = beam(rep)
    assert g and all(ln.subsection == 'Cantilever' for ln in g)
    assert g[0].notes.startswith('crawl space: joist span 27.0 ft is over 8 ft, '
                                 'so 1 dropped cantilever'), g[0].notes
    assert '13.5 ft bays' in g[0].notes
    assert len({ln.description.split(' cantilever')[0] for ln in g}) == 1
    plies = int(g[0].description[0])
    # The beam is the 45 ft side: at least 45 ft of every ply, and no more
    # than the stock boards that nest 45 ft (45 ft is never short-changed).
    assert plies * 45 <= stock_lf(rep, 'cantilever ×') <= plies * 45 + plies * 12
    # One girder line only (not one per room).
    assert not [ln for ln in rep.lines if 'girder' in ln.description.lower()
                and ln.notes.startswith('crawl space') and ln is not g[0]]


def test_the_same_house_every_way_it_is_entered_gives_the_same_beam():
    a = go(house())
    b = go(house() + [dict(type='joist_fill', x=0, y=0, w=324, h=540,
                           spacing=16)])
    c = go([], building_sections=[{'label': 'Main', 'width_ft': 27,
                                   'length_ft': 45}])
    d = go(house(rotate=True))
    for rep in (b, c, d):
        for words in (('cantilever ×',), ('blocking at cantilever',), ('6x6 post ×',),
                      ('nails (cantilever plies)',)):
            pick = beam if words == ('cantilever ×',) else (lambda r: lines(r, *words))
            assert [(l.description, l.qty) for l in pick(rep)] == \
                [(l.description, l.qty) for l in pick(a)], words


def test_27x45_beam_blocking_and_posts_are_not_per_room():
    rep = go(house())
    # Before (037ff84): five girder groups (one per room), 244+ LF, 18 posts.
    # B3 GC-A13 nests the blocks into stock boards; GC-A31: 6x6 under 3-ply.
    assert qty(rep, 'blocking at cantilever') == 3
    assert qty(rep, '6x6 post ×') == 7
    assert qty(rep, 'cantilever post footing concrete') > 0


def test_posts_follow_the_beam_table_spacing():
    # 2-2x10 at a 27 ft table width: R602.7(2) says 6'-2 1/4" (74.25").
    mx = max_girder_span_in(2, '2x10', 27.0, 1)
    assert mx == 74.25
    rep = go(house(), post_spacing_x_ft=6.0, post_spacing_y_ft=6.0)
    g = beam(rep)
    assert all(ln.description.startswith('2-ply 2x10 cantilever') for ln in g)
    posts = int(qty(rep, '4x4 post'))
    assert posts == len(MaterialEstimator()._grid_positions(540.0, 72.0)) == 9
    assert 540.0 / (posts - 1) <= mx           # every gap inside the table
    assert 90 <= stock_lf(rep, 'cantilever ×') <= 2 * (45 + 12)


def test_a_footprint_that_is_not_a_filled_rectangle_keeps_one_floor_per_room():
    rooms = [R(0, 0, 240, 360, 'Main'), R(240, 0, 120, 120, 'Wing')]
    rep = go([dict(r) for r in rooms])
    notes = [ln.notes for ln in rep.lines
             if 'cantilever' in ln.description.lower()
             and 'cantilever beam' not in ln.description.lower()
             and ln.notes.startswith('crawl space')]
    assert len(notes) == 2, notes            # 20 ft and 10 ft spans, each over 8


def test_drawn_joist_fills_are_kept_as_drawn():
    fills = [dict(type='joist_fill', x=0, y=y, w=324, h=180, spacing=16)
             for y in (0, 180, 360)]
    rep = go(house() + fills)
    notes = [ln.notes for ln in rep.lines
             if 'cantilever' in ln.description.lower()
             and 'cantilever beam' not in ln.description.lower()
             and ln.notes.startswith('crawl space')]
    assert len(notes) == 3 and all('joist span 15.0 ft' in n for n in notes)


# ── item 1: Cantilever, not Girder, on the house list ────────────────────────

def test_house_floor_section_is_named_cantilever():
    rep = go(house())
    text = rep.render_list()
    assert '\nFloor\n\nCantilever\n' in text
    assert '\nGirder\n' not in text
    assert any(ln.subsection == 'Cantilever' for ln in rep.lines)
    # Line names and notes say cantilever; the Code Check still reads them.
    from code_checks_irc import takeoff_girder_groups
    assert len(takeoff_girder_groups(rep.lines)) == 1


def test_second_floor_cantilever_section_and_pole_barn_girts_unchanged():
    two = go(house(), num_stories=2,
             building_sections=[], foundation_type='footer_block')
    subs = {ln.subsection for ln in two.lines if ln.subsection}
    assert 'Cantilever' in subs
    assert not any('girder' == s.lower() or s.lower().endswith(' girder')
                   for s in subs), subs
    barn = MaterialEstimator().run(
        [R(0, 0, 360, 480, 'Barn')], EstimatorSettings(building_type='pole_barn'))
    assert any('Girts' in ln.category for ln in barn.lines)


# ── item 3: floor joists read the No. 2 species table ────────────────────────

def test_takeoff_floor_joist_is_the_species_table_not_the_legacy_one():
    M = MaterialEstimator()
    sp = EstimatorSettings()                           # default SP, as Code Check
    assert M._lumber_species(sp) == 'SP'
    legacy = min_floor_joist(15.0, 16)                 # DF Select Structural
    assert legacy == '2x10'
    assert M._takeoff_floor_joist(15.0, 16, sp) == '2x12' \
        == min_floor_joist(15.0, 16, 'SP')
    for species in ('SP', 'DF-L', 'HF', 'SPF'):
        s = EstimatorSettings(lumber_species=species)
        for span in (10.0, 13.5, 14.0, 15.0, 16.0):
            for oc in (12, 16, 24):
                assert M._takeoff_floor_joist(span, oc, s) \
                    == min_floor_joist(span, oc, species)


def test_half_the_short_width_is_what_the_joist_is_checked_at():
    # 27 ft wide: one beam leaves 13.5 ft, inside 2x10 at 16" o.c. for SP
    # No. 2 (14'-0"), so one beam line. qb-gc3 owner default B: a 31 ft
    # width (15.5 ft, over it for SP) keeps the one center beam and warns;
    # past 40 ft the joist table count stands (41 ft: 2).
    M = MaterialEstimator()
    s = T._settings([], foundation_type='footer_block')
    assert M._floor_beam_lines(27 * 12.0, '2x10', 16, s) == 1
    assert M._floor_beam_lines(31 * 12.0, '2x10', 16, s) == 1
    assert M._floor_beam_lines(41 * 12.0, '2x10', 16, s) == 2


# ── item 4: drywall sheets and thickness ─────────────────────────────────────

def test_sheet_pick_buys_the_least_board_and_a_tie_keeps_4x8():
    M = MaterialEstimator
    assert M._dw_sheets(0) == (8, 0)
    assert M._dw_sheets(1337.5) == (8, 42)     # 1344 / 1360 / 1344: tie, 4x8
    assert M._dw_sheets(1000.0) == (10, 25)    # 1024 / 1000 / 1008
    assert M._dw_sheets(1580.0) == (12, 33)    # 1600 / 1600 / 1584
    for area in (50, 333, 777, 1234.5, 2780, 5086):
        ft, n = M._dw_sheets(area)
        assert ft in (8, 10, 12) and n * 4 * ft >= area
        assert all(n * 4 * ft <= math.ceil(area / (4 * f)) * 4 * f
                   for f in (8, 10, 12))


def _dw(rep):
    walls = lines(rep, 'drywall walls')
    ceil = lines(rep, 'drywall ceiling')
    return walls, ceil


def test_default_thickness_walls_half_ceiling_by_framing():
    truss24 = go(house())                                   # trusses at 24"
    w, c = _dw(truss24)
    assert [l.description[:3] for l in w] == ['1/2'] and 'drywall walls' in w[0].description
    assert [l.description[:3] for l in c] == ['5/8'] and 'framing 24" o.c.' in c[0].notes
    stick16 = go(house(), roof_framing='stick', rafter_spacing=16)
    assert _dw(stick16)[1][0].description.startswith('1/2"')
    stick24 = go(house(), roof_framing='stick', rafter_spacing=24)
    assert _dw(stick24)[1][0].description.startswith('5/8"')
    for rep in (truss24, stick16, stick24):
        for ln in _dw(rep)[0] + _dw(rep)[1]:
            assert re.search(r'\(4x(8|10|12) sheet\)', ln.description)


def test_a_ceiling_under_another_floor_hangs_on_the_floor_framing():
    rooms = [dict(R(0, 0, 360, 288, 'Down'), _story=1),
             dict(R(0, 0, 360, 288, 'Up'), _story=2)]
    rep = go(rooms, num_stories=2, roof_framing='truss', truss_spacing_in=24.0)
    ceil = lines(rep, 'drywall ceiling')
    kinds = sorted(l.description[:3] + '|' + l.notes.split('(')[-1] for l in ceil)
    assert len(ceil) == 2, kinds
    assert any(l.description.startswith('1/2"') and 'framing 16" o.c.' in l.notes
               for l in ceil)
    assert any(l.description.startswith('5/8"') and 'framing 24" o.c.' in l.notes
               for l in ceil)


def test_drywall_thickness_override_changes_the_label_not_the_sheets():
    base = go(house())
    over = go(house(), drywall_wall_in=0.625, drywall_ceiling_in=0.5)
    (bw,), (bc,) = _dw(base)
    (ow,), (oc,) = _dw(over)
    assert ow.description.startswith('5/8" drywall walls') and '(set)' in ow.notes
    assert oc.description.startswith('1/2" drywall ceiling') and '(set)' in oc.notes
    assert (ow.qty, oc.qty) == (bw.qty, bc.qty)
    assert ow.description.split('(')[1] == bw.description.split('(')[1]
    odd = go(house(), drywall_ceiling_in=0.75)
    assert _dw(odd)[1][0].description.startswith('3/4" drywall ceiling')
    # zero or junk is the rule again
    for junk in (0, 0.0, None, -1, 'x'):
        rep = go(house(), drywall_wall_in=junk, drywall_ceiling_in=junk)
        assert [(l.description, l.qty) for l in _dw(rep)[0] + _dw(rep)[1]] == \
            [(l.description, l.qty) for l in _dw(base)[0] + _dw(base)[1]], junk


def test_drywall_area_is_the_same_as_before_the_sheets_changed():
    rep = go(house())
    w, c = _dw(rep)
    m = re.search(r'\(4x(\d+) sheet\)', w[0].description)
    area = float(re.match(r'(\d+) sqft', w[0].notes).group(1))
    assert float(w[0].qty) * 4 * int(m.group(1)) >= area * 1.1 - 1e-6


if __name__ == '__main__':
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith('test_') and callable(f)]
    for n, f in tests:
        f()
        print(n, 'PASS')
