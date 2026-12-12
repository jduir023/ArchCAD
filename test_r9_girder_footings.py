# -*- coding: utf-8 -*-
"""
DennCad qb-r9 (CQ, Nov 28 2026 3:47 AM) on top of 39b9bdf: every first-floor
crawl cantilever post gets a footing, tightened posts included once.

Size and pour reuse the posts-foundation pier footing: settings.footing_dia_in
(12") tube form, settings.footing_depth_in (42" = 3.5 ft) deep, 0.60 cu ft
per 80 lb bag, READY_MIX_MIN_CUYD (1.0 cu yd) by truck.  One hole:
pi x (1 ft / 2)^2 x 3.5 ft = 2.749 cu ft -> 2.749 / 0.60 = 4.58 -> 5 bags.

Foundations:
  footer_block, concrete_wall: cantilever posts only (the wall carries the
      perimeter), one footing line set for all of them.
  posts: no first-floor girder (the post grid carries the floor); the grid
      posts keep their own pier footings, unchanged.
  slab: no first-floor girder, no posts; unchanged.

Run:  python -m pytest test_r9_girder_footings.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import MaterialEstimator, EstimatorSettings  # noqa: E402


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in ln.description.lower() for s in subs)]


def _q(rep, *subs):
    return sum(float(ln.qty) for ln in _lines(rep, *subs))


def _kyle2(**kw):
    with open(os.path.join(HERE, 'kyle2.acad'), encoding='utf-8') as fh:
        items = json.load(fh)['items']
    return MaterialEstimator().run([dict(i) for i in items], EstimatorSettings(**kw))


# kyle2 first floor: Left and Right wing 30 x 50 ft, Center 56 x 41 ft.
# qb-gc3 owner default B: a span up to 40 ft gets one center girder; the
# 41 ft center keeps the joist table's 2. Girders run the long side, posts
# every 8 ft along them (owner default A, 3-ply 2x10):
#   wings 30 ft: 1 girder, 50 ft: 0, 8, ... 48, 50 = 8 posts x 2 wings = 16
#   center 41 ft: 2 girders, 56 ft: 0, 8, ... 56 = 8 posts x 2 = 16
#   = 32 cantilever posts, 32 footings, 32 tube forms (3.5 ft / 4 ft = 1 each).
# Concrete: 32 x 2.749 = 88.0 cu ft = 3.26 cu yd (ready-mix, over 1 cu yd);
# bagged: 5 bags per hole x 32 = 160 bags.

def test_kyle2_crawl_girder_posts_each_get_one_footing():
    for fd in ('footer_block', 'concrete_wall'):
        for fs in ('', '2x10'):
            rep = _kyle2(foundation_type=fd, floor_system=fs)
            if fs == '2x10':
                # OWNER6 (GC-check-OWNER5 home girder): auto floor framing (floor_system set) uses whole-house girder lines across the rooms: 34 crawl posts about 2 ft, cut 4 per 8 ft stick, + 16 upper = 25 sticks, on pads (no tube forms).
                assert int(_q(rep, 'post ×')) == 28, (fd, fs)   # OWNER7: cut posts carry the 10% waste
                assert '36 posts' in _lines(rep, 'post ×')[0].notes
                assert not _lines(rep, 'cantilever post 12" dia. sonotube')
                assert _lines(rep, 'cantilever post footing pad concrete')
                continue
            # qb-r10 f: + 16 second-floor cantilever posts in the line (no footing).
            # UX2-4a: posts tightened to Table R602.7(2): center 2 girders at 7.58 ft (27.4 ft
            # table width), wings at 7.33 ft (30 ft): 34 first floor + 18 second floor.
            assert int(_q(rep, 'post ×')) == 34 + 18, (fd, fs)
            assert int(_q(rep, 'cantilever post 12" dia. sonotube tube form')) == 34
            conc = _lines(rep, 'cantilever post footing concrete')
            assert [(c.description, c.qty, c.unit) for c in conc] == [
                ('Cantilever post footing concrete (ready-mix)', 3.46, 'cu yd')], conc
            assert '2.75 cu ft each, 93.5 cu ft total' in conc[0].notes
            assert not _lines(rep, 'footing (added posts)')


def test_kyle2_crawl_bagged_is_bags_per_hole_plus_a_total():
    rep = _kyle2(foundation_type='footer_block', concrete_supply='bags')
    per = _lines(rep, '80lb bags per 12" cantilever post hole x34')
    assert [int(p.qty) for p in per] == [5]
    total = _lines(rep, 'cantilever post footing concrete 80 lb bags')
    assert [int(t.qty) for t in total] == [170]
    # Ready-mix forced: one cu yd line, no per-hole line.
    rm = _kyle2(foundation_type='footer_block', concrete_supply='ready_mix')
    assert not _lines(rm, 'cantilever post hole')
    assert _q(rm, 'cantilever post footing concrete (ready-mix)') == 3.46


def test_kyle2_posts_and_slab_keep_their_own_footings():
    # Posts: 134 distinct grid posts on 134 footings (the post line counted
    # the 2 shared region-edge points twice, 136, until qb-r9 fix 1; see
    # test_r9_posts_once.py); no cantilever post footing.
    rep = _kyle2(foundation_type='posts')
    # qb-r11: 16 upper-floor cantilever posts on their own line, with a base and
    # cap, no footing (see test_r11_items.py). The first-floor grid is still
    # 134 posts on 134 footings; no cantilever post footing.
    assert int(_q(rep, '4x4 post ×')) == 134
    assert int(_q(rep, 'cantilever post ×')) == 18          # UX2-4a: 7.58 ft upper posts
    assert int(_q(rep, '12" dia. sonotube tube form')) == 134
    assert not _lines(rep, 'cantilever post 12"') and not _lines(rep, 'cantilever post footing')
    slab = _kyle2(foundation_type='slab')
    # qb-r11: slab first floor has no posts; the 16 upper cantilever posts remain.
    assert int(_q(slab, 'cantilever post ×')) == 18
    assert not _lines(slab, 'cantilever post footing') and not _lines(slab, '4x4 post ×')


# 41 x 60 ft room on a block crawl: 2 girders along the 60 ft side.
#   posts drawn at 8 ft: 3-ply 2x12 spans (max 9'-0"), 0, 8, ... 56, 60 =
#       9 per girder x 2 = 18 posts, 18 footings; 18 x 2.749 = 49.5 cu ft =
#       1.83 cu yd.
#   posts drawn at 10 ft: tightened to 9 ft, 0, 9, ... 54, 60 = 8 per girder
#       (7 at 10 ft + 1 added) x 2 = 16 posts, 16 footings (the 2 added are
#       in the 16 once); 16 x 2.749 = 44.0 cu ft = 1.63 cu yd.
TIGHT = [{'type': 'room', 'id': 'm', 'x': 0, 'y': 0, 'w': 492, 'h': 720,
          'label': 'Main'}]


def _tight(sp, **kw):
    return MaterialEstimator().run([dict(i) for i in TIGHT], EstimatorSettings(
        foundation_type='footer_block', building_type='building', num_stories=1,
        post_spacing_x_ft=sp, post_spacing_y_ft=sp, **kw))


def test_tightened_posts_are_footed_once():
    # UX2-4a: 3-ply 2x10 posts are tightened to Table R602.7(2): 8 ft and 10 ft both read
    # 7.58 ft, 9 x 2 = 18 (49.5 cu ft = 1.83 cu yd).
    for sp, n, cuyd in ((8, 18, 1.83), (10, 18, 1.83)):
        rep = _tight(sp)
        assert int(_q(rep, 'post ×')) == n, sp
        assert int(_q(rep, 'cantilever post 12" dia. sonotube tube form')) == n, sp
        assert _q(rep, 'cantilever post footing concrete (ready-mix)') == cuyd, sp
        assert len(_lines(rep, 'cantilever post', 'concrete')) == 1
        assert not _lines(rep, 'footing (added posts)')
    note = _lines(_tight(10), '3-ply 2x10 cantilever')[0].notes
    assert 'Posts tightened from 10 ft to 7.58 ft' in note
    # Prefer 2-ply tightens the posts (2-2x12 at 7'-2"): 10 per girder x 2 =
    # 20 posts, each footed once (55.0 cu ft = 2.04 cu yd).
    two = _tight(10, prefer_2ply_beams=True)
    assert int(_q(two, 'post ×')) == 20
    assert int(_q(two, 'cantilever post 12" dia. sonotube tube form')) == 20
    assert _q(two, 'cantilever post footing concrete (ready-mix)') == 2.04
    note = _lines(two, '2-ply 2x12 cantilever')[0].notes
    assert 'tightened from 10 ft to 7.16 ft' in note
    assert 'every cantilever post gets a footing' in note
    bags = _tight(10, prefer_2ply_beams=True, concrete_supply='bags')
    assert int(_q(bags, '80lb bags per 12" cantilever post hole x20')) == 5
    assert int(_q(bags, 'cantilever post footing concrete 80 lb bags')) == 100
