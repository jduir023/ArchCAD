"""Deck feature: Kind save/load, old files, member picks, guards, stairs, 3D."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest

import takeoff_rules as dd


@pytest.fixture(scope='module')
def app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


HOUSE = {'type': 'room', 'id': 'h', 'x': 0, 'y': 0, 'w': 360, 'h': 240, 'label': 'Living'}


def deck(**kw):
    d = {'type': 'room', 'id': 'd', 'x': 0, 'y': 240, 'w': 192, 'h': 144,
         'label': '', 'kind': 'Deck', 'deck_height_in': 40}
    d.update(kw)
    return d


def test_kind_round_trip(app):
    from items import RoomItem
    for k in ('Room', 'Deck', 'Porch', 'Patio'):
        r = RoomItem(120, 100)
        r.item_id = 'r1'
        r.kind = k
        r.decking = 'composite'
        r.attachment = 'freestanding'
        d = r.to_dict()
        assert d['kind'] == k
        back = RoomItem.from_dict(d)
        assert back.kind == k
        assert back.decking == 'composite'
        assert back.attachment == 'freestanding'
        assert back.to_dict() == d


def test_old_file_unchanged(app):
    from items import RoomItem
    old = {'type': 'room', 'id': 'a', 'x': 0, 'y': 0, 'w': 120, 'h': 96, 'label': 'Deck'}
    r = RoomItem.from_dict(dict(old))
    assert r.kind is None
    assert r.to_dict() == old
    assert dd.effective_kind(old) == 'Deck'          # name fallback still works
    assert dd.effective_kind(dict(old, label='Bedroom')) == 'Room'
    # Kind wins over the name
    assert dd.effective_kind(dict(old, kind='Room')) == 'Room'
    assert dd.effective_kind({'label': '', 'kind': 'Deck'}) == 'Deck'


def test_joist_picks():
    assert dd.pick_joist(11 + 10 / 12, 16)[0] == '2x8'
    assert dd.pick_joist(12.0, 16)[0] == '2x10'
    assert dd.pick_joist(14.0, 16)[0] == '2x10'
    assert dd.pick_joist(14.5, 16)[0] == '2x12'
    assert dd.pick_joist(16.5, 16)[0] == '2x12'
    assert dd.pick_joist(17.0, 16)[0] is None
    g = dd.design_deck(deck(h=144), [HOUSE])
    assert g['joist_size'] == '2x10'
    g = dd.design_deck(deck(h=200), [HOUSE])          # 16'-8" past table: beam added
    assert len(g['beams']) == 2 and g['joist_size'] in ('2x6', '2x8', '2x10', '2x12')


def test_beam_and_post_picks():
    b = dd.pick_beam(12.0, 16.0)
    assert (b['plies'], b['member']) == (2, '2x10')
    assert b['bays'] >= 2
    assert b['post_spacing_ft'] <= b['table_max_ft'] + 1e-9
    assert dd.pick_post(3.0, 2)[0] == '6x6'            # default
    assert dd.pick_post(3.0, 2, '4x4')[0] == '4x4'     # R507.4 allows 4x4 to 8 ft
    assert dd.pick_post(9.0, 2, '4x4')[0] == '6x6'
    assert dd.pick_post(3.0, 3, '4x4')[0] == '6x6'     # 3-ply: 6x6
    assert dd.pick_post(15.0, 2)[1] is True            # past table: PE


def test_attachment_rules():
    g = dd.design_deck(deck(), [HOUSE])
    assert g['attachment'] == 'attached' and g['ledger']['edge'] == 'y0'
    assert g['joist_axis'] == 'y'
    assert g['ledger']['size'] in ('2x8', '2x10', '2x12')
    assert g['ledger']['hold_downs'] == 2 and g['ledger']['hold_down_lb'] == 1500
    away = dd.design_deck(deck(y=600), [HOUSE])
    assert away['attachment'] == 'freestanding' and away['ledger'] is None
    assert len(away['beams']) == 2
    class S:
        foundation_type = 'slab'
        siding_type = 'vinyl'
        ground_snow_psf = 0
    assert dd.design_deck(deck(), [HOUSE], S())['attachment'] == 'freestanding'
    class V:
        foundation_type = 'crawl'
        siding_type = 'masonry'
        ground_snow_psf = 0
    assert dd.design_deck(deck(), [HOUSE], V())['attachment'] == 'freestanding'


def test_guard_threshold():
    assert not dd.guard_required(30.0)
    assert dd.guard_required(30.5)
    assert not dd.design_deck(deck(deck_height_in=24), [HOUSE])['guard']
    assert dd.design_deck(deck(deck_height_in=36), [HOUSE])['guard']


def test_stair_count():
    assert dd.stair_design(40)['risers'] == 6          # ceil(40 / 7.75)
    assert dd.stair_design(31)['risers'] == 4
    assert dd.stair_design(31)['handrail']
    assert not dd.stair_design(20)['handrail']
    assert dd.stair_design(96)['risers'] == 13


def test_decking_spacing_limits():
    assert dd.design_deck(deck(joist_spacing=24), [HOUSE])['spacing'] == 16
    assert dd.design_deck(deck(joist_spacing=24, decking='2x'), [HOUSE])['spacing'] == 24
    assert dd.design_deck(deck(decking_dir='diagonal'), [HOUSE])['spacing'] == 12


def test_pe_flags():
    class S:
        foundation_type = 'crawl'
        siding_type = 'vinyl'
        ground_snow_psf = 50
    g = dd.design_deck(deck(), [HOUSE], S())
    assert any('snow' in f for f in g['flags'])
    tub = {'type': 'fixture', 'kind': 'rec_hottub', 'x': 20, 'y': 260, 'w': 84, 'h': 84}
    g = dd.design_deck(deck(), [HOUSE], None, [tub])
    assert any('Hot tub' in f for f in g['flags'])


def _groups(items):
    import viewer3d
    prepared, _n = viewer3d._prepare([dict(d) for d in items], 1)
    return viewer3d._plan_groups(prepared)


def test_unnamed_deck_kind_is_a_deck_not_an_addition():
    gs = _groups([HOUSE, deck()])
    kinds = sorted(g['kind'] for g in gs)
    assert kinds == ['building', 'deck']
    b = next(g for g in gs if g['kind'] == 'building')
    assert all(d.get('id') != 'd' for d in b['items'])


def test_patio_is_its_own_group():
    gs = _groups([HOUSE, deck(kind='Patio')])
    assert 'patio' in [g['kind'] for g in gs]


def test_kind_deck_builds_framing(app):
    import viewer3d
    faces = viewer3d.build_model([HOUSE, deck()])
    mats = [f.get('m') for f in faces]
    assert 'deck' in mats and 'deck_frame' in mats
    # unnamed room with no kind stays a building (old behavior)
    gs = _groups([HOUSE, deck(kind=None)])
    assert 'deck' not in [g['kind'] for g in gs]


def test_estimator_and_code_check_kind_deck(app):
    from estimator import MaterialEstimator, EstimatorSettings
    rep = MaterialEstimator().run([HOUSE, deck()], EstimatorSettings())
    descs = ' | '.join(l.description + ' ' + (l.notes or '') for l in rep.lines)
    assert 'deck joists' in descs and 'preliminary, not engineered' in descs
    from estimator import CodeChecker
    cr = CodeChecker().run([HOUSE, deck()], EstimatorSettings())
    assert any(i.element == 'Deck guard (Kind)' for i in cr.issues)


def test_one_deck_label_rule_everywhere():
    from estimator import MaterialEstimator as ME
    for lab, want in (('Back Deck', True), ('Sundeck', True), ('DECK 2', True),
                      ('back-deck', True), ('Decking', True), ('Bedroom', False),
                      ('Docks', False), ('', False), (None, False)):
        assert dd.label_is_deck(lab) is want, lab
        d = {'type': 'room', 'label': lab or ''}
        assert (dd.effective_kind(d) == 'Deck') is want, lab
        assert (ME._room_kind(d, True) == 'open') is want, lab
    # A saved Kind still wins over the name.
    assert dd.effective_kind({'label': 'Sundeck', 'kind': 'Room'}) == 'Room'


def test_diagonal_decking_is_drawn_at_45_degrees(app):
    import math
    import viewer3d

    def boards(**kw):
        faces = viewer3d.build_model([HOUSE, deck(**kw)])
        dk = [f for f in faces if f['m'] == 'deck']
        ztop = max(p[2] for f in dk for p in f['v'])
        return [f for f in dk if all(abs(p[2] - ztop) < 0.01 for p in f['v'])]

    def angles(tops):
        out = set()
        for f in tops:
            v = f['v']
            for i in range(len(v)):
                a, b = v[i], v[(i + 1) % len(v)]
                L = math.hypot(b[0] - a[0], b[1] - a[1])
                if L > 20:
                    out.add(round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180))
        return out

    straight = angles(boards())
    diag = boards(decking_dir='diagonal')
    assert straight <= {0, 90}
    assert 45 in angles(diag)
    # every board stays inside the deck rectangle
    xs = [p[0] for f in diag for p in f['v']]
    ys = [p[1] for f in diag for p in f['v']]
    assert min(xs) >= -0.01 and max(xs) <= 192.01 and min(ys) >= 239.99 and max(ys) <= 384.01


def test_stairs_go_on_the_free_side_away_from_the_house():
    import viewer3d
    # attached on the south wall: ledger y0 (house side), stairs on the far side
    d = deck()
    g = dd.design_deck(d, [HOUSE])
    assert (g.get('ledger') or {}).get('edge') == 'y0'
    assert viewer3d._deck_stair_side(g, [HOUSE]) == 'y1'
    # freestanding deck 10 in off the west wall: never the side facing the house
    d = deck(x=-202, y=40, w=192, h=144, attachment='freestanding')
    g = dd.design_deck(d, [HOUSE])
    assert not (g.get('ledger') or {}).get('edge')
    assert viewer3d._deck_stair_side(g, [HOUSE]) == 'x0'
    # deck in an L corner: ledger on one wall, the other house wall on the opposite
    # side is not free either
    wing = {'type': 'room', 'id': 'w', 'x': 0, 'y': 384, 'w': 360, 'h': 120, 'label': 'Wing'}
    d = deck(x=0, y=240, w=192, h=144, attachment='attached')
    g = dd.design_deck(d, [HOUSE, wing])
    side = viewer3d._deck_stair_side(g, [HOUSE, wing])
    assert side not in ('y0', 'y1')
    assert side == 'x0'                 # the open end, away from the house
    # no house given: old rule (opposite the ledger)
    assert viewer3d._deck_stair_side(dd.design_deck(deck(), [HOUSE])) == 'y1'


def test_porch_roof_follows_house_roof_style_and_pitch(app):
    import viewer3d
    porch = deck(kind='Porch', deck_height_in=18)
    roof = {'type': 'roof', 'id': 'pr', 'x': 0, 'y': 240, 'w': 192, 'h': 144, 'pitch': 6}

    def porch_roof(style, pitch):
        faces = viewer3d.build_model([HOUSE, porch, roof], include_roof=True,
                                     roof_style=style, roof_pitch=pitch)
        return [f for f in faces if f['m'] == 'roof'
                and min(p[1] for p in f['v']) >= 140 and len(f['v']) >= 3]   # the porch ridge now runs out from the house and ties into it (starts at y~144)

    for style in ('gable', 'hip'):
        for pitch in (4.0, 8.0):
            pr = porch_roof(style, pitch)
            assert pr, (style, pitch)
            zs = [p[2] for f in pr for p in f['v']]
            assert max(zs) - min(zs) > 12.0          # pitched, not a flat slab
            # slope of a roof plane = house pitch
            slopes = set()
            for f in pr:
                v = f['v']
                nx = ny = nz = 0.0
                for i in range(len(v)):
                    a, b = v[i], v[(i + 1) % len(v)]
                    nx += (a[1] - b[1]) * (a[2] + b[2])
                    ny += (a[2] - b[2]) * (a[0] + b[0])
                    nz += (a[0] - b[0]) * (a[1] + b[1])
                if abs(nz) > 1e-6:
                    slopes.add(round(12.0 * (nx * nx + ny * ny) ** 0.5 / abs(nz), 2))
            assert pitch in slopes, (style, pitch, slopes)
    assert len(porch_roof('hip', 6.0)) != len(porch_roof('gable', 6.0))


def test_diagonal_board_texture_follows_the_board():
    import math
    import scene3d
    s = math.sqrt(0.5)
    board = [(0, 0, 40), (100, 100, 40), (104, 96, 40), (4, -4, 40)]   # 45 deg board
    along, up = scene3d._deck_axes(board, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
    assert abs(up[0] - s) < 1e-6 and abs(up[1] - s) < 1e-6        # planks run along v
    assert abs(along[0] * up[0] + along[1] * up[1]) < 1e-9
    # straight boards keep the old quarter-turn rule
    assert scene3d._deck_axes([(0, 0, 0), (100, 0, 0), (100, 5, 0), (0, 5, 0)],
                              (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)) == ((0.0, -1.0, 0.0), (1.0, 0.0, 0.0))


def _stair_faces(height_in):
    import viewer3d
    d = deck(deck_height_in=height_in)
    fs = viewer3d.build_model([HOUSE, d], include_roof=False, rich=True)
    return fs, dd.design_deck(d, [HOUSE])


def _in_flight(f, y_lo, y_hi):
    ys = [p[1] for p in f['v']]
    return min(ys) >= y_lo - 0.01 and max(ys) <= y_hi + 0.01


def test_3d_stairs_have_handrails_guards_and_a_landing_like_the_takeoff():
    # 60 in deck: 8 risers (handrail at 4+, guard over 30 in), stairs on y1
    fs, lay = _stair_faces(60)
    st = lay['stairs']
    assert st['risers'] == 8 and st['handrail'] and lay['guard']
    y_deck = 384.0
    run = st['run_in']
    flight = [f for f in fs if f.get('m') == 'rail' and _in_flight(f, y_deck - 0.1, y_deck + run + 3)]
    assert flight, 'no rail faces along the stair flight'
    # a sloped handrail on both sides: faces whose z changes along the run
    sloped = [f for f in flight
              if max(p[2] for p in f['v']) - min(p[2] for p in f['v']) > 20
              and max(p[1] for p in f['v']) - min(p[1] for p in f['v']) > 30]
    xs = {round((min(p[0] for p in f['v']) + max(p[0] for p in f['v'])) / 2) for f in sloped}
    assert any(x < 96 for x in xs) and any(x > 96 for x in xs)
    # handrail height 34-38 in over the nosings at the top of the flight
    top = max(p[2] for f in fs if f.get('m') == 'deck' and _in_flight(f, 240, 384) for p in f['v'])
    zmax = max(p[2] for f in flight for p in f['v'])
    assert top + 34 <= zmax <= top + 42
    # landing pad lined up with the bottom step: (width+12) x 36 in, starts at the run end
    pad = [f for f in fs if f.get('m') == 'foundation'
           and min(p[1] for p in f['v']) >= y_deck + run - 0.01
           and max(p[1] for p in f['v']) <= y_deck + run + st['landing_in'] + 0.01
           and f['v'] and abs(max(p[2] for p in f['v']) - min(p[2] for p in f['v'])) > 3.9]
    assert pad
    xs = [p[0] for f in pad for p in f['v']]
    assert abs((max(xs) - min(xs)) - (st['width_in'] + 12.0)) < 0.01
    assert abs((max(xs) + min(xs)) / 2 - 96.0) < 0.01


def test_3d_stairs_without_4_risers_have_no_handrail_and_a_low_deck_no_guards():
    fs, lay = _stair_faces(20)            # 3 risers, under 30 in
    assert lay['stairs']['risers'] < 4 and not lay['stairs']['handrail'] and not lay['guard']
    run = lay['stairs']['run_in']
    flight = [f for f in fs if f.get('m') == 'rail' and _in_flight(f, 383.9, 384 + run + 3)]
    assert not flight
