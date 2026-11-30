"""Local stand-in for DennGLWidget.paintGL (CP; dev/check/golden use only).

CQ's viewer3d_denngl.DennGLWidget owns the context, the camera
(scene3d.camera_params), scene upload (denngl_scene) and the paint loop.  This
class does the same minimum on a standalone/offscreen moderngl context so the
passes can be compiled, run, timed and golden-imaged before the contract lands.
It never opens a window, reads settings or touches the network.
"""
from __future__ import annotations

import math
import time

from ._mgl import moderngl
import numpy as np

from . import create_passes, tiers
from ._local_api import LocalGPU, LocalFrame, DrawItem, look_at, perspective
from .base import taa_jitter
from .sky_ibl import sun_from_hour
from .ssr_probes import ReflectionProbe


class LocalRenderer:
    def __init__(self, ctx, width, height, tier='high'):
        self.ctx = ctx
        self.gpu = LocalGPU(ctx)
        self.passes = create_passes()
        for p in self.passes:
            p.setup(self.gpu)
        self.tier = tiers.tier(tier)
        self.resize(width, height)
        self.probe = None
        self.mesh_buffers = {}
        self.scene = None
        self.frame_index = 0
        self.prev_vp = None
        self.pass_ms = {}
        self.scene_radius = 600.0
        self._t0 = None

    def set_tier(self, name):
        self.tier = tiers.tier(name)

    def resize(self, w, h):
        self.w, self.h = int(w), int(h)
        for p in self.passes:
            p.resize(self.w, self.h)

    def load_demo(self):
        """Demo fixture as a Scene-shaped object (meshes/materials/scatter) + GPU buffers keyed by
        mesh index, the way denngl_scene is expected to publish them (Frame.targets['mesh_buffers'])."""
        from types import SimpleNamespace as NS
        from . import demo_scene
        d = demo_scene.build()
        ctx = self.ctx
        meshes, mats, self.mesh_buffers = [], {}, {}
        for group in ('opaque', 'glass'):
            for key, (spec, v, i) in d[group].items():
                k = len(meshes)
                meshes.append(NS(uid=k, part=key, material=key, verts=v, index=i, bmin=tuple(v[:, :3].min(0)),
                                 bmax=tuple(v[:, :3].max(0)), pick_only=False))
                mats[key] = NS(**{'transmission': 0.9 if group == 'glass' else 0.0, **spec})
                self.mesh_buffers[k] = (ctx.buffer(v.tobytes()), ctx.buffer(i.tobytes()))
        self.scene = NS(meshes=meshes, materials=mats, center=d['center'], radius=d['radius'], scatter=[d['grass']])
        self.scene_radius = d['radius']
        self.probe_box = d['probe_box']
        self.center = d['center']
        return d


    def make_frame(self, eye, target, fov=40.0, hour=15.5, sky='', t=0.0, dt=1 / 60, cam=None):
        """A real render_api.Frame (Quick Y-up frame, GL-layout matrices), like the widget builds.
        eye/target are plan (x, y, z) inches; with `cam` (a view._cam dict) the camera comes from
        scene3d.camera_params instead (the 253-pick projection)."""
        import render_api
        if cam is not None:
            from scene3d import camera_params
            cp = camera_params(cam, self.w, self.h)
            e, tg, fov, near, far = cp['eye'], cp['target'], cp['fov'], cp['near'], cp['far']
        else:
            q = lambda p: (float(p[0]), float(p[2]), -float(p[1]))
            e, tg, near, far = q(eye), q(target), 6.0, 2.0e4
        view = look_at(e, tg)
        proj = perspective(fov, self.w / self.h, near, far)
        sun_dir, _ = sun_from_hour(hour)
        targets = {'mesh_buffers': self.mesh_buffers, 'scene_radius': self.scene_radius * 2.0}
        if self.probe is not None:
            targets['probe'] = self.probe.as_target()
        return render_api.Frame(
            width=self.w, height=self.h, dpr=1.0, view=view.T.copy(), proj=proj.T.copy(),
            view_proj=(proj @ view).T.copy(), eye=tuple(e), ortho=False,
            sun_dir=tuple(float(x) for x in sun_dir), sun_color=(1.0, 1.0, 1.0), hour=hour, sky=sky,
            tier=self.tier.name, time_s=t, visible=list(range(len(self.scene.meshes))),
            scatter=list(self.scene.scatter), targets=targets, scene=self.scene)

    def capture_probe(self, frame):
        """Box-projected probe around the demo house (opaque + sky, no SSR/SSAO)."""
        if self.probe is None:
            self.probe = ReflectionProbe(self.ctx, *self.probe_box, pos=(0.0, 60.0, 40 * 12.0), size=128)
        opaque = next(p for p in self.passes if p.name == 'opaque')
        skyp = next(p for p in self.passes if p.name == 'sky_ibl')
        skyp.run(frame)
        fv = frame.targets['_cp_view']
        frame = fv

        def draw(view, proj, fbo, s):
            sub = LocalFrame(s, s, view, proj, np.asarray(self.probe.pos, 'f4'), 2.0, 1e5, frame.sun_dir,
                             frame.sun_color, tiers.TIERS['low'], opaque=fv.opaque, sky=frame.sky,
                             targets={k: frame.targets[k] for k in ('ibl', 'sky_pass') if k in frame.targets})
            self.ctx.enable(moderngl.DEPTH_TEST)
            self.ctx.depth_func = '<'
            opaque.draw_items(sub, fv.opaque, 'pbr')
            p = opaque.prog('sky', sub)
            frame.targets['sky_pass'].sky_uniforms(p, sub)
            from ._local_api import set_uniform
            set_uniform(p, 'u_inv_view_proj', np.linalg.inv(proj.astype('f8') @ view.astype('f8')).astype('f4'))
            set_uniform(p, 'u_cam_pos', tuple(float(x) for x in self.probe.pos))
            self.ctx.depth_func = '<='
            self.gpu.fullscreen(p)
            self.ctx.disable(moderngl.DEPTH_TEST)
        self.probe.capture(draw)
        return self.probe

    def render(self, frame, timing=False):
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
        return frame.targets['output']

    def read_rgb(self, frame):
        fbo = frame.targets['output']
        data = fbo.read(components=3)
        img = np.frombuffer(data, np.uint8).reshape(self.h, self.w, 3)
        return img[::-1].copy()

    def release(self):
        for p in self.passes:
            p.release()
        for vbo, ibo in self.mesh_buffers.values():
            vbo.release()
            ibo.release()
        st = getattr(self.gpu, '_cp_state', None)
        if st is not None and st.grass is not None:
            st.grass.release()
        if self.probe is not None:
            self.probe.release()
        self.gpu.release()
