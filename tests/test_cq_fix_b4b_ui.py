"""CQ-21 Batch 4b, Batch 1 partials:
CP-UI-001 a builder edit makes a preset-plan item the builder's own;
CQ-07 unknown child types inside a group survive open/save/ungroup;
CQ-08 silent catch-alls in the save/open/estimate/3D paths are logged."""
import ast
import json
import logging
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOUSE = os.path.join(ROOT, 'test_data', 'wren-test-house-20261127.acad')


def _window():
    from PySide6.QtWidgets import QApplication
    import mainwindow
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return mainwindow.MainWindow()


@pytest.fixture
def quiet(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    import canvas
    for name in ('critical', 'warning', 'information'):
        monkeypatch.setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, 'question', staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    monkeypatch.setattr(canvas, 'remember_file_dir', lambda p: None)


def _tagged(scene):
    return [it for it in scene.items() if getattr(it, '_preset_plan', False)]


# ── CP-UI-001 ────────────────────────────────────────────────────────────────
def test_edited_preset_items_survive_the_next_preset_load():
    from PySide6.QtCore import QPointF
    from canvas import _MoveCmd, _PropCmd
    from items import WallItem, RoomItem
    w = _window()
    scene = w._canvas.scene()
    stack = w._canvas._undo_stack
    assert w._load_preset_by_label('House 2BR/1BA - 24x40')
    assert _tagged(scene)                         # the preset's own pushes keep tags
    wall = next(it for it in _tagged(scene) if isinstance(it, WallItem))
    room = next(it for it in _tagged(scene) if isinstance(it, RoomItem))
    old = wall.pos()
    wall.setPos(old + QPointF(12, 0))
    stack.push(_MoveCmd([(wall, old, wall.pos())]))          # builder drags a wall
    old_label, new_label = room.label, 'Den'
    room.label = new_label
    stack.push(_PropCmd('Rename room', lambda it=room: setattr(it, 'label', new_label),
                        lambda it=room: setattr(it, 'label', old_label)))
    assert not wall._preset_plan and not room._preset_plan
    assert w._load_preset_by_label('House 2BR/1BA - 24x40')
    items = set(scene.items())
    assert wall in items and room in items                     # kept, not wiped
    assert room.label == 'Den'
    assert _tagged(scene) and wall not in _tagged(scene)


def test_estimator_sheet_sync_keeps_preset_tags():
    from PySide6.QtCore import QPointF
    from canvas import _MoveCmd, _AddCmd
    w = _window()
    scene = w._canvas.scene()
    assert w._load_preset_by_label('House 2BR/1BA - 24x40')
    it = _tagged(scene)[0]
    old = it.pos()
    it.setPos(old + QPointF(6, 0))
    w._est_push_keep_tags(_MoveCmd([(it, old, it.pos())]))
    assert it._preset_plan
    # Adds and deletes never count as edits.
    w._canvas._undo_stack.push(_AddCmd(scene, it))
    assert it._preset_plan


def test_editing_a_wall_releases_its_hosted_openings():
    from canvas import clear_preset_tags
    from items import WallItem, DoorItem
    w = _window()
    scene = w._canvas.scene()
    assert w._load_preset_by_label('House 2BR/1BA - 24x40')
    hosted = [(o, o.wall_id) for o in _tagged(scene)
              if isinstance(o, DoorItem) and getattr(o, 'wall_id', None)]
    if not hosted:
        pytest.skip('preset has no hosted door')
    door, wid = hosted[0]
    wall = next(x for x in scene.items() if isinstance(x, WallItem) and x.item_id == wid)
    assert clear_preset_tags([wall]) >= 1
    assert not door._preset_plan


# ── CQ-07 ────────────────────────────────────────────────────────────────────
def _house_with_group(tmp_path):
    d = json.load(open(HOUSE, encoding='utf-8'))
    known = next(i for i in d['items'] if i.get('type') == 'text') if any(
        i.get('type') == 'text' for i in d['items']) else None
    ghost = {'type': 'hologram', 'id': 'h9', 'glow': 7, 'layer_idx': 0}
    kids = [ghost]
    if known is not None:
        d['items'].remove(known)
        kids.insert(0, known)
    d['items'].append({'type': 'group', 'id': 'g1', 'x': 0.0, 'y': 0.0,
                       'layer_idx': 0, 'children': kids})
    p = tmp_path / 'g.acad'
    p.write_text(json.dumps(d, indent=2), encoding='utf-8')
    return p, ghost


def _group_dict(path):
    out = json.load(open(path, encoding='utf-8'))
    return next((i for i in out['items'] if i.get('type') == 'group'), None), out


def test_unknown_group_child_survives_resave(tmp_path, quiet):
    p, ghost = _house_with_group(tmp_path)
    w = _window()
    assert w._canvas.open_project(str(p))
    assert w._canvas.save_project()
    g, _out = _group_dict(p)
    assert g is not None and ghost in g['children']


def test_unknown_group_child_survives_ungroup_and_undo(tmp_path, quiet):
    from items import GroupItem
    p, ghost = _house_with_group(tmp_path)
    w = _window()
    cv = w._canvas
    assert cv.open_project(str(p))
    g = next(it for it in cv.scene().items() if isinstance(it, GroupItem))
    cv.scene().clearSelection()
    g.setSelected(True)
    cv.ungroup_selected()
    assert cv.save_project()
    grp, out = _group_dict(p)
    assert grp is None and ghost in out['items']
    cv._undo_stack.undo()                          # group back, ghost inside it once
    assert cv.save_project()
    grp, out = _group_dict(p)
    assert grp is not None and ghost in grp['children'] and ghost not in out['items']


# ── CQ-08 ────────────────────────────────────────────────────────────────────
def test_note_swallowed_logs_with_traceback_and_rate_limits(caplog):
    import crash_log
    crash_log._swallowed.pop('t.site', None)
    caplog.set_level(logging.WARNING, logger='denncad')
    for _ in range(5):
        try:
            raise ValueError('boom')
        except Exception:
            crash_log.note_swallowed('t.site')
    recs = [r for r in caplog.records if r.name == 'denncad.swallowed' and 't.site' in r.getMessage()]
    assert len(recs) == 3 and recs[0].exc_info and recs[0].exc_info[0] is ValueError
    assert crash_log._swallowed['t.site'] == 5


def test_note_swallowed_never_raises(monkeypatch):
    import crash_log
    class Broken(dict):
        def get(self, *a):
            raise RuntimeError('broken counter')
    monkeypatch.setattr(crash_log, '_swallowed', Broken())
    crash_log.note_swallowed('t.raise')            # no exception escapes


SCOPE = {
    'canvas.py': None, 'project_io.py': None, 'viewer3d.py': None, 'edit3d.py': None,
    'mainwindow.py': re.compile(
        r'save|open|load|est|calc|material|3d|viewer|payload|project|takeoff|preset|'
        r'report|foundation|roof|deck', re.I),
}


def _silent(tree, name_re):
    out = []

    def walk(node, stack):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                walk(ch, stack + [ch.name])
                continue
            if isinstance(ch, ast.ExceptHandler):
                t = ch.type
                if t is None or (isinstance(t, ast.Name) and t.id in ('Exception', 'BaseException')):
                    nodes = [n for b in ch.body for n in ast.walk(b)]
                    if not any(isinstance(n, (ast.Raise, ast.Call)) for n in nodes):
                        if name_re is None or any(name_re.search(s) for s in stack):
                            out.append((ch.lineno, '.'.join(stack)))
            walk(ch, stack)
    walk(tree, [])
    return out


@pytest.mark.parametrize('fname', sorted(SCOPE))
def test_no_silent_catch_alls_in_save_open_estimate_3d(fname):
    src = open(os.path.join(ROOT, fname), encoding='utf-8').read()
    assert _silent(ast.parse(src), SCOPE[fname]) == []
