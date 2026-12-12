# -*- coding: utf-8 -*-
"""CQ UX1 (owner click-through 2026-12-12): framing grain, TAA glow, overhead garage doors,
structure resize in 3D edit (rooms follow the walls)."""
import math
import os
import shutil
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))


def test_framing_sawn_lumber_binds_cc0_grain():
    import pbr_materials as PM
    from denngl_passes import framing_mat as FM
    m = PM.resolve({'key': FM.material_key('lumber'), 'base': '#c8a878', 'roughness': 0.8})
    assert m['proc'] == 3 and m['maps']['albedo'].endswith('Wood049_2K-JPG_Color.jpg')
    with open(os.path.join(HERE, 'shaders', 'material.glsl'), encoding='utf-8') as fh:
        assert 'u_albedo_map, vec2(u, uv.y)' in fh.read()


def test_taa_inverse_tonemap_is_bounded():
    with open(os.path.join(HERE, 'shaders', 'taa.frag.glsl'), encoding='utf-8') as fh:
        src = fh.read()
    assert '1.0 - luminance(c)' not in src and 'max3(c)' in src


@pytest.mark.parametrize('d,style', [
    ({'width': 192.0}, 'overhead'),
    ({'width': 108.0}, 'overhead'),
    ({'width': 36.0}, 'interior'),
    ({'width': 36.0, 'label': 'Garage side'}, 'overhead'),
    ({'width': 192.0, 'door_style': 'glass'}, 'glass'),       # an explicit style always wins
])
def test_unstyled_wide_or_garage_door_is_overhead(d, style):
    from door_styles import validate_door_style
    assert validate_door_style(d).style == style


def test_overhead_takeoff_has_no_lever_set_and_3d_has_no_hinges():
    from estimator import MaterialEstimator as ME
    assert ME._door_style({'width': 192.0}) == 'overhead'
    assert ME._door_style({'width': 36.0}) == ''
    import viewer3d_units as U
    P = lambda s, y, z: (s, y, z)
    for frac in (0.0, 0.6, 1.0):
        faces = []
        U.door_unit(faces, P, 0.0, 192.0, 0.0, 84.0, 1.0, 2.75, {'kind': 'door', 'style': 'overhead', 'open_frac': frac}, 0.0)
        tags = {f.get('detail') for f in faces}
        assert 'hinge' not in str(tags) and 'knob' not in str(tags) and 'lever' not in str(tags)
        assert 'garage' in tags


def _dispose(w):
    """Close a window the way the app's event loop would (BUG-6f760a3-4): hide, stop the dxbc worker,
    close, deleteLater and flush DeferredDelete before the next test builds another MainWindow."""
    from tests._offscreen import dispose_window
    dispose_window(w)


def _win(path):
    from tests._offscreen import app as _make_app
    from mainwindow import MainWindow
    app = _make_app()
    w = MainWindow()
    assert w._canvas.open_project(path)
    app.processEvents()
    return w


def test_structure_resize_moves_walls_and_room_with_undo(tmp_path):
    import edit3d
    dst = tmp_path / 'garage.acad'
    shutil.copyfile(os.path.join(HERE, 'samples', 'garage.acad'), dst)
    w = _win(str(dst))
    try:
        cv = w._canvas
        assert edit3d.structure_extent(cv) == (0.0, 0.0, 288.0, 288.0)
        edit3d.resize_structure(cv, new_length=336.0, new_width=240.0)
        assert edit3d.structure_extent(cv) == (0.0, 0.0, 336.0, 240.0)
        rooms = [it for it in cv.scene().items() if getattr(it, 'item_type', '') == 'room']
        x, y, rw, rh = edit3d.room_rect(rooms[0])
        assert math.isclose(rw, 336.0) and math.isclose(rh, 240.0)      # room follows (was left 288 x 288)
        faces = w._build_3d_faces('gable', rich=True)[0]
        ys = [v[1] for f in faces if f.get('m') == 'door' for v in f['v']]
        assert ys and min(ys) > -12.0                                  # the front wall's doors are still drawn
        cv._undo_stack.undo()
        cv._undo_stack.undo()
        assert edit3d.structure_extent(cv) == (0.0, 0.0, 288.0, 288.0)
        assert math.isclose(edit3d.room_rect(rooms[0])[2], 288.0)
    finally:
        _dispose(w)
