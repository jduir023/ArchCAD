"""cq-wainscot (owner t795u): per-structure wainscot for houses, sheds and other
non-pole buildings. Catalog data, takeoff ON vs OFF, siding reduction, 3D stamp
and cap trim, save/load keys. Pole barns keep their own metal wainscot."""
from __future__ import annotations

import math
import os

import pytest

import wainscot_catalog as wc
from tests._offscreen import app as _app


def _house_items(w=240, d=360):
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': w, 'h': d, 'label': 'Main'}]
    rect = ((0, 0, w, 0), (w, 0, w, d), (w, d, 0, d), (0, d, 0, 0))
    for i, (x1, y1, x2, y2) in enumerate(rect):
        items.append({'type': 'wall', 'id': f'w{i}', 'x1': x1, 'y1': y1,
                      'x2': x2, 'y2': y2, 'wall_type': 'exterior'})
    return items


def _settings(**kw):
    from estimator import EstimatorSettings
    base = dict(building_type='building', include_siding=True,
                building_width_ft=20.0, building_length_ft=30.0)
    base.update(kw)
    return EstimatorSettings(**base)


def _run(items=None, **kw):
    from estimator import MaterialEstimator
    return MaterialEstimator().run(items or _house_items(), _settings(**kw))


def _desc(rep):
    return [ln.description for ln in rep.lines]


def _line(rep, needle):
    hits = [ln for ln in rep.lines if needle.lower() in ln.description.lower()]
    assert len(hits) == 1, (needle, [h.description for h in hits])
    return hits[0]


# ---- catalog ---------------------------------------------------------------
def test_catalog_has_at_least_ten_materials_with_real_colors():
    assert len(wc.MATERIALS) >= 10
    ids = [m['id'] for m in wc.MATERIALS]
    assert len(ids) == len(set(ids))
    total = 0
    for m in wc.MATERIALS:
        assert m['colors'], m['id']
        names = [n for n, _ in m['colors']]
        assert len(names) == len(set(n.lower() for n in names)), m['id']
        for n, hx in m['colors']:
            assert n and n == n.strip()
            assert hx.startswith('#') and len(hx) == 7
        total += len(m['colors'])
        assert m['cap']['name'] and m['cap']['lf_per_unit'] > 0
        assert m['mode'] in ('area_box', 'piece_panel', 'piece_lap', 'carton_square',
                             'piece_metal', 'piece_board', 'piece_block', 'area_sqft')
        assert m['renderer'] in wc.PROUD_IN, m['id']
        assert m['color_sources'], m['id']
    assert total >= 100
    # Names are the sources' own spelling.
    assert 'Ashfall' in [n for n, _ in wc.color_choices('stone_veneer')]
    assert 'Alamo' in [n for n, _ in wc.color_choices('thin_brick')]
    assert 'Arctic White' in [n for n, _ in wc.color_choices('fc_lap')]
    assert 'Nantucket Gray' in [n for n, _ in wc.color_choices('vinyl_shake')]
    assert 'Burnished Slate' in [n for n, _ in wc.color_choices('metal_panel')]


def test_catalog_color_lookup_and_height_clamp():
    assert wc.color_hex('thin_brick', 'alamo') == dict(wc.color_choices('thin_brick'))['Alamo']
    assert wc.color_name('thin_brick', 'no such color') == wc.default_color('thin_brick')
    assert wc.material('nope')['id'] == wc.DEFAULT_MATERIAL
    assert wc.clamp_height_ft(1) == 3.0
    assert wc.clamp_height_ft(9) == 6.0
    assert wc.clamp_height_ft('x') == 3.0
    assert wc.clamp_height_ft(4.5) == 4.5


@pytest.mark.parametrize('mid', [m['id'] for m in wc.MATERIALS])
def test_catalog_takeoff_lines_are_positive_ints_with_cap_trim(mid):
    rows = wc.wainscot_lines(mid, wc.default_color(mid), 300.0, [20, 30, 20, 30],
                             90.0, 36.0, corners=4)
    assert len(rows) >= 2
    for r in rows:
        assert isinstance(r['qty'], int) and r['qty'] > 0, r
        assert r['unit'] in ('box', 'pcs', 'sqft')
    assert any(r['desc'].startswith('Wainscot cap trim') for r in rows)
    # Zero area still keeps the trim only when there is a run.
    none = wc.wainscot_lines(mid, None, 0.0, [], 0.0, 36.0)
    assert all(r['qty'] == 0 for r in none)


def test_catalog_unit_math_per_mode():
    def qty(mid, net, lfs=(40,), h=36.0, corners=0):
        return wc.wainscot_lines(mid, None, net, list(lfs), 0.0, h, corners)[0]['qty']
    assert qty('stone_veneer', 122.5) == math.ceil(122.5 * 1.1 / 12.25)      # 11
    assert qty('faux_stone_panel', 96.0) == math.ceil(96 * 1.1 / 3.2)
    assert qty('fc_lap', 100.0) == math.ceil(100 * 1.1 / (7 / 12 * 12))     # 7 sqft pieces
    assert qty('vinyl_lap', 400.0) == math.ceil(400 * 1.1 / 200)
    assert qty('vinyl_shake', 100.0) == math.ceil(100 * 1.1 / 50)
    assert qty('split_face_block', 88.9) == math.ceil(88.9 * 1.1 / (8 * 16 / 144))
    assert qty('stucco', 100.0) == 110
    # Metal: 3 ft cover per wall, +10%.
    assert qty('metal_panel', 0.0, lfs=(40, 30)) == math.ceil((14 + 10) * 1.1)


# ---- takeoff ---------------------------------------------------------------
def test_off_is_identical_to_missing_and_has_no_wainscot_lines():
    plain = _run()
    off = _run(wainscot_on=False, wainscot_material='thin_brick',
               wainscot_height_ft=5.0, wainscot_color='Alamo')
    assert [(l.category, l.description, l.qty, l.unit, l.notes) for l in plain.lines] == \
           [(l.category, l.description, l.qty, l.unit, l.notes) for l in off.lines]
    assert not any('wainscot' in d.lower() for d in _desc(plain))


def test_on_adds_material_and_cap_trim_and_reduces_siding():
    off = _run()
    on = _run(wainscot_on=True, wainscot_material='stone_veneer',
              wainscot_color='Ashfall', wainscot_height_ft=3.0)
    sid_off = _line(off, 'Vinyl siding')
    sid_on = _line(on, 'Vinyl siding')
    assert sid_on.qty < sid_off.qty
    # 100 lf x 3 ft = 300 sqft = 3 squares less (to the nearest 5% waste step).
    assert 2 <= sid_off.qty - sid_on.qty <= 4
    stone = _line(on, 'wainscot, Ashfall')
    assert stone.unit == 'box'
    assert stone.qty == math.ceil(300 * 1.1 / 12.25 - 1e-9)
    cap = _line(on, 'Wainscot cap trim')
    assert cap.qty == math.ceil(100 * 1.10 / 25.0 - 1e-9)
    corners = _line(on, 'corners, Ashfall')
    assert corners.qty >= 1
    # Housewrap still covers the whole wall.
    assert _line(on, 'Housewrap / Tyvek').qty == _line(off, 'Housewrap / Tyvek').qty


def test_height_sets_area_and_clamps_to_three_to_six_feet():
    def stone_qty(h):
        r = _run(wainscot_on=True, wainscot_height_ft=h)
        return _line(r, 'wainscot, ').qty
    assert stone_qty(6.0) > stone_qty(4.0) > stone_qty(3.0)
    assert stone_qty(1.0) == stone_qty(3.0)      # clamped up
    assert stone_qty(9.0) == stone_qty(6.0)      # clamped down


@pytest.mark.parametrize('mid', [m['id'] for m in wc.MATERIALS])
def test_every_material_lists_lines_in_the_owner_list(mid):
    from estimator import render_material_list
    rep = _run(wainscot_on=True, wainscot_material=mid,
               wainscot_color=wc.default_color(mid), wainscot_height_ft=4.0)
    txt = render_material_list(rep)
    assert 'wainscot cap trim' in txt.lower()
    assert wc.default_color(mid).split(' (')[0].lower() in txt.lower()
    assert 'wainscot' in txt.lower()


def test_doors_break_cap_trim_and_windows_in_band_return_area():
    items = _house_items()
    items.append({'type': 'door', 'id': 'd1', 'x': 90, 'y': 360, 'width': 36,
                  'height': 80, 'rotation': 0})
    items.append({'type': 'window', 'id': 'win1', 'x1': 80, 'y1': 0, 'x2': 116,
                  'y2': 0, 'height': 36})
    no_open = _run(wainscot_on=True, wainscot_material='fc_lap')
    with_open = _run(items, wainscot_on=True, wainscot_material='fc_lap')
    # The door (3 ft) comes off the cap run.
    assert _line(with_open, 'Wainscot cap trim').notes != _line(no_open, 'Wainscot cap trim').notes
    assert '97 lf' in _line(with_open, 'Wainscot cap trim').notes


def test_per_wall_wainscot_wins_and_metal_walls_are_skipped():
    items = _house_items()
    for w in items:
        if w.get('id') == 'w0':
            w['wainscot'] = 'stone'
            w['wainscot_height_in'] = 36
            w['stone_style'] = 'limestone'
        if w.get('id') == 'w1':
            w['cladding'] = 'metal'
            w['color'] = '#535654'
    rep = _run(items, wainscot_on=True, wainscot_material='thin_brick')
    # 100 lf perimeter less the stone wall (20 ft) and the metal wall (30 ft).
    assert '50 lf' in _line(rep, 'Wainscot cap trim').notes


def test_pole_barn_ignores_the_building_wainscot_option():
    from estimator import MaterialEstimator, render_material_list
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}]
    kw = dict(building_type='pole_barn', pb_roof_cladding='metal',
              pb_wall_cladding='metal', building_width_ft=30.0,
              building_length_ft=40.0, pb_col_height_ft=12.0, roof_pitch=4,
              include_siding=True, include_roofing=True)
    from estimator import EstimatorSettings
    a = MaterialEstimator().run(items, EstimatorSettings(**kw))
    b = MaterialEstimator().run(items, EstimatorSettings(
        **kw, wainscot_on=True, wainscot_material='stone_veneer'))
    assert render_material_list(a) == render_material_list(b)


def test_shed_gets_the_wainscot_too():
    rep = _run(building_type='shed', wainscot_on=True,
               wainscot_material='lp_panel_bb', wainscot_color='Sand Dunes')
    assert any('wainscot panel, Sand Dunes' in d for d in _desc(rep))


# ---- 3D ----------------------------------------------------------------------
def _faces(cfg=None, rich=True, stories=1):
    import viewer3d
    pole = {'wainscot_cfg': cfg} if cfg else None
    return viewer3d.build_model(
        _house_items(), foundation='slab', include_roof=False, structure='stick',
        pole=pole, rich=rich, stories=stories)


def _band(faces):
    return [f for f in faces if f.get('part') == 'wainscot']


def _caps(faces):
    return [f for f in faces if f.get('part') == 'wainscot_cap']


def test_3d_off_has_no_wainscot_and_matches_missing():
    a, b = _faces(), _faces(None)
    assert len(a) == len(b)
    assert not _band(a) and not _caps(a)
    assert not any((f.get('finish') or {}).get('wainscot') == 'material' for f in a)


def test_3d_builds_a_solid_band_and_cap_without_touching_the_siding():
    cfg = {'material': 'thin_brick', 'color': 'Alamo', 'height_in': 36}
    off, faces = _faces(), _faces(cfg)
    band, caps = _band(faces), _caps(faces)
    assert band and caps
    fin = band[0]['finish']
    assert fin['wainscot_material'] == 'thin_brick'
    assert fin['wainscot_color'] == dict(wc.color_choices('thin_brick'))['Alamo']
    assert fin['wainscot_height_in'] == 36.0
    assert fin['wainscot_proud'] >= 1.0                 # in front of the 3/4 in base band
    assert all(f['side'] == 'ext' and f['m'] == 'wall_ext' for f in band)
    assert all(f['m'] == 'sill' for f in caps)
    zs = [v[2] for f in band for v in f['v']]
    assert max(zs) == pytest.approx(36.0, abs=0.01)
    czs = [v[2] for f in caps for v in f['v']]
    assert min(czs) == pytest.approx(35.95, abs=0.05) and max(czs) == pytest.approx(37.5, abs=0.05)
    # The wall skin itself is unchanged: every OFF face is still there.
    keep = [f for f in faces if f.get('part') not in ('wainscot', 'wainscot_cap')]
    assert len(keep) == len(off)


def _items_with_openings():
    items = _house_items()
    # A window with a low sill (z 32 in, under the 36 in band top) and a door.
    items.append({'type': 'window', 'x1': 60, 'y1': 0, 'x2': 108, 'y2': 0, 'height': 48})
    items.append({'type': 'door', 'x': 200, 'y': 0, 'width': 36, 'height': 80, 'rotation': 0})
    return items


def _span_x(f):
    xs = [v[0] for v in f['v']]
    return min(xs), max(xs)


def test_3d_band_and_cap_never_cover_a_window_or_door():
    import viewer3d
    cfg = {'material': 'stone_veneer', 'color': 'Ashfall', 'height_in': 36}
    faces = viewer3d.build_model(
        _items_with_openings(), foundation='slab', include_roof=False,
        structure='stick', pole={'wainscot_cfg': cfg}, rich=True, shutters='louver')
    front = lambda fs: [f for f in fs if all(abs(v[1]) < 12.0 for v in f['v'])]
    # Door at x 200..236: nothing of the band or cap within the 5 in casing clearance.
    for f in front(_band(faces) + _caps(faces)):
        lo, hi = _span_x(f)
        assert hi <= 200 - 5.0 + 0.01 or lo >= 236 + 5.0 - 0.01, (lo, hi)
    # Window x 60..108 (sill 32): the band under it stops below the sill trim,
    # and the cap does not reach the sill (z 30.75) anywhere over its span.
    for f in front(_band(faces) + _caps(faces)):
        lo, hi = _span_x(f)
        if hi > 60 - 5.0 + 0.01 and lo < 108 + 5.0 - 0.01:
            assert max(v[2] for v in f['v']) <= 30.75 - 0.2, (lo, hi)
    # Shutters (louver) are pushed clear too: the notch widens past the casing.
    notch = [f for f in front(_band(faces)) if _span_x(f)[0] < 60 and _span_x(f)[1] > 20]
    assert all(max(v[2] for v in f['v']) <= 36.01 for f in notch)
    left = [f for f in front(_band(faces)) if max(v[2] for v in f['v']) > 31.0]
    assert all(_span_x(f)[1] <= 60 - 5.0 - 1.2 - 10.0 + 0.5 or _span_x(f)[0] >= 108 + 5.0
               for f in left if _span_x(f)[1] < 150)


def test_3d_notched_band_has_a_run_under_the_window():
    import viewer3d
    cfg = {'material': 'thin_brick', 'color': 'Alamo', 'height_in': 36}
    faces = viewer3d.build_model(
        _items_with_openings(), foundation='slab', include_roof=False,
        structure='stick', pole={'wainscot_cfg': cfg}, rich=True)
    under = [f for f in _band(faces) if all(abs(v[1]) < 12.0 for v in f['v'])
             and _span_x(f)[0] >= 60 - 23.0 and _span_x(f)[1] <= 108 + 23.0
             and _span_x(f)[1] - _span_x(f)[0] > 20.0]
    assert under
    top = max(v[2] for f in under for v in f['v'])
    assert 20.0 < top < 31.0


def test_3d_height_is_clamped_and_pole_barn_ignores_cfg():
    import viewer3d
    faces = _faces({'material': 'stucco', 'height_in': 200})
    assert max(v[2] for f in _band(faces) for v in f['v']) == pytest.approx(72.0, abs=0.01)
    pole_faces = viewer3d.build_model(
        _house_items(), foundation='slab', include_roof=False, structure='pole',
        pole={'wainscot_cfg': {'material': 'stucco', 'height_in': 36}},
        rich=True)
    assert not _band(pole_faces) and not _caps(pole_faces)


def test_stone_texture_reads_as_irregular_ledgestone():
    import numpy as np
    import scene3d
    h, t, r = scene3d.texture_maps('wstone:ledge5:a9a095', n=256)
    lum = t.mean(axis=2)
    assert lum.std() > 0.06                              # tone varies stone to stone
    assert h.std() > 0.1 and h.min() < 0.1              # relief + recessed joints
    # tan mortar joints are the lowest relief and warmer than the stone faces
    low = h < np.percentile(h, 12)
    assert t[low].mean(axis=0)[0] > t[low].mean(axis=0)[2]
    # Stones are not all one height: run lengths of joint rows vary.
    col = (h[:, 100] < np.percentile(h, 12)).astype(int)
    runs = np.diff(np.flatnonzero(np.diff(col) == 1))
    assert len(set(runs.tolist())) > 2


@pytest.mark.parametrize('mid', [m['id'] for m in wc.MATERIALS])
def test_scene_resolves_a_procedural_material_for_every_wainscot(mid):
    import scene3d
    faces = _faces({'material': mid, 'color': wc.default_color(mid), 'height_in': 42})
    sc = scene3d.build_scene(faces, mode='exterior')
    keys = {m.material for m in sc.meshes if m.part == 'wainscot'}
    assert len(keys) == 1
    key = next(iter(keys))
    assert key.startswith(f'wain:{mid}:')
    spec = sc.materials[key]
    assert spec.albedo
    for nm in {spec.albedo, spec.normal, spec.roughness_map} - {None}:
        assert len(scene3d.texture_rgba(nm, 'albedo')) == 256 * 256 * 4
    assert any(m.part == 'wainscot_cap' for m in sc.meshes)


def test_masonry_textures_read_as_courses_with_light_mortar():
    import numpy as np
    import scene3d
    h, t, r = scene3d.texture_maps('wbrick:a45a3f', n=128)
    assert t.shape == (128, 128, 3)
    # Mortar (light gray) exists next to red brick, and the joints sit low.
    assert (t[..., 0] > 0.6).any() and (t[..., 1] > 0.6).any()
    assert h.min() < 0.1 and h.max() > 0.5
    # Recolouring changes the unit color, not the mortar tone.
    t2 = scene3d.texture_maps('wbrick:3a6ea5', n=128)[1]
    assert t2[..., 2].mean() > t[..., 2].mean()
    assert not np.allclose(t, t2)


# ---- save / load / UI ----------------------------------------------------------
def _make_window():
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    import mainwindow
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return mainwindow.MainWindow()


def test_ui_state_filters_colors_by_material_and_clamps():
    w = _make_window()
    assert not w._est_wain_on.isChecked()
    assert w._est_wain_ht.value() == 3.0
    assert (w._est_wain_ht.minimum(), w._est_wain_ht.maximum()) == (3.0, 6.0)
    w._est_set_wain(True, 9, 'thin_brick', 'Alamo')
    st = w._est_wain_state()
    assert st == {'on': True, 'height_ft': 6.0, 'material': 'thin_brick', 'color': 'Alamo'}
    names = [w._est_wain_color.itemText(i) for i in range(w._est_wain_color.count())]
    assert names == [n for n, _ in wc.color_choices('thin_brick')]
    # Changing the material refills the colors from that material's list.
    w._est_wain_mat.setCurrentIndex(w._est_wain_mat.findData('metal_panel'))
    names = [w._est_wain_color.itemText(i) for i in range(w._est_wain_color.count())]
    assert names == [n for n, _ in wc.color_choices('metal_panel')]
    assert w._est_wain_color.itemData(0) == names[0]
    kw = w._est_optional_settings_kwargs()
    assert kw['wainscot_on'] is True and kw['wainscot_material'] == 'metal_panel'


def test_save_writes_keys_only_when_on_and_loads_them_back(tmp_path):
    import json
    w = _make_window()
    p = tmp_path / 'h.acad'
    p.write_text(json.dumps({'items': [], 'estimator': {}}), encoding='utf-8')
    w._est_write_settings_to_file(str(p))
    est = json.loads(p.read_text(encoding='utf-8'))['estimator']
    assert not any(k.startswith('wainscot') for k in est)
    w._est_set_wain(True, 4.5, 'cedar_bb', 'Redwood SW 3501')
    w._est_write_settings_to_file(str(p))
    est = json.loads(p.read_text(encoding='utf-8'))['estimator']
    assert est['wainscot_on'] is True and est['wainscot_height_ft'] == 4.5
    assert est['wainscot_material'] == 'cedar_bb'
    assert est['wainscot_color'] == 'Redwood SW 3501'
    w._est_set_wain()                       # off, defaults
    assert not w._est_wain_on.isChecked()
    w._est_read_settings_from_file(str(p))
    assert w._est_wain_state() == {'on': True, 'height_ft': 4.5,
                                   'material': 'cedar_bb', 'color': 'Redwood SW 3501'}
    # An old file (no keys) turns it back off.
    p.write_text(json.dumps({'items': [], 'estimator': {}}), encoding='utf-8')
    w._est_read_settings_from_file(str(p))
    assert not w._est_wain_on.isChecked()
    # Turning it off removes the keys again.
    w._est_set_wain(True, 3.0, 'stucco', 'Shell')
    w._est_write_settings_to_file(str(p))
    w._est_set_wain(False)
    w._est_write_settings_to_file(str(p))
    est = json.loads(p.read_text(encoding='utf-8'))['estimator']
    assert not any(k.startswith('wainscot') for k in est)


def test_columns_step_down_under_windows_and_drop_short_stubs():
    import viewer3d
    wall = {'seg': (400.0, 1, 0, 0, 1), 't': 4.0, 'ops': [
        {'kind': 'window', 's0': 40.0, 's1': 88.0, 'z0': 32.0, 'z1': 80.0},
        {'kind': 'window', 's0': 140.0, 's1': 188.0, 'z0': 32.0, 'z1': 80.0},
        {'kind': 'door', 's0': 300.0, 's1': 336.0, 'z0': 0.0, 'z1': 80.0}]}
    cols = viewer3d._wain_columns(wall, 0.0, 36.0, 'none')
    tops = {round(c[2], 2) for c in cols}
    assert 36.0 in tops and any(t < 30.0 for t in tops)       # full band + stepped-down runs
    for c0, c1, top in cols:                                  # nothing inside a door's clearance
        assert c1 <= 300.0 - 5.0 + 0.01 or c0 >= 336.0 + 5.0 - 0.01
    # The 52 in between the windows is wide enough to keep; a 20 in one is not.
    wall['ops'][1].update(s0=108.0, s1=156.0)
    cols = viewer3d._wain_columns(wall, 0.0, 36.0, 'none')
    assert not any(c[2] >= 36.0 and 88.0 < c[0] < 108.0 for c in cols)

def test_columns_drop_a_short_stub_between_two_windows():
    import viewer3d
    wall = {'seg': (400.0, 1, 0, 0, 1), 't': 4.0,
            'ops': [{'s0': 60.0, 's1': 108.0, 'z0': 32.0, 'z1': 80.0, 'kind': 'window'},
                    {'s0': 130.0, 's1': 178.0, 'z0': 32.0, 'z1': 80.0, 'kind': 'window'}]}
    cols = viewer3d._wain_columns(wall, 0.0, 36.0, 'none')
    # The 10 in sliver between the two casings never stands at full height.
    assert all(top < 36.0 for s0, s1, top in cols if 100 < s0 < 125)
    # Under each window the band stops below the sill trim (32 - 1.25).
    assert all(top <= 32.0 - 1.25 for s0, s1, top in cols if s0 >= 55 and s1 <= 113)
    # A door removes the band entirely across its casing clearance.
    wall['ops'] = [{'s0': 100.0, 's1': 136.0, 'z0': 0.0, 'z1': 80.0, 'kind': 'door'}]
    cols = viewer3d._wain_columns(wall, 0.0, 36.0, 'none')
    assert all(s1 <= 95.1 or s0 >= 140.9 for s0, s1, top in cols)

# ---- house perimeter foundation (owner t796u) ------------------------------------
def _fdn_faces(pole=None, structure='stick', items=None, stories=1):
    import viewer3d
    return viewer3d.build_model(items or _house_items(), foundation='piers',
                                include_roof=False, structure=structure, pole=pole,
                                rich=True, stories=stories)


def _piers(faces):
    return [f for f in faces if f['m'] == 'foundation' and f.get('part') != 'foundation_wall'
            and all(abs(v[2]) <= 36.01 for v in f['v'])]


def test_house_on_piers_gets_a_perimeter_wall_instead_of_posts():
    old = _fdn_faces()
    new = _fdn_faces({'house_foundation': True})
    assert _piers(old)                                      # default stays the post grid
    # cq-fix-b4b (Wren b9d4d18 walk): the takeoff's post grid stands inside the
    # perimeter wall so sub_post matches; part 'pier', none outside the wall.
    inner = _piers(new)
    assert inner and all(f.get('part') == 'pier' for f in inner)
    assert all(-1 - 4 <= v[0] <= 240 + 1 + 4 for f in inner for v in f['v'])
    fw = [f for f in new if f.get('part') == 'foundation_wall']
    assert fw and all(f['finish'].get('foundation_solid') for f in fw)
    zs = [v[2] for f in fw for v in f['v']]
    assert min(zs) == pytest.approx(-36.0, abs=0.01) and max(zs) == pytest.approx(0.0, abs=0.01)
    # 8 in thick, a continuous ring: every outside wall has a strip.
    xs = [v[0] for f in fw for v in f['v']]
    assert min(xs) < 0 and max(xs) > 240 - 1e-6


def test_perimeter_foundation_is_house_only_and_pole_barn_and_other_kinds_unchanged():
    base = _fdn_faces()
    assert len(_fdn_faces({'house_foundation': False})) == len(base)
    pole = _fdn_faces({'house_foundation': True}, structure='pole')
    assert not [f for f in pole if f.get('part') == 'foundation_wall']
    import viewer3d
    crawl = viewer3d.build_model(_house_items(), foundation='crawl', include_roof=False,
                                 structure='stick', pole={'house_foundation': True}, rich=True)
    # cq-fix-b4b: a house on a crawl now gets the CMU wall under its outside
    # walls at the crawl grade (was the plan-box bands).
    cw = [f for f in crawl if f.get('part') == 'foundation_wall']
    assert cw and min(v[2] for f in cw for v in f['v']) == pytest.approx(
        viewer3d._grade_z('crawl'), abs=0.01)
    bare = viewer3d.build_model(_house_items(), foundation='crawl', include_roof=False,
                                structure='stick', rich=True)
    assert not [f for f in bare if f.get('part') == 'foundation_wall']


def test_foundation_wall_uses_cmu_block_texture_in_every_view():
    import scene3d
    faces = _fdn_faces({'house_foundation': True})
    for mode in ('exterior', 'framing'):
        sc = scene3d.build_scene(faces, mode=mode)
        keys = {m.material for m in sc.meshes if m.part == 'foundation_wall'}
        assert keys, mode
        assert next(iter(keys)).startswith('wain:split_face_block:')
        assert sc.materials[next(iter(keys))].albedo.startswith('wblock:')


def test_wainscot_band_starts_on_top_of_the_foundation():
    faces = _fdn_faces({'house_foundation': True,
                        'wainscot_cfg': {'material': 'thin_brick', 'height_in': 36}})
    fz = max(v[2] for f in faces if f.get('part') == 'foundation_wall' for v in f['v'])
    bz = min(v[2] for f in _band(faces) for v in f['v'])
    assert bz == pytest.approx(fz, abs=0.01)


def test_post_only_where_an_upper_wall_is_cantilevered():
    items = _house_items()
    # Second storey wall that overhangs the ground floor by 60 in.
    items.append({'type': 'wall', 'id': 'u1', 'x1': 0, 'y1': 420, 'x2': 240, 'y2': 420,
                  'wall_type': 'exterior', '_story': 2})
    faces = _fdn_faces({'house_foundation': True}, items=items, stories=2)
    posts = [f for f in faces if f['m'] == 'post' and all(v[1] > 380 for v in f['v'])]
    assert posts                                            # carried by a post at the overhang
    stacked = _fdn_faces({'house_foundation': True}, stories=2)
    assert not [f for f in stacked if f['m'] == 'post' and f.get('part') != 'wall']
