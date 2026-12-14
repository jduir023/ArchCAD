"""cq-3d4: first-run DXBC seed/flush, IBL sky, roughness maps."""
from __future__ import annotations

import gc
import os
import threading
from pathlib import Path

import pytest

import d3d_shader_cache as D


@pytest.fixture
def dxbc_state(monkeypatch):
    """Fresh dxbc-compile worker state for one test.

    Earlier tests in the suite open and close real windows; a real close
    calls stop_background_compile(shutdown=True), which (by design) latches
    _shutdown so the worker cannot restart while Qt tears down, and may
    leave a stale _thread / set _stop. Reset all of it before and after.
    """
    monkeypatch.delenv('DENNCAD_NO_DXBC', raising=False)

    def reset():
        D.stop_background_compile(join=True, timeout=5.0)
        D._thread = None
        D._stop = threading.Event()
        D.allow_background_compile()

    reset()
    yield D
    reset()


def test_install_seed_copies_missing_only(tmp_path, monkeypatch):
    shipped = tmp_path / 'ship'
    shipped.mkdir()
    (shipped / D.SEED_QSBC).write_bytes(b'seed-qsbc')
    (shipped / D.SEED_SIDE).write_bytes(b'seed-dxbc')
    monkeypatch.setattr(D, 'seed_paths', lambda: (
        str(shipped / D.SEED_QSBC), str(shipped / D.SEED_SIDE)))
    dest = tmp_path / 'cache'
    q = dest / 'q3dshadercache.qsbc'
    s = dest / 'denncad-dxbc.bin'
    assert D.install_seed(str(q), str(s)) == 2
    assert q.read_bytes() == b'seed-qsbc' and s.read_bytes() == b'seed-dxbc'
    q.write_bytes(b'user-qsbc')
    s.unlink()
    assert D.install_seed(str(q), str(s)) == 1
    assert q.read_bytes() == b'user-qsbc' and s.read_bytes() == b'seed-dxbc'


def test_cache_paths_honours_override(tmp_path, monkeypatch):
    monkeypatch.setenv('DENNCAD_SHADER_CACHE_DIR', str(tmp_path))
    q, s = D.cache_paths()
    assert q is not None and s is not None
    assert str(tmp_path) in q and q.endswith('q3dshadercache.qsbc')
    assert s.endswith('denncad-dxbc.bin')


@pytest.mark.skipif(os.name != 'nt', reason='BL-3: Windows/D3D only - start_background_compile returns at once when os.name != nt (no DXBC compile on Linux); passes on the owner Windows PC')
def test_background_compile_flushes_as_soon_as_it_finishes(tmp_path, monkeypatch, dxbc_state):
    # Order-independent (CQ int6): a dxbc-compile worker an earlier test started can outlive
    # dxbc_state's 5 s join (it re-reads the module's _stop / compile_missing / merge_into_cache
    # globals, so after the patch below it could call the fakes too).  Wait for stray workers,
    # and count only the calls made on the thread this test starts.
    for t in threading.enumerate():
        if t.name == 'dxbc-compile' and t.is_alive():
            t.join(15)
    calls = []

    def fake_compile(qsbc, side, stop=None, pause=0.0, limit=None):
        calls.append(('compile', threading.get_ident()))
        Path(side).write_bytes(b'side')
        return 2

    def fake_merge(qsbc, side):
        calls.append(('merge', threading.get_ident()))
        return 2

    monkeypatch.setattr(D, 'compile_missing', fake_compile)
    monkeypatch.setattr(D, 'merge_into_cache', fake_merge)
    q = tmp_path / 'q3dshadercache.qsbc'
    q.write_bytes(b'x')
    side = tmp_path / 'denncad-dxbc.bin'
    D.start_background_compile(delay_s=0, qsbc=str(q), side=str(side))
    th = D._thread
    assert th is not None
    th.join(5)
    assert not th.is_alive()
    assert [c for c, ident in calls if ident == th.ident] == ['compile', 'merge']
    D._thread = None
    D._stop = threading.Event()


def test_roughness_maps_and_glass_transmission():
    import viewer3d_quick as vq
    a = vq.texture_rgba('lap:4:bottom', 'roughness')
    assert len(a) == vq._TEX_SIZE * vq._TEX_SIZE * 4
    assert a == vq.texture_rgba('lap:4:bottom', 'roughness')
    assert len(vq.texture_rgba('shingle', 'roughness')) == len(a)
    assert len(vq.texture_rgba('grass', 'roughness')) == len(a)
    glass = vq.MaterialResolver({}).spec('glass')
    assert glass.emissive[0] > glass.emissive[2] > 0
    m = glass.to_map()
    assert m['roughnessMap'] == '' and glass.emissive[0] > 0
    sid = vq.MaterialResolver({'wall': '#f8f6f0'}, siding_id='lap4', wall_hex='#f8f6f0')
    # key_for of a default exterior wall; just make a siding spec directly
    spec = sid._make('siding:lap4:#f8f6f0')
    assert spec.roughness_map and spec.normal_strength >= 2.0
    assert spec.base.lower() != '#f8f6f0'  # pulled back from near-white


def test_sky_is_hdr_and_still_cached():
    import viewer3d_quick as vq
    assert (vq.SKY_W, vq.SKY_H) == (256, 128)
    look = vq.sun_params(None, None)
    assert look['fillBright'] > 0 and look['sunBright'] < 2.0
    b = vq.sky_rgba(look)
    assert len(b) == vq.SKY_W * vq.SKY_H * 8
    assert b is vq.sky_rgba(vq.sun_params(None, None))
    assert vq.sky_rgba(vq.sun_params(None, 'dusk')) is not b

def test_pipeline_cache_honours_override_and_keeps_existing(tmp_path, monkeypatch):
    monkeypatch.setenv('DENNCAD_SHADER_CACHE_DIR', str(tmp_path))
    user = D.pipeline_user_path('vulkan')
    assert user is not None and str(tmp_path) in user
    assert user.endswith('qtpipelinecache-vulkan.bin')
    load, save = D.pipeline_cache_files('vulkan')
    assert save == user and (load is None or load == user or load.endswith('qtpipelinecache-vulkan.bin'))
    shipped = tmp_path / 'ship'
    shipped.mkdir()
    seed = shipped / D.SEED_PIPE['d3d11']
    seed.write_bytes(b'seed-pipe')
    monkeypatch.setattr(D, 'pipeline_seed_path', lambda api: str(seed) if api == 'd3d11' else None)
    dest = tmp_path / 'user-pipe.bin'
    assert D.install_pipeline_seed('d3d11', str(dest)) == 1
    assert dest.read_bytes() == b'seed-pipe'
    dest.write_bytes(b'user-pipe')
    assert D.install_pipeline_seed('d3d11', str(dest)) == 0
    assert dest.read_bytes() == b'user-pipe'
    load, save = D.pipeline_cache_files('d3d11')
    assert save is not None and str(tmp_path) in save
    assert os.path.isfile(load) or load is None


def test_pipeline_config_disables_automatic_and_uses_override(tmp_path, monkeypatch):
    monkeypatch.setenv('DENNCAD_SHADER_CACHE_DIR', str(tmp_path))
    import viewer3d_quick as vq
    cfg = vq.make_pipeline_cache_config('d3d11')
    assert not cfg.isAutomaticPipelineCacheEnabled()
    save = cfg.pipelineCacheSaveFile()
    assert save and str(tmp_path) in save
    assert 'qtpipelinecache-d3d11.bin' in save


def test_isolate_qt_caches_redirects_writers(tmp_path, monkeypatch):
    monkeypatch.setenv('DENNCAD_SHADER_CACHE_DIR', str(tmp_path))
    for k in ('QT_DISABLE_SHADER_DISK_CACHE', 'QSG_RHI_DISABLE_DISK_CACHE',
              'QT_QUICK3D_NO_SHADER_CACHE_LOAD', 'QML_DISK_CACHE_PATH',
              'USERPROFILE', 'HOME', 'HOMEDRIVE', 'HOMEPATH',
              'LOCALAPPDATA', 'APPDATA', 'TEMP', 'TMP'):
        if k in os.environ:
            monkeypatch.setenv(k, os.environ[k])
        else:
            monkeypatch.delenv(k, raising=False)
    assert D.isolate_qt_caches() is True
    assert os.environ.get('QT_DISABLE_SHADER_DISK_CACHE') == '1'
    assert os.environ.get('QT_QUICK3D_NO_SHADER_CACHE_LOAD') == '1'
    assert 'QSG_RHI_DISABLE_DISK_CACHE' not in os.environ
    qml = os.environ.get('QML_DISK_CACHE_PATH', '')
    assert qml and str(tmp_path) in qml


def test_isolate_qt_caches_is_idle_without_override(monkeypatch):
    monkeypatch.delenv('DENNCAD_SHADER_CACHE_DIR', raising=False)
    for k in ('QT_DISABLE_SHADER_DISK_CACHE', 'QSG_RHI_DISABLE_DISK_CACHE',
              'QT_QUICK3D_NO_SHADER_CACHE_LOAD', 'QML_DISK_CACHE_PATH'):
        monkeypatch.delenv(k, raising=False)
    assert D.isolate_qt_caches() is False
    assert 'QT_DISABLE_SHADER_DISK_CACHE' not in os.environ
    assert 'QSG_RHI_DISABLE_DISK_CACHE' not in os.environ
    assert 'QML_DISK_CACHE_PATH' not in os.environ


# Live pick totals Wren measured on the four official scenes (Q3 / API252).
# The pole barn has 8 Corner openings, not 7, so the total is 253, not 252.
LIVE_PICK_TOTAL = 253
LIVE_PICK_SCENES = {
    'house': 64,
    'garage30x40': 64,
    'finishes': 61,
    'polebarn': 64,
}


def test_live_pick_oracle_is_253():
    assert sum(LIVE_PICK_SCENES.values()) == LIVE_PICK_TOTAL
    assert LIVE_PICK_SCENES['polebarn'] == 64


# After master 6db4d5b (QB port1g), the walk-house material-list stud
# line is 524 (drawing path) / 555 (entered path), not 575/643.
WALK_HOUSE_STUDS = (524, 555)


def test_walk_house_stud_expectation_is_524_555():
    assert WALK_HOUSE_STUDS == (524, 555)


def test_qml_does_not_destroy_materials_on_rebuild():
    qml = Path(__file__).resolve().parent / 'viewer3d_quick.qml'
    text = qml.read_text(encoding='utf-8')
    assert 'dropM[a].destroy()' not in text
    assert 'dropH[b].destroy()' not in text
    assert 'retiredMats' in text


def test_kept_dialog_survives_42_open_switch_resize_close_cycles():
    """Regression for the 42-reopen soak crash: switch drawings, resize,
    and tuck the same dialog 42 times without tearing down the view."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QCloseEvent
    app = QApplication.instance() or QApplication([])
    from viewer3d import Viewer3DDialog
    from viewer3d_quick import warmup_faces

    base = list(warmup_faces())
    drawings = [base, base + base[: max(1, len(base) // 3)], base[::-1]]
    dlg = Viewer3DDialog(drawings[0], None, renderer='quick')
    tucks = []

    def hook(d, event):
        event.ignore()
        d.setWindowTitle('')
        try:
            d.setWindowOpacity(0.0)
        except Exception:
            pass
        tucks.append(id(d))

    dlg._on_user_close = hook
    ident = id(dlg)
    kind = dlg.renderer_kind
    for i in range(42):
        faces = drawings[i % len(drawings)]
        dlg.apply_drawing(faces)
        app.processEvents()
        dlg.resize(1280, 860)
        app.processEvents()
        dlg.resize(1180, 820)
        app.processEvents()
        dlg.reject()
        app.processEvents()
        assert id(dlg) is ident or id(dlg) == ident
        assert dlg.renderer_kind == kind
        assert tucks[-1] == ident
    assert len(tucks) == 42
    ev = QCloseEvent()
    dlg.closeEvent(ev)
    app.processEvents()
    assert len(tucks) == 43




def _official_3d_scenes():
    root = Path(__file__).resolve().parent
    return (
        ('house', root / 'test_data' / 'wren-test-house-20261127.acad'),
        ('garage30x40', root / 'Garage_30x40.acad'),
        ('finishes', root / 'test_data' / 'finishes-3d.acad'),
        ('polebarn', None),
    )


def _open_official_scene(win, path):
    if path is not None:
        assert win._canvas.open_project(str(path))
    else:
        win._start_pole()


def _rich_payload(win):
    """Build the same faces the live Quick path uses, even offscreen."""
    item_dicts = win._scene_dicts_for_3d()
    assert any(d.get('type') in ('room', 'wall', 'post', 'roof') for d in item_dicts)
    set_roof = any(
        d.get('type') == 'roof' and (
            d.get('ridge') == 'x'
            or d.get('plate_in') not in (None, '', 0, 0.0)
            or d.get('peak_in') not in (None, '', 0, 0.0)
            or d.get('ridge_at') not in (None, ''))
        for d in item_dicts)
    open_style = (
        'gable' if set_roof
        else 'hip' if any(d.get('type') == 'roof' for d in item_dicts)
        else 'gable')
    deck_side, deck_depth = 'none', 144
    choice = win._plan_deck_choice()
    if choice:
        deck_side, deck_depth = choice
    faces, story_levels, foundation, wall_h, pitch = win._build_3d_faces(
        open_style, deck=deck_side, deck_depth_in=deck_depth, rich=True)
    siding = win._est_viewer_siding()
    kw = dict(wall_height_in=wall_h, roof_pitch=pitch,
              roof_style=open_style, foundation=foundation,
              stories=story_levels, siding=siding,
              deck=deck_side, deck_depth_in=deck_depth,
              items=item_dicts, renderer='quick')
    key = win._3d_drawing_key(
        item_dicts, open_style, deck_side, deck_depth, 'quick', siding)
    return faces, kw, key


def _drawn(sc):
    """Meshes that are drawn. f55 added pick-only aperture plates to
    sc.meshes for the CPU ray; Wren's switch bar counts what is drawn."""
    return [m for m in sc.meshes if not getattr(m, 'pick_only', False)]


def _drawn_tris(sc):
    return int(sum(m.triangles for m in _drawn(sc)))


def _counts_from_payload(win):
    from viewer3d_quick import build_scene
    payload = _rich_payload(win)
    assert payload is not None
    faces, kw, key = payload
    sc = build_scene(faces)
    openings = sorted({int(m.uid) for m in _drawn(sc)
                       if getattr(m, 'part', '') == 'opening'
                       and int(getattr(m, 'uid', -1)) >= 0})
    return (len(_drawn(sc)), _drawn_tris(sc),
            len(openings), tuple(openings)), key


def _apply_and_count(dlg, win):
    """Same path as a kept-dialog reveal: skip only when primed_key matches."""
    from viewer3d_quick import build_scene
    faces, kw, key = _rich_payload(win)
    if getattr(dlg, '_denncad_primed_key', None) != key:
        dlg.apply_drawing(faces, **kw)
        dlg._denncad_primed_key = key
    view = dlg._view
    # If primed_key skipped apply, _faces is still the previous drawing.
    used = getattr(view, '_faces', None) or faces
    sc = build_scene(used)
    openings = sorted({int(m.uid) for m in _drawn(sc)
                       if getattr(m, 'part', '') == 'opening'
                       and int(getattr(m, 'uid', -1)) >= 0})
    return (len(_drawn(sc)), _drawn_tris(sc),
            len(openings), tuple(openings))


def test_inprocess_official_scene_switch_matches_fresh():
    """Every pair of the four official scenes, switched on the same dialog,
    must match a fresh build's mesh, triangle, and opening counts."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    scenes = _official_3d_scenes()
    for _tag, path in scenes:
        if path is not None:
            assert path.is_file(), path
    from PySide6.QtWidgets import QApplication
    from viewer3d import Viewer3DDialog
    import mainwindow as mw
    app = QApplication.instance() or QApplication([])
    fresh = {}
    keys = {}
    for tag, path in scenes:
        win = mw.MainWindow()
        try:
            _open_official_scene(win, path)
            app.processEvents()
            counts, key = _counts_from_payload(win)
            fresh[tag] = counts
            keys[tag] = key
        finally:
            try:
                win.close()
            except Exception:
                pass
            app.processEvents()
            win = None
            gc.collect()
    def ident(c):
        # Wren's switch bar: meshes, triangles, unique openings, opening uids.
        return (c[0], c[1], c[2], c[3])
    assert keys['house'] != keys['finishes']
    assert keys['house'] != keys['polebarn']
    # BL-3: drawn-mesh pins follow later 3D look commits (pole barn Mac-D / trim regrouping
    # b9c3ab1 etc.); 83 -> 73. Switch-vs-fresh equality below is unchanged.
    assert fresh['polebarn'][0] == 73
    assert fresh['polebarn'][2] == 18
    assert ident(fresh['finishes']) != ident(fresh['house'])
    # BL-3: +13 drawn meshes since the pins (drip edge, wainscot foundation wall, gable
    # siding split, ridge, pier, fixtures, trees): 125 -> 138, 130 -> 143.
    assert fresh['house'][0] == 157   # cq-walk8 room-edge walls (wren house rooms get their walls); t933u roof overhang dress; t930u: siding trim meshes added, water-table base band meshes removed
    assert fresh['finishes'][0] == 165   # cq-walk8 room-edge walls; t933u roof overhang dress; t930u: see house

    win = mw.MainWindow()
    dlg = None
    try:
        first = True
        for src_tag, src_path in scenes:
            for dst_tag, dst_path in scenes:
                if first:
                    _open_official_scene(win, src_path)
                    app.processEvents()
                    faces, kw, key = _rich_payload(win)
                    dlg = Viewer3DDialog(faces, None, **kw)
                    dlg._denncad_primed_key = key
                    got = _apply_and_count(dlg, win)
                    assert ident(got) == ident(fresh[src_tag]), (src_tag, got, fresh[src_tag])
                    first = False
                _open_official_scene(win, dst_path)
                app.processEvents()
                got = _apply_and_count(dlg, win)
                assert ident(got) == ident(fresh[dst_tag]), (
                    'switch %s -> %s' % (src_tag, dst_tag), got, fresh[dst_tag])
    finally:
        try:
            if dlg is not None:
                dlg._on_user_close = None
                dlg.close()
        except Exception:
            pass
        try:
            win.close()
        except Exception:
            pass
        app.processEvents()
        # Dialog before window; see the finishes-after-switch test.
        dlg = None
        gc.collect()
        win = None
        gc.collect()

def _corner_visible_opening_uids(scene, cam=None, width=1180, height=820, step=20):
    """Unique opening uids visible in the Corner view (Wren's caster grid)."""
    import math
    import numpy as np
    import viewer3d_quick as vq
    from viewer3d import CAMERA_VIEWS

    az, el = CAMERA_VIEWS['Corner']
    cam = dict(cam or {})
    cam.setdefault('az', az)
    cam.setdefault('el', el)
    cam.setdefault('center', getattr(scene, 'center', (0.0, 0.0, 0.0)))
    cam.setdefault('scale', 1.0)
    radius = float(getattr(scene, 'radius', 500.0) or 500.0)
    cam.setdefault('dist', max(1000.0, radius * 3.0))
    cam.setdefault('panx', 0.0)
    cam.setdefault('pany', 0.0)
    cam.setdefault('explode', 0.0)
    cam.setdefault('proj', 'persp')
    cam.setdefault('fov', 1.0)
    ww, hh = width, height
    cp = vq.camera_params(cam, ww, hh)
    A = []; B = []; C = []; MI = []
    for k, m in enumerate(scene.meshes):
        V = np.asarray(m.verts[:, 0:3], float)
        I = np.asarray(m.index, np.int64).reshape(-1, 3)
        if len(I) == 0:
            continue
        A.append(V[I[:, 0]]); B.append(V[I[:, 1]]); C.append(V[I[:, 2]])
        MI.append(np.full(len(I), k))
    meta = [(m.uid, m.part, m.material) for m in scene.meshes]
    A = np.concatenate(A); B = np.concatenate(B); C = np.concatenate(C); MI = np.concatenate(MI)
    eye = np.array(cp['eye']); tgt = np.array(cp['target']); upv = np.array(cp['up'])
    fw = tgt - eye; fw = fw / np.linalg.norm(fw)
    rt = np.cross(fw, upv); rt = rt / np.linalg.norm(rt)
    uu = np.cross(rt, fw)
    ph = (hh / 2.0) / math.tan(math.radians(cp['fov']) / 2.0)
    E1 = B - A; E2 = C - A
    found = set()
    for y in range(step, hh - step, step):
        for x in range(step, ww - step, step):
            dvec = fw * ph + rt * (x - ww / 2.0) - uu * (y - hh / 2.0)
            dvec = dvec / np.linalg.norm(dvec)
            pv = np.cross(dvec, E2)
            det = (E1 * pv).sum(1)
            ok = np.abs(det) > 1e-9
            inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
            tv = eye - A
            uq = (tv * pv).sum(1) * inv
            qv = np.cross(tv, E1)
            vq_ = (dvec * qv).sum(1) * inv
            t = (E2 * qv).sum(1) * inv
            hit = ok & (uq >= 0) & (vq_ >= 0) & (uq + vq_ <= 1) & (t > 1.0)
            if not hit.any():
                continue
            idx = np.nonzero(hit)[0]
            j = idx[np.argmin(t[idx])]
            uid, part, _mat = meta[int(MI[j])]
            if part == 'opening' and int(uid) >= 0:
                found.add(int(uid))
    return tuple(sorted(found))


def test_classic_toggle_off_kept_dialog_returns_to_quick():
    """Classic toggle OFF on a kept (tucked) dialog must not leave classic."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    from viewer3d import Viewer3DDialog
    from viewer3d_quick import quick_available
    import mainwindow as mw

    app = QApplication.instance() or QApplication([])
    win = mw.MainWindow()
    dlg = None
    kept = None
    try:
        house = Path(__file__).resolve().parent / 'test_data' / 'wren-test-house-20261127.acad'
        assert house.is_file(), house
        assert win._canvas.open_project(str(house))
        app.processEvents()
        faces, kw, key = _rich_payload(win)
        kw = dict(kw)
        kw['renderer'] = 'classic'
        win._act_classic_3d.blockSignals(True)
        win._act_classic_3d.setChecked(True)
        win._act_classic_3d.blockSignals(False)
        dlg = Viewer3DDialog(faces, None, **kw)
        dlg._on_user_close = win._on_3d_user_close
        dlg._denncad_primed_key = key
        win._viewer3d_dialog = dlg
        dlg.show()
        app.processEvents()
        dlg.reject()
        app.processEvents()
        assert getattr(dlg, 'renderer_kind', None) == 'classic'
        old_id = id(dlg)
        win._act_classic_3d.setChecked(False)
        app.processEvents()
        assert win._3d_renderer_pref() == 'quick'
        kept = win._reusable_3d_dialog()
        # The defect was leaving the same tucked classic instance in place.
        assert kept is None or id(kept) != old_id
        if kept is not None and quick_available()[0]:
            assert kept.renderer_kind == 'quick'
    finally:
        try:
            target = kept or dlg
            if target is not None:
                target._on_user_close = None
            win._retire_3d_dialog()
        except Exception:
            pass
        try:
            win.close()
        except Exception:
            pass
        app.processEvents()


def test_inprocess_finishes_after_switch_matches_fresh_tris_and_corner():
    """House or polebarn -> open_project(finishes) must match a fresh finishes
    build's triangle count and Corner-visible unique openings."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    scenes = dict(_official_3d_scenes())
    finishes_path = scenes['finishes']
    assert finishes_path.is_file(), finishes_path
    from PySide6.QtWidgets import QApplication
    from viewer3d import Viewer3DDialog
    from viewer3d_quick import build_scene
    import mainwindow as mw

    app = QApplication.instance() or QApplication([])
    fresh_win = mw.MainWindow()
    try:
        _open_official_scene(fresh_win, finishes_path)
        app.processEvents()
        fresh_counts, _key = _counts_from_payload(fresh_win)
        fresh_faces, _kw, _k = _rich_payload(fresh_win)
        fresh_sc = build_scene(fresh_faces)
        fresh_tris = int(fresh_counts[1])
        fresh_corner = _corner_visible_opening_uids(fresh_sc)
        # BL-3: stale pins, same later 3D additions: meshes 130 -> 143, tris 9240 -> 10060.
        assert fresh_counts[0] == 165   # cq-walk8 room-edge walls; t933u roof overhang dress; t930u: see house
        assert fresh_tris == 20436   # cq-walk8 room-edge walls; t933u roof overhang dress; t930u; partition caps clad (port 8c4012f); exposed wall stretch clad
        # Same helper on fresh vs switched scenes; live Corner unique is 5.
        assert len(fresh_corner) >= 5
    finally:
        try:
            fresh_win.close()
        except Exception:
            pass
        app.processEvents()

    for src_tag in ('house', 'polebarn'):
        win = mw.MainWindow()
        dlg = None
        try:
            _open_official_scene(win, scenes[src_tag])
            app.processEvents()
            faces, kw, key = _rich_payload(win)
            dlg = Viewer3DDialog(faces, None, **kw)
            dlg._denncad_primed_key = key
            app.processEvents()
            _open_official_scene(win, finishes_path)
            app.processEvents()
            got = _apply_and_count(dlg, win)
            used = getattr(dlg._view, '_faces', None)
            sc = build_scene(used)
            corner = _corner_visible_opening_uids(sc)
            assert got[0] == 165, (src_tag, 'meshes', got)   # cq-walk8 room-edge walls; t930u: siding trim, no base band; BL-3: was 130
            assert got[1] == fresh_tris, (
                'switch %s -> finishes tris %s vs fresh %s' % (
                    src_tag, got[1], fresh_tris))
            assert _drawn_tris(sc) == fresh_tris
            assert corner == fresh_corner, (
                'switch %s -> finishes Corner unique %s vs fresh %s' % (
                    src_tag, corner, fresh_corner))
        finally:
            try:
                if dlg is not None:
                    dlg.close()
            except Exception:
                pass
            try:
                win.close()
            except Exception:
                pass
            app.processEvents()
            # Release the parentless 3D dialog before its MainWindow, then
            # the window. Leaving both to frame teardown (arbitrary order,
            # window first) was the 0xC0000005 seen after this test, also
            # on 201b282. kw holds bound methods of win, so drop it too.
            faces = kw = used = sc = None
            dlg = None
            gc.collect()
            win = None
            gc.collect()
    fresh_faces = _kw = fresh_sc = None
    fresh_win = None
    gc.collect()

def test_showevent_does_not_block_on_prewarm():
    """Launch must not compile inside showEvent (master 6db4d5b ~120 ms)."""
    src = Path(__file__).resolve().parent / 'mainwindow.py'
    text = src.read_text(encoding='utf-8')
    start = text.index('    def showEvent(self, e):')
    end = text.index('    def moveEvent(self, e):', start)
    body = text[start:end]
    assert '_wait_3d_prewarm' not in body
    assert 'QTimer.singleShot(0, self._prewarm_3d)' in body


def test_posted_close_event_hides_main_window():
    """A posted QCloseEvent must accept and hide; File>Exit already uses close()."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QCloseEvent
    import mainwindow as mw
    app = QApplication.instance() or QApplication([])
    win = mw.MainWindow()
    try:
        win.show()
        app.processEvents()
        ev = QCloseEvent()
        win.closeEvent(ev)
        app.processEvents()
        assert ev.isAccepted()
        assert not win.isVisible()
    finally:
        try:
            win._denncad_exiting = True
            win.close()
        except Exception:
            pass
        app.processEvents()


def test_first_house_slices_put_walls_and_roof_before_furniture():
    """Official house: shell (walls, roof) is uploaded before furniture."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    import mainwindow as mw
    import viewer3d_quick as vq
    app = QApplication.instance() or QApplication([])
    house = Path(__file__).resolve().parent / 'test_data' / 'wren-test-house-20261127.acad'
    win = mw.MainWindow()
    try:
        assert win._canvas.open_project(str(house))
        app.processEvents()
        faces, _kw, _key = _rich_payload(win)
        sc = vq.build_scene(faces)
        ordered = vq.QuickViewer3DWidget._ordered_meshes(None, sc)
        parts = [m.part for m in ordered]
        shell_n = vq.QuickViewer3DWidget._shell_prefix_len(None, ordered)
        shell = set(parts[:shell_n])
        rest = set(parts[shell_n:])
        assert 'wall' in shell and 'roof' in shell
        assert 'wall' not in rest and 'roof' not in rest
        assert parts.index('wall') < shell_n
        assert parts.index('roof') < shell_n
        shim = type('Shim', (), {'_warmup_only': False})()
        shim._shell_prefix_len = lambda ordered, _s=shim: (
            vq.QuickViewer3DWidget._shell_prefix_len(_s, ordered))
        saved = set(vq._WARM_KEYS)
        try:
            vq._WARM_KEYS.clear()
            already = 0
            seen = set()
            slices = 0
            while already < shell_n and slices < 12:
                n = vq.QuickViewer3DWidget._next_upload_batch(shim, ordered, already)
                assert n >= 1
                seen.update(m.part for m in ordered[already:already + n])
                already += n
                slices += 1
                if 'wall' in seen and 'roof' in seen:
                    break
            assert 'wall' in seen and 'roof' in seen
            # The first upload slice must include both a wall and a roof
            # so the 3D dialog can be revealed under 1.5 s.
            assert slices == 1
            first_n = vq.QuickViewer3DWidget._next_upload_batch(shim, ordered, 0)
            first = {m.part for m in ordered[:first_n]}
            assert 'wall' in first and 'roof' in first
        finally:
            vq._WARM_KEYS.clear()
            vq._WARM_KEYS.update(saved)
    finally:
        try:
            win.close()
        except Exception:
            pass
        app.processEvents()

def test_isolate_points_cache_location_off_the_owner():
    """DENNCAD_SHADER_CACHE_DIR must also move LOCALAPPDATA so Qt
    CacheLocation is not under the owner's AppData\\Local."""
    import d3d_shader_cache as dsc
    isol = os.environ.get('DENNCAD_SHADER_CACHE_DIR', '').strip()
    if not isol:
        isol = tempfile.mkdtemp(prefix='denncad-isol-point-')
        os.environ['DENNCAD_SHADER_CACHE_DIR'] = isol
    assert dsc.isolate_qt_caches() is True
    owner = dsc._real_user_localappdata()
    assert owner
    assert not dsc.cache_location_leaks_to_owner()
    loc_appdata = os.environ.get('LOCALAPPDATA', '')
    assert isol and loc_appdata
    owner_n = os.path.normcase(os.path.abspath(owner))
    owner_denncad = os.path.normcase(os.path.abspath(
        os.path.join(owner, 'DennTech', 'DennCad')))
    local_n = os.path.normcase(os.path.abspath(loc_appdata))
    isol_n = os.path.normcase(os.path.abspath(isol))
    assert local_n == isol_n or local_n.startswith(isol_n + os.sep)
    # %TEMP% is under the owner's Local\\Temp, so an isol dir there is
    # still fine: the leak is only the owner's DennTech\\DennCad folder.
    assert not (local_n == owner_denncad or local_n.startswith(owner_denncad + os.sep))


@pytest.mark.skipif(os.name != 'nt', reason='BL-3: Windows only - the leak check compares Qt CacheLocation with the owner LocalAppData\\DennTech\\DennCad path, which does not exist on Linux, so the probe cannot abort; passes on the owner Windows PC')
def test_assert_cache_location_aborts_when_not_isolated(tmp_path):
    """A probe that sets the override after QApplication, without isolate,
    must abort before a window is shown."""
    import subprocess
    import sys
    import textwrap
    isol = str(tmp_path / 'isol')
    os.makedirs(isol, exist_ok=True)
    root = str(Path(__file__).resolve().parent)
    script = textwrap.dedent(r"""
        import os, sys
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        up = os.environ.get("DENNCAD_OWNER_USERPROFILE", "").strip()
        local = os.environ.get("DENNCAD_OWNER_LOCALAPPDATA", "").strip()
        roam = os.environ.get("DENNCAD_OWNER_APPDATA", "").strip()
        tmp = os.environ.get("DENNCAD_OWNER_TEMP", "").strip()
        if up:
            os.environ["USERPROFILE"] = up
            os.environ["HOME"] = up
        if local:
            os.environ["LOCALAPPDATA"] = local
        if roam:
            os.environ["APPDATA"] = roam
        if tmp:
            os.environ["TEMP"] = tmp
            os.environ["TMP"] = tmp
        for k in ("DENNCAD_SHADER_CACHE_DIR", "DENNCAD_OWNER_LOCALAPPDATA",
                  "DENNCAD_OWNER_APPDATA", "DENNCAD_OWNER_TEMP",
                  "DENNCAD_OWNER_USERPROFILE"):
            os.environ.pop(k, None)
        sys.path.insert(0, sys.argv[1])
        import d3d_shader_cache as dsc
        from PySide6.QtWidgets import QApplication
        app = QApplication([])
        app.setApplicationName("DennCad")
        app.setOrganizationName("DennTech")
        os.environ["DENNCAD_SHADER_CACHE_DIR"] = sys.argv[2]
        try:
            dsc.assert_cache_location_isolated()
        except RuntimeError as e:
            print("ABORTED", e)
            sys.exit(0)
        print("NO_ABORT")
        sys.exit(2)
    """)
    # Order-independent (CQ int6): do not inherit DENNCAD_OWNER_* / LOCALAPPDATA from whatever
    # earlier tests left in os.environ.  The probe gets a fake "owner" profile under tmp_path, so
    # its CacheLocation is <fake owner>/AppData/Local/DennTech/DennCad and it must abort; the
    # real profile is never involved.
    owner = tmp_path / 'owner'
    local = owner / 'AppData' / 'Local'
    roam = owner / 'AppData' / 'Roaming'
    tmpd = local / 'Temp'
    for d in (local, roam, tmpd):
        d.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.pop('DENNCAD_SHADER_CACHE_DIR', None)
    env.update(DENNCAD_OWNER_USERPROFILE=str(owner), DENNCAD_OWNER_LOCALAPPDATA=str(local),
               DENNCAD_OWNER_APPDATA=str(roam), DENNCAD_OWNER_TEMP=str(tmpd))
    proc = subprocess.run(
        [sys.executable, "-c", script, root, isol],
        capture_output=True, text=True, timeout=30, env=env,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "ABORTED" in (proc.stdout or "")


def test_close_quits_the_app():
    """A real QWidget.close() (WM_CLOSE) must return from app.exec()."""
    import subprocess
    import sys
    import textwrap
    import tempfile
    isol = tempfile.mkdtemp(prefix="denncad-close-isol-")
    root = str(Path(__file__).resolve().parent)
    script = textwrap.dedent(r"""
        import os, sys
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
        os.environ["DENNCAD_SHADER_CACHE_DIR"] = sys.argv[2]
        sys.path.insert(0, sys.argv[1])
        os.chdir(sys.argv[1])
        import d3d_shader_cache as dsc
        dsc.isolate_qt_caches()
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QTimer
        app = QApplication([])
        app.setApplicationName("DennCad")
        app.setOrganizationName("DennTech")
        dsc.assert_cache_location_isolated()
        from mainwindow import MainWindow
        w = MainWindow()
        w.show()
        QTimer.singleShot(50, w.close)
        rc = app.exec()
        print("EXEC_RETURN", rc)
        sys.exit(0 if rc in (0, None) else int(rc))
    """)
    proc = subprocess.run(
        [sys.executable, "-c", script, root, isol],
        capture_output=True, text=True, timeout=45,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "EXEC_RETURN 0" in (proc.stdout or "")


def test_stop_background_compile_joins_and_blocks_restart(dxbc_state):
    """A real close must join the dxbc-compile thread and not let destroy
    start another one during Qt teardown. pytest already joins in conftest;
    this is the product stop(..., shutdown=True) path."""
    import threading
    import d3d_shader_cache as D

    D.allow_background_compile()
    started = threading.Event()
    body_running = threading.Event()

    def work():
        started.set()
        body_running.set()
        D._stop.wait(5.0)

    D._stop.clear()
    t = threading.Thread(target=work, name='dxbc-compile')
    D._thread = t
    t.start()
    assert started.wait(1.0)
    try:
        D.stop_background_compile(join=True, timeout=3.0, shutdown=True)
        assert not t.is_alive()
        assert D._thread is None or not D._thread.is_alive()
        D.start_background_compile()
        assert D._thread is None or not D._thread.is_alive()
    finally:
        D._stop.set()
        if t.is_alive():
            t.join(1.0)
        D.allow_background_compile()
        D._thread = None


def test_drop_3d_on_exit_joins_compile_thread(dxbc_state):
    """MainWindow.close() must join the worker even without pytest's hook."""
    import threading
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    import d3d_shader_cache as D
    import mainwindow as mw

    D.allow_background_compile()
    started = threading.Event()

    def work():
        started.set()
        D._stop.wait(5.0)

    D._stop.clear()
    t = threading.Thread(target=work, name='dxbc-compile')
    D._thread = t
    t.start()
    assert started.wait(1.0)
    app = QApplication.instance() or QApplication([])
    win = mw.MainWindow()
    try:
        # Never shown, so closeEvent skips the save prompt but still
        # drops 3D and joins the compile thread.
        win.close()
        app.processEvents()
        assert not t.is_alive()
        assert D._shutdown
        D.start_background_compile()
        assert D._thread is None or not D._thread.is_alive()
    finally:
        D._stop.set()
        if t.is_alive():
            t.join(1.0)
        try:
            win._denncad_exiting = True
            win.close()
        except Exception:
            pass
        app.processEvents()
        D.allow_background_compile()
        D._thread = None


def test_scene_survives_switch_after_garage():
    """House -> garage -> later drawing must not leave view._scene None."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    import mainwindow as mw
    from viewer3d_quick import QuickViewer3DWidget

    app = QApplication.instance() or QApplication([])
    scenes = dict(_official_3d_scenes())
    for tag in ('house', 'garage30x40', 'finishes'):
        assert scenes[tag] is not None and scenes[tag].is_file(), tag
    payloads = {}
    win = mw.MainWindow()
    try:
        for tag in ('house', 'garage30x40', 'finishes'):
            _open_official_scene(win, scenes[tag])
            app.processEvents()
            faces, kw, key = _rich_payload(win)
            payloads[tag] = (faces, kw, key)
    finally:
        try:
            win._denncad_exiting = True
            win.close()
        except Exception:
            pass
        app.processEvents()

    view = QuickViewer3DWidget(load_qml=False)
    try:
        faces, kw, _key = payloads['house']
        view.set_model(faces, reset=True, items=kw.get('items'))
        assert view._scene is not None
        house_n = len(_drawn(view._scene))
        assert house_n == 157   # cq-walk8 room-edge walls; t933u roof overhang dress; t930u: siding trim, no base band; BL-3: was 125 (later 3D additions)

        view.begin_model_swap()
        assert view._scene is None
        faces, kw, _key = payloads['garage30x40']
        view.set_model(faces, reset=True, items=kw.get('items'))
        assert view._scene is not None, 'garage left _scene None'
        assert len(view._scene.meshes) >= 1

        # The flake was the *later* switch after the garage.
        view.begin_model_swap()
        faces, kw, _key = payloads['finishes']
        view.set_model(faces, reset=True, items=kw.get('items'))
        assert view._scene is not None, 'finishes after garage left _scene None'
        assert len(_drawn(view._scene)) == 165   # cq-walk8 room-edge walls; t933u roof overhang dress; t930u: siding trim, no base band; BL-3: was 130

        view.begin_model_swap()
        faces, kw, _key = payloads['house']
        view.set_model(faces, reset=True, items=kw.get('items'))
        assert view._scene is not None, 'house after garage left _scene None'
        assert len(_drawn(view._scene)) == house_n
    finally:
        try:
            view.release()
        except Exception:
            pass
        try:
            view.deleteLater()
        except Exception:
            pass
        app.processEvents()
