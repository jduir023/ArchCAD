"""Pass plug-in slots (CP).  QB (qb-rend-veg) adds passes without editing CP files.

Discovery: at import of denngl_passes every ``denngl_passes/veg_*.py`` and
``denngl_passes/atmos_*.py`` is imported (sorted by file name).  A module exposes
``PASSES = [PassClass, ...]``; every class needs ``slot = 'pre_opaque'``, ``'veg'`` or ``'post_hdr'``
and may set ``order`` (int, default 0; lower runs first inside its slot).
A module that is missing, fails to import, has no PASSES, or a class with a bad slot is
skipped and logged (PLUGIN_STATUS keeps the record), never fatal.
DENNCAD_DENNGL_PLUGINS=0 turns discovery off.

Slots in PASS_ORDER (see __init__.py):
  'pre_opaque' - right before OpaquePBRPass (after shadows, prepass and SSAO): nothing of the
               scene MRT is drawn yet.  Publish per-frame inputs the core passes read in the same
               frame, e.g. frame.targets['veg_mask'] = {'tex', 'rect'} (ground + grass cards
               sample it) or frame.targets['shadow_casters_extra'] (read by ShadowCSMPass, which
               ran earlier: picked up from the next frame).  No drawing into the scene here.
  'veg'      - right after GrassPass: OpaquePBR + Grass have drawn, the scene MRT is bound as
               frame.targets['main_fbo'] (hdr, normal+rough, velocity, spec weight; depth
               attached), before SkyBackground, MSAA Resolve and the post chain
               (SSR / Glass / TAA).  Draw opaque geometry here, writing all 4 MRT outputs.
  'post_hdr' - after TAA, right before TonemapPass: frame.targets['hdr'] is the linear HDR
               texture (TAA-resolved on High/Ultra).  Bloom / atmosphere work here, before
               exposure and ACES.  Replace frame.targets['hdr'] with your own output texture
               (do not write into the input you are sampling).
Plug-in classes subclass base.Pass (name, budget_ms, setup/resize/run/_run/release).

Runtime guard: plug-in classes are wrapped so an exception in setup/resize/run/release is
logged once and disables that one pass (it becomes a no-op).  The core passes keep running
and the widget never falls back to the forward pass because of a plug-in."""
from __future__ import annotations

import importlib
import importlib.util
import logging
import os
import sys
from pathlib import Path

LOG = logging.getLogger('denngl_passes.plugins')
SLOTS = ('pre_opaque', 'veg', 'post_hdr')
PREFIXES = ('veg_', 'atmos_')
PLUGIN_STATUS: list = []     # dicts: module, ok, passes / error


def _guarded(cls):
    """Subclass of a plug-in pass whose failures disable only that pass."""
    def _fail(self, where, exc):
        if not getattr(self, '_cp_plugin_failed', None):
            LOG.exception('DennGL plug-in pass %s failed in %s; pass disabled',
                          getattr(self, 'name', type(self).__name__), where)
        self._cp_plugin_failed = f'{where}: {type(exc).__name__}: {exc}'

    def setup(self, gpu):
        try:
            cls.setup(self, gpu)
        except Exception as exc:
            _fail(self, 'setup', exc)

    def resize(self, w, h):
        if getattr(self, '_cp_plugin_failed', None):
            return
        try:
            cls.resize(self, w, h)
        except Exception as exc:
            _fail(self, 'resize', exc)

    def run(self, frame):
        if getattr(self, '_cp_plugin_failed', None):
            return
        try:
            cls.run(self, frame)
        except Exception as exc:
            _fail(self, 'run', exc)

    def release(self):
        try:
            cls.release(self)
        except Exception as exc:
            LOG.warning('DennGL plug-in pass %s release failed: %s', getattr(self, 'name', cls.__name__), exc)

    ns = {'setup': setup, 'resize': resize, 'run': run, 'release': release,
          '_cp_plugin': True, '_cp_plugin_base': cls, '__module__': cls.__module__,
          '__doc__': cls.__doc__}
    return type(cls.__name__, (cls,), ns)


def _load(path: Path, package: str | None):
    stem = path.stem
    if package:
        return importlib.import_module(f'{package}.{stem}')
    name = f'_cp_plugin_{stem}'
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return mod


def discover(directory=None, package: str | None = __package__, status=None):
    """Plug-in pass classes found in ``directory`` (default: this package), as a list of
    (slot, order, module_name, cls) with cls already guarded.  Never raises."""
    status = PLUGIN_STATUS if status is None else status
    found = []
    if os.environ.get('DENNCAD_DENNGL_PLUGINS', '1').strip() == '0':
        return found
    try:
        d = Path(directory) if directory is not None else Path(__file__).resolve().parent
        files = sorted(p for p in d.glob('*.py') if p.name.startswith(PREFIXES))
    except Exception as exc:
        LOG.warning('DennGL plug-in scan failed: %s', exc)
        status.append({'module': str(directory), 'ok': False, 'error': f'scan: {exc}'})
        return found
    for path in files:
        rec = {'module': path.stem, 'ok': False}
        status.append(rec)
        try:
            mod = _load(path, package)
        except BaseException as exc:          # SyntaxError, ImportError, SystemExit ...
            if isinstance(exc, KeyboardInterrupt):
                raise
            LOG.warning('DennGL plug-in %s skipped (import failed): %s: %s', path.name, type(exc).__name__, exc)
            rec['error'] = f'import: {type(exc).__name__}: {exc}'
            continue
        passes = getattr(mod, 'PASSES', None)
        if not isinstance(passes, (list, tuple)) or not passes:
            LOG.warning('DennGL plug-in %s skipped: no PASSES list', path.name)
            rec['error'] = 'no PASSES'
            continue
        ok = []
        for cls in passes:
            slot = getattr(cls, 'slot', None)
            if not isinstance(cls, type) or slot not in SLOTS or not callable(getattr(cls, 'run', None)):
                LOG.warning('DennGL plug-in %s: %r skipped (slot %r not in %s)', path.name, cls, slot, SLOTS)
                rec.setdefault('skipped', []).append(repr(cls))
                continue
            try:
                order = int(getattr(cls, 'order', 0) or 0)
            except Exception:
                order = 0
            found.append((slot, order, path.stem, _guarded(cls)))
            ok.append(f'{cls.__name__}@{slot}')
        rec['ok'] = bool(ok)
        rec['passes'] = ok
    return found


def build_order(core, anchors, plugins):
    """Insert plug-in classes into the core order.  ``anchors`` maps slot -> (class, 'after'
    | 'before').  Inside a slot: by order, then module name, then discovery order."""
    out = list(core)
    for slot in SLOTS:
        cls_list = [c for s, o, m, c in sorted(
            ((s, o, m, c) for s, o, m, c in plugins if s == slot), key=lambda t: (t[1], t[2]))]
        if not cls_list:
            continue
        anchor, where = anchors[slot]
        i = out.index(anchor) + (1 if where == 'after' else 0)
        out[i:i] = cls_list
    return out
