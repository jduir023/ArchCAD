"""DennGL GPU layer (CQ-14 Phase 1): GL context probe, caps and quality tiers.

Nothing here touches QSettings, the registry or any cache directory. The
probe reads glGetString / glGetIntegerv on a context that is already current
(the QOpenGLWidget's) or on a throw-away moderngl standalone context.

Tiers (render_api.QUALITY_TIERS): 'ultra', 'high', 'medium', 'low', 'auto'.
``DENNCAD_TIER`` forces one ('auto' or unset = detect from the GL renderer).
"""
from __future__ import annotations

import os
import re

QUALITY_TIERS = ('ultra', 'high', 'medium', 'low')

# Per-tier knobs.  The source of truth is CP's denngl_passes/tiers.py (CQ 2:58 PM:
# "tiers.py wins"); this module only detects the tier.  ``shadows`` stays the
# forward pass's own shadows (none); the passes' cascades are ``pass_shadows``.
# _PHASE1_SETTINGS is used only if denngl_passes cannot be imported.
_PHASE1_SETTINGS = {
    'ultra':  {'msaa': 8, 'shadows': False, 'shadow_size': 4096, 'ssao': True,
               'grass_density': 1.0, 'aniso': 16, 'render_scale': 1.0},
    'high':   {'msaa': 4, 'shadows': False, 'shadow_size': 2048, 'ssao': True,
               'grass_density': 0.7, 'aniso': 8, 'render_scale': 1.0},
    'medium': {'msaa': 2, 'shadows': False, 'shadow_size': 1024, 'ssao': False,
               'grass_density': 0.4, 'aniso': 4, 'render_scale': 1.0},
    'low':    {'msaa': 0, 'shadows': False, 'shadow_size': 0, 'ssao': False,
               'grass_density': 0.0, 'aniso': 1, 'render_scale': 0.75},
}


def _tier_settings():
    try:
        from denngl_passes.tiers import gpu_settings_table
        return gpu_settings_table()
    except Exception:          # pragma: no cover - passes package missing
        return {k: dict(v) for k, v in _PHASE1_SETTINGS.items()}


TIER_SETTINGS = _tier_settings()

MIN_GL = (3, 3)

_SOFTWARE = re.compile(r'llvmpipe|softpipe|swiftshader|gdi generic|microsoft basic render'
                       r'|software rasterizer|mesa offscreen', re.I)
_INTEGRATED = re.compile(r'intel\(r\) (hd|uhd)|intel hd|intel uhd|iris(?! xe max)|'
                         r'radeon\(tm\) graphics|radeon graphics|vega \d+ graphics|'
                         r'adreno|mali|apple m\d', re.I)
_DISCRETE = re.compile(r'geforce|rtx|gtx|quadro|nvidia|radeon rx|radeon pro|'
                       r'arc\(tm\) a|arc a\d|iris xe max', re.I)

GL_VENDOR = 0x1F00
GL_RENDERER = 0x1F01
GL_VERSION = 0x1F02
GL_SHADING_LANGUAGE_VERSION = 0x8B8C
GL_EXTENSIONS = 0x1F03
GL_NUM_EXTENSIONS = 0x821D
GL_MAX_TEXTURE_SIZE = 0x0D33
GL_MAX_SAMPLES = 0x8D57


def forced_tier():
    """Tier from DENNCAD_TIER, or None when unset / 'auto' / unknown."""
    t = os.environ.get('DENNCAD_TIER', '').strip().lower()
    return t if t in QUALITY_TIERS else None


def parse_version(s):
    m = re.search(r'(\d+)\.(\d+)', str(s or ''))
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def detect_tier(info):
    """Quality tier for a probed GL context (dict from probe())."""
    f = forced_tier()
    if f:
        return f
    ren = f"{info.get('vendor', '')} {info.get('renderer', '')}"
    if parse_version(info.get('version')) < MIN_GL or _SOFTWARE.search(ren):
        return 'low'
    if _DISCRETE.search(ren):
        return 'high'
    if _INTEGRATED.search(ren):
        return 'medium'
    return 'medium'


def settings(tier):
    return dict(TIER_SETTINGS.get(tier, TIER_SETTINGS['medium']))


def probe(ctx):
    """Caps of a current moderngl context (no extension list; see extensions())."""
    i = ctx.info
    return {
        'vendor': i.get('GL_VENDOR', ''),
        'renderer': i.get('GL_RENDERER', ''),
        'version': i.get('GL_VERSION', ''),
        'glsl': i.get('GL_SHADING_LANGUAGE_VERSION', ''),
        'version_code': int(getattr(ctx, 'version_code', 0) or 0),
        'max_texture_size': int(i.get('GL_MAX_TEXTURE_SIZE', 0) or 0),
        'max_samples': int(i.get('GL_MAX_SAMPLES', 0) or 0),
        'max_anisotropy': float(getattr(ctx, 'max_anisotropy', 0.0) or 0.0),
    }


def extensions(ctx):
    try:
        return sorted(ctx.extensions)
    except Exception:
        return []


def full_info(ctx):
    info = probe(ctx)
    info['extensions'] = extensions(ctx)
    info['tier'] = detect_tier(info)
    return info


def moderngl_available():
    """(ok, why): moderngl + glcontext import (no context is made)."""
    try:
        import moderngl  # noqa: F401
        import glcontext  # noqa: F401
    except Exception as exc:          # pragma: no cover - depends on the env
        return False, f'moderngl missing: {type(exc).__name__}: {exc}'
    return True, ''


def standalone_info():
    """Probe a throw-away moderngl standalone context (gl_info, diagnostics)."""
    import moderngl
    ctx = moderngl.create_standalone_context(require=330)
    try:
        return full_info(ctx)
    finally:
        ctx.release()


def make_targets(ctx, w, h, samples=0):
    """Role -> FBO/texture dict for Frame.targets (CP's passes add their own)."""
    w, h = max(1, int(w)), max(1, int(h))
    color = ctx.texture((w, h), 4, dtype='f2')
    depth = ctx.depth_texture((w, h))
    fbo = ctx.framebuffer(color_attachments=[color], depth_attachment=depth)
    return {'hdr': color, 'depth': depth, 'hdr_fbo': fbo, 'size': (w, h)}


def release_targets(targets):
    for k in ('hdr_fbo', 'hdr', 'depth'):
        o = (targets or {}).get(k)
        if o is not None:
            try:
                o.release()
            except Exception:
                pass
