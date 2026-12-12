# -*- coding: utf-8 -*-
"""
DennCad round 5 (CQ, Nov 28 2026 12:01 AM) on top of int-r5 e804cc6.

1) Snap ties were 1 per sf of face (768): 12" x 24" layout now (460).
2) Site-built trusses listed the truss units as well as the lumber.
3) Concrete 'auto' bagged a big post-footing pour: one threshold now.
4) Lines inside a section followed scene order: fixed build order now.
5) '1 sets', '1 tubes', '1 sections': singular when the count is 1.
6) The HVAC list line dropped the tonnage.
7) Deck boards came from the joist fill, not the deck room.
8) Supply registers were 1 per room: stated per-room rule now.
9) Floor sub-headings were the only non-count lines: Metal style now.
10) Hip commons used the building, not the drawn roof outline.
11) Cased opening (interior opening, no door): framing and casing.
Follow-ups: site-built board feet unit first; cased openings off the drywall;
fractional sizes in the owner's count-size style under a material label
('Anchor bolts' over '38-1/2"x10" with nut and washer').

Run:  python test_r5_cq_items.py   (or: python -m pytest test_r5_cq_items.py)
"""
import copy
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import estimator as E  # noqa: E402
from estimator import EstimatorSettings, MaterialEstimator, MaterialReport  # noqa: E402
import test_takeoff_accuracy as T  # noqa: E402

_CACHE = {}


def _items():
    with open(T.ACAD, encoding='utf-8') as fh:
        return json.load(fh)['items']


def _settings(**kw):
    return T._settings(T._sections(False), **kw)


def wren():
    if 'w' not in _CACHE:
        _CACHE['w'] = MaterialEstimator().run(_items(), _settings())
    return _CACHE['w']


def _cuts(rep, *subs):
    """Per-opening header/sill cuts (port1g): the board lines are nested
    job-wide, the per-opening size, plies and note are in report.cut_lines."""
    return [ln for ln in rep.cut_lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(x.lower() in ln.description.lower() for x in subs)]


def _section(rep, name):
    for sec, _note, lines in rep.list_sections():
        if sec == name:
            return [ln.display for ln in lines]
    return []


# ── 1 ────────────────────────────────────────────────────────────────────────

def test_snap_ties_on_a_12_by_24_layout():
    ln = _lines(wren(), 'snap tie')[0]
    assert int(ln.qty) == 460, ln.qty
    assert '12" x 24" layout' in ln.description
    assert '92 columns' in ln.notes and '5 rows' in ln.notes, ln.notes
    assert '460 snap ties 8" wall' in _section(wren(), 'Foundation')


# ── 2 ────────────────────────────────────────────────────────────────────────

def _truss_units(rep):
    return [ln for ln in rep.lines if ln.category == 'Roof Framing'
            and re.search(r'roof truss|gable-end truss|step-down set',
                          ln.description.lower())]


def test_site_built_trusses_list_lumber_not_units():
    site = MaterialEstimator().run(_items(), _settings(truss_source='site_built'))
    assert not _truss_units(site), [ln.description for ln in _truss_units(site)]
    for word in ('top-chord lumber', 'bottom-chord lumber', 'web lumber',
                 'gusset plates', 'adhesive for gussets'):
        assert _lines(site, word), word
    ties = _lines(site, 'hurricane tie')
    assert ties and int(ties[0].qty) == 68
    # Bought: the units stay, with the 'roof truss' words the checker counts.
    bought = wren()
    n = sum(int(ln.qty) for ln in bought.lines if ln.category == 'Roof Framing'
            and ln.unit == 'each' and 'roof truss' in ln.description.lower())
    assert n == 34, n
    assert not _lines(bought, 'top-chord lumber')


# ── 3 ────────────────────────────────────────────────────────────────────────

def _conc(rep):
    return [ln for ln in rep.lines if 'concrete' in ln.description.lower()
            and ln.unit in ('cu yd', 'bags')]


def test_one_concrete_threshold_for_every_pour():
    assert E.READY_MIX_MIN_CUYD == 1.0
    barn = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}]
    # 20 post footings, 2.04 cu yd: over the threshold, so by truck.
    deck = MaterialEstimator().run([dict(i) for i in barn],
                                   EstimatorSettings(building_type='deck'))
    assert {ln.unit for ln in _conc(deck)} == {'cu yd'}, \
        [(ln.description, ln.unit) for ln in _conc(deck)]
    # Wren: every pour on the truck.
    assert {ln.unit for ln in _conc(wren())} == {'cu yd'}
    # Post footings, 12" x 48" (3.14 cu ft each): 1 is 0.12 cu yd, bags;
    # 20 are 2.33 cu yd, ready-mix (before r5 post footings were always bags).
    s = EstimatorSettings(footing_dia_in=12, footing_depth_in=48, include_concrete=True)
    for n, unit in ((1, 'bags'), (20, 'cu yd')):
        r = MaterialReport()
        MaterialEstimator()._calc_concrete(r, n, [], s)
        assert {ln.unit for ln in _conc(r)} == {unit}, (n, [ln.description for ln in _conc(r)])


def test_threshold_is_the_job_total_both_ways():
    def rep(*cys):
        r = MaterialReport()
        for i, cy in enumerate(cys):
            r.add('Concrete & Footings', f'Pour {i} 80 lb concrete bags',
                  int(cy * 27 / 0.6) + 1, 'bags',
                  f'n  ({cy:.2f} cu yd, 0.60 cu ft per bag)')
        return r
    s = EstimatorSettings()
    small = rep(0.4, 0.5)                 # 0.9 cu yd: stays in bags
    MaterialEstimator._one_concrete_supply(small, s)
    assert {ln.unit for ln in small.lines} == {'bags'}
    big = rep(0.6, 0.5)                   # 1.1 cu yd: every pour by truck
    MaterialEstimator._one_concrete_supply(big, s)
    assert {ln.unit for ln in big.lines} == {'cu yd'}
    assert all('ready-mix' in ln.description for ln in big.lines)
    assert all('Job total 1.10 cu yd' in ln.notes for ln in big.lines)


# ── 4 ────────────────────────────────────────────────────────────────────────

def test_section_order_does_not_follow_scene_order():
    base = wren().render_list()
    items = _items()
    for seed in (None, 1, 7):
        shuffled = copy.deepcopy(items)
        if seed is None:
            shuffled.reverse()
        else:
            random.Random(seed).shuffle(shuffled)
        got = MaterialEstimator().run(shuffled, _settings()).render_list()
        assert got == base, seed


def test_fixed_build_order_inside_sections():
    rep = wren()
    plumb = _section(rep, 'Plumbing')
    first = lambda sub: next(i for i, d in enumerate(plumb) if sub in d)  # noqa: E731
    assert first('sewer') < first('PEX supply') < first('water heater') < first('toilet')
    elec = _section(rep, 'Electrical')
    assert elec[0].startswith('1-panel')
    assert elec.index('5-smoke alarm, hardwired + interconnected') > \
        next(i for i, d in enumerate(elec) if 'receptacle' in d)
    hvac = _section(rep, 'HVAC')
    assert next(i for i, d in enumerate(hvac) if 'HVAC unit' in d) < \
        next(i for i, d in enumerate(hvac) if 'supply register' in d)
    doors = _section(rep, 'Doors/windows')
    widths = [d for d in doors if d.endswith('prehung door')]
    assert widths == sorted(widths, key=lambda d: E._natural(d.split('-', 1)[1])), widths


# ── 5 ────────────────────────────────────────────────────────────────────────

def test_singular_unit_when_the_count_is_1():
    text = wren().render_list()
    assert not re.search(r'(?m)^1 (sets|tubes|sections|boxes|rolls|bags|sheets|'
                         r'pairs|bundles|squares)\b', text), \
        re.findall(r'(?m)^1 [a-z]+s .*$', text)
    assert '\n1 set closet bolt + caps\n' in text
    assert '\n1 section R-13 batt\n' in text
    assert '\n2 tubes construction adhesive\n' in text   # plural stays plural


# ── 6 ────────────────────────────────────────────────────────────────────────

def test_hvac_line_keeps_the_tonnage():
    assert '1-HVAC unit 3 ton heat pump / split allowance' in _section(wren(), 'HVAC')


# ── 7 ────────────────────────────────────────────────────────────────────────

def test_deck_boards_cover_the_deck_room():
    rep = wren()
    area = [ln for ln in rep.lines if 'total deck area' in ln.description.lower()
            and ln.category == MaterialEstimator.CAT_DECKS]
    assert area and round(area[0].qty) == 176, [a.qty for a in area]   # 11 x 16
    assert '36-deck board 5.5" wide x 12\'' in _section(rep, 'Deck')


# ── 8 ────────────────────────────────────────────────────────────────────────

def test_supply_register_rule():
    m = MaterialEstimator()

    def room(w_ft, h_ft, label=''):
        return {'type': 'room', 'x': 0, 'y': 0, 'w': w_ft * 12, 'h': h_ft * 12,
                'label': label}
    assert m._supply_registers([room(10, 12)]) == 1          # 120 sf
    assert m._supply_registers([room(10, 20)]) == 1          # 200 sf
    assert m._supply_registers([room(15, 15)]) == 2          # 225 sf
    assert m._supply_registers([room(20, 50)]) == 5          # 1000 sf
    assert m._supply_registers([room(10, 12, 'Kitchen')]) == 2
    assert m._supply_registers([room(5, 8, 'Bath')]) == 1
    assert 'per full 200 sqft' in E.SUPPLY_REGISTER_RULE
    r = MaterialReport()
    m._calc_hvac_stub(r, [room(10, 12, 'Kitchen'), room(5, 8, 'Bath')],
                      EstimatorSettings(ceiling_ht_ft=8))
    sup = [ln for ln in r.lines if 'Supply register' in ln.description][0]
    col = [ln for ln in r.lines if 'takeoff collar' in ln.description][0]
    assert int(sup.qty) == 3 and int(col.qty) == 3 and sup.notes == E.SUPPLY_REGISTER_RULE


# ── 9 ────────────────────────────────────────────────────────────────────────

def test_only_headers_are_non_count_lines():
    rep = wren()
    secs = {s for s, _, _ in rep.list_sections()}
    subs = {'Cantilever', 'Joists and subfloor'}
    # The drawing-warnings block (qb-r8, GC N1) is last and is not material.
    # Notes (cq-r17) sit after the build-order sections and before warnings.
    body, _, warn = rep.render_list().partition('\n\n' + E.WARNINGS_HEADER + '\n')
    assert warn.strip('\n').split('\n') == list(rep.warnings)
    body, sep, notes = body.partition('\n\n' + E.NOTES_HEADER + '\n')
    if sep:
        assert notes.strip(), 'Notes header with no note lines'
    for chunk in body.strip('\n').split('\n\n'):
        lines = chunk.split('\n')
        head = re.sub(r' \(.*\)$', '', lines[0])
        assert head in secs or head in subs, lines[0]
        for i, ln in enumerate(lines[1:], 1):
            # A material label line (owner style) sits right above its line.
            if ln in _LABELS and i + 1 < len(lines) and _COUNT_FRACTION.match(lines[i + 1]):
                continue
            assert re.match(r'^\d', ln), (lines[0], ln)


# ── 10 ───────────────────────────────────────────────────────────────────────

def test_hip_commons_from_the_drawn_roof_outline():
    s = _settings(roof_framing='stick')
    rep = MaterialEstimator().run([dict(i) for i in T.WREN_HOUSE], s)
    notes = ' '.join(ln.notes for ln in _lines(rep, 'rafter ×')
                     if 'hip' not in ln.description and 'jack' not in ln.description)
    # B3 (GC B4-7): ceil(132/16)+1 = 10 a side + 2 kings (was floor+1 = 9).
    assert '22 commons' in notes and 'along the 11.0 ft ridge' in notes, notes


# ── 11: cased opening ────────────────────────────────────────────────────────

def _cased(width=48, **extra):
    k = E.CASED_OPENING_KEYS
    d = {'type': k['type'], 'x': 0, 'y': 0, k['width']: width, k['wall']: 4.5}
    d.update(extra)
    return d


def _door_bits(rep):
    words = ('door', 'lockset', 'lever', 'hinge', 'threshold')
    return sorted((ln.category, ln.description, ln.qty) for ln in rep.lines
                  if any(w in ln.description.lower() for w in words)
                  and 'header' not in ln.description.lower())


def test_cased_opening_framing_and_casing_not_a_door():
    plain = MaterialEstimator().run(_items(), _settings())
    cased = MaterialEstimator().run(_items() + [_cased(48)], _settings())
    # Not a door anywhere: schedule, locksets, hinges, door casing, totals.
    assert _door_bits(cased) == _door_bits(plain)
    # qb-r13: interior bearing cased openings use IRC 2024 Table R602.7(2)
    # (Wren ~28 ft wide, one floor). 49" RO: doubled 2x8, preliminary.
    hdr = _cuts(cased, 'header', '(cased opening)')
    assert len(hdr) == 1 and int(hdr[0].qty) == 2 and hdr[0].description.startswith('2x8 header')
    assert '2024 IRC Table R602.7(2)' in hdr[0].notes  # B3 9:26
    assert 'preliminary, verify with the building department or a PE' in hdr[0].notes
    # Kings and jacks by the door rule (_opening_trimmers): 2 + 2 up to
    # 3'-6"; a 48" opening gets 2 kings + 2 jacks (1 king a side; 4 only at 140 mph).
    assert E._opening_trimmers(36) == (2, 2) and E._opening_trimmers(48) == (2, 2)   # OWNER7: 1 king a side to 5 ft (2 only at 140 mph)
    stud = lambda r: int(_lines(r, "stud × ")[0].qty)  # noqa: E731
    narrow = MaterialEstimator().run(_items() + [_cased(36)], _settings())
    # a 48 in. opening kings like a 36 in. one (1 a side to 5 ft): the same studs
    assert stud(narrow) > stud(plain) and stud(cased) >= stud(narrow)
    crip = lambda r: sum(int(c.qty) for c in _cuts(r, 'cripple'))  # noqa: E731
    assert crip(cased) == crip(plain) == 0                # OWNER6 (GC P0-H3): cripples come from the field studs, no cut lines
    casing = _lines(cased, 'cased opening casing')
    assert casing and '2 legs + head' in casing[0].notes
    # 2 faces x (2 x (80 + 2.5) + (48 + 5)) / 12 = 36.3 lf → 3 x 16'
    assert int(casing[0].qty) == 3, casing[0].notes
    jamb = _lines(cased, 'cased opening flat jamb')
    assert jamb and '4.5" wide' in jamb[0].description


def test_cased_opening_key_names_are_one_constant(monkeypatch=None):
    keys = dict(E.CASED_OPENING_KEYS)
    try:
        E.CASED_OPENING_KEYS.update(type='open_case', width='w_in')
        item = {'type': 'open_case', 'x': 0, 'y': 0, 'w_in': 36,
                keys['wall']: 6.5}
        rep = MaterialEstimator().run(_items() + [item], _settings())
        hdr = _cuts(rep, '(cased opening)')
        assert hdr and '36" cased opening' in hdr[0].notes
        assert _lines(rep, 'flat jamb 6.5"')
    finally:
        E.CASED_OPENING_KEYS.clear()
        E.CASED_OPENING_KEYS.update(keys)



# ── r5 follow-ups (12:15 AM) ────────────────────────────────────────────────

def test_site_built_board_feet_read_unit_first():
    site = MaterialEstimator().run(_items(), _settings(truss_source='site_built'))
    roof = _section(site, 'Roof')
    for want in ('773 bd ft 2x4 truss top chord', '600 bd ft 2x4 truss bottom chord',
                 '547 bd ft 2x4 truss web'):
        assert want in roof, roof
    assert not [d for d in roof if 'board feet' in d or re.match(r'^\d+-truss', d)], roof


def _dw_area(rep):
    ln = [ln for ln in rep.lines if 'drywall walls' in ln.description][0]
    return float(re.match(r'(\d+) sqft', ln.notes).group(1)), int(ln.qty)


def test_cased_opening_comes_off_the_wall_drywall_both_faces():
    items = _items()
    w = [i for i in items if i.get('type') == 'wall'][0]      # a partition
    co = _cased(48, x=(w['x1'] + w['x2']) / 2, y=(w['y1'] + w['y2']) / 2,
                _story=w.get('_story', 1))
    plain = MaterialEstimator().run(_items(), _settings())
    cased = MaterialEstimator().run(_items() + [co], _settings())
    a0, n0 = _dw_area(plain)
    a1, n1 = _dw_area(cased)
    # 48" x 80" = 26.7 sqft, both faces of the partition: 53 sqft less.
    # qb-r13: unframed openings still come off the drywall (units stay listed).
    # port1f: sheets are 4x8, 4x10 or 4x12, the least board bought (4x10 here).
    assert (a0, n0) == (4624, 159) and (a1, n1) == (4570, 126), (a0, n0, a1, n1)
    tall = MaterialEstimator().run(_items() + [dict(co, height_in=96)], _settings())
    assert _dw_area(tall)[0] == 4560                     # 2 x 48 x 96 / 144 = 64
    assert _door_bits(cased) == _door_bits(plain)



# ── r5 follow-up (owner, 12:23 AM): his count-size style + a label above ──

def _all_scenarios():
    import test_material_list_format as F
    yield from F._scenarios()
    yield 'wren_site_built', MaterialEstimator().run(
        _items(), _settings(truss_source='site_built'))
    yield 'wren_stick', MaterialEstimator().run(
        [dict(i) for i in T.WREN_HOUSE], _settings(roof_framing='stick'))


_COUNT_FRACTION = re.compile(r'^\d+-(?:\d+-)?\d+/\d+')
_LABELS = {lab for _rx, lab, _r in E._FRAC_LABELS} | {'LVL header'}


def test_every_count_fraction_line_has_a_label_above_it():
    found, bad = 0, []
    for name, rep in _all_scenarios():
        lines = rep.render_list().split('\n')
        for i, ln in enumerate(lines):
            if _COUNT_FRACTION.match(ln) and rep.style() != 'pole_barn':
                found += 1
                above = lines[i - 1] if i else ''
                if not above or re.match(r'^\d', above) or above not in _LABELS:
                    bad.append((name, above, ln))
    assert found >= 21 and not bad, bad


def test_owner_label_lines_and_wording():
    site = MaterialEstimator().run(_items(), _settings(truss_source='site_built'))
    text = site.render_list()
    for lab, ln in (('Anchor bolts', '47-1/2"x10" with nut and washer'),   # OWNER6 per stock piece
                    ('Gusset plates', '26-1/2" plywood'),
                    ('Header spacer', '9-1/2" plywood'),    # r12 R602.7(1): was 11 (r10), 19
                    ('Lag screws', '13-1/2"x4" ledger'),         # r6: 11x16 deck room; B3 GC-A02 2024 lag table
                    ('Carriage bolts', '18-1/2"x8" guard post'),
                    ('Angle stops', '3-1/2"'),
                    ('Supply lines', '2-3/8" braided'),
                    ('Supply lines', '1-3/8" toilet'),
                    ('P-trap', '1-1-1/2" assembly'),
                    ('Ball valve', '1-3/4"')):
        assert f'\n{lab}\n{ln}\n' in text, (lab, ln)
    # Whole sizes keep count-size-length with no label (22-6x6x22 style).
    assert '\nJoists and subfloor\n64-2x10x16 joist\n' in text
    assert E._frac_label('{q}-6x6x22 treated') == ('{q}-6x6x22 treated', '')
    # Report descriptions are untouched: Prince's 'anchor' + '1/2"' match.
    anchors = [ln for ln in site.lines if ln.category == 'Concrete & Footings'
               and 'anchor' in ln.description.lower() and '1/2"' in ln.description]
    assert anchors and int(anchors[0].qty) == 47  # OWNER6: anchors per 16 ft stock piece (GC home J-bolts 49)


def test_checker_still_reads_the_anchor_bolts():
    import code_checks_irc as C

    class _Rows:
        def __init__(self):
            self.rows = []

        def add(self, *a, **k):
            self.rows.append(a)
    items = _items()
    st = _settings()
    rep = MaterialEstimator().run(copy.deepcopy(items), copy.deepcopy(st))
    rows = _Rows()
    C.check_anchor_bolts(rows, items, st, C._Takeoff(items, st, rep))
    text = ' '.join(str(x) for r in rows.rows for x in r)
    assert rows.rows and '38' in text, rows.rows
    assert 'could not be read' not in text.lower()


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
            print(f'  FAIL  {name}\n        {exc}')
    print(f'\n  {len(tests) - failed}/{len(tests)} passed')
    sys.exit(1 if failed else 0)
