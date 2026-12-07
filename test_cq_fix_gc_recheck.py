# -*- coding: utf-8 -*-
"""GC-check-INTEG-1bae5d0 follow-ups (Dec 6 2026, 10:40 PM CT): deck footings,
free-standing deck cite and lateral-bracing note, beam-bay warning, species
note, the raised-eave wall, stud-height check, hurricane ties."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest

from estimator import CodeChecker, MaterialEstimator
import test_takeoff_accuracy as T
import test_cq_fix_b4f_all_drawings as G
import test_cq_fix_b4g_reardeck_lowslope as B
import test_r13_items as R13

STICK_B = G.STICK_B
SLAB_C = B.SLAB_C


# ---- 1. deck footings: half the joist span ----------------------------------
def test_kyles_rear_deck_and_porch_footings_and_concrete():
    items = B._items(B.KYLES) if os.path.exists(B.KYLES) else None
    if items is None:
        pytest.skip('kyles not here')
    rep, _s = G.run([dict(i) for i in items], **STICK_B)
    deck = {l.description: l for l in rep.lines if l.category == 'Deck'}
    rd = {d: l for d, l in deck.items() if d.startswith('Rear Deck: ') and 'footing tube' in d}
    assert sorted((d.split(': ')[1].split('"')[0], int(l.qty)) for d, l in rd.items()) == [
        ('14', 2), ('18', 1)]
    conc = next(l for d, l in deck.items() if d == 'Rear Deck: Deck footing concrete (ready-mix)')
    assert conc.qty == pytest.approx(0.56, abs=0.006)
    fourteen = next(l for d, l in deck.items() if d.startswith('Rear Deck: 14"'))
    assert 'If the yard has no 14 in. form, use 16 in.' in fourteen.notes
    assert '0.65 cy' in fourteen.notes
    fp = next(l for d, l in deck.items() if d == 'Front Porch: Deck footing concrete (ready-mix)')
    assert fp.qty == pytest.approx(0.42, abs=0.006)


# ---- 2. free-standing: cite, lateral bracing note, beam bay -----------------
def _walls_only():
    return B._walls_only()


def test_free_standing_row_cites_r507_1_and_flags_lateral_bracing():
    rep, s = B._run(_walls_only(), [B._sec('Rear Deck', 11.0, 16.0)], **SLAB_C)
    cr = CodeChecker().run([dict(i) for i in _walls_only()], s)
    led = [i for i in cr.issues if i.element == 'Ledger' and 'Free-standing' in i.check]
    assert led and all('R507.1' in i.check and 'R507.8' in i.check
                       and 'R507.2)' not in i.check for i in led)
    lat = [i for i in cr.issues if i.element == 'Lateral']
    assert lat and lat[0].severity == 'WARN'
    assert 'supplier or PE' in lat[0].required
    assert 'R507.1' in lat[0].check and 'R507.8' in lat[0].check
    # the takeoff post line says the same
    post = [l for l in rep.lines if l.category == 'Deck' and ' post' in l.description
            and l.description.startswith('Rear Deck: PT')]
    assert post and 'lateral bracing' in post[0].notes and 'supplier or PE' in post[0].notes


def test_ledgered_deck_has_no_lateral_bracing_row():
    rep, s = B._run(_walls_only(), [B._sec('Rear Deck', 11.0, 16.0)], **STICK_B)
    cr = CodeChecker().run([dict(i) for i in _walls_only()], s)
    assert not [i for i in cr.issues if i.element == 'Lateral']
    post = [l for l in rep.lines if l.category == 'Deck' and l.description.startswith('Rear Deck: PT')
            and ' post' in l.description]
    assert post and 'lateral bracing' not in post[0].notes


def test_short_of_posts_also_says_the_beam_bay_is_past_the_table():
    deck = {'type': 'room', 'x': 0, 'y': 288, 'w': 240, 'h': 144, 'label': 'Rear Deck'}
    house = {'type': 'room', 'x': 0, 'y': 0, 'w': 240, 'h': 288, 'label': 'Main'}
    walls = G.box_walls(0.0, 0.0, 240.0, 288.0)
    post = {'type': 'post', 'x': 120, 'y': 432, 'size': 3.5}
    s = T._settings([], post_height_ft=3.0, num_stories=1)
    rep = MaterialEstimator().run([house, deck, *walls, post], s)
    hits = [w for w in rep.warnings if 'drawn deck posts' in w and 'beam table wants' in w]
    assert hits and 'beam bay is 20.0 ft' in hits[0] and 'Table R507.5(1)' in hits[0]
    assert 'supplier or PE' in hits[0]

# ---- 3. species: SP-only joist says so --------------------------------------
def _joist_line(w, l):
    rep, _s = B._run(_walls_only(), [B._sec('Rear Deck', w, l)], **STICK_B)
    ln = [x for x in rep.lines if x.category == 'Deck' and x.description.startswith('Rear Deck: PT')
          and 'deck joist' in x.description]
    assert ln
    return ln[0]


def test_joist_sized_for_sp_only_says_so_on_the_list_line():
    ln = _joist_line(20.0, 16.0)       # 16 ft @ 16" is 2x12 on SP, past the table on others
    assert '2x12' in ln.description
    assert 'SP No. 2 only' in ln.notes and 'supplier' in ln.notes
    cr = CodeChecker().run([dict(i) for i in _walls_only()],
                           B._run(_walls_only(), [B._sec('Rear Deck', 20.0, 16.0)], **STICK_B)[1])
    assert any(i.element == 'Joist Fill' and i.required == '2x12+' for i in cr.issues)


def test_joist_that_every_species_passes_has_no_species_note():
    ln = _joist_line(20.0, 10.0)
    assert 'SP No. 2 only' not in ln.notes

# ---- 5. kyle2 25 ft run keeps its engineered / truss / PE flags -------------
def _kyle2_items():
    import json
    return [dict(i) for i in json.load(open(B.KYLE2, encoding='utf-8'))['items']]


@pytest.mark.skipif(not os.path.exists(B.KYLE2), reason='kyle2 not here')
def test_kyle2_25ft_run_keeps_engineered_truss_and_pe_flags():
    items = _kyle2_items()
    rep, s = G.run([dict(i) for i in items], **G.PRESETS['B'])
    cr = CodeChecker().run([dict(i) for i in items], s)
    raf = [i for i in cr.issues if i.element == 'Rafter' and '25.0 ft run' in i.check]
    assert raf and all(i.severity == 'ERROR' and i.required == '2x12+' for i in raf)
    assert any(i.element == 'Rafter span R802.4.1' and i.severity == 'WARN'
               and 'supplier/PE' in i.provided for i in cr.issues)
    assert any(i.element == 'Ridge R802.3' and 'engineered ridge beam (LVL)' in i.provided
               for i in cr.issues)
    assert any('is past 2024 IRC R802.4. Have the rafters checked by a supplier or PE' in w
               for w in rep.warnings)
    long_rafters = [l for l in rep.lines if l.description.startswith('2x8 rafter')]
    assert long_rafters and all('Have the rafters checked' in (l.notes or '')
                                for l in long_rafters)
    # the trussed presets show the engineered-truss row instead
    rep_c, s_c = G.run([dict(i) for i in items], **G.PRESETS['C'])
    cr_c = CodeChecker().run([dict(i) for i in items], s_c)
    assert any(i.element == 'Roof trusses R802.10.1' and 'Engineered' in i.check
               for i in cr_c.issues)


# ---- 6. truss clips: the count check follows the takeoff's own rule --------
@pytest.mark.skipif(not os.path.exists(B.KYLE2), reason='kyle2 not here')
@pytest.mark.parametrize('preset', ['A', 'C'])
def test_kyle2_truss_clips_are_not_a_false_error(preset):
    items = _kyle2_items()
    rep, s = G.run([dict(i) for i in items], **G.PRESETS[preset])
    clips = [l for l in rep.lines if l.description.startswith('Hurricane tie / truss clip')]
    # End trusses at x=360 and x=1032 land on the wing walls, so those two
    # north bearings are not bare: 27 of 180, 153 clips (GC 11:30 PM CT).
    assert sum(int(l.qty) for l in clips) == 153
    # one fraction for the whole merged line: 153 of 180, no per-piece "(31 of 58"
    assert len(clips) == 1 and '(153 of 180; none at an unsupported bearing)' in clips[0].notes
    assert '31 of 58' not in clips[0].notes and clips[0].notes.count(' of ') == 1
    assert any('no truss clips are counted there' in w for w in rep.warnings)
    cr = CodeChecker().run([dict(i) for i in items], s)
    row = [i for i in cr.issues if i.element == 'Roof uplift R802.11.1']
    assert len(row) == 1
    assert row[0].severity == 'WARN'
    assert '27 of 180 truss bearings have no wall or beam drawn under them' in row[0].check
    assert row[0].required.startswith('>= 153 connectors')
    assert 'takeoff 153 ties for 90 trusses' in row[0].provided

def test_truss_clip_check_discounts_only_the_bearings_the_takeoff_says_are_bare():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tests'))
    import test_code_checks_irc as TC

    def _row(ties):
        take = TC._roof_takeoff(
            ("28' Fink (common W) roof truss (6/12, 2x4 chords)", 19, 'each', ''),
            ("28' gable-end truss (6/12, 2x4 vertical web)", 2, 'each', ''),
            ('Hurricane tie / truss clip (Simpson H2.5A)', ties, 'each',
             '1 per truss at each bearing that sits on a wall or beam (40 of 42; '
             'none at an unsupported bearing)'))
        return TC._uplift(TC._HOUSE, take, roof_framing='truss', truss_source='bought')[0]
    ok = _row(40)           # 42 bearings, 2 bare: 40 needed
    assert ok.severity == 'WARN' and ok.required.startswith('>= 40 ')
    assert '2 of 42 truss bearings have no wall or beam' in ok.check
    short = _row(39)
    assert short.severity == 'ERROR'

# ---- 7. house center beam says Cantilever, never girder ---------------------
@pytest.mark.skipif(not (os.path.exists(B.KYLES) and os.path.exists(B.KYLE2)),
                    reason='kyles not here')
@pytest.mark.parametrize('src', ['KYLES', 'KYLE2'])
@pytest.mark.parametrize('preset', ['A', 'B', 'C'])
def test_house_projects_never_say_girder_for_the_floor_beam(src, preset):
    import re
    items = B._items(B.KYLES) if src == 'KYLES' else _kyle2_items()
    rep, s = G.run([dict(i) for i in items], **G.PRESETS[preset])
    cr = CodeChecker().run([dict(i) for i in items], s)
    texts = [l.description for l in rep.lines] + [l.notes or '' for l in rep.lines]
    texts += list(rep.warnings)
    texts += [' | '.join([i.element, i.location, i.check, i.required, i.provided])
              for i in cr.issues]
    # a hip girder TRUSS (truss-plant term) is a roof member, not the floor beam
    left = [re.sub(r'hip girder (roof )?truss|with the girder', '', t, flags=re.I)
            for t in texts]
    assert not [t for t in left if re.search('girder', t, re.I)]
    assert any('antilever' in t for t in texts)


# ---- 6. drawn posts: footings follow the drawn bay --------------------------
def _acad_items(name):
    import json
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'test_data', name)
    if not os.path.exists(path):
        pytest.skip(name + ' not here')
    return [dict(i) for i in json.load(open(path, encoding='utf-8'))['items']]


@pytest.mark.parametrize('acad', ['finishes-3d.acad', 'wren-test-house-20261127.acad'])
def test_drawn_four_posts_on_a_16ft_bay_each_take_an_18in_footing(acad):
    items = _acad_items(acad)
    rep, _s = G.run(items, **G.PRESETS['C'])
    tubes = [l for l in rep.lines if l.category == 'Deck' and 'footing tube' in l.description
             and l.description.startswith('Rear Deck:')]
    assert tubes, 'expected Rear Deck footing tubes'
    assert all('18"' in l.description for l in tubes), tubes
    assert sum(int(l.qty) for l in tubes) == 4
    assert not any('14"' in l.description for l in tubes)
    conc = next(l for l in rep.lines if l.description == 'Rear Deck: Deck footing concrete (ready-mix)')
    assert conc.qty == pytest.approx(1.01, abs=0.015)
    assert all('44 sqft' in (l.notes or '') for l in tubes)


@pytest.mark.parametrize('acad', ['finishes-3d.acad', 'wren-test-house-20261127.acad'])
@pytest.mark.parametrize('preset,trib,req', [('A', 48, '18"'), ('B', 48, '18"'),
                                             ('C', 44, '18"')])
# F-3: required is the even-inch tube the takeoff orders (17.2 / 16.6 -> 18 in).
def test_drawn_post_code_check_reads_the_takeoffs_tributary_and_footing(acad, preset, trib, req):
    """Wren, b7d8849 #2: the drawn-post Code Check said 12 in. provided vs 17.2
    needed (ERROR) while the takeoff ordered 18 in. tubes, and on C it used 48 sf
    against the takeoff's 44 sf."""
    items = _acad_items(acad)
    rep, s = G.run([dict(i) for i in items], **G.PRESETS[preset])
    cr = CodeChecker().run([dict(i) for i in items], s)
    rows = [i for i in cr.issues if i.element == 'Footing'
            and i.location.startswith('post ') and 'dia' in i.check.lower()]
    assert len(rows) == 4, [(i.location, i.check) for i in rows]
    for i in rows:
        assert i.severity == 'OK', (i.severity, i.check, i.required, i.provided)
        assert f'for {trib} sq ft (takeoff deck;' in i.check
        assert i.required == req and i.provided == '18"'
    tubes = [l for l in rep.lines if l.category == 'Deck' and 'footing tube' in l.description
             and l.description.startswith('Rear Deck:')]
    assert all('18"' in l.description and f'{trib} sqft' in (l.notes or '') for l in tubes)
    assert not [i for i in cr.issues if i.element == 'Footing' and i.severity == 'ERROR']


# House-drawn deck with a joist fill and no post items (the six deck-* samples):
# Code Check must use the takeoff plan, not _implied_posts at settings 8x8 / 12 in.
_DECK_SAMPLES = [
    'deck_samples/deck-wood.acad',
    'deck_samples/deck-wood-pergola.acad',
    'deck_samples/deck-wood-awning-poly.acad',
    'deck_samples/deck-wood-awning-shingles.acad',
    'deck_samples/deck-comp-solid.acad',
    'deck_samples/deck-comp-grooved-awning-metal.acad',
]


@pytest.mark.parametrize('acad', _DECK_SAMPLES)
def test_house_drawn_deck_without_posts_code_check_reads_takeoff_footings(acad):
    """The 12 in footing ERRORs were a Code Check / takeoff mismatch: nothing
    in the file sets 12 in, and the list already orders 2x12 in (20 sf ends)
    plus 2x16 in (40 sf inner)."""
    items = _acad_items(acad)
    assert not [i for i in items if i.get('type') == 'post']
    rep, s = G.run(items)
    cr = CodeChecker().run([dict(i) for i in items], s)
    rows = [i for i in cr.issues if i.element == 'Footing'
            and 'dia' in i.check.lower()]
    rear = [i for i in rows if str(i.location).startswith('Rear Deck post ')]
    assert len(rear) == 4, [(i.location, i.provided, i.severity, i.check) for i in rear]
    got = sorted((i.provided, int(i.check.split('for ')[1].split(' sq')[0])) for i in rear)
    assert got == [('12"', 20), ('12"', 20), ('16"', 40), ('16"', 40)]
    assert all(i.severity == 'OK' for i in rear)
    assert all('takeoff deck' in i.check for i in rear)
    # Cover posts, when the takeoff lists them, must also follow the plan
    # (no leftover settings-grid 12 in / 64 sf ERRORs).
    assert not [i for i in rows if i.severity == 'ERROR']
    tubes = [l for l in rep.lines if l.category == 'Deck' and 'footing tube' in l.description
             and l.description.startswith('Rear Deck:') and 'Cover:' not in l.description]
    assert sorted((d.split(': ')[1].split('"')[0], int(l.qty)) for l, d in
                  ((l, l.description) for l in tubes)) == [('12', 2), ('16', 2)]


@pytest.mark.parametrize('acad', ['finishes-3d.acad', 'wren-test-house-20261127.acad'])
def test_free_standing_drawn_deck_gets_the_ledger_and_lateral_rows(acad):
    """Wren, b7d8849 #3: the Lateral row showed only on kyles C; a free-standing
    deck drawn with the house (C, slab) carried the note alone."""
    items = _acad_items(acad)
    _rep, s = G.run([dict(i) for i in items], **G.PRESETS['C'])
    cr = CodeChecker().run([dict(i) for i in items], s)
    lat = [i for i in cr.issues if i.element == 'Lateral']
    led = [i for i in cr.issues if i.element == 'Ledger' and 'Free-standing' in i.check]
    assert len(lat) == 1 and lat[0].location == 'Rear Deck' and lat[0].severity == 'WARN'
    assert 'R507.1' in lat[0].check and 'R507.8' in lat[0].check
    assert len(led) == 1 and 'R507.8' in led[0].check
    # a ledgered deck (A, B) has neither row
    for preset in 'AB':
        _r, s2 = G.run([dict(i) for i in items], **G.PRESETS[preset])
        cr2 = CodeChecker().run([dict(i) for i in items], s2)
        assert not [i for i in cr2.issues if i.element == 'Lateral']
