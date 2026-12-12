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


def _win(tmp_path, rel='samples/garage.acad'):
    from mainwindow import MainWindow
    app = _app()
    dst = tmp_path / os.path.basename(rel)
    shutil.copyfile(os.path.join(HERE, rel), dst)
    w = MainWindow()
    assert w._canvas.open_project(str(dst))
    app.processEvents()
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
        w.close()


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
        w.close()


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
        w.close()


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
        w.close()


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
        w.close()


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
        w.close()
