# -*- coding: utf-8 -*-
"""
DennCad qb-port1: the takeoff reads the port1 keys.

Doors: door_style (overhead, open, glass, storefront).
Walls: thickness_in (stud size), cladding + color (metal panels), wainscot
(metal / stone) with wainscot_height_in, wainscot_color, stone_style.

Old drawings carry none of these keys and must take off exactly as before:
the no-op tests below and test_material_list_format.PINNED_DIGESTS.
Estimator only (no Qt), so this file also runs where PySide6 is missing.
"""
import hashlib
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import (HOUSE_SECTIONS, EstimatorSettings, MaterialEstimator,
                       render_material_list)
import test_takeoff_accuracy as T

ROOM = dict(type='room', x=0, y=0, w=384, h=288, label='Living')
WINDOW = dict(type='window', x1=60, y1=288, x2=96, y2=288)
DOOR = dict(type='door', x=180, y=0, width=36, height=80)


def W(x1, y1, x2, y2, **kw):
    return dict(type='wall', x1=x1, y1=y1, x2=x2, y2=y2, **kw)


def rect(**by_side):
    """South, east, north, west walls of the 32 x 24 ft room, each with the
    keys given for its side ('s', 'e', 'n', 'w')."""
    return [W(0, 0, 384, 0, **by_side.get('s', {})),
            W(384, 0, 384, 288, **by_side.get('e', {})),
            W(384, 288, 0, 288, **by_side.get('n', {})),
            W(0, 288, 0, 0, **by_side.get('w', {}))]


def run(walls=None, doors=None, extra=(), **kw):
    kw.setdefault('num_stories', 1)
    kw.setdefault('building_type', 'building')
    items = ([dict(w) for w in (walls if walls is not None else rect())]
             + [dict(ROOM), dict(WINDOW)]
             + [dict(d) for d in (doors if doors is not None else [DOOR])]
             + [dict(x) for x in extra])
    return MaterialEstimator().run(items, T._settings([], **kw))


def rows(rep):
    return [(ln.category, ln.description, ln.qty, ln.unit, ln.notes)
            for ln in rep.lines]


def digest(rep):
    blob = '\n'.join(f'{c}|{d}|{q!r}|{u}|{n}' for c, d, q, u, n in rows(rep))
    return hashlib.sha256(blob.encode('utf-8')).hexdigest()


def cuts(rep, *subs):
    """Per-opening header/sill cuts (port1g): the board lines are nested
    job-wide, the per-opening size, plies and note are in report.cut_lines."""
    return [ln for ln in rep.cut_lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def named(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def qty(rep, *subs):
    return sum(float(ln.qty) for ln in named(rep, *subs))


def section_lines(rep, section):
    out, on = [], False
    for raw in render_material_list(rep).splitlines():
        if raw.strip() in HOUSE_SECTIONS and not raw.startswith(' '):
            on = raw.strip() == section
            continue
        if not raw.strip():
            on = False
        if on:
            out.append(raw)
    return out


# -- absent keys: nothing changes ---------------------------------------------

def test_keys_that_change_nothing_leave_the_list_byte_identical():
    base = run()
    quiet_walls = rect(s=dict(cladding='siding'), e=dict(thickness_in=4.5),
                       n=dict(cladding='plain', wainscot='none'))
    quiet_doors = [dict(DOOR, door_style='entry', swing='right', direction='out')]
    # cladding 'plain' is not priced, so it only adds a warning.
    r = run(walls=quiet_walls, doors=quiet_doors)
    assert rows(r) == rows(base)
    assert digest(r) == digest(base)
    assert [w for w in r.warnings if w not in base.warnings] == [
        '1 wall(s) are set to smooth cladding, which the list does not price: '
        'those walls stay in the building siding. Confirm by hand.']


def test_interior_door_style_equals_no_style():
    base = run()
    r = run(doors=[dict(DOOR, door_style='interior')])
    assert rows(r) == rows(base)


def test_pole_barn_without_new_keys_is_the_pinned_digest():
    import test_material_list_format as F
    barn = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}]
    rep = MaterialEstimator().run(barn, EstimatorSettings(building_type='pole_barn'))
    assert digest(rep) == F.PINNED_DIGESTS['pole_barn']


# -- door_style ---------------------------------------------------------------

def test_overhead_door_is_a_garage_door_unit_with_its_header_and_no_hardware():
    base = run()
    r = run(doors=[dict(DOOR, width=120, height=96, door_style='overhead')])
    assert qty(r, 'overhead garage door unit') == 1
    assert named(r, '120"×96" overhead garage door unit')[0].category == 'Doors & Windows'
    assert qty(r, 'pre-hung door unit') == 0
    assert qty(r, 'lever/knob') == 0
    assert qty(r, 'lockset') == 0
    assert qty(r, 'hinge') == 0
    assert qty(r, 'door casing') == 0 and qty(r, 'threshold') == 0
    # The framing stays: kings, jacks and a header sized for the opening.
    hdr = cuts(r, 'header', '(door)')
    assert len(hdr) == 1 and hdr[0].qty >= 2
    assert 'overhead door, plies sandwich the jacks' in hdr[0].notes
    assert cuts(base, 'header', '(door)')[0].notes != hdr[0].notes
    assert qty(r, 'stud') > 0


def test_overhead_door_in_the_list_is_one_garage_door_line():
    r = run(doors=[dict(DOOR, width=120, height=96, door_style='overhead')])
    assert '1-10x8 overhead garage door' in section_lines(r, 'Doors/windows')


def test_drawn_overhead_door_replaces_the_garage_door_allowance():
    garage = dict(type='room', x=384, y=0, w=240, h=288, label='Garage')
    door = dict(type='door', x=400, y=0, width=120, height=96, door_style='overhead')
    without = MaterialEstimator().run([dict(ROOM), dict(garage)], T._settings(
        [], num_stories=1, building_type='building'))
    with_door = MaterialEstimator().run([dict(ROOM), dict(garage), dict(door)],
                                        T._settings([], num_stories=1,
                                                    building_type='building'))
    assert qty(without, 'overhead door with track') == 1
    assert qty(with_door, 'overhead door with track') == 0
    assert qty(with_door, 'overhead garage door unit') == 1


def test_open_passage_has_no_unit_or_hardware_but_keeps_header_and_framing():
    base = run()
    r = run(doors=[dict(DOOR, door_style='open')])
    assert qty(r, 'door unit') == 0
    assert qty(r, 'lever/knob') == 0
    assert qty(r, 'lockset') == 0
    assert qty(r, 'threshold') == 0
    framing = lambda rep: [x for x in rows(rep) if x[0] == 'Wall / Rail Framing']
    assert framing(r) == framing(base)
    assert cuts(r, 'header', '(door)')


def test_glass_and_storefront_doors_are_a_glass_door_unit_line():
    r = run(doors=[dict(DOOR, door_style='glass'),
                   dict(type='door', x=300, y=0, width=72, height=84,
                        door_style='storefront')])
    assert qty(r, '"×80" glass door unit') == 1
    assert qty(r, 'storefront glass door unit') == 1
    assert qty(r, 'pre-hung door unit') == 0
    # Owner Nov 28 2026 12:00 PM CT: a sliding door lockset, not a lever
    # or an entry lockset + deadbolt. Overhead and open still have none.
    assert qty(r, 'Sliding door lockset') == 2
    assert qty(r, 'lever/knob') == 0
    assert qty(r, 'Exterior entry lockset') == 0


def test_mixed_doors_hardware_follows_the_hinged_doors_only():
    doors = [DOOR,
             dict(type='door', x=300, y=0, width=120, height=96, door_style='overhead'),
             dict(type='door', x=100, y=288, width=36, height=80, door_style='open')]
    r = run(doors=doors)
    assert qty(r, 'pre-hung door unit') == 1
    assert qty(r, 'lockset') == 1


def test_pole_barn_door_styles():
    barn = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}]
    doors = [dict(type='door', x=100, y=0, width=36, height=80, door_style='open'),
             dict(type='door', x=200, y=0, width=60, height=96, door_style='overhead'),
             dict(type='door', x=300, y=0, width=36, height=80, door_style='glass')]
    rep = MaterialEstimator().run(barn + doors,
                                  EstimatorSettings(building_type='pole_barn'))
    assert qty(rep, '60"×96" overhead door unit') == 1
    assert qty(rep, '36"×80" glass door unit') == 1
    assert qty(rep, '36"×80" door unit') == 0          # the open passage: no unit
    # A 60" overhead door still gets the garage-door sandwich header.
    assert named(rep, 'garage door, sandwich')
    plain = MaterialEstimator().run(barn + [dict(d, door_style='entry') for d in doors],
                                    EstimatorSettings(building_type='pole_barn'))
    assert qty(plain, '36"×80" door unit') == 2
    assert qty(plain, '60"×96" door unit') == 1


# -- thickness_in -------------------------------------------------------------

def test_thickness_picks_the_stud_size_per_wall():
    r = run(walls=rect(n=dict(thickness_in=6.0)))
    assert qty(r, '2x6 stud') > 0 and qty(r, '2x4 stud') > 0
    assert qty(r, '2x6 bottom plate') > 0 and qty(r, '2x4 bottom plate') > 0
    # The 24 ft... north wall is 32 ft of the 112 ft, plates match.
    assert named(r, '2x6 bottom plate')[0].notes.startswith('32 lf run')
    assert named(r, '2x4 bottom plate')[0].notes.startswith('80 lf run')


def test_thickness_below_the_cutoff_stays_2x4_and_at_it_is_2x6():
    thin = run(walls=rect(n=dict(thickness_in=5.4)))
    assert qty(thin, '2x6 stud') == 0
    thick = run(walls=rect(n=dict(thickness_in=5.5)))
    assert qty(thick, '2x6 stud') > 0


def test_every_wall_at_6in_is_all_2x6_and_the_walls_setting_is_not_used():
    walls = rect(s=dict(thickness_in=6.0), e=dict(thickness_in=6.0),
                 n=dict(thickness_in=6.0), w=dict(thickness_in=6.0))
    r = run(walls=walls)
    assert qty(r, '2x4 stud') == 0 and qty(r, '2x4 bottom plate') == 0
    assert qty(r, '2x6 stud') > 0
    # Studs per the Walls setting: no thickness, no change.
    s6 = run(stud_size='2x6')
    assert qty(s6, '2x6 stud') > 0 and qty(s6, '2x4 stud') == 0


def test_junction_studs_are_not_lost_when_sizes_mix():
    mixed = run(walls=rect(n=dict(thickness_in=6.0)))
    base = run()
    # 4 exterior corners at 3 studs: all of them still framed, split by size.
    corners = lambda rep: sum(
        int(ln.notes.split(' at exterior corners')[0].split('+')[-1])
        for ln in named(rep, ' stud ×'))
    assert corners(base) == 12
    assert corners(mixed) == 12
    assert 'at exterior corners' in named(mixed, '2x6 stud')[0].notes


def test_thickness_does_not_change_sheathing_or_drywall_sheets():
    base = run()
    r = run(walls=rect(n=dict(thickness_in=6.0), s=dict(thickness_in=8.0)))
    for words in (('wall sheathing',), ('drywall walls',), ('sheathing nails',)):
        assert [(x.qty, x.notes) for x in named(r, *words)] == \
               [(x.qty, x.notes) for x in named(base, *words)]


def test_door_on_a_thick_wall_gets_the_2x6_wall_header_rule_and_no_spacer():
    # The door is on the south wall, the window on the north wall.
    r = run(walls=rect(s=dict(thickness_in=6.0)))
    all6 = run(stud_size='2x6')
    assert cuts(r, 'header', '(door)')[0].notes == cuts(all6, 'header', '(door)')[0].notes
    # A 2x6 wall needs no 1/2" spacer: only the window header (2x4 wall) has one.
    assert qty(run(), 'header spacer') == 2
    assert qty(r, 'header spacer') == 1


# -- cladding and color -------------------------------------------------------

CHARCOAL = '#535654'
LIGHT_STONE = '#c5bda0'


def test_metal_cladding_is_panels_by_color_count_at_inches():
    # East and west run the eaves (Y), so they stay on the 10% count@inches
    # path. Gable-end metal is tested separately under the barn high-point rule.
    walls = rect(e=dict(cladding='metal', color=LIGHT_STONE),
                 w=dict(cladding='metal', color=CHARCOAL))
    r = run(walls=walls)
    ls = named(r, 'Metal wall panel, Light Stone (96" cut)')
    ch = named(r, 'Metal wall panel, Charcoal (96" cut)')
    assert len(ls) == 1 and len(ch) == 1
    # 24 ft / 3 ft = 8 panels, +10% rounded up = 9. Cut to exact 8 ft wall height.
    assert ls[0].qty == 9 and ch[0].qty == 9
    assert 'net 8, rounded up to 9 with 10% waste' in ls[0].notes
    assert 'owner rule' in ls[0].notes
    assert 'provisional' not in ls[0].notes
    lines = section_lines(r, 'Siding/trim')
    assert '9@96" Light Stone metal panel' in lines
    assert '9@96" Charcoal metal panel' in lines


def test_metal_clad_walls_come_out_of_the_building_siding():
    base = run()
    r = run(walls=rect(s=dict(cladding='metal', color=LIGHT_STONE)))
    sq = lambda rep: float(named(rep, 'vinyl siding')[0].qty)
    assert sq(r) < sq(base)
    # Every exterior wall metal: no vinyl siding, housewrap stays.
    m = dict(cladding='metal', color=CHARCOAL)
    all_metal = run(walls=rect(s=m, e=m, n=m, w=m))
    assert qty(all_metal, 'vinyl siding') < qty(base, 'vinyl siding')
    assert qty(all_metal, 'housewrap') == qty(base, 'housewrap')
    assert qty(all_metal, 'seam tape') == qty(base, 'seam tape')


def test_metal_cladding_without_a_color_says_so():
    r = run(walls=rect(s=dict(cladding='metal')))
    assert named(r, 'Metal wall panel, color not set')


def test_other_claddings_are_not_priced_and_warn():
    base = run()
    r = run(walls=rect(s=dict(cladding='stone', stone_style='limestone'),
                       e=dict(cladding='concrete')))
    assert rows(r) == rows(base)
    msgs = [w for w in r.warnings if w not in base.warnings]
    assert len(msgs) == 2 and all('does not price' in m for m in msgs)


def test_metal_cladding_on_an_interior_wall_is_warned_not_taken_off():
    part = W(192, 0, 192, 288, cladding='metal', color=CHARCOAL)
    r = run(walls=rect() + [part])
    assert not named(r, 'Metal wall panel')
    assert any('interior wall(s) are set to metal cladding' in w for w in r.warnings)


def test_finish_keys_survive_walls_rebuilt_from_rooms():
    # One drawn wall (29 % of the outline): the walls come from the rooms.
    wall = W(0, 288, 384, 288, cladding='metal', color=CHARCOAL, thickness_in=6.0)
    r = run(walls=[wall])
    assert named(r, 'Metal wall panel, Charcoal')
    assert qty(r, '2x6 stud') > 0


# -- wainscot -----------------------------------------------------------------

def test_metal_wainscot_panels_by_color_cut_to_the_wainscot_height_with_trim():
    r = run(walls=rect(s=dict(wainscot='metal', wainscot_height_in=36,
                              wainscot_color=CHARCOAL)))
    p = named(r, 'Metal wainscot panel, Charcoal (36" cut)')
    assert len(p) == 1 and p[0].qty == 13          # 11 panels + 10%, rounded up
    assert '32 lf of wainscot' in p[0].notes
    trim = named(r, 'Wainscot cap trim')
    assert len(trim) == 1 and trim[0].qty == math.ceil(32 / 10 * 1.10 - 1e-9)
    assert '13@36" Charcoal wainscot panel' in section_lines(r, 'Siding/trim')


def test_stone_wainscot_is_sqft_with_the_style_and_ten_percent_rounded_up():
    r = run(walls=rect(s=dict(wainscot='stone', stone_style='limestone',
                              wainscot_height_in=42),
                       e=dict(wainscot='stone', stone_style='fieldstone',
                              wainscot_height_in=36)))
    lim = named(r, 'Stone veneer wainscot, Gray limestone')
    fld = named(r, 'Stone veneer wainscot, Mixed fieldstone')
    assert len(lim) == 1 and len(fld) == 1
    assert lim[0].unit == 'sqft' and fld[0].unit == 'sqft'
    # area = height x wall length: 3.5 ft x 32 ft = 112 sqft -> 123.2 -> 124.
    assert lim[0].qty == 124
    assert fld[0].qty == math.ceil(3.0 * 24 * 1.10 - 1e-9)      # 72 -> 79.2 -> 80
    assert '112 sqft (32 lf of wall' in lim[0].notes
    assert any(l.endswith('sqft stone veneer wainscot, gray limestone')
               for l in section_lines(r, 'Siding/trim'))


def test_wainscot_height_defaults_from_the_palette_rule():
    r = run(walls=rect(s=dict(wainscot='stone')))
    assert named(r, 'Stone veneer wainscot, style not set')[0].qty == \
        math.ceil(3.0 * 32 * 1.10 - 1e-9)           # 36 in default


def test_wainscot_reduces_the_building_siding():
    # Owner Nov 28 2026 12:00 PM CT / GC recheck: siding net area drops by
    # wainscot_height_in x wall length.
    base = run()
    r = run(walls=rect(s=dict(wainscot='stone', stone_style='limestone',
                              wainscot_height_in=36)))
    def sq(rep):
        import re
        return int(re.search(r'(\d+) sqft', named(rep, 'vinyl siding')[0].notes).group(1))
    # 32 lf * 3 ft, less nothing twice: the 36" door on that wall is already
    # out of the siding, so its 3 ft x 3 ft below the wainscot top (9 sqft)
    # comes back (qb-port1c; it was 864 when that 9 sqft left twice).
    assert sq(r) == sq(base) - 96 + 9
    assert qty(r, 'vinyl siding') == qty(base, 'vinyl siding') - 1


# -- owner list format --------------------------------------------------------

def test_new_lines_keep_build_order_and_the_owner_format():
    walls = rect(s=dict(cladding='metal', color=LIGHT_STONE, thickness_in=6.0,
                        wainscot='metal', wainscot_height_in=36,
                        wainscot_color=CHARCOAL),
                 e=dict(wainscot='stone', stone_style='sandstone'))
    r = run(walls=walls, doors=[dict(DOOR, door_style='glass')])
    text = render_material_list(r)
    heads = [ln for ln in text.splitlines() if ln in HOUSE_SECTIONS]
    order = [HOUSE_SECTIONS.index(h) for h in heads]
    assert order == sorted(order)
    assert '1-3-0x6-8 glass door' in text
    assert 'Light Stone metal panel' in text
    # No '1-' count prefix on a count@inches panel line, no 'x' size glued on.
    for ln in text.splitlines():
        if 'metal panel' in ln or 'wainscot panel' in ln:
            assert '@' in ln and not ln.startswith('1-')


# -- one scenario with every key: pinned and independent of scene order ----------

ALL_KEYS_DIGEST = 'ad2d2769c844cbcad36e8496bf99411ec9929be3729bec9b4b7b05f3ff046ece'  # OWNER7 GC-check-MERGE-ALLACC fixes (was bb30eb335eedef43...); OWNER6 GC-check-OWNER5 fixes (studs, OSB over plates, anchors, rebar, waste) (was e56dc704cee7c145...); cq-fix-integ pin: B2 2edc24d (was 'db83c7ac...', door/window per size, RO note, house CSV names) + cq-fix-b4b b2dfa31 (was 'afd339fa...', ceil station counts + ridge on the long side, B4-takeoff-diff.md). Checked: integ rows minus pre-b4b integ rows == b2dfa31 rows minus b9d4d18 rows exactly (+7/-8 Roof Framing lines). Older history: was 0a5837c9d561fd97... ; qb-roof: truss bracing 10/12/16 ft + 10% waste (was 4a183cd119532ee3..., qb-gc3: fix 5 metal trim on the metal wall (vinyl starter/J cut to the other walls), owner default E (no stringers with OSB sheathing), fix 2 (1 bath allowance when none drawn or named), fix 6 (10% on footing concrete and mudsill) (was f93e546832a27a94..., port1h c4: last-pass stud-length preference, whole-unit nesting (was: port1h c3: stud-length ties, jack head note, waste helper, plate seat)


def _all_keys():
    walls = rect(s=dict(cladding='metal', color=LIGHT_STONE, thickness_in=6.0,
                        wainscot='metal', wainscot_height_in=36,
                        wainscot_color=CHARCOAL),
                 e=dict(wainscot='stone', stone_style='sandstone'),
                 n=dict(thickness_in=6.0))
    doors = [dict(DOOR, door_style='glass'),
             dict(type='door', x=300, y=0, width=120, height=96,
                  door_style='overhead')]
    return walls, doors



def test_metal_clad_wainscot_shortens_the_wall_panels():
    # A metal-clad eave wall with 36" wainscot: wall panels are wall height
    # minus wainscot (96" - 36" = 60"), not full-height panels plus wainscot.
    r = run(walls=rect(w=dict(cladding='metal', color=CHARCOAL,
                              wainscot='metal', wainscot_height_in=36,
                              wainscot_color=CHARCOAL)))
    wall = named(r, 'Metal wall panel, Charcoal (60" cut)')
    wain = named(r, 'Metal wainscot panel, Charcoal (36" cut)')
    assert len(wall) == 1 and wall[0].qty == 9     # 24 ft / 3 = 8, +10%
    assert len(wain) == 1 and wain[0].qty == 9
    assert not named(r, '(96" cut)')
    assert not named(r, '(108" cut)')


def test_house_gable_metal_uses_the_barn_high_point_rule():
    # South wall runs the span (X) at a Y extreme: a gable end. Sheets are
    # ordered full length to each sheet's high point (eave panel + rise),
    # plus 2 spare eave-length sheets, no 10% on those counts.
    from estimator import MaterialEstimator
    r = run(walls=rect(s=dict(cladding='metal', color=LIGHT_STONE)),
            roof_pitch=4, truss_type='fink')
    rises = MaterialEstimator._gable_panel_rises_in(32.0, 4, 3.0)
    assert len(rises) == 11
    highs = {}
    for rise in rises:
        highs[96 + rise] = highs.get(96 + rise, 0) + 1
    for high, n in highs.items():
        got = named(r, 'Metal wall panel, Light Stone (%s" cut)' % high)
        assert len(got) == 1 and got[0].qty == n, (high, n, got)
        assert 'high point' in got[0].notes
        assert '10% waste' not in got[0].notes
    spare = named(r, 'Metal wall panel, spare (96" cut)')
    assert len(spare) == 1 and spare[0].qty == 2
    assert 'Spares at the eave wall sheet length' in spare[0].notes
    # No 10%-rounded 96" eave line for this gable wall.
    eave = [ln for ln in named(r, 'Metal wall panel, Light Stone (96" cut)')
            if 'spare' not in ln.description.lower()]
    # A mid-span sheet may also be 96"+rise, not a plain 96 eave line.
    for ln in eave:
        assert 'high point' in ln.notes


def test_house_overhead_door_gets_exterior_jamb_head_trim():
    r = run(doors=[dict(DOOR, width=120, height=96, door_style='overhead')])
    trim = named(r, 'Overhead door trim (metal, 10 ft)')
    assert len(trim) == 1
    # (2*96 + 120) / 12 = 26 lf, +10% -> ceil(2.6 * 1.1) = 3
    assert trim[0].qty == 3
    assert 'jambs and head' in trim[0].notes
    # A drawing without door_style has no such line.
    assert not named(run(), 'Overhead door trim')


def test_every_key_scenario_is_pinned():
    walls, doors = _all_keys()
    assert digest(run(walls=walls, doors=doors)) == ALL_KEYS_DIGEST


def test_scene_order_does_not_change_the_port1_list():
    import random
    walls, doors = _all_keys()
    rng = random.Random(1)
    for _ in range(8):
        w, d = list(walls), list(doors)
        rng.shuffle(w)
        rng.shuffle(d)
        assert digest(run(walls=w, doors=d)) == ALL_KEYS_DIGEST


# -- qb-port1b: per-wall height_in, and thickness outside the outline ----------

def test_tall_wall_uses_its_own_height_for_vinyl_sheathing_and_housewrap():
    # A 24 ft (east) wall at 120" is 2 ft taller than the 8 ft ceiling:
    # 48 sqft was missing from vinyl, sheathing and housewrap.
    base = run()
    tall = run(walls=rect(e=dict(height_in=120)))
    def note(rep, *subs):
        return named(rep, *subs)[0].notes, named(rep, *subs)[0].qty
    v0, q0 = note(base, 'vinyl siding')
    v1, q1 = note(tall, 'vinyl siding')
    # OWNER6 (GC): siding, OSB and wrap now cover the plates too, so the
    # absolute areas grow (was 960 / 1008, 989 / 1037, 896 / 944); the tall
    # wall still adds its 48 sqft to each.
    import re as _re
    sf = lambda s: int(_re.search(r'(\d+) sqft', s).group(1))  # noqa: E731
    assert sf(v1) - sf(v0) == 48, (v0, v1)
    assert q1 >= q0              # OWNER6: 1016 -> 1064 sqft, 12 squares both (was 11 -> 12)
    s0, sq0 = note(base, 'wall sheathing')
    s1, sq1 = note(tall, 'wall sheathing')
    assert sf(s1) - sf(s0) == 48, (s0, s1)
    assert sq1 in (sq0 + 1, sq0 + 2)   # 48 sqft + 10% = 1.65 sheets; OWNER7: 36 -> 38 (OSB over the plates)
    w0, wq0 = note(base, 'housewrap')
    w1, wq1 = note(tall, 'housewrap')
    assert sf(w1) - sf(w0) == 48, (w0, w1)
    assert wq0 == wq1            # still 2 rolls; only the note grows


def test_walls_without_height_in_or_at_the_ceiling_stay_identical():
    base = run()
    assert rows(run(walls=rect(s=dict(height_in=96), e=dict(height_in=96),
                               n=dict(height_in=96), w=dict(height_in=96)))) == rows(base)
    assert digest(run()) == digest(base)


def test_height_in_survives_walls_rebuilt_from_rooms():
    # One drawn wall (the 32 ft north wall) is under 90% of the outline, so
    # the walls come from the rooms. Its height_in must still raise siding
    # and sheathing by 32 lf × 2 ft = 64 sqft.
    s = T._settings([], num_stories=1, building_type='building')
    north = dict(type='wall', x1=0, y1=288, x2=384, y2=288)
    items = [dict(ROOM), dict(WINDOW), dict(DOOR), dict(north)]
    base = MaterialEstimator().run(items, s)
    tall = MaterialEstimator().run(items[:-1] + [dict(north, height_in=120)], s)
    def sq(rep, *subs):
        import re
        return int(re.search(r'(\d+) sqft', named(rep, *subs)[0].notes).group(1))
    assert sq(tall, 'vinyl siding') - sq(base, 'vinyl siding') == 64
    assert sq(tall, 'wall sheathing') - sq(base, 'wall sheathing') == 64
    assert sq(tall, 'housewrap') - sq(base, 'housewrap') == 64




def test_nine_ft_wall_gets_a_nine_ft_class_stud_and_scales_drywall_and_insulation():
    # 9 ft walls: stud cut is 8.625 ft, next stock is 10 ft. Drywall and
    # insulation scale with height. Ceiling drywall stays on the floor area.
    base = run()
    tall = run(walls=rect(s=dict(height_in=108), e=dict(height_in=108),
                          n=dict(height_in=108), w=dict(height_in=108)))
    assert qty(base, 'stud × 8') > 0 and qty(base, 'stud × 10') == 0
    assert qty(tall, 'stud × 8') == 0
    assert qty(tall, 'stud × 10') == qty(base, 'stud × 8')
    def sq(rep, *subs):
        import re
        return int(re.search(r'(\d+) sqft', named(rep, *subs)[0].notes).group(1))
    # 32+24+32+24 = 112 lf of exterior wall, one face: +1 ft = +112 sqft.
    assert sq(tall, 'drywall walls') - sq(base, 'drywall walls') == 112
    assert named(tall, 'drywall ceiling')[0].qty == named(base, 'drywall ceiling')[0].qty
    assert sq(tall, 'Batt insulation') - sq(base, 'Batt insulation') == 112


def test_mixed_wall_heights_group_studs_by_stock_length():
    mixed = run(walls=rect(e=dict(height_in=108)))
    assert named(mixed, 'stud × 8') and named(mixed, 'stud × 10')
    assert qty(mixed, 'stud × 8') + qty(mixed, 'stud × 10') >= qty(run(), 'stud × 8')


def test_thickness_on_a_wall_outside_the_outline_is_warned_not_framed():
    # When rooms rebuild the outline, a wall outside it is not framed (that
    # is the existing path, and framing it would change old drawings that
    # have a stray wall). A thickness on that wall is therefore ignored;
    # the takeoff warns with the wall count and leaves the list unchanged.
    s = T._settings([], num_stories=1, building_type='building')
    base = MaterialEstimator().run([dict(ROOM)], s)
    out = dict(type='wall', x1=-200, y1=-200, x2=-200, y2=-80, thickness_in=6.0)
    one = MaterialEstimator().run([dict(ROOM), dict(out)], s)
    assert rows(one) == rows(base)
    assert qty(one, '2x6 stud') == 0
    assert [w for w in one.warnings if w not in base.warnings] == [
        '1 wall(s) with a thickness sit outside the framed outline and were '
        'not framed at that thickness. Confirm by hand.']
    out2 = dict(type='wall', x1=500, y1=0, x2=500, y2=120, thickness_in=6.0)
    two = MaterialEstimator().run([dict(ROOM), dict(out), dict(out2)], s)
    assert rows(two) == rows(base)
    assert any(w.startswith('2 wall(s) with a thickness sit outside')
               for w in two.warnings)
    # A stray wall with no thickness stays silent, as it always did.
    plain = MaterialEstimator().run(
        [dict(ROOM), dict(type='wall', x1=-200, y1=-200, x2=-200, y2=-80)], s)
    assert rows(plain) == rows(base)
    assert [w for w in plain.warnings if w not in base.warnings] == []


def test_thickness_outside_the_outline_is_framed_when_the_drawn_walls_are_the_walls():
    # The four outline walls cover the rooms, so every drawn wall is framed,
    # including one outside the box, at its own thickness. No drop warning.
    base = run()
    out = dict(type='wall', x1=-200, y1=-200, x2=-200, y2=-80, thickness_in=6.0)
    r = run(walls=rect() + [out])
    assert qty(r, '2x6 stud') > 0
    assert qty(r, '2x6 bottom plate') > 0
    assert [w for w in r.warnings if w not in base.warnings] == []


# -- qb-port1c: open outlines, corner posts, short walls, wainscot overlap ------

def _sq(rep, *subs):
    import re
    return int(re.search(r'(\d+) sqft', named(rep, *subs)[0].notes).group(1))


def run_no_room(walls, **kw):
    """Drawn walls with no room: the outline is the entered size (20 x 30 ft)."""
    kw.setdefault('num_stories', 1)
    kw.setdefault('building_type', 'building')
    items = [dict(w) for w in walls]
    return MaterialEstimator().run(items, T._settings([], **kw))


def test_open_outline_without_rooms_siding_and_wrap_use_each_walls_height():
    # Three drawn walls, no room. The 24 ft east wall at 120" is 2 ft over
    # the ceiling: +48 sqft, in siding, sheathing and housewrap as well as in
    # insulation and drywall (it used to move only those two).
    base = run_no_room(rect()[:3])
    tall = run_no_room(rect(e=dict(height_in=120))[:3])
    assert _sq(tall, 'Batt insulation') - _sq(base, 'Batt insulation') == 48
    assert _sq(tall, 'vinyl siding') - _sq(base, 'vinyl siding') == 48
    assert _sq(tall, 'wall sheathing') - _sq(base, 'wall sheathing') == 48
    assert _sq(tall, 'housewrap') - _sq(base, 'housewrap') == 48
    # A short wall takes area off the same way.
    low = run_no_room(rect(e=dict(height_in=84))[:3])
    assert _sq(low, 'vinyl siding') - _sq(base, 'vinyl siding') == -24
    assert _sq(low, 'housewrap') - _sq(base, 'housewrap') == -24


def test_open_outline_at_the_ceiling_height_is_unchanged():
    base = run_no_room(rect()[:3])
    same = run_no_room(rect(s=dict(height_in=96), e=dict(height_in=96))[:3])
    assert rows(same) == rows(base)


def test_corner_posts_are_as_tall_as_their_own_walls():
    # East wall 12 ft (144"), others 8 ft. Posts are 10 ft stock, stacked:
    # the two corners on the east wall take 2, the other two take 1.
    # Net 6 (was 8 with the tallest wall at every corner, 9 posts), +10% = 7.
    base = run()
    tall = run(walls=rect(e=dict(height_in=144)))
    assert qty(base, 'outside corner post') == 5         # 4 x 1 + 10%, as before
    line = named(tall, 'outside corner post')[0]
    assert line.qty == 7
    assert 'net 6' in line.notes
    # Every wall at 12 ft: all four corners take 2.
    allt = run(walls=rect(s=dict(height_in=144), e=dict(height_in=144),
                          n=dict(height_in=144), w=dict(height_in=144)))
    assert named(allt, 'outside corner post')[0].qty == 9     # net 8 + 10%


def test_corner_posts_on_the_open_outline_follow_each_corner():
    # No room: the outline is 20 x 30 ft and the west wall (full edge) is 12 ft.
    # Its two corners take 2 posts, the other two take 1: net 6.
    base = run_no_room(rect()[:3] + [W(0, 360, 0, 0)])
    west = run_no_room([W(0, 0, 240, 0), W(240, 0, 240, 360),
                        W(240, 360, 0, 360), W(0, 360, 0, 0, height_in=144)])
    assert named(base, 'outside corner post')[0].qty == 5     # net 4 + 10%
    line = named(west, 'outside corner post')[0]
    assert line.qty == 7 and 'net 6' in line.notes


def test_short_drawn_wall_height_covers_only_its_own_length():
    # North room edge is 32 ft. A drawn 16 ft wall on it at 144" adds
    # 16 lf x 4 ft = 64 sqft (it used to add 128, the whole edge).
    s = T._settings([], num_stories=1, building_type='building')
    items = [dict(ROOM), dict(WINDOW), dict(DOOR)]
    half = dict(type='wall', x1=0, y1=288, x2=192, y2=288)
    base = MaterialEstimator().run(items + [dict(half)], s)
    tall = MaterialEstimator().run(items + [dict(half, height_in=144)], s)
    for subs in (('vinyl siding',), ('wall sheathing',), ('housewrap',),
                 ('batt insulation',)):
        assert _sq(tall, *subs) - _sq(base, *subs) == 64, subs
    # The plates are the same 112 lf run; only the studs change stock.
    assert qty(tall, 'bottom plate') >= qty(base, 'bottom plate')
    assert named(tall, 'stud × 12') and not named(base, 'stud × 12')


def test_two_short_walls_with_two_heights_split_the_edge_without_double_counting():
    s = T._settings([], num_stories=1, building_type='building')
    items = [dict(ROOM), dict(WINDOW), dict(DOOR)]
    a = dict(type='wall', x1=0, y1=288, x2=192, y2=288, height_in=120)
    b = dict(type='wall', x1=192, y1=288, x2=384, y2=288, height_in=108)
    base = MaterialEstimator().run(items, s)
    two = MaterialEstimator().run(items + [a, b], s)
    # 16 lf x 2 ft + 16 lf x 1 ft = 48 sqft, not 32 x 2 or 32 x 3.
    assert _sq(two, 'vinyl siding') - _sq(base, 'vinyl siding') == 48
    assert _sq(two, 'housewrap') - _sq(base, 'housewrap') == 48
    # Drawn in the other order: same list.
    rev = MaterialEstimator().run(items + [b, a], s)
    assert digest(rev) == digest(two)


def test_short_wall_at_the_whole_edge_still_sets_the_whole_edge():
    # The covering wall within 6" of both ends is the whole edge, as before.
    s = T._settings([], num_stories=1, building_type='building')
    items = [dict(ROOM), dict(WINDOW), dict(DOOR)]
    near = dict(type='wall', x1=3, y1=288, x2=381, y2=288, height_in=120)
    base = MaterialEstimator().run(items, s)
    r = MaterialEstimator().run(items + [near], s)
    assert _sq(r, 'vinyl siding') - _sq(base, 'vinyl siding') == 64


def test_thick_walls_give_a_2x6_line_only_from_5_5_in():
    # Item 4: a 2x6 stud or plate line comes from a wall of 5.5" or more
    # (the owner rule), never from a junction or a default.
    def lines(rep):
        return [ln.description for ln in rep.lines
                if '2x6' in ln.description
                and ('stud' in ln.description or 'plate' in ln.description)]
    thin = dict(thickness_in=5.4)
    assert lines(run(walls=rect(s=thin, e=thin, n=thin, w=thin))) == []
    assert lines(run(walls=rect(e=dict(height_in=108, wainscot='stone',
                                       stone_style='sandstone',
                                       wainscot_height_in=36)))) == []
    assert lines(run(walls=rect(n=dict(thickness_in=5.5))))
    half = dict(type='wall', x1=0, y1=288, x2=192, y2=288, thickness_in=6.0)
    s = T._settings([], num_stories=1, building_type='building')
    r = MaterialEstimator().run([dict(ROOM), dict(WINDOW), dict(DOOR), half], s)
    assert lines(r)


def test_wainscot_does_not_take_a_door_or_window_off_the_siding_twice():
    # 36" wainscot on the north wall (32 lf = 96 sqft out). The window there
    # is 36" x 36" with no sill given: the code's own default sill is 0, so
    # its 9 sqft is inside the wainscot band and comes back once.
    wain = dict(wainscot='stone', stone_style='sandstone', wainscot_height_in=36)
    plain = run()
    nosill = run(walls=rect(n=wain))
    assert _sq(nosill, 'vinyl siding') == _sq(plain, 'vinyl siding') - 96 + 9
    # Sill 24": 12" of the window is under the wainscot top: 3 sqft back.
    items_walls = rect(n=wain)
    s24 = MaterialEstimator().run(
        [dict(w) for w in items_walls] + [dict(ROOM), dict(WINDOW, sill_in=24),
                                          dict(DOOR)], T._settings(
            [], num_stories=1, building_type='building'))
    assert _sq(s24, 'vinyl siding') == _sq(plain, 'vinyl siding') - 96 + 3
    # Sill at or above the wainscot top: nothing back.
    s36 = MaterialEstimator().run(
        [dict(w) for w in items_walls] + [dict(ROOM), dict(WINDOW, sill_in=36),
                                          dict(DOOR)], T._settings(
            [], num_stories=1, building_type='building'))
    assert _sq(s36, 'vinyl siding') == _sq(plain, 'vinyl siding') - 96
    # A door is on the floor: 36" x 36" = 9 sqft back on its own wall.
    door_wall = run(walls=rect(s=wain))
    assert _sq(door_wall, 'vinyl siding') == _sq(plain, 'vinyl siding') - 96 + 9


def test_metal_clad_wall_wainscot_still_does_not_touch_the_building_siding():
    clad = dict(cladding='metal', color=LIGHT_STONE)
    a = run(walls=rect(s=clad))
    b = run(walls=rect(s=dict(clad, wainscot='metal', wainscot_height_in=36,
                              wainscot_color=CHARCOAL)))
    assert _sq(a, 'vinyl siding') == _sq(b, 'vinyl siding')


# -- qb-port1d: ceiling height = unset, short thick walls, floating walls ------

def test_explicit_height_equal_to_the_ceiling_is_the_same_as_no_height():
    s = T._settings([], num_stories=1, building_type='building')
    items = [dict(ROOM), dict(WINDOW), dict(DOOR)]
    short = dict(type='wall', x1=0, y1=288, x2=96, y2=288)
    plain = MaterialEstimator().run(items + [dict(short)], s)
    same = MaterialEstimator().run(items + [dict(short, height_in=96)], s)
    assert rows(same) == rows(plain)
    # Two walls end to end, one at the ceiling and one taller: only the
    # taller one is a segment of its own.
    a = dict(type='wall', x1=0, y1=288, x2=192, y2=288, height_in=96)
    b = dict(type='wall', x1=192, y1=288, x2=384, y2=288, height_in=120)
    only_b = MaterialEstimator().run(items + [dict(b, height_in=120)], s)
    both = MaterialEstimator().run(items + [a, dict(b)], s)
    assert rows(both) == rows(only_b)
    # A building ceiling of 9 ft: 108" is the ceiling, not a height.
    s9 = T._settings([], num_stories=1, building_type='building',
                     ceiling_ht_ft=9)
    p9 = MaterialEstimator().run(items + [dict(short)], s9)
    h9 = MaterialEstimator().run(items + [dict(short, height_in=108)], s9)
    assert rows(h9) == rows(p9)


def test_short_thick_wall_is_2x6_for_its_own_length_with_a_warning():
    s = T._settings([], num_stories=1, building_type='building')
    items = [dict(ROOM), dict(WINDOW), dict(DOOR)]
    short = dict(type='wall', x1=0, y1=288, x2=48, y2=288)      # 4 ft of 32
    base = MaterialEstimator().run(items + [dict(short)], s)
    thick = MaterialEstimator().run(items + [dict(short, thickness_in=6.0)], s)
    whole = MaterialEstimator().run(
        items + [dict(short, x2=384, thickness_in=6.0)], s)
    assert qty(thick, '2x6 stud') > 0 and qty(base, '2x6 stud') == 0
    # The whole 32 ft edge at 2x6 is what it used to give; 4 ft is far less.
    assert qty(thick, '2x6 stud') < qty(whole, '2x6 stud') / 2
    assert '4 lf run' in named(thick, '2x6 bottom plate')[0].notes
    assert '32 lf run' in named(whole, '2x6 bottom plate')[0].notes
    msg = ('1 wall(s) with a thickness cover only part of a room edge and are '
           'framed at that thickness for their own length only; the rest of '
           'that edge uses the Walls setting. Confirm by hand.')
    assert msg in thick.warnings
    assert msg not in whole.warnings and msg not in base.warnings
    # A thickness under the cutoff is 2x4: still no 2x6.
    thin = MaterialEstimator().run(items + [dict(short, thickness_in=4.0)], s)
    assert qty(thin, '2x6 stud') == 0


def test_floating_exterior_wall_counts_once_in_siding_and_housewrap():
    # A 20 ft exterior_6 wall, 8 ft tall, off every room: 160 sqft more
    # siding and housewrap, nothing more in sheathing (it is not framed).
    s = T._settings([], num_stories=1, building_type='building')
    items = [dict(ROOM), dict(WINDOW), dict(DOOR)]
    flo = dict(type='wall', x1=-200, y1=-200, x2=-200, y2=40,
               wall_type='exterior_6')
    base = MaterialEstimator().run(items, s)
    one = MaterialEstimator().run(items + [dict(flo)], s)
    assert _sq(one, 'vinyl siding') - _sq(base, 'vinyl siding') == 160
    assert _sq(one, 'housewrap') - _sq(base, 'housewrap') == 160
    assert _sq(one, 'wall sheathing') == _sq(base, 'wall sheathing')
    assert 'includes 160 sqft on 1 floating exterior wall(s)' in \
        named(one, 'vinyl siding')[0].notes
    # Its own height_in counts, and a wall with no exterior type does not.
    tall = MaterialEstimator().run(items + [dict(flo, height_in=120)], s)
    assert _sq(tall, 'vinyl siding') - _sq(base, 'vinyl siding') == 200
    plain = MaterialEstimator().run(
        items + [dict(flo, wall_type='interior')], s)
    assert rows(plain) == rows(base)
    # A wall on the outline is not floating: no change from the same wall
    # drawn on the room edge.
    edge = MaterialEstimator().run(
        items + [dict(type='wall', x1=0, y1=0, x2=384, y2=0,
                      wall_type='exterior_6')], s)
    assert _sq(edge, 'vinyl siding') == _sq(base, 'vinyl siding')
    # The four outline walls cover the rooms: the floating wall rides along
    # as a partition in the framing list, and siding still counts it once.
    drawn = [dict(w) for w in rect()]
    d_base = MaterialEstimator().run(items + drawn, s)
    d_one = MaterialEstimator().run(items + drawn + [dict(flo)], s)
    assert _sq(d_one, 'vinyl siding') - _sq(d_base, 'vinyl siding') == 160
    assert _sq(d_one, 'housewrap') - _sq(d_base, 'housewrap') == 160


def test_floating_exterior_wall_loses_its_door_and_wainscot_once():
    s = T._settings([], num_stories=1, building_type='building')
    items = [dict(ROOM), dict(WINDOW), dict(DOOR)]
    flo = dict(type='wall', x1=-200, y1=-200, x2=-200, y2=40,
               wall_type='exterior_6')
    door = dict(type='door', x=-200, y=-100, width=36, height=80)
    base = MaterialEstimator().run(items, s)
    with_door = MaterialEstimator().run(items + [dict(flo), door], s)
    # 160 sqft wall less the 36" x 80" door (20 sqft); the door is an
    # extra door on the list but is not one of the building's.
    d_base = MaterialEstimator().run(items + [door], s)
    assert (_sq(with_door, 'vinyl siding') - _sq(d_base, 'vinyl siding')
            == 160 - 20)
    wain = dict(flo, wainscot='stone', stone_style='sandstone',
                wainscot_height_in=36)
    w1 = MaterialEstimator().run(items + [wain], s)
    assert _sq(w1, 'vinyl siding') - _sq(base, 'vinyl siding') == 160 - 60


# -- qb-port1e: a thickness that frames at the Walls setting splits nothing ---

_PART_MSG = ('1 wall(s) with a thickness cover only part of a room edge and are '
             'framed at that thickness for their own length only; the rest of '
             'that edge uses the Walls setting. Confirm by hand.')


def _short_thick(thickness, **kw):
    s = T._settings([], num_stories=1, building_type='building', **kw)
    items = [dict(ROOM), dict(WINDOW), dict(DOOR)]
    short = dict(type='wall', x1=0, y1=288, x2=48, y2=288)
    if thickness is not None:
        short['thickness_in'] = thickness
    return MaterialEstimator().run(items + [short], s)


def _warnings_and_rows(rep):
    return rows(rep), list(rep.warnings)


def test_short_wall_under_5_5_in_is_the_same_as_no_thickness():
    unset = _short_thick(None)
    for t in (4.0, 5.4):
        r = _short_thick(t)
        assert _warnings_and_rows(r) == _warnings_and_rows(unset), t
        assert _PART_MSG not in r.warnings
        assert qty(r, '2x6 stud') == 0
        assert named(r, 'stud × 8')[0].qty == named(unset, 'stud × 8')[0].qty
        assert digest(r) == digest(unset)


def test_short_wall_at_5_5_in_and_6_in_split_and_warn_as_in_port1d():
    unset = _short_thick(None)
    for t in (5.5, 6.0):
        r = _short_thick(t)
        assert _PART_MSG in r.warnings, t
        assert '4 lf run' in named(r, '2x6 bottom plate')[0].notes
        assert qty(r, '2x6 stud') == 7
        assert qty(r, '2x4 stud') > 0
        assert rows(r) != rows(unset)
    assert digest(_short_thick(5.5)) == digest(_short_thick(6.0))


def test_a_stray_thin_wall_outside_the_outline_does_not_warn():
    # 4.0" frames at the Walls setting, so it is the same as no thickness: no
    # "sit outside the framed outline" warning. 6.0" still warns.
    s = T._settings([], num_stories=1, building_type='building')
    base = MaterialEstimator().run([dict(ROOM)], s)
    for t, warns in ((4.0, False), (5.4, False), (6.0, True)):
        out = dict(type='wall', x1=-200, y1=-200, x2=-200, y2=-80,
                   thickness_in=t)
        r = MaterialEstimator().run([dict(ROOM), out], s)
        assert rows(r) == rows(base), t
        new = [w for w in r.warnings if w not in base.warnings]
        assert bool(new) is warns, (t, new)


def test_under_a_2x6_walls_setting_a_4_in_short_wall_is_a_2x4_piece():
    # The guard compares with the Walls setting: under 2x6 a 4.0" wall frames
    # at a different size, so it splits (2x4 for its own length) and warns.
    r = _short_thick(4.0, stud_size='2x6')
    unset = _short_thick(None, stud_size='2x6')
    assert _PART_MSG in r.warnings and _PART_MSG not in unset.warnings
    assert qty(r, '2x4 stud') > 0
    # 5.5" under 2x6 is the setting itself: nothing splits.
    same = _short_thick(5.5, stud_size='2x6')
    assert _warnings_and_rows(same) == _warnings_and_rows(unset)


def test_crlf_in_this_file_and_the_estimator():
    for name in ('estimator.py', 'test_qb_port1_takeoff.py'):
        with open(os.path.join(HERE, name), 'rb') as fh:
            data = fh.read()
        assert b'\r\n' in data and data.count(b'\n') == data.count(b'\r\n')
