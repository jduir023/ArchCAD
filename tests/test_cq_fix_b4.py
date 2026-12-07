"""CQ-21 Batch 4: the 3D framing matches the takeoff (one source per quantity).

The 3D model reads the estimator's settings and asks framing_layout, which
calls the estimator's own rule functions, for its members. These tests build
both from the same items and settings and compare member counts (waste 0)."""
import os
import sys
from dataclasses import replace

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import viewer3d
from viewer3d import framing_layout as fl
from estimator import EstimatorSettings, MaterialEstimator


def _room(x, y, w, h, label='Living', **kw):
    return dict(type='room', label=label, x=float(x), y=float(y), w=float(w), h=float(h), **kw)


def _settings(**kw):
    base = dict(building_type='building', waste_pct=0)
    base.update(kw)
    return EstimatorSettings(**base)


def _kind(cat, desc):
    d, c = desc.lower(), cat.lower()
    if any(k in d for k in ('hanger', 'nail', 'screw', 'foam', 'base', 'cap')):
        return None
    if d.startswith('cover:') or ': cover:' in d:
        return 'cover_post' if ' post ' in d + ' ' else None
    if 'deck joist' in d:
        return 'deck_joist'
    if 'deck' in c and ' post ×' in d and 'guard' not in d:
        return 'deck_post'
    if 'rim' in d or 'band' in d:
        return None
    if 'substructure' in c and ('joist' in d or 'floor truss' in d) and 'ceiling' not in d:
        return 'floor_joist'
    if 'substructure' in c and 'blocking' in d:
        return 'block'
    if 'substructure' in c and ' post ×' in d:
        return 'sub_post'
    if 'roof' in c and 'rafter ×' in d and not any(
            k in d for k in ('fly', 'hip', 'jack', 'valley', 'barge')):
        return 'rafter'
    return None


def _takeoff(items, s):
    r = MaterialEstimator().run([dict(i) for i in items], s)
    out = {}
    for l in r.lines:
        k = _kind(l.category, l.description)
        if k:
            n = int(round(float(l.qty)))
            if k == 'block':
                # B3 lists stock boards; the note says how many blocks were nested.
                import re as _re
                m = _re.search(r'(\d+) blocks nested', l.notes or '')
                if m:
                    n = int(m.group(1))
            out[k] = out.get(k, 0) + n
    return out


def _build(items, s, **kw):
    kw.setdefault('include_roof', False)
    kw.setdefault('foundation', fl.foundation_kind(s))
    faces = viewer3d.build_model(items, est_settings=s, floor_system=s.floor_system,
                                 roof_framing=s.roof_framing, **kw)
    return faces, viewer3d.last_framing_counts()


# ── CQ-03 / CQ-06: ground level and foundation from the takeoff settings ──────
def test_grade_follows_crawl_and_post_height():
    # B4b row 9 (GC): crawl grade is B3's grade-to-top-of-floor
    # (crawl + floor depth), not the crawl height alone.
    from code_checks_irc import first_floor_above_grade_in
    s30 = _settings(foundation_type='footer_block')
    s42 = _settings(foundation_type='footer_block', crawl_space_ht_in=42.0)
    z30, z42 = -first_floor_above_grade_in(s30), -first_floor_above_grade_in(s42)
    assert z42 - z30 == -12.0 and z30 < -30.0
    items = [_room(0, 0, 240, 360)]
    for kind, s, z in (('crawl', s30, z30),
                       ('crawl', s42, z42),
                       ('piers', _settings(), -36.0),
                       ('piers', _settings(post_height_ft=5.0), -60.0)):
        faces, _ = _build(items, s, foundation=kind)
        ground = {round(p[2], 3) for f in faces if f.get('m') == 'ground' for p in f['v']}
        assert ground == {z}, (kind, ground)
    assert viewer3d._EST_SETTINGS is None          # restored after the build
    assert viewer3d._grade_z('crawl') == round(-first_floor_above_grade_in(
        EstimatorSettings(foundation_type='footer_block')), 3) \
        and viewer3d._grade_z('piers') == -36.0


def test_foundation_resolves_from_materials_page():
    s = _settings(foundation_type='footer_block')
    assert fl.resolve_foundation(s, 'slab') == 'crawl'          # Materials page wins
    assert fl.resolve_foundation(s, 'basement') == 'basement'  # 3D-only kinds stay
    assert fl.resolve_foundation(s, 'grade') == 'grade'
    assert fl.resolve_foundation(s, None, has_basement=True) == 'basement'
    for ft, kind in (('posts', 'piers'), ('slab', 'slab'), ('concrete_wall', 'poured')):
        assert fl.resolve_foundation(_settings(foundation_type=ft), 'crawl') == kind


# ── CQ-09 / GC-A10 / GC-A11: floor joists, blocking, girders, posts ───────────
@pytest.mark.parametrize('fdn,system', [
    ('posts', '2x10'), ('footer_block', '2x10'), ('footer_block', '2x12_12'),
    ('footer_block', 'tji'), ('footer_block', 'floor_truss'),
    ('concrete_wall', '2x12'), ('posts', ''), ('footer_block', '')])
@pytest.mark.parametrize('w,h', [(336, 480), (240, 360), (480, 336), (360, 456)])
def test_floor_members_match_takeoff(fdn, system, w, h):
    s = _settings(foundation_type=fdn, floor_system=system)
    items = [_room(0, 0, w, h)]
    tk = _takeoff(items, s)
    _faces, d3 = _build(items, s)
    assert d3.get('floor_joist', 0) == tk.get('floor_joist', 0), (d3, tk)
    assert d3.get('block', 0) == tk.get('block', 0), (d3, tk)
    if fdn != 'posts' and system:
        # Crawl: the posts under the girders are the takeoff's post line.
        assert d3.get('cantilever_post', 0) == tk.get('sub_post', 0), (d3, tk)


def test_floor_depth_and_spacing_follow_the_system():
    s = _settings(foundation_type='footer_block', floor_system='2x12_12')
    lay = fl.floor_layout({'x': 0, 'y': 0, 'w': 240, 'h': 360, 'spacing': 16}, s)
    assert lay['depth'] == 11.25 and lay['spacing'] == 12.0
    assert len(lay['joists']) == 360 // 12 - 1             # ceil(bay / 12) - 1
    lay = fl.floor_layout({'x': 0, 'y': 0, 'w': 240, 'h': 360, 'spacing': 16},
                          _settings(foundation_type='footer_block', floor_system='floor_truss'))
    assert lay['depth'] == 16.0 and lay['spacing'] == 24.0
    # No 40-joist cap any more (GC-A11): a long bay keeps the takeoff count.
    lay = fl.floor_layout({'x': 0, 'y': 0, 'w': 240, 'h': 1200, 'spacing': 16},
                          _settings(foundation_type='footer_block', floor_system='2x10'))
    assert len(lay['joists']) == 74


def test_upper_floor_matches_takeoff():
    for upper in ([_room(0, 0, 336, 480, label='Bedroom', _story=2)],
                  [_room(0, 0, 168, 480, label='Bedroom', _story=2),
                   _room(168, 0, 168, 240, label='Bath', _story=2)]):
        s = _settings(foundation_type='footer_block', floor_system='2x10', num_stories=2)
        items = [_room(0, 0, 336, 480)] + upper
        tk = _takeoff(items, s)
        _faces, d3 = _build(items, s, stories=2)
        assert d3.get('floor_joist', 0) == tk.get('floor_joist', 0), (d3, tk)
        assert d3.get('block', 0) == tk.get('block', 0), (d3, tk)


# ── Drawn deck (GC-A10 / GC-A11 deck half) and the cover (CQ-05) ─────────────
@pytest.mark.parametrize('deck', [(0, 480, 144, 192), (0, 480, 336, 120), (336, 0, 144, 240)])
@pytest.mark.parametrize('ph', [3.0, 8.0])
def test_drawn_deck_matches_takeoff(deck, ph):
    s = _settings(foundation_type='posts', post_height_ft=ph)
    items = [_room(0, 0, 336, 480), _room(*deck, label='Rear Deck')]
    tk = _takeoff(items, s)
    _faces, d3 = _build(items, s)
    assert d3.get('deck_joist', 0) == tk.get('deck_joist', 0), (d3, tk)
    assert d3.get('deck_post', 0) == tk.get('deck_post', 0), (d3, tk)
    assert d3.get('deck_ledger', 0) == 1


def test_deck_layout_uses_the_takeoff_rules():
    from code_tables import min_deck_joist
    lay = fl.deck_layout((0, 480, 144, 672), [_room(0, 0, 336, 480)], _settings())
    assert lay['edge'] == 'y0' and lay['beams'] == 1
    assert lay['n_joists'] == -(-144 // 16) + 1 == len(lay['joists'])
    assert lay['joist_size'] == min_deck_joist(192 / 12.0, 16).rstrip('+')
    free = fl.deck_layout((0, 900, 144, 1092), [_room(0, 0, 336, 480)], _settings())
    assert free['edge'] is None and free['beams'] == 2


def test_cover_plan_uses_the_takeoff_deck_height(monkeypatch):
    import deck_cover
    seen = []
    real = deck_cover.plan
    monkeypatch.setattr(deck_cover, 'plan', lambda *a, **k: seen.append(a) or real(*a, **k))
    s = _settings(foundation_type='footer_block', post_height_ft=4.5)
    items = [_room(0, 0, 336, 480), _room(0, 480, 144, 192, label='Rear Deck')]
    _faces, d3 = _build(items, s, pole={'deck_cover': {'style': 'awning', 'roofing': 'metal',
                                                       'pitch': 2.0}})
    assert seen and seen[-1][4] == 54.0                   # post_height_ft * 12, not -grade
    assert d3.get('cover_post', 0) == len(real(*seen[-1])['posts'])


# ── GC-A06 / GC-A24 / GC-A41 / GC-A45: roof framing ──────────────────────────
@pytest.mark.parametrize('sp', [16, 24])
def test_stick_roof_is_rafters_at_the_takeoff_spacing(sp):
    s = _settings(roof_framing='stick', rafter_spacing=sp)
    items = [_room(0, 0, 336, 480)]
    faces, d3 = _build(items, s, include_roof=True, roof_style='gable', foundation='slab')
    from roof_hardware_data import truss_stations_in
    n = len(truss_stations_in(480, sp))
    # B4b: ceiling joists are 2 lapped pcs per line, as the takeoff lists them.
    assert d3.get('rafter') == 2 * n and d3.get('ceiling_joist') == 2 * n and not d3.get('truss')
    tk = _takeoff(items, replace(s, include_roof=True))
    assert d3.get('rafter') == tk.get('rafter')
    rep = MaterialEstimator().run(items, replace(s, include_roof=True))
    cj = sum(ln.qty for ln in rep.lines if 'ceiling joist' in ln.description.lower())
    assert d3.get('ceiling_joist') == cj
    collars = [f for f in faces if f.get('part') == 'collar']
    zs = [p[2] for f in collars for p in f['v']]
    assert collars and round(max(zs) - min(zs), 2) == 3.5     # 2x4, not 2x2


def test_truss_roof_uses_truss_spacing_and_chord():
    s = _settings(roof_framing='truss', truss_spacing_in=24.0)
    _faces, d3 = _build([_room(0, 0, 336, 480)], s, include_roof=True,
                        roof_style='gable', foundation='slab')
    assert d3.get('truss') == 480 // 24 + 1 and not d3.get('rafter')
    assert fl.truss_chord_depth_in(336, s) == 3.5             # 28 ft span: 2x4 chords
    assert fl.truss_chord_depth_in(400, s) == 5.5


def test_stud_spacing_from_settings():
    assert fl.stud_spacing_in(_settings(stud_spacing=24)) == 24.0
    assert fl.stud_spacing_in(None) == 16.0


# ── MainWindow wiring: CQ-06 and CQ-16 ───────────────────────────────────────
def _window():
    from PySide6.QtWidgets import QApplication
    import mainwindow
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return mainwindow.MainWindow()


def test_3d_foundation_follows_materials_and_writes_back():
    w = _window()
    w._est_foundation.setCurrentText('Footer & CMU Block')
    w._canvas._project_foundation = 'slab'          # an old 3D-only choice
    assert w._build_3d_faces()[2] == 'crawl'
    w._canvas._project_foundation = 'basement'
    assert w._build_3d_faces()[2] == 'basement'
    assert w._est_foundation_from_3d('poured')
    assert w._est_foundation.currentText() == 'Poured Concrete Wall'
    w._canvas._undo_stack.undo()
    assert w._est_foundation.currentText() == 'Footer & CMU Block'
    assert not w._est_foundation_from_3d('basement')


def test_3d_roof_pitch_edit_repitches_drawn_roofs_in_one_undo():
    from items import RoofItem
    w = _window()
    a, b = RoofItem(120, 120, pitch=4), RoofItem(120, 120, pitch=4)
    b.peak_in = 200.0                                # fixed peak keeps its own shape
    w._canvas.scene().addItem(a)
    w._canvas.scene().addItem(b)
    w._est_pitch.setCurrentText('4/12')
    assert w._est_set_roof_edit(pitch=8)
    assert a.pitch == 8 and b.pitch == 4 and w._est_pitch.currentText() == '8/12'
    w._canvas._undo_stack.undo()
    assert a.pitch == 4 and w._est_pitch.currentText() == '4/12'
