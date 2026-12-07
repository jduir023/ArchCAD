# -*- coding: utf-8 -*-
"""Wren gate on 5951d9d: kyle2.acad opened in the app. The raised wall under the
Upper roof's short eave is drawn 144 in. tall (raised_wall_rises). The roof ties
bear on its taller plate, the ceiling joists end on a ceiling-level ledger in it,
and its studs are the list's 47 net (41 field + 3 at each of the 2 corners)."""
import os
import shutil
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pytest

import viewer3d
from tests._offscreen import app as _make_app

HERE = os.path.dirname(os.path.abspath(__file__))
KYLE2 = os.path.join(HERE, 'kyle2.acad')


def _faces_in_wall(faces, mat, z_lo=None):
    out = []
    for f in faces:
        if f.get('m') != mat:
            continue
        ys = [v[1] for v in f['v']]
        xs = [v[0] for v in f['v']]
        if 100 <= min(ys) and max(ys) <= 116 and min(xs) >= 355 and max(xs) <= 1040:
            out.append(f)
    return out


def _check(faces):
    ties = _faces_in_wall(faces, 'hurricane')
    low = {round(min(v[2] for v in f['v']), 1) for f in ties}
    assert 252.0 in low, sorted(low)          # the 41 ties sit on the raised top plate
    assert not low & {216.0, 217.0, 219.5}, sorted(low)   # none left at the story plate
    ledgers = [f for f in _faces_in_wall(faces, 'plate')
               if all(214.4 <= v[2] <= 216.1 for v in f['v'])
               and max(v[0] for v in f['v']) - min(v[0] for v in f['v']) > 600]
    assert ledgers                            # joist ends bear on a ledger at ceiling height
    tall = {}
    for f in _faces_in_wall(faces, 'stud'):
        zs = [v[2] for v in f['v']]
        if max(zs) - min(zs) < 0.01:
            xs = [v[0] for v in f['v']]
            tall.setdefault(round(zs[0], 1), set()).add(
                (round(min(xs), 1), round(max(xs), 1)))
    assert len(tall.get(249.0, ())) == 47, {k: len(v) for k, v in tall.items()}


def test_kyle2_opened_in_the_app_roof_bearing_and_studs_follow_the_raised_wall(tmp_path):
    from mainwindow import MainWindow
    _app = _make_app()
    dst = tmp_path / 'kyle2.acad'
    shutil.copyfile(KYLE2, dst)
    w = MainWindow()
    try:
        assert w._canvas.open_project(str(dst))
        _app.processEvents()
        w._act_calculate_materials()
        _app.processEvents()
        faces = w._prepare_3d_payload()[0]
        counts = dict(viewer3d.last_framing_counts())
        assert counts['hurricane'] == 198
        _check(faces)
    finally:
        w._canvas._undo_stack.setClean()
        w.close()


