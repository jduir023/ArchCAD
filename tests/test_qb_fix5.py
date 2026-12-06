"""QB Batch 5 fixes (assessment 2026-12-06): geometry rules that must hold on ANY
plan, so each one runs over several generated plans plus the sample house."""
import math

import numpy as np
import pytest

import viewer3d as v3
from tests._general_plans import plan_items

PLANS = ('shed', 'lshape', 'ushape', 'twostory', 'oddangle', 'house_garage')


def _faces(plan, **kw):
    items = plan_items(plan)
    stories = 2 if plan == 'twostory' else 1
    kw.setdefault('rich', True)
    try:
        return v3.build_model(items, stories=stories, **kw)
    finally:
        v3._RICH = False


def _normal(f):
    p = np.asarray(f['v'], float)
    n = np.zeros(3)
    for i in range(len(p)):
        n += np.cross(p[i], p[(i + 1) % len(p)])
    ln = np.linalg.norm(n)
    return n / ln if ln > 1e-9 else None


@pytest.mark.parametrize('style', ['gable', 'hip'])
@pytest.mark.parametrize('plan', PLANS)
def test_a01_no_soffit_in_a_roof_plane(plan, style):
    faces = _faces(plan, roof_style=style)
    roofs = []
    for f in faces:
        if f['m'] == 'roof':
            n = _normal(f)
            if n is not None:
                p = np.asarray(f['v'], float)
                roofs.append((n, p[0], p[:, 0].min(), p[:, 0].max(), p[:, 1].min(), p[:, 1].max()))
    for f in faces:
        if f['m'] != 'soffit':
            continue
        n = _normal(f)
        if n is None:
            continue
        c = np.mean(np.asarray(f['v'], float), axis=0)
        for rn, rp, x0, x1, y0, y1 in roofs:
            if abs(float(np.dot(n, rn))) < 0.995:
                continue
            if not (x0 - 1 <= c[0] <= x1 + 1 and y0 - 1 <= c[1] <= y1 + 1):
                continue
            assert abs(float(np.dot(c - rp, rn))) > 1.0, (plan, style, c.tolist())


@pytest.mark.parametrize('plan', PLANS)
def test_a03_interior_cull_keeps_ground_drops_lid_and_whole_openings(plan):
    faces = _faces(plan)
    pts = np.asarray([p for f in faces if f['m'] != 'ground' for p in f['v']], float)
    center = (pts.min(axis=0) + pts.max(axis=0)) / 2.0
    for az in (0.0, 1.1, 2.3, 3.9, 5.2):
        vw = np.array([math.cos(az), math.sin(az), -0.6])
        hidden = v3.interior_hidden(faces, center, vw)
        assert not any(id(f) in hidden for f in faces if f['m'] == 'ground')
        assert all(id(f) in hidden for f in faces if f['m'] in ('ceiling', 'roof', 'soffit'))
        groups = {}
        for f in faces:
            if (f['m'] in v3.INTERIOR_OPENING and f.get('uid') is not None
                    and not f.get('ext_wall')):
                groups.setdefault(f['uid'], []).append(id(f) in hidden)
        for uid, flags in groups.items():
            assert all(flags) or not any(flags), (plan, az, uid)


@pytest.mark.parametrize('plan', PLANS)
@pytest.mark.parametrize('fdn', ['piers_house', 'slab', 'crawl', 'poured'])
def test_a05_foundation_under_the_framing(plan, fdn):
    if fdn == 'piers_house':
        faces = _faces(plan, foundation='piers', pole={'house_foundation': True})
    else:
        faces = _faces(plan, foundation=fdn)
    for stage in ('framing', 'seq_foundation', 'seq_walls'):
        rank = v3._STAGE_RANK[stage]
        fdn_faces = [f for f in faces if v3.stage_mat(f) == 'foundation'
                     and v3._stage_allows(v3.stage_mat(f), rank)]
        assert fdn_faces, (plan, fdn, stage)
        top = max(p[2] for f in fdn_faces for p in f['v'])
        assert top >= -2.0, (plan, fdn, stage, top)     # reaches up to the floor line


def test_a05_foundation_stage_listed_for_a_house_foundation():
    faces = _faces('lshape', foundation='piers', pole={'house_foundation': True})
    assert 1 in v3.available_sequence({v3.stage_mat(f) for f in faces})


def test_a04_kept_dialog_refreshes_the_sequence_and_caption():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    tiny = [{'m': 'ground', 'v': [(0, 0, -6), (240, 0, -6), (240, 240, -6)], 'lift': 0, 'rgb': (90, 140, 70)}]
    d = v3.Viewer3DDialog(tiny, renderer='classic', load_qml=False)
    try:
        assert len(d._seq_avail) == 2
        for plan in ('lshape', 'shed', 'lshape'):
            faces = v3.build_model(plan_items(plan), foundation='piers', roof_style='hip')
            d.apply_drawing(faces, renderer='classic', foundation='piers', roof_style='hip')
            want = v3.available_sequence({v3.stage_mat(f) for f in d._view._faces})
            assert d._seq_avail == want and len(want) > 2, (plan, d._seq_avail, want)
            assert d._seq_slider.maximum() == len(want) - 1
            assert getattr(d._view, '_roof_style', 'hip') == 'hip'
    finally:
        d.close()
        d.deleteLater()


def test_w003_quick_drains_the_furnished_house_in_a_few_slices():
    from tests.test_cq_rend_general import load_plan
    import viewer3d_quick as vq
    faces, _ = load_plan('fixture:test_data/wren-test-house-20261127.acad')
    sc = vq.build_scene(faces)
    W = vq.QuickViewer3DWidget
    ordered = W._ordered_meshes(None, sc)
    shim = type('Shim', (), {'_warmup_only': False, '_rebuild_flush': False,
                             '_warm_stage': 0, '_scene': sc})()
    shim._shell_prefix_len = lambda o, _s=shim: W._shell_prefix_len(_s, o)
    shim._tail_batch = lambda lo, _s=shim: W._tail_batch(_s, lo)
    saved = set(vq._WARM_KEYS)
    try:
        vq._WARM_KEYS.clear()
        already = slices = tail_slices = 0
        n_shell = W._shell_prefix_len(None, ordered)
        while already < len(ordered):
            n = W._next_upload_batch(shim, ordered, already)
            assert n >= 1
            part = ordered[already:already + n]
            if already >= n_shell:
                tail_slices += 1
                new = {vq._shader_sig(sc.materials.get(m.material)) for m in part
                       if m.material not in vq._WARM_KEYS}
                warm = {vq._shader_sig(sc.materials.get(k)) for k in vq._WARM_KEYS if k in sc.materials}
                assert len(new - warm) <= 1, new - warm          # one new shader per slice
                assert sum(len(m.verts) for m in part) <= vq.TAIL_MAX_VERTS or n == 1
            vq._WARM_KEYS.update(m.material for m in part)
            already += n
            slices += 1
            assert slices < 400
        tail = len(ordered) - n_shell
        assert tail_slices * 4 <= tail, (tail_slices, tail)       # was one mesh per slice
    finally:
        vq._WARM_KEYS.clear()
        vq._WARM_KEYS.update(saved)


@pytest.mark.parametrize('plan', ['shed', 'twostory', 'house_garage'])
def test_a11_a12_orbit_stays_over_grade_and_zoom_is_bounded(plan):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from scene3d import camera_params
    faces = v3.build_model(plan_items(plan), stories=2 if plan == 'twostory' else 1)
    w = v3.Viewer3DWidget()
    try:
        w.resize(900, 600)
        w.set_model(faces, reset=True)
        w.reset_view()
        grade = w._grade_z()
        w._cam['el'] = w._min_elev()
        R = v3._camera_matrix(w._cam['az'], w._cam['el'])
        fwd = R.T @ np.array([0.0, 1.0, 0.0])
        dist = float(w._cam['dist']) * float(w._cam.get('fov', 1.0))
        eye = np.asarray(w._cam['center'], float) - fwd * dist
        assert eye[2] >= grade + w.EYE_OVER_GRADE_IN - 0.5, (eye[2], grade)
        for _ in range(200):
            w._zoom_by(0.5)
        assert camera_params(w._cam, 900, 600)['fov'] <= w.MAX_FOV_DEG + 0.5
        w.reset_view()
        fit = w._cam['scale']
        for _ in range(200):
            w._zoom_by(2.0)
        assert w._cam['scale'] <= fit * w.MAX_ZOOM_X_FIT * 1.01
        w._zoom_by(0.5)
        assert w._cam['scale'] < fit * w.MAX_ZOOM_X_FIT     # can always zoom back out
    finally:
        w.close()
        w.deleteLater()


@pytest.mark.parametrize('plan', ['twostory'])
def test_a09_upper_floor_framing_waits_for_the_walls(plan):
    faces = _faces(plan, foundation='crawl')
    walls_top1 = max(p[2] for f in faces if f['m'] == 'stud' and int(f.get('lift') or 0) == 1
                     for p in f['v'])
    floor_rank = v3._STAGE_RANK['seq_floor']
    shown = [f for f in faces if v3._stage_allows(v3.stage_mat(f), floor_rank)
             and f['m'] in v3._UPPER_FLOOR_FRAMING + ('floor',)]
    assert shown, 'the ground-floor deck still shows at the floor stage'
    assert max(p[2] for f in shown for p in f['v']) < walls_top1 - 12.0
    walls_rank = v3._STAGE_RANK['seq_walls']
    up = [f for f in faces if v3.stage_mat(f).endswith('_up')]
    assert up and all(v3._stage_allows(v3.stage_mat(f), walls_rank) for f in up)
    assert all(v3._stage_allows(v3.stage_mat(f), floor_rank, ghost=True) for f in up)


def test_a10_post_frame_has_no_osb_or_wrap_looks():
    from scene3d import build_scene
    room = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}]
    pole = v3.build_model(room, structure='pole', rich=True)
    v3._RICH = False
    stick = _faces('shed')
    for stage in ('sheathing', 'seq_sheath', 'seq_openings'):
        keys = {m.material for m in build_scene(pole, None, 'exterior', {'stage': stage}).meshes
                if m.part in ('wall', 'gable', 'roof')}
        assert not ({'osb', 'wrap'} & keys), (stage, keys)
    keys = {m.material for m in build_scene(stick, None, 'exterior', {'stage': 'sheathing'}).meshes}
    assert 'osb' in keys
