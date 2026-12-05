"""3D Phase 1c (owner t818u/t819u): deck hue neutral, framing-ghost kinds, sub-floor view option,
2-top/1-bottom plates. View-only; takeoffs untouched."""
import os, sys, json, dataclasses
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import viewer3d as v3
import pbr_materials
import scene3d
from estimator import MaterialEstimator
import test_takeoff_accuracy as T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _items(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return json.load(f)['items']


def test_hue_neutral_only_for_deck_kinds():
    src = open(os.path.join(ROOT, 'pbr_materials.py'), encoding='utf-8').read()
    assert 'DECK_HUE_NEUTRAL' in src and "'hue_neutral'" in src
    glsl = open(os.path.join(ROOT, 'shaders', 'pbr.frag.glsl'), encoding='utf-8').read()
    assert 'u_hue_neutral' in glsl


def test_subfloor_default_installed_and_toggle():
    for stg in ('seq_walls', 'seq_sheath', 'furnished'):
        r = v3._STAGE_RANK.get(stg, 4)
        assert v3._stage_allows('floor', r, False)                # default unchanged
        assert v3._stage_allows('floor', r, False, True)
        assert not v3._stage_allows('floor', r, False, False)
        assert not v3._stage_allows('floor', r, True, False)      # ghost does not bring it back
    # other materials ignore the option
    assert v3._stage_allows('stud', v3._STAGE_RANK['seq_walls'], False, False)
    assert v3._stage_allows('joist', v3._STAGE_RANK['seq_floor'], False, False)


def test_subfloor_in_scene_and_geometry_keys():
    items = _items('test_data/deck_samples/deck-wood.acad')
    faces = v3.build_model(items, foundation='crawl', rich=True, stories=1)
    f = {'stage': 'seq_walls', 'framing': True, 'subfloor': True, 'style': 'shaded', 'fixtures': True}
    on = scene3d.build_scene(faces, {'az': 0.6, 'el': 0.6}, 'exterior', dict(f))
    off = scene3d.build_scene(faces, {'az': 0.6, 'el': 0.6}, 'exterior', dict(f, subfloor=False))
    kinds = lambda sc: [m.material for m in sc.meshes if str(m.material).startswith('floorwood')]
    assert kinds(on) and not kinds(off)
    for fn in ('viewer3d_denngl.py', 'viewer3d_quick.py'):
        assert "f.get('subfloor', True)" in open(os.path.join(ROOT, fn), encoding='utf-8').read()


def test_house_walls_two_top_one_bottom_plate_in_3d():
    items = _items('test_data/wren-test-house-20261127.acad')
    faces = v3.build_model(items, foundation='crawl', rich=True, stories=1)
    parts = {}
    for x in faces:
        if x['m'] == 'plate':
            parts[x.get('part')] = parts.get(x.get('part'), 0) + 1
    assert parts.get('sill_plate') and parts.get('top_plate_lo') and parts.get('top_plate_hi')
    # every framing stage and the ghost keep plates
    for stg in ('seq_walls', 'seq_roofframe'):
        assert v3._stage_allows('plate', v3._STAGE_RANK[stg], False)
    assert v3._stage_allows('plate', v3._STAGE_RANK['seq_exterior'], True)


def test_takeoff_plates_one_bottom_two_top():
    items = _items('Garage_30x40.acad')
    s = dataclasses.replace(T._settings(T._sections(False)), plate_count=2)
    rep = MaterialEstimator().run([dict(i) for i in items], s)
    d = [l.description for l in rep.lines]
    assert any('bottom plate' in x for x in d) and any('top plate' in x for x in d) and any('cap plate' in x for x in d)
    assert sum('bottom plate' in x for x in d) <= sum('top plate' in x for x in d)


def _parts(faces, mat='plate'):
    out = {}
    for x in faces:
        if x['m'] == mat:
            out[x.get('part')] = out.get(x.get('part'), 0) + 1
    return out


def test_3d_top_plates_follow_plate_count():
    items = _items('Garage_30x40.acad')
    dflt = v3.build_model(items, foundation='crawl', rich=True, stories=1)
    two = v3.build_model(items, foundation='crawl', rich=True, stories=1, plate_count=2)
    one = v3.build_model(items, foundation='crawl', rich=True, stories=1, plate_count=1)
    assert _parts(dflt) == _parts(two)                         # default stays 2 top + 1 bottom
    assert _parts(two).get('top_plate_hi') and _parts(two).get('sill_plate')
    p1 = _parts(one)
    assert p1.get('top_plate_lo') and p1.get('sill_plate')
    assert not p1.get('top_plate_hi') and not p1.get('top_plate_lap')
    # the module setting is restored after each build
    assert v3._PLATE_COUNT == 2
    # a single plate lets the studs run 1.5 in taller
    top = lambda fs: max(p[2] for x in fs if x['m'] == 'stud' for p in x['v'])
    assert abs((top(one) - top(two)) - 1.5) < 1e-6
    # pole barns ignore it
    assert v3.build_model(items, structure='pole', plate_count=1) is not None


def test_framed_floor_gets_real_subfloor_slab_on_joists():
    items = _items('Garage_30x40.acad')
    crawl = v3.build_model(items, foundation='crawl', rich=True, stories=1)
    slab = v3.build_model(items, foundation='slab', rich=True, stories=1)
    def zs(fs, mat):
        return [p[2] for x in fs if x['m'] == mat for p in x['v']]
    # crawl: sub-floor is a 3/4 slab whose top is the old floor level; joists end under it
    assert abs(min(zs(crawl, 'floor')) - (-v3.SUBFLOOR_IN)) < 1e-6 and max(zs(crawl, 'floor')) == 0.0
    assert abs(max(zs(crawl, 'joist')) - (-v3.SUBFLOOR_IN)) < 1e-6
    # slab on grade: unchanged flat floor, no joists
    assert set(zs(slab, 'floor')) == {0.0} and not zs(slab, 'joist')


def test_joists_show_in_floor_framing_stage_and_with_ghost():
    items = _items('Garage_30x40.acad')
    faces = v3.build_model(items, foundation='crawl', rich=True, stories=1)
    def n(stage, **kw):
        f = {'stage': stage, 'framing': True, 'subfloor': True, 'fixtures': True, 'style': 'shaded'}
        f.update(kw)
        sc = scene3d.build_scene(faces, {'az': 0.6, 'el': 0.6}, 'exterior', f)
        return [m.material for m in sc.meshes]
    assert any('lumber' in str(m) for m in n('seq_floor'))
    assert not any(str(m).startswith('floorwood') for m in n('seq_floor'))
    assert any(str(m).startswith('floorwood') for m in n('seq_walls'))
    assert not any(str(m).startswith('floorwood') for m in n('seq_walls', subfloor=False))


def test_roof_edit_writes_roof_page_with_one_undo_step():
    """The write-back method on stand-in Roof-page widgets (no main window, no caches touched)."""
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QComboBox, QSpinBox
    from PySide6.QtGui import QUndoStack
    import mainwindow as mw
    app = QApplication.instance() or QApplication([])
    pitch = QComboBox()
    pitch.addItems(['3/12', '4/12', '5/12', '6/12', '8/12', '12/12'])
    pitch.setCurrentText('4/12')
    oh = QSpinBox()
    oh.setRange(12, 96)
    oh.setValue(18)
    stack = QUndoStack()
    me = SimpleNamespace(_est_pitch=pitch, _est_rafter_overhang=oh,
                         _canvas=SimpleNamespace(_undo_stack=stack))
    edit = lambda **kw: mw.MainWindow._est_set_roof_edit(me, **kw)
    assert edit(pitch=6, overhang_in=24)
    assert (pitch.currentText(), oh.value()) == ('6/12', 24)
    assert stack.count() == 1                                  # one undo step for both values
    assert not edit(pitch=6, overhang_in=24)                   # no change, no step
    assert not edit(pitch=7)                                   # not a Roof-page choice
    assert stack.count() == 1
    stack.undo()
    assert (pitch.currentText(), oh.value()) == ('4/12', 18)
    stack.redo()
    assert (pitch.currentText(), oh.value()) == ('6/12', 24)
    assert edit(overhang_in=1000) and oh.value() == 96         # clamps to the spin box limit


def _roof_host(edit_on=True, rows_hidden=False):
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QComboBox, QSpinBox, QWidget
    from PySide6.QtGui import QUndoStack
    import mainwindow as mw
    QApplication.instance() or QApplication([])
    pitch = QComboBox()
    pitch.addItems(['3/12', '4/12', '5/12', '6/12', '8/12', '12/12'])
    pitch.setCurrentText('4/12')
    oh = QSpinBox()
    oh.setRange(12, 96)
    oh.setValue(18)
    holder = QWidget()                       # rows are children, as on the Roof page
    prow, orow = QWidget(holder), QWidget(holder)
    if rows_hidden:
        prow.hide(); orow.hide()
    stack = QUndoStack()
    host = SimpleNamespace(_holder=holder, _est_pitch=pitch, _est_rafter_overhang=oh, _est_pitch_row=prow,
                           _est_overhang_row=orow, _canvas=SimpleNamespace(_undo_stack=stack),
                           _edit3d_on=edit_on, _edit3d_kinds={'wall', 'opening'}, _edit3d_fine=False,
                           _3d_item_for_pick=lambda res: None)
    host._est_set_roof_edit = lambda **kw: mw.MainWindow._est_set_roof_edit(host, **kw)
    return host, stack


def test_roof_properties_dialog_applies_one_undo_step():
    host, stack = _roof_host()
    assert v3.roof_edit_available(host)
    dlg = v3.roof_properties_dialog(None, host)
    assert dlg._pitch.currentText() == '4/12' and dlg._overhang.value() == 18
    dlg._pitch.setCurrentText('8/12')
    dlg._overhang.setValue(30)
    dlg._buttons.accepted.emit()
    assert (host._est_pitch.currentText(), host._est_rafter_overhang.value()) == ('8/12', 30)
    assert stack.count() == 1
    stack.undo()
    assert (host._est_pitch.currentText(), host._est_rafter_overhang.value()) == ('4/12', 18)
    # cancel changes nothing
    dlg2 = v3.roof_properties_dialog(None, host)
    dlg2._pitch.setCurrentText('12/12')
    dlg2._buttons.rejected.emit()
    assert host._est_pitch.currentText() == '4/12' and stack.count() == 1
    # hidden Roof-page rows (pole barn, no roof) mean no roof edit
    assert not v3.roof_edit_available(_roof_host(rows_hidden=True)[0])


def _menu_texts(host, part='roof', hit=True):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    faces = v3.build_model(_items('Garage_30x40.acad'))
    d = v3.Viewer3DDialog(faces, renderer='classic', load_qml=False)
    d.renderer_kind = 'quick'
    d._view._edit_host = host
    res = {'hit': hit, 'uid': -1000, 'part': part, 'material': 'shingle'}
    menu = d._build_menu(None, res)
    texts = []
    def walk(m):
        for a in m.actions():
            texts.append(a.text())
            if a.menu() is not None:
                walk(a.menu())
    walk(menu)
    return texts


def test_roof_menu_item_only_when_edit_on_and_roof_picked():
    host, _ = _roof_host(edit_on=True)
    assert 'Roof properties...' in _menu_texts(host)
    assert 'Roof properties...' not in _menu_texts(host, part='wall')
    assert 'Roof properties...' not in _menu_texts(host, hit=False)
    off, _ = _roof_host(edit_on=False)
    assert 'Roof properties...' not in _menu_texts(off)
    hidden, _ = _roof_host(rows_hidden=True)
    assert 'Roof properties...' not in _menu_texts(hidden)

# ---- Phase 2 slice 2: selection tint, floor and stair edit -----------------------------------
def test_selection_tint_is_view_only_and_scoped():
    faces = v3.build_model(_items('Garage_30x40.acad'), foundation='crawl', rich=True, stories=1)
    f = {'stage': 'furnished', 'framing': True, 'subfloor': True, 'style': 'shaded', 'fixtures': True}
    cam = {'az': 0.6, 'el': 0.6}
    base = scene3d.build_scene(faces, cam, 'exterior', dict(f))
    sel = scene3d.build_scene(faces, cam, 'exterior', dict(f, sel_mats=v3.sel_tint_for('roof')))
    tinted = [m for m in sel.meshes if str(m.material).endswith('|sel')]
    assert tinted and all(m.part in ('roof', 'ridge') for m in tinted)
    assert not [m for m in base.meshes if str(m.material).endswith('|sel')]
    # same geometry, same count; only the roof materials differ and glow
    assert len(base.meshes) == len(sel.meshes)
    spec = sel.materials[tinted[0].material]
    assert max(spec.emissive) > 0 and spec.key.endswith('|sel')
    plain = base.materials[str(tinted[0].material)[:-4]]
    assert spec.base == plain.base and spec.albedo == plain.albedo
    floor = scene3d.build_scene(faces, cam, 'exterior', dict(f, sel_mats=v3.sel_tint_for('floor')))
    assert any(m.part in v3.FLOOR_PICK_PARTS for m in floor.meshes if str(m.material).endswith('|sel'))
    assert not any(m.part in ('roof', 'wall') for m in floor.meshes if str(m.material).endswith('|sel'))


def _floor_host():
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QComboBox, QDoubleSpinBox, QWidget
    from PySide6.QtGui import QUndoStack
    import mainwindow as mw
    QApplication.instance() or QApplication([])
    fs = QComboBox()
    for t, v in (('2x10', '2x10'), ('2x10 @ 12', '2x10_12'), ('2x12', '2x12'), ('TJI', 'tji')):
        fs.addItem(t, v)
    crawl = QDoubleSpinBox(); crawl.setRange(18, 72); crawl.setDecimals(0); crawl.setValue(30)
    js = QComboBox(); js.addItems(['2x6', '2x8', '2x10', '2x12']); js.setCurrentText('2x10')
    holder = QWidget()
    frow, crow, jrow = QWidget(holder), QWidget(holder), QWidget(holder)
    jrow.hide()
    fdn = QComboBox(); fdn.addItem('Footer & CMU Block')
    stack = QUndoStack()
    host = SimpleNamespace(_holder=holder, _est_floor_system=fs, _est_crawl_ht=crawl, _est_joist_sz=js,
                           _est_floor_system_row=frow, _est_crawl_row=crow, _est_joist_sz_row=jrow,
                           _est_foundation=fdn, _canvas=SimpleNamespace(_undo_stack=stack))
    host._est_set_floor_edit = lambda **kw: mw.MainWindow._est_set_floor_edit(host, **kw)
    return host, stack


def test_floor_edit_writes_materials_with_one_undo_step():
    host, stack = _floor_host()
    assert v3.floor_edit_available(host)
    dlg = v3.floor_properties_dialog(None, host)
    assert set(dlg._fields) == {'fs', 'crawl'}                 # deck joist size row is hidden here
    dlg._fields['fs'].setCurrentIndex(dlg._fields['fs'].findData('2x12'))
    dlg._fields['crawl'].setValue(42)
    dlg._buttons.accepted.emit()
    assert host._est_floor_system.currentData() == '2x12' and host._est_crawl_ht.value() == 42
    assert stack.count() == 1
    stack.undo()
    assert host._est_floor_system.currentData() == '2x10' and host._est_crawl_ht.value() == 30
    stack.redo()
    assert host._est_floor_system.currentData() == '2x12'
    assert not host._est_set_floor_edit(floor_system='2x12')   # no change, no step
    assert not host._est_set_floor_edit(floor_system='nope')
    assert stack.count() == 1
    host._est_foundation.clear(); host._est_foundation.addItem('Concrete Pad (Slab)')
    assert not v3.floor_edit_available(host)                   # slab on grade: no floor framing to edit


def test_stair_edit_door_access_and_fixture_one_undo_step():
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QUndoStack
    import mainwindow as mw
    QApplication.instance() or QApplication([])
    stack = QUndoStack()
    door = SimpleNamespace(access={'access': 'stairs', 'stair_dir': 'out', 'stair_n': 0, 'stair_tread': 0.0,
                                   'stair_w': 0.0, 'stair_stringers': 0, 'access_h': 0.0})
    calls = []
    host = SimpleNamespace(_canvas=SimpleNamespace(_undo_stack=stack))
    def apply(item, ch, label):
        old = dict(item.access)
        item.access.update(ch)
        stack.push(mw._PropCmd(label, lambda: item.access.update(ch), lambda: (item.access.clear(), item.access.update(old))))
        calls.append(label)
        return True
    host._door_access_apply = apply
    host._fix_set_size = lambda it, w, h: mw.MainWindow._fix_set_size(host, it, w, h)
    assert v3.stair_pick_item(host, door, 'door_access') is door
    assert v3.stair_pick_item(host, door, 'fixture') is None
    door.access['stair_dir'] = 'none'
    assert v3.stair_pick_item(host, door, 'door_access') is None
    door.access['stair_dir'] = 'out'
    dlg = v3.stairs_properties_dialog(None, host, door, 'door_access')
    dlg._fields['n'].setValue(6); dlg._fields['w'].setValue(48); dlg._fields['tread'].setValue(11)
    dlg._buttons.accepted.emit()
    assert (door.access['stair_n'], door.access['stair_w'], door.access['stair_tread']) == (6, 48.0, 11.0)
    assert calls == ['Edit stairs'] and stack.count() == 1
    stack.undo()
    assert (door.access['stair_n'], door.access['stair_w']) == (0, 0.0)
    # stair fixture: width / length through one undo step
    class Fx:
        _ftype = 'stairs_straight'; _w = 36.0; _h = 96.0
        def prepareGeometryChange(self): pass
        def _update_transform_origin(self): pass
        def update(self): pass
    fx = Fx()
    assert v3.stair_pick_item(host, fx, 'fixture') is fx
    d2 = v3.stairs_properties_dialog(None, host, fx, 'fixture')
    d2._fields['w'].setValue(42); d2._fields['l'].setValue(120)
    d2._buttons.accepted.emit()
    assert (fx._w, fx._h) == (42.0, 120.0) and stack.count() == 2 - 1   # redo branch dropped by the new push
    stack.undo()
    assert (fx._w, fx._h) == (36.0, 96.0)


def test_access_faces_carry_door_uid():
    from tests.test_cq_door_access import _build
    faces = _build({'_uid3d': 77})
    acc = [x for x in faces if x.get('part') == 'door_access']
    assert acc and all(x.get('uid') == 77 for x in acc)
    noid = [x for x in _build() if x.get('part') == 'door_access']
    assert noid and all(x.get('uid') in (None, -1) for x in noid)
