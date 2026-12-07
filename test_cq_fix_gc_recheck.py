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
    fp = next(l for d, l in deck.items() if d == 'Front Porch: Deck footing concrete (ready-mix)')
    assert fp.qty == pytest.approx(0.42, abs=0.006)


# ---- 2. free-standing: cite, lateral bracing note, beam bay -----------------
def _walls_only():
    return B._walls_only()


def test_free_standing_row_cites_r507_1_and_flags_lateral_bracing():
    rep, s = B._run(_walls_only(), [B._sec('Rear Deck', 11.0, 16.0)], **SLAB_C)
    cr = CodeChecker().run([dict(i) for i in _walls_only()], s)
    led = [i for i in cr.issues if i.element == 'Ledger' and 'Free-standing' in i.check]
    assert led and all('R507.1' in i.check and 'R507.2)' not in i.check for i in led)
    lat = [i for i in cr.issues if i.element == 'Lateral']
    assert lat and lat[0].severity == 'WARN'
    assert 'supplier or PE' in lat[0].required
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
