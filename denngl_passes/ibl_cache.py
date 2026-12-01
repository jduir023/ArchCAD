"""On-disk IBL bake cache (CP).

Stores the SkyIBLPass bake (env equirect mip 0, irradiance map, prefilter atlas as float16,
plus the 9-term SH and the horizon colour) as one .npz per bake key, so a sky/hour already
seen skips the GPU bake on the next start.

Where (CQ 2:58 PM): %LOCALAPPDATA%\\DennTech\\DennCad\\ibl\\<version-hash>\\<key>.npz, where
<version-hash> covers VERSION and the IBL shader sources (a new build never reads an old bake).

When it is ON:
- shipped app: always (LOCALAPPDATA of the user running DennCad);
- our tests and gates: only when isolation is proven - the isolation harness
  (cp_ps6_checks/_iso.py) records the owner's real LOCALAPPDATA / USERPROFILE in
  DENNCAD_OWNER_LOCALAPPDATA / DENNCAD_OWNER_USERPROFILE and the resolved directory must be
  under neither.  A pytest or offscreen run WITHOUT that proof gets no cache, so our runs
  never write the owner's real cache.  DENNCAD_IBL_CACHE=0 turns it off everywhere.

Never blocks startup: reads are one small .npz (allow_pickle=False; a missing or corrupt
file is deleted and the bake is redone on the GPU), writes run on a daemon thread
(temp file + os.replace, so a crash never leaves a half file under the real name).
No QSettings, no registry, no network.
"""
from __future__ import annotations

import hashlib
import os
import sys
import threading

import numpy as np

VERSION = 3          # 3: task 7.1 sky (daylight-locus clamp, graded chroma lift, warm horizon)
APP_PATH = ('DennTech', 'DennCad', 'ibl')
ENV_SWITCH = 'DENNCAD_IBL_CACHE'
KEYS = ('env', 'irr', 'pref', 'sh', 'horizon')
_SHADERS = ('ibl_env.frag', 'ibl_irradiance.frag', 'ibl_prefilter.frag', 'sky_model', 'common', 'ibl')
_writers: list = []
_lock = threading.Lock()
stats = {'loads': 0, 'hits': 0, 'corrupt': 0, 'writes': 0, 'write_errors': 0}


def _norm(p):
    return os.path.normcase(os.path.abspath(str(p)))


def _under(path, root):
    if not root:
        return False
    a, b = _norm(path), _norm(root)
    return a == b or a.startswith(b.rstrip('\\/') + os.sep)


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


def version_hash():
    from .sky_ibl import warm_horizon_defines     # #defined into sky_model, not in its source text
    warm = sorted(warm_horizon_defines().items())
    return hashlib.sha256(f'denngl-ibl:{VERSION}:{_source_hash()}:{warm}'.encode()).hexdigest()[:16]


def production_dir(env=None):
    """%LOCALAPPDATA%\\DennTech\\DennCad\\ibl\\<version-hash> for ``env`` (default os.environ), or None."""
    env = os.environ if env is None else env
    base = str(env.get('LOCALAPPDATA', '') or '').strip()
    if not base:
        return None
    return os.path.join(base, *APP_PATH, version_hash())


def _test_run(env):
    return ('pytest' in sys.modules or bool(env.get('PYTEST_CURRENT_TEST'))
            or str(env.get('QT_QPA_PLATFORM', '')).strip().lower() == 'offscreen')


def cache_dir(env=None):
    """The cache directory to use now, or None (cache off).  See the module doc."""
    env = os.environ if env is None else env
    if str(env.get(ENV_SWITCH, '')).strip().lower() in ('0', 'off', 'false', 'no'):
        return None
    d = production_dir(env)
    if not d:
        return None
    owner_local = str(env.get('DENNCAD_OWNER_LOCALAPPDATA', '') or '').strip()
    owner_home = str(env.get('DENNCAD_OWNER_USERPROFILE', '') or '').strip()
    if owner_local or owner_home:                      # our isolation harness is active
        if _under(d, owner_local) or _under(d, owner_home):
            return None                                # not isolated: never the owner's cache
        return d
    if _test_run(env):
        return None                                    # a test without the isolation proof
    return d                                           # shipped app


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
    h = hashlib.sha256(repr((VERSION, _portable(bake_key))).encode())
    return h.hexdigest()[:32]


def path_for(key, d=None):
    d = d if d is not None else cache_dir()
    return os.path.join(d, key + '.npz') if d else None


def _valid(data):
    try:
        if set(KEYS) - set(data):
            return False
        if np.asarray(data['sh']).size != 27 or np.asarray(data['horizon']).size != 3:
            return False
        for k in ('env', 'irr', 'pref'):
            a = np.asarray(data[k])
            if a.ndim != 3 or a.shape[2] != 4 or a.size == 0 or not np.isfinite(a).all():
                return False
        return True
    except Exception:
        return False


def load(key, d=None):
    """The cached arrays, or None (missing or corrupt; a corrupt file is removed)."""
    p = path_for(key, d)
    if not p or not os.path.isfile(p):
        return None
    stats['loads'] += 1
    try:
        with np.load(p, allow_pickle=False) as z:
            data = {k: z[k] for k in KEYS}
        if _valid(data):
            stats['hits'] += 1
            return data
    except Exception:
        pass
    stats['corrupt'] += 1
    try:
        os.remove(p)
    except OSError:
        pass
    return None


def save(key, arrays, d=None):
    """Write now (atomic).  True when written."""
    p = path_for(key, d)
    if not p:
        return False
    tmp = p + f'.{os.getpid()}.{threading.get_ident()}.tmp'
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(tmp, 'wb') as f:
            np.savez(f, **arrays)
        os.replace(tmp, p)
        with _lock:
            stats['writes'] += 1
        return True
    except Exception:
        with _lock:
            stats['write_errors'] += 1
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def save_async(key, arrays, d=None):
    """Write on a daemon thread (the caller never waits on the disk).  True when queued."""
    d = d if d is not None else cache_dir()
    if not d:
        return False
    data = {k: np.array(v, copy=True) for k, v in arrays.items()}
    t = threading.Thread(target=save, args=(key, data, d), name='denngl-ibl-cache', daemon=True)
    with _lock:
        _writers[:] = [w for w in _writers if w.is_alive()]
        _writers.append(t)
    t.start()
    return True


def wait_writes(timeout=10.0):
    """Join pending background writes (checks and tests)."""
    with _lock:
        ws = list(_writers)
    for w in ws:
        w.join(timeout)
    return all(not w.is_alive() for w in ws)
