"""Present (CP): copy the final LDR image to the widget framebuffer.

Phase 1 (7d33917) hands the passes Frame.targets['screen'] (the QOpenGLWidget's FBO, or the
render_image FBO) at Frame.width x Frame.height device px.  The passes render their own HDR
chain, so this overwrites CQ's forward image with the full DennGL look.  Without a 'screen'
target (headless checks, goldens) it does nothing and the result stays in targets['output'].
"""
from __future__ import annotations

from ._mgl import moderngl

from .base import Pass, bind_tex


class PresentPass(Pass):
    name = 'present'
    budget_ms = 0.2

    def _run(self, frame):
        T = frame.targets
        dst = T.get('screen')
        src = T.get('output_tex')
        if dst is None or src is None:
            return
        ctx = self.ctx
        dst.use()
        w, h = T.get('size') or (frame.width, frame.height)
        ctx.viewport = (0, 0, int(w), int(h))
        ctx.disable(moderngl.DEPTH_TEST | moderngl.BLEND | moderngl.CULL_FACE)
        p = self.prog('present', frame)
        bind_tex(p, 'u_src', src, 0)
        self.res.fullscreen(p)
        T['presented'] = True
