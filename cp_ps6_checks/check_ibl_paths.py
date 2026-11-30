"""IBL cache path resolution + file handling, with a FAKE LOCALAPPDATA under scratch (CP).

    .venv-rend\\Scripts\\python.exe cp_ps6_checks\\check_ibl_paths.py      (isolated, see _iso.py)

Production layout (CQ 2:58 PM): %LOCALAPPDATA%\\DennTech\\DennCad\\ibl\\<version-hash>\\.
Every check passes explicit env dicts; nothing resolves or writes the owner's real cache.
Also importable by pytest (test_* functions); results -> .cp_scratch/results/check_ibl_paths.json
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402

from denngl_passes import ibl_cache as ic  # noqa: E402


def _scratch():
    import _iso
    d = Path(_iso.SCRATCH) / 'iso' / 'ibl-paths' / 'fake-env'
    d.mkdir(parents=True, exist_ok=True)
    return d


def _owner_ibl():
    o = os.environ.get('DENNCAD_OWNER_LOCALAPPDATA', '')
    return os.path.join(o, *ic.APP_PATH) if o else None


def _arrays(v=0.5):
    return {'env': np.full((8, 16, 4), v, 'f2'), 'irr': np.full((4, 8, 4), v, 'f2'),
            'pref': np.full((8, 8, 4), v, 'f2'), 'sh': np.zeros((9, 3), 'f4'),
            'horizon': np.ones(3, 'f4')}


def test_production_dir_layout():
    fake = _scratch() / 'Local'
    d = ic.production_dir({'LOCALAPPDATA': str(fake)})
    vh = ic.version_hash()
    assert re.fullmatch(r'[0-9a-f]{16}', vh)
    assert Path(d) == fake / 'DennTech' / 'DennCad' / 'ibl' / vh, d
    assert ic.production_dir({}) is None and ic.production_dir({'LOCALAPPDATA': '  '}) is None


def test_version_hash_tracks_version():
    a = ic.version_hash()
    old = ic.VERSION
    try:
        ic.VERSION = old + 100
        assert ic.version_hash() != a
    finally:
        ic.VERSION = old
    assert ic.version_hash() == a


def test_cache_dir_policy():
    s = _scratch()
    fake = str(s / 'Local')
    prod = ic.production_dir({'LOCALAPPDATA': fake})
    shipped = {'LOCALAPPDATA': fake}
    in_pytest = 'pytest' in sys.modules
    assert ic.cache_dir(shipped) == (None if in_pytest else prod)          # shipped app: on
    iso_ok = {'LOCALAPPDATA': fake, 'DENNCAD_OWNER_LOCALAPPDATA': str(s / 'owner' / 'Local'),
              'DENNCAD_OWNER_USERPROFILE': str(s / 'owner')}
    assert ic.cache_dir(iso_ok) == prod                                     # isolation proven: on
    assert ic.cache_dir(dict(iso_ok, QT_QPA_PLATFORM='offscreen')) == prod
    assert ic.cache_dir(dict(iso_ok, DENNCAD_OWNER_LOCALAPPDATA=fake)) is None   # = owner's: off
    assert ic.cache_dir(dict(iso_ok, DENNCAD_OWNER_USERPROFILE=str(s))) is None  # under owner home
    assert ic.cache_dir(dict(shipped, QT_QPA_PLATFORM='offscreen')) is None      # test w/o proof
    assert ic.cache_dir(dict(shipped, PYTEST_CURRENT_TEST='x')) is None
    for v in ('0', 'off', 'false'):
        assert ic.cache_dir(dict(iso_ok, DENNCAD_IBL_CACHE=v)) is None
    assert ic.cache_dir({'DENNCAD_OWNER_LOCALAPPDATA': str(s / 'o')}) is None    # no LOCALAPPDATA


def test_files_roundtrip_corrupt_missing():
    d = ic.production_dir({'LOCALAPPDATA': str(_scratch() / 'Local')})
    shutil.rmtree(d, ignore_errors=True)
    k = ic.cache_key(('test', 512, 256))
    assert ic.load(k, d) is None                                 # missing -> rebuild
    assert ic.save(k, _arrays(), d)
    got = ic.load(k, d)
    assert got is not None and np.allclose(got['env'], 0.5)
    p = ic.path_for(k, d)
    with open(p, 'wb') as f:
        f.write(b'PK\x03\x04 junk')
    assert ic.load(k, d) is None and not os.path.exists(p)      # corrupt -> removed, rebuild
    bad = _arrays()
    bad['env'][0, 0, 0] = np.inf
    assert ic.save(k, bad, d) and ic.load(k, d) is None         # non-finite -> rejected
    assert ic.save_async(k, _arrays(0.25), d) and ic.wait_writes(10)
    assert np.allclose(ic.load(k, d)['irr'], 0.25)
    assert not [f for f in os.listdir(d) if f.endswith('.tmp')]
    assert all(Path(d).resolve().is_relative_to(_scratch().resolve()) for _ in [0])


def test_owner_cache_untouched():
    o = _owner_ibl()
    if o:
        assert not os.path.exists(o), o


if __name__ == '__main__':
    import _iso
    _iso.isolate('ibl-paths')
    res = {'owner_ibl_dir': _owner_ibl(), 'owner_exists_before': bool(_owner_ibl() and os.path.exists(_owner_ibl()))}
    ok = True
    for name, fn in list(globals().items()):
        if name.startswith('test_') and callable(fn):
            try:
                fn()
                res[name] = 'PASS'
            except Exception as ex:
                import traceback
                ok = False
                res[name] = 'FAIL ' + repr(ex) + ' ' + traceback.format_exc()[-600:]
    res['owner_exists_after'] = bool(_owner_ibl() and os.path.exists(_owner_ibl()))
    res['fake_dir'] = ic.production_dir({'LOCALAPPDATA': str(_scratch() / 'Local')})
    out = HERE.parent / '.cp_scratch' / 'results' / 'check_ibl_paths.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=2), encoding='utf-8')
    print(json.dumps(res, indent=2))
    sys.exit(0 if ok else 1)
