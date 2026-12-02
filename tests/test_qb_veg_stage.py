"""QB-15x17 build-stage gate: foliage, yard props, pole/drop, AC, meter and wall
extras draw only in the finished (furnished) stage. Grass, lawn and ground stay
visible in every viewer3d.BUILD_STAGES stage.  Lot decals (drive stains) are
hidden in framing and sheathing and visible from exterior onward.  Gating
lives in veg_lib.stage / our passes; viewer3d.py is not edited.
"""
from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np
import pytest

import viewer3d as v3
from denngl_passes.veg_lib.stage import (
    FINISHED, build_stages, stage_at_least, stage_key, stage_rank,
    stage_shows_decals, stage_shows_ground, stage_shows_yard,
)


STAGES = build_stages()


def test_qb_stage_helper_matches_viewer3d_api():
    assert STAGES == tuple(v3.BUILD_STAGES)
    assert FINISHED == 'furnished'
    keys = [k for _label, k in STAGES]
    assert keys == ['framing', 'sheathing', 'exterior', 'drywall', 'furnished']
    assert stage_key(None) == FINISHED
    assert stage_key(NS()) == FINISHED
    assert stage_key(NS(stage=None)) == FINISHED


@pytest.mark.parametrize('label,key', STAGES)
def test_qb_each_build_stage_yard_vs_ground(label, key):
    """One assertion set per viewer build stage: yard is finished-only; ground always on;
    lot decals are hidden in framing/sheathing and on from exterior onward."""
    rank = stage_rank(key)
    assert rank == v3._STAGE_RANK[key]
    assert stage_shows_ground(key) and v3._stage_allows('ground', rank)
    if key == FINISHED:
        assert stage_shows_yard(key) and v3._stage_allows('tree', rank)
    else:
        assert not stage_shows_yard(key) and not v3._stage_allows('tree', rank)
    want_decals = key in ('exterior', 'drywall', 'furnished')
    assert stage_shows_decals(key) is want_decals
    assert stage_at_least('exterior', key) is want_decals
    # frame objects agree with the bare key
    assert stage_shows_yard(NS(stage=key)) == stage_shows_yard(key)
    assert stage_shows_ground(NS(stage=key)) == stage_shows_ground(key)
    assert stage_shows_decals(NS(stage=key)) == stage_shows_decals(key)


def _plants_and_pre():
    from denngl_passes.veg_plants import VegPlantsPass, VegPrePass
    p = VegPlantsPass.__new__(VegPlantsPass)
    p._inst_key_raw = ('seed',)
    p._publish_mask = lambda frame: None
    pre = VegPrePass.__new__(VegPrePass)
    pre.res = NS(_qb_veg_plants=p)
    return p, pre


@pytest.mark.parametrize('label,key', STAGES)
def test_qb_veg_plants_pass_draws_only_when_finished(label, key):
    """VegPlantsPass / VegPrePass: skip instance rebuilds and draws unless furnished."""
    p, pre = _plants_and_pre()
    calls = []
    p.instances = lambda frame: calls.append(1) or (None, None, np.zeros((0, 9), 'f4'))
    T = {'shadow_casters_extra': []}
    frame = NS(tier='high', targets=T, stage=key)
    pre._run(frame)
    p._run(frame)
    drawn = T.get('veg_drawn', {})
    assert drawn == {'near': 0, 'far': 0, 'draws': 0}
    if key == FINISHED:
        assert calls, (label, 'finished must still place instances')
        assert p._stage_key == key
    else:
        assert not calls, (label, 'hidden stage must not rebuild instances')


@pytest.mark.parametrize('label,key', STAGES)
def test_qb_props_lot_pass_draws_only_when_finished(label, key):
    """PropsLotPass (AC, pole, drop, meter, hose bib, dryer, lineset): skip geometry + draw."""
    from denngl_passes.props_lot import PropsLotPass
    p = PropsLotPass.__new__(PropsLotPass)
    p.count = 12
    p.where = {'ac': (1, 2), 'service_drop': True, 'hose_bib': (0, 0)}
    p._key = 'cached'
    geo = []
    # return 0 verts so _run stops before any GL; the gate is whether geometry ran
    p.geometry = lambda frame: geo.append(1) or 0
    T = {}
    frame = NS(tier='high', targets=T, stage=key)
    p._run(frame)
    got = T['props_lot']
    if key == FINISHED:
        assert geo == [1] and 'skipped' not in got
    else:
        assert geo == [] and got.get('skipped') is True and got.get('verts') == 12
        assert got.get('service_drop') and got.get('hose_bib') and got.get('ac')


@pytest.mark.parametrize('label,key', STAGES)
def test_qb_decal_lot_pass_from_exterior_onward(label, key):
    """DecalLotPass (drive stains): skip rebuild/upload/draw in framing and sheathing."""
    from denngl_passes.decal_lot import DecalLotPass
    p = DecalLotPass.__new__(DecalLotPass)
    p._key = 'cached'
    p.rows = np.zeros((3, 11), 'f4')
    p._gl = 'keep-me'
    calls = []
    # empty rows so a visible-stage _run stops before any GL
    p.decals = lambda frame: calls.append(1) or np.zeros((0, 11), 'f4')
    T = {}
    frame = NS(tier='high', targets=T, stage=key)
    p._run(frame)
    if key in ('exterior', 'drywall', 'furnished'):
        assert calls == [1], (label, 'exterior onward must still place decals')
        assert T['decal_lot'] == 0  # stub returned no rows
    else:
        assert not calls, (label, 'framing/sheathing must not rebuild decals')
        assert T['decal_lot'] == 0
        assert p._key == 'cached' and p._gl == 'keep-me' and len(p.rows) == 3


def test_qb_toggling_back_to_finished_does_not_rebuild():
    """Furnished -> framing -> furnished: cached placement / props VBO / decals are reused.
    Decals also stay hidden in sheathing and rebuild only from exterior onward."""
    from denngl_passes.props_lot import PropsLotPass
    from denngl_passes.decal_lot import DecalLotPass
    p, pre = _plants_and_pre()
    place = []
    p.instances = lambda frame: place.append(stage_key(frame)) or (None, None, np.zeros((0, 9), 'f4'))
    props = PropsLotPass.__new__(PropsLotPass)
    props.count = 8
    props.where = {}
    props._key = ('cached',)
    geo = []
    props.geometry = lambda frame: geo.append(stage_key(frame)) or 0
    dec = DecalLotPass.__new__(DecalLotPass)
    dec._key = 'cached-decals'
    dec.rows = np.zeros((3, 11), 'f4')
    dec._gl = 'keep-me'
    dcalls = []
    dec.decals = lambda frame: dcalls.append(stage_key(frame)) or np.zeros((0, 11), 'f4')

    def go(stage):
        T = {'shadow_casters_extra': []}
        fr = NS(tier='high', targets=T, stage=stage)
        pre._run(fr)
        p._run(fr)
        props._run(fr)
        dec._run(fr)
        return T

    go('furnished')
    # pre-pass and the draw each call instances(); props geometry once; decals once
    assert place == ['furnished', 'furnished'] and geo == ['furnished'] and dcalls == ['furnished']
    key_finished = p._inst_key
    go('framing')
    assert place == ['furnished', 'furnished'] and geo == ['furnished']  # hidden: no rebuild
    assert dcalls == ['furnished']
    assert dec._key == 'cached-decals' and dec._gl == 'keep-me' and len(dec.rows) == 3
    assert p._inst_key != key_finished                      # stage in _inst_key rekeys shadows
    go('sheathing')
    assert dcalls == ['furnished']                          # still hidden
    go('exterior')
    assert dcalls == ['furnished', 'exterior']              # decals return from exterior onward
    T = go('furnished')
    assert place == ['furnished'] * 4 and geo == ['furnished', 'furnished']
    assert dcalls == ['furnished', 'exterior', 'furnished']
    assert p._inst_key == key_finished                      # back to finished, same key, no glitch
    assert 'skipped' not in T['props_lot']
    assert T['decal_lot'] == 0                              # stub returned no rows
    assert T['veg_drawn'] == {'near': 0, 'far': 0, 'draws': 0}  # stub returns empty inst


def test_qb_stage_shadow_casters_skip_cpu_when_hidden():
    p, _pre = _plants_and_pre()
    calls = []
    p.instances = lambda frame: calls.append(1) or (None, None, np.zeros((0, 9), 'f4'))
    frame = NS(tier='high', targets={}, stage='framing')
    assert p.shadow_casters(frame, np.eye(4)) == 0
    assert not calls
    frame = NS(tier='high', targets={}, stage='sheathing')
    assert p.shadow_casters(frame, np.eye(4)) == 0
    assert not calls


def test_qb_stage_key_reads_frameview_targets_and_gpu_view():
    """CP adapt() drops Frame.stage onto a FrameView; we still read the stage
    from targets['build_stage'] or gpu.view._stage (the viewer widget)."""
    fv = NS(targets={'build_stage': 'framing'})
    assert stage_key(fv) == 'framing' and not stage_shows_yard(fv)
    assert stage_shows_ground(fv) and not stage_shows_decals(fv)
    fv2 = NS(targets={})
    gpu = NS(view=NS(_stage='drywall'))
    assert stage_key(fv2, gpu) == 'drywall' and not stage_shows_yard(fv2, gpu)
    assert stage_shows_decals(fv2, gpu)
    gpu.view._stage = 'furnished'
    assert stage_key(fv2, gpu) == FINISHED and stage_shows_yard(fv2, gpu)
    assert stage_shows_decals(fv2, gpu)
    # headless stamps both
    fv3 = NS(targets={'build_stage': 'sheathing'})
    gpu3 = NS(view=NS(_stage='sheathing'))
    assert stage_key(fv3, gpu3) == 'sheathing' and not stage_shows_yard(fv3, gpu3)
    assert not stage_shows_decals(fv3, gpu3)
    fv4 = NS(targets={'build_stage': 'exterior'})
    assert stage_shows_decals(fv4) and not stage_shows_yard(fv4)
