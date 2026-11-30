"""Offscreen 3D drag-edit tests: synthetic picks, plan, Estimate, undo, save."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
if not os.environ.get('DENNCAD_SHADER_CACHE_DIR', '').strip():
    os.environ['DENNCAD_SHADER_CACHE_DIR'] = str(
        Path(__file__).resolve().parent / '_iso_work' / 'edit3d-iso')
from d3d_shader_cache import isolate_qt_caches
isolate_qt_caches()

from PyQt6.QtWidgets import QApplication

import edit3d
from items import WallItem, DoorItem


def _app():
    return QApplication.instance() or QApplication([])


def _win():
    import mainwindow as mw
    return mw.MainWindow()


def _close(win, app):
    try:
        win._denncad_exiting = True
        win.close()
    except Exception:
        pass
    app.processEvents()


def _plan(win):
    """L of two exterior walls and a door on the first wall."""
    sc = win._canvas.scene()
    a = WallItem(0, 0, 192, 0, 'exterior_6')
    b = WallItem(192, 0, 192, 192, 'exterior_6')
    sc.addItem(a)
    sc.addItem(b)
    door = DoorItem(36, 80)
    sc.addItem(door)
    door.bind_to_wall(a, 48.0)
    door.apply_host_pose()
    return a, b, door


def _est_hash(win):
    win._act_calculate_materials()
    r = win._estimator_report
    text = r.to_csv() if r is not None else ''
    return hashlib.sha256(text.encode()).hexdigest()


def test_opening_slide_updates_plan_estimate_undo_and_roundtrip(tmp_path):
    app = _app()
    win = _win()
    try:
        wall, _other, door = _plan(win)
        app.processEvents()
        assert abs(float(door.offset_in) - 48.0) < 1e-6
        h0 = _est_hash(win)
        idx0 = win._canvas._undo_stack.index()
        # Point 24 in further along the wall (toward +x).
        new_off = edit3d.opening_slide_offset(door, wall, 48.0 + 24.0, 0.0)
        cmd = edit3d.commit_opening_slide(win._canvas, door, new_off)
        app.processEvents()
        assert cmd is not None
        assert float(door.offset_in) > 48.0 + 1.0
        slid = float(door.offset_in)
        # Sliding a door along its host does not change material quantities,
        # so the takeoff hash may stay the same. The undo signal still fired.
        h1 = _est_hash(win)
        assert win._canvas._undo_stack.index() == idx0 + 1
        win._canvas._undo_stack.undo()
        app.processEvents()
        assert abs(float(door.offset_in) - 48.0) < 1e-6
        assert _est_hash(win) == h0
        win._canvas._undo_stack.redo()
        app.processEvents()
        assert abs(float(door.offset_in) - slid) < 1e-6
        path = Path(tmp_path) / 'slide.acad'
        win._canvas.project_path = str(path)
        win._canvas.save_project()
        win._canvas._undo_stack.setClean()
        _close(win, app)
        win2 = _win()
        try:
            assert win2._canvas.open_project(str(path))
            doors = [it for it in win2._canvas.scene().items()
                     if type(it).__name__ == 'DoorItem']
            assert len(doors) == 1
            assert abs(float(doors[0].offset_in) - slid) < 1e-6
        finally:
            _close(win2, app)
    finally:
        _close(win, app)


def test_wall_perp_move_follows_connected_ends_and_undo(tmp_path):
    app = _app()
    win = _win()
    try:
        a, b, door = _plan(win)
        app.processEvents()
        # Wall A is along +X; normal is (0, 1) (or 0, -1). Move +24 in Y.
        h0 = _est_hash(win)
        old_a = edit3d.scene_line(a)
        old_b = edit3d.scene_line(b)
        off0 = float(door.offset_in)
        idx0 = win._canvas._undo_stack.index()
        cmd = edit3d.commit_wall_move(
            win._canvas, a, 0.0, 24.0, [a, b], fine=True)
        app.processEvents()
        assert cmd is not None
        new_a = edit3d.scene_line(a)
        new_b = edit3d.scene_line(b)
        # A translated in Y by 24 (fine snap is 1 in).
        assert abs((new_a[1] - old_a[1]) - 24.0) < 1e-6
        assert abs((new_a[3] - old_a[3]) - 24.0) < 1e-6
        # Connected end of B (192, 0) followed to (192, 24); far end stays.
        assert abs(new_b[1] - (old_b[1] + 24.0)) < 0.6 or abs(new_b[3] - (old_b[3] + 24.0)) < 0.6
        # One end of B still near (192, 192).
        ends = [(new_b[0], new_b[1]), (new_b[2], new_b[3])]
        assert any(abs(x - 192.0) < 0.6 and abs(y - 192.0) < 0.6 for x, y in ends)
        # Hosted door rode along (offset unchanged).
        assert abs(float(door.offset_in) - off0) < 1e-6
        h1 = _est_hash(win)
        assert h1 != h0
        assert win._canvas._undo_stack.index() == idx0 + 1
        win._canvas._undo_stack.undo()
        app.processEvents()
        assert edit3d.scene_line(a) == old_a
        assert edit3d.scene_line(b) == old_b
        assert _est_hash(win) == h0
        win._canvas._undo_stack.redo()
        app.processEvents()
        assert abs(edit3d.scene_line(a)[1] - new_a[1]) < 1e-6
        path = Path(tmp_path) / 'wallmove.acad'
        win._canvas.project_path = str(path)
        win._canvas.save_project()
        _close(win, app)
        win2 = _win()
        try:
            assert win2._canvas.open_project(str(path))
            walls = [it for it in win2._canvas.scene().items()
                     if type(it).__name__ == 'WallItem']
            ys = sorted(edit3d.scene_line(w)[1] for w in walls)
            # One wall now sits at y=24.
            assert any(abs(y - 24.0) < 0.6 for y in ys)
        finally:
            _close(win2, app)
    finally:
        _close(win, app)


def test_no_move_and_cancel_keep_takeoff_bytes(tmp_path):
    app = _app()
    win = _win()
    try:
        a, b, door = _plan(win)
        app.processEvents()
        path = Path(tmp_path) / 'nomove.acad'
        win._canvas.project_path = str(path)
        win._canvas.save_project()
        raw = path.read_bytes()
        h0 = _est_hash(win)
        idx0 = win._canvas._undo_stack.index()
        # Zero delta: no command.
        assert edit3d.commit_wall_move(win._canvas, a, 0.0, 0.0, [a, b]) is None
        assert edit3d.commit_opening_slide(win._canvas, door, float(door.offset_in)) is None
        # Preview then cancel (restore).
        before = door.host_state()
        edit3d.preview_opening_slide(door, a, 80.0, 0.0, before)
        door.restore_host_state(before)
        prev = edit3d.preview_wall_move(a, 0.0, 24.0, [a, b], win._canvas, fine=True)
        if prev:
            edit3d.revert_wall_lines(prev)
        app.processEvents()
        assert win._canvas._undo_stack.index() == idx0
        win._canvas.save_project()
        assert path.read_bytes() == raw
        assert _est_hash(win) == h0
    finally:
        _close(win, app)


def test_resolver_maps_opening_and_wall_parts():
    app = _app()
    win = _win()
    try:
        a, _b, door = _plan(win)
        # Force uid map the same way the 3D path does.
        win._scene_dicts_for_3d(uids=True)
        wall_uid = next(u for u, it in win._3d_uid_items.items() if it is a)
        door_uid = next(u for u, it in win._3d_uid_items.items() if it is door)
        assert win._3d_item_for_pick({'hit': True, 'uid': wall_uid, 'part': 'wall'}) is a
        assert win._3d_item_for_pick({'hit': True, 'uid': door_uid, 'part': 'opening'}) is door
        assert win._3d_item_for_pick({'hit': True, 'uid': wall_uid, 'part': 'ground'}) is None
        assert win._3d_item_for_pick({'hit': False, 'uid': wall_uid, 'part': 'wall'}) is None
        assert edit3d.editable_kind(a) == 'wall'
        assert edit3d.editable_kind(door) == 'opening'
    finally:
        _close(win, app)

def test_esc_cancels_armed_or_live_drag_without_a_command():
    """Esc on an armed or live drag restores state and pushes nothing."""
    app = _app()
    win = _win()
    try:
        a, b, door = _plan(win)
        app.processEvents()
        idx0 = win._canvas._undo_stack.index()
        old_a = edit3d.scene_line(a)
        off0 = float(door.offset_in)

        class _Host:
            def __init__(self, win, walls):
                self._canvas = win._canvas
                self._walls = walls
            def _3d_item_for_pick(self, res):
                return res.get('_item')
            def _refresh_3d_from_plan(self, throttle=False):
                pass

        class _E:
            def __init__(self, x, y, item):
                self._x, self._y, self._item = x, y, item
            def position(self):
                class P:
                    def __init__(self, x, y):
                        self._x, self._y = x, y
                    def x(self):
                        return self._x
                    def y(self):
                        return self._y
                return P(self._x, self._y)
            def button(self):
                from PyQt6.QtCore import Qt
                return Qt.MouseButton.LeftButton
            def modifiers(self):
                from PyQt6.QtCore import Qt
                return Qt.KeyboardModifier.NoModifier

        class _View:
            _walk = False
            _cam = {'az': 0.8, 'el': 0.5, 'dist': 800, 'center': (96, 96, 48),
                    'scale': 1.0, 'panx': 0.0, 'pany': 0.0, 'fov': 1.0}
            def pick_at(self, x, y, emit=True):
                return {'hit': True, 'uid': 1, 'part': 'wall',
                        'pos': (96.0, 0.0, 48.0), '_item': a}
            def width(self):
                return 800
            def height(self):
                return 600

        view = _View()
        ctl = edit3d.Drag3DController(view)
        ctl.bind_host(_Host(win, [a, b]))
        # Armed, not yet past the deadzone: Esc must still be eaten.
        assert ctl.on_press(_E(10, 10, a))
        assert ctl.cancel() is True
        assert ctl._st is None
        assert win._canvas._undo_stack.index() == idx0
        assert edit3d.scene_line(a) == old_a

        # Live wall preview, then Esc: geometry restored, no command.
        assert ctl.on_press(_E(10, 10, a))
        # Bypass pick/ray: start a preview directly, then cancel.
        ctl._st['editing'] = True
        ctl._st['start_plan'] = (96.0, 0.0)
        ctl._st['preview'] = edit3d.preview_wall_move(
            a, 0.0, 24.0, [a, b], win._canvas, fine=True)
        assert ctl._st['preview']
        assert edit3d.scene_line(a) != old_a
        assert ctl.cancel() is True
        assert edit3d.scene_line(a) == old_a
        assert win._canvas._undo_stack.index() == idx0
        assert abs(float(door.offset_in) - off0) < 1e-6
    finally:
        _close(win, app)


def _opening_dicts(win):
    out = []
    for d in win._scene_dicts_for_3d():
        if d.get('type') in ('door', 'window'):
            out.append(tuple(sorted((k, repr(v)) for k, v in d.items())))
    return sorted(out)


def _pose_err(op):
    from wall_hosting import hosted_pose
    w = op.host_wall()
    p = hosted_pose(op._host_obj(), w.host_geom(), op._host_flip)
    return abs(op.pos().x() - p['x']) + abs(op.pos().y() - p['y'])


def test_wall_move_undo_redo_reposes_hosted_openings_and_3d():
    """Undo / redo of a 3D wall move puts hosted openings back exactly (2D
    pose and the dicts the 3D model is built from) and refreshes 3D."""
    app = _app()
    win = _win()
    calls = []
    try:
        a, b, door = _plan(win)
        app.processEvents()
        win._refresh_3d_from_plan = (
            lambda throttle=False: calls.append(_opening_dicts(win)))
        pos0 = (door.pos().x(), door.pos().y())
        off0 = float(door.offset_in)
        dicts0 = _opening_dicts(win)
        cmd = edit3d.commit_wall_move(win._canvas, a, 0.0, 24.0, [a, b], fine=True)
        app.processEvents()
        assert cmd is not None
        pos1 = (door.pos().x(), door.pos().y())
        dicts1 = _opening_dicts(win)
        assert abs(abs(pos1[1] - pos0[1]) - 24.0) < 1e-6
        assert dicts1 != dicts0
        win._canvas._undo_stack.undo()   # the 2D stack, not the 3D shortcut
        app.processEvents()
        assert (door.pos().x(), door.pos().y()) == pos0
        assert float(door.offset_in) == off0
        assert _pose_err(door) < 1e-6
        assert _opening_dicts(win) == dicts0
        assert calls and calls[-1] == dicts0, 'undo did not refresh 3D'
        n = len(calls)
        win._canvas._undo_stack.redo()
        app.processEvents()
        assert (door.pos().x(), door.pos().y()) == pos1
        assert _pose_err(door) < 1e-6
        assert _opening_dicts(win) == dicts1
        assert len(calls) == n + 1 and calls[-1] == dicts1, 'redo did not refresh 3D'
    finally:
        _close(win, app)


def test_garage_wall_move_undo_restores_every_opening_exactly():
    """Garage_30x40 openings sit up to ~1 in off their computed pose; undoing
    a wall move must restore each one's saved pos, not a recomputed one."""
    root = Path(__file__).resolve().parent
    app = _app()
    win = _win()
    try:
        assert win._canvas.open_project(str(root / 'Garage_30x40.acad'))
        app.processEvents()
        walls = [it for it in win._canvas.scene().items() if isinstance(it, WallItem)]
        win._refresh_3d_from_plan = lambda throttle=False: None
        for wall in walls:
            if not wall.hosted_openings():
                continue
            dicts0 = _opening_dicts(win)
            cmd = edit3d.commit_wall_move(
                win._canvas, wall, 0.0, 24.0, walls, fine=True)
            if cmd is None:
                cmd = edit3d.commit_wall_move(
                    win._canvas, wall, 24.0, 0.0, walls, fine=True)
            assert cmd is not None
            app.processEvents()
            dicts1 = _opening_dicts(win)
            win._canvas._undo_stack.undo()
            app.processEvents()
            assert _opening_dicts(win) == dicts0, wall.item_id
            win._canvas._undo_stack.redo()
            app.processEvents()
            assert _opening_dicts(win) == dicts1, wall.item_id
            for op in wall.hosted_openings():
                assert _pose_err(op) < 1e-6
            win._canvas._undo_stack.undo()
            app.processEvents()
            assert _opening_dicts(win) == dicts0, wall.item_id
    finally:
        _close(win, app)
