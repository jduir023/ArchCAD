"""Anti-aliasing (CP).  Plan section 4 row 8.

TAAPass (High/Ultra): Halton(2,3) projection jitter (applied by the frame owner via
base.taa_jitter), HDR resolve with velocity reprojection + YCoCg variance clamp.
MSAA (Ultra, 4x) lives in OpaquePBRPass/ResolvePass.  FXAAPass (Low/Medium): FXAA 3.11
style on the tonemapped LDR target (luma in alpha).
Jitter: Frame.jitter if the widget sets it, else adapt() applies base.taa_jitter; prev_view_proj
from Frame (Phase 2 field) or adapt's AdaptState.  Static accumulation: while the camera,
sun, sky, scene and tier hold still, non-moving pixels average frames (1/(n+1), floor 1/32)
without the clamp, so the image converges instead of shimmering; Save Image stills use the
same rule (running mean over their replayed frames).
"""
from __future__ import annotations

import numpy as np

from ._mgl import moderngl

from .base import Pass, set_all, bind_tex


STATIC_PX = 0.1          # px of motion below which a pixel counts as still
STATIC_FLOOR = 1.0 / 32  # running mean over the last ~32 frames at most (4 jitter cycles)
STATIC_SETTLE = 48       # frames of progressive refinement the widget asks for after a stop


def _veg_generation():
    try:
        from .veg_lib.toggles import generation
        return generation()
    except Exception:
        return None


class TAAPass(Pass):
    name = 'taa'
    budget_ms = 0.5

    def __init__(self):
        super().__init__()
        self.hist = [None, None]
        self.fbos = [None, None]
        self.i = 0
        self.valid = False
        self.static_n = 0          # frames the camera / lighting have held still
        self._static_key = None
        self.converging = False    # widget: request another frame (progressive refinement)

    def resize(self, w, h):
        super().resize(w, h)
        for o in self.fbos + self.hist:
            if o is not None:
                o.release()
        for k in range(2):
            self.hist[k] = self.ctx.texture((w, h), 4, dtype='f2')
            self.hist[k].repeat_x = self.hist[k].repeat_y = False
            self.fbos[k] = self.ctx.framebuffer([self.hist[k]])
        self.valid = False

    def reset(self):
        self.valid = False

    def _run(self, frame):
        if not frame.tier.taa:
            self.valid = False
            self.converging = False
            return
        T = frame.targets
        still = bool(T.get('still'))
        si = int(T.get('still_index', 0) or 0) if still else 0
        # Duplex walk bug 6: a Foliage / Yard props switch removes geometry the camera
        # never moved off; the still-camera history kept the trees on screen. Start over.
        gen = _veg_generation()
        if gen != getattr(self, '_veg_gen', None):
            self._veg_gen = gen
            self.valid = False
        if still and si == 0:              # render_image: no history from the screen
            self.valid = False
        dst, src = self.i, 1 - self.i
        p = self.prog('taa', frame)
        self.fbos[dst].use()
        bind_tex(p, 'u_current', T['hdr'], 0)
        bind_tex(p, 'u_history', self.hist[src], 1)
        bind_tex(p, 'u_velocity', T['velocity'], 2)
        if still:
            n = si
        else:
            key = (tuple(np.round(np.asarray(frame.view_proj, 'f8').ravel(), 5)),
                   tuple(round(float(x), 4) for x in frame.sun_dir), getattr(frame, 'scene_gen', None),
                   repr(sorted((frame.sky or {}).items())), frame.tier.name)
            self.static_n = self.static_n + 1 if (key == self._static_key and self.valid) else 0
            self._static_key = key
            n = self.static_n
            self.converging = n < STATIC_SETTLE
        set_all(p, {'u_blend': 0.1, 'u_reset': 0 if self.valid else 1,
                    'u_static_px': STATIC_PX if (still or n > 0) else 0.0,
                    'u_static_blend': max(1.0 / (n + 1), STATIC_FLOOR)})
        self.res.fullscreen(p)
        T['hdr'] = self.hist[dst]
        self.i = src
        self.valid = True

    def _release(self):
        for o in self.fbos + self.hist:
            if o is not None:
                o.release()


class FXAAPass(Pass):
    name = 'fxaa'
    budget_ms = 0.3

    def __init__(self):
        super().__init__()
        self.out = self.fbo = None

    def resize(self, w, h):
        super().resize(w, h)
        for o in (self.fbo, self.out):
            if o is not None:
                o.release()
        self.out = self.ctx.texture((w, h), 4)
        self.out.repeat_x = self.out.repeat_y = False
        self.fbo = self.ctx.framebuffer([self.out])

    def _run(self, frame):
        if not frame.tier.fxaa:
            return
        T = frame.targets
        p = self.prog('fxaa', frame)
        self.fbo.use()
        bind_tex(p, 'u_ldr', T['ldr'], 0)
        set_all(p, {'u_rcp_frame': (1.0 / self.size[0], 1.0 / self.size[1])})
        self.res.fullscreen(p)
        T['output'] = self.fbo
        T['output_tex'] = self.out
