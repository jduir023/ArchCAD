"""Architectural edge lines (CP).  Plan section 4 row 7 (edges, <= 0.8 ms).

Screen-space: view-normal creases + linear-depth steps from the prepass (DepthNormalPrepass),
drawn over the tonemapped LDR image before FXAA (edges.frag).  Grass and cards are not in the
prepass, so lawns never outline.  On/off follows the widget's edges toggle (viewer3d
set_edges -> view._edges, read through GpuHandle.view until Frame carries it), or
Frame.targets['edges'] (True/False/float strength) when the caller sets it.
"""
from __future__ import annotations

from .base import Pass, set_all, bind_tex

STRENGTH_ON = 0.85
PROFILE_WIDTH = 1.5        # px: Profile edges / Hidden lines read at a glance
LINES_STRENGTH = 1.0
EDGE_COLOR = (0.08, 0.08, 0.09)


def edge_strength(value):
    if value is None or value is False:
        return 0.0
    if value is True:
        return STRENGTH_ON
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


class EdgesPass(Pass):
    name = 'edges'
    budget_ms = 0.8

    def __init__(self):
        super().__init__()
        self.out = self.fbo = None

    def resize(self, w, h):
        super().resize(w, h)
        self._release()
        self.out = self.ctx.texture((w, h), 4)
        self.out.repeat_x = self.out.repeat_y = False
        self.fbo = self.ctx.framebuffer([self.out])

    def _run(self, frame):
        display = getattr(frame, 'display', None) or frame.targets.get('display') or 'shaded'
        lines = display == 'lines'              # Hidden lines: white faces + visible edges, always on
        s = LINES_STRENGTH if lines else edge_strength(frame.edges)
        T = frame.targets
        if s <= 0.0 or 'ldr' not in T or 'depth' not in T:
            return
        p = self.prog('edges', frame)
        self.fbo.use()
        bind_tex(p, 'u_ldr', T['ldr'], 0)
        bind_tex(p, 'u_depth', T['depth'], 1)
        bind_tex(p, 'u_normal', T['vnormal'], 2)
        set_all(p, {'u_near_far': (float(frame.near), float(frame.far)), 'u_ortho': 1.0 if frame.ortho else 0.0,
                    'u_strength': s, 'u_width': max(float(frame.tier.edges_width), PROFILE_WIDTH),
                    'u_edge_color': EDGE_COLOR, 'u_flat': 1.0 if lines else 0.0})
        self.res.fullscreen(p)
        T['ldr'] = self.out
        T['output'] = self.fbo
        T['output_tex'] = self.out

    def _release(self):
        for o in (self.fbo, self.out):
            if o is not None:
                o.release()
        self.fbo = self.out = None
