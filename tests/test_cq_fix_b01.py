"""CQ-21 Batch 1: safe save/open, file versions, saved project settings,
undoable preset reload and layer edits, crash log.

Old files must open with the takeoff they always had (no new keys = today's
defaults); the app-level 25-file identity gate lives outside the suite."""
import json
import logging
import os
import shutil
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import project_io
from project_settings import ProjectSettings

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOUSE = os.path.join(ROOT, 'test_data', 'wren-test-house-20261127.acad')
FINISHES = os.path.join(ROOT, 'test_data', 'finishes-3d.acad')
PS_KEYS = ('roof_pitch', 'floor_system', 'crawl_space_ht_in', 'plate_count', 'joist_size')


# ── helpers ──────────────────────────────────────────────────────────────────
def _window():
    from PySide6.QtWidgets import QApplication
    import mainwindow
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return mainwindow.MainWindow()


@pytest.fixture
def quiet(monkeypatch):
    """Record dialogs instead of showing them; never write last_file_dir."""
    from PySide6.QtWidgets import QMessageBox
    import canvas
    seen = {'critical': [], 'question': [], 'answer': QMessageBox.StandardButton.No}
    monkeypatch.setattr(QMessageBox, 'critical', staticmethod(
        lambda *a, **k: seen['critical'].append(a[2] if len(a) > 2 else '') or QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, 'warning', staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, 'information', staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok))
    monkeypatch.setattr(QMessageBox, 'question', staticmethod(
        lambda *a, **k: seen['question'].append(a[2] if len(a) > 2 else '') or seen['answer']))
    monkeypatch.setattr(canvas, 'remember_file_dir', lambda p: None)
    return seen


def _copy(src, tmp_path, name='p.acad'):
    dst = tmp_path / name
    shutil.copyfile(src, dst)
    return dst


def _takeoff(w):
    w._act_calculate_materials()
    return [(l.category, l.description, l.qty, l.unit, l.notes)
            for l in w._estimator_report.lines]


def _cad_count(w):
    return sum(1 for it in w._canvas.scene().items() if hasattr(it, 'to_dict'))


def _load(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


# ── project_io: atomic save ─────────────────────────────────────────────────
def test_atomic_write_matches_legacy_bytes_and_keeps_bak(tmp_path):
    data = {'version': 3, 'items': [{'type': 'wall', 'x': 1.5}], 'name': 'Ünïcode'}
    legacy = tmp_path / 'legacy.acad'
    with open(legacy, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)
    p = tmp_path / 'new.acad'
    project_io.atomic_write_json(p, data)
    assert p.read_bytes() == legacy.read_bytes()
    assert not os.path.exists(project_io.backup_path(p))      # nothing to back up yet
    first = p.read_bytes()
    project_io.atomic_write_json(p, dict(data, version=4))
    assert open(project_io.backup_path(p), 'rb').read() == first
    assert sorted(os.listdir(tmp_path)) == ['legacy.acad', 'new.acad', 'new.acad.bak']


def test_atomic_write_lock_leaves_original_and_no_temp(tmp_path, monkeypatch):
    p = tmp_path / 'locked.acad'
    p.write_text('{"version": 3}', encoding='utf-8')
    before = p.read_bytes()

    def locked(src, dst):
        if str(dst) == str(p):
            raise PermissionError(32, 'The process cannot access the file')
        return real(src, dst)
    real = os.replace
    monkeypatch.setattr(project_io.os, 'replace', locked)
    monkeypatch.setattr(project_io.time, 'sleep', lambda s: None)
    with pytest.raises(project_io.ProjectSaveError) as ei:
        project_io.atomic_write_json(p, {'version': 3, 'items': []})
    assert 'locked' in str(ei.value) and 'not changed' in str(ei.value)
    assert p.read_bytes() == before
    assert not [n for n in os.listdir(tmp_path) if n.endswith('.tmp')]


def test_atomic_write_disk_error_and_bad_data_never_truncate(tmp_path, monkeypatch):
    p = tmp_path / 'x.acad'
    p.write_text('{"version": 3, "items": []}', encoding='utf-8')
    before = p.read_bytes()
    with pytest.raises(TypeError):
        project_io.atomic_write_json(p, {'bad': object()})
    assert p.read_bytes() == before

    def full(fd):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(project_io.os, 'fsync', full)
    with pytest.raises(project_io.ProjectSaveError):
        project_io.atomic_write_json(p, {'version': 3, 'items': [1, 2, 3]})
    assert p.read_bytes() == before
    assert not [n for n in os.listdir(tmp_path) if n.endswith('.tmp')]


# ── project_io: read + versions ─────────────────────────────────────────────
def test_read_project_json_rejects_damaged_files(tmp_path):
    cases = {'trunc.acad': '{"version": 3, "items": [', 'list.acad': '[1, 2]',
             'items.acad': '{"items": {"a": 1}}', 'layers.acad': '{"layers": 5}'}
    for name, text in cases.items():
        p = tmp_path / name
        p.write_text(text, encoding='utf-8')
        with pytest.raises(project_io.ProjectOpenError) as ei:
            project_io.read_project_json(p)
        assert name in str(ei.value)
    p = tmp_path / 'bin.acad'
    p.write_bytes(b'\xff\xfe\x00garbage')
    with pytest.raises(project_io.ProjectOpenError):
        project_io.read_project_json(p)


def test_migration_chain_and_newer_files():
    old = {'items': [], 'extra': 1}
    r = project_io.migrate(dict(old))
    assert (r.from_version, r.newer, r.steps) == (1, False, ['1->2', '2->3'])
    assert r.data == old                                   # no field dropped or rewritten
    r = project_io.migrate({'version': 3, 'items': []})
    assert (r.newer, r.steps) == (False, [])
    r = project_io.migrate({'version': 7, 'items': [], 'future': {'a': 1}})
    assert r.newer and r.from_version == 7 and r.data['future'] == {'a': 1}
    assert project_io.file_version({'version': 'junk'}) == 1
    assert set(project_io.MIGRATIONS) == set(range(1, project_io.CURRENT_VERSION))


# ── save: one write, estimator block included ───────────────────────────────
def test_save_is_one_atomic_write_with_estimator_block(tmp_path, quiet, monkeypatch):
    w = _window()
    p = _copy(HOUSE, tmp_path)
    assert w._canvas.open_project(str(p))
    calls = []
    real = project_io.atomic_write_json
    monkeypatch.setattr(project_io, 'atomic_write_json',
                        lambda path, data, **k: calls.append(str(path)) or real(path, data, **k))
    monkeypatch.setattr(w, '_est_write_settings_to_file',
                        lambda *a: pytest.fail('save must not rewrite the file a second time'))
    assert w._canvas.save_project()
    assert calls == [str(p)]
    d = _load(p)
    assert d['version'] == project_io.CURRENT_VERSION and 'estimator' in d
    assert d['estimator']['concrete_supply'] == w._est_concrete_supply_value()
    assert os.path.exists(project_io.backup_path(p))


def test_save_failure_keeps_file_drawing_and_dirty_flag(tmp_path, quiet, monkeypatch):
    w = _window()
    p = _copy(HOUSE, tmp_path)
    assert w._canvas.open_project(str(p))
    w._est_set_roof_edit(pitch=8)                      # one undo step: drawing is dirty
    assert not w._canvas._undo_stack.isClean()
    before = p.read_bytes()
    n = _cad_count(w)
    monkeypatch.setattr(project_io.time, 'sleep', lambda s: None)
    real = os.replace
    monkeypatch.setattr(project_io.os, 'replace', lambda s, d: (
        (_ for _ in ()).throw(PermissionError(32, 'locked')) if str(d) == str(p) else real(s, d)))
    assert w._canvas.save_project() is False
    assert quiet['critical'] and 'locked' in quiet['critical'][-1]
    assert p.read_bytes() == before
    assert _cad_count(w) == n and not w._canvas._undo_stack.isClean()


# cq-fix-integ (ruling 2026-12-06 11:44 CT, b4b wins): an old file opens with
# the 0671be9 roof boxes (all off) and B2's house roof rule never runs on open
# or reopen, so the re-saved file (which now carries building_type) reopens in
# the same state: same roof boxes, same takeoff, and save adds no roof field.
def _roof_boxes(w):
    return (w._est_chk_roof.isChecked(), w._est_chk_roofing.isChecked(),
            w._est_chk_roof_extras.isChecked())


def _saved_est(p):
    import json
    return json.loads(p.read_text(encoding='utf-8')).get('estimator') or {}


def test_save_reopen_round_trip_is_stable(tmp_path, quiet):
    p = _copy(HOUSE, tmp_path)
    w = _window()
    assert w._canvas.open_project(str(p))
    # Owner 12:53 (option a): an old house file opens with B2's house roof
    # boxes; the roof field equals the House default, so it is not written.
    assert _roof_boxes(w) == (True, True, False)
    t1 = _takeoff(w)
    assert w._canvas.save_project()
    first = p.read_bytes()
    assert 'include_roof' not in _saved_est(p)
    w2 = _window()
    assert w2._canvas.open_project(str(p))
    assert _roof_boxes(w2) == (True, True, False)
    assert _takeoff(w2) == t1
    assert w2._canvas.save_project()
    assert p.read_bytes() == first


# ── open: damaged files never touch the open drawing ────────────────────────
def test_damaged_open_keeps_drawing_and_save_target(tmp_path, quiet):
    w = _window()
    good = _copy(HOUSE, tmp_path, 'good.acad')
    assert w._canvas.open_project(str(good))
    n = _cad_count(w)
    bad_json = tmp_path / 'bad.acad'
    bad_json.write_text('{"version": 3, "items": [', encoding='utf-8')
    d = _load(HOUSE)
    room = next(i for i in d['items'] if i.get('type') == 'room')
    room.pop('id')                                     # items.py RoomItem.from_dict KeyError
    bad_item = tmp_path / 'bad-item.acad'
    bad_item.write_text(json.dumps(d), encoding='utf-8')
    for bad in (bad_json, bad_item):
        assert w._canvas.open_project(str(bad)) is False
        assert _cad_count(w) == n
        assert w._canvas.project_path == str(good)
        assert 'not changed' in quiet['critical'][-1]
    assert 'bad-item.acad' in quiet['critical'][-1] and 'room' in quiet['critical'][-1]


def test_late_open_failure_restores_previous_drawing(tmp_path, quiet, monkeypatch):
    w = _window()
    good = _copy(HOUSE, tmp_path, 'good.acad')
    assert w._canvas.open_project(str(good))
    before = {id(it) for it in w._canvas.scene().items() if hasattr(it, 'to_dict')}
    layers = [dict(l) for l in w._canvas.get_layers()]
    other = _copy(FINISHES, tmp_path, 'other.acad')
    monkeypatch.setattr(w._canvas, 'bind_openings_in_place',
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError('boom')))
    assert w._canvas.open_project(str(other)) is False
    after = {id(it) for it in w._canvas.scene().items() if hasattr(it, 'to_dict')}
    assert after == before
    assert w._canvas.get_layers() == layers and w._canvas.project_path == str(good)


# ── versions: newer files read-only, unknown data round-trips ───────────────
def test_unknown_items_and_blocks_survive_resave(tmp_path, quiet):
    d = _load(HOUSE)
    d['items'].append({'type': 'hologram', 'id': 'h1', 'glow': 3, 'layer_idx': 0})
    d['future_block'] = {'keep': True}
    d.setdefault('estimator', {})['future_est_key'] = 42
    p = tmp_path / 'u.acad'
    p.write_text(json.dumps(d, indent=2), encoding='utf-8')
    w = _window()
    assert w._canvas.open_project(str(p))
    assert w._canvas.save_project()
    out = _load(p)
    assert {'type': 'hologram', 'id': 'h1', 'glow': 3, 'layer_idx': 0} in out['items']
    assert out['future_block'] == {'keep': True}
    assert out['estimator']['future_est_key'] == 42


def test_newer_file_opens_read_only_and_never_overwrites(tmp_path, quiet, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    import canvas
    d = _load(HOUSE)
    d['version'] = project_io.CURRENT_VERSION + 1
    d['from_the_future'] = [1, 2]
    p = tmp_path / 'newer.acad'
    p.write_text(json.dumps(d, indent=2), encoding='utf-8')
    original = p.read_bytes()
    w = _window()
    quiet['answer'] = QMessageBox.StandardButton.No
    assert w._canvas.open_project(str(p)) is False and w._canvas.project_path is None
    quiet['answer'] = QMessageBox.StandardButton.Yes
    assert w._canvas.open_project(str(p)) and w._canvas._read_only
    monkeypatch.setattr(canvas, 'choose_file_path', lambda *a, **k: str(p))
    assert w._canvas.save_project() is False           # same name refused
    assert p.read_bytes() == original
    copy_path = tmp_path / 'copy.acad'
    monkeypatch.setattr(canvas, 'choose_file_path', lambda *a, **k: str(copy_path))
    assert w._canvas.save_project()
    assert p.read_bytes() == original and not w._canvas._read_only
    out = _load(copy_path)
    assert out['version'] == project_io.CURRENT_VERSION and out['from_the_future'] == [1, 2]


# ── project settings (CQ-02) ────────────────────────────────────────────────
def _set_ps(w, pitch='8/12', floor='2x12_12', crawl=42.0, plates='Single (1)', joist='2x12'):
    w._est_pitch.setCurrentText(pitch)
    w._est_pick_data(w._est_floor_system, floor)
    w._est_crawl_ht.setValue(crawl)
    w._est_plates.setCurrentText(plates)
    w._est_joist_sz.setCurrentText(joist)


def test_project_settings_defaults_match_fresh_window():
    w = _window()
    assert w._project_settings() == ProjectSettings()


def test_project_settings_saved_and_read_by_estimator_and_3d(tmp_path, quiet, monkeypatch):
    p = _copy(HOUSE, tmp_path)
    w = _window()
    assert w._canvas.open_project(str(p))
    _set_ps(w)
    assert w._canvas.save_project()
    est = _load(p)['estimator']
    assert {k: est[k] for k in PS_KEYS} == {
        'roof_pitch': 8, 'floor_system': '2x12_12', 'crawl_space_ht_in': 42.0,
        'plate_count': 1, 'joist_size': '2x12'}
    w2 = _window()
    assert w2._canvas.open_project(str(p))
    ps = w2._project_settings()
    assert ps == ProjectSettings(8, '2x12_12', 42.0, 1, '2x12')
    s = w2._build_est_settings()
    assert (s.roof_pitch, s.crawl_space_ht_in, s.plate_count, s.joist_size) == (8, 42.0, 1, '2x12')
    assert s.floor_system == w2._est_floor_system_value()
    import viewer3d
    got = {}
    monkeypatch.setattr(viewer3d, 'build_model', lambda *a, **k: got.update(k) or [])
    w2._build_3d_faces()
    assert got['roof_pitch'] == 8 and got['plate_count'] == 1
    assert got['floor_system'] == w2._est_floor_system_value()


def test_old_file_resets_leftovers_and_stays_key_free(tmp_path, quiet):
    p = _copy(HOUSE, tmp_path)
    assert not set(PS_KEYS) & set(_load(HOUSE).get('estimator') or {})
    fresh = _window()
    assert fresh._canvas.open_project(str(p))
    t_fresh = _takeoff(fresh)
    w = _window()
    _set_ps(w)                                         # leftovers from another project
    assert w._canvas.open_project(str(p))
    assert w._project_settings() == ProjectSettings()
    assert _takeoff(w) == t_fresh
    assert w._canvas.save_project()
    assert not set(PS_KEYS) & set(_load(p)['estimator'])


def test_bad_project_setting_values_fall_back_with_warning():
    ps, present, warns = ProjectSettings.from_estimator_block(
        {'roof_pitch': 7, 'plate_count': True, 'crawl_space_ht_in': '36', 'joist_size': '2x12'})
    assert ps == ProjectSettings(crawl_space_ht_in=36.0, joist_size='2x12')
    assert present == {'roof_pitch', 'plate_count', 'crawl_space_ht_in', 'joist_size'}
    assert len(warns) == 2


@pytest.mark.parametrize('src', [HOUSE, FINISHES])
def test_old_file_takeoff_identical_after_resave(tmp_path, quiet, src):
    p = _copy(src, tmp_path)
    w = _window()
    assert w._canvas.open_project(str(p))
    t1 = _takeoff(w)
    assert w._canvas.save_project()
    assert 'include_roof' not in _saved_est(p)        # cq-fix-integ ruling
    w2 = _window()
    assert w2._canvas.open_project(str(p))
    assert _roof_boxes(w2) == _roof_boxes(w)            # same state on reopen
    assert _takeoff(w2) == t1


# ── undo: presets, layers, Materials labels ─────────────────────────────────
def test_preset_replace_is_one_undo_step():
    w = _window()
    assert w._load_preset_by_label('House 2BR/1BA - 24x40')
    scene = w._canvas.scene()
    first = [it for it in scene.items() if getattr(it, '_preset_plan', False)]
    assert first
    n = w._remove_preset_plan_items()
    assert n and not any(getattr(it, '_preset_plan', False) for it in scene.items())
    assert w._canvas._undo_stack.undoText().startswith('Replace preset plan')
    w._canvas._undo_stack.undo()
    assert {id(it) for it in scene.items() if getattr(it, '_preset_plan', False)} == {id(it) for it in first}


def test_preset_reload_goes_through_undo():
    w = _window()
    assert w._load_preset_by_label('House 2BR/1BA - 24x40')
    stack = w._canvas._undo_stack
    assert w._load_preset_by_label('House 2BR/1BA - 24x40')
    texts = [stack.text(i) for i in range(stack.count())]
    assert any(t.startswith('Replace preset plan') for t in texts)


def test_layer_edits_are_undoable_and_mark_changed():
    w = _window()
    c = w._canvas
    stack = c._undo_stack
    stack.setClean()
    idx = c.add_layer('Framing')
    assert not stack.isClean() and c.get_layers()[idx]['name'] == 'Framing'
    c.rename_layer(idx, 'Framing 2')
    c.set_layer_visible(idx, False)
    c.set_layer_locked(idx, True)
    assert [stack.text(i) for i in range(stack.count())][-4:] == [
        'Add layer', 'Rename layer', 'Hide layer', 'Lock layer']
    from items import WallItem
    wall = WallItem(0, 0, 120, 0, 'exterior_6')
    wall._layer_idx = idx
    c.scene().addItem(wall)
    c.delete_layer(idx)
    assert wall._layer_idx == 0 and len(c.get_layers()) == 1
    stack.undo()                                       # delete
    assert wall._layer_idx == idx and c.get_layers()[idx]['locked']
    for _ in range(4):
        stack.undo()
    assert len(c.get_layers()) == 1 and stack.isClean()
    for _ in range(5):
        stack.redo()
    assert wall._layer_idx == 0 and len(c.get_layers()) == 1


def test_materials_edits_are_labelled():
    w = _window()
    assert w._est_set_roof_edit(pitch=8)
    assert w._canvas._undo_stack.undoText() == 'Materials: Edit roof'
    assert w._est_set_floor_edit(crawl_ht=42)
    assert w._canvas._undo_stack.undoText() == 'Materials: Edit floor'


# ── crash net (CQ-08) ───────────────────────────────────────────────────────
def test_crash_log_hook_writes_traceback_without_dialog(tmp_path, monkeypatch):
    import crash_log
    monkeypatch.setenv('DENNCAD_LOG_DIR', str(tmp_path / 'logs'))
    monkeypatch.setattr(crash_log, '_state', dict(crash_log._state, handler=None, installed=False))
    shown = []
    monkeypatch.setattr(crash_log, 'show_error_dialog', lambda *a, **k: shown.append(a))
    crash_log.setup_logging()
    h = crash_log._state['handler']
    try:
        try:
            raise ValueError('kaboom 123')
        except ValueError:
            crash_log._excepthook(*sys.exc_info())
        crash_log._qt_message_handler(None, None, 'qt says hi')
        logging.getLogger('mainwindow').warning('module warning lands too')
        h.flush()
        text = (tmp_path / 'logs' / 'denncad.log').read_text(encoding='utf-8')
        assert 'ValueError: kaboom 123' in text and 'Traceback' in text
        assert 'qt says hi' in text and 'module warning lands too' in text
        assert shown and 'kaboom 123' in shown[0][1]
        assert crash_log._dialogs_enabled() is False   # never a modal box under pytest
    finally:
        logging.getLogger().removeHandler(h)
        h.close()


def test_main_installs_crash_handlers():
    src = open(os.path.join(ROOT, 'main.py'), encoding='utf-8').read()
    assert 'crash_log.install_crash_handlers()' in src
    assert src.index('isolate_qt_caches()') < src.index('crash_log.install_crash_handlers()')

# ── Wren gate 6 follow-ups (real OS locks, one-step preset reload, dialogs) ─
_WIN = sys.platform == 'win32'


def _win_lock(path, share):
    """Hold ``path`` the way another program would: CreateFileW with ``share``
    (0 = exclusive read+write; 1 = FILE_SHARE_READ, no write/delete)."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    access = 0x80000000 | (0x40000000 if share == 0 else 0)
    h = k32.CreateFileW(str(path), access, share, None, 3, 0x80, None)
    assert h and h != wintypes.HANDLE(-1).value, ctypes.get_last_error()

    def close():
        k32.CloseHandle(h)
    return close


def _bounded(fn, seconds=20.0):
    """Run ``fn`` in a thread; fail (never hang the suite) if it does not return."""
    import threading
    import time
    out = {}

    def run():
        t0 = time.monotonic()
        try:
            out['value'] = fn()
        except BaseException as exc:      # noqa: BLE001 - reported to the test
            out['exc'] = exc
        out['secs'] = time.monotonic() - t0
    th = threading.Thread(target=run, daemon=True)
    th.start()
    th.join(seconds)
    assert not th.is_alive(), f'save hung for more than {seconds}s'
    return out


@pytest.mark.skipif(not _WIN, reason='real Windows file locks')
@pytest.mark.parametrize('mode', ['exclusive', 'share_read', 'msvcrt_range'])
def test_atomic_write_real_lock_fails_fast_keeps_original(tmp_path, mode):
    p = tmp_path / 'locked.acad'
    project_io.atomic_write_json(p, {'version': 3, 'items': [1, 2, 3]})
    before = p.read_bytes()
    if mode == 'msvcrt_range':
        import msvcrt
        f = open(p, 'r+b')
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, len(before))

        def release():
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, len(before))
            f.close()
    else:
        release = _win_lock(p, 0 if mode == 'exclusive' else 1)
    try:
        out = _bounded(lambda: project_io.atomic_write_json(
            p, {'version': 3, 'items': []}, retry_delay=0.05))
    finally:
        release()
    assert isinstance(out.get('exc'), project_io.ProjectSaveError), out
    assert 'locked' in str(out['exc']) and 'not changed' in str(out['exc'])
    assert out['secs'] < 10
    assert p.read_bytes() == before
    assert not [n for n in os.listdir(tmp_path) if n.endswith('.tmp')]
    # Unlocked again: the same save goes through and keeps a .bak of the old file.
    project_io.atomic_write_json(p, {'version': 3, 'items': []})
    assert _load(p)['items'] == []
    assert open(project_io.backup_path(p), 'rb').read() == before


@pytest.mark.skipif(not _WIN, reason='real Windows file locks')
def test_save_on_really_locked_file_shows_message_on_main_window(tmp_path, quiet, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    parents = []
    real_critical = QMessageBox.critical
    monkeypatch.setattr(QMessageBox, 'critical', staticmethod(
        lambda *a, **k: parents.append(a[0]) or real_critical(*a, **k)))
    w = _window()
    w._canvas.project_path = str(tmp_path / 'house.acad')
    assert w._canvas.save_project()
    w._est_set_roof_edit(pitch=8)            # unsaved change
    p = tmp_path / 'house.acad'
    before = p.read_bytes()
    for share in (0, 1):
        release = _win_lock(p, share)
        try:
            import time
            t0 = time.monotonic()
            assert w._canvas.save_project() is False
            assert time.monotonic() - t0 < 10
        finally:
            release()
        assert p.read_bytes() == before
        assert 'locked' in quiet['critical'][-1] and 'not changed' in quiet['critical'][-1]
        assert parents[-1] is w._canvas.window()
        assert w._document_is_dirty()
    assert w._canvas.save_project() is True


def test_preset_reload_one_ctrl_z_restores_previous_plan():
    w = _window()
    scene = w._canvas.scene()
    stack = w._canvas._undo_stack

    def plan():
        return {id(it) for it in scene.items() if getattr(it, '_preset_plan', False)}
    assert w._load_preset_by_label('House 2BR/1BA - 24x40')
    first = plan()
    assert first
    assert w._load_preset_by_label('House 2BR/1BA - 24x40')
    second = plan()
    assert second and not (second & first)
    assert stack.undoText().startswith('Replace preset plan')
    stack.undo()                                    # ONE Ctrl+Z
    assert plan() == first
    stack.redo()
    assert plan() == second


def test_crash_dialog_opens_on_the_main_window():
    import crash_log
    from PySide6.QtWidgets import QApplication
    w = _window()
    w.setGeometry(-1800, 40, 1000, 800)
    w.show()
    QApplication.processEvents()
    box = crash_log.build_error_box('DennCad - Unexpected error', 'kaboom', 'trace', w)
    try:
        assert box.parent() is w
        c = box.frameGeometry().center()
        assert w.frameGeometry().contains(c), (box.frameGeometry(), w.frameGeometry())
    finally:
        box.deleteLater()
        w.hide()


def test_quick_qml_ground_fade_guards_a_null_bridge():
    src = open(os.path.join(ROOT, 'viewer3d_quick.qml'), encoding='utf-8').read()
    assert 'bridge ? bridge.texture("groundfade", "alpha") : null' in src
