# -*- coding: utf-8 -*-
"""
DennCad qb-tji (Nov 29 2026): engineered I-joist (TJI) and floor-truss
substructure floors — 1-3/4" OSB band board, 2x6 squash (smash) blocks,
size by manufacturer/pe. No new saved field; floor_system values only.

Run:  python -m pytest test_qb_tji.py
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from estimator import (  # noqa: E402
    EstimatorSettings, MaterialEstimator,
    OSB_RIM_STOCK_FT, SQUASH_BLOCK_CUT_IN, SQUASH_BLOCK_STOCK_FT,
    pack_cut_blocks,
)
from test_qb_port1f import go, W  # noqa: E402


def _h24x40():
    walls = [W(0, 0, 288, 0), W(288, 0, 288, 480),
             W(288, 480, 0, 480), W(0, 480, 0, 0)]
    return walls + [dict(type='room', x=0, y=0, w=288, h=480, label='Main')]


def _lines(rep, *subs):
    return [ln for ln in rep.lines
            if all(s.lower() in (ln.description or '').lower() for s in subs)]


def _q(rep, *subs):
    return sum(float(ln.qty) for ln in _lines(rep, *subs))


def _stock(rep, *subs):
    out = {}
    for ln in _lines(rep, *subs):
        desc = ln.description or ''
        # "... × 16'" or "... x 16'"
        import re
        m = re.search(r"[×x]\s*(\d+(?:\.\d+)?)'", desc)
        if not m:
            continue
        out[int(float(m.group(1)))] = int(ln.qty)
    return out


def test_tji_24x40_crawl_takeoff():
    rep = go(_h24x40(), floor_system='tji')
    # No invented depths, no sawn rim / mid-span / cantilever blocking.
    blob = ' '.join((ln.description or '') + ' ' + (ln.notes or '')
                    for ln in rep.lines)
    assert '11-7/8' not in blob
    assert not _lines(rep, '2x10 joist')
    assert not any('2x10 blocking' in (ln.description or '') for ln in rep.lines)
    assert not any('2x10 rim' in (ln.description or '') for ln in rep.lines)
    assert not any('TJI blocking' in (ln.description or '') for ln in rep.lines)

    j = _lines(rep, 'engineered i-joist')
    assert len(j) == 1 and int(j[0].qty) == 29
    assert 'size by manufacturer/pe' in j[0].notes.lower()
    assert '24 ft span' in j[0].notes
    assert '16" o.c.' in j[0].notes

    rim = _stock(rep, '1-3/4', 'osb', 'band')
    assert rim == {16: 6, 8: 4}, rim
    assert all('1-3/4" OSB band board' in ln.description for ln in
               _lines(rep, '1-3/4', 'osb', 'band'))
    assert '11-7/8' not in ''.join(ln.description for ln in
                                   _lines(rep, 'osb', 'band'))

    sq = _stock(rep, '2x6 squash block')
    want = pack_cut_blocks(29 * 3, SQUASH_BLOCK_CUT_IN['tji'],
                           SQUASH_BLOCK_STOCK_FT)
    assert sq == want == {16: 5, 8: 1}, (sq, want)
    notes = _lines(rep, '2x6 squash block')[0].notes
    assert '87 squash (smash) blocks' in notes
    assert 'size by manufacturer/pe' in notes.lower()
    # Center beam still listed; posts under it stay.
    assert _lines(rep, '3-ply 2x10 cantilever')
    cant_notes = ' '.join(ln.notes or '' for ln in _lines(rep, '3-ply 2x10 cantilever'))
    assert 'continuous members bear on the Cantilever' in cant_notes
    assert 'lap over the cantilever' not in cant_notes
    assert int(_q(rep, '6x6 post ×')) == 6


def test_floor_truss_24x40_crawl_takeoff():
    rep = go(_h24x40(), floor_system='floor_truss')
    blob = ' '.join((ln.description or '') + ' ' + (ln.notes or '')
                    for ln in rep.lines)
    assert '11-7/8' not in blob
    assert not any('2x10 blocking' in (ln.description or '') for ln in rep.lines)
    assert not any('2x10 rim' in (ln.description or '') for ln in rep.lines)
    assert not any('TJI blocking' in (ln.description or '') for ln in rep.lines)

    j = _lines(rep, 'open-web floor truss')
    # Do not match roof trusses: description is 'Open-web floor truss'
    j = [ln for ln in j if 'open-web floor truss' in ln.description.lower()
         and 'roof' not in ln.description.lower()]
    assert len(j) == 1 and int(j[0].qty) == 19
    assert 'size by manufacturer/pe' in j[0].notes.lower()
    assert '24" o.c.' in j[0].notes
    assert '24 ft span' in j[0].notes

    rim = _stock(rep, '1-3/4', 'osb', 'band')
    assert rim == {16: 6, 8: 4}, rim

    sq = _stock(rep, '2x6 squash block')
    want = pack_cut_blocks(19 * 3, SQUASH_BLOCK_CUT_IN['floor_truss'],
                           SQUASH_BLOCK_STOCK_FT)
    assert sq == want == {16: 4, 12: 1}, (sq, want)
    assert '57 squash (smash) blocks' in _lines(rep, '2x6 squash block')[0].notes
    assert _lines(rep, '3-ply 2x10 cantilever')


def test_sawn_24x40_floor_unchanged():
    rep = go(_h24x40(), floor_system='2x10')
    assert [(ln.description, int(ln.qty)) for ln in _lines(rep, '2x10 joist ×')] == [
        ("2x10 joist × 14'", 64)]  # B3 GC 11:32: 12 ft bay + lap fits 14 ft stock
    rim = _stock(rep, '2x10 rim joist')
    # B3 GC 12:00: least-LF cover (fill_run_best): 144 ft (was greedy {8: 2, 10: 2, 12: 2, 16: 6} = 156 ft)
    assert rim == {12: 4, 16: 6}, rim
    # B3 GC-A13: blocks nested into stock boards (was one board per block: 66 / 30).
    assert int(_q(rep, '2x10 blocking ×')) == 6  # B3 GC 11:32: 66 blocks nest 11 per 14 ft board (was 11 x 8 ft)
    assert int(_q(rep, '2x10 blocking at cantilever')) == 3
    assert int(_q(rep, '6x6 post ×')) == 6
    assert not _lines(rep, 'osb', 'band')
    assert not _lines(rep, 'squash block')
    sawn_cant = ' '.join(ln.notes or '' for ln in _lines(rep, '3-ply 2x10 cantilever'))
    assert 'lap over the cantilever' in sawn_cant
    assert 'bear on the Cantilever' not in sawn_cant
    assert not _lines(rep, 'engineered i-joist')
    assert not _lines(rep, 'open-web floor truss')


def test_old_file_floor_system_round_trip():
    m = MaterialEstimator()
    # Missing / empty keeps the older deck-style path (existing default).
    assert m._floor_system_key(EstimatorSettings()) == ''
    assert m._floor_system_key(EstimatorSettings(floor_system='')) == ''
    assert m._floor_system_key(EstimatorSettings(floor_system='2x10')) == '2x10'
    assert m._floor_system_key(EstimatorSettings(floor_system='tji')) == 'tji'
    assert m._floor_system_key(EstimatorSettings(floor_system='tgi')) == 'tji'
    assert m._floor_system_key(EstimatorSettings(floor_system='i_joist')) == 'tji'
    assert m._floor_system_key(EstimatorSettings(floor_system='floor_truss')) == 'floor_truss'
    # No new saved field: an old-style settings dict without floor_system
    # still builds, and asdict does not invent a TJI value.
    from dataclasses import asdict, fields
    s = EstimatorSettings()
    names = {f.name for f in fields(s)}
    assert 'floor_system' in names
    d = {k: v for k, v in asdict(s).items() if k != 'floor_system'}
    loaded = EstimatorSettings(**d)
    assert loaded.floor_system == ''
    assert m._floor_system_key(loaded) == ''
    # A 2x10 old value still takeoffs as the sawn package.
    rep = go(_h24x40(), floor_system='2x10')
    assert int(_q(rep, '2x10 joist ×')) == 64


def test_osb_rim_stock_is_the_named_constant():
    assert OSB_RIM_STOCK_FT == (8, 10, 12, 16)
    # B3 GC 11:32: squash blocks are 2x6 lumber, so they use the job stock
    # (14 ft added); the OSB rim product list stays 8/10/12/16 (owner call).
    from takeoff_rules import STOCK_LENGTHS_FT
    assert SQUASH_BLOCK_STOCK_FT == STOCK_LENGTHS_FT == (8, 10, 12, 14, 16)
