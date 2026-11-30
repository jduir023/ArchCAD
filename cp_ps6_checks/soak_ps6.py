# -*- coding: utf-8 -*-
"""DennGL / Quick soak (QB-14).

Gate (CQ 1:23 PM CT, Wren's existing soak): 7 rounds x 6 scenes
(42 opens), on both machines; private-memory growth reported;
faulthandler empty; clean exit (no os._exit). Phase 4 adds
"no growth > 10%".

This is a GPU/GUI live script. GPU live gates are held until the
Phase 1 core lands; do not run it now.
Uses cp_ps6_checks/_iso.py isolation + CacheLocation assert.
Never touches %LOCALAPPDATA%\\DennTech\\DennCad, PID 35932, or
E:\\Joes_Denncad. No os._exit.

Six scene tags, same names as the walk soak: house, samplehouse, kylemon,
garage30x40, finishes, polebarn. Paths are arguments; this file does not
invent default paths for samplehouse or kylemon.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import sys
import time
from pathlib import Path

# Isolate before Qt.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _iso  # noqa: E402

ap = argparse.ArgumentParser(description="DennCad 3D soak (QB draft)")
ap.add_argument("--renderer", default="denngl", choices=["quick", "denngl", "classic"])
ap.add_argument("--api", default="auto", choices=["auto", "vulkan", "d3d11"])
ap.add_argument("--tier", default="", choices=["", "ultra", "high", "medium", "low", "auto"])
ap.add_argument("--rounds", type=int, default=7)  # Wren: 7 rounds x 6 scenes (42 opens)
ap.add_argument("--house", required=True)
ap.add_argument("--garage", required=True)
ap.add_argument("--finishes", required=True)
ap.add_argument("--sample", required=True)
ap.add_argument("--kylemon", required=True)
ap.add_argument("--watchdog", type=float, default=0.0,
                help="unused reserved; this script does not call os._exit")
ARGS = ap.parse_args()

TAG = "soak-%s-%s-r%s-tier%s" % (
    ARGS.renderer, ARGS.api, ARGS.rounds, ARGS.tier if ARGS.tier else "default",
)
import _guard  # noqa: E402  (hard isolation guard + F:\ArchCAD-gpu.lock)
_guard.acquire_gpu_lock(TAG)
ROOT = _iso.isolate(TAG)
_guard.pre_qt(ROOT)   # QSettings -> INI (tests/_iso_settings.py), env not in the real profile
os.environ.pop("QT_QPA_PLATFORM", None)
# DENNCAD_RENDERER (final name) picks the 3D view; DENNCAD_3D is the older
# Quick on/off switch and is never set here.
os.environ.pop("DENNCAD_3D", None)
if ARGS.renderer == "quick":
    os.environ.pop("DENNCAD_RENDERER", None)
else:
    os.environ["DENNCAD_RENDERER"] = ARGS.renderer
if ARGS.tier and ARGS.tier != "auto":
    os.environ["DENNCAD_TIER"] = ARGS.tier
else:
    os.environ.pop("DENNCAD_TIER", None)
if ARGS.api in ("vulkan", "d3d11") and ARGS.renderer == "quick":
    os.environ["DENNCAD_3D_API"] = ARGS.api
else:
    os.environ.pop("DENNCAD_3D_API", None)

_iso.use_tree()
import faulthandler  # noqa: E402
_iso.RESULTS.mkdir(parents=True, exist_ok=True)
FH = open(_iso.RESULTS / (TAG + ".faults.txt"), "w", encoding="utf-8")
faulthandler.enable(FH)

import d3d_shader_cache as dsc  # noqa: E402
if hasattr(dsc, "isolate_qt_caches"):
    dsc.isolate_qt_caches()

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

app = QApplication.instance() or QApplication(sys.argv)
_guard.post_qapp(app, ROOT)   # hard-fail: CacheLocation / QSettings in the real profile or HKCU
CACHELOC = _iso.assert_isolated(app)
if hasattr(dsc, "assert_cache_location_isolated"):
    dsc.assert_cache_location_isolated()
QSettings().setValue("disclaimer_seen", True)
QSettings().sync()

# Working-set / private bytes. Same fields Wren's soak reports.
class PMC(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("PageFaultCount", wt.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]


def mem():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    k32.GetCurrentProcess.restype = ctypes.c_void_p
    psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(PMC), wt.DWORD
    ]
    psapi.GetProcessMemoryInfo.restype = wt.BOOL
    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    ok = psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb)
    if not ok:
        return None
    return dict(
        priv_mb=round(c.PrivateUsage / 2 ** 20, 1),
        ws_mb=round(c.WorkingSetSize / 2 ** 20, 1),
        peak_ws_mb=round(c.PeakWorkingSetSize / 2 ** 20, 1),
        peak_priv_mb=round(c.PeakPagefileUsage / 2 ** 20, 1),
    )


def P(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def pump(s=0.05):
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < s:
        app.processEvents()
        time.sleep(0.01)


def discard_boxes():
    n = 0
    for box in list(app.topLevelWidgets()):
        if isinstance(box, QMessageBox) and box.isVisible():
            btn = box.button(QMessageBox.StandardButton.Discard) or box.button(
                QMessageBox.StandardButton.Cancel
            )
            if btn is not None:
                btn.click()
                n += 1
    return n


def wait_scene(win, timeout=15.0):
    t0 = time.time()
    last = {}
    while time.time() - t0 < timeout:
        try:
            win._act_show_3d()
        except Exception as e:
            last["err"] = repr(e)
        app.processEvents()
        d = getattr(win, "_viewer3d_dialog", None)
        v = getattr(d, "_view", None) if d is not None else None
        sc = getattr(v, "_scene", None) if v is not None else None
        try:
            vis = bool(d.isVisible()) and float(d.windowOpacity()) >= 0.95
        except Exception:
            vis = False
        kind = getattr(d, "renderer_kind", None) if d is not None else None
        meshes = len(sc.meshes) if sc is not None else None
        last = dict(vis=vis, kind=kind, meshes=meshes,
                    view=type(v).__name__ if v is not None else None)
        if vis and (kind == "classic" and v is not None):
            pump(0.3)
            return d, v, last
        if vis and sc is not None and (time.time() - t0 > 2.0 or (
            v is not None and hasattr(v, "warm_done") and v.warm_done()
        )):
            if ARGS.tier and v is not None and hasattr(v, "set_quality"):
                v.set_quality(ARGS.tier)
                pump(0.2)
            pump(0.3)
            return d, v, last
        time.sleep(0.05)
    return (getattr(win, "_viewer3d_dialog", None),
            getattr(getattr(win, "_viewer3d_dialog", None), "_view", None),
            last)


def close_view(d):
    if d is None:
        return
    try:
        d.reject()
    except Exception:
        try:
            d.close()
        except Exception:
            pass
    pump(0.3)


def main():
    from mainwindow import MainWindow

    FILES = [
        ("house", ARGS.house),
        ("samplehouse", ARGS.sample),
        ("kylemon", ARGS.kylemon),
        ("garage30x40", ARGS.garage),
        ("finishes", ARGS.finishes),
        ("polebarn", None),
    ]
    win = MainWindow()
    win.show()
    pump(0.2)
    start = mem()
    P("START", TAG, "cache", CACHELOC, "mem", start)
    cycles = []
    ok_n = fail_n = 0
    k = 0
    for rnd in range(ARGS.rounds):
        for tag, path in FILES:
            k += 1
            rec = dict(k=k, round=rnd + 1, tag=tag, mem_before=mem())
            t0 = time.perf_counter()
            try:
                if path:
                    rec["open"] = bool(win._canvas.open_project(str(path)))
                    discard_boxes()
                else:
                    win._start_pole()
                    pump(0.3)
                    rec["discard_clicks"] = discard_boxes()
                    rec["open"] = True
                d, v, st = wait_scene(win)
                rec["wait"] = st
                rec["ready"] = bool(st.get("vis") and (st.get("meshes") or 0) > 0)
                close_view(d)
                if rec["ready"]:
                    ok_n += 1
                else:
                    fail_n += 1
            except Exception as e:
                rec["error"] = repr(e)
                fail_n += 1
                discard_boxes()
            rec["sec"] = round(time.perf_counter() - t0, 3)
            rec["mem_after"] = mem()
            P("OPEN", rec["k"], rec["tag"], rec.get("ready"), rec["sec"], rec["mem_after"])
            cycles.append(rec)
    end = mem()
    growth = None
    if start and end and start.get("priv_mb"):
        growth = round((end["priv_mb"] - start["priv_mb"]) / start["priv_mb"], 4)
    result = dict(
        tag=TAG, renderer=ARGS.renderer, api=ARGS.api, tier=ARGS.tier,
        rounds=ARGS.rounds, opens=k, ok=ok_n, fail=fail_n,
        cache_location=CACHELOC,
        mem_start=start, mem_end=end, priv_growth=growth,
        # Phase 4 bar is "no growth > 10%"; reported here, not failed in this draft.
        growth_bar=0.10,
        faults_path=str(_iso.RESULTS / (TAG + ".faults.txt")),
        cycles=cycles,
        pass_=fail_n == 0 and k == ARGS.rounds * 6,
    )
    path = _iso.RESULTS / (TAG + ".json")
    path.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    P("DONE", path, "pass", result["pass_"], "growth", growth)
    # Ordered close: 3D dialog already closed; processEvents; no os._exit.
    try:
        win.close()
    except Exception:
        pass
    pump(0.3)
    return 0 if result["pass_"] else 1


if __name__ == "__main__":
    sys.exit(main())
