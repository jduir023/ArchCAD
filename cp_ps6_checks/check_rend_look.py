"""CP's DennGL look checks (cp-rend-look): shader compile per tier, pass contract,
tier renders + per-pass timing, a real scene3d scene through render_api.Frame, the
material map and asset licences.  Short GPU runs only, in an isolated process.

  .venv-rend\\Scripts\\python.exe cp_ps6_checks\\check_rend_look.py [--out results.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

WT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WT))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=str(WT / '.cp_scratch' / 'results' / 'check_rend_look.json'))
    ap.add_argument('--size', default='1280x720')
    a = ap.parse_args(argv)
    from cp_ps6_checks import _iso
    reg_before = _iso.owner_registry_snapshot()
    root = _iso.isolate('rend-look')
    from tests import _iso_settings
    ini_dir = _iso_settings.install()
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtCore import QSettings
    app = QGuiApplication(['check_rend_look'])
    loc = _iso.assert_isolated(app)
    qs = QSettings('DennTech', 'DennCad')
    assert qs.format() == QSettings.Format.IniFormat, qs.format()
    nrm = lambda x: os.path.normcase(os.path.abspath(str(x)))
    assert nrm(qs.fileName()).startswith(nrm(root)), qs.fileName()
    res = {'iso_root': str(root), 'cache_location': loc, 'qsettings_file': qs.fileName()}

    import moderngl
    import numpy as np
    import render_api
    import denngl_passes as dp
    from denngl_passes import tiers
    ctx = moderngl.create_standalone_context(require=330)
    res['gl'] = {k: ctx.info.get(k) for k in ('GL_VENDOR', 'GL_RENDERER', 'GL_VERSION')}

    # 1. compile every program x tier
    comp = dp.compile_all(ctx)
    res['compile'] = {'ok': sum(r['ok'] for r in comp), 'total': len(comp),
                      'failed': [r for r in comp if not r['ok']],
                      'ms_total': round(sum(r.get('ms', 0) for r in comp), 1)}

    # 2. contract: every pass satisfies render_api.RenderPass
    passes = dp.create_passes()
    res['contract'] = {
        'pass_order': [c.__name__ for c in dp.PASS_ORDER],
        'missing': {type(p).__name__: [m for m in ('name', 'budget_ms', 'setup', 'resize', 'run', 'release')
                                       if not hasattr(p, m)] for p in passes},
        'protocol_ok': (all(isinstance(p, render_api.RenderPass) for p in passes)
                        if getattr(render_api.RenderPass, '_is_runtime_protocol', False)
                        else 'n/a (RenderPass not runtime_checkable; attribute check above)'),
    }

    # 3. tier renders of the demo fixture (render_api.Frame path)
    from denngl_passes._local_pipeline import LocalRenderer
    from cp_ps6_checks.golden import VIEWS, write_png
    w, h = map(int, a.size.split('x'))
    res['tiers'] = {}
    outdir = WT / '.cp_scratch' / 'results' / 'tiers'
    for tn in tiers.TIER_NAMES:
      try:
        r = LocalRenderer(ctx, w, h, tn)
        r.load_demo()
        eye, tgt, hour, sky = VIEWS['front_pm']
        f = r.make_frame(eye, tgt, hour=hour, sky=sky)
        if r.tier.probes:
            r.capture_probe(f)
        for i in range(6):                         # warm-up (compile, bake, TAA history)
            r.render(r.make_frame(eye, tgt, hour=hour, sky=sky, t=i / 60))
        ms, pm = [], {}
        for i in range(30):
            f = r.make_frame(eye, tgt, hour=hour, sky=sky, t=(6 + i) / 60)
            ctx.finish()
            t0 = time.perf_counter()
            r.render(f)
            ctx.finish()
            ms.append((time.perf_counter() - t0) * 1000)
        r.render(f, timing=True)
        img = r.read_rgb(f)
        write_png(outdir / f'front_pm_{tn}.png', img)
        res['tiers'][tn] = {'frame_ms_median': round(float(np.median(ms)), 2), 'fps_median': round(1000 / float(np.median(ms)), 1),
                            'pass_ms_serialised': {k: round(v, 2) for k, v in r.pass_ms.items()},
                            'grass_drawn': f.targets.get('grass_drawn'), 'size': [w, h]}
        r.release()
      except Exception as ex:
        import traceback
        res['tiers'][tn] = {'error': repr(ex), 'trace': traceback.format_exc()[-1500:]}

    # 4. a real scene3d scene through adapt() (warm-up faces from scene3d)
    try:
        import scene3d
        faces = scene3d.warmup_faces()
        scene = scene3d.build_scene(faces)
        bufs = {i: (ctx.buffer(np.ascontiguousarray(m.verts, 'f4').tobytes()),
                    ctx.buffer(np.ascontiguousarray(m.index, 'u4').tobytes())) for i, m in enumerate(scene.meshes)}
        from denngl_passes._local_api import LocalGPU, look_at, perspective
        from denngl_passes import pbr_materials_check
        rp = dp.create_passes()
        gpu = LocalGPU(ctx)
        for p in rp:
            p.setup(gpu)
            p.resize(640, 360)
        c = np.asarray(scene.center, 'f4')
        e = c + np.array([-1.0, 0.6, 1.4], 'f4') * float(scene.radius) * 1.6
        view, proj = look_at(e, c), perspective(40.0, 640 / 360, 2.0, float(scene.radius) * 40)
        fr = render_api.Frame(width=640, height=360, dpr=1.0, view=view.T.copy(), proj=proj.T.copy(),
                              view_proj=(proj @ view).T.copy(), eye=tuple(float(x) for x in e),
                              sun_dir=tuple(scene3d.sun_params(14.0, 'day')['sunDir']), tier='medium',
                              visible=list(range(len(scene.meshes))), targets={'mesh_buffers': bufs}, scene=scene)
        for p in rp:
            p.run(fr)
        ctx.finish()
        img = np.frombuffer(fr.targets['output'].read(components=3), np.uint8).reshape(360, 640, 3)[::-1]
        write_png(outdir / 'scene3d_warmup_medium.png', img)
        res['scene3d'] = {'meshes': len(scene.meshes), 'materials': len(scene.materials),
                          'drawn_opaque': len(fr.targets['_cp_view'].opaque), 'drawn_glass': len(fr.targets['_cp_view'].glass),
                          'mean_rgb': [round(float(x), 1) for x in img.mean((0, 1))],
                          'material_map': pbr_materials_check.summary(scene.materials)}
        for p in rp:
            p.release()
        for vb, ib in bufs.values():
            vb.release(); ib.release()
    except Exception as ex:   # report, do not hide
        import traceback
        res['scene3d'] = {'error': repr(ex), 'trace': traceback.format_exc()[-1500:]}

    # 5. assets
    tot, files = 0, 0
    for d in ('pbr', 'hdri'):
        for p in (WT / 'assets' / d).rglob('*'):
            if p.is_file() and p.suffix.lower() in ('.jpg', '.png', '.hdr'):
                tot += p.stat().st_size
                files += 1
    lic = (WT / 'assets' / 'LICENSES.md').read_text(encoding='utf-8')
    res['assets'] = {'files': files, 'mib': round(tot / 1048576, 1),
                     'every_file_listed': all(p.name in lic for p in (WT / 'assets').rglob('*')
                                              if p.is_file() and p.suffix.lower() in ('.jpg', '.hdr'))}
    ctx.release()
    reg_after = _iso.owner_registry_snapshot()
    res['registry_in_process_identical'] = reg_before == reg_after
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1, default=str), encoding='utf-8')
    print(json.dumps(res, indent=1, default=str))
    ok = (res['compile']['ok'] == res['compile']['total'] and res['registry_in_process_identical']
          and not any('error' in v for v in res['tiers'].values()) and 'error' not in res['scene3d'])
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
