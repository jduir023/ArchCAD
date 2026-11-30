# -*- coding: utf-8 -*-
"""cq-gc1: house Cantilever wording, metal-siding nailers, drywall override UI.

Owner via GC: house material-list lines and notes say Cantilever, not girder;
a house with metal siding gets horizontal 2x4 flat nailers (stringers/furring);
drywall thickness can be Auto / 1/2\" / 5/8\" and is an optional .acad field.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from estimator import EstimatorSettings, MaterialEstimator  # noqa: E402
import test_takeoff_accuracy as T  # noqa: E402
from test_qb_port1f import house, go, EXT, ROOMS, INT, OPEN, _dw  # noqa: E402
from test_qb_port1_takeoff import W  # noqa: E402
from code_checks_irc import takeoff_girder_groups  # noqa: E402
from mainwindow import parse_drywall_in  # noqa: E402


def _hipish(text: str) -> bool:
    t = text.lower()
    return 'hip girder' in t or 'with the girder' in t


def _house_blobs(rep):
    for ln in rep.lines:
        blob = f'{ln.description}\n{ln.notes}\n{ln.display}'
        if _hipish(blob):
            continue
        yield ln, blob


def _nailers(rep):
    # qb-gc3 owner default E: the flat nailers are named stringer / furring.
    return [ln for ln in rep.lines
            if 'flat stringer / furring' in ln.description.lower()]


def metal_house():
    items = []
    for w in EXT:
        d = dict(w)
        d['cladding'] = 'metal'
        items.append(d)
    items += [dict(i) for i in INT + ROOMS + OPEN]
    return items


def test_house_material_list_says_cantilever_not_girder():
    rep = go(house())
    for ln, blob in _house_blobs(rep):
        assert 'girder' not in blob.lower(), blob
        if 'cantilever' in ln.description.lower():
            assert 'cantilever beam' not in ln.description.lower(), ln.description
    text = rep.render_list()
    assert '\nFloor\n\nCantilever\n' in text
    for line in text.splitlines():
        if _hipish(line):
            continue
        assert 'girder' not in line.lower(), line
    # Code Check still reads the renamed notes.
    groups = takeoff_girder_groups(rep.lines)
    assert len(groups) == 1
    assert groups[0]['place'] == 'crawl space'
    assert groups[0]['plies'] == 2 or groups[0]['plies'] == 3


def test_pole_barn_girts_unchanged_and_no_house_cantilever_posts():
    barn = MaterialEstimator().run(
        [dict(type='room', x=0, y=0, w=360, h=480, label='Barn')],
        EstimatorSettings(building_type='pole_barn'))
    text = barn.render_list()
    assert any('Girts' in (ln.category or '') or ln.section == 'Girts'
               for ln in barn.lines)
    assert 'girt' in text.lower()
    # House-package wording must not leak onto the barn list.
    assert 'cantilever post' not in text.lower()
    assert 'blocking at cantilever' not in text.lower()
    # Girts / hip girder trusses (if any) keep their names.
    for ln in barn.lines:
        d = ln.description.lower()
        if 'girt' in d or 'purlin' in d or 'hip girder' in d:
            assert 'cantilever' not in d, ln.description


def test_metal_siding_house_has_nailers_vinyl_does_not():
    vinyl = go(house())
    # qb-gc3 owner default E: stringers on metal siding only, and none when
    # the house is sheathed with OSB (the framed walls list 7/16" OSB).
    sheathed = go(metal_house())
    assert any(ln.description.startswith('7/16" OSB wall sheathing') for ln in sheathed.lines)
    assert _nailers(sheathed) == []
    metal = go(metal_house(), include_walls=False)
    assert not any(ln.description.startswith('7/16" OSB wall sheathing') for ln in metal.lines)
    assert _nailers(vinyl) == []
    assert _nailers(go(house(), include_walls=False)) == []
    nails = _nailers(metal)
    assert nails, 'expected 2x4 flat stringers on an unsheathed metal-clad house'
    # 27 x 45 ft, 8 ft walls, 5 rows (0, 24, 48, 72, 96). Count-size-length.
    assert all(ln.description.startswith('2x4 flat stringer / furring × ') for ln in nails)
    assert all(re.match(r'\d+-2x4x\d+ flat stringer / furring', ln.display) for ln in nails)
    # fill_run, no extra 10% in the notes.
    assert all('no extra 10%' in (ln.notes or '') for ln in nails)
    assert all('24" o.c.' in (ln.notes or '') for ln in nails)
    # Nailers sit with the metal panels (build order next to siding).
    assert any('metal wall panel' in ln.description.lower() for ln in metal.lines)


def test_drywall_override_changes_thickness_auto_matches_default():
    base = go(house())
    auto = go(house(), drywall_wall_in=0.0, drywall_ceiling_in=0.0)
    (bw,), (bc,) = _dw(base)
    (aw,), (ac,) = _dw(auto)
    assert (aw.description, aw.qty, aw.notes) == (bw.description, bw.qty, bw.notes)
    assert (ac.description, ac.qty, ac.notes) == (bc.description, bc.qty, bc.notes)
    over = go(house(), drywall_wall_in=0.625, drywall_ceiling_in=0.5)
    (ow,), (oc,) = _dw(over)
    assert ow.description.startswith('5/8" drywall walls')
    assert oc.description.startswith('1/2" drywall ceiling')
    assert (ow.qty, oc.qty) == (bw.qty, bc.qty)


def test_parse_drywall_in_auto_half_and_five_eighths():
    assert parse_drywall_in(None) == (0.0, None)
    assert parse_drywall_in('') == (0.0, None)
    assert parse_drywall_in(0) == (0.0, None)
    assert parse_drywall_in('Auto') == (0.0, None)
    assert parse_drywall_in('1/2"') == (0.5, None)
    assert parse_drywall_in(0.5) == (0.5, None)
    assert parse_drywall_in('5/8') == (0.625, None)
    assert parse_drywall_in(0.625) == (0.625, None)
    v, warn = parse_drywall_in('3/4')
    assert v == 0.0 and warn


def test_drywall_override_acad_optional_and_old_file_unchanged():
    from tests._offscreen import app
    from tests.test_cq_r14 import _window, _close, _save_est

    qapp, w = _window()
    try:
        assert w._est_drywall_in_value(w._est_drywall_wall) == 0.0
        assert w._est_drywall_in_value(w._est_drywall_ceiling) == 0.0
        settings = w._build_est_settings()
        assert settings.drywall_wall_in == 0.0
        assert settings.drywall_ceiling_in == 0.0

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'auto.acad'
            _save_est(w, path)
            data = json.loads(path.read_text(encoding='utf-8'))
            est = data.get('estimator') or {}
            assert 'drywall_wall_in' not in est
            assert 'drywall_ceiling_in' not in est

            w._est_set_drywall_in(w._est_drywall_wall, 0.625)
            w._est_set_drywall_in(w._est_drywall_ceiling, 0.5)
            qapp.processEvents()
            settings = w._build_est_settings()
            assert settings.drywall_wall_in == 0.625
            assert settings.drywall_ceiling_in == 0.5

            set_path = Path(td) / 'set.acad'
            _save_est(w, set_path)
            data = json.loads(set_path.read_text(encoding='utf-8'))
            assert data['estimator']['drywall_wall_in'] == 0.625
            assert data['estimator']['drywall_ceiling_in'] == 0.5

            # Old file with no field: Auto, no warning, takeoff matches default.
            w._est_set_drywall_in(w._est_drywall_wall, 0.625)
            w._est_read_settings_from_file(str(path))
            qapp.processEvents()
            assert w._est_drywall_in_value(w._est_drywall_wall) == 0.0
            assert w._est_drywall_in_value(w._est_drywall_ceiling) == 0.0
            assert w._est_load_warnings == []
            auto_settings = w._build_est_settings()
            assert auto_settings.drywall_wall_in == 0.0
            assert auto_settings.drywall_ceiling_in == 0.0

            w._est_set_drywall_in(w._est_drywall_wall, 0.625)
            w._canvas.new_project()
            qapp.processEvents()
            assert w._est_drywall_in_value(w._est_drywall_wall) == 0.0
            assert w._est_drywall_in_value(w._est_drywall_ceiling) == 0.0
    finally:
        _close(qapp, w)


if __name__ == '__main__':
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith('test_') and callable(f)]
    for n, f in tests:
        f()
        print(n, 'PASS')
