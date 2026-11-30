"""Evidence: the real main.main() path runs d3d_shader_cache under PySide6.

    .venv-ps6\\Scripts\\python.exe cp_ps6_checks\\app_path_ps6.py            # positive
    .venv-ps6\\Scripts\\python.exe cp_ps6_checks\\app_path_ps6.py --negative # must abort

CQ's main.py / MainWindow.showEvent wrap the cache calls in try/except, so
an ImportError there would be silent.  This wraps each d3d_shader_cache
entry point (it does not replace it) and records every call, return value
and exception, then lets main() run unchanged until app.exec(), where it
records CacheLocation and returns.  --negative skips isolate_qt_caches()
(LOCALAPPDATA left on the owner) and requires main() to abort with the
assert's RuntimeError before MainWindow is built.  Offscreen, isolated,
PyQt6 blocked; writes .cp_scratch/results/app-path-<mode>.json.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _iso  # noqa: E402

NEG = '--negative' in sys.argv
TAG = 'app-path-%s' % ('negative' if NEG else 'positive')
_iso.isolate(TAG)
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
_iso.use_tree()

CALLS = []
RES = dict(tag=TAG, negative=NEG)
REG_BEFORE = _iso.owner_registry_snapshot()


def _wrap(mod, name):
    real = getattr(mod, name)

    def wrapper(*a, **k):
        rec = {'fn': name}
        try:
            out = real(*a, **k)
            rec['returned'] = repr(out)
            return out
        except BaseException as e:
            rec['raised'] = '%s: %s' % (type(e).__name__, e)
            raise
        finally:
            CALLS.append(rec)
    setattr(mod, name, wrapper)


def main():
    import d3d_shader_cache as dsc
    RES['d3d_shader_cache_file'] = dsc.__file__
    if NEG:
        # Owner-side LOCALAPPDATA with the override set (importing dsc above
        # already isolated once, so undo that and skip main()'s isolate):
        # exactly the case the assert exists for.  Nothing is shown.
        os.environ['LOCALAPPDATA'] = os.environ['DENNCAD_OWNER_LOCALAPPDATA']
        # Windows resolves CacheLocation from the profile (USERPROFILE), not the
        # LOCALAPPDATA variable alone, so point the profile back too.
        os.environ['USERPROFILE'] = os.environ['DENNCAD_OWNER_USERPROFILE']
        os.environ['HOME'] = os.environ['DENNCAD_OWNER_USERPROFILE']
        dsc.isolate_qt_caches = lambda: False
    for n in ('isolate_qt_caches', 'assert_cache_location_isolated', '_ensure_quit_hook',
              'cache_location_leaks_to_owner'):
        _wrap(dsc, n)
    import main as app_main
    RES['main_file'] = app_main.__file__
    from PySide6.QtCore import QStandardPaths
    from PySide6.QtWidgets import QApplication

    def fake_exec(self=None):
        RES['cache_location'] = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.CacheLocation)
        RES['local_appdata_env'] = os.environ.get('LOCALAPPDATA')
        RES['qsettings_format'] = str(__import__('PySide6.QtCore', fromlist=['QSettings'])
                                      .QSettings().format())
        RES['qsettings_file'] = __import__('PySide6.QtCore', fromlist=['QSettings']).QSettings().fileName()
        import store_license
        RES['review_settings_file'] = store_license._review_settings().fileName()
        app = QApplication.instance()
        RES['main_window_shown'] = any(type(w).__name__ == 'MainWindow' and w.isVisible()
                                       for w in app.topLevelWidgets())
        return 0
    QApplication.exec = fake_exec
    sys.argv = [str(_iso.WT / 'main.py')]
    try:
        app_main.main()
    except SystemExit as e:
        RES['exit'] = 'SystemExit(%r)' % (e.code,)
    except RuntimeError as e:
        RES['exit'] = 'RuntimeError: %s' % e
    except Exception:
        RES['exit'] = traceback.format_exc()
    RES['calls'] = CALLS
    RES['pyqt6_loaded'] = [k for k, v in sys.modules.items() if k.startswith('PyQt6') and v is not None]
    RES['pyside6_qtcore_loaded'] = 'PySide6.QtCore' in sys.modules
    reg_after = _iso.owner_registry_snapshot()
    RES['owner_registry_values'] = len(REG_BEFORE)
    RES['owner_registry_unchanged'] = (reg_after == REG_BEFORE)
    RES['owner_registry_diff'] = sorted(k for k in set(REG_BEFORE) | set(reg_after)
                                        if REG_BEFORE.get(k) != reg_after.get(k))
    owner = _iso.owner_cache_dir()
    n = lambda p: os.path.normcase(os.path.abspath(p or ''))
    loc = RES.get('cache_location', '')
    if NEG:
        RES['pass_'] = (RES['owner_registry_unchanged'] and RES.get('exit', '').startswith('RuntimeError')
                        and any(c['fn'] == 'assert_cache_location_isolated' and 'raised' in c
                                for c in CALLS)
                        and 'cache_location' not in RES)
    else:
        fns = [c['fn'] for c in CALLS if 'raised' not in c]
        RES['pass_'] = (RES['owner_registry_unchanged'] and fns.count('isolate_qt_caches') >= 1
                        and fns.count('assert_cache_location_isolated') >= 2   # main() + showEvent
                        and '_ensure_quit_hook' in fns
                        and not any('raised' in c for c in CALLS)
                        and bool(loc) and '.cp_scratch' in loc
                        and not n(loc).startswith(n(owner))
                        and RES.get('main_window_shown') is True
                        and not RES['pyqt6_loaded'])
    _iso.RESULTS.mkdir(parents=True, exist_ok=True)
    (_iso.RESULTS / (TAG + '.json')).write_text(json.dumps(RES, indent=2, default=str), encoding='utf-8')
    print(json.dumps(RES, indent=1, default=str), flush=True)
    os._exit(0 if RES['pass_'] else 1)


main()
