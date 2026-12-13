"""Headless driver for the passes (CP; checks, goldens, perf only - not used by the app).

Drives the passes the way viewer3d_denngl.DennGLWidget (CQ, 7d33917) does, on a standalone
moderngl context, with the REAL Phase 1 pieces: denngl_scene.GpuScene for the mesh upload,
viewer3d_denngl.GpuHandle for setup(), viewer3d_denngl.look_at / perspective / gl_mat /
camera_matrices for the matrices, render_api.Frame for the per-frame call, and the same
sun_color formula as DennGLWidget._draw.  Frame.targets carries 'screen' (an RGBA8 FBO) and
'size' like the widget, so PresentPass is exercised too.  No window, settings or network.
"""
from __future__ import annotations

import time
from types import SimpleNamespace as NS

from ._mgl import moderngl
import numpy as np

from . import create_passes, tiers
from .frame_view import FrameView, set_uniform
from .ssr_probes import ReflectionProbe


def _phase1():
    import viewer3d_denngl as v
    return v


class HeadlessRenderer:
    def __init__(self, ctx, width, height, tier='high', edges=None, style='shaded'):
        self.ctx = ctx
        self.tier = tiers.tier(tier)
        self.edges = edges
        self.view = NS(_ctx=ctx, _gpu_scene=None, _tier=self.tier.name, _edges=edges, _style=style)
        self.gpu = _phase1().GpuHandle(self.view)
        self.passes = create_passes()
        for p in self.passes:
            p.setup(self.gpu)
        self.w = self.h = 0
        self.screen = self._screen_rb = None
        self.resize(width, height)
        self.probe = None
        self.scene = None
        self.pass_ms = {}
        self.center = (0.0, 0.0, 0.0)

    def set_style(self, style):
        """'shaded' | 'clay' | 'lines' (Hidden lines); the scene's materials come from
        build_scene(filters={'style': ...}), this switches the passes (no yard, no grass, edges)."""
        self.view._style = style if style in ('shaded', 'clay', 'lines') else 'shaded'

    def set_tier(self, name):
        self.tier = tiers.tier(name)
        self.view._tier = self.tier.name

    def resize(self, w, h):
        self.w, self.h = int(w), int(h)
        if self.screen is not None:
            self.screen.release()
            self._screen_rb.release()
        self._screen_rb = self.ctx.renderbuffer((self.w, self.h), 4)
        self.screen = self.ctx.framebuffer([self._screen_rb])
        for p in self.passes:
            p.resize(self.w, self.h)

    # -- scenes --------------------------------------------------------------
    def load_scene(self, scene):
        """A scene3d.Scene (or Scene-shaped object) -> real denngl_scene.GpuScene."""
        from denngl_scene import GpuScene
        if self.view._gpu_scene is not None:
            self.view._gpu_scene.release()
        self.scene = scene
        if getattr(scene, 'ground', None) and not getattr(scene, 'scatter', None):
            from .frame_view import scene_scatter      # as viewer3d_denngl does at scene build
            scene.scatter = scene_scatter(scene)
        self.view._gpu_scene = GpuScene(self.ctx, scene, textures=False)
        return self.view._gpu_scene

    def load_demo(self):
        from . import demo_scene
        d = demo_scene.build()
        meshes, mats = [], {}
        for group in ('opaque', 'glass'):
            for key, (spec, v, i) in d[group].items():
                k = len(meshes)
                meshes.append(NS(uid=k, part=key, material=key, verts=v, index=i, bmin=tuple(v[:, :3].min(0)),
                                 bmax=tuple(v[:, :3].max(0)), pick_only=False))
                extra = {'transmission': 0.9, 'blend': True} if group == 'glass' else {}
                mats[key] = NS(**{'transmission': 0.0, 'blend': False, 'opacity': 1.0, 'albedo': None, **spec, **extra})
        scene = NS(meshes=meshes, materials=mats, center=d['center'], radius=d['radius'], scatter=[d['grass']],
                   ground=None)
        self.load_scene(scene)
        self.probe_box = d['probe_box']
        self.center = d['center']
        return d

    # -- frames ----------------------------------------------------------------
    def make_frame(self, eye=None, target=None, fov=40.0, hour=15.5, sky='', t=0.0, cam=None,
                   stage='furnished'):
        """render_api.Frame exactly like DennGLWidget._draw builds it.  eye/target are plan
        (x, y, z) inches; with `cam` (a view._cam dict) the camera is camera_matrices(cam, w, h).
        ``stage`` is the viewer3d build stage (default furnished / finished)."""
        import render_api
        from scene3d import sun_params
        v = _phase1()
        if cam is not None:
            view, proj, cp = v.camera_matrices(cam, self.w, self.h)
            eye_q, ortho = cp['eye'], bool(cp['ortho'])
        else:
            from quick_frame import to_quick as q
            eye_q, ortho = q(eye), False
            view = v.look_at(eye_q, q(target), (0.0, 1.0, 0.0))
            proj = v.perspective(fov, self.w / float(self.h), 6.0, 2.0e4)
        vp = proj @ view
        look = sun_params(hour, sky or None)
        sun_col = np.asarray(v.hex_rgb('#fff4e0'), float) * float(look.get('sunBright', 1.65))
        if look.get('night'):
            sun_col = sun_col * 0.35
        sd = tuple(float(x) for x in look['sunDir'])
        sc = self.scene
        stage = str(stage or 'furnished')
        self.view._stage = stage
        targets = {'screen': self.screen, 'size': (self.w, self.h), 'build_stage': stage}
        if self.probe is not None:
            targets['probe'] = self.probe.as_target()
        return render_api.Frame(
            width=self.w, height=self.h, dpr=1.0, view=v.gl_mat(view), proj=v.gl_mat(proj),
            view_proj=v.gl_mat(vp), eye=tuple(float(x) for x in eye_q), ortho=ortho, sun_dir=sd,
            sun_color=tuple(sun_col), hour=float(hour), sky=str(sky or ''), tier=self.tier.name,
            time_s=float(t), stage=str(stage or 'furnished'), visible=list(range(len(sc.meshes))) if sc else [],
            scatter=list(getattr(sc, 'scatter', []) or []) if sc else [], targets=targets, scene=sc,
            edges=getattr(self.view, '_edges', None))

    def capture_probe(self, frame):
        """Box-projected probe around the demo house (opaque + sky, no SSR/SSAO)."""
        if self.probe is None:
            self.probe = ReflectionProbe(self.ctx, *self.probe_box, pos=(0.0, 60.0, 40 * 12.0), size=128)
        opaque = next(p for p in self.passes if p.name == 'opaque')
        skyp = next(p for p in self.passes if p.name == 'sky_ibl')
        skyp.run(frame)
        fv = frame.targets['_cp_view']

        def draw(view, proj, fbo, s):
            sub = FrameView(s, s, view, proj, np.asarray(self.probe.pos, 'f4'), 2.0, 1e5, fv.sun_dir,
                            fv.sun_color, tiers.TIERS['low'], opaque=fv.opaque, sky=fv.sky,
                            targets={k: fv.targets[k] for k in ('ibl', 'sky_pass') if k in fv.targets})
            self.ctx.enable(moderngl.DEPTH_TEST)
            self.ctx.depth_func = '<'
            opaque.draw_items(sub, fv.opaque, 'pbr')
            p = opaque.prog('sky', sub)
            fv.targets['sky_pass'].sky_uniforms(p, sub)
            set_uniform(p, 'u_inv_view_proj', np.linalg.inv(proj.astype('f8') @ view.astype('f8')).astype('f4'))
            set_uniform(p, 'u_cam_pos', tuple(float(x) for x in self.probe.pos))
            self.ctx.depth_func = '<='
            opaque.res.fullscreen(p)
            self.ctx.disable(moderngl.DEPTH_TEST)
        self.probe.capture(draw)
        return self.probe

    def render(self, frame, timing=False):
        """Same loop as DennGLWidget._gl_paint (one run(frame) per pass)."""
        ctx = self.ctx
        self.pass_ms = {}
        for p in self.passes:
            if timing:
                ctx.finish()
                t0 = time.perf_counter()
            p.run(frame)
            if timing:
                ctx.finish()
                self.pass_ms[p.name] = self.pass_ms.get(p.name, 0.0) + (time.perf_counter() - t0) * 1000
        return self.screen

    def read_rgb(self, frame=None):
        data = self.screen.read(components=3)
        img = np.frombuffer(data, np.uint8).reshape(self.h, self.w, 3)
        return img[::-1].copy()

    def stats(self):
        sk = next((p for p in self.passes if p.name == 'sky_ibl'), None)
        return {'ibl_bakes': getattr(sk, 'bakes', 0), 'ibl_cache_hits': getattr(sk, 'cache_hits', 0),
                'ibl_cache_writes': getattr(sk, 'cache_writes', 0)}

    def release(self):
        for p in self.passes:
            p.release()
        if self.view._gpu_scene is not None:
            self.view._gpu_scene.release()
            self.view._gpu_scene = None
        if self.probe is not None:
            self.probe.release()
        if self.screen is not None:
            self.screen.release()
            self._screen_rb.release()


LocalRenderer = HeadlessRenderer     # older name (golden.py / check_rend_look.py)
