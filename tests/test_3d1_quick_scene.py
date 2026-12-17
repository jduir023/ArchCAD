"""3D rebuild phase 0/1 (cq-3d1): Quick 3D scene build, materials, fallback.

The Classic 3D face list is unchanged; rich faces (Quick 3D) carry runtime
pick ids, per-wall finishes and real window / door units. Nothing is saved.
"""
from __future__ import annotations

import math
import os
from pathlib import Path

import numpy as np
import pytest

from tests._offscreen import app

import viewer3d as v3
import viewer3d_quick as vq
from metal_palette import METAL_COLORS

ROOT = Path(__file__).resolve().parents[1]
WREN = ROOT / 'test_data' / 'wren-test-house-20261127.acad'


def _wall(uid, x1, y1, x2, y2, **fin):
    d = {'type': 'wall', 'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
         'wall_type': 'exterior_6', 'id': f'w{uid}', '_uid3d': uid}
    d.update(fin)
    return d


def _house(front=None, right=None, back=None, left=None, doors=(), windows=()):
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 240, 'id': 'r', '_uid3d': 0}]
    items.append(_wall(1, 0, 0, 360, 0, **(front or {})))
    items.append(_wall(2, 360, 0, 360, 240, **(right or {})))
    items.append(_wall(3, 360, 240, 0, 240, **(back or {})))
    items.append(_wall(4, 0, 240, 0, 0, **(left or {})))
    items.extend(doors)
    items.extend(windows)
    return items


def _door(uid, x, style='interior', swing='left', direction='in', width=36, height=80, y=0):
    d = {'type': 'door', 'x': x, 'y': y, 'width': width, 'height': height,
         'rotation': 0, 'id': f'd{uid}', '_uid3d': uid}
    if style != 'interior':
        d['door_style'] = style
    if swing != 'left':
        d['swing'] = swing
    if direction != 'in':
        d['direction'] = direction
    return d


def _window(uid, x1, x2, y=240, height=48):
    return {'type': 'window', 'x1': x1, 'y1': y, 'x2': x2, 'y2': y,
            'height': height, 'id': f'n{uid}', '_uid3d': uid}


def _strip(items):
    return [{k: v for k, v in d.items() if k != '_uid3d'} for d in items]


# ── Classic stays the same ────────────────────────────────────────────────

def test_classic_faces_have_no_rich_keys_and_ignore_uids():
    app()
    items = _house(front={'cladding': 'metal', 'color': '#36564a'},
                   doors=[_door(10, 100, 'entry')], windows=[_window(11, 60, 96)])
    plain = v3.build_model(_strip(items))
    tagged = v3.build_model(items)            # _uid3d present, rich off
    assert plain == tagged
    extra = {'uid', 'part', 'finish', 'side', 'out', 'wz0', 'ext_wall'}
    # Roof hardware boards (cq-3d5 ties/bracing, cp-3d-roof overhang
    # members) carry a 'part' tag in both renderers by design; nothing
    # else rich may leak into classic faces.
    # Framing members also carry a part tag in both renderers (cq-rend-frame3).
    roof_hw = {'tie', 'brace', 'eave', 'barge', 'lookout', 'gable_stud',
               'sill_plate', 'top_plate_lo', 'top_plate_hi', 'top_plate_lap',
               'ridge_board', 'collar', 'osb_rim', 'tji_flange', 'tji_web',
               'floor_truss', 'footing', 'skirt', 'carrier', 'knee', 'purlin'}
    leaked = [f for f in plain
              if (extra - {'part'}) & set(f)
              or ('part' in f and f['part'] not in roof_hw)]
    assert not leaked, leaked[:3]
    assert v3._RICH is False and v3._STAMP is None


def test_rich_faces_keep_classic_material_names():
    app()
    items = _house(doors=[_door(10, 100, s) for s in ('entry',)] +
                   [_door(12, 200, 'overhead', width=120, height=96)],
                   windows=[_window(11, 60, 96)])
    rich = v3.build_model(items, rich=True)
    classic_mats = {f['m'] for f in v3.build_model(_strip(items))}
    assert {f['m'] for f in rich} <= classic_mats | {'trim', 'sill', 'frame', 'door', 'glass'}
    assert v3._RICH is False and v3._STAMP is None


# ── ids for picking ───────────────────────────────────────────────────────

def test_walls_and_openings_carry_their_item_ids():
    app()
    items = _house(doors=[_door(10, 100)], windows=[_window(11, 60, 96)])
    faces = v3.build_model(items, rich=True)
    walls = {f['uid'] for f in faces if f.get('part') == 'wall'}
    assert {1, 2, 3, 4} <= walls
    ops = {f['uid'] for f in faces if f.get('part') == 'opening'}
    assert ops == {10, 11}
    sc = vq.build_scene(faces)
    by_uid = {m.uid for m in sc.meshes}
    assert {1, 2, 3, 4, 10, 11} <= by_uid
    roofs = [m for m in sc.meshes if m.part in ('roof', 'gable')]
    assert roofs and all(m.uid <= -1000 for m in roofs)
    assert len({m.uid for m in roofs}) >= 2       # each plane / gable end picks apart


# ── per-wall finishes ─────────────────────────────────────────────────────

def _scene(items, **kw):
    return vq.build_scene(v3.build_model(items, rich=True), **kw)


def test_all_21_metal_colors_are_exact_hex():
    app()
    for name, hexc in METAL_COLORS:
        sc = _scene(_house(front={'cladding': 'metal', 'color': hexc}))
        mats = [sc.materials[m.material] for m in sc.meshes if m.uid == 1 and m.part == 'wall'
                and m.material.startswith('metalwall:')]
        assert mats, name
        assert {s.base for s in mats} == {hexc}, name
        assert mats[0].normal == 'metalrib' and mats[0].tile == (36.0, 36.0)


def test_cladding_kinds_and_default_siding():
    app()
    sc = _scene(_house(front={'cladding': 'stone', 'stone_style': 'sandstone'},
                       right={'cladding': 'concrete', 'color': '#a29b87'},
                       back={'cladding': 'plain', 'color': '#4a6b86'}),
                siding_id='lap5')
    keys = {}
    for m in sc.meshes:
        if m.part == 'wall' and not m.material.startswith(('drywall', 'trimpaint')):
            keys.setdefault(m.uid, set()).add(m.material)
    assert keys[1] == {'stone:sandstone'}
    assert keys[2] == {'stucco:#a29b87'}
    assert keys[3] == {'paint:#4a6b86'}
    (lap_key,) = keys[4]
    assert lap_key.startswith('siding:lap5:') and '#888888' not in lap_key
    lap = sc.materials[lap_key]
    assert lap.albedo == 'lap:5:bottom' and lap.tile[1] % 5.0 == 0   # 5" courses


def test_wainscot_and_base_band():
    app()
    sc = _scene(_house(front={'cladding': 'metal', 'color': '#baaa84',
                              'wainscot': 'stone', 'wainscot_height_in': 42,
                              'stone_style': 'fieldstone'},
                       right={'cladding': 'metal', 'color': '#36564a', 'wainscot': 'metal',
                              'wainscot_color': '#292d2d'}))
    front = [m for m in sc.meshes if m.uid == 1 and m.part == 'wainscot']
    assert front and front[0].material == 'stone:fieldstone'
    top = max(m.bmax[1] for m in front)               # quick Y is model Z
    assert abs(top - 42.0) < 0.01
    right = [m for m in sc.meshes if m.uid == 2 and m.part == 'wainscot']
    assert right and right[0].material == 'metalwall:#292d2d'
    assert abs(max(m.bmax[1] for m in right) - 36.0) < 0.01   # default 3 ft base
    # t930u: siding walls end in a 1 in J-mold at the foundation, not the 7.25 in band
    assert not [m for m in sc.meshes if m.uid == 3 and m.part == 'base']


def test_thickness_override_moves_the_skins():
    app()
    faces = v3.build_model(_house(front={'thickness_in': 10.0}), rich=True)
    ext = [f for f in faces if f.get('uid') == 1 and f.get('side') == 'ext']
    ints = [f for f in faces if f.get('uid') == 1 and f['m'] == 'wall_int'
            and abs(f['v'][0][1] - f['v'][2][1]) < 1e-6]
    ys = {round(f['v'][0][1], 3) for f in ext}
    yi = {round(f['v'][0][1], 3) for f in ints}
    assert ys == {-5.0} and 5.0 in yi


# ── windows and door styles ───────────────────────────────────────────────

def _details(faces, uid):
    return [f.get('detail') or f['m'] for f in faces if f.get('uid') == uid]


def test_window_has_frame_sash_glass_casing_sill():
    app()
    faces = v3.build_model(_house(windows=[_window(11, 60, 96)]), rich=True)
    det = set(_details(faces, 11))
    assert {'win_frame', 'win_sash', 'casing', 'win_sill', 'stool', 'glass'} <= det
    glass = [f for f in faces if f.get('uid') == 11 and f['m'] == 'glass']
    # Glass is recessed into the wall, not on the outside face (y = 240 + 3).
    assert all(239.0 < f['v'][0][1] < 243.0 for f in glass)


@pytest.mark.parametrize('style,must,never', [
    ('interior', {'leaf_interior', 'panel_interior', 'hinge', 'hardware', 'casing'},
     {'door_glass', 'threshold', 'garage'}),
    ('entry', {'leaf_entry', 'panel_entry', 'door_glass', 'threshold', 'hinge'}, {'garage'}),
    ('glass', {'leaf_glass', 'door_glass', 'threshold'}, {'panel_glass', 'garage'}),
    ('storefront', {'leaf_storefront', 'door_glass', 'threshold', 'hardware'}, {'garage'}),
    ('overhead', {'garage', 'garage_panel', 'threshold'}, {'hinge', 'door_glass'}),
    ('open', {'casing'}, {'hinge', 'hardware', 'garage', 'door_glass'}),
])
def test_door_styles(style, must, never):
    app()
    w = {'overhead': 120, 'storefront': 72}.get(style, 36)
    h = 96 if style == 'overhead' else 80
    faces = v3.build_model(_house(doors=[_door(10, 100, style, width=w, height=h)]), rich=True)
    det = set(_details(faces, 10))
    assert must <= det, (style, must - det)
    assert not (never & det), (style, never & det)
    if style == 'open':
        assert not any(d.startswith('leaf_') for d in det)
    sc = vq.build_scene(faces)
    keys = {m.material.split(':')[0] for m in sc.meshes if m.uid == 10}
    if style == 'overhead':
        assert 'garage' in keys
    if style == 'storefront':
        assert 'alu' in keys


def _hinge_xy(faces, uid):
    hs = [f for f in faces if f.get('uid') == uid and f.get('detail') == 'hinge']
    xs = [v[0] for f in hs for v in f['v']]
    ys = [v[1] for f in hs for v in f['v']]
    return sum(xs) / len(xs), sum(ys) / len(ys)


def test_swing_hand_and_direction_move_the_hinges():
    app()
    f_l = v3.build_model(_house(doors=[_door(10, 100)]), rich=True)
    f_r = v3.build_model(_house(doors=[_door(10, 100, swing='right')]), rich=True)
    f_o = v3.build_model(_house(doors=[_door(10, 100, direction='out')]), rich=True)
    lx, ly = _hinge_xy(f_l, 10)
    rx, _ry = _hinge_xy(f_r, 10)
    _ox, oy = _hinge_xy(f_o, 10)
    assert lx < 110 and rx > 126            # left hinges at x=100, right at x=136
    # 'in' swings into the room the door opens off (Cape Cod walk bug 4: this front-wall
    # door's room is at plan +y, so 'in' is +y and 'out' is -y; the 2D arc agrees).
    assert oy < 0 < ly


# ── scene, camera, textures ───────────────────────────────────────────────

def test_mesh_buffers_are_well_formed():
    app()
    sc = _scene(_house(doors=[_door(10, 100, 'entry')], windows=[_window(11, 60, 96)]))
    assert sc.meshes and sc.triangles > 0
    for m in sc.meshes:
        assert m.verts.dtype == np.float32 and m.verts.shape[1] == vq.STRIDE_F
        assert m.index.dtype == np.uint32 and len(m.index) % 3 == 0
        assert int(m.index.max()) < len(m.verts)
        nrm = np.linalg.norm(m.verts[:, 3:6], axis=1)
        assert np.allclose(nrm, 1.0, atol=1e-3)
        assert m.material in sc.materials


def test_visible_faces_match_classic_filters():
    app()
    faces = v3.build_model(_house(), rich=True)
    cam = {'az': 0.85, 'el': 0.58, 'center': np.zeros(3)}
    allf = vq.visible_faces(faces, cam)
    framing = vq.visible_faces(faces, cam, filters={'stage': 'framing'})
    roofless = vq.visible_faces(faces, cam, filters={'roof_off': True})
    mats_all = {f['m'] for f, _ in allf}
    mats_frame = {f['m'] for f, _ in framing}
    assert 'stud' in mats_frame and 'wall_ext' not in mats_frame
    assert 'stud' not in mats_all or 'wall_ext' in mats_all
    assert not any(f['m'] in v3._ROOF_LID for f, _ in roofless)


def test_camera_params_follow_classic_camera():
    cam = {'az': 0.85, 'el': 0.58, 'center': np.array([100.0, 50.0, 40.0]),
           'scale': 0.5, 'dist': 2000.0, 'panx': 0.0, 'pany': 0.0, 'fov': 1.0}
    p = vq.camera_params(cam, 1000, 600)
    assert math.isclose(math.dist(p['eye'], p['target']), 2000.0, rel_tol=1e-6)
    assert p['target'] == vq.to_quick(cam['center'])
    assert math.isclose(p['fov'], math.degrees(2 * math.atan(300 / 1000.0)), rel_tol=1e-6)
    assert p['eye'][1] > p['target'][1]          # looking down at el > 0


def test_textures_are_deterministic_rgba():
    for name in ('lap:4:bottom', 'metalrib', 'stone:limestone', 'shingle', 'grass'):
        a = vq.texture_rgba(name, 'albedo')
        assert len(a) == vq._TEX_SIZE * vq._TEX_SIZE * 4
        assert a == vq.texture_rgba(name, 'albedo')
        assert len(vq.texture_rgba(name, 'normal')) == len(a)


# ── fallback ──────────────────────────────────────────────────────────────

def test_offscreen_dialog_falls_back_to_classic():
    app()
    ok, why = vq.quick_available()
    assert not ok and 'offscreen' in why
    faces = v3.build_model(_strip(_house()))
    dlg = v3.Viewer3DDialog(faces, renderer='quick')
    try:
        assert dlg.renderer_kind == 'classic'
        assert type(dlg._view) is v3.Viewer3DWidget
        assert 'offscreen' in dlg._hint.text()
    finally:
        dlg.close()


def test_env_switch_forces_classic(monkeypatch):
    monkeypatch.setenv('DENNCAD_3D', 'classic')
    ok, why = vq.quick_available()
    assert not ok and 'DENNCAD_3D' in why


def test_quick_failure_swaps_in_classic_with_same_state():
    app()
    faces = v3.build_model(_strip(_house()))
    dlg = v3.Viewer3DDialog(faces, renderer='classic')
    try:
        old = dlg._view
        old._cam['az'] = 1.234
        dlg.renderer_kind = 'quick'          # as if Quick 3D had started
        dlg._quick_failed('scene graph: device lost')
        new = dlg._view
        assert new is not old and type(new) is v3.Viewer3DWidget
        assert dlg.renderer_kind == 'classic'
        assert new._faces is faces or len(new._faces) == len(faces)
        assert new._cam['az'] == 1.234
        assert 'Quick 3D unavailable' in dlg._hint.text()
    finally:
        dlg.close()


def test_qml_scene_compiles():
    app()
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine
    eng = QQmlEngine()
    eng.rootContext().setContextProperty('bridge', vq.SceneBridge())
    comp = QQmlComponent(eng, QUrl.fromLocalFile(str(vq.QML_PATH)))
    assert comp.status() == QQmlComponent.Status.Ready, [e.toString() for e in comp.errors()]


# ── nothing saved ─────────────────────────────────────────────────────────

def test_rich_3d_build_adds_no_saved_fields(tmp_path):
    app()
    from mainwindow import MainWindow
    win = MainWindow()
    try:
        assert win._canvas.open_project(str(WREN))
        a = tmp_path / 'a.acad'
        b = tmp_path / 'b.acad'
        win._canvas.project_path = str(a)
        assert win._canvas.save_project()
        faces, *_ = win._build_3d_faces('gable', rich=True)
        assert any('uid' in f for f in faces)
        win._canvas.project_path = str(b)
        assert win._canvas.save_project()
        assert a.read_bytes() == b.read_bytes()
        assert b'_uid3d' not in b.read_bytes()
    finally:
        win.close()
        win.deleteLater()


def test_bridge_builds_gpu_objects_without_a_window():
    """Geometry/texture objects are created parentless and owned by Python."""
    app()
    sc = _scene(_house())
    br = vq.SceneBridge()
    br.set_scene(sc)
    assert br.meshCount() == len(sc.meshes) > 0
    g = br.meshGeometry(0)
    assert g is not None and g.parent() is None
    key = sc.meshes[0].material
    assert br.materialSpec(key)['key'] == key
    tex = br.texture('metalrib', 'normal')
    assert tex is br.texture('metalrib', 'normal')
    br.set_scene(sc)        # rebuild replaces geometry without error
    assert br.meshCount() == len(sc.meshes)


# --- Wall-hosted window / door library symbols are real openings (Dec 13, owner) ---
import collections as _sym_col


def _sym_room_items():
    return [{'type': 'room', 'id': 'r1', 'x': 0, 'y': 0, 'w': 240, 'h': 144, 'label': 'A'},
            {'type': 'room', 'id': 'r2', 'x': 240, 'y': 0, 'w': 144, 'h': 144, 'label': 'B'}]


def _sym_fx(ftype, x, y, w, h, rot=0.0, uid=None):
    d = {'type': 'fixture', 'id': 'f' + ftype + str(x), 'fixture_type': ftype,
         'x': x, 'y': y, 'w': w, 'h': h, 'rotation': rot}
    if uid:
        d['_uid3d'] = uid
    return d


def _sym_mats(items, rich):
    faces = v3.build_model([dict(i) for i in items], include_roof=False, rich=rich)
    return _sym_col.Counter(f['m'] for f in faces)


def test_sym_window_on_wall_matches_the_window_tool():
    for rich in (False, True):
        sym = _sym_room_items() + [_sym_fx('w_sh_30', 60, -12, 30, 24)]
        tool = _sym_room_items() + [{'type': 'window', 'id': 'w', 'x1': 60, 'y1': 0,
                                     'x2': 90, 'y2': 0, 'height': 36}]
        a, b = _sym_mats(sym, rich), _sym_mats(tool, rich)
        assert a == b, (rich, a, b)
        assert a['glass'] >= 1 and a['frame'] >= 1 and a['furniture'] == 0


def test_sym_door_on_wall_matches_the_door_tool():
    sym = _sym_room_items() + [_sym_fx('d_single_32', 20, -32, 32, 32)]   # wall line = bottom edge y=0
    tool = _sym_room_items() + [{'type': 'door', 'id': 'd', 'x': 20, 'y': 0, 'width': 32,
                                 'height': 80, 'rotation': 0, 'swing': 'left', 'direction': 'in'}]
    for rich in (False, True):
        a, b = _sym_mats(sym, rich), _sym_mats(tool, rich)
        assert a == b, (rich, a, b)
        assert a['door'] >= 1 and a['furniture'] == 0


def test_sym_window_symbol_cuts_the_wall():
    plain = _sym_mats(_sym_room_items(), False)
    cut = _sym_mats(_sym_room_items() + [_sym_fx('w_dh_30', 60, -12, 30, 24)], False)
    assert cut['wall_ext'] != plain['wall_ext']          # skin is re-sliced around the opening
    assert cut['glass'] == 1 and cut['frame'] > plain['frame']
    assert cut['shutter'] > 0                            # drawing shutter setting (louver) reaches it


def test_sym_off_wall_symbol_is_unchanged():
    items = _sym_room_items() + [_sym_fx('w_sh_30', 60, 60, 30, 24), _sym_fx('d_single_32', 150, 60, 32, 32)]
    m = _sym_mats(items, False)
    assert m['furniture'] > 0 and m['glass'] == 0 and m['shutter'] == 0
    assert m['wall_ext'] == _sym_mats(_sym_room_items(), False)['wall_ext']


def test_sym_closet_door_on_interior_wall_has_no_shutters():
    # x = 240 is the interior wall between the two rooms
    items = _sym_room_items() + [_sym_fx('d_bifold_48', 216, 40, 48, 12, 90.0)]
    m = _sym_mats(items, False)
    assert m['furniture'] == 0 and m['shutter'] == 0 and m['door'] > 0


def test_sym_uid_follows_the_symbol_for_picking():
    items = _sym_room_items() + [_sym_fx('w_sh_30', 60, -12, 30, 24, uid=77)]
    faces = v3.build_model([dict(i) for i in items], include_roof=False, rich=True)
    assert any(f.get('uid') == 77 and f.get('part') == 'opening' for f in faces)


def test_sym_plan_without_symbols_is_unchanged():
    items = [{'type': 'wall', 'id': 'w%d' % i, 'x1': a, 'y1': b, 'x2': c, 'y2': d,
              'wall_type': 'exterior_6'} for i, (a, b, c, d) in enumerate(
                  [(0, 0, 240, 0), (240, 0, 240, 144), (240, 144, 0, 144), (0, 144, 0, 0)])]
    items += [{'type': 'window', 'id': 'x', 'x1': 60, 'y1': 0, 'x2': 96, 'y2': 0, 'height': 36},
              {'type': 'door', 'id': 'y', 'x': 150, 'y': 144, 'width': 36, 'height': 80, 'rotation': 0}]
    # integ face output carries run-to-run ids, so compare against the no-symbol path directly
    assert v3._symbol_openings([dict(i) for i in items]) == []
    faces = v3.build_model([dict(i) for i in items], include_roof=False, rich=True)
    real = v3._symbol_openings
    v3._symbol_openings = lambda _items: []
    try:
        base = v3.build_model([dict(i) for i in items], include_roof=False, rich=True)
    finally:
        v3._symbol_openings = real
    assert len(faces) == len(base)



# --- Partition ends on an exterior wall's outside face wear the siding (Dec 13) ---

def _trim_rooms():
    # Two rooms side by side plus a third behind: partitions meet the outside walls.
    return [{'type': 'room', 'id': 'a', 'x': 0, 'y': 0, 'w': 192, 'h': 168},
            {'type': 'room', 'id': 'b', 'x': 192, 'y': 0, 'w': 240, 'h': 168},
            {'type': 'room', 'id': 'c', 'x': 0, 'y': 168, 'w': 432, 'h': 120}]


def _trim_caps_on_front(faces):
    """Wall faces on the front outside plane (y = -1.75) across the x = 192 joint."""
    return [f for f in faces if f['m'] in ('wall_ext', 'wall_int')
            and all(abs(p[1] + 1.75) < 0.05 for p in f['v'])
            and 188 < min(p[0] for p in f['v']) and max(p[0] for p in f['v']) < 196]


@pytest.mark.parametrize('rich', [False, True])
def test_trim_partition_ends_on_outside_face_get_siding(rich):
    faces = v3.build_model([dict(i) for i in _trim_rooms()], include_roof=False, rich=rich)
    caps = _trim_caps_on_front(faces)
    assert len(caps) >= 2
    assert all(f['m'] == 'wall_ext' for f in caps)


def test_trim_inside_partition_faces_stay_interior():
    faces = v3.build_model([dict(i) for i in _trim_rooms()], include_roof=False, rich=True)
    sides = [f for f in faces if f.get('part') == 'wall' and f['m'] in ('wall_int', 'wall_ext')
             and all(abs(abs(p[0] - 192) - 1.75) < 0.05 for p in f['v'])
             and min(p[1] for p in f['v']) > 4 and max(p[1] for p in f['v']) < 164]
    assert sides and all(f['m'] == 'wall_int' for f in sides)


def test_trim_single_room_unchanged():
    items = [{'type': 'room', 'id': 'r', 'x': 0, 'y': 0, 'w': 240, 'h': 144}]
    faces = v3.build_model(items, include_roof=False, rich=True)
    assert not any(f['m'] == 'wall_int' and f.get('side') == 'ext' for f in faces)
    assert sum(1 for f in faces if f['m'] == 'wall_ext' and f.get('side') == 'ext') > 0


# --- Siding on the whole outside of a wall a room only partly borders (Dec 14) ---

def test_siding_covers_the_exposed_part_of_a_partly_bordered_wall():
    items = [{'type': 'room', 'id': 'm', 'label': 'Main', 'x': -180, 'y': -144, 'w': 336, 'h': 480},
             {'type': 'room', 'id': 'p', 'label': 'Front Porch', 'x': -168, 'y': -264, 'w': 180, 'h': 120}]
    faces = v3.build_model([dict(i) for i in items], include_roof=False, rich=True)
    front = [f for f in faces if f['m'] in ('wall_int', 'wall_ext') and f.get('part') == 'wall'
             and all(abs(p[1] + 145.75) < 0.6 for p in f['v'])]
    beyond = [f for f in front if min(p[0] for p in f['v']) > 14]       # past the porch
    behind = [f for f in front if max(p[0] for p in f['v']) < 10
              and min(p[0] for p in f['v']) > -166]                        # inside the porch room
    assert beyond and all(f['m'] == 'wall_ext' for f in beyond)
    assert behind and all(f['m'] == 'wall_int' for f in behind)
    wide = [f for f in beyond if max(p[0] for p in f['v']) - min(p[0] for p in f['v']) > 8]
    assert wide and all(f.get('side') == 'ext' and f.get('ext_wall') for f in wide)
