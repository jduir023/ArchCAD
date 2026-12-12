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
