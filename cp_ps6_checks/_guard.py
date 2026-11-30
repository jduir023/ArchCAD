"""Hard isolation guard + one-GPU-run lock for the live GPU harnesses (CQ, 4:03 PM CT).

live_ps6.py and soak_ps6.py call, in this order:

    _guard.acquire_gpu_lock(TAG)       # F:\\ArchCAD-gpu.lock, one GPU live run at a time
    _guard.pre_qt(root)                # after _iso.isolate(), before any QApplication
    _guard.post_qapp(app, root)        # right after QApplication(), before MainWindow

The real profile comes from the process token (GetUserProfileDirectoryW), not
from USERPROFILE / DENNCAD_OWNER_*, so an inherited or redirected environment
cannot fool the check.  Any failure prints GUARD FAIL and exits with code 3
before a window, a QSettings write or a shader cache can touch the owner's
%LOCALAPPDATA%\\DennTech\\DennCad or HKCU\\Software\\DennTech.
"""
from __future__ import annotations

import atexit
import ctypes
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

LOCK_PATH = Path(os.environ.get('DENNCAD_GPU_LOCK', r'F:\ArchCAD-gpu.lock'))
_WT = Path(__file__).resolve().parents[1]
_lock_held = False


def _fail(msg, code=3):
    sys.stderr.write('GUARD FAIL: %s\n' % msg)
    print('GUARD FAIL:', msg, flush=True)
    release_gpu_lock()
    sys.exit(code)


def real_profile():
    """The owner's real profile dir from the process token (ignores env vars)."""
    if os.name != 'nt':
        return os.path.expanduser('~')
    from ctypes import wintypes as wt
    # Private WinDLL instances: prototypes here never leak into ctypes.windll users.
    adv, uenv, k32 = ctypes.WinDLL('advapi32'), ctypes.WinDLL('userenv'), ctypes.WinDLL('kernel32')
    k32.GetCurrentProcess.restype = wt.HANDLE
    k32.CloseHandle.argtypes = [wt.HANDLE]
    adv.OpenProcessToken.argtypes = [wt.HANDLE, wt.DWORD, ctypes.POINTER(wt.HANDLE)]
    uenv.GetUserProfileDirectoryW.argtypes = [wt.HANDLE, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
    tok = wt.HANDLE()
    if not adv.OpenProcessToken(k32.GetCurrentProcess(), 0x0008, ctypes.byref(tok)):   # TOKEN_QUERY
        _fail('OpenProcessToken failed; cannot locate the real profile')
    try:
        n = wt.DWORD(1024)
        buf = ctypes.create_unicode_buffer(n.value)
        if not uenv.GetUserProfileDirectoryW(tok, buf, ctypes.byref(n)):
            _fail('GetUserProfileDirectoryW failed; cannot locate the real profile')
        return buf.value
    finally:
        k32.CloseHandle(tok)


def _n(p):
    return os.path.normcase(os.path.abspath(str(p))).rstrip('\\/')


def _under(p, root):
    a, b = _n(p), _n(root)
    return bool(p) and (a == b or a.startswith(b + os.sep))


def pre_qt(root):
    """Env redirected into ``root`` and QSettings -> INI, before any QApplication."""
    real = real_profile()
    root = str(root)
    if _under(root, real):
        _fail('scratch root %s is inside the real profile %s' % (root, real))
    for k in ('USERPROFILE', 'HOME', 'LOCALAPPDATA', 'APPDATA', 'TEMP', 'TMP'):
        v = os.environ.get(k, '')
        if not v:
            _fail('%s is empty' % k)
        if _under(v, real):
            _fail('%s=%s points into the real profile %s' % (k, v, real))
    # Pin the leak check's "owner" to the real profile, whatever was inherited.
    os.environ['DENNCAD_OWNER_USERPROFILE'] = real
    os.environ['DENNCAD_OWNER_LOCALAPPDATA'] = os.path.join(real, 'AppData', 'Local')
    os.environ['DENNCAD_OWNER_APPDATA'] = os.path.join(real, 'AppData', 'Roaming')
    if 'PySide6.QtWidgets' in sys.modules or 'PySide6.QtGui' in sys.modules:
        from PySide6.QtCore import QCoreApplication
        if QCoreApplication.instance() is not None:
            _fail('a QApplication already exists before the guard')
    # tests/_iso_settings.py: every QSettings form -> IniFormat (never the registry).
    spec = importlib.util.spec_from_file_location('_denncad_iso_settings_guard',
                                                  str(_WT / 'tests' / '_iso_settings.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.install()
    from PySide6.QtCore import QSettings
    ini = Path(root) / 'settings'
    ini.mkdir(parents=True, exist_ok=True)
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(ini))
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.SystemScope, str(ini / 'system'))
    _check_settings(root, real)
    return real


def _check_settings(root, real):
    from PySide6.QtCore import QSettings
    for args in ((), ('DennTech', 'DennCad')):
        s = QSettings(*args)
        fn = s.fileName() or ''
        if s.format() != QSettings.Format.IniFormat:
            _fail('QSettings%r format is %s, not IniFormat' % (args, s.format()))
        if fn.upper().lstrip('\\').startswith('HKEY') or not fn:
            _fail('QSettings%r goes to the registry (%s)' % (args, fn))
        if _under(fn, real) or not _under(fn, root):
            _fail('QSettings%r file %s is not under the scratch root %s' % (args, fn, root))


def post_qapp(app, root):
    """After QApplication(): Qt cache/data/temp locations and QSettings are in scratch."""
    from PySide6.QtCore import QStandardPaths
    real = real_profile()
    SL = QStandardPaths.StandardLocation
    out = {}
    for name in ('CacheLocation', 'GenericCacheLocation', 'AppLocalDataLocation',
                 'AppDataLocation', 'GenericDataLocation', 'TempLocation'):
        loc = QStandardPaths.writableLocation(getattr(SL, name)) or ''
        out[name] = loc
        if not loc:
            continue
        if _under(loc, real):
            _fail('QStandardPaths %s=%s is inside the real profile %s' % (name, loc, real))
    # HomeLocation is FOLDERID_Profile on Windows (ignores USERPROFILE); recorded, not written.
    out['HomeLocation'] = QStandardPaths.writableLocation(SL.HomeLocation) or ''
    owner_dc = os.path.join(real, 'AppData', 'Local', 'DennTech', 'DennCad')
    if _under(out.get('CacheLocation', ''), owner_dc):
        _fail('CacheLocation is the owner DennCad cache')
    _check_settings(root, real)
    print('GUARD OK real=%s cache=%s' % (real, out.get('CacheLocation')), flush=True)
    return out


# ------------------------------------------------------------------ GPU lock
def _pid_alive(pid):
    if pid <= 0:
        return False
    if os.name != 'nt':
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    from ctypes import wintypes as wt
    k32 = ctypes.WinDLL('kernel32')
    k32.OpenProcess.restype = wt.HANDLE
    k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    k32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    h = k32.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        code = wt.DWORD()
        k32.GetExitCodeProcess(h, ctypes.byref(code))
        return code.value == 259                       # STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


def acquire_gpu_lock(tag, wait_s=None):
    """Exclusive F:\\ArchCAD-gpu.lock (pid, tag, start). Waits for a live holder
    (DENNCAD_GPU_LOCK_WAIT seconds, default 1200), takes over a stale one, else exits 4."""
    global _lock_held
    if _lock_held:
        return
    wait_s = float(os.environ.get('DENNCAD_GPU_LOCK_WAIT', '1200') if wait_s is None else wait_s)
    t0 = time.time()
    said = False
    while True:
        try:
            fd = os.open(str(LOCK_PATH), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                info = json.loads(LOCK_PATH.read_text(encoding='utf-8') or '{}')
            except (OSError, ValueError):
                info = {}
            pid = int(info.get('pid', 0) or 0)
            if pid and not _pid_alive(pid):
                print('GPU LOCK stale (pid %s, %s); taking over' % (pid, info.get('tag')), flush=True)
                try:
                    LOCK_PATH.unlink()
                except OSError:
                    pass
                continue
            if not pid and time.time() - LOCK_PATH.stat().st_mtime > 30:
                try:
                    LOCK_PATH.unlink()      # unreadable and old: stale
                except OSError:
                    pass
                continue
            if not said:
                print('GPU LOCK held by pid %s (%s) since %s; waiting' % (
                    pid, info.get('tag'), info.get('start')), flush=True)
                said = True
            if time.time() - t0 > wait_s:
                print('GUARD FAIL: GPU lock busy for %.0fs (pid %s, %s)' % (wait_s, pid, info.get('tag')), flush=True)
                sys.exit(4)
            time.sleep(2.0)
            continue
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump({'pid': os.getpid(), 'tag': tag, 'start': time.strftime('%Y-%m-%d %H:%M:%S'),
                       'host': os.environ.get('COMPUTERNAME', ''), 'script': sys.argv[0]}, f)
        _lock_held = True
        atexit.register(release_gpu_lock)
        print('GPU LOCK acquired %s (waited %.1fs)' % (LOCK_PATH, time.time() - t0), flush=True)
        return


def release_gpu_lock():
    global _lock_held
    if not _lock_held:
        return
    try:
        info = json.loads(LOCK_PATH.read_text(encoding='utf-8') or '{}')
        if int(info.get('pid', 0) or 0) == os.getpid():
            LOCK_PATH.unlink()
    except (OSError, ValueError):
        pass
    _lock_held = False