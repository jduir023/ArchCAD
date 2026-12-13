"""cp-r9 (Code Prince): entered Deck height, ASCII-only Code Check output, and
the IRC 2024 R502.5 / Table R602.7(2) floor girder row.

Run from the repo root:  python -m pytest tests/test_cp_r9.py -q
"""
from __future__ import annotations

import ast
import json
import os
import re
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

import code_checks_irc as irc
import code_tables as ct
from code_tables import KY_DEFAULTS
from estimator import CodeChecker, CodeReport, EstimatorSettings

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_KYLE2 = os.path.join(_ROOT, 'kyle2.acad')
_TEST_HOUSE = os.path.join(_ROOT, 'test_data', 'wren-test-house-20261127.acad')


def _load(path):
    with open(path, encoding='utf-8') as fh:
        return json.load(fh)['items']


def _run(items, ky=None, **kw) -> CodeReport:
    return CodeChecker().run(items, EstimatorSettings(**kw),
                             KY_DEFAULTS.copy() if ky is None else ky)


def _rows(report, prefix):
    return [i for i in report.issues if i.element.startswith(prefix)]


# -- (1) per-room Deck height ---------------------------------------------------

def _porch(**extra):
    porch = {'type': 'room', 'id': 'p', 'x': 0, 'y': -120, 'w': 180, 'h': 120,
             'label': 'Front Porch'}
    porch.update(extra)
    return [{'type': 'room', 'id': 'm', 'x': 0, 'y': 0, 'w': 336, 'h': 480,
             'label': 'Main'}, porch]


def _guard(items, **kw):
    kw.setdefault('foundation_type', 'posts')
    rows = _rows(_run(items, **kw), 'Guard R312.1.1')
    assert len(rows) == 1, rows
    return rows[0]


def test_entered_height_over_30_without_a_guard_is_error():
    row = _guard(_porch(deck_height_in=54))
    assert row.severity == 'ERROR' and row.location == 'Front Porch'
    assert row.provided == 'none drawn (entered height 54")'
    assert '54"' in row.required and '36"' in row.required
    assert 'entered Deck height' in row.check
    assert 'assumed' not in row.required


def test_entered_height_30_or_under_is_ok_and_shown():
    # Posts foundation would otherwise be an assumed 54.5" WARN.
    row = _guard(_porch(deck_height_in=24))
    assert row.severity == 'OK'
    assert row.provided == 'not required (entered height 24")'
    row = _guard(_porch(deck_height_in=30))
    assert row.severity == 'OK'          # exactly 30" needs no guard (> 30")


def test_entered_height_just_over_30_is_error():
    assert _guard(_porch(deck_height_in=30.5)).severity == 'ERROR'


def test_blank_height_keeps_the_assumed_warn_with_new_text():
    row = _guard(_porch())
    assert row.severity == 'WARN'
    assert row.required == 'height assumed 54.5" - set Deck height in the room properties'
    assert row.provided == 'none drawn'


@pytest.mark.parametrize('raw', [None, '', '  ', 0, 0.0, '0', -12, 'abc', True,
                                 float('nan'), float('inf'), [], {}, 5000])
def test_blank_or_junk_height_counts_as_unset(raw):
    assert irc.entered_deck_height_in({'deck_height_in': raw}) is None
    row = _guard(_porch(deck_height_in=raw))
    assert row.severity == 'WARN' and row.required.startswith('height assumed ')


@pytest.mark.parametrize('raw,want', [(54, 54.0), (54.5, 54.5), ('54', 54.0),
                                      (' 42.5 ', 42.5), ('48"', 48.0)])
def test_numeric_and_numeric_text_heights_are_read(raw, want):
    assert irc.entered_deck_height_in({'deck_height_in': raw}) == want


def test_height_is_read_from_an_object_or_a_dict_or_nothing():
    assert irc.entered_deck_height_in(SimpleNamespace(deck_height_in=60)) == 60.0
    assert irc.entered_deck_height_in(SimpleNamespace()) is None
    assert irc.entered_deck_height_in({}) is None
    assert irc.entered_deck_height_in(None) is None


def test_entered_height_beats_drawn_posts_and_flags_the_disagreement():
    # Drawn post + 3 ft post height gives 55.5". The entered 24" wins -> OK.
    post = {'type': 'post', 'id': 'p1', 'x': 0, 'y': -120, 'size': 3.5}
    row = _guard(_porch(deck_height_in=24) + [post], post_height_ft=3.0)
    assert row.severity == 'OK'
    assert 'entered Deck height' in row.check
    assert 'differs' in row.check and '55.5"' in row.check
    # An entered 80" over the same posts is an ERROR at 80", not 55.5".
    row = _guard(_porch(deck_height_in=80) + [post], post_height_ft=3.0)
    assert row.severity == 'ERROR'
    assert '80"' in row.required and 'differs' in row.check
    # Within 1" of the drawn height: no disagreement note.
    row = _guard(_porch(deck_height_in=55.0) + [post], post_height_ft=3.0)
    assert row.severity == 'ERROR' and 'differs' not in row.check


def test_entered_height_beats_a_deck_project_height():
    row = _guard(_porch(deck_height_in=20), building_type='deck')
    assert row.severity == 'OK' and 'differs' in row.check


def test_no_disagreement_note_when_the_height_is_only_assumed():
    # Assumed is not a drawn height, so entering one is not a disagreement.
    row = _guard(_porch(deck_height_in=60))
    assert row.severity == 'ERROR' and 'differs' not in row.check


def test_guard_symbol_with_entered_height_stays_warn_and_shows_height():
    guard = {'type': 'fixture', 'id': 'g1', 'fixture_type': 'guardrail',
             'x': 0, 'y': -120, 'w': 180, 'h': 4, 'rotation': 0}
    if 'guardrail' not in irc.GUARD_FIXTURES:
        guard['fixture_type'] = sorted(irc.GUARD_FIXTURES)[0]
    row = _guard(_porch(deck_height_in=54) + [guard])
    assert row.severity == 'WARN' and '(entered height 54")' in row.provided


def test_entered_height_is_used_in_rails_mode():
    rows = _rows(_run(_porch(deck_height_in=54), surface_mode='rails_4',
                      foundation_type='posts'), 'Guard height R312.1.2')
    assert rows and 'entered Deck height' in rows[0].check and '54"' in rows[0].check


def test_joist_fill_takes_the_height_of_the_room_it_sits_under():
    fill = {'type': 'joist_fill', 'id': 'jf', 'x': 0, 'y': -120, 'w': 180, 'h': 120,
            'label': ''}
    row = _guard(_porch(deck_height_in=60) + [fill])
    assert row.severity == 'ERROR' and '60"' in row.required


def test_unlabelled_joist_fill_can_carry_its_own_height():
    fill = {'type': 'joist_fill', 'id': 'jf', 'x': 0, 'y': -120, 'w': 180, 'h': 120,
            'label': 'Rear Deck', 'deck_height_in': 40}
    items = [{'type': 'room', 'id': 'm', 'x': 0, 'y': 0, 'w': 336, 'h': 480,
              'label': 'Main'}, fill]
    row = _guard(items)
    assert row.severity == 'ERROR' and row.provided == 'none drawn (entered height 40")'


# -- (2) ASCII-only CodeChecker output --------------------------------------------

def _non_ascii_string_constants(path, marker=None):
    with open(path, encoding='utf-8') as fh:
        src = fh.read()
    tree = ast.parse(src)
    lo = 0
    if marker:
        lo = next(i for i, ln in enumerate(src.splitlines(), 1) if marker in ln)
    bad = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                and getattr(node, 'lineno', 0) >= lo
                and any(ord(c) > 127 for c in node.value)):
            bad.append((node.lineno, sorted({c for c in node.value if ord(c) > 127})))
    return bad


@pytest.mark.parametrize('name,marker', [
    ('code_checks_irc.py', None),
    ('code_tables.py', None),
    ('estimator.py', '2024 IRC Code Compliance Engine'),  # B3 9:26   # CodeChecker part
])
def test_codechecker_sources_have_no_non_ascii_string_constants(name, marker):
    # Parsed strings, so '\u2265' escapes count the same as typed glyphs.
    assert _non_ascii_string_constants(os.path.join(_ROOT, name), marker) == []


def _csv_and_plain(report):
    return report.to_csv(), report.to_plain_text()


@pytest.mark.parametrize('path,kw', [
    (_TEST_HOUSE, dict(foundation_type='concrete_wall', include_roof=True)),
    (_TEST_HOUSE, dict()),
    (_KYLE2, dict(foundation_type='footer_block', building_type='building',
                  num_stories=2, include_roof=True)),
])
def test_house_rows_csv_and_text_are_pure_ascii(path, kw):
    report = _run(_load(path), **kw)
    assert report.issues
    for i in report.issues:
        for field in (i.element, i.location, i.check, i.required, i.provided):
            assert field.isascii(), (i.element, field)
    for out in _csv_and_plain(report):
        assert out.isascii(), [c for c in out if ord(c) > 127]
        for dash in ('\u2014', '\u2013', '\u2212'):
            assert dash not in out


def test_guard_and_girder_rows_are_ascii_too():
    items = _porch(deck_height_in=60)
    post = {'type': 'post', 'id': 'p1', 'x': 0, 'y': -120, 'size': 3.5}
    report = _run(items + [post], foundation_type='footer_block')
    for out in _csv_and_plain(report):
        assert out.isascii()


def test_truss_count_note_still_parses_the_times_sign_and_ascii_x():
    # The notes come from the takeoff; the matcher accepts both spellings.
    x_sign = chr(0xd7)
    for sep in ('x', x_sign):
        lines = [SimpleNamespace(
            category='Roof Framing', description='Truss top-chord lumber (2x4)',
            notes=f"2 {sep} 16'4\" {sep} 21 trusses (top chord)", qty=1, unit='bd ft')]
        assert irc._site_built_truss_count_from_lines(lines) == 21


# -- (3) R502.5 / Table R602.7(2) floor girders ---------------------------------

# Independent transcription of 2024 IRC Table R602.7(2) (ft-in) from
# joistspan.com/headers; code_tables was parsed from the UpCodes text.
_T = {
    1: {(2, '2x4'): ('4-1', '2-10', '2-4'), (2, '2x6'): ('6-1', '4-4', '3-6'),
        (2, '2x8'): ('7-9', '5-5', '4-5'), (2, '2x10'): ('9-2', '6-6', '5-3'),
        (2, '2x12'): ('10-9', '7-7', '6-3'), (3, '2x8'): ('9-8', '6-10', '5-7'),
        (3, '2x10'): ('11-5', '8-1', '6-7'), (3, '2x12'): ('13-6', '9-6', '7-9'),
        (4, '2x8'): ('11-2', '7-11', '6-5'), (4, '2x10'): ('13-3', '9-4', '7-8'),
        (4, '2x12'): ('15-7', '11-0', '9-0')},
    2: {(2, '2x4'): ('2-7', '1-11', '1-7'), (2, '2x6'): ('3-11', '2-11', '2-5'),
        (2, '2x8'): ('5-0', '3-8', '3-1'), (2, '2x10'): ('5-11', '4-4', '3-7'),
        (2, '2x12'): ('6-11', '5-2', '4-3'), (3, '2x8'): ('6-3', '4-7', '3-10'),
        (3, '2x10'): ('7-5', '5-6', '4-6'), (3, '2x12'): ('8-8', '6-5', '5-4'),
        (4, '2x8'): ('7-2', '5-4', '4-5'), (4, '2x10'): ('8-6', '6-4', '5-3'),
        (4, '2x12'): ('10-1', '7-5', '6-2')},
}


def _in(text):
    ft, inch = text.split('-')
    return int(ft) * 12 + int(inch)


def test_girder_table_matches_the_published_2024_r602_7_2_values():
    n = 0
    for floors, rows in _T.items():
        assert set(ct.GIRDER_R602_7_2_SPANS_IN[floors]) == set(rows)
        for key, texts in rows.items():
            want = tuple(_in(t) for t in texts)
            assert ct.GIRDER_R602_7_2_SPANS_IN[floors][key] == want, (floors, key)
            for w, inches in zip((12, 24, 36), want):
                assert ct.max_girder_span_in(key[0], key[1], w, floors) == inches
                n += 1
    assert n == 66


def test_girder_span_interpolates_and_does_not_extrapolate():
    # 2-2x8, one floor: 7-9 at 12 ft (93") and 5-5 at 24 ft (65"); 20 ft is 2/3.
    assert ct.max_girder_span_in(2, '2x8', 20) == pytest.approx(93 - 28 * 8 / 12)
    assert ct.max_girder_span_in(2, '2x8', 30) == pytest.approx((65 + 53) / 2)
    assert ct.max_girder_span_in(2, '2x8', 11.9) is None
    assert ct.max_girder_span_in(2, '2x8', 36.1) is None
    assert ct.max_girder_span_in(1, '2x8', 20) is None          # single ply: not in table
    assert ct.max_girder_span_in(5, '2x8', 20) is None
    assert ct.max_girder_span_in(2, '2x14', 20) is None
    assert ct.max_girder_span_in(2, '2x8', 20, floors=3) is None
    assert ct.max_girder_span_in(2, '2x8', 'wide') is None
    assert ct.max_girder_span_in(2, '2x8', float('nan')) is None


def _girder_note(place='crawl space', span=30.0, n=2, spec='2-2x8', bay=10.0, post=8):
    return (f'{place}: joist span {span:.1f} ft is over 8 ft, so {n} dropped '
            f'{"girder" if n == 1 else "girders"} ({spec}) carry the joists, '
            f'{bay:.1f} ft bays (IRC R502.3.1(2)); joists lap over the girder. '
            f'Posts about every {post} ft (8 under each girder).')


def _fake_takeoff(items, settings, *notes):
    lines = []
    for note in notes:
        plies, size = re.search(r'\((\d)-(2x\d+)\)', note).groups()
        lines.append(SimpleNamespace(
            category='Substructure', description=f"{plies}-ply {size} girder x 8'",
            notes=note, qty=4, unit='pcs'))
        lines.append(SimpleNamespace(category='Substructure',
                                     description=f"{plies}-ply {size} girder x 16'",
                                     notes='2 girder lines', qty=12, unit='pcs'))
    return irc._Takeoff(items, settings, SimpleNamespace(lines=lines))


def _girder_rows(*notes, stories=1):
    st = EstimatorSettings(num_stories=stories)
    report = CodeReport()
    irc.check_girders(report, [], st, _fake_takeoff([], st, *notes))
    return report.issues


def test_girder_over_the_table_is_error_with_numbers():
    rows = _girder_rows(_girder_note(spec='2-2x8', bay=10.0, post=8))
    assert len(rows) == 1
    r = rows[0]
    assert r.severity == 'ERROR' and r.element == 'Cantilever R502.5 (Table R602.7(2))'
    assert r.location == 'crawl space cantilever 1'
    assert r.required.startswith('max 6\'-2" (10.0 ft tributary = 20.0 ft table width, '
                                 '2-ply 2x8, one floor)')
    assert r.provided == '8 ft between posts'
    assert 'R602.7' in r.element and r.check.isascii() and r.required.isascii()


def test_girder_within_the_table_is_ok():
    # 3-2x12 at 12 ft table width (6 ft bays): 13-6 = 162", posts every 8 ft.
    rows = _girder_rows(_girder_note(spec='3-2x12', span=18.0, n=2, bay=6.0, post=8))
    assert [r.severity for r in rows] == ['OK']
    assert 'max 13\'-6"' in rows[0].required
    # Exactly at the limit is OK (6 ft bays: 2-2x12 at 12 ft = 10-9; post 10 ft < 129").
    rows = _girder_rows(_girder_note(spec='2-2x12', span=18.0, n=2, bay=6.0, post=10))
    assert [r.severity for r in rows] == ['OK']


def test_girder_outside_the_table_is_warn_not_ok():
    # 20 ft bays = 40 ft table width: past the 36 ft column.
    rows = _girder_rows(_girder_note(spec='3-2x12', span=40.0, n=1, bay=20.0, post=6))
    assert [r.severity for r in rows] == ['WARN']
    assert 'outside 12-36 ft' in rows[0].required
    # 3 ft bays = 6 ft table width: below the 12 ft column.
    rows = _girder_rows(_girder_note(spec='2-2x8', span=12.0, n=3, bay=3.0, post=8))
    assert [r.severity for r in rows] == ['WARN']
    # Single-ply is not a Table R602.7(2) size.
    rows = _girder_rows(_girder_note(spec='1-2x8', bay=10.0))
    assert [r.severity for r in rows] == ['WARN'] and 'not a Table R602.7(2) size' in rows[0].required


def test_girder_one_floor_ok_but_second_floor_could_bear_is_warn():
    # 3-2x12 at 20 ft table width: one floor 130", two floors 86"; posts 8 ft = 96".
    note = _girder_note(spec='3-2x12', span=30.0, n=2, bay=10.0, post=8)
    assert [r.severity for r in _girder_rows(note, stories=1)] == ['OK']
    rows = _girder_rows(note, stories=2)
    assert [r.severity for r in rows] == ['WARN']
    assert 'two floors' in rows[0].required and "7'-2\"" in rows[0].required
    # The second-floor girder of a two-story house has nothing above it.
    up = _girder_note(place='second floor', spec='3-2x12', span=30.0, n=2, bay=10.0, post=8)
    assert [r.severity for r in _girder_rows(up, stories=2)] == ['OK']


def test_girder_rows_are_numbered_per_place():
    rows = _girder_rows(_girder_note(), _girder_note(spec='2-2x10', bay=13.7, span=41.0),
                        _girder_note(place='second floor'))
    assert [r.location for r in rows] == ['crawl space cantilever 1', 'crawl space cantilever 2',
                                          'second floor cantilever 1']


def test_no_girder_rows_without_a_house_floor_girder():
    assert _girder_rows() == []
    assert _rows(_run(_load(_TEST_HOUSE)), 'Girder') == []          # default: posts


def test_kyle2_girders_fail_table_r602_7_2():
    # kyle2.acad: wings 30 ft wide (2 girders, 10.0 ft bays), center and second
    # floor 41 ft wide (2 girders, 13.7 ft bays), posts every 8 ft, joist 2x10 @ 16,
    # species SP. Prince (cp-r9): the takeoff's 2-ply 2x8 / 2-ply 2x10 failed
    # Table R602.7(2) (~6 ft, not 8 ft): 4 ERRORs.
    # qb-r8 Wren E: the takeoff now sizes with Table R602.7(2): wings 2-ply 2x12
    # (max 8'-7"), center 3-ply 2x12 (max 9'-0"). No ERROR; the crawl girders WARN
    # (two-floor value if a bearing wall above carries the second floor).
    # qb-gc3 (owner defaults A/B, "with code warnings"): 3-ply 2x10, posts
    # every 8 ft, one girder per 30 ft wing (15 ft bays, 30 ft table width,
    # max 7'-4"), 2 on the 41 ft center (max 7'-7"). Past the table: 4 rows,
    # and the takeoff warns that the owner default is kept. qb-gc3 follow-up
    # (owner/CQ): default A past the table is a WARN, not an ERROR.
    report = _run(_load(_KYLE2), foundation_type='footer_block', building_type='building',
                  num_stories=2, include_roof=True)
    rows = _rows(report, 'Cantilever')
    # UX1-fix (GC ruling): each crawl cantilever's tightened-spacing ERROR is followed by a
    # floors-above WARN (the two-floor limit); the second floor has nothing above it.
    assert [(r.location, r.severity) for r in rows] == [
        ('crawl space cantilever 1', 'ERROR'), ('crawl space cantilever 1', 'WARN'),
        ('crawl space cantilever 2', 'ERROR'), ('crawl space cantilever 2', 'WARN'),
        ('crawl space cantilever 3', 'ERROR'), ('crawl space cantilever 3', 'WARN'),
        ('second floor cantilever 1', 'ERROR')]   # UX2-4a
    errs = [r for r in rows if r.severity == 'ERROR']
    by = {r.location: r for r in errs}
    assert '3-ply 2x10' in by['crawl space cantilever 1'].required
    assert by['crawl space cantilever 1'].required.startswith('max 7\'-7"')
    assert '3-ply 2x10' in by['crawl space cantilever 2'].required
    assert by['crawl space cantilever 2'].required.startswith('max 7\'-4"')
    # UX2-4a (owner + GC 2, Dec 12 2026): the drawn 8 ft is past the table, an ERROR; the takeoff
    # and plan use the table spacing (7.58 ft center, 7.33 ft wings).
    assert all(r.provided == '8 ft between posts (drawn)' for r in errs)
    assert all('two floors' in r.required for r in rows if r.severity == 'WARN')


def test_kyle2_girder_rows_do_not_depend_on_the_species_column():
    # All four R602.7(2) species share one value; the row ignores ky species.
    base = dict(foundation_type='footer_block', building_type='building',
                num_stories=2, include_roof=True)
    got = set()
    for sp in ('SP', 'DF-L', 'HF', 'SPF', None):
        ky = KY_DEFAULTS.copy()
        if sp is None:
            ky.pop('lumber_species', None)
        else:
            ky['lumber_species'] = sp
        got.add(tuple((r.location, r.severity, r.required)
                      for r in _rows(_run(_load(_KYLE2), ky=ky, **base), 'Cantilever')))
    assert len(got) == 1
