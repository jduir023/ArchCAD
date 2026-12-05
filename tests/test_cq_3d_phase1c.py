"""3D Phase 1c (owner t818u/t819u): deck hue neutral, framing-ghost kinds, sub-floor view option,
2-top/1-bottom plates. View-only; takeoffs untouched."""
import os, sys, json, dataclasses
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import viewer3d as v3
import pbr_materials
import scene3d
from estimator import MaterialEstimator
import test_takeoff_accuracy as T

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _items(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return json.load(f)['items']


def test_hue_neutral_only_for_deck_kinds():
    src = open(os.path.join(ROOT, 'pbr_materials.py'), encoding='utf-8').read()
    assert 'DECK_HUE_NEUTRAL' in src and "'hue_neutral'" in src
    glsl = open(os.path.join(ROOT, 'shaders', 'pbr.frag.glsl'), encoding='utf-8').read()
    assert 'u_hue_neutral' in glsl


def test_subfloor_default_installed_and_toggle():
    for stg in ('seq_walls', 'seq_sheath', 'furnished'):
        r = v3._STAGE_RANK.get(stg, 4)
        assert v3._stage_allows('floor', r, False)                # default unchanged
        assert v3._stage_allows('floor', r, False, True)
        assert not v3._stage_allows('floor', r, False, False)
        assert not v3._stage_allows('floor', r, True, False)      # ghost does not bring it back
    # other materials ignore the option
    assert v3._stage_allows('stud', v3._STAGE_RANK['seq_walls'], False, False)
    assert v3._stage_allows('joist', v3._STAGE_RANK['seq_floor'], False, False)


def test_subfloor_in_scene_and_geometry_keys():
    items = _items('test_data/deck_samples/deck-wood.acad')
    faces = v3.build_model(items, foundation='crawl', rich=True, stories=1)
    f = {'stage': 'seq_walls', 'framing': True, 'subfloor': True, 'style': 'shaded', 'fixtures': True}
    on = scene3d.build_scene(faces, {'az': 0.6, 'el': 0.6}, 'exterior', dict(f))
    off = scene3d.build_scene(faces, {'az': 0.6, 'el': 0.6}, 'exterior', dict(f, subfloor=False))
    kinds = lambda sc: [m.material for m in sc.meshes if str(m.material).startswith('floorwood')]
    assert kinds(on) and not kinds(off)
    for fn in ('viewer3d_denngl.py', 'viewer3d_quick.py'):
        assert "f.get('subfloor', True)" in open(os.path.join(ROOT, fn), encoding='utf-8').read()


def test_house_walls_two_top_one_bottom_plate_in_3d():
    items = _items('test_data/wren-test-house-20261127.acad')
    faces = v3.build_model(items, foundation='crawl', rich=True, stories=1)
    parts = {}
    for x in faces:
        if x['m'] == 'plate':
            parts[x.get('part')] = parts.get(x.get('part'), 0) + 1
    assert parts.get('sill_plate') and parts.get('top_plate_lo') and parts.get('top_plate_hi')
    # every framing stage and the ghost keep plates
    for stg in ('seq_walls', 'seq_roofframe'):
        assert v3._stage_allows('plate', v3._STAGE_RANK[stg], False)
    assert v3._stage_allows('plate', v3._STAGE_RANK['seq_exterior'], True)


def test_takeoff_plates_one_bottom_two_top():
    items = _items('Garage_30x40.acad')
    s = dataclasses.replace(T._settings(T._sections(False)), plate_count=2)
    rep = MaterialEstimator().run([dict(i) for i in items], s)
    d = [l.description for l in rep.lines]
    assert any('bottom plate' in x for x in d) and any('top plate' in x for x in d) and any('cap plate' in x for x in d)
    assert sum('bottom plate' in x for x in d) <= sum('top plate' in x for x in d)
