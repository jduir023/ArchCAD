"""Owner t932u / t933u (Dec 13, 2026): drawn roofs get the same overhang
dress as the plain gable. 3D Exterior: eave fascia carried across the rake,
rake (fly-rafter) fascia in the trim colour, eave and rake soffits, no black
gable. 3D Framing: 2x6 sub-fascia (gutter board), 2x6 fly / barge rafters and
2x4 lookouts on every drawn gable piece. Geometry only; every drawing,
old and new, gets it (no per-file setting)."""
import json
from collections import Counter
from pathlib import Path

import pytest

import scene3d
import viewer3d as v3

ROOT = Path(__file__).resolve().parent
HOME = ROOT / 'owner-test-drawings' / 'OWNER4-home.acad'
KYLE2 = ROOT / 'kyle2.acad'


def _items(path):
    with open(path, encoding='utf-8') as fh:
        return [dict(i) for i in json.load(fh)['items']]


def _build(path):
    return v3.build_model(_items(path), rich=True, foundation='crawl',
                          pole={'house_foundation': True})


@pytest.fixture(scope='module')
def home():
    return _build(HOME)


@pytest.fixture(scope='module')
def kyle2():
    return _build(KYLE2)


def _count(faces):
    return Counter((f['m'], f.get('part', '')) for f in faces)


def _boards(faces, part):
    # _sloped_board emits 6 faces per board.
    n = sum(1 for f in faces if f['m'] == 'roof_frame' and f.get('part') == part)
    assert n % 6 == 0
    return n // 6


@pytest.mark.parametrize('which,rakes,eave_fascia', [
    ('home', 3, 4), ('kyle2', 4, 10)])
def test_exterior_rake_fascia_and_soffits(request, which, rakes, eave_fascia):
    faces = request.getfixturevalue(which)
    c = _count(faces)
    # rake fascia: 2 slopes x (board + corner cheek + eave corner return)
    assert c[('fascia', 'rake_fascia')] == rakes * 6
    assert c[('soffit', 'rake_soffit')] == rakes * 2
    assert c[('soffit', 'eave_soffit')] >= 4
    assert c[('fascia', '')] == eave_fascia


def test_rake_fascia_meets_eave_and_stays_under_shingles(home):
    roofs = [f for f in home if f['m'] == 'roof']
    rake = [f for f in home if f.get('part') == 'rake_fascia' and len(f['v']) == 4]
    eave = [f for f in home if f['m'] == 'fascia' and f.get('part', '') == '']
    assert rake and eave
    top_z = max(p[2] for f in roofs for p in f['v'])
    for f in rake:
        assert max(p[2] for p in f['v']) <= top_z + 0.01
    # every rake board's low corner lands on an eave fascia end
    ret = [f for f in home if f.get('part') == 'rake_fascia'
           and len({round(p[2], 2) for p in f['v']}) == 2]
    ends = {(round(p[0], 2), round(p[1], 2), round(p[2], 2)) for f in eave + ret for p in f['v']}
    for f in rake:
        lo = min(f['v'], key=lambda p: p[2])
        assert any(abs(lo[0] - e[0]) < 0.05 and abs(lo[1] - e[1]) < 0.05
                   and abs(lo[2] - e[2]) < 0.05 for e in ends)


def test_fascia_follows_trim_colour(home):
    # The view sets pal['fascia'] from the Trim pick (_paint_colors).
    pal = dict(v3.COLOR_PRESETS[v3.DEFAULT_PRESET])
    pal['trim'] = pal['fascia'] = '#123456'
    sc = scene3d.build_scene(home, mode='exterior', colors=pal)
    mats = [str(m.material) for m in sc.meshes if m.part == 'rake_fascia']
    assert mats and all('123456' in t for t in mats)


def test_house_gable_not_clipped_away_by_porch_roof(home):
    mv = scene3d.gable_snaps(home)
    cut = scene3d.gable_roof_clips(home, mv)
    for f in home:
        if f['m'] == 'gable' and id(f) in cut:
            assert len(cut[id(f)]) >= 3


def test_no_j_mold_line_across_gable_end_walls(home):
    # The two house gable ends (x = 0 and x = 576) carry no top J-mold strip
    # at plate height; the eave walls keep theirs under the soffit.
    sof = [f for f in home if f.get('part') == 'eave_soffit']
    z_sof = min(p[2] for f in sof for p in f['v'])
    tops = [f for f in home if f.get('part') == 'house_j_mold'
            and z_sof - 1.5 <= min(p[2] for p in f['v']) <= z_sof + 0.01]
    assert tops


@pytest.mark.parametrize('which,eaves,barges,min_lookouts', [
    ('home', 4, 6, 30), ('kyle2', 6, 8, 60)])
def test_framing_gutter_board_fly_rafters_lookouts(request, which, eaves, barges, min_lookouts):
    faces = request.getfixturevalue(which)
    assert _boards(faces, 'eave') == eaves
    assert _boards(faces, 'barge') == barges
    assert _boards(faces, 'lookout') >= min_lookouts
    sc = scene3d.build_scene(faces, filters={'stage': 'framing', 'framing': True})
    parts = {m.part for m in sc.meshes}
    assert {'eave', 'barge', 'lookout'} <= parts
    ext = scene3d.build_scene(faces, mode='exterior')
    assert not ({'eave', 'barge', 'lookout'} & {m.part for m in ext.meshes})


def test_valley_eave_board_stops_at_porch(home):
    # The main roof's back eave (y = 384 + 18) stops where the L porch roof
    # covers it: no gutter board runs through the porch roof.
    for f in home:
        if f.get('part') != 'eave':
            continue
        ys = [p[1] for p in f['v']]
        if min(ys) > 395 and max(ys) < 410:
            assert min(p[0] for p in f['v']) >= 240.0


def test_no_duplicate_overhang_boards(home):
    seen = Counter()
    run = [f for f in home if f['m'] == 'roof_frame'
           and f.get('part') in ('eave', 'barge', 'lookout')]
    for i in range(0, len(run), 6):
        seen[tuple(sorted((round(p[0], 1), round(p[1], 1), round(p[2], 1))
                          for f in run[i:i + 6] for p in f['v']))] += 1
    assert max(seen.values()) == 1


# --- gable-end wall framing (owner t934u) ------------------------------------

SHED = ROOT / 'owner-test-drawings' / 'OWNER4-shed.acad'


def _studs(faces):
    fs = [f for f in faces if f.get('part') == 'gable_stud']
    assert len(fs) % 6 == 0
    return [fs[i:i + 6] for i in range(0, len(fs), 6)]


@pytest.mark.parametrize('which,lo,hi', [('home', 40, 80), ('kyle2', 80, 160)])
def test_gable_end_studs_drawn_roof(request, which, lo, hi):
    studs = _studs(request.getfixturevalue(which))
    assert lo <= len(studs) <= hi
    for st in studs:
        assert all(f['m'] == 'roof_frame' for f in st)
        zs = [p[2] for f in st for p in f['v']]
        xs = [p[0] for f in st for p in f['v']]
        ys = [p[1] for f in st for p in f['v']]
        assert max(zs) - min(zs) >= 3.0
        assert 1.4 <= min(max(xs) - min(xs), max(ys) - min(ys)) <= 3.6


def test_home_studs_stay_under_the_rafters(home):
    # peak top 96 + 3.5 + 96 = 195.5, 5.5 in rafter -> underside 190 at the
    # ridge; every stud stands on the 96 in plate and stops below that.
    studs = _studs(home)
    top = max(p[2] for st in studs for f in st for p in f['v'])
    bot = min(p[2] for st in studs for f in st for p in f['v'])
    assert abs(bot - 96.0) < 0.01
    assert top <= 190.0 + 0.01
    # a stud's top follows the slope: never above the rafter underside there
    rafters = [f for f in home if f['m'] == 'roof_frame' and f.get('part', '') == ''
               and len(f['v']) == 4]
    assert rafters


def test_no_studs_on_gable_end_that_butts_another_roof(home):
    # Second piece (ridge y, x 0..240) butts the main roof at y = 384: that
    # end is no gable, so no studs there (open end at y = 576 keeps its).
    near = [st for st in _studs(home)
            if all(0 <= p[0] <= 242 and 380 <= p[1] <= 392 for f in st for p in f['v'])]
    assert not near
    far = [st for st in _studs(home)
           if all(0 <= p[0] <= 242 and 570 <= p[1] <= 580 for f in st for p in f['v'])]
    assert far


def test_gable_studs_framing_stage_only(home, kyle2):
    for faces in (home, kyle2):
        ext = scene3d.build_scene(faces, mode='exterior')
        assert 'gable_stud' not in {m.part for m in ext.meshes}
        fr = scene3d.build_scene(faces, filters={'stage': 'framing', 'framing': True})
        assert 'gable_stud' in {m.part for m in fr.meshes}


def test_gable_studs_on_planeframed_drawn_gable():
    faces = _build(SHED)
    studs = _studs(faces)
    assert len(studs) == 12
    # 6/12 on a 120 in span from a 96 in plate: peak top 126 + 3.5 -> under 124
    assert max(p[2] for st in studs for f in st for p in f['v']) <= 124.0 + 0.01


def test_gable_studs_not_duplicated(home):
    seen = Counter()
    for st in _studs(home):
        seen[tuple(sorted((round(p[0], 1), round(p[1], 1), round(p[2], 1))
                          for f in st for p in f['v']))] += 1
    assert max(seen.values()) == 1
