"""All-drawings roof checks (owner 5:05 PM CT: materials right for every
drawing, not tuned to one file). Every plan here is generated; none is a
sample file. Covers GC-check-INTEG-28a4434 items 1-5 and Wren's joist-end
bearing check."""
import math
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
import viewer3d
from estimator import MaterialEstimator
from roof_hardware_data import gable_roof_geometry
import test_takeoff_accuracy as T

STICK_B = dict(roof_framing='stick', roof_pitch=4,
               foundation_type='footer_block', ceiling_ht_ft=12.0)
PRESET_A = dict()
PRESET_C = dict(foundation_type='slab', roof_framing='truss',
                truss_type='gable', roofing_type='metal')
PRESETS = {'A': PRESET_A, 'B': STICK_B, 'C': PRESET_C}


# ---- generators -----------------------------------------------------------
def wall(x1, y1, x2, y2, h=108.0, **kw):
    d = {'type': 'wall', 'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
         'wall_type': 'exterior_6', 'height_in': h}
    d.update(kw)
    return d


def box_walls(x, y, w, h, height=108.0, skip=(), **kw):
    sides = {'n': (x, y, x + w, y), 's': (x, y + h, x + w, y + h),
             'w': (x, y, x, y + h), 'e': (x + w, y, x + w, y + h)}
    return [wall(*c, h=height, **kw) for k, c in sides.items() if k not in skip]


def room(x, y, w, h, label='Room'):
    return {'type': 'room', 'x': x, 'y': y, 'w': w, 'h': h, 'label': label}


def roof(x, y, w, h, pitch=4, ridge=None, ridge_at=None, plate=None,
         label='', ov=12.0, **kw):
    d = {'type': 'roof', 'x': x, 'y': y, 'w': w, 'h': h, 'label': label,
         'pitch': pitch, 'overhang_in': ov}
    if ridge:
        d['ridge'] = ridge
    if ridge_at is not None:
        d['ridge_at'] = ridge_at
    if plate is not None:
        d['plate_in'] = plate
    d.update(kw)
    return d


def post(x, y):
    return {'type': 'post', 'x': x, 'y': y}


def plan_gable_house(w_ft=40, d_ft=28, ridge_at=0.5, pitch=6, ox=0.0, oy=0.0):
    """Gable house (ridge along x) with a side wing, two drawn pieces so the
    per-piece path runs."""
    W, D = w_ft * 12.0, d_ft * 12.0
    items = [room(ox, oy, W, D, 'House')] + box_walls(ox, oy, W, D)
    items.append(roof(ox, oy, W, D, pitch=pitch, ridge='x', ridge_at=ridge_at,
                      plate=108.0, label='Main'))
    items.append(roof(ox + W, oy, 96.0, D, pitch=pitch, ridge='x',
                      plate=108.0, label='Side'))
    items += box_walls(ox + W, oy, 96.0, D, skip=('w',))
    items.append(room(ox + W, oy, 96.0, D, 'Side room'))
    return items


def plan_porch_house(w_ft=40, d_ft=28, ridge_at=0.4, strip='none', pitch=6,
                     ox=0.0, oy=0.0):
    """Two short gable wings (12 ft) flank a gable centre block; a porch strip
    (pitch 3, no plate, no ridge) fills the front notch between the wings.
    strip = 'none' | 'wall' | 'posts' says what carries the strip's front edge.
    The strip lies inside the house plan box like kyle2's."""
    W, D = w_ft * 12.0, d_ft * 12.0
    ww, notch = 144.0, 96.0
    items = []
    for x in (ox, ox + W - ww):
        items.append(room(x, oy, ww, D, 'Wing'))
        items += box_walls(x, oy, ww, D)
        items.append(roof(x, oy, ww, D, pitch=pitch, ridge='y', plate=108.0,
                          label='Wing roof'))
    cx, cw = ox + ww, W - 2 * ww
    items.append(room(cx, oy + notch, cw, D - notch, 'Centre'))
    items += box_walls(cx, oy + notch, cw, D - notch, skip=('w', 'e'))
    items.append(roof(cx, oy + notch, cw, D - notch, pitch=pitch, ridge='x',
                      ridge_at=ridge_at, plate=108.0, label='Centre roof'))
    items.append(roof(cx, oy, cw, notch, pitch=3, label='Porch'))
    if strip == 'wall':
        items.append(wall(cx, oy, cx + cw, oy, h=96.0))
    elif strip == 'posts':
        items += [post(cx + 24.0 + i * (cw - 48.0) / 3.0, oy) for i in range(4)]
    return items


def plan_wing_house(wing_w=240.0, wing_l=432.0, wall_under=True, ridge_at=None,
                    ox=40.0, oy=-30.0):
    """Centre block with two wings whose ridge runs along their long side, so
    the ceiling joists run across the wings and parallel to nothing, except
    that the centre ridge runs along x. wall_under=False leaves out the
    walls where wing and centre meet (the kyle2 case)."""
    items = []
    cx, cw = ox + wing_w, 360.0
    for x, skip in ((ox, ('e',)), (cx + cw, ('w',))):
        items.append(room(x, oy, wing_w, wing_l, 'Wing'))
        items += box_walls(x, oy, wing_w, wing_l, skip=() if wall_under else skip)
        items.append(roof(x, oy, wing_w, wing_l, pitch=4, ridge='x',
                          plate=108.0, label='Wing roof'))
    items.append(room(cx, oy, cw, wing_l, 'Centre'))
    items += box_walls(cx, oy, cw, wing_l, skip=('w', 'e'))
    items.append(roof(cx, oy, cw, wing_l, pitch=6, ridge='y',
                      ridge_at=ridge_at, plate=108.0, label='Centre roof'))
    return items


def plan_shed(w_ft, l_ft, lean=True):
    W, L = w_ft * 12.0, l_ft * 12.0
    items = [room(0, 0, W, L, 'Shed')] + box_walls(0, 0, W, L, height=96.0)
    items.append(roof(0, 0, W, L, pitch=4, ridge='x', plate=96.0, label='Shed roof'))
    if lean:
        items += box_walls(W, 0, 72.0, L, height=96.0, skip=('w',))
        items.append(room(W, 0, 72.0, L, 'Lean-to'))
        items.append(roof(W, 0, 72.0, L, pitch=4, ridge='x', plate=96.0,
                          label='Lean roof'))
    return items


ALL_PLANS = {
    'gable-centre': lambda: plan_gable_house(40, 28, 0.5),
    'gable-ridge-35': lambda: plan_gable_house(44, 30, 0.35),
    'gable-ridge-62': lambda: plan_gable_house(36, 26, 0.62),
    'gable-offset-origin': lambda: plan_gable_house(40, 28, 0.4, ox=300.0, oy=-500.0),
    'wide-gable': lambda: plan_gable_house(60, 34, 0.45, pitch=8),
    'strip-none': lambda: plan_porch_house(strip='none'),
    'strip-wall': lambda: plan_porch_house(strip='wall'),
    'strip-posts': lambda: plan_porch_house(strip='posts'),
    'strip-offset': lambda: plan_porch_house(48, 30, 0.62, 'wall', ox=-200.0, oy=150.0),
    'wings': lambda: plan_wing_house(),
    'wings-no-wall': lambda: plan_wing_house(wall_under=False),
    'wings-offcentre': lambda: plan_wing_house(ridge_at=0.4, ox=-120.0),
    'shed-8x12': lambda: plan_shed(8, 12),
    'shed-10x14': lambda: plan_shed(10, 14),
    'shed-12x16': lambda: plan_shed(12, 16),
    'shed-14x20': lambda: plan_shed(14, 20),
}


def run(items, **kw):
    s = T._settings(T._sections(False), **kw)
    return MaterialEstimator().run([dict(i) for i in items], s), s


def lines_of(rep, cat, needle):
    return [l for l in rep.lines if l.category == cat and needle in l.description]


def qty(rep, needle, cat=None):
    return sum(l.qty for l in rep.lines
               if needle in l.description and (cat is None or l.category == cat))


def model3d(items, **kw):
    s = T._settings(T._sections(False), **kw)
    viewer3d.build_model(
        [dict(i) for i in items], est_settings=s, floor_system=s.floor_system,
        roof_framing=s.roof_framing, include_roof=True,
        roof_style='hip' if kw.get('roof_framing') == 'stick' else 'gable',
        foundation='footer_block')
    return viewer3d.last_framing_counts(), s


# ---- item 1: room box from the real walls ---------------------------------
@pytest.mark.parametrize('ox,oy', [(0, 0), (-70, -76), (300, -500), (1234, 987)])
def test_room_box_is_the_walls_wherever_they_are(ox, oy):
    walls = box_walls(ox, oy, 600.0, 336.0)
    rooms = MaterialEstimator()._rooms_from_walls(walls)
    assert len(rooms) == 1
    r = rooms[0]
    assert (round(r['x']), round(r['y']), round(r['w']), round(r['h'])) == \
        (round(ox), round(oy), 600, 336)


@pytest.mark.parametrize('name', ['gable-centre', 'gable-offset-origin',
                                  'wings', 'wings-offcentre'])
def test_joist_box_sits_inside_the_drawn_walls(name):
    items = ALL_PLANS[name]()
    s = T._settings(T._sections(False), **STICK_B)
    lines = MaterialEstimator().piece_ceiling_joist_lines(items, s)
    assert lines
    xs = [w[k] for w in items if w['type'] == 'wall' for k in ('x1', 'x2')]
    ys = [w[k] for w in items if w['type'] == 'wall' for k in ('y1', 'y2')]
    for ln in lines:
        x0, y0, x1, y1 = ln['box']
        assert min(xs) - 1 <= x0 < x1 <= max(xs) + 1, (name, ln['box'])
        assert min(ys) - 1 <= y0 < y1 <= max(ys) + 1, (name, ln['box'])


@pytest.mark.parametrize('name', [n for n in ALL_PLANS if not n.startswith('wings-no')])
def test_every_joist_end_bears_when_walls_are_drawn(name):
    """Wren 5:29 PM: every ceiling joist end sits on a plate or beam, or the
    takeoff warns. Checked on the lines the 3D view draws."""
    items = ALL_PLANS[name]()
    est = MaterialEstimator()
    s = T._settings(T._sections(False), **STICK_B)
    lines = est.piece_ceiling_joist_lines(items, s) or []
    chk = est.joist_end_support(lines, items, None, s)
    rep, _ = run(items, **STICK_B)
    warned = any('no drawn wall or beam under it' in w for w in rep.warnings)
    assert warned == bool(chk['bad_lines']), (name, chk, rep.warnings)


def test_missing_wall_is_flagged_not_hidden():
    items = ALL_PLANS['wings-no-wall']()
    est = MaterialEstimator()
    s = T._settings(T._sections(False), **STICK_B)
    chk = est.joist_end_support(est.piece_ceiling_joist_lines(items, s), items, None, s)
    assert chk['checked'] and chk['bad_lines'] > 0
    rep, _ = run(items, **STICK_B)
    assert any('no drawn wall or beam under it' in w for w in rep.warnings)
    # drawing the wall removes the warning and the flagged ends
    items2 = ALL_PLANS['wings']()
    chk2 = est.joist_end_support(est.piece_ceiling_joist_lines(items2, s), items2, None, s)
    assert chk2['bad_lines'] == 0


# ---- item 2: one geometry for A, B, C and 3D -------------------------------
def _first_truss_text(rep):
    for l in rep.lines:
        d = l.description.lower()
        if l.category == 'Roof Framing' and ('gable roof truss' in d or 'hip roof truss' in d):
            return l.notes or ''
    return ''


def _tc_in(txt):
    m = re.search(r"TC (\d+)'(\d+)\"(?: / (\d+)'(\d+)\")?", txt)
    ft = lambda a, b: float(a) * 12.0 + float(b)
    return (ft(m.group(1), m.group(2)),
            ft(m.group(3), m.group(4)) if m.group(3) else None)


@pytest.mark.parametrize('ridge_at', [0.3, 0.35, 0.5, 0.62, 0.7])
@pytest.mark.parametrize('pitch', [4.0, 6.0, 9.0])
def test_gable_geometry_is_one_peak(ridge_at, pitch):
    g = gable_roof_geometry(28.0, ridge_at=ridge_at, pitch=pitch, ov1_ft=1.0, ov2_ft=1.0)
    assert g['run1'] + g['run2'] == pytest.approx(28.0, abs=1e-6)
    # owner ruling Dec 6 2026, 9:17 PM CT: both slopes hold the drawn pitch,
    # the peak is the longest run x pitch, and each face's eave is its own
    # run below the peak (the short side's eave sits higher)
    assert g['pitch1'] == pytest.approx(pitch) and g['pitch2'] == pytest.approx(pitch)
    assert g['rise'] * 12.0 == pytest.approx(max(g['run1'], g['run2']) * pitch, abs=1e-6)
    assert g['eave_rise1'] * 12.0 == pytest.approx(g['rise'] * 12.0 - g['run1'] * pitch, abs=1e-6)
    assert g['eave_rise2'] * 12.0 == pytest.approx(g['rise'] * 12.0 - g['run2'] * pitch, abs=1e-6)
    assert min(g['eave_rise1'], g['eave_rise2']) == pytest.approx(0.0, abs=1e-9)


def test_four_over_twelve_both_sides_means_unequal_eaves():
    # a centred ridge has equal eaves; an offset ridge at the same pitch on
    # both sides has unequal eave heights (the owner's ruling).
    g = gable_roof_geometry(28.0, ridge_at=0.5, pitch=4.0)
    assert g['pitch1'] == pytest.approx(4.0) and g['pitch2'] == pytest.approx(4.0)
    assert g['eave_rise1'] == pytest.approx(0.0) and g['eave_rise2'] == pytest.approx(0.0)
    g = gable_roof_geometry(28.0, ridge_at=0.35, pitch=4.0)
    assert g['pitch1'] == pytest.approx(4.0) and g['pitch2'] == pytest.approx(4.0)
    # (18.2 - 9.8) ft x 4/12 = 2.8 ft = 33.6 in. higher on the short side
    assert g['eave_rise1'] * 12.0 == pytest.approx(33.6)
    assert g['eave_rise2'] == pytest.approx(0.0)


@pytest.mark.parametrize('name', ['gable-ridge-35', 'gable-ridge-62', 'wide-gable',
                                  'gable-offset-origin', 'gable-centre'])
def test_A_B_C_and_3D_share_one_ridge_geometry(name):
    items = ALL_PLANS[name]()
    est = MaterialEstimator()
    s = T._settings(T._sections(False), **STICK_B)
    lay = est.piece_roof_frame_layout(items, s)
    main = [p for p in lay if p['label'] == 'Main'][0]
    rise_3d = float(main['rise_in'])
    assert rise_3d > 0
    # takeoff presets A and C: overall height - heel is the 3D rise
    for preset in ('A', 'C'):
        rep, _ = run(items, **PRESETS[preset])
        txt = _first_truss_text(rep)
        m = re.search(r"(\d+)'(\d+)\" overall ht . ([0-9.]+)\" heel", txt)
        assert m, (name, preset, txt[:160])
        rise_tr = float(m.group(1)) * 12 + float(m.group(2)) - float(m.group(3))
        assert rise_tr == pytest.approx(rise_3d, abs=1.5), (name, preset)
        tc1, tc2 = _tc_in(txt)
        # stick rafters are cut from the same two slopes: stock is never shorter
        repB, _ = run(items, **STICK_B)
        stock = sorted({int(re.search(r"\u00d7 (\d+)'", l.description).group(1)) * 12
                        for l in repB.lines if l.category == 'Roof Framing'
                        and ' rafter \u00d7' in l.description and 'barge' not in l.description
                        and 'drawn roof piece "Main"' in (l.notes or '')})
        assert len(stock) in (1, 2), (name, stock)
        want = sorted([tc1] + ([tc2] if tc2 else []))
        for st, tc in zip(stock, want):
            assert st >= tc - 1.0, (name, stock, want)


@pytest.mark.parametrize('name', ['gable-ridge-35', 'gable-ridge-62', 'wide-gable',
                                  'strip-wall', 'gable-offset-origin', 'wings-offcentre'])
def test_3d_framing_counts_match_the_takeoff(name):
    items = ALL_PLANS[name]()
    d3, s = model3d(items, **STICK_B)
    rep, _ = run(items, **STICK_B)
    n = 0
    for l in rep.lines:
        if l.category == 'Roof Framing' and ' rafter \u00d7' in l.description \
                and not any(k in l.description for k in ('barge', 'hip ', 'jack ')):
            for m in re.finditer(r'(\d+) (?:rafters|commons)', l.notes or ''):
                n += int(m.group(1))
    assert d3.get('rafter') == n, (name, d3, n)
    lines = MaterialEstimator().piece_ceiling_joist_lines(items, s)
    boards = sum(len(l['offsets']) * (1 if l.get('single') else 2) for l in lines)
    assert d3.get('ceiling_joist') == boards, (name, d3, boards)


@pytest.mark.parametrize('name', ['gable-ridge-35', 'gable-ridge-62', 'wide-gable',
                                  'strip-wall', 'gable-offset-origin'])
def test_roof_area_agrees_across_B_and_C(name):
    items = ALL_PLANS[name]()
    areas = {}
    for p in ('B', 'C'):
        rep, _ = run(items, **PRESETS[p])
        m = [l for l in rep.lines if l.category == 'Roofing Materials'
             and 'sqft roof area' in (l.notes or '')]
        assert m, (name, p)
        areas[p] = int(re.search(r'(\d+) sqft roof area', m[0].notes).group(1))
    assert abs(areas['B'] - areas['C']) <= 1, (name, areas)


# ---- item 3: bearing rule, trusses/clips, metal ---------------------------
def _clip_count(rep):
    return sum(l.qty for l in rep.lines if 'H2.5A' in l.description)


@pytest.mark.parametrize('preset', ['A', 'B', 'C'])
def test_strip_bearing_rule_is_the_same_in_every_preset(preset):
    none, _ = run(ALL_PLANS['strip-none'](), **PRESETS[preset])
    wall_, _ = run(ALL_PLANS['strip-wall'](), **PRESETS[preset])
    posts, _ = run(ALL_PLANS['strip-posts'](), **PRESETS[preset])
    has = lambda rep: [w for w in rep.warnings if '"Porch"' in w and 'no drawn bearing' in w]
    assert has(none), (preset, none.warnings)
    assert not has(wall_), (preset, [w for w in wall_.warnings if 'Porch' in w])
    assert not has(posts), (preset, [w for w in posts.warnings if 'Porch' in w])
    # no clips are counted at the unsupported bearing
    assert _clip_count(none) < _clip_count(wall_) == _clip_count(posts)


@pytest.mark.parametrize('name', ['gable-ridge-35', 'wide-gable', 'strip-wall',
                                  'gable-centre', 'wings', 'gable-offset-origin'])
def test_metal_panels_follow_the_piece_areas(name):
    rep, _ = run(ALL_PLANS[name](), **PRESET_C)
    sheets = [l for l in rep.lines if l.category == 'Roofing Materials'
              and l.description.startswith('Metal roofing (')]
    assert sheets, name
    covered = 0.0
    for l in sheets:
        cut = float(re.search(r'@ (\d+)"', l.description).group(1))
        covered += l.qty * 3.0 * cut / 12.0          # 3 ft panels
    area = float(re.search(r'(\d+) sqft roof area',
                           [x for x in rep.lines if x.category == 'Roofing Materials'
                            and 'sqft roof area' in (x.notes or '')][0].notes).group(1))
    # at least the roof, never wildly more (10% waste + the cut allowance
    # + whole panels per face)
    assert area <= covered <= area * 1.4, (name, area, covered)


# ---- item 4: wing joist note ---------------------------------------------
@pytest.mark.parametrize('name', ['wings', 'wings-offcentre', 'wings-no-wall'])
def test_parallel_joists_are_not_called_rafter_ties(name):
    rep, _ = run(ALL_PLANS[name](), **STICK_B)
    notes = ' '.join((l.notes or '') for l in rep.lines if 'ceiling joist' in l.description.lower())
    assert 'They are the rafter ties' not in notes or 'parallel' in notes.lower()
    joined = ' '.join(rep.warnings)
    assert 'not rafter ties' in joined
    assert 'R802.3' in joined and 'R802.5.2.2' in joined
    assert 'LVL supplier or licensed PE' in joined


# ---- item 5: lap logic and note/warning match -----------------------------
@pytest.mark.parametrize('name,w,l', [('shed-8x12', 8, 12), ('shed-10x14', 10, 14),
                                      ('shed-12x16', 12, 16)])
def test_short_shed_joists_are_one_board_no_lap_warning(name, w, l):
    rep, _ = run(ALL_PLANS[name](), **STICK_B)
    cj = lines_of(rep, 'Roof Framing', 'ceiling joist')
    assert cj, name
    text = ' '.join((x.notes or '') for x in cj)
    assert 'lapped' not in text.lower(), (name, text[:200])
    assert not [x for x in rep.warnings if 'lap' in x.lower() and 'ceiling' in x.lower()], rep.warnings


@pytest.mark.parametrize('name', list(ALL_PLANS))
def test_note_and_warning_always_match(name):
    for p in ('A', 'B', 'C'):
        rep, _ = run(ALL_PLANS[name](), **PRESETS[p])
        notes = ' '.join((l.notes or '') for l in rep.lines if 'ceiling joist' in l.description.lower())
        lapped_note = 'lapped over' in notes
        lap_warn = any('Ceiling joists need a center bearing' in w or 'lap needs bearing' in w
                       for w in rep.warnings)
        assert lapped_note == lap_warn, (name, p, notes[:240], rep.warnings)

# ---- the two sample files from the GC check (guarded, not the only proof) ---
HERE = os.path.dirname(os.path.abspath(__file__))


def _sample(name):
    import json
    p = os.path.join(HERE, name)
    if not os.path.exists(p):
        pytest.skip(name + ' not here')
    with open(p, encoding='utf-8') as f:
        return [dict(i) for i in json.load(f)['items']]


def test_kyles_joist_box_from_real_walls():
    items = _sample('kyles monstrosity.acad')
    rep, s = run(items, **STICK_B)
    cj = [l for l in rep.lines if l.category == 'Roof Framing' and 'ceiling joist' in l.description]
    assert sum(l.qty for l in cj) == 176
    assert '88 ceiling joists' in cj[0].notes and '50.0 ft' in cj[0].notes
    est = MaterialEstimator()
    chk = est.joist_end_support(est.piece_ceiling_joist_lines(items, s), items, None, s)
    assert chk['lines'] == 88 and chk['bad_lines'] == 0
    assert not [w for w in rep.warnings if 'no drawn wall or beam under it' in w]


def test_kyle2_unsupported_joist_ends_are_warned():
    items = _sample('kyle2.acad')
    rep, s = run(items, **STICK_B)
    est = MaterialEstimator()
    lines = est.piece_ceiling_joist_lines(items, s)
    chk = est.joist_end_support(lines, items, None, s)
    assert chk['bad_lines'] > 0                    # no wall under the wing east ends
    assert len([w for w in rep.warnings if 'no drawn wall or beam under it' in w]) >= 1
    # 3D draws the same boards the takeoff counts
    d3, _ = model3d(items, **STICK_B)
    assert d3.get('ceiling_joist') == sum(
        len(l['offsets']) * (1 if l.get('single') else 2) for l in lines)
