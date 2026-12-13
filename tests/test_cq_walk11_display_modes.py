"""cq-walk11 (owner pt942u item 6): Clay, Hidden lines and Profile edges are real display modes
in the DennGL renderer - matte lit clay, white faces + visible dark edges, shaded + silhouette /
crease edges - not a flat grey box.  GL tests skip when no standalone GL context exists."""
import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as np
import pytest

import viewer3d as v3
import scene3d

ITEMS = [
    {'type': 'room', 'id': 'r1', 'x': 0, 'y': 0, 'w': 240, 'h': 144, 'label': 'Living'},
    {'type': 'room', 'id': 'r2', 'x': 240, 'y': 0, 'w': 144, 'h': 144, 'label': 'Bed'},
    {'type': 'window', 'id': 'n1', 'x1': 60, 'y1': 144, 'x2': 96, 'y2': 144, 'height': 48},
    {'type': 'door', 'id': 'd1', 'x': 160, 'y': 144, 'width': 36, 'rotation': 0},
]


def _scene(style):
    faces = v3.build_model([dict(i) for i in ITEMS], rich=True, foundation='slab', stories=1,
                           include_roof=True)
    return scene3d.build_scene(faces, mode='exterior', colors=dict(v3.COLOR_PRESETS[v3.DEFAULT_PRESET]),
                               filters={'style': style})


def test_clay_materials_are_one_matte_look_and_lines_are_white():
    sc = _scene('clay')
    keys = {m.material for m in sc.meshes if not m.pick_only}
    assert keys <= {'clay', 'clay_ground', 'glass'}, keys     # trim, gutters, fascia too
    spec = sc.materials['clay']
    assert spec.specular == 0.0 and spec.roughness == 1.0           # matte
    assert 'grass' not in sc.materials
    lines = _scene('lines')
    assert {m.material for m in lines.meshes if not m.pick_only} <= {'lines', 'lines_ground', 'glass'}


def test_display_key_hides_yard_for_clay_and_lines():
    from types import SimpleNamespace as NS
    from denngl_passes.veg_lib import stage
    for style, shown in (('shaded', True), ('clay', False), ('lines', False)):
        gpu = NS(view=NS(_style=style, _stage='furnished'))
        assert stage.display_key(None, gpu) == style
        assert stage.stage_shows_yard(None, gpu) is shown
        assert stage.stage_shows_decals(None, gpu) is shown
    assert stage.display_key(NS(display=None, targets={'display': 'clay'}), None) == 'clay'


def _render(style, edges=None):
    try:
        import moderngl
        from denngl_passes._headless import HeadlessRenderer
        kw = {'backend': 'egl'} if os.name != 'nt' else {}
        ctx = moderngl.create_standalone_context(require=330, **kw)
    except Exception as exc:       # pragma: no cover - no GL on this machine
        pytest.skip('no standalone GL context: %s' % exc)
    try:
        r = HeadlessRenderer(ctx, 400, 300, 'high', edges=edges, style=style)
        r.load_scene(_scene(style))
        f = None
        for i in range(6):
            f = r.make_frame((-120, 420, 260.0), (190, 70, 60.0), fov=45, hour=15.5, t=i / 60.0)
            r.render(f)
        img = r.read_rgb(f).astype('f4')
        r.release()
        return img
    finally:
        ctx.release()


@pytest.fixture(scope='module')
def shots():
    return {'shaded': _render('shaded'), 'clay': _render('clay'),
            'lines': _render('lines'), 'profile': _render('shaded', edges=True)}


def _dark(img):
    return float((img.max(2) < 70).mean())


def _white(img):
    return float((img.min(2) > 225).mean())


def _sat(img):
    return float(((img.max(2) - img.min(2)) / 255.0).mean())


def _diff(a, b):
    return float(np.abs(a - b).sum(2).mean())


def test_every_mode_is_not_blank_and_all_four_differ(shots):
    for k, im in shots.items():
        assert im.std() > 8.0, k
    ks = list(shots)
    for i, a in enumerate(ks):
        for b in ks[i + 1:]:
            assert _diff(shots[a], shots[b]) > 1.5, (a, b)


def test_clay_is_matte_and_neutral_without_yard(shots):
    clay, shaded = shots['clay'], shots['shaded']
    assert _sat(clay) < _sat(shaded) * 0.75          # no green lawn, trees or coloured siding
    assert clay.std() > 15.0                          # lit: sun / shade still read, not flat


def test_hidden_lines_are_white_faces_with_dark_edges(shots):
    ln = shots['lines']
    assert _white(ln) > 0.6                           # faces, ground and sky read white
    assert 0.003 < _dark(ln) < 0.15                   # a drawn edge set, not a black box
    assert _dark(ln) > _dark(shots['shaded']) * 0.5 or _dark(ln) > 0.003


def test_profile_edges_add_dark_lines_to_the_shaded_image(shots):
    sh, pf = shots['shaded'], shots['profile']
    changed = float((np.abs(sh - pf).sum(2) > 40).mean())
    assert 0.002 < changed < 0.30                     # only the edge pixels changed
    assert _dark(pf) > _dark(sh)                      # edges are darker than what they cover
    assert abs(float(sh.mean()) - float(pf.mean())) < 25   # still the shaded image
