"""On-disk IBL bake cache (CP).

Stores the SkyIBLPass bake (env equirect mip 0, irradiance map, prefilter atlas as float16,
plus the 9-term SH and the horizon colour) as one .npz per bake key, so a sky/hour already
seen skips the GPU bake on the next start.

Where: QStandardPaths CacheLocation / 'denngl-ibl' ONLY, and only when that location is
proven isolated: the isolation harness (cp_ps6_checks/_iso.py) records the owner's real
LOCALAPPDATA in DENNCAD_OWNER_LOCALAPPDATA, and CacheLocation must not be under it (nor under
the owner's USERPROFILE).  Without that proof (e.g. the shipped app before CQ decides the
policy) the cache is off and bakes stay in memory.  No QSettings, no registry, no network.
Files are written atomically (temp + os.replace) and read with allow_pickle=False.
"""
from __future__ import annotations

import hashlib
import os

import numpy as np

VERSION = 1
SUBDIR = 'denngl-ibl'
_SHADERS = ('ibl_env.frag', 'ibl_irradiance.frag', 'ibl_prefilter.frag', 'sky_model', 'common', 'ibl')


def _norm(p):
    return os.path.normcase(os.path.abspath(str(p)))


def _under(path, root):
    if not root:
        return False
    a, b = _norm(path), _norm(root)
    return a == b or a.startswith(b.rstrip('\\/') + os.sep)


def cache_dir():
    """The isolated cache directory, or None (cache off)."""
    owner_local = os.environ.get('DENNCAD_OWNER_LOCALAPPDATA', '').strip()
    owner_home = os.environ.get('DENNCAD_OWNER_USERPROFILE', '').strip()
    if not owner_local:
        return None                      # isolation not proven
    try:
        from PySide6.QtCore import QStandardPaths
        base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
    except Exception:
        return None
    if not base or _under(base, owner_local) or _under(base, owner_home):
        return None
    return os.path.join(base, SUBDIR)


def _source_hash():
    from .frame_view import SHADER_DIR
    h = hashlib.sha256()
    for name in _SHADERS:
        try:
            with open(os.path.join(SHADER_DIR, name + '.glsl'), 'rb') as f:
                h.update(f.read())
        except OSError:
            h.update(name.encode())
    return h.hexdigest()[:16]


def _portable(v):
    """Absolute HDRI paths -> basename + size, so the key does not depend on the install dir."""
    if isinstance(v, str) and (os.sep in v or '/' in v):
        try:
            return f'{os.path.basename(v)}:{os.path.getsize(v)}'
        except OSError:
            return os.path.basename(v)
    if isinstance(v, (tuple, list)):
        return tuple(_portable(x) for x in v)
    return v


def cache_key(bake_key):
    h = hashlib.sha256(repr((VERSION, _portable(bake_key), _source_hash())).encode())
    return h.hexdigest()[:32]


def path_for(key):
    d = cache_dir()
    return os.path.join(d, key + '.npz') if d else None


def load(key):
    p = path_for(key)
    if not p or not os.path.isfile(p):
        return None
    try:
        with np.load(p, allow_pickle=False) as z:
            return {k: z[k] for k in ('env', 'irr', 'pref', 'sh', 'horizon')}
    except Exception:
        return None


def save(key, arrays):
    p = path_for(key)
    if not p:
        return False
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + f'.{os.getpid()}.tmp'
        with open(tmp, 'wb') as f:
            np.savez(f, **arrays)
        os.replace(tmp, p)
        return True
    except Exception:
        try:
            os.remove(tmp)
        except Exception:
            pass
        return False
