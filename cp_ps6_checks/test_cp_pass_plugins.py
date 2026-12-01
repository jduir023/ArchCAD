"""CP: denngl_passes plug-in slots (veg_*/atmos_* modules).  Offscreen, no GL: dummy modules
are written to pytest's tmp dir; discovery is pointed at that dir, never at the package."""
import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import denngl_passes as dp  # noqa: E402
from denngl_passes import plugins  # noqa: E402

GOOD_VEG = '''
class VegDummy:
    name = 'veg_dummy'
    budget_ms = 0.1
    slot = 'veg'
    order = 5
    def __init__(self):
        self.calls = []
    def setup(self, gpu): self.calls.append('setup')
    def resize(self, w, h): self.calls.append('resize')
    def run(self, frame): self.calls.append('run')
    def release(self): self.calls.append('release')

class VegFirst(VegDummy):
    name = 'veg_first'
    order = -1

PASSES = [VegDummy, VegFirst]
'''
GOOD_ATMOS = '''
class Bloomish:
    name = 'atmos_bloom'
    slot = 'post_hdr'
    def setup(self, gpu): pass
    def run(self, frame):
        raise RuntimeError('boom')       # runtime failure: guarded
    def release(self): pass

class BadSetup:
    name = 'atmos_badsetup'
    slot = 'post_hdr'
    order = 1
    ran = False
    def setup(self, gpu): raise ValueError('no gl')
    def run(self, frame): type(self).ran = True
    def release(self): pass

PASSES = [Bloomish, BadSetup]
'''
FILES = {
    'veg_dummy.py': GOOD_VEG,
    'atmos_dummy.py': GOOD_ATMOS,
    'veg_broken.py': 'import not_a_real_module_cp_xyz\n',
    'atmos_syntax.py': 'def oops(:\n',
    'veg_nopasses.py': 'X = 1\n',
    'atmos_badslot.py': 'class A:\n    slot = "pre"\n    def run(self, f): pass\nPASSES = [A, 3]\n',
    'veg_premask.py': 'class VegMask:\n    name = "veg_mask"\n    slot = "pre_opaque"\n    def run(self, f): pass\nPASSES = [VegMask]\n',
    'veg_exit.py': 'raise SystemExit(3)\n',
    'other_ignored.py': 'raise RuntimeError("must not be imported")\n',
}


@pytest.fixture
def plugdir(tmp_path):
    for n, src in FILES.items():
        (tmp_path / n).write_text(src, encoding='utf-8')
    return tmp_path


def _discover(d):
    st = []
    return plugins.discover(d, package=None, status=st), st


def test_package_has_no_plugins_and_core_order_unchanged():
    """Core order only: QB's veg_*/atmos_* modules may be in the package (qb-rend-veg), so the
    core 17 (15 + round-4 ContactShadowPass, PracticalLightPass) must stay an ordered subsequence of PASS_ORDER and every plug-in sits in its slot."""
    core = list(dp.CORE_PASS_ORDER)
    assert len(core) == 17
    order = list(dp.PASS_ORDER)
    it = iter(order)
    assert all(c in it for c in core)                       # ordered subsequence
    extra = [c for c in order if c not in core]
    assert len(extra) == len(dp.PLUGIN_PASSES)
    slot_of = {c: s for s, o, m, c in dp.PLUGIN_PASSES}
    names = [c.__name__ for c in order]
    for c in extra:
        assert getattr(c, '_cp_plugin', False) and slot_of[c] in plugins.SLOTS
        i = order.index(c)
        s = slot_of[c]
        if s == 'pre_opaque':
            assert names.index('SSAOPass') < i < names.index('OpaquePBRPass')
        elif s == 'veg':
            assert names.index('GrassPass') < i < names.index('SkyBackgroundPass')
        else:
            assert names.index('TAAPass') < i < names.index('TonemapPass')


def test_discovery_skips_bad_modules_never_fatal(plugdir, caplog):
    caplog.set_level(logging.WARNING, logger='denngl_passes.plugins')
    found, st = _discover(plugdir)
    names = sorted((s, c.__name__) for s, o, m, c in found)
    assert names == [('post_hdr', 'BadSetup'), ('post_hdr', 'Bloomish'), ('pre_opaque', 'VegMask'),
                     ('veg', 'VegDummy'), ('veg', 'VegFirst')]
    by = {r['module']: r for r in st}
    assert 'other_ignored' not in by
    for bad in ('veg_broken', 'atmos_syntax', 'veg_nopasses', 'veg_exit'):
        assert by[bad]['ok'] is False and by[bad]['error'], bad
    assert by['atmos_badslot']['ok'] is False and len(by['atmos_badslot']['skipped']) == 2
    assert by['veg_dummy']['ok'] and by['atmos_dummy']['ok']
    assert 'skipped' in caplog.text


def test_slots_placed_in_pass_order(plugdir):
    found, _ = _discover(plugdir)
    order = plugins.build_order(dp.CORE_PASS_ORDER, dp.PLUGIN_ANCHORS, found)
    names = [c.__name__ for c in order]
    assert len(order) == 17 + 5
    o = names.index('OpaquePBRPass')
    assert names[o - 1] == 'VegMask' and names[o - 2] == 'SSAOPass'   # pre_opaque: same-frame inputs
    g = names.index('GrassPass')
    assert names[g + 1:g + 3] == ['VegFirst', 'VegDummy']          # order attribute
    veg_last = g + 2
    for post in ('SkyBackgroundPass', 'ResolvePass', 'SSRPass', 'GlassPass', 'TAAPass'):
        assert names.index(post) > veg_last, post
    assert names.index('OpaquePBRPass') < g
    t = names.index('TonemapPass')
    assert names[t - 2:t] == ['Bloomish', 'BadSetup']               # HDR, before ACES
    assert names.index('TAAPass') < t - 2
    # core relative order untouched
    core = [c.__name__ for c in dp.CORE_PASS_ORDER]
    assert [n for n in names if n in core] == core


def test_runtime_failures_disable_only_that_pass(plugdir):
    found, _ = _discover(plugdir)
    cls = {c.__name__: c for s, o, m, c in found}
    b = cls['Bloomish']()
    b.setup(object())
    b.run(object())                                   # raises inside: guarded
    assert b._cp_plugin_failed.startswith('run: RuntimeError')
    b.run(object())                                   # no-op now
    bs = cls['BadSetup']()
    bs.setup(object())
    assert bs._cp_plugin_failed.startswith('setup: ValueError')
    bs.run(object())
    assert cls['BadSetup']._cp_plugin_base.ran is False
    v = cls['VegDummy']()
    v.setup(None); v.resize(4, 4); v.run(None); v.release()
    assert v.calls == ['setup', 'resize', 'run', 'release'] and not getattr(v, '_cp_plugin_failed', None)
    assert v.name == 'veg_dummy' and cls['VegDummy']._cp_plugin


def test_env_switch_off(plugdir, monkeypatch):
    monkeypatch.setenv('DENNCAD_DENNGL_PLUGINS', '0')
    assert _discover(plugdir)[0] == []


def test_missing_directory_is_not_fatal(tmp_path):
    found, st = _discover(tmp_path / 'nope')
    assert found == []
