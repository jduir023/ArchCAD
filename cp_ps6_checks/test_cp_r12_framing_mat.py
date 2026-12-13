"""CP round 12: framing member materials (framing_mat.py + material.glsl proc_framing, u_proc 3).

CQ's framing members are tagged tji_flange / tji_web / osb_rim / lvl / lumber / fir / spf / pt / pt_incised; the
tag picks a procedural look (sawn SPF / fir with rings and knots, LVL veneers, OSB strands with a plain stencil,
pressure-treated green with optional incising), a deterministic per-piece seed rides on the binormal length so a
member keeps its colour frame to frame, and member-axis uv (inches) keep long members unstretched with end grain on
the cut faces.  Unit checks here; GL checks (NaN guards, per-piece colour, end grain) with CP_GL_TESTS=1."""
from __future__ import annotations

import math
import os
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from denngl_passes import framing_mat as FM  # noqa: E402
import pbr_materials as PM  # noqa: E402

NAN = float('nan')


def _src(rel):
    return (ROOT / rel).read_text(encoding='utf-8')


class _B:
    def __init__(self):
        self.rows, self.idx, self.faces = [], [], 0


# ---- tag lookup -------------------------------------------------------------------------------------

def test_r12_tags_and_aliases():
    assert FM.TAGS == ('tji_flange', 'tji_web', 'osb_rim', 'lvl', 'lumber', 'fir', 'spf', 'pt', 'pt_incised')
    for t in FM.TAGS:
        assert FM.canon_tag(t) == t and FM.canon_tag(t.upper()) == t and FM.canon_tag('framing:' + t) == t
    assert FM.canon_tag('TJI-Flange') == 'tji_flange' and FM.canon_tag('osb rim') == 'osb_rim'
    for a, t in (('web', 'tji_web'), ('rim_board', 'osb_rim'), ('douglas_fir', 'fir'), ('pressure_treated', 'pt'),
                 ('pt_post', 'pt_incised'), ('skirt', 'pt'), ('dimensional', 'lumber'), ('lvl_header', 'lvl')):
        assert FM.canon_tag(a) == t
    for bad in (None, '', 'steel', 'framing:', 'framing:nope', 3, NAN, 'drywall'):
        assert FM.canon_tag(bad) is None
        assert FM.material_key(bad) is None and FM.framing_material(bad) is None
    assert set(FM.V3_MAT_TAG.values()) <= set(FM.TAGS)


def test_r12_material_key_spec_and_lookup():
    assert FM.material_key('tji_web') == 'framing:tji_web'
    assert FM.material_key('pt', '#8FA070') == 'framing:pt:#8fa070'
    assert FM.material_key('pt', 'not a colour') == 'framing:pt'
    assert FM.parse_key('framing:pt:#8fa070') == ('pt', '#8fa070')
    assert FM.parse_key('framing:lvl') == ('lvl', FM.LOOK['lvl'][0])
    assert FM.parse_key('lumber:#ffffff') == (None, None) and FM.is_framing_key('framing:spf')
    d = FM.framing_material('fir', member_id=('stud', 7))
    assert d['key'] == 'framing:fir' and d['tag'] == 'fir' and d['tile'] == (1.0, 1.0)
    assert d['seed'] == FM.piece_seed(('stud', 7)) and d['frame'] == (1.0, 1.0, 0.0, 0.0)
    assert FM.lookup is FM.framing_material
    want = {'tji_flange': 2, 'lvl': 2, 'tji_web': 3, 'osb_rim': 3, 'lumber': 1, 'fir': 1, 'spf': 1, 'pt': 4, 'pt_incised': 4}
    for t, typ in want.items():
        u = FM.frame_uniform(FM.material_key(t))
        assert u[0] == typ and 0.0 <= u[1] <= 1.0 and u[2] == (1.0 if t == 'pt_incised' else 0.0)
    assert FM.frame_uniform('framing:lvl')[3] == 1.0 and FM.frame_uniform('framing:tji_flange')[3] == 0.0
    assert FM.frame_uniform('lumber:#ffffff') == (0.0, 0.0, 0.0, 0.0)


def test_r12_material_spec_needs_scene3d():
    pytest.importorskip('PySide6')
    s = FM.material_spec('framing:osb_rim')
    assert s.key == 'framing:osb_rim' and s.base == FM.LOOK['osb_rim'][0] and tuple(s.tile) == (1.0, 1.0)
    assert FM.material_spec('glass') is None


def test_r12_pbr_materials_resolves_framing_to_proc3():
    for t in FM.TAGS:
        k = FM.material_key(t)
        m = PM.resolve({'key': k, 'base': FM.LOOK[t][0], 'roughness': FM.LOOK[t][1], 'tile': FM.TILE})
        assert m['set'] == 'proc:framing' and m['proc'] == 3
        # UX1: sawn / PT lumber also binds the CC0 Wood049 albedo as its grain (owner: framing lost its wood grain)
        if int(m['frame'][0] + 0.5) in (1, 4):
            assert set(m['maps']) == {'albedo'} and m['maps']['albedo'].endswith('Wood049_2K-JPG_Color.jpg')
        else:
            assert m['maps'] == {}
        assert m['uv_scale'] == (1.0, 1.0) and m['stochastic'] is False and m['tint_mode'] == 0
        assert m['frame'] == FM.frame_uniform(k) and 0.45 <= m['roughness'] <= 0.97
    # the old sticks keep their CC0 lumber set (CQ's hook decides which members move to the new look)
    assert PM.resolve({'key': 'lumber:#c8a878', 'tile': (48.0, 12.0)})['set'] == 'Wood049'
    assert PM.resolve({'key': 'osb:#d8b56a'})['set'] == 'Chipboard005'
    assert any(r['kind'] == 'framing' for r in PM.table())


def test_r12_binder_and_shader_wiring():
    b = _src('denngl_passes/base.py')
    assert "'u_frame': tuple(float(x) for x in (m.get('frame') or (0.0, 0.0, 0.0, 0.0)))" in b
    g = _src('shaders/material.glsl')
    assert 'uniform vec4 u_frame;' in g and 'if (u_proc == 3) proc_framing(uv, T, B, Nn, tbn, s);' in g
    assert "'proc:framing': (3, (1.0, 1.0))" in _src('pbr_materials.py')
    assert 'proc:framing' in _src('assets/ASSETS.md')


# ---- per-piece seed ------------------------------------------------------------------------------

def test_r12_piece_seed_deterministic_and_spread():
    ids = [('joist', i) for i in range(300)] + [f'stud-{i}' for i in range(100)] + list(range(100))
    a = [FM.piece_seed(i) for i in ids]
    assert a == [FM.piece_seed(i) for i in ids]
    assert all(0.0 <= s < 1.0 and abs(s * FM.SEED_STEPS - round(s * FM.SEED_STEPS)) < 1e-9 for s in a)
    assert len(set(a)) >= 50                                    # neighbours do not share a colour
    assert FM.piece_seed(None) == 0.0
    for odd in ({'a': 1}, NAN, (1, (2, 3)), b'\xff', 'é'):
        s = FM.piece_seed(odd)
        assert math.isfinite(s) and 0.0 <= s < 1.0

    class Bad:
        def __repr__(self):
            raise RuntimeError('no')
    assert FM.piece_seed(Bad()) == 0.0
    # same in a fresh interpreter with another hash seed (no Python hash() in the seed)
    code = 'from denngl_passes import framing_mat as F; print(repr([F.piece_seed(i) for i in %r]))' % (ids[:40],)
    env = dict(os.environ, PYTHONHASHSEED='12345', PYTHONPATH=str(ROOT))
    out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, env=env, cwd=str(ROOT), timeout=60)
    assert out.returncode == 0, out.stderr
    assert eval(out.stdout.strip()) == a[:40]


# ---- member-axis uv, end grain, seed on the binormal ----------------------------------------------

MEMBERS = {
    'joist 16 ft along x': ((0, 0, 24), (192, 0, 24), 1.5, 9.25),
    'tji flange 20 ft along y': ((10, 0, 30), (10, 240, 30), 2.5, 1.5),
    'stud 92 in': ((5, 5, 1.5), (5, 5, 93.5), 3.5, 1.5),
    'rafter 6/12 at 30 deg': ((0, 0, 100), (150 * math.cos(0.52), 150 * math.sin(0.52), 175), 1.5, 7.25),
    'pt post embedded': ((200, 20, -36), (200, 20, 120), 5.5, 5.5),
}


def _quick_inv(q):                                            # Quick -> model: the one shared map (quick_frame)
    import quick_frame
    return np.array(quick_frame.from_quick(q))


@pytest.mark.parametrize('name', sorted(MEMBERS))
def test_r12_uv_runs_along_member_in_inches_with_end_grain(name):
    p0, p1, w, d = MEMBERS[name]
    L = float(np.linalg.norm(np.subtract(p1, p0)))
    axis = np.subtract(p1, p0) / L
    b = _B()
    n_rows = FM.emit_member(b, p0, p1, w, d, member_id=name)
    assert n_rows == 24 and len(b.idx) == 36 and b.faces == 6
    R = np.asarray(b.rows, 'f8')
    assert R.shape == (24, 14) and np.isfinite(R).all()
    seed = FM.piece_seed(name)
    ends = sides = 0
    for f in range(6):
        q = R[4 * f:4 * f + 4]
        P = np.array([_quick_inv(r[0:3]) for r in q])
        N = _quick_inv(q[0, 3:6]); T = _quick_inv(q[0, 8:11]); Bn = _quick_inv(q[0, 11:14])
        assert np.allclose(np.linalg.norm(T), 1.0, atol=1e-6)
        assert np.linalg.norm(Bn) == pytest.approx(1.0 + seed, abs=1e-6)       # the piece seed rides on |B|
        assert abs(float(T @ axis)) > 0.999                                      # tangent = member axis on every face
        uv = q[:, 6:8]
        for i in range(4):
            for j in range(4):
                dp = P[j] - P[i]
                if abs(float(N @ axis)) > 0.7:
                    continue
                # side face: u is inches along the member, v inches across: no stretch on a long member
                assert uv[j, 0] - uv[i, 0] == pytest.approx(float(dp @ axis), abs=1e-6)
        if abs(float(N @ axis)) > 0.7:
            ends += 1
            span = sorted([float(np.ptp(uv[:, 0])), float(np.ptp(uv[:, 1]))])
            assert span == pytest.approx(sorted([w, d]), abs=1e-6)              # the cut end shows the section
            assert np.abs(uv).max() <= max(w, d) / 2 + 1e-6                     # ... centred on the centre line
        else:
            sides += 1
            assert float(np.ptp(uv[:, 0])) == pytest.approx(L, abs=1e-6)
            assert float(np.abs(uv[:, 1]).max()) <= max(w, d) / 2 + 1e-6
    assert ends == 2 and sides == 4


def test_r12_emit_face_matches_scene3d_layout_both_sides():
    vs = [(0.0, 0.0, 0.0), (96.0, 0.0, 0.0), (96.0, 0.0, 3.5), (0.0, 0.0, 3.5)]
    b = _B()
    assert FM.emit_face(b, vs, (0.0, -1.0, 0.0), 'framing:spf', axis=(1, 0, 0), member_id=1) == 8
    assert len(b.rows) == 8 and len(b.idx) == 12 and all(len(r) == 14 for r in b.rows)
    f, k = np.asarray(b.rows[:4]), np.asarray(b.rows[4:])
    assert np.allclose(k[:, 3:6], -f[:, 3:6]) and np.allclose(k[:, 6], -f[:, 6]) and np.allclose(k[:, 11:14], f[:, 11:14])
    # no axis: longest edge, still finite; degenerate / bad input -> nothing written
    b2 = _B()
    assert FM.emit_face(b2, vs, (0.0, -1.0, 0.0)) == 8 and np.isfinite(np.asarray(b2.rows)).all()
    for bad in (dict(vs=vs[:2], n=(0, -1, 0)), dict(vs=vs, n=(0, 0, 0)), dict(vs=vs, n=(NAN, 0, 0)),
                dict(vs=[(0, 0, 0)] * 4, n=(0, -1, 0))):
        b3 = _B()
        FM.emit_face(b3, bad['vs'], bad['n'], axis=(NAN, 0, 0) if bad['vs'] is vs else None)
        assert np.isfinite(np.asarray(b3.rows, 'f8').reshape(-1, 14)).all()
    assert FM.member_box((0, 0, 0), (0, 0, 0), 1.5, 3.5) == [] and FM.member_box((0, 0, 0), (9, 0, 0), 0, 3.5) == []


def test_r12_member_faces_for_the_hook():
    fs = FM.member_faces((0, 0, 24), (144, 0, 24), 2.5, 1.5, 'TJI-flange', ('tji', 0, 'top'), m='joist', uid=7)
    assert len(fs) == 6 and all(f['frame_key'] == 'framing:tji_flange' and f['pid'] == ('tji', 0, 'top') for f in fs)
    assert all(f['m'] == 'joist' and f['uid'] == 7 and f['detail'] == 'tji_flange' for f in fs)
    assert FM.member_faces((0, 0, 0), (9, 0, 0), 1, 1, 'steel', 1) == []


def test_r12_member_frame_rule_matches_shader():
    for ax in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0.3), (0.1, 0, 1)):
        a, b1, b2 = FM.member_frame(ax)
        A = np.array([a, b1, b2])
        assert np.allclose(A @ A.T, np.eye(3), atol=1e-9)
        assert np.allclose(np.cross(b2, a), b1)
        if abs(a[2]) < 0.9:
            assert b2[2] > 0.0                                   # depth axis points up on a horizontal / sloped member
    assert FM.member_frame((0, 0, 0)) is None and FM.member_frame((NAN, 0, 0)) is None
    g = _src('shaders/material.glsl')
    assert 'vec3 ref = abs(a.y) < 0.9 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0);' in g    # same rule, Quick +Y up


# ---- no logos / brand names -------------------------------------------------------------------------

BRANDS = ('trus joist', 'trusjoist', 'weyerhaeuser', 'louisiana-pacific', 'louisiana pacific', 'lp solidstart',
          'huber', 'advantech', 'zip system', 'norbord', 'georgia-pacific', 'boise cascade', 'versa-lam', 'microllam',
          'parallam', 'timberstrand', 'bci joist', 'roseburg', 'west fraser', 'tolko', 'ainsworth', 'arauco',
          'apa rated', 'pfs teco', 'yellawood', 'wolmanized', 'ecolife', 'severe weather', 'osmose')


def _proc_framing_src():
    g = _src('shaders/material.glsl')
    a = g.index('// r12 framing members')
    b = g.index('Surface sample_surface(')
    return g[a:b]


def test_r12_no_logos_or_brand_names_in_the_look():
    texts = {'framing_mat.py': _src('denngl_passes/framing_mat.py'), 'proc_framing': _proc_framing_src()}
    a = _src('assets/ASSETS.md')
    texts['ASSETS proc:framing'] = a[a.index('proc:framing'):a.index('proc:framing') + 1500]
    for name, t in texts.items():
        low = t.lower()
        for b in BRANDS:
            assert b not in low, (name, b)
        assert '\u00ae' not in t and '\u2122' not in t, name          # no (R) / TM marks
    # the stencil is boxes, bars and dots: no glyph / font tables, no text, no sampler
    st = texts['proc_framing']
    st = st[st.index('float fr_stencil('):st.index('void proc_framing(')]
    for w in ('glyph', 'font', 'char', 'letter', 'text', 'sampler', 'texture(', '[', 'logo'):
        assert w not in st.lower(), w
    # the framing look reads no texture at all (procedural only)
    body = texts['proc_framing']
    assert 'texture(' not in body and 'sampler' not in body


# ---- GL (CP_GL_TESTS=1 on Windows: real GPU under the lock) --------------------------------------

from test_cp_nan_guard import ctx, _set, _finite, _prog, _bind_samplers, _cam_uniforms, W, H  # noqa: E402,F401


def _member_mesh(gl, members):
    b = _B()
    for p0, p1, w, d, pid in members:
        FM.emit_member(b, p0, p1, w, d, member_id=pid)
    v = np.asarray(b.rows, 'f4')
    return gl.buffer(v.tobytes()), gl.buffer(np.asarray(b.idx, 'u4').tobytes()), v


def _draw(gl, prog, vbo, ibo):
    from denngl_passes.base import mesh_vao
    outs = [gl.texture((W, H), 4, dtype='f4') for _ in range(4)]
    depth = gl.depth_renderbuffer((W, H))
    fbo = gl.framebuffer(outs, depth)
    fbo.use()
    gl.viewport = (0, 0, W, H)
    fbo.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
    gl.enable(0x0B71)
    cache = {}
    mesh_vao(gl, prog, vbo, ibo, cache).render(4)
    gl.disable(0x0B71)
    a = np.frombuffer(outs[0].read(), 'f4').reshape(H, W, 4)
    for e in cache.values():
        e[3].release()
    for o in outs + [depth, fbo]:
        o.release()
    return a


def _framing_uniforms(p, tag):
    from denngl_passes.base import MaterialBinder
    m = PM.resolve({'key': FM.material_key(tag), 'base': FM.LOOK[tag][0], 'roughness': FM.LOOK[tag][1], 'tile': FM.TILE})

    class _T:
        stochastic_tiling = False
    _set(p, **MaterialBinder.uniforms(m, _T, 0))


def _setup(gl):
    p = _prog(gl, 'pbr')
    keep = _bind_samplers(gl, p, 'pbr', value=0.5)
    cu = _cam_uniforms()
    cu.update(u_sun_color=(3.0, 3.0, 3.0), u_ibl_intensity=1.0)
    _set(p, **cu)
    _set(p, u_opacity=1.0, u_emissive=(0.0, 0.0, 0.0), u_has_maps=0)
    return p, keep


# a deep plank across the view (side faces) and a big-section member running at the camera (its cut end), sized so
# the 64 x 48 test target (~4 in / px at the target) sees both
def _board(seed_id):
    return [((-70.0, 0.0, 20.0), (70.0, 0.0, 20.0), 4.0, 60.0, seed_id),
            ((40.0, -120.0, 40.0), (40.0, -40.0, 40.0), 40.0, 40.0, seed_id)]


def test_r12_gl_every_type_is_finite_and_textured(ctx):
    p, keep = _setup(ctx)
    vbo, ibo, _ = _member_mesh(ctx, _board('a'))
    for t in FM.TAGS:
        _framing_uniforms(p, t)
        a = _draw(ctx, p, vbo, ibo)
        _finite(a[..., :3], 0.0, 60000.0)
        cov = a[..., 3] > 0.5
        assert cov.sum() > 200, t
        lum = a[..., :3].sum(-1)[cov]
        assert lum.std() > 0.01 * lum.mean(), t                  # not a flat colour: grain / strands / veneers
    for t in keep + [vbo, ibo]:
        t.release()


def test_r12_gl_per_piece_colour_is_deterministic(ctx):
    p, keep = _setup(ctx)
    _framing_uniforms(p, 'lumber')
    ids = ['stud-1', 'stud-2']
    assert FM.piece_seed(ids[0]) != FM.piece_seed(ids[1])
    imgs = {}
    for i in ids:
        vbo, ibo, _ = _member_mesh(ctx, _board(i))
        imgs[i] = (_draw(ctx, p, vbo, ibo), _draw(ctx, p, vbo, ibo))
        vbo.release(); ibo.release()
    for i in ids:
        assert np.array_equal(imgs[i][0], imgs[i][1])           # same piece, same pixels, every frame
    a, b = imgs[ids[0]][0], imgs[ids[1]][0]
    cov = (a[..., 3] > 0.5) & (b[..., 3] > 0.5)
    assert np.abs(a[..., :3] - b[..., :3])[cov].mean() > 1e-3   # another piece, another colour / grain
    for t in keep:
        t.release()


def test_r12_gl_hostile_inputs_stay_finite(ctx):
    p, keep = _setup(ctx)
    vbo, ibo, v = _member_mesh(ctx, _board('h'))
    bad_vals = (NAN, float('inf'), -float('inf'), 1e30, -1e30, 0.0)
    for t in ('lumber', 'lvl', 'tji_web', 'pt_incised'):
        _framing_uniforms(p, t)
        for bad in bad_vals:
            _set(p, u_frame=(bad, bad, bad, bad))
            _finite(_draw(ctx, p, vbo, ibo)[..., :3], 0.0, 60000.0)
            _set(p, u_frame=FM.frame_uniform(FM.material_key(t)), u_base_color=(bad, 0.5, 0.5), u_roughness=bad)
            _finite(_draw(ctx, p, vbo, ibo)[..., :3], 0.0, 60000.0)
        _framing_uniforms(p, t)
    # hostile vertex data: zero / NaN tangent and binormal, huge and NaN uv
    for col, val in ((slice(8, 11), 0.0), (slice(11, 14), 0.0), (slice(8, 11), NAN), (slice(11, 14), NAN),
                     (slice(6, 8), NAN), (slice(6, 8), 1e30), (slice(11, 14), 1e30)):
        w = v.copy()
        w[:, col] = val
        vb = ctx.buffer(w.astype('f4').tobytes())
        _framing_uniforms(p, 'spf')
        _finite(_draw(ctx, p, vb, ibo)[..., :3], 0.0, 60000.0)
        vb.release()
    for t in keep + [vbo, ibo]:
        t.release()
