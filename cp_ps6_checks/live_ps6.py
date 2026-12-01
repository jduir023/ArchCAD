"""Live GPU checks of the PySide6 3D layer (CP, cp-ps6-3d).

    .venv-ps6\\Scripts\\python.exe cp_ps6_checks\\live_ps6.py --api vulkan --mode all

Own isolated process (see _iso.py), PyQt6 blocked, QSettings in scratch INI.
Runs the real app modules straight from this worktree (CQ's ported core +
qt_compat, CP's 3D); MainWindow opens the four official scenes.
Modes:
  picks  - Wren/CQ four-scene pick score (Corner+Front, 8 per class) -> 253
  fps    - official 5x house stress, fps_qtimer x3, median >= 55
  drag   - live left-drag of a Garage_30x40 wall and a door in the Quick view
           (synthetic Qt mouse events into the QQuickWidget), commit, undo
  gl     - Classic GL (viewer3d_gl.render_image) on the real GPU
Fallback (--fallback):
  novulkan - DENNCAD_3D_NO_VULKAN=1: auto chain must land on Direct3D 11
  vkfail   - Vulkan forced on, then the live QQuickWidget emits its real
             sceneGraphError(ContextNotAvailable): the dialog must drop to
             Classic (viewer3d_gl on the GPU)
  d3dfail  - same with Direct3D 11 forced on
Clicks are Qt events posted to the widget, never SendInput, so the owner's
mouse is not moved.  Results: .cp_scratch/results/<tag>.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import re
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _iso  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument('--api', default='vulkan', choices=['vulkan', 'd3d11', 'auto'])
ap.add_argument('--mode', default='all')
ap.add_argument('--renderer', default='quick', choices=['quick', 'denngl', 'classic'])
ap.add_argument('--tier', default='', choices=['', 'ultra', 'high', 'medium', 'low', 'auto'])
ap.add_argument('--fallback', default='none', choices=['none', 'novulkan', 'vkfail', 'd3dfail', 'glfail'])
ap.add_argument('--watchdog', type=float, default=420.0)
# QPA platform for the run. Default: the native one (QT_QPA_PLATFORM is cleared).
# 'offscreen' / 'minimal' only to reproduce a bad setup: fps is then INVALID.
ap.add_argument('--platform', default='', choices=['', 'windows', 'offscreen', 'minimal'])
ARGS = ap.parse_args()
TAG = 'live-%s-%s-%s-%s-tier%s' % (
    ARGS.renderer, ARGS.api, ARGS.mode, ARGS.fallback,
    ARGS.tier if ARGS.tier else 'default')
import _guard  # noqa: E402  (hard isolation guard + F:\ArchCAD-gpu.lock)
_guard.acquire_gpu_lock(TAG)
ROOT = _iso.isolate(TAG)
_guard.pre_qt(ROOT)   # QSettings -> INI (tests/_iso_settings.py), env not in the real profile
os.environ.pop('QT_QPA_PLATFORM', None)
if ARGS.platform:
    os.environ['QT_QPA_PLATFORM'] = ARGS.platform
os.environ.pop('QSG_RHI_BACKEND', None)
os.environ.pop('QT_WIDGETS_RHI_BACKEND', None)
# DENNCAD_RENDERER (final name) picks the 3D view; DENNCAD_3D is the older
# Quick on/off switch (=classic disables Quick) and is never set here.
os.environ.pop('DENNCAD_3D', None)
if ARGS.renderer == 'quick':
    os.environ.pop('DENNCAD_RENDERER', None)
else:
    os.environ['DENNCAD_RENDERER'] = ARGS.renderer
if ARGS.tier and ARGS.tier != 'auto':
    os.environ['DENNCAD_TIER'] = ARGS.tier
else:
    os.environ.pop('DENNCAD_TIER', None)
if ARGS.fallback == 'glfail':
    os.environ['DENNCAD_DENNGL_FAIL'] = 'init'
else:
    os.environ.pop('DENNCAD_DENNGL_FAIL', None)
if ARGS.api in ('vulkan', 'd3d11') and ARGS.renderer == 'quick':
    os.environ['DENNCAD_3D_API'] = ARGS.api
else:
    os.environ.pop('DENNCAD_3D_API', None)
if ARGS.fallback == 'novulkan':
    os.environ['DENNCAD_3D_NO_VULKAN'] = '1'
    os.environ.pop('DENNCAD_3D_API', None)
elif ARGS.fallback == 'vkfail':
    os.environ['DENNCAD_3D_API'] = 'vulkan'
elif ARGS.fallback == 'd3dfail':
    os.environ['DENNCAD_3D_API'] = 'd3d11'

_iso.use_tree()
import faulthandler  # noqa: E402
import threading  # noqa: E402
_iso.RESULTS.mkdir(parents=True, exist_ok=True)
FH = open(_iso.RESULTS / (TAG + '.faults.txt'), 'w')
faulthandler.enable(FH)


def _watchdog():
    time.sleep(ARGS.watchdog)
    print('WATCHDOG timeout', flush=True)
    if ARGS.renderer == 'denngl':
        def _teardown_on_gui():
            # Must run on the GUI thread (posted below). Do not call
            # quit/close/processEvents from this background thread.
            try:
                print('WATCHDOG denngl: clean teardown on GUI thread', flush=True)
                try:
                    if 'WIN' in globals() and WIN is not None:
                        WIN._denncad_exiting = True
                        try:
                            WIN._drop_3d_on_exit()
                        except Exception:
                            pass
                except Exception:
                    pass
                try:
                    import viewer3d
                    viewer3d.shutdown_all_3d_windows()
                except Exception:
                    pass
                try:
                    app.quit()
                except Exception:
                    pass
                for w in list(app.topLevelWidgets()):
                    try:
                        w.close()
                    except Exception:
                        pass
            except Exception as e:
                print('WATCHDOG quit/teardown error', repr(e), flush=True)

        try:
            from PySide6.QtCore import QTimer, QMetaObject, Qt
            posted = False
            inst = globals().get('app')
            if inst is not None:
                try:
                    QTimer.singleShot(0, inst, _teardown_on_gui)
                    posted = True
                except Exception as e:
                    print('WATCHDOG QTimer.singleShot failed', repr(e), flush=True)
                    try:
                        QMetaObject.invokeMethod(
                            inst, 'quit', Qt.ConnectionType.QueuedConnection)
                        posted = True
                    except Exception as e2:
                        print('WATCHDOG invokeMethod failed', repr(e2), flush=True)
            if not posted:
                print('WATCHDOG no GUI app yet; waiting for last-resort exit', flush=True)
        except Exception as e:
            print('WATCHDOG post-to-gui error', repr(e), flush=True)
        time.sleep(10)
        print('FAIL watchdog last-resort os._exit(9)', flush=True)
        _write(dict(RESULT, watchdog=True, pass_=False,
                    watchdog_last_resort_exit=True))
        _guard.release_gpu_lock()
        os._exit(9)
    _write(dict(RESULT, watchdog=True))
    _guard.release_gpu_lock()
    os._exit(9)


threading.Thread(target=_watchdog, daemon=True).start()

import numpy as np  # noqa: E402
import d3d_shader_cache as dsc  # noqa: E402
dsc.isolate_qt_caches()
from PySide6.QtCore import QEvent, QEventLoop, QPoint, QPointF, QSettings, Qt, QTimer  # noqa: E402
from PySide6.QtGui import QGuiApplication, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402
import modal_guard  # noqa: E402  (QB-15s: answer modal boxes during open_scene)
import PySide6  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
_guard.post_qapp(app, ROOT)   # hard-fail: CacheLocation / QSettings in the real profile or HKCU
CACHELOC = _iso.assert_isolated(app)
QSettings().setValue('disclaimer_seen', True)
QSettings().sync()
import mainwindow as mw  # noqa: E402
import viewer3d_quick as vq  # noqa: E402
from viewer3d import CAMERA_VIEWS  # noqa: E402,F401

RESULT = dict(tag=TAG, api=ARGS.api, mode=ARGS.mode, fallback=ARGS.fallback,
              renderer=ARGS.renderer, tier=ARGS.tier or 'default',
              pyside6=PySide6.__version__, cache_location=CACHELOC,
              pyqt6_loaded=any(k.startswith('PyQt6') and v is not None
                               for k, v in sys.modules.items()))


def _write(res):
    (_iso.RESULTS / (TAG + '.json')).write_text(json.dumps(res, indent=2, default=str),
                                               encoding='utf-8')


def P(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def pump(s=0.05):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < s:
        app.processEvents()
        time.sleep(0.005)


def discard_boxes():
    for box in list(app.topLevelWidgets()):
        if isinstance(box, QMessageBox) and box.isVisible():
            btn = box.button(QMessageBox.StandardButton.Discard) or box.button(
                QMessageBox.StandardButton.Cancel)
            if btn is not None:
                btn.click()


def api_in_use(view):
    st = getattr(view, 'stats', None)
    if callable(st):        # DennGL: GL renderer string and tier
        s = st()
        g = s.get('gl', {}) or {}
        return 'opengl:%s|tier=%s|msaa=%s' % (g.get('renderer', ''), s.get('tier'), s.get('msaa'))
    return vq.graphics_api_in_use(getattr(view, '_quick', None))


def place(w, width, height):
    """Owner rule 2026-12-01 11:54 AM CT: never the right monitor. Prefer the
    primary/center screen, else the leftmost. Alpha-Omega layout (this machine):
    left x=-1920, primary/center x=0, right x=1920 (forbidden)."""
    scr = list(QGuiApplication.screens())
    prim = QGuiApplication.primaryScreen()
    px = prim.availableGeometry().x() if prim is not None else 0
    allowed = [s for s in scr if s.availableGeometry().x() <= px]
    s = prim if prim in allowed else (min(allowed, key=lambda z: z.availableGeometry().x()) if allowed else prim or scr[0])
    g = s.availableGeometry()
    print('PLACE screen=%s x=%d y=%d %dx%d primary=%s' % (
        s.name(), g.x(), g.y(), g.width(), g.height(), s is prim), flush=True)
    w.move(g.x() + 40, g.y() + 30)
    w.resize(width, height)


WIN = mw.MainWindow()
place(WIN, 1600, 950)
WIN.show()
pump(0.3)


def open_scene(path):
    # QB-15s: _start_pole() / open_project() can ask Save/Discard/Cancel when the drawing is
    # dirty, and that modal box never returns on its own: answer it while the call runs
    # (modal_guard), not only after (picks High once stalled on polebarn until rc 9).
    if path is None:
        modal_guard.call_dismissing(WIN._start_pole, app=app)
        ok = True
    else:
        ok = bool(modal_guard.call_dismissing(WIN._canvas.open_project, str(path), app=app))
    discard_boxes()
    return ok


def show_3d(timeout=15.0):
    t0 = time.time()
    last = {}
    while time.time() - t0 < timeout:
        try:
            WIN._act_show_3d()
        except Exception as e:
            last['err'] = repr(e)
        app.processEvents()
        d = getattr(WIN, '_viewer3d_dialog', None)
        v = getattr(d, '_view', None) if d is not None else None
        sc = getattr(v, '_scene', None) if v is not None else None
        try:
            vis = bool(d.isVisible()) and float(d.windowOpacity()) >= 0.95
        except Exception:
            vis = False
        kind = getattr(d, 'renderer_kind', None) if d is not None else None
        last = dict(vis=vis, kind=kind, view=type(v).__name__ if v is not None else None,
                    meshes=len(sc.meshes) if sc is not None else None,
                    note=getattr(d, 'renderer_note', '') if d is not None else '')
        if vis and kind == 'classic' and v is not None:
            pump(0.5)
            return d, v, last
        if vis and sc is not None and (time.time() - t0 > 2.0 or v.warm_done()):
            pump(0.5)
            return d, v, last
        time.sleep(0.05)
    d = getattr(WIN, '_viewer3d_dialog', None)
    return d, getattr(d, '_view', None) if d is not None else None, last


OFFICIAL_QSIZE = (1242, 740)   # Quick view size of the official pick harness


def raise_dlg(d):
    place(d, 1280, 860)
    d.show()
    d.raise_()
    d.activateWindow()
    pump(0.6)
    q = getattr(getattr(d, '_view', None), '_quick', None)
    if q is not None:
        for _ in range(3):
            dw = OFFICIAL_QSIZE[0] - q.width()
            dh = OFFICIAL_QSIZE[1] - q.height()
            if not dw and not dh:
                break
            d.resize(d.width() + dw, d.height() + dh)
            pump(0.4)


# ---------------------------------------------------------------- pick score
WALLP = ('wall', 'wainscot', 'base')


def caster(v):
    sc = v._scene
    ww, hh = v._quick.width(), v._quick.height()
    cp = vq.camera_params(v._cam, ww, hh)
    A, B, C, MI = [], [], [], []
    for k, m in enumerate(sc.meshes):
        V = np.asarray(m.verts[:, 0:3], float)
        I = np.asarray(m.index, np.int64).reshape(-1, 3)
        A.append(V[I[:, 0]]); B.append(V[I[:, 1]]); C.append(V[I[:, 2]])
        MI.append(np.full(len(I), k))
    meta = [(m.uid, m.part, m.material, tuple(m.bmin), tuple(m.bmax)) for m in sc.meshes]
    A, B, C, MI = np.concatenate(A), np.concatenate(B), np.concatenate(C), np.concatenate(MI)
    eye = np.array(cp['eye']); tgt = np.array(cp['target']); upv = np.array(cp['up'])
    fw = tgt - eye; fw /= np.linalg.norm(fw)
    rt = np.cross(fw, upv); rt /= np.linalg.norm(rt); uu = np.cross(rt, fw)
    ph = (hh / 2.0) / math.tan(math.radians(cp['fov']) / 2.0)
    E1 = B - A; E2 = C - A

    def cast(x, y):
        dvec = fw * ph + rt * (x - ww / 2.0) - uu * (y - hh / 2.0)
        dvec /= np.linalg.norm(dvec)
        pv = np.cross(dvec, E2); det = (E1 * pv).sum(1)
        ok = np.abs(det) > 1e-9
        inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
        tv = eye - A; uq = (tv * pv).sum(1) * inv
        qv = np.cross(tv, E1); vq_ = (dvec * qv).sum(1) * inv; t = (E2 * qv).sum(1) * inv
        hit = ok & (uq >= 0) & (vq_ >= 0) & (uq + vq_ <= 1) & (t > 1.0)
        if not hit.any():
            return None
        idx = np.nonzero(hit)[0]; j = idx[np.argmin(t[idx])]
        return meta[MI[j]], eye + dvec * t[j]

    opboxes = {}
    for uid, part, mat, lo, hi in meta:
        if part == 'opening' and uid >= 0:
            b = opboxes.setdefault(uid, [list(lo), list(hi)])
            b[0] = [min(a, c) for a, c in zip(b[0], lo)]
            b[1] = [max(a, c) for a, c in zip(b[1], hi)]

    def in_box(pos, pad=2.0):
        best = None
        for uid, (lo, hi) in opboxes.items():
            if all(lo[k] - pad <= pos[k] <= hi[k] + pad for k in range(3)):
                vol = np.prod(np.array(hi) - np.array(lo))
                if best is None or vol < best[0]:
                    best = (vol, uid)
        return None if best is None else best[1]

    def classify(x, y):
        r = cast(x, y)
        if r is None:
            return ('none', None)
        (uid, part, mat, lo, hi), pos = r
        if part in ('roof', 'gable') or uid <= -1000:
            return ('roof', uid)
        if part == 'opening' and uid >= 0:
            return ('opening', uid)
        if part in WALLP and uid >= 0:
            ob = in_box(pos)
            return ('wall-in-opening-box', ob) if ob is not None else ('wall', uid)
        return ('other:' + part, uid)

    def proj(p):
        d = np.array(p) - eye; z = d @ fw
        return (ww / 2.0 + ph * (d @ rt) / z, hh / 2.0 - ph * (d @ uu) / z) if z > 1 else None

    classify.boxes = opboxes
    classify.proj = proj
    return ww, hh, classify


def visible_targets(v, step=20):
    ww, hh, classify = caster(v)
    cand = {}
    for y in range(30, hh - 30, step):
        for x in range(30, ww - 30, step):
            c = classify(x, y)
            if c[0] in ('wall', 'opening', 'wall-in-opening-box', 'roof'):
                if all(classify(x + dx, y + dy) == c for dx, dy in ((4, 0), (-4, 0), (0, 4), (0, -4))):
                    cand.setdefault(c[0], []).append((x, y, c[1]))
    seen = set()
    for uid, (lo, hi) in classify.boxes.items():
        cs = [classify.proj((a, b, c)) for a in (lo[0] - 2, hi[0] + 2)
              for b in (lo[1] - 2, hi[1] + 2) for c in (lo[2] - 2, hi[2] + 2)]
        cs = [q for q in cs if q]
        if len(cs) < 8:
            continue
        x0 = max(20, int(min(q[0] for q in cs))); x1 = min(ww - 20, int(max(q[0] for q in cs)))
        y0 = max(20, int(min(q[1] for q in cs))); y1 = min(hh - 20, int(max(q[1] for q in cs)))
        if (x1 - x0) * (y1 - y0) > 40000 or x1 <= x0 or y1 <= y0:
            continue
        for y in range(y0, y1 + 1, 3):
            for x in range(x0, x1 + 1, 3):
                if (x, y) in seen:
                    continue
                seen.add((x, y)); c = classify(x, y)
                if c[0] == 'wall-in-opening-box' and all(
                        classify(x + dx, y + dy) == c for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                    cand.setdefault(c[0], []).append((x, y, c[1]))
    return cand


def mouse(widget, kind, x, y, button=Qt.MouseButton.LeftButton,
          buttons=Qt.MouseButton.LeftButton, mods=Qt.KeyboardModifier.NoModifier):
    local = QPointF(float(x), float(y))
    glob = QPointF(widget.mapToGlobal(QPoint(int(round(x)), int(round(y)))))
    t = {'press': QEvent.Type.MouseButtonPress, 'move': QEvent.Type.MouseMove,
         'release': QEvent.Type.MouseButtonRelease}[kind]
    if kind == 'move':
        button = Qt.MouseButton.NoButton
    if kind == 'release':
        buttons = Qt.MouseButton.NoButton
    ev = QMouseEvent(t, local, local, glob, button, buttons, mods)
    QApplication.sendEvent(widget, ev)


def click(v, x, y):
    q = v._quick
    mouse(q, 'move', x, y, buttons=Qt.MouseButton.NoButton)
    pump(0.02)
    mouse(q, 'press', x, y)
    pump(0.03)
    mouse(q, 'release', x, y)
    pump(0.12)
    return getattr(v, 'selection', None)


SCENES = [
    ('house', Path('test_data') / 'wren-test-house-20261127.acad', 64),
    ('garage30x40', Path('Garage_30x40.acad'), 64),
    ('finishes', Path('test_data') / 'finishes-3d.acad', 61),
    ('polebarn', None, 64),
]


def run_picks():
    random.seed(20261130)
    out = {}
    good_all = n_all = 0
    for tag, path, expect in SCENES:
        ok = open_scene(path)
        d, v, st = show_3d()
        raise_dlg(d)
        info = dict(open=ok, wait=st, api=api_in_use(v), meshes=len(v._scene.meshes),
                    tris=int(v._scene.triangles), qsize=(v._quick.width(), v._quick.height()))
        good = n = 0
        per = {}
        for cam in ('Corner', 'Front'):
            d._on_view(cam)
            pump(0.8)
            cand = visible_targets(v)
            for cls in ('wall', 'opening', 'wall-in-opening-box', 'roof'):
                pts = list(cand.get(cls, []))
                random.shuffle(pts)
                pts = pts[:8]
                okn = 0
                fails = []
                for x, y, uid in pts:
                    sel = click(v, x, y)
                    if cls == 'roof':
                        hit = sel is not None and sel.get('uid') == -1 and sel.get('plane') is not None
                    else:
                        hit = sel is not None and sel.get('uid') == uid
                    okn += bool(hit)
                    if not hit:
                        fails.append(((x, y), uid, None if sel is None else (sel.get('uid'), sel.get('part'))))
                per['%s/%s' % (cam, cls)] = '%d/%d' % (okn, len(pts))
                if fails:
                    per['%s/%s fails' % (cam, cls)] = fails[:4]
                good += okn
                n += len(pts)
        # QB-15s: a dirty drawing after the clicks (a 3D click taken as a drag-edit) is what
        # made the next open_scene prompt; record it so a repeat is diagnosable.
        info.update(score='%d/%d' % (good, n), expect=expect, per=per,
                    dirty=bool(getattr(WIN, '_document_is_dirty', lambda: None)()),
                    pass_=good == n == expect)
        P('PICKS', tag, info['score'], 'expect', expect, info['api'])
        out[tag] = info
        good_all += good
        n_all += n
        d.reject()
        pump(0.3)
    return dict(scenes=out, total='%d/%d' % (good_all, n_all),
                pass_=good_all == n_all == 253)


def fps_qtimer(v, seconds=3.0, step=0.01):
    n0 = v.frame_count(); t0 = time.perf_counter()
    loop = QEventLoop(); t = QTimer(); t.setInterval(1)

    def tick():
        v._cam['az'] = v._cam.get('az', 0) + step
        v.update()
        if time.perf_counter() - t0 >= seconds:
            t.stop(); loop.quit()
    t.timeout.connect(tick); t.start(); loop.exec()
    dt = time.perf_counter() - t0
    return (v.frame_count() - n0) / dt if dt > 0 else 0.0


_SOFTWARE_GL = re.compile(r'llvmpipe|softpipe|swiftshader|gdi generic|microsoft basic render'
                          r'|software rasterizer|mesa offscreen', re.I)


def fps_environment(v, d):
    """What the fps number was measured on: QPA platform, GL strings, core
    profile, screen refresh.  valid=False unless the platform is 'windows' and
    (DennGL) a hardware GL context drew the frames."""
    from PySide6.QtGui import QSurfaceFormat
    plat = QGuiApplication.platformName()
    env = dict(platform=plat, kind=getattr(d, 'renderer_kind', None))
    try:
        scr = (d.screen() if d is not None else None) or QGuiApplication.primaryScreen()
        env['screen'] = scr.name()
        env['refresh_hz'] = round(float(scr.refreshRate()), 1)
    except Exception:
        pass
    st = v.stats() if callable(getattr(v, 'stats', None)) else {}
    g = st.get('gl', {}) or {}
    env.update(gl_vendor=g.get('vendor', ''), gl_renderer=g.get('renderer', ''),
               gl_version=g.get('version', ''), frame_ms_cpu=st.get('frame_ms'),
               draws=st.get('draws'), passes=st.get('passes'), forward=st.get('forward'),
               pass_ms={k: round(float(x), 3) for k, x in (st.get('pass_ms') or {}).items()})
    try:
        ctx = v._canvas.context()
        fmt = ctx.format() if ctx is not None else None
        if fmt is not None:
            env['gl_profile'] = {QSurfaceFormat.OpenGLContextProfile.CoreProfile: 'core',
                                 QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile: 'compat'
                                 }.get(fmt.profile(), 'none')
            env['gl_format'] = '%d.%d' % (fmt.majorVersion(), fmt.minorVersion())
            env['swap_interval'] = fmt.swapInterval()
            env['core'] = env['gl_profile'] == 'core'
    except Exception as e:
        env['gl_profile_error'] = repr(e)
    why = []
    if plat != 'windows':
        why.append('QPA platform %r (not windows)' % plat)
    if ARGS.renderer == 'denngl':
        if env['kind'] != 'denngl':
            why.append('renderer %r drew, not denngl' % env['kind'])
        if not env['gl_renderer'] or _SOFTWARE_GL.search(env['gl_renderer'] + ' ' + env['gl_vendor']):
            why.append('software or unknown GL renderer %r' % env['gl_renderer'])
    env['valid'] = not why
    env['invalid_reason'] = '; '.join(why)
    return env


def run_fps():
    open_scene(SCENES[0][1])
    d, v, st = show_3d()
    raise_dlg(d)
    base = list(getattr(v, '_faces', []) or [])
    nrep = 5
    side = int(math.ceil(math.sqrt(nrep)))
    big = []
    for i in range(nrep):
        dx, dy = (i % side) * 3000.0, (i // side) * 3000.0
        for fc in base:
            g = dict(fc)
            g['v'] = [(x + dx, y + dy, z) for x, y, z in fc['v']]
            big.append(g)
    v.set_model(big, reset=True)
    t1 = time.time()
    while time.time() - t1 < 8:
        app.processEvents()
        sc = getattr(v, '_scene', None)
        if sc is not None and getattr(sc, 'triangles', 0):
            break
        time.sleep(0.1)
    pump(0.8)
    if not callable(getattr(v, 'frame_count', None)):
        # e.g. offscreen QPA: DennGL is unavailable and Classic drew.  No fps number.
        env = fps_environment(v, d)
        why = env['invalid_reason'] or 'view %s has no frame counter' % type(v).__name__
        res = dict(api='', base_faces=len(base), stress_faces=len(big), fps_qtimer=[],
                   fps_median=None, bar=55, env=env, valid=False, invalid_reason=why, pass_=False)
        P('FPS INVALID', why)
        P('FPS', res)
        d.reject()
        pump(0.3)
        return res
    qt = [fps_qtimer(v) for _ in range(3)]
    med = sorted(qt)[1]
    env = fps_environment(v, d)
    res = dict(api=api_in_use(v), base_faces=len(base), stress_faces=len(big),
               tris=getattr(v._scene, 'triangles', None), fps_qtimer=[round(x, 2) for x in qt],
               fps_median=round(med, 2), bar=55, env=env, valid=env['valid'],
               invalid_reason=env['invalid_reason'], pass_=bool(env['valid'] and med >= 55))
    if not env['valid']:
        P('FPS INVALID', env['invalid_reason'])
    P('FPS', res)
    d.reject()
    pump(0.3)
    return res


def _find_pixel(v, want):
    """First stable pixel whose CPU ray hits `want(meta)`; scans the view."""
    ww, hh, classify = caster(v)
    for y in range(40, hh - 40, 6):
        for x in range(40, ww - 40, 6):
            c = classify(x, y)
            if want(c) and all(classify(x + dx, y + dy) == c
                               for dx, dy in ((5, 0), (-5, 0), (0, 5), (0, -5))):
                return x, y, c
    return None


def run_drag():
    import edit3d
    from items import WallItem
    open_scene(SCENES[1][1])
    d, v, st = show_3d()
    raise_dlg(d)
    d._on_view('Corner')
    pump(0.8)
    res = dict(api=api_in_use(v), editor=type(getattr(v, '_editor', None)).__name__)
    stack = WIN._canvas._undo_stack
    walls = [it for it in WIN._canvas.scene().items() if isinstance(it, WallItem)]
    lines0 = {id(w): edit3d.scene_line(w) for w in walls}
    # --- wall drag
    hitw = _find_pixel(v, lambda c: c[0] == 'wall')
    res['wall_pixel'] = hitw
    if hitw:
        x, y, c = hitw
        i0 = stack.index()
        q = v._quick
        mouse(q, 'move', x, y, buttons=Qt.MouseButton.NoButton)
        pump(0.05)
        mouse(q, 'press', x, y)
        pump(0.05)
        for i in range(1, 16):
            mouse(q, 'move', x + 6 * i, y + 2 * i)
            pump(0.03)
        mouse(q, 'release', x + 90, y + 30)
        pump(0.6)
        moved = [id(w) for w in walls if edit3d.scene_line(w) != lines0[id(w)]]
        res['wall'] = dict(undo_delta=stack.index() - i0, walls_moved=len(moved),
                           top=stack.text(stack.index() - 1) if stack.index() > 0 else '')
        stack.undo()
        pump(0.6)
        res['wall']['restored_after_undo'] = all(
            edit3d.scene_line(w) == lines0[id(w)] for w in walls)
        res['wall']['pass_'] = (res['wall']['undo_delta'] == 1 and len(moved) >= 1
                                and res['wall']['restored_after_undo'])
    # --- opening slide
    hito = _find_pixel(v, lambda c: c[0] == 'opening')
    res['opening_pixel'] = hito
    if hito:
        x, y, c = hito
        ops = {it: float(it.offset_in) for it in WIN._canvas.scene().items()
               if hasattr(it, 'offset_in') and hasattr(it, 'host_wall')}
        i0 = stack.index()
        q = v._quick
        mouse(q, 'press', x, y)
        pump(0.05)
        for i in range(1, 13):
            mouse(q, 'move', x + 5 * i, y)
            pump(0.03)
        mouse(q, 'release', x + 60, y)
        pump(0.6)
        changed = [it for it, o in ops.items() if abs(float(it.offset_in) - o) > 1e-6]
        res['opening'] = dict(undo_delta=stack.index() - i0, openings_moved=len(changed),
                              top=stack.text(stack.index() - 1) if stack.index() > 0 else '')
        if res['opening']['undo_delta'] == 1:
            stack.undo()
            pump(0.4)
        res['opening']['restored_after_undo'] = all(
            abs(float(it.offset_in) - o) < 1e-6 for it, o in ops.items())
        res['opening']['pass_'] = (res['opening']['undo_delta'] == 1 and len(changed) == 1
                                   and res['opening']['restored_after_undo'])
    res['pass_'] = bool(res.get('wall', {}).get('pass_') and res.get('opening', {}).get('pass_'))
    P('DRAG', res)
    d.reject()
    pump(0.3)
    return res


def run_gl():
    import viewer3d_gl as vg
    open_scene(SCENES[0][1])
    d, v, st = show_3d()
    faces = list(getattr(v, '_faces', []) or [])
    cam = dict(v._cam)
    colors = getattr(v, '_colors', None) or {}
    t0 = time.perf_counter()
    img = vg.render_image(faces, 800, 600, 1.0, cam, colors)
    ms = (time.perf_counter() - t0) * 1000
    ok = img is not None and not img.isNull()
    res = dict(faces=len(faces), ok=ok, ms=round(ms, 1), reason=vg.last_reason(),
               size=(img.width(), img.height()) if ok else None)
    if ok:
        p = _iso.RESULTS / (TAG + '-gl.png')
        img.save(str(p))
        # Not a blank frame: count distinct colours on a coarse grid.
        cols = {img.pixel(x, y) for x in range(0, img.width(), 25) for y in range(0, img.height(), 25)}
        res.update(png=str(p), distinct_colors=len(cols), pass_=len(cols) > 20)
    else:
        res['pass_'] = False
    P('GL', res)
    d.reject()
    pump(0.2)
    return res


def run_fallback():
    open_scene(SCENES[0][1])
    d, v, st = show_3d()
    first = dict(st, api=api_in_use(v) if v is not None and st.get('kind') == 'quick' else '',
                 chosen=vq.CHOSEN_API)
    res = dict(first=first)
    if ARGS.fallback == 'glfail':
        # DENNCAD_DENNGL_FAIL=init: DennGL's initializeGL fails for real and
        # the dialog must already be on Classic by the time it is shown.
        pump(1.0)
        d2 = getattr(WIN, '_viewer3d_dialog', None)
        v2 = getattr(d2, '_view', None)
        res['after'] = dict(kind=getattr(d2, 'renderer_kind', None),
                            note=getattr(d2, 'renderer_note', ''),
                            view_type=type(v2).__name__ if v2 is not None else None)
    if ARGS.fallback in ('vkfail', 'd3dfail') and st.get('kind') == 'quick':
        from PySide6.QtQuick import QQuickWindow
        # The signal Qt raises when the RHI device / swapchain cannot start;
        # QuickViewer3DWidget listens on the QQuickWidget's own signal.
        v._quick.sceneGraphError.emit(QQuickWindow.SceneGraphError.ContextNotAvailable,
                                      'CP forced %s failure' % first['api'])
        pump(1.0)
        d2, v2, st2 = show_3d(8.0)
        res['after'] = dict(st2, view_type=type(v2).__name__ if v2 is not None else None)
    if ARGS.fallback == 'novulkan':
        res['pass_'] = (st.get('kind') == 'quick' and first['api'] == 'd3d11'
                        and vq.CHOSEN_API == 'd3d11' and (st.get('meshes') or 0) > 0)
    else:
        a = res.get('after', {})
        res['pass_'] = a.get('kind') == 'classic' and a.get('view_type') == 'Viewer3DWidget'
        if a.get('kind') == 'classic':
            res['classic_gl'] = run_gl_on(d2, v2)
    P('FALLBACK', ARGS.fallback, res)
    return res


def run_gl_on(d, v):
    import viewer3d_gl as vg
    pump(0.5)
    img = v.grab().toImage()
    p = _iso.RESULTS / (TAG + '-classic.png')
    img.save(str(p))
    cols = {img.pixel(x, y) for x in range(0, img.width(), 25) for y in range(0, img.height(), 25)}
    return dict(png=str(p), distinct_colors=len(cols), gpu_failed=bool(vg._GPU and vg._GPU.failed),
                gpu_reason=vg.last_reason(), gpu_used=vg._GPU is not None and not vg._GPU.failed)


try:
    if ARGS.fallback != 'none':
        RESULT['fallback_result'] = run_fallback()
    else:
        modes = ['picks', 'fps', 'drag', 'gl'] if ARGS.mode == 'all' else ARGS.mode.split(',')
        for m in modes:
            RESULT[m] = {'picks': run_picks, 'fps': run_fps, 'drag': run_drag, 'gl': run_gl}[m]()
            _write(RESULT)
except Exception:
    import traceback
    RESULT['error'] = traceback.format_exc()
    P('ERROR', RESULT['error'])
RESULT['pyqt6_loaded_end'] = any(k.startswith('PyQt6') and v is not None for k, v in sys.modules.items())
_write(RESULT)
import gc
try:
    # Ordered close from master 83b467d (PySide6 form): 3D dialog first
    # (sets the D._shutdown latch and joins the compile thread), then the
    # main window, then processEvents twice, then gc.collect(), then a
    # normal exit. No os._exit on this path.
    WIN._denncad_exiting = True
    try:
        WIN._drop_3d_on_exit()
    except Exception:
        pass
    try:
        import viewer3d
        viewer3d.shutdown_all_3d_windows()
    except Exception:
        pass
    try:
        WIN._canvas._undo_stack.setClean()
    except Exception:
        pass
    WIN.close()
    for w in list(app.topLevelWidgets()):
        if w is not WIN:
            try:
                w.close()
            except Exception:
                pass
    app.processEvents()
    app.processEvents()
except Exception:
    pass
gc.collect()
P('DONE', TAG)
FH.flush()
# Same exit-code semantics as the previous last line: normal completion is 0.
sys.exit(0)
