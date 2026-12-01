"""Owner switches for QB's yard dressing (runtime only, never in .acad files).

Two switches, both default ON:
  foliage     trees, palms, shrubs, corner accent plants, mulch beds (+ edging), leaf litter
  yard_props  AC unit, trash cans, mailbox, satellite dish, utility pole + wires, hose reel,
              door pots + mat, splash blocks, lot decals (oil / tire stains, rust, grime)
Never switched: CP's lawn ground + grass blades, the drive / walk / sidewalk concrete (paving,
part of the plan's hardscape), fog, sky.  Pick and takeoffs never read these.

API for the 3D window (CQ):   set_foliage_enabled(on) / foliage_enabled()
                              set_yard_props_enabled(on) / yard_props_enabled()
                              generation()  -> int, bumps on every change (cache keys)
Persistence: QSettings() keys 'view/veg_foliage' and 'view/veg_yard_props' (the app's normal
settings, same as 'view/renderer_3d'); read once on first use when a QCoreApplication exists,
written by the setters with save=True.  Every DennGL veg pass reads veg_tier(), which folds the
switches in, so a change takes effect on the next frame with no reload.
"""
from __future__ import annotations

KEYS = {'foliage': 'view/veg_foliage', 'yard_props': 'view/veg_yard_props'}
_state = {'foliage': True, 'yard_props': True}
_gen = [0]
_loaded = [False]


def _as_bool(v, default=True):
    if isinstance(v, bool):
        return v
    if v is None:
        return default
    return str(v).strip().lower() not in ('0', 'false', 'no', 'off', '')


def _settings():
    try:
        from PySide6.QtCore import QCoreApplication, QSettings
    except Exception:
        return None
    if QCoreApplication.instance() is None:
        return None
    return QSettings()


def restore(force=False):
    """Load both switches from QSettings (missing keys: ON).  No-op without a Qt app."""
    if _loaded[0] and not force:
        return dict(_state)
    qs = _settings()
    if qs is None:
        return dict(_state)
    _loaded[0] = True
    new = {k: _as_bool(qs.value(key, True)) for k, key in KEYS.items()}
    if new != _state:
        _state.update(new)
        _gen[0] += 1
    return dict(_state)


def _set(name, on, save):
    restore()
    on = bool(on)
    if _state[name] != on:
        _state[name] = on
        _gen[0] += 1
    if save:
        qs = _settings()
        if qs is not None:
            qs.setValue(KEYS[name], on)
            qs.sync()
    return on


def foliage_enabled() -> bool:
    restore()
    return _state['foliage']


def yard_props_enabled() -> bool:
    restore()
    return _state['yard_props']


def set_foliage_enabled(on, save=True) -> bool:
    return _set('foliage', on, save)


def set_yard_props_enabled(on, save=True) -> bool:
    return _set('yard_props', on, save)


def state() -> tuple:
    """(foliage, yard_props) - for cache keys."""
    restore()
    return (_state['foliage'], _state['yard_props'])


def generation() -> int:
    restore()
    return _gen[0]


def _reset_for_tests():
    _state.update(foliage=True, yard_props=True)
    _loaded[0] = False
    _gen[0] += 1
