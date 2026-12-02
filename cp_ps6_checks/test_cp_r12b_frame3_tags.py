"""CP r12b: the framing material hook against CQ frame3's real framing scenes (a house with a TJI floor, a floor-truss
house, a pole barn).  Every tagged member resolves to a framing material: tji_flange, tji_web, osb_rim, lvl (floor-truss
chords), pt (pole-barn truss carriers, 2 bands per eave wall, inside and outside, plus the skirt board), pt_incised
(embedded posts) and lumber / spf (studs, plates, headers, rafters, girts).  Faces that are not sawn framing (steel ties,
the concrete footing pad, porch posts) are listed, not resolved.  scene3d is wired through cp_ps6_checks/
wiring_scene3d_r12b.diff (applied to a temp copy here until CQ lands it): no edits to scene3d / viewer3d from this file."""
from __future__ import annotations

import importlib.util
import math
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from denngl_passes import framing_mat as FM  # noqa: E402

DIFF = ROOT / 'cp_ps6_checks' / 'wiring_scene3d_r12b.diff'
# Not sawn framing: steel ties, the concrete pad under an embedded post, porch / deck posts (finished look).
NOT_SAWN = {'hurricane', 'footing', 'post'}
W, D, WALL_H = 240.0, 360.0, 144.0
POLE = {'col_in': 96, 'girt_in': 24, 'truss_in': 48, 'face': 5.5, 'embed_in': 48, 'purlin_in': 24,
        'skirt': 'pt_skirt'}


def _plan(w=W, d=D):
    items = [{'type': 'room', 'x': 0, 'y': 0, 'w': w, 'h': d, 'label': 'Main', '_story': 1}]
    rect = ((0, 0, w, 0), (w, 0, w, d), (w, d, 0, d), (0, d, 0, 0))
    for i, (x1, y1, x2, y2) in enumerate(rect):
        items.append({'type': 'wall', 'id': f'w{i}', 'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2,
                      'wall_type': 'exterior', '_story': 1})
    items.append({'type': 'window', 'id': 'win1', 'x1': 80, 'y1': 0, 'x2': 116, 'y2': 0, 'height': 36, '_story': 1})
    items.append({'type': 'door', 'id': 'd1', 'x': 90, 'y': d, 'width': 36, 'height': 80, 'rotation': 0, '_story': 1})
    return items


@pytest.fixture(scope='module')
def scenes():
    from viewer3d import build_model
    out = {
        'tji': build_model(_plan(), foundation='crawl', floor_system='tji', stories=2, include_roof=True),
        'truss': build_model(_plan(), foundation='crawl', floor_system='floor_truss', include_roof=True),
        'joist': build_model(_plan(), foundation='crawl', floor_system='2x10', include_roof=True),
        'pole': build_model(_plan(), structure='pole', pole=dict(POLE), include_roof=True, eave_in=18,
                            wall_height_in=WALL_H),
    }
    for faces in out.values():
        FM.annotate_faces(faces)
    return out


def _framing(faces):
    import viewer3d as v3
    return [f for f in faces if f['m'] in v3._FRAMING]


def test_r12b_every_sawn_framing_face_resolves_to_a_framing_key(scenes):
    for name, faces in scenes.items():
        left = Counter()
        for f in _framing(faces):
            k = FM.key_for_face(f)
            if f['m'] in NOT_SAWN:
                assert k is None or f['m'] == 'post', (name, f['m'])
                left[(f['m'], f.get('part'))] += 1
                continue
            assert k is not None and FM.is_framing_key(k), (name, f['m'], f.get('part'))
            assert FM.parse_key(k)[0] == FM.face_tag(f)
        assert set(m for m, _ in left) <= NOT_SAWN, left
        # Non-framing faces never get a framing key.
        assert all(FM.key_for_face(f) is None for f in faces if f['m'] in ('wall_ext', 'roof', 'glass', 'ground', 'gable'))


def test_r12b_tji_floor_tags(scenes):
    faces = scenes['tji']
    for m in ('tji_flange', 'tji_web', 'osb_rim'):
        sel = [f for f in faces if f['m'] == m]
        assert sel, m
        assert all(FM.key_for_face(f) == 'framing:' + m for f in sel)
        assert all(f.get('part') == m and f.get('kind') == m for f in sel)         # CQ tags them three ways
    # Two flanges (6 faces each) per web.
    assert len([f for f in faces if f['m'] == 'tji_flange']) == 2 * len([f for f in faces if f['m'] == 'tji_web'])


def test_r12b_floor_truss_chords_are_lvl_and_rim_is_osb(scenes):
    faces = scenes['truss']
    lvl = [f for f in faces if f['m'] == 'lvl']
    assert lvl and all(FM.key_for_face(f) == 'framing:lvl' and f.get('part') == 'floor_truss' for f in lvl)
    assert all(FM.key_for_face(f) == 'framing:osb_rim' for f in faces if f['m'] == 'osb_rim')
    # A solid-joist floor keeps its rim / joists as dimensional lumber.
    joist = scenes['joist']
    assert not [f for f in joist if f['m'] in ('tji_flange', 'tji_web', 'osb_rim', 'lvl')]
    assert all(FM.key_for_face(f) == 'framing:lumber' for f in joist if f['m'] == 'joist')


def test_r12b_pole_barn_carriers_skirt_and_posts(scenes):
    faces = scenes['pole']
    car = [f for f in faces if f.get('part') == 'carrier']
    assert len(car) == 24 and all(f['m'] == 'header' for f in car)
    assert all(FM.key_for_face(f) == 'framing:pt' for f in car)
    # 2 bands per eave wall (inside + outside), eave walls at x = 0 and x = W, none on the gables.
    bands = defaultdict(set)
    for i in range(0, len(car), 6):
        xs = [v[0] for f in car[i:i + 6] for v in f['v']]
        cx = 0.5 * (min(xs) + max(xs))
        wall = 0 if abs(cx) < 20 else (1 if abs(cx - W) < 20 else None)
        assert wall is not None, cx
        bands[wall].add(round(cx, 2))
        assert len({f['pid'] for f in car[i:i + 6]}) == 1                      # six faces, one piece
    assert sorted(len(v) for v in bands.values()) == [2, 2]                    # inside and outside, per eave wall
    assert sum(1 for i in range(0, len(car), 6)) == 4
    for w, xs in bands.items():
        a, b = sorted(xs)
        assert b - a == pytest.approx(2 * (5.5 / 2 + 0.75), abs=0.05)
    skirt = [f for f in faces if f.get('part') == 'skirt']
    assert len(skirt) == 24 and all(FM.key_for_face(f) == 'framing:pt' for f in skirt)
    poles = [f for f in faces if f['m'] == 'pole']
    assert poles and all(FM.key_for_face(f) == 'framing:pt_incised' for f in poles)
    # Girts / knee braces are SPF, rafters / purlins / trusses are lumber.
    assert all(FM.key_for_face(f) == 'framing:spf' for f in faces if f['m'] == 'girt' and f.get('part') != 'skirt')
    assert all(FM.key_for_face(f) == 'framing:lumber' for f in faces if f['m'] == 'roof_frame')


def test_r12b_members_carry_axis_origin_and_one_pid_per_box(scenes):
    for name, faces in scenes.items():
        fr = [f for f in faces if FM.face_tag(f)]
        assert fr
        for f in fr:
            assert f['frame_key'] == FM.material_key(FM.face_tag(f))
            assert f.get('axis') is not None and f.get('origin') is not None and f.get('pid') is not None, name
            assert math.isclose(math.sqrt(sum(c * c for c in f['axis'])), 1.0, abs_tol=1e-6)
        by = Counter(f['pid'] for f in fr)
        # Boxes of 6 faces (the pole corner posts are emitted twice by the generator, so 12 there).
        assert all(n % 6 == 0 for n in by.values()), (name, [n for n in by.values() if n % 6][:5])
        seeds = {FM.piece_seed(p) for p in by}
        assert len(seeds) >= 20, (name, len(seeds))                              # pieces differ


def test_r12b_axis_follows_the_member(scenes):
    """A stud is vertical, a TJI flange runs along the joist (horizontal), a pole is vertical, a rafter is sloped."""
    def first(faces, **kw):
        return next(f for f in faces if all(f.get(k) == v for k, v in kw.items()))
    assert abs(first(scenes['tji'], m='stud')['axis'][2]) > 0.99
    assert abs(first(scenes['tji'], m='tji_flange')['axis'][2]) < 0.01
    assert abs(first(scenes['pole'], m='pole')['axis'][2]) > 0.99
    rafter = [f for f in scenes['tji'] if f['m'] == 'roof_frame' and f.get('part') is None]
    assert any(0.1 < abs(f['axis'][2]) < 0.95 for f in rafter)


def _wired_scene3d():
    """scene3d with the r12b wiring: the real module once CQ has landed it, else HEAD scene3d + the diff in a temp dir."""
    src = (ROOT / 'scene3d.py').read_text(encoding='utf-8')
    if 'FM.key_for_face' in src:
        import scene3d
        return scene3d
    tmp = Path(tempfile.mkdtemp(prefix='r12b_s3d_'))
    (tmp / 'scene3d.py').write_bytes((ROOT / 'scene3d.py').read_bytes())
    r = subprocess.run(['git', 'apply', '--whitespace=nowarn', str(DIFF)], cwd=str(tmp), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    spec = importlib.util.spec_from_file_location('scene3d_r12b_wired', str(tmp / 'scene3d.py'))
    mod = importlib.util.module_from_spec(spec)
    sys.modules['scene3d_r12b_wired'] = mod
    spec.loader.exec_module(mod)
    return mod


def test_r12b_scene3d_wiring_resolves_every_tagged_member(scenes):
    import viewer3d as v3
    s3 = _wired_scene3d()
    for name in ('tji', 'truss', 'joist', 'pole'):
        faces = scenes[name]
        sc = s3.build_scene(faces, None, 'exterior', {'stage': 'framing'})
        by = Counter()
        for m in sc.meshes:
            kind = m.material.partition(':')[0]
            by[(kind, m.part)] += m.faces
            if kind == 'framing':
                # Rows: seed rides on the binormal length (1 + seed), uv in inches (not 0..1).
                assert (m.verts.shape[1] == s3.STRIDE_F)
                bl = (m.verts[:, 11:14] ** 2).sum(axis=1) ** 0.5
                assert bl.min() >= 1.0 - 1e-4 and bl.max() <= 2.0 + 1e-4
        framing_faces = sum(n for (k, _), n in by.items() if k == 'framing')
        want = sum(1 for f in faces if f['m'] in v3._FRAMING and f['m'] not in NOT_SAWN)
        # Only faces the stage filter keeps are meshed; every kept sawn face is framing:*.
        kept_sawn = sum(n for (k, p), n in by.items() if k == 'framing')
        assert framing_faces == kept_sawn and framing_faces > 0
        assert framing_faces <= want
        leftover = {(k, p) for (k, p) in by if k == 'lumber'}
        assert all(p in ('tie', 'footing') for _, p in leftover), (name, leftover)       # steel ties / footing pad
        assert not [1 for (k, p) in by if k == 'framing' and p == 'tie']
    # Material specs exist for every framing key (MaterialResolver._make hook).
    res = s3.MaterialResolver({}, None, None)
    for t in FM.TAGS:
        sp = res.spec(FM.material_key(t))
        assert sp.key == 'framing:' + t and sp.roughness == FM.LOOK[t][1]


def test_r12b_wiring_diff_touches_only_scene3d():
    text = DIFF.read_text(encoding='utf-8')
    files = {ln.split(' b/')[-1].strip() for ln in text.splitlines() if ln.startswith('diff --git')}
    assert files == {'scene3d.py'}
