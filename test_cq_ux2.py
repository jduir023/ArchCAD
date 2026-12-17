# -*- coding: utf-8 -*-
"""CQ UX2 (owner answers 2026-12-12): 3D rebuilds only on Save / Refresh 3D / open, drag ghost,
wall guard, structure controls, generic resize handles, GC 2 code rules."""
import math
import os
import shutil
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = ['samples/garage.acad', 'samples/house.acad', 'kyle2.acad',
           'owner-test-drawings/OWNER4-home.acad', 'owner-test-drawings/OWNER4-shed.acad']


def _app():
    from tests._offscreen import app as _make_app
    return _make_app()


def _dispose(w):
    """Close a window the way the app's event loop would (BUG-6f760a3-4): hide, stop the dxbc worker,
    close, deleteLater and flush DeferredDelete before the next test builds another MainWindow."""
    from tests._offscreen import dispose_window
    dispose_window(w)


def _win(tmp_path, rel='samples/garage.acad'):
    from mainwindow import MainWindow
    app = _app()
    dst = tmp_path / os.path.basename(rel)
    shutil.copyfile(os.path.join(HERE, rel), dst)
    w = MainWindow()
    t0 = w._canvas.transform()
    assert w._canvas.open_project(str(dst))
    app.processEvents()
    w._canvas.setTransform(t0)          # N8 zoom-to-fit on open; these tests drag at the start zoom
    return w


class _FakeView:
    def __init__(self, cam, w=800, h=500):
        self._cam = cam
        self._size = (w, h)

    def _wh(self):
        return self._size

    def ray_at(self, x, y):
        import viewer3d_denngl as vd
        return vd.DennGLWidget.ray_at(self, x, y)


@pytest.mark.parametrize('proj', ['persp', 'ortho'])
def test_ux2_1_screen_point_inverts_plan_point_on_z(proj):
    import edit3d
    cam = {'az': 0.85, 'el': 0.58, 'center': np.array((100.0, 50.0, 40.0)), 'dist': 900.0, 'proj': proj}
    v = _FakeView(cam)
    for (x, y, z) in [(0.0, 0.0, 0.0), (288.0, 0.0, 96.0), (150.0, 220.0, 40.0)]:
        s = edit3d.screen_point(v, x, y, z)
        assert s is not None
        back = edit3d.plan_point_on_z(v, s[0], s[1], z)
        assert back is not None and math.hypot(back[0] - x, back[1] - y) < 0.05, (s, back)


def test_ux2_1_plan_edit_marks_3d_stale_and_never_rebuilds(tmp_path, monkeypatch):
    w = _win(tmp_path)
    try:
        builds = []
        monkeypatch.setattr(w, '_prepare_3d_payload', lambda: builds.append(1))
        monkeypatch.setattr(w, '_build_3d_faces', lambda *a, **k: builds.append(2))

        class _Dlg:
            def isVisible(self):
                return True
        w._viewer3d_dialog = _Dlg()
        w._3d_stale = False
        w._sync_open_3d(reset=False)
        w._refresh_3d_from_plan(throttle=True)
        w._refresh_3d_from_plan(throttle=False)
        assert builds == [] and w._3d_is_stale()
        w._refresh_3d_now()                     # Refresh 3D: one real rebuild
        assert builds == [1]
    finally:
        w._viewer3d_dialog = None
        _dispose(w)


def test_ux2_1_save_rebuilds_a_stale_3d(tmp_path, monkeypatch):
    w = _win(tmp_path)
    try:
        calls = []
        monkeypatch.setattr(w, '_refresh_3d_now', lambda: calls.append('refresh'))
        monkeypatch.setattr(w._canvas, 'save_project', lambda *a, **k: True)

        class _Dlg:
            def isVisible(self):
                return True
        w._viewer3d_dialog = _Dlg()
        w._3d_stale = False
        w._act_save()
        assert calls == []                      # up to date: nothing to do
        w._mark_3d_stale()
        w._act_save()
        assert calls == ['refresh']
    finally:
        w._viewer3d_dialog = None
        _dispose(w)


def test_ux2_1_3d_drag_ticks_show_a_ghost_not_a_rebuild(tmp_path, monkeypatch):
    import edit3d
    from items import WallItem
    from PySide6.QtCore import QPointF
    w = _win(tmp_path)
    try:
        rebuilds = []
        monkeypatch.setattr(w, '_refresh_3d_from_plan',
                            lambda throttle=False, force=False: rebuilds.append(force))
        cam = {'az': 0.85, 'el': 0.58, 'center': np.array((144.0, 144.0, 40.0)), 'dist': 1200.0}
        view = _FakeView(cam)
        ctl = edit3d.Drag3DController(view)
        ctl.host = w
        shown = []

        class _G:
            def show(self, boxes):
                shown.append(list(boxes))

            def hide(self):
                shown.append('hide')
        ctl._ghost_w = _G()
        walls = [it for it in w._canvas.scene().items() if isinstance(it, WallItem)]
        right = max(walls, key=lambda x: min(edit3d.scene_line(x)[0], edit3d.scene_line(x)[2]))
        p0 = edit3d.screen_point(view, 288.0, 144.0, 48.0)
        st = {'item': right, 'kind': 'wall', 'press': p0, 'z': 48.0, 'editing': True, 'preview': None,
              'before': None, 'hosted_press': edit3d.scene_opening_states(w._canvas.scene()),
              'start_plan': (288.0, 144.0), 'fine': False}

        class _E:
            def __init__(self, p):
                self._p = QPointF(*p)

            def position(self):
                return self._p

            def modifiers(self):
                from PySide6.QtCore import Qt
                return Qt.KeyboardModifier.NoModifier
        for k in range(1, 6):
            ctl._preview(_E(edit3d.screen_point(view, 288.0 + 12.0 * k, 144.0, 48.0)), st)
        assert len(shown) == 5 and all(len(b) == 1 for b in shown)       # only the dragged wall
        assert rebuilds == []                                             # no rebuild per tick
        ctl._st = st
        ctl.on_release(_E(edit3d.screen_point(view, 348.0, 144.0, 48.0)))
        assert shown[-1] == 'hide'
        assert all(f is False for f in rebuilds)                          # release: stale only
        assert edit3d.structure_extent(w._canvas)[2] > 288.0              # the plan got the edit
    finally:
        _dispose(w)


# -- UX2-3: wall guard + structure controls ------------------------------------------------------

@pytest.mark.parametrize('rel', SAMPLES)
def test_ux2_3_no_drag_or_resize_deletes_shortens_or_hides_a_wall(tmp_path, rel):
    import edit3d
    from items import WallItem
    w = _win(tmp_path, rel)
    try:
        cv = w._canvas

        def walls():
            return [it for it in cv.scene().items() if isinstance(it, WallItem)]
        ids0 = sorted(str(x.item_id) for x in walls())
        lens0 = {str(x.item_id): edit3d._line_len(edit3d.scene_line(x)) for x in walls()}
        for wall in list(walls()):
            for d in (-5000.0, -60.0, 60.0, 5000.0):
                nx, ny = edit3d.wall_normal(wall)
                cmd = edit3d.commit_wall_move(cv, wall, nx * d, ny * d, walls())
                for x in walls():
                    L = edit3d._line_len(edit3d.scene_line(x))
                    assert L >= min(edit3d.MIN_WALL_IN, lens0[str(x.item_id)]) - 1e-6, (rel, d, L)
                    assert x.isVisible()
                assert sorted(str(x.item_id) for x in walls()) == ids0
                if cmd is not None:
                    cv._undo_stack.undo()
        edit3d.resize_structure(cv, new_length=1.0, new_width=1.0)      # absurd sizes are refused
        assert sorted(str(x.item_id) for x in walls()) == ids0
        assert all(edit3d._line_len(edit3d.scene_line(x)) > 0 for x in walls())
    finally:
        _dispose(w)


def test_ux2_3_dimensions_panel_values_and_one_undo_per_change(tmp_path):
    import edit3d
    w = _win(tmp_path)
    try:
        L, W, H = edit3d.structure_dims_ft(w)
        assert (round(L), round(W)) == (24, 24)
        n0 = w._canvas._undo_stack.count()
        cmds = edit3d.apply_structure_dims(w, 30.0, 26.0, H + 2.0)
        assert edit3d.structure_dims_ft(w)[:2] == (30.0, 26.0)
        assert math.isclose(edit3d.structure_dims_ft(w)[2], H + 2.0)
        assert w._canvas._undo_stack.count() - n0 == 3                 # length, width, height
        w._canvas._undo_stack.undo()
        assert math.isclose(edit3d.structure_dims_ft(w)[2], H)
        w._canvas._undo_stack.undo()
        w._canvas._undo_stack.undo()
        assert edit3d.structure_dims_ft(w)[:2] == (L, W)
    finally:
        _dispose(w)


def test_ux2_3_3d_dialog_gets_refresh_and_dims_panel(tmp_path):
    from PySide6.QtWidgets import QDialog, QVBoxLayout
    w = _win(tmp_path)
    try:
        dlg = QDialog()
        QVBoxLayout(dlg)
        w._viewer3d_dialog = dlg
        w._install_3d_refresh_ui(dlg)
        assert dlg._denncad_refresh_btn.text() == 'Refresh 3D'
        assert round(dlg._denncad_dims['L'].value()) == 24
        dlg._denncad_dims['L'].setValue(28.0)
        w._apply_3d_structure_dims()
        import edit3d
        assert edit3d.structure_dims_ft(w)[0] == 28.0
        assert w._3d_is_stale()                                        # plan changed, 3D waits
    finally:
        w._viewer3d_dialog = None
        _dispose(w)


# -- UX2-2: generic resize handles (2D and 3D) ----------------------------------------------------

class _Ev:
    def __init__(self, view_pt, shift=False):
        from PySide6.QtCore import QPointF
        self._p = QPointF(*view_pt)
        self._shift = shift

    def position(self):
        return self._p

    def button(self):
        from PySide6.QtCore import Qt
        return Qt.MouseButton.LeftButton

    def modifiers(self):
        from PySide6.QtCore import Qt
        return Qt.KeyboardModifier.ShiftModifier if self._shift else Qt.KeyboardModifier.NoModifier

    def accept(self):
        pass


def _place_fixture(w, ftype=None):
    from fixtures import FixtureItem, FIXTURE_SPECS
    ftype = ftype or next(iter(FIXTURE_SPECS))
    f = FixtureItem(ftype, 30.0, 20.0)
    f.setPos(500.0, 500.0)
    w._canvas.scene().addItem(f)
    return f


def test_ux2_2_every_placeable_family_has_handles_or_its_own(tmp_path):
    import resize_handles as RH
    from items import RoomItem, RoofItem, WallItem, DoorItem, WindowItem, ShapeItem, PostItem, JoistFillItem, LineItem
    from fixtures import FixtureItem, FIXTURE_SPECS
    fams = {RoomItem(48, 48): 'rect', RoofItem(48, 48): 'rect', ShapeItem(10, 10): 'rect',
            FixtureItem(next(iter(FIXTURE_SPECS))): 'rect', WallItem(0, 0, 100, 0): 'line',
            DoorItem(36, 80): 'width', WindowItem(36, 0, 36): 'width'}
    for it, fam in fams.items():
        assert RH.adapter_for(it).family == fam, type(it).__name__
    for it in (PostItem(), JoistFillItem(48, 48), LineItem(0, 0, 10, 0)):
        assert RH.adapter_for(it) is None and (hasattr(it, '_handle_points') or it.item_type == 'line')


def _drag_handle(w, a, idx, to_scene, shift=True):
    cv = w._canvas
    rh = cv._rh()
    hp = rh.handle_scene_points(a)[idx]
    vp = cv.mapFromScene(hp)
    assert rh.press(_Ev((vp.x(), vp.y()), shift))
    tp = cv.mapFromScene(*to_scene)
    rh.move(_Ev((tp.x(), tp.y()), shift))
    rh.release(_Ev((tp.x(), tp.y()), shift))


def test_ux2_2_2d_fixture_corner_resize_keeps_opposite_corner_and_undoes(tmp_path):
    import resize_handles as RH
    w = _win(tmp_path)
    try:
        f = _place_fixture(w)
        w._canvas.scene().clearSelection()
        f.setSelected(True)
        a = RH.adapter_for(f)
        tl = f.mapToScene(f.mapFromScene(f.mapToScene(0, 0)))
        n0 = w._canvas._undo_stack.count()
        _drag_handle(w, a, 4, (f.mapToScene(30, 20).x() + 12, f.mapToScene(30, 20).y() + 10))
        assert (round(f._w), round(f._h)) == (42, 30)
        assert (round(f.mapToScene(0, 0).x()), round(f.mapToScene(0, 0).y())) == (round(tl.x()), round(tl.y()))
        assert w._canvas._undo_stack.count() == n0 + 1
        w._canvas._undo_stack.undo()
        assert (round(f._w), round(f._h)) == (30, 20)
    finally:
        _dispose(w)


def test_ux2_2_min_size_and_door_width_and_wall_length(tmp_path):
    import resize_handles as RH
    from items import WallItem, DoorItem
    import edit3d
    w = _win(tmp_path)
    try:
        f = _place_fixture(w)
        a = RH.adapter_for(f)
        from PySide6.QtCore import QPointF
        a.resize(4, QPointF(-500, -500))                 # dragged past the far side
        assert f._w >= RH.MIN_IN['fixture'] and f._h >= RH.MIN_IN['fixture']
        doors = [it for it in w._canvas.scene().items() if isinstance(it, DoorItem)]
        walk = min(doors, key=lambda d: d.door_width)
        da = RH.adapter_for(walk)
        da.set_width(32.0)
        assert walk.door_width == 32.0 and walk.host_wall() is not None
        wall = [it for it in w._canvas.scene().items() if isinstance(it, WallItem)][0]
        la = RH.adapter_for(wall)
        x1, y1, x2, y2 = edit3d.scene_line(wall)
        la.resize(1, wall.mapFromScene(QPointF(x1, y1)))  # end dragged onto the start
        assert edit3d._line_len(edit3d.scene_line(wall)) >= edit3d.MIN_WALL_IN
    finally:
        _dispose(w)


def test_ux2_2_3d_resize_of_a_picked_item_is_one_undo_with_a_ghost(tmp_path, monkeypatch):
    import edit3d
    import resize_handles as RH
    w = _win(tmp_path)
    try:
        f = _place_fixture(w)
        monkeypatch.setattr(w, '_refresh_3d_from_plan', lambda throttle=False, force=False: None)
        cam = {'az': 0.85, 'el': 0.58, 'center': np.array((500.0, 500.0, 0.0)), 'dist': 900.0}
        view = _FakeView(cam)
        ctl = edit3d.Drag3DController(view)
        ctl.host = w
        shown = []

        class _G:
            def show(self, boxes):
                shown.append(len(boxes))

            def hide(self):
                pass
        ctl._ghost_w = _G()
        assert edit3d.editable_kind(f) == 'resize'
        corner = f.mapToScene(30, 20)
        st = {'item': f, 'kind': 'resize', 'press': (0, 0), 'z': 0.0, 'editing': True, 'preview': None,
              'before': None, 'rstate': RH.adapter_for(f).state(), 'hosted_press': None,
              'start_plan': (corner.x(), corner.y()), 'fine': True}
        tgt = edit3d.screen_point(view, corner.x() + 24.0, corner.y() + 6.0, 0.0)
        ctl._preview(_Ev(tgt, True), st)
        assert shown == [4]
        n0 = w._canvas._undo_stack.count()
        ctl._commit(_Ev(tgt, True), st)
        assert (round(f._w), round(f._h)) == (54, 26)
        assert w._canvas._undo_stack.count() == n0 + 1
        w._canvas._undo_stack.undo()
        assert (round(f._w), round(f._h)) == (30, 20)
    finally:
        _dispose(w)


# -- UX2b: edge markers, room select-first, UX2-4c -------------------------------------------------

class _FakeView2(_FakeView):
    def __init__(self, cam, w=800, h=500):
        super().__init__(cam, w, h)
        self.pick_res = {'hit': True, 'pos': (0.0, 0.0, 0.0)}

    def pick_at(self, x, y, emit=False):
        return self.pick_res


def _ctl(w, monkeypatch):
    import edit3d
    monkeypatch.setattr(w, '_refresh_3d_from_plan', lambda throttle=False, force=False: None)
    cam = {'az': 0.85, 'el': 0.58, 'center': np.array((144.0, 144.0, 40.0)), 'dist': 1200.0}
    view = _FakeView2(cam)
    ctl = edit3d.Drag3DController(view)
    ctl.host = w
    w._edit3d_on = True
    shown = []

    class _G:
        def show(self, boxes):
            shown.append(len(boxes))

        def hide(self):
            shown.append('hide')
    ctl._ghost_w = _G()
    return view, ctl, shown


def test_ux2b_edge_marker_drag_resizes_structure_through_resize_structure(tmp_path, monkeypatch):
    import edit3d
    w = _win(tmp_path)
    try:
        view, ctl, shown = _ctl(w, monkeypatch)
        x0, y0, x1, y1 = edit3d.structure_extent(w._canvas)
        pts = dict(edit3d.structure_marker_points(w, ctl._wall_h() / 2.0))
        assert set(pts) == {'x', 'y'}                               # a length and a width marker
        mx, my, mz = pts['x']
        sp = edit3d.screen_point(view, mx, my, mz)
        assert ctl.marker_at(sp[0] + 3, sp[1] - 2) == 'x'
        # 200 px off the length marker, on the side away from the width marker (since cq-walk10
        # the unmirrored world puts the south/width marker ~190 px right of it from this camera)
        sy = edit3d.screen_point(view, *pts['y'])
        away = -200 if sy[0] > sp[0] else 200
        assert ctl.marker_at(sp[0] + away, sp[1]) is None
        assert ctl.marker_at(sy[0], sy[1]) == 'y'
        n0 = w._canvas._undo_stack.count()
        assert ctl.on_press(_Ev(sp, True))
        tgt = edit3d.screen_point(view, mx + 48.0, my, mz)
        assert ctl.on_move(_Ev(tgt, True))
        assert shown and all(n == 4 for n in shown)                  # outline of the new footprint only
        assert ctl.on_release(_Ev(tgt, True))
        nx0, ny0, nx1, ny1 = edit3d.structure_extent(w._canvas)
        assert abs((nx1 - nx0) - ((x1 - x0) + 48.0)) < 1.0 and abs((ny1 - ny0) - (y1 - y0)) < 1.0
        assert w._canvas._undo_stack.count() == n0 + 1               # one undo step
        w._canvas._undo_stack.undo()
        assert abs(edit3d.structure_extent(w._canvas)[2] - x1) < 0.5
    finally:
        _dispose(w)


def test_ux2b_edge_markers_overlay_follows_the_edit_switch(tmp_path, monkeypatch):
    import edit3d
    from PySide6.QtWidgets import QWidget
    w = _win(tmp_path)
    try:
        parent = QWidget()
        parent.resize(800, 500)
        cam = {'az': 0.85, 'el': 0.58, 'center': np.array((144.0, 144.0, 40.0)), 'dist': 1200.0}
        view = _FakeView2(cam)
        view._canvas = parent
        ctl = edit3d.Drag3DController(view)
        ctl.host = w
        w._edit3d_on = False
        ctl.sync_markers()
        assert not ctl.markers().w.isVisibleTo(parent)
        w._edit3d_on = True
        ctl.sync_markers()
        assert ctl.markers().w.isVisibleTo(parent) and len(ctl.markers().screen_markers()) == 2
        img = ctl.markers().w.grab().toImage()
        assert any(img.pixelColor(x, y).alpha() > 0 for x in range(0, 800, 4) for y in range(0, 500, 4))
        w._edit3d_on = False
        ctl.sync_markers()
        assert not ctl.markers().w.isVisibleTo(parent)
        _dispose(parent)
    finally:
        _dispose(w)


def test_ux2b_plain_drag_on_a_room_orbits_until_it_is_selected(tmp_path, monkeypatch):
    import edit3d
    import resize_handles as RH
    from items import RoomItem
    w = _win(tmp_path)
    try:
        view, ctl, shown = _ctl(w, monkeypatch)
        room = RoomItem(96, 96)
        room.setPos(400.0, 400.0)
        w._canvas.scene().addItem(room)
        w._canvas.scene().clearSelection()
        monkeypatch.setattr(w, '_3d_item_for_pick', lambda res: room)
        p = edit3d.screen_point(view, 496.0, 496.0, 0.0)           # near the far corner
        q = edit3d.screen_point(view, 540.0, 540.0, 0.0)
        # unselected: a plain drag does not edit (the view orbits), nothing changes
        assert ctl.on_press(_Ev(p, False)) is False
        assert ctl.on_move(_Ev(q, False)) is False
        assert ctl.on_release(_Ev(q, False)) is False
        assert (room.rect().width(), room.rect().height()) == (96, 96) and not room.isSelected()
        # a click selects it
        assert ctl.on_press(_Ev(p, False)) is False
        assert ctl.on_release(_Ev(p, False)) is False
        assert room.isSelected()
        # now a drag resizes it, one undo step
        n0 = w._canvas._undo_stack.count()
        assert ctl.on_press(_Ev(p, True))
        assert ctl.on_move(_Ev(q, True))
        assert ctl.on_release(_Ev(q, True))
        assert room.rect().width() > 96 and w._canvas._undo_stack.count() == n0 + 1
    finally:
        _dispose(w)


# -- UX2-4a: house center-beam posts stay within IRC 2024 Table R602.7(2) ---------------------------

def test_ux2_4a_posts_tighten_to_the_table_rounded_down_and_code_check_flags_the_drawn_spacing():
    from code_tables import max_girder_span_in
    from code_checks_irc import takeoff_girder_groups
    from estimator import CodeChecker, EstimatorSettings, MaterialEstimator
    from code_tables import KY_DEFAULTS
    m = MaterialEstimator()
    # 3-ply 2x10, 32 ft table width: interpolated 7'-1" (85 in), posts at 7'-1" max, not 8 ft
    assert abs(max_girder_span_in(3, '2x10', 32.0) - 85.0) < 1e-6
    spec, sp, tw, note = m._house_girder(16.0, 8.0)
    assert (spec, sp, tw) == ('3-2x10', 7.08, 32.0) and 'Posts tightened from 8 ft to 7.08 ft' in note
    assert m._house_girder(16.0, 7.0)[1] == 7.0                 # already within the table: kept
    # no extrapolation: past 36 ft there is no table value (engineer it), spacing unchanged
    assert max_girder_span_in(3, '2x10', 40.0) is None
    assert m._house_girder(20.0, 8.0)[1] == 8.0 and 'no Table R602.7(2) value' in m._house_girder(20.0, 8.0)[3]
    # end to end: 32 x 60 ft crawl, posts = bays of at most 7.08 ft along the 60 ft beam
    room = [{'type': 'room', 'id': 'm', 'x': 0, 'y': 0, 'w': 384, 'h': 720, 'label': 'Main'}]
    kw = dict(foundation_type='footer_block', building_type='building', num_stories=1,
              post_spacing_x_ft=8, post_spacing_y_ft=8)
    rep = MaterialEstimator().run([dict(i) for i in room], EstimatorSettings(**kw))
    g = takeoff_girder_groups(rep.lines)
    assert [(x['plies'], x['size'], x['post_ft']) for x in g] == [(3, '2x10', 7.08)]
    posts = MaterialEstimator._grid_positions(720.0, 7.08 * 12.0, True)
    assert len(posts) == math.ceil(720.0 / (7.08 * 12.0)) + 1 == 10
    assert max(b - a for a, b in zip(posts, posts[1:])) <= 7.08 * 12.0 + 1e-6
    assert int(sum(ln.qty for ln in rep.lines if ln.description.startswith('PT 6x6 post'))) == 10
    rows = [i for i in CodeChecker().run([dict(i) for i in room], EstimatorSettings(**kw),
                                         KY_DEFAULTS.copy()).issues
            if i.element.startswith('Cantilever')]
    assert [(r.severity, r.provided) for r in rows] == [('ERROR', '8 ft between posts (drawn)')]
    assert 'use 7.08 ft' in rows[0].required and 'max 7\'-1"' in rows[0].required
    assert 'unbraced 2x8, 2x10 or 2x12 uses x0.70' in rows[0].check          # note only
    assert 'girder' not in (rows[0].check + rows[0].required).lower()
    # drawn spacing inside the table: no flag, an OK row
    ok = MaterialEstimator().run([dict(i) for i in room], EstimatorSettings(**dict(kw, post_spacing_x_ft=7, post_spacing_y_ft=7)))
    rows7 = [i for i in CodeChecker().run([dict(i) for i in room], EstimatorSettings(**dict(kw, post_spacing_x_ft=7, post_spacing_y_ft=7)),
                                          KY_DEFAULTS.copy()).issues if i.element.startswith('Cantilever')]
    assert [r.severity for r in rows7] == ['OK']


def test_ux2_4a_kyle2_is_flagged_and_its_posts_are_at_the_table_spacing(tmp_path):
    import json
    from code_checks_irc import takeoff_girder_groups
    from code_tables import KY_DEFAULTS
    from estimator import CodeChecker, EstimatorSettings, MaterialEstimator
    with open(os.path.join(HERE, 'kyle2.acad'), encoding='utf-8') as fh:
        items = json.load(fh)['items']
    kw = dict(foundation_type='footer_block', building_type='building', num_stories=2, include_roof=True)
    rep = MaterialEstimator().run([dict(i) for i in items], EstimatorSettings(**kw))
    g = takeoff_girder_groups(rep.lines)
    assert [x['post_ft'] for x in g] == [7.58, 7.33, 7.33, 7.58]       # 27.4 ft: 7'-7"; 30 ft: 7'-4"
    rows = [i for i in CodeChecker().run([dict(i) for i in items], EstimatorSettings(**kw),
                                         KY_DEFAULTS.copy()).issues if i.element.startswith('Cantilever')]
    # UX1-fix: the tightened-spacing ERROR no longer skips the floors-above check (2-story kyle2).
    assert rows and all(r.severity in ('ERROR', 'WARN') for r in rows)
    assert any(r.severity == 'ERROR' for r in rows)
    assert any(r.severity == 'WARN' and 'second floor' in r.required for r in rows)
