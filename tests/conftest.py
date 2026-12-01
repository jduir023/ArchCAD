"""tests/ conftest (CQ int6): per-test top-level widget reaper.

pytest never runs a Qt event loop, so a window a test makes and drops, or a widget the app retires
with deleteLater(), stays alive as a hidden top-level for the rest of the session.  A reverse full
run left ~12.5k of them and the first QMessageBox then took ~6 s to show (QB round 10 list:
queens biatch/projects/denngl-veg-20261130/round10-widget-leak-list.md).

After each test the autouse fixture below:
  1. closes + deleteLaters every *new*, parentless top-level that is a QMainWindow / QDialog or a
     widget class from this project (MainWindow, Viewer3DDialog, CADCanvas, ...), and
  2. flushes DeferredDelete (QCoreApplication.sendPostedEvents(None, DeferredDelete)), which is
     what the app's own event loop does between events.

Kept alive (never touched):
  - top-levels that existed before the test started (module / session windows made earlier),
  - anything reachable from a non-function-scoped fixture value or from the test module's
    globals (so a module-scoped or module-cached window made during this test survives),
  - Qt's own popups / tooltips / menus (not in the class filter),
  - tests marked @pytest.mark.keep_windows.
MainWindow is hidden before close() so closeEvent never prompts; its normal close path then drops
the kept 3D dialog with the dxbc worker joined.  No QApplication is created here.

The root conftest.py imports this fixture so the root-level test_*.py files get it too.
"""
from __future__ import annotations

import pytest

_PROTECT_DEPTH = 3


def _reachable_ids(roots):
    seen, out = set(), set()
    stack = [(r, 0) for r in roots]
    while stack:
        o, d = stack.pop()
        if id(o) in seen or o is None:
            continue
        seen.add(id(o))
        out.add(id(o))
        if d >= _PROTECT_DEPTH or isinstance(o, (str, bytes, int, float, bool, type)):
            continue
        kids = ()
        if isinstance(o, dict):
            kids = list(o.values())
        elif isinstance(o, (list, tuple, set, frozenset)):
            kids = list(o)
        else:
            dct = getattr(o, '__dict__', None)
            if isinstance(dct, dict) and not isinstance(o, type(pytest)):
                kids = list(dct.values())
        stack.extend((k, d + 1) for k in kids)
    return out


def _test_modules():
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    out = []
    for m in list(sys.modules.values()):
        f = getattr(m, '__file__', None)
        if not f:
            continue
        try:
            p = Path(f).resolve()
            rel = p.relative_to(root)
        except (ValueError, OSError):
            continue
        if p.name == 'conftest.py':
            continue
        if p.name.startswith('test_') or rel.parts[0] in ('tests', 'cp_ps6_checks'):
            out.append(m)
    return out


def _protected_ids(request):
    roots = []
    item = request.node
    info = getattr(item, '_fixtureinfo', None)
    defs = getattr(info, 'name2fixturedefs', {}) or {}
    for name, val in (getattr(item, 'funcargs', None) or {}).items():
        fd = defs.get(name)
        scope = getattr(fd[-1], 'scope', 'function') if fd else 'function'
        if scope != 'function':
            roots.append(val)
    # every loaded test / test-helper module's globals (root test_*.py, tests/*, cp_ps6_checks/*):
    # e.g. tests/test_cq_rend_general.py keeps its MainWindow in _WIN for every plan test, and
    # QB's veg tests reach it through load_plan()
    for mod in _test_modules():
        roots.extend(v for k, v in vars(mod).items() if not k.startswith('__'))
    cls = getattr(item, 'cls', None)
    if cls is not None:
        roots.extend(vars(cls).values())
    return _reachable_ids(roots)


def _app():
    try:
        from PySide6.QtWidgets import QApplication
    except Exception:
        return None
    return QApplication.instance()


def _reapable(w):
    from PySide6.QtWidgets import QDialog, QMainWindow
    try:
        if w.parentWidget() is not None:
            return False
    except RuntimeError:
        return False
    if isinstance(w, (QMainWindow, QDialog)):
        return True
    return not type(w).__module__.startswith(('PySide6', 'shiboken6'))


def _addr(w):
    try:
        import shiboken6
        return shiboken6.getCppPointer(w)[0]
    except Exception:
        return id(w)


def _flush():
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _stop_dxbc():
    try:
        import d3d_shader_cache as dsc
        dsc.stop_background_compile(join=True, timeout=3.0)
    except Exception:
        pass


def reap_new_top_levels(before_ids, protected_fn):
    app = _app()
    if app is None:
        return 0
    from PySide6.QtWidgets import QMainWindow
    new = [w for w in app.topLevelWidgets() if _addr(w) not in before_ids and _reapable(w)]
    if new:
        protected = protected_fn()
        new = [w for w in new if id(w) not in protected]
    if not new:
        _flush()
        return 0
    new.sort(key=lambda w: 0 if isinstance(w, QMainWindow) else 1)   # windows drop their 3D first
    _stop_dxbc()
    n = 0
    for w in new:
        try:
            if isinstance(w, QMainWindow):
                w.hide()                         # closeEvent: no save prompt for a hidden window
            elif hasattr(w, '_on_user_close'):
                w._on_user_close = None
            w.close()
            w.deleteLater()
            n += 1
        except RuntimeError:                     # C++ side already gone
            continue
    _flush()
    _stop_dxbc()
    return n


@pytest.fixture(autouse=True)
def _cq_reap_top_levels(request):
    app = _app()
    before = {_addr(w) for w in app.topLevelWidgets()} if app is not None else set()
    yield
    if request.node.get_closest_marker('keep_windows') is not None:
        return
    reap_new_top_levels(before, lambda: _protected_ids(request))


def pytest_configure(config):
    config.addinivalue_line('markers', 'keep_windows: the per-test top-level reaper leaves this test alone')