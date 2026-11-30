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

    # 3. tier renders of the demo fixture (real GpuScene / GpuHandle / Frame path, see _headless)
    from denngl_passes._headless import HeadlessRenderer
    from denngl_passes import ibl_cache
    from cp_ps6_checks.golden import VIEWS, write_png
    w, h = map(int, a.size.split('x'))
    res['ibl_cache_dir'] = ibl_cache.cache_dir()
    res['tiers'] = {}
    outdir = WT / '.cp_scratch' / 'results' / 'tiers'
    for tn in tiers.TIER_NAMES:
      try:
        r = HeadlessRenderer(ctx, w, h, tn)
        r.load_demo()
        eye, tgt, hour, sky = VIEWS['front_pm'][:4]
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
        pass_ms = dict(r.pass_ms)
        img = r.read_rgb(f)
        write_png(outdir / f'front_pm_{tn}.png', img)
        # far lawn view: blades -> grass-card ring hand-over
        lf = VIEWS['lawn_far']
        for i in range(4):
            fl = r.make_frame(*lf[:2], hour=lf[2], sky=lf[3], t=0.0)
            r.render(fl)
        write_png(outdir / f'lawn_far_{tn}.png', r.read_rgb(fl))
        res['tiers'][tn] = {'frame_ms_median': round(float(np.median(ms)), 2), 'fps_median': round(1000 / float(np.median(ms)), 1),
                            'frame_ms_p99': round(float(np.percentile(ms, 99)), 2),
                            'pass_ms_serialised': {k: round(v, 2) for k, v in pass_ms.items()},
                            'ao_mode': f.targets.get('ao_mode') if r.tier.ssao else 'off',
                            'grass_drawn': f.targets.get('grass_drawn'), 'cards_drawn_lawn_far': fl.targets.get('cards_drawn'),
                            'presented_to_screen': bool(f.targets.get('presented')), 'size': [w, h], **r.stats()}
        r.release()
      except Exception as ex:
        import traceback
        res['tiers'][tn] = {'error': repr(ex), 'trace': traceback.format_exc()[-1500:]}

    # 3b. IBL disk cache: a fresh renderer for the same sky must load, not bake; a corrupt
    #     file must be dropped and re-baked; the directory is the production layout under the
    #     isolated LOCALAPPDATA (never the owner's).
    try:
        ibl_cache.wait_writes()
        d = res['ibl_cache_dir']
        eye, tgt, hour, sky = VIEWS['front_pm'][:4]

        def one():
            r = HeadlessRenderer(ctx, 320, 180, 'high')
            r.load_demo()
            r.render(r.make_frame(eye, tgt, hour=hour, sky=sky))
            sp = next(p for p in r.passes if p.name == 'sky_ibl')
            st = dict(r.stats(), load_ms=round(getattr(sp, 'last_load_ms', -1.0), 2),
                      bake_ms=round(getattr(sp, 'last_bake_ms', -1.0), 2))
            r.release()
            ibl_cache.wait_writes()
            return st
        hit = one()
        files = sorted(f for f in os.listdir(d) if f.endswith('.npz')) if d and os.path.isdir(d) else []
        corrupt = {}
        if files:
            for fn in files:                                          # every bake -> junk
                with open(os.path.join(d, fn), 'wb') as fh:
                    fh.write(b'PK\x03\x04 not a zip')
            after = one()                                             # must drop + re-bake + rewrite
            good = [fn for fn in sorted(os.listdir(d)) if fn.endswith('.npz')
                    and ibl_cache.load(fn[:-4], d) is not None]
            corrupt = {'after_corrupting': after, 'valid_after_rebake': len(good)}
        res['ibl_cache'] = {'dir': d, 'production_dir': ibl_cache.production_dir(),
                            'owner_dir': os.path.join(os.environ.get('DENNCAD_OWNER_LOCALAPPDATA', ''), *ibl_cache.APP_PATH),
                            'owner_dir_exists': os.path.isdir(os.path.join(os.environ.get('DENNCAD_OWNER_LOCALAPPDATA', '?'), *ibl_cache.APP_PATH)),
                            'second_renderer': hit, 'files': len(files), **corrupt, 'stats': dict(ibl_cache.stats),
                            'under_iso_root': bool(d) and os.path.normcase(d).startswith(os.path.normcase(str(root)))}
    except Exception as ex:
        import traceback
        res['ibl_cache'] = {'error': repr(ex), 'trace': traceback.format_exc()[-1500:]}
    try:
        import gpu
        res['gpu_tier_settings'] = gpu.TIER_SETTINGS
    except Exception as ex:
        res['gpu_tier_settings'] = {'error': repr(ex)}

    # 4. a real scene3d scene (warm-up faces, scene.ground -> derived lawn + cards) at 640x360
    try:
        import scene3d
        from denngl_passes import pbr_materials_check
        faces = scene3d.warmup_faces()
        scene = scene3d.build_scene(faces)
        r = HeadlessRenderer(ctx, 640, 360, 'medium', edges=True)
        g = r.load_scene(scene)
        cam = {'az': 0.85, 'el': 0.38, 'center': tuple(scene.center), 'scale': 1.0, 'dist': float(scene.radius) * 3.2,
               'panx': 0.0, 'pany': 0.0, 'proj': 'persp', 'fov': 1.0}
        for i in range(3):
            fr = r.make_frame(cam=cam, hour=14.0, sky='')
            r.render(fr)
        img = r.read_rgb(fr)
        write_png(outdir / 'scene3d_warmup_medium.png', img)
        fv = fr.targets['_cp_view']
        res['scene3d'] = {'meshes': len(scene.meshes), 'materials': len(scene.materials), 'batches': len(g.batches),
                          'ground': g.ground is not None, 'drawn_opaque': len(fv.opaque), 'drawn_glass': len(fv.glass),
                          'grass_drawn': fr.targets.get('grass_drawn'), 'cards_drawn': fr.targets.get('cards_drawn'),
                          'mean_rgb': [round(float(x), 1) for x in img.mean((0, 1))],
                          'material_map': pbr_materials_check.summary(scene.materials)}
        r.release()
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
    lic = (WT / 'assets' / 'ASSETS.md').read_text(encoding='utf-8')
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
