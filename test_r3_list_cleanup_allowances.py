# -*- coding: utf-8 -*-
"""
DennCad round 3 (items 3 and 4) — list cleanup and ground-up allowances.

CQ's walk of Wren's house list: ready-mix AND bags, no deck section,
duplicates (toilet, P-trap, receptacle, angle stops, symbol doors/windows on
top of the schedule, truss lumber with bought trusses, 3 hurricane-tie lines,
2 vapor barriers, 2 thermostats), odd categories, 175 blocking, 2x10x28
joists, 43 posts, nails by the each, lines without units, and none of the
ground-up items (cabinets, garage slab and door, gutters, wire, tub, lav,
vent, sewer, locksets).

Run:  python test_r3_list_cleanup_allowances.py   (or: python -m pytest test_r3_list_cleanup_allowances.py)
"""
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from estimator import EstimatorSettings, MaterialEstimator  # noqa: E402
import test_takeoff_accuracy as T  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
_CACHE = {}


def wren():
    if 'w' not in _CACHE:
        with open(T.ACAD, encoding='utf-8') as fh:
            items = json.load(fh)['items']
        _CACHE['w'] = MaterialEstimator().run(items, T._settings(T._sections(False)))
    return _CACHE['w']


def kyle2(**kw):
    with open(os.path.join(HERE, 'kyle2.acad'), encoding='utf-8') as fh:
        items = json.load(fh)['items']
    return MaterialEstimator().run(items, EstimatorSettings(**kw))


def _lines(rep, *subs, cat=None):
    return [ln for ln in rep.lines
            if all(s.lower() in ln.description.lower() for s in subs)
            and (cat is None or ln.category == cat)]


def _q(rep, *subs, cat=None):
    return sum(float(ln.qty) for ln in _lines(rep, *subs, cat=cat))


def _section(rep, name):
    for sec, _note, lines in rep.list_sections():
        if sec == name:
            return [ln.display for ln in lines]
    return []


# ── Concrete: ready-mix OR bags ──────────────────────────────────────────────

def test_concrete_is_ready_mix_or_bags_never_both():
    rep = wren()
    conc = [ln for ln in rep.lines if 'concrete' in ln.description.lower()
            and ln.unit in ('cu yd', 'bags')
            and 'form' not in ln.description.lower()]
    units = {ln.unit for ln in conc}
    assert units == {'cu yd'}, [(ln.description, ln.unit) for ln in conc]
    assert not _lines(rep, 'self-mix') and not _lines(rep, 'total concrete volume')
    for mode, unit in (('bags', 'bags'), ('ready_mix', 'cu yd')):
        r = kyle2(foundation_type='slab', concrete_supply=mode)
        got = {ln.unit for ln in r.lines if 'concrete' in ln.description.lower()
               and ln.unit in ('cu yd', 'bags')}
        assert got == {unit}, (mode, got)


# ── Deck section ─────────────────────────────────────────────────────────────

def _sec_lines(rep, name):
    return next((lines for sec, _n, lines in rep.list_sections() if sec == name), [])


def test_deck_has_its_own_section():
    disp = _section(wren(), 'Deck')
    # Owner (r5): a fractional-size line sits under its material label
    # ('Lag screws' over '9-1/2"x4" ledger'), so read the labels too.
    blob = '\n'.join([ln.list_label for ln in _sec_lines(wren(), 'Deck')
                      if ln.list_label] + disp).lower()
    for word in ('ledger', 'lag screw', 'deck joist', 'rim joist', 'beam',
                 'post', 'footing', 'post base', 'joist hanger', 'guard post',
                 'guard rail', 'rail cap', 'baluster', 'deck board',
                 'deck screws'):
        assert word in blob, (word, disp)
    assert 'rear deck' not in blob
    assert disp[0].endswith('treated ledger'), disp
    # Joists sized from the deck span table, footings from the tributary load.
    # r6 item 2: framed from the 11x16 deck room (was the 10x12 joist fill).
    assert any(re.match(r"^11-2x12x16 treated deck joist$", d) for d in disp), disp
    assert any(re.search(r'18" dia\. footing tube form', d) for d in disp), disp


# ── Duplicates gone ──────────────────────────────────────────────────────────

def test_drawn_symbols_do_not_duplicate_the_bills_and_schedule():
    rep = wren()
    drawn = [ln for ln in rep.lines if ln.notes == 'Drawn item']
    names = [ln.description.lower() for ln in drawn]
    assert not any('toilet' in n for n in names), names
    assert not any('receptacle' in n for n in names), names
    assert not any('supply register' in n for n in names), names
    assert not any(ln.category in ('Doors', 'Windows') for ln in drawn), names
    assert _q(rep, 'toilet (bowl') == 1
    assert not _lines(rep, 'allowance', 'p-trap')
    assert not _lines(rep, 'allowance', 'angle stop')
    assert _q(rep, 'angle stop') == 3
    assert len(_lines(rep, 'thermostat')) == 1
    # B3 GC-A32: no default interior poly (Class I not allowed in CZ 4; zone
    # not set), so no vapor barrier line at all (was 1 line of 4 rolls).
    assert len(_lines(rep, 'vapor barrier')) == 0


def test_bought_trusses_carry_no_truss_lumber():
    rep = wren()
    for sub in ('gusset', 'chord lumber', 'web lumber'):
        assert not _lines(rep, sub), sub
    st = MaterialEstimator().run(
        [{'type': 'room', 'x': 0, 'y': 0, 'w': 288, 'h': 480, 'label': 'Shop'}],
        EstimatorSettings(building_type='building', roof_framing='truss',
                          include_roof=True, truss_source='site_built'))
    assert _lines(st, 'gusset'), 'site-built trusses still list gussets'


def test_one_hurricane_line_and_checker_substrings_kept():
    rep = wren()
    ties = [ln for ln in rep.lines if 'hurricane' in ln.description.lower()]
    assert len(ties) == 1 and ties[0].category == 'Roof Framing', ties
    assert 'truss clip' in ties[0].description.lower()
    trusses = sum(float(ln.qty) for ln in rep.lines
                  if ln.category == 'Roof Framing' and ln.unit == 'each'
                  and 'roof truss' in ln.description.lower())
    assert trusses == 34, trusses
    anchors = [ln for ln in rep.lines if ln.category == 'Concrete & Footings'
               and 'anchor' in ln.description.lower() and '1/2"' in ln.description]
    assert anchors and anchors[0].qty == 47  # OWNER6: anchors per 16 ft stock piece (GC home J-bolts 49)


# ── Sections and categories ──────────────────────────────────────────────────

def test_snap_ties_paint_foam_and_furnishings():
    rep = wren()
    # r4 item 1: snap ties print with a unit word, owner style ('28 tubes').
    # r5 item 1: 12" x 24" layout, 92 columns x 5 rows (was 768, 1 per sf).
    assert '460 snap ties 8" wall' in _section(rep, 'Foundation')
    assert not any('snap' in d for d in _section(rep, 'Fasteners'))
    paint = _section(rep, 'Paint')
    assert any('exterior paint' in d for d in paint)
    assert any('interior wall paint' in d for d in paint)
    assert not any('paint' in d for d in _section(rep, 'Drywall'))
    foam = [d for d in _section(rep, 'Insulation') if 'rigid foam' in d]
    assert foam and not re.match(r'^\d+-2x4x', foam[0]), foam
    names = [s for s, _, _ in rep.list_sections()]
    assert 'Furnishings' not in names
    text = rep.render_list().lower()
    assert 'sofa' not in text and 'bed (twin)' not in text and 'car' not in text.split()
    # FF&E stays in the report itself (CSV / checker / smoke s19).
    assert any('FF&E' in ln.category for ln in rep.lines)


# ── Quantities ───────────────────────────────────────────────────────────────

def test_floor_framing_quantities_are_sane():
    rep = wren()
    first = [ln for ln in rep.lines if ln.category == 'Substructure'
             and not ln.description.lower().startswith('second floor')]
    blocking = sum(ln.qty for ln in first if 'blocking' in ln.description.lower())
    assert blocking <= 100, blocking            # was 175
    joist_len = [float(m.group(1)) for ln in first
                 for m in [re.search(r"joist × (\d+)'", ln.description)] if m]
    assert joist_len and max(joist_len) <= 16, joist_len   # no 2x10x28
    posts = sum(ln.qty for ln in first if re.search(r'\bpost\b', ln.description.lower()))
    # qb-r9: 6 cantilever posts; the 4 drawn Rear Deck posts are on the deck
    # line only (was 10, 43 before r3).
    assert posts == 7, posts          # UX2-4a: 7.33 ft table spacing on the 40 ft cantilever
    assert not _lines(rep, 'outrigger')         # hip roof: no gable outriggers
    assert not [ln for ln in rep.lines if ln.category == 'Structural Hardware'
                and 'hurricane' in ln.description.lower()]


def test_trade_quantities():
    rep = wren()
    assert _q(rep, 'smoke alarm') == 5          # R314: 3 bedrooms + 2 levels
    assert not _lines(rep, 'smoke detector')
    assert _q(rep, 'panel circuits') >= 16      # was 9
    assert _q(rep, 'pex supply line 1/2"') == 4  # 13 outlets, was 1 roll
    assert _q(rep, '2" pvc dwv') > 0 and _q(rep, '1-1/2" pvc dwv') > 0
    assert _q(rep, 'abs/pvc drain pipe 3"') == 3
    # r5 item 8: 1 per room, +1 per full 200 sqft over 200, kitchen +1
    # (drawn + allowance). Main 1120 sf = 6, Bedroom 1 208 sf = 2,
    # Bedroom 2, Bedroom 3 and Bath 1 each = 11 (was 5, 1 per room).
    assert _q(rep, 'supply register') == 11


# ── Display ──────────────────────────────────────────────────────────────────

def test_nails_and_screws_by_weight():
    rep = wren()
    for sec in ('Fasteners', 'Deck', 'Drywall', 'Stairs', 'Interior trim'):
        for d in _section(rep, sec):
            if (re.search(r'\b(nails?|screws?|sinkers?)\b', d)
                    and not re.search(r'lag|bolt|connector', d)):
                assert re.match(r'^\d+lb ', d), (sec, d)
    # qb-r10 item 11: 74 -> 70 lb (kings/jacks 60/56 -> 36/34, 559 studs).
    # qb-r12: 10 more jacks (575 studs) -> 71 lb.
    assert '74lb 16d sinkers' in _section(rep, 'Fasteners')
    # r8 Wren E: the girder is 3-ply 2x12 (Table R602.7(2)), 2 ply joints: 3 lb.
    assert '3lb 10d HDG' in _section(rep, 'Fasteners')


def test_every_line_has_a_unit_and_shows_it():
    rep = wren()
    assert all(str(ln.unit).strip() for ln in rep.lines)
    for sec, _n, lines in rep.list_sections():
        for ln in lines:
            u = ln.unit.lower()
            if u in ('rolls', 'bags', 'sheets', 'bundles', 'squares', 'pairs',
                     'tubes', 'gal', 'cu yd', 'sqft', 'lf'):
                assert (u in ln.display or u.rstrip('s') in ln.display
                        or '@' in ln.display), (sec, ln.display)


def test_window_sizes_in_one_style():
    disp = _section(wren(), 'Doors/windows')
    sizes = [m.group(1) for d in disp for m in [re.match(r'^\d+-(\d\S*x\S+) ', d)] if m]
    assert sizes and all(re.match(r'^\d+-\d+x\d+-\d+$', s) for s in sizes), sizes


def test_owner_style_wording():
    text = wren().render_list()
    # Item lines only: a header may carry a note in parentheses, as the
    # owner's own 'Bands (trusses sit on these...)' does (r4 girder group).
    items = [l for l in text.splitlines() if l[:1].isdigit()]
    assert not [l for l in items if '(' in l], [l for l in items if '(' in l]
    assert 'Rear Deck' not in text and '—' not in text
    # Owner (r5): his count-size style under a material label line.
    assert '\nSill\nAnchor bolts\n47-1/2"x10" with nut and washer\n' in text


def test_section_order_follows_the_sample():
    rep = wren()
    roof = _section(rep, 'Roof')
    assert roof[:4] == ["19-28' 6/12 hip", "11-24' 6/12 hip",
                        "2-28' 6/12 hip girder trusses", "2-24' 6/12 hip girder trusses"], roof
    floor = _section(rep, 'Floor')
    # r4 item 2: girder, its blocking and its posts first (own group), then joists.
    # r8 Wren E: 3-ply 2x12 cantilever (Table R602.7(2), 14 ft bays at 8 ft posts).
    assert floor[0].endswith('3-ply cantilever') and floor[1].endswith('3-ply cantilever'), floor
    assert 'blocking at cantilever' in floor[2] and 'post' in floor[3], floor
    assert floor[4].endswith(' joist'), floor


# ── Item 4: allowances ───────────────────────────────────────────────────────

ALLOWANCES = ('kitchen base cabinets', 'kitchen wall cabinets', 'countertop',
              'bath vanity', 'garage slab 4" concrete', 'overhead door',
              'k-style gutter', 'downspout', 'fascia', 'soffit',
              'flashing', '14/2 nm-b', '12/2 nm-b', 'tub/shower',
              'lavatory', 'vent pipe', 'building sewer',
              'exterior entry lockset')


def test_ground_up_items_are_allowance_lines():
    rep = wren()
    allow = [ln for ln in rep.lines if ln.description.startswith('Allowance — ')]
    blob = '\n'.join(ln.description.lower() for ln in allow)
    for word in ALLOWANCES:
        assert word in blob, word
    for ln in allow:
        assert ln.qty > 0 and ln.unit, ln
        assert '$' not in f'{ln.description}{ln.notes}'
        assert 'price' not in f'{ln.description}{ln.notes}'.lower()
    for sec, _n, lines in rep.list_sections():
        for ln in lines:
            if ln.description.startswith('Allowance'):
                assert ln.display.endswith(' allowance'), ln.display
    assert _q(rep, 'overhead door') == 1 and '16x7' in _lines(rep, 'overhead door')[0].description
    # qb-r13: unframed openings still list hardware. All 10 doors.
    assert _q(rep, 'exterior entry lockset') + _q(rep, 'door lever/knob') == 10


def test_pole_barn_list_is_unchanged():
    rep = MaterialEstimator().run(
        [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}],
        EstimatorSettings(building_type='pole_barn'))
    got = hashlib.sha256(rep.render_list().encode('utf-8')).hexdigest()
    # Re-pinned in r7 (denncad-qb-r7), deliberately: bands both faces, knee
    # braces, post holes, gable cut sheets and 4 extra full wall sheets
    # (GC audit items 21-24). Was a82828583b381ee8...29ec (40 lines).
    # r8 item 5 trim waste, trusses ceil+1: was f0c2d8d7654c9010... .
    # r8 item 26 barn trim pieces: was bcca742c58b0dbbe... .
    # r8 item 27 no barn ridge board: was 0bf6a11ebbdb9342... .
    # r8 Wren D full-length gable sheets + 2 spares: was 11a0c24558dd7e8b... .
    # qb-r10 girts: eave walls get one girt row less (the truss-carrier band is the top row); 30x40x16 at 36in 119 -> 108: was a200fbb001a507d9... .
    # cq-r17: Notes section appended to the owner list (rendering only).
    # was 6a70228da5324d7e761f7e1e77aeda351b282499f3b34e30411afde571c4679b.
    # cq-r18: code/engineering notes only, ASCII typography, build order.
    # was 9c993aa36e9fe25c9a340eb1d947776e360b160bce425821af8c3d6192910d62.
    # cq-r18 classifier: snow+psf, frost/embed/bearing, qualified per-supplier.
    # was c5116cff8d9323948ae1724d75174e33e19a31c268d7faa35d85c91d038577c4.
    # qb-gc3: owner default D (wall sheet = wall height, 156" -> 144" on
    # 12 ft) and fix 10 (purlin size per supplier/PE note).
    # was 5213e11dce6884deea53518ba8e8386ff39f7c819cb9d134739e3a6832f6ea2d.
    # B3 GC-A15/A36/A19: column vs carrier connectors, skirt minus doors, size warning.
    # was fee7370cbe67206529a12c02ac4996170be06f646062a61de13c6bf82f1eeec5.
    assert got == '52513ec8b0913dc8de8943f8e054b9561b50b1f70a74a3c3316a110e55282e30'  # OWNER6 merge: 97b6f8d GC-17 pole-barn rows + barn girt PE note (was 88ce0a435375ec6f...)  # B3 GC 12:54 frost-depth-not-set warning on jobs with footings (was ef9a0af5e9e2b18e...)  # B3 GC 14:53 24 in frost floor (was b9abb3c18d01447c...)
    assert not _lines(rep, 'allowance —', 'gutter')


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
