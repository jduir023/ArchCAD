"""Anti-aliasing (CP).  Plan section 4 row 8.

TAAPass (High/Ultra): Halton(2,3) projection jitter (applied by the frame owner via
base.taa_jitter), HDR resolve with velocity reprojection + YCoCg variance clamp.
MSAA (Ultra, 4x) lives in OpaquePBRPass/ResolvePass.  FXAAPass (Low/Medium): FXAA 3.11
style on the tonemapped LDR target (luma in alpha).
Jitter: Frame.jitter if the widget sets it, else adapt() applies base.taa_jitter; prev_view_proj
is kept in adapt's AdaptState (Frame has no such field: CQ request).
"""
from __future__ import annotations

from ._mgl import moderngl

from .base import Pass, set_all, bind_tex


class TAAPass(Pass):
    name = 'taa'
    budget_ms = 0.5

    def __init__(self):
        super().__init__()
        self.hist = [None, None]
        self.fbos = [None, None]
        self.i = 0
        self.valid = False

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
            return
        T = frame.targets
        still = bool(T.get('still'))
        si = int(T.get('still_index', 0) or 0) if still else 0
        if still and si == 0:              # render_image: no history from the screen
            self.valid = False
        dst, src = self.i, 1 - self.i
        p = self.prog('taa', frame)
        self.fbos[dst].use()
        bind_tex(p, 'u_current', T['hdr'], 0)
        bind_tex(p, 'u_history', self.hist[src], 1)
        bind_tex(p, 'u_velocity', T['velocity'], 2)
        set_all(p, {'u_blend': max(0.1, 1.0 / (si + 1)) if still else 0.1,   # still: running mean
                    'u_reset': 0 if self.valid else 1})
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
