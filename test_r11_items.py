# -*- coding: utf-8 -*-
"""
DennCad qb-r11 (CQ, Nov 28 2026 4:26 AM) on top of 545c7c8.

1) Upper-floor cantilever posts on every foundation: listed, with a BC post
   cap and a post base on the floor framing; no footing, rebar or J-bolt.
2) Wren's 8 unframed openings appear as warnings in the list and the CSV.

Run:  python -m pytest test_r11_items.py
"""
import csv
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import estimator as M  # noqa: E402
from estimator import MaterialEstimator, EstimatorSettings  # noqa: E402
import test_material_list_format as F  # noqa: E402
import test_r9_girder_footings as G  # noqa: E402


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _q(rep, *subs):
    return sum(float(ln.qty) for ln in _lines(rep, *subs))


def _footing_bits(rep):
    """Girder-post footing / rebar / J-bolt lines (not the upper-floor base)."""
    return [(ln.description, ln.qty) for ln in rep.lines
            if any(s in ln.description.lower() for s in
                   ('cantilever post 12"', 'cantilever post #4', 'cantilever post 1/2"',
                    'cantilever post footing', 'cantilever post hole'))]


# -- 1) upper-floor cantilever posts on every foundation --------------------------

# kyle2 first floor (test_r9_girder_footings): Left and Right wing 30 x 50,
# Center 56 x 41. qb-gc3 owner default B: one girder per wing (30 ft),
# the 41 ft center keeps 2; posts every 8 ft along the long side: wings
# 8 x 2 = 16, center 8 x 2 = 16, total 32 first-floor
# cantilever posts (crawl only; posts foundation uses the 134-point grid).
# Second floor: Center 56 x 41, joist span 41 ft, 2 girders along 56 ft,
# posts every 8 ft: 0, 8, ... 56 = 8 per girder x 2 = 16. Those 16 get a
# cap and a base on the floor framing, no footing.

def test_upper_girder_posts_on_every_foundation():
    for fd in ('footer_block', 'concrete_wall', 'posts', 'slab'):
        for fs in ('', '2x10'):
            rep = G._kyle2(foundation_type=fd, floor_system=fs)
            # 16 upper posts, 16 caps, 16 bases; note names the bearing.
            if fd in ('footer_block', 'concrete_wall') and fs == '2x10':
                # OWNER6 (GC-check-OWNER5 home girder): auto floor framing (floor_system set) uses whole-house girder lines across the rooms: 34 crawl posts about 2 ft, cut 4 per 8 ft stick, + 16 upper = 25 sticks, on pads (no tube forms).
                post = [ln for ln in _lines(rep, 'post ×') if ln.category == 'Substructure']
                assert len(post) == 1 and int(post[0].qty) == 28, (fd, fs, post)   # OWNER7: cut posts carry the 10% waste
                assert '+ 18 upper-floor posts' in post[0].notes
                bases = _lines(rep, 'cantilever post base')
                caps = _lines(rep, 'post cap (cantilever-to-post)')
                assert [int(b.qty) for b in bases] == [54] and [int(c.qty) for c in caps] == [54]
                assert '36 first-floor' in bases[0].notes and '18 upper-floor' in caps[0].notes
                assert not _lines(rep, 'cantilever post 12" dia. sonotube')
                continue
            if fd in ('footer_block', 'concrete_wall'):
                post = [ln for ln in _lines(rep, 'post ×') if ln.category == 'Substructure']
                # qb-gc3 owner default B: 32 first-floor girder posts (was 48).
                assert len(post) == 1 and int(post[0].qty) == 34 + 18, (fd, fs, post)     # UX2-4a
                assert '34 first floor on footings + 18 upper floor, bear on the cantilever or blocking below' in post[0].notes
            else:
                gp = _lines(rep, 'cantilever post ×')
                assert len(gp) == 1 and int(gp[0].qty) == 18, (fd, fs, gp)     # UX2-4a
                assert gp[0].notes == ('18 posts × 8 ft stock  (under the cantilevers: '
                                       '18 upper floor, bear on the cantilever or blocking below)')
            bases = _lines(rep, 'cantilever post base')
            caps = _lines(rep, 'post cap (cantilever-to-post)')
            # B3 GC-A31: kyle2's 3-ply cantilever sits on 6x6 posts (CB66 base, 3-ply cap).
            assert all(ln.description == 'Simpson CB66 cantilever post base' for ln in bases)
            assert all(ln.description == 'Simpson 3-ply-on-6x6 post cap (cantilever-to-post)' for ln in caps)
            if fd in ('footer_block', 'concrete_wall'):
                # qb-r12: the 32 first-floor (qb-gc3 default B, was 48) and
                # 16 upper-floor caps (and bases) are one line of 48.
                assert len(bases) == 1 and int(bases[0].qty) == 52, (fd, fs, bases)
                assert len(caps) == 1 and int(caps[0].qty) == 52, (fd, fs, caps)
                assert '34 first-floor' in (bases[0].notes or '') and '18 upper-floor' in (bases[0].notes or '')
                assert '34 first-floor' in (caps[0].notes or '') and '18 upper-floor' in (caps[0].notes or '')
                assert 'nailed or bolted to the floor framing' in bases[0].notes
                assert 'bear on the cantilever or blocking below' in bases[0].notes
                up_bases, up_caps = bases, caps
            else:
                # Slab and posts: the 16 upper-floor caps and bases only.
                assert len(bases) == 1 and int(bases[0].qty) == 18, (fd, fs, bases)
                assert len(caps) == 1 and int(caps[0].qty) == 18, (fd, fs, caps)
                assert 'upper-floor' in (bases[0].notes or '')
                assert 'nailed or bolted to the floor framing' in bases[0].notes
                assert 'bear on the cantilever or blocking below' in bases[0].notes
                up_bases, up_caps = bases, caps
            # No 'anchor' in the new names (Prince's sill-bolt substring).
            assert 'anchor' not in up_bases[0].description.lower()
            assert 'anchor' not in up_caps[0].description.lower()
            # No extra J-bolts, tubes, rebar or footing concrete for the 16.
            if fd in ('footer_block', 'concrete_wall'):
                assert int(_q(rep, 'cantilever post 1/2" j-bolt')) == 34
                assert int(_q(rep, 'cantilever post 12" dia. sonotube')) == 34
                assert int(_q(rep, 'cantilever post #4 rebar')) == 31
                assert _q(rep, 'cantilever post footing concrete (ready-mix)') == 3.46
            else:
                assert _footing_bits(rep) == []
            if fd == 'posts':
                assert int(_q(rep, '4x4 post ×')) == 134
                assert int(_q(rep, '12" dia. sonotube tube form')) == 134
                assert '(134 footings)' in _lines(rep, 'post footing concrete')[0].notes


def test_one_story_house_adds_no_upper_girder_posts():
    # Wren is one story: 6 first-floor cantilever posts, no upper line.
    w = F.wren_report()
    house = [ln for ln in _lines(w, 'post ×') if ln.category == 'Substructure']
    assert [(ln.qty, ln.notes) for ln in house] == [
        (7, '7 posts × 8 ft stock  (under the cantilevers)')]   # B3: PT 6x6 (GC-A31); UX2-4a: 7.58 ft
    assert int(_q(w, 'cantilever post base')) == 7
    assert int(_q(w, 'post cap (cantilever-to-post)')) == 7
    assert not [ln for ln in w.lines if 'upper-floor' in (ln.notes or '')]


# -- 2) Wren's 8 unframed openings in the list and the CSV --------------------

WREN_UNFRAMED = [
    'Door 32" at (96, 192)-(128, 192) is not along a wall (no wall on floor 1 within 18"); not framed.',
    'Window 72" at (156, 96)-(228, 96) is not along a wall (only one end is on a wall on floor 1); not framed.',
    'Window 72" at (-180, 96)-(-108, 96) is not along a wall (only one end is on a wall on floor 1); not framed.',
    'Door 72" and Door 24" overlap 24" on wall (-180, 336)-(156, 336); Door 24" not framed.',
    'Door 72" and Door 30" overlap 12" on wall (-180, 336)-(156, 336); Door 30" not framed.',
    'Door 36" and Window 48" overlap 12" on wall (-180, -144)-(156, -144); Window 48" not framed.',
    'Door 72" and Window 72" overlap 24" on wall (-180, -144)-(156, -144); Window 72" not framed.',
    'Window 72" and Window 30" overlap 30" on wall (156, 144)-(444, 144); Window 30" not framed.',
]


def test_wren_unframed_openings_are_in_the_list_and_the_csv():
    # Already in report.warnings (qb-r10 a). Confirm the user sees all 8
    # in the list text and as Warning rows in the CSV (qb-r11 check).
    rep = F.wren_report()
    assert all(m in rep.warnings for m in WREN_UNFRAMED)
    assert sum(1 for m in rep.warnings if m.endswith('not framed.')) == 8
    lst = rep.render_list()
    _, _, warn = lst.partition('\n' + M.WARNINGS_HEADER + '\n')
    assert warn, 'list is missing the drawing-warnings block'
    for m in WREN_UNFRAMED:
        assert m in warn, m
    rows = list(csv.reader(io.StringIO(rep.to_csv())))
    csv_warns = [r[1] for r in rows if r and r[0] == 'Warning']
    for m in WREN_UNFRAMED:
        assert m in csv_warns, m
    assert rows[-1][0] == 'Note'
