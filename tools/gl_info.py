"""Print the GL vendor / renderer / version / extensions to a file (CQ-14).

    python tools\\gl_info.py [out.txt]

For Wren's OMEGA-MINI capture. Read-only: makes a throw-away OpenGL context
(moderngl standalone, then Qt's QOpenGLContext on a QOffscreenSurface for the
3.3 core profile DennGL asks for) and writes what the driver reports. Writes
nothing else: no QSettings, registry, cache or temp files.

Needs no QT_QPA_PLATFORM setting and never hangs: each probe runs in its own
child process with a timeout (PROBE_TIMEOUT_S).  The Qt probe tries the native
'windows' platform first (QT_QPA_PLATFORM cleared), then 'offscreen'; the
platform each probe used is recorded.  The main process never imports Qt.
Default output: gl_info-<COMPUTERNAME>-<yyyymmdd-HHMMSS>.txt in the current dir.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def _moderngl_info():
    try:
        import gpu
        return gpu.standalone_info()
    except Exception as exc:
        return {'error': f'{type(exc).__name__}: {exc}'}


def _qt_info():
    """GL strings from a Qt 3.3 core context (the DennGL canvas format)."""
    try:
        from PySide6.QtGui import QGuiApplication, QOffscreenSurface, QOpenGLContext, QSurfaceFormat
    except Exception as exc:
        return {'error': f'PySide6: {exc}'}
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setDepthBufferSize(24)
    ctx = QOpenGLContext()
    ctx.setFormat(fmt)
    if not ctx.create():
        return {'error': 'QOpenGLContext.create() failed'}
    surf = QOffscreenSurface()
    surf.setFormat(ctx.format())
    surf.create()
    if not ctx.makeCurrent(surf):
        return {'error': 'makeCurrent failed'}
    try:
        f = ctx.functions()
        got = ctx.format()
        out = {
            'vendor': f.glGetString(0x1F00), 'renderer': f.glGetString(0x1F01),
            'version': f.glGetString(0x1F02), 'glsl': f.glGetString(0x8B8C),
            'format_version': '%d.%d' % (got.majorVersion(), got.minorVersion()),
            'profile': str(got.profile()).split('.')[-1],
            'is_opengl_es': bool(ctx.isOpenGLES()),
            'platform': app.platformName(),
        }
        try:
            import moderngl
            mctx = moderngl.create_context(require=330)
            import gpu
            info = gpu.full_info(mctx)
            out['tier'] = info['tier']
            out['max_samples'] = info['max_samples']
            out['max_texture_size'] = info['max_texture_size']
            out['extensions_count'] = len(info['extensions'])
            mctx.release()
        except Exception as exc:
            out['moderngl_attach'] = f'{type(exc).__name__}: {exc}'
        return out
    finally:
        ctx.doneCurrent()


PROBE_TIMEOUT_S = 25.0


def _probe_child(kind, qpa=None):
    """Run one probe in a child process (timeout, never hangs). Returns a dict."""
    env = dict(os.environ)
    env.pop('QT_QPA_PLATFORM', None)
    if qpa:
        env['QT_QPA_PLATFORM'] = qpa
    try:
        p = subprocess.run([sys.executable, os.path.abspath(__file__), '--probe', kind],
                           env=env, capture_output=True, text=True, timeout=PROBE_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return {'error': f'probe {kind} timed out after {PROBE_TIMEOUT_S:.0f}s', 'qpa': qpa or 'native'}
    for line in reversed((p.stdout or '').splitlines()):
        if line.startswith('GLINFO '):
            try:
                d = json.loads(line[7:])
                d.setdefault('qpa_requested', qpa or 'native')
                return d
            except ValueError:
                break
    tail = ((p.stderr or '') + (p.stdout or '')).strip().splitlines()[-3:]
    return {'error': f'probe {kind} rc={p.returncode}: ' + ' | '.join(tail), 'qpa_requested': qpa or 'native'}


def _qt_info_any():
    tried = []
    for qpa in (None, 'offscreen'):
        r = _probe_child('qt', qpa)
        if 'error' not in r:
            if tried:
                r['earlier_attempts'] = tried
            return r
        tried.append(r)
    return {'error': 'no Qt 3.3 core context', 'attempts': tried}


def main(argv):
    if len(argv) > 2 and argv[1] == '--probe':
        fn = {'mgl': _moderngl_info, 'qt': _qt_info}[argv[2]]
        print('GLINFO ' + json.dumps(fn(), default=str), flush=True)
        return 0
    stamp = _dt.datetime.now().strftime('%Y%m%d-%H%M%S')
    host = os.environ.get('COMPUTERNAME') or platform.node() or 'host'
    out = Path(argv[1]) if len(argv) > 1 else Path(f'gl_info-{host}-{stamp}.txt')
    mg = _probe_child('mgl')
    qt = _qt_info_any()
    exts = mg.pop('extensions', []) if isinstance(mg, dict) else []
    lines = [
        f'DennCad gl_info  {stamp}  host={host}',
        f'python={sys.version.split()[0]}  os={platform.platform()}',
        f"tier (auto)      : {mg.get('tier', qt.get('tier', '?'))}",
        f"vendor           : {mg.get('vendor', qt.get('vendor', ''))}",
        f"renderer         : {mg.get('renderer', qt.get('renderer', ''))}",
        f"version          : {mg.get('version', qt.get('version', ''))}",
        f"glsl             : {mg.get('glsl', '') or qt.get('glsl', '')}",
        f"max_texture_size : {mg.get('max_texture_size', '')}",
        f"max_samples      : {mg.get('max_samples', '')}",
        f"max_anisotropy   : {mg.get('max_anisotropy', '')}",
        '',
        'moderngl standalone: ' + json.dumps(mg, default=str),
        'qt 3.3 core       : ' + json.dumps(qt, default=str),
        '',
        f'extensions ({len(exts)}):',
    ] + [f'  {e}' for e in exts]
    out.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f'wrote {out.resolve()}')
    print('\n'.join(lines[:10]))
    return 0 if 'error' not in mg else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
