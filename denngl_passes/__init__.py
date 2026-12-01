"""DennGL render passes (CP owns). PASS_ORDER lists pass classes in draw order.

Contract: render_api.RenderPass - each class has `name`, `budget_ms`, `setup(gpu)`,
`resize(w, h)`, `run(frame)`, `release()`.  viewer3d_denngl.DennGLWidget (7d33917)
instantiates PASS_ORDER, calls setup(GpuHandle) and run(render_api.Frame) every paint.
run() adapts the Frame once per frame (frame_view.adapt, cached on
frame.targets['_cp_view']) or takes an already adapted FrameView.  PresentPass writes
the result to Frame.targets['screen'].  Importing this package does not import
moderngl (lazy, see _mgl.py).
"""
from __future__ import annotations

from .sky_ibl import SkyIBLPass, SkyBackgroundPass
from .shadow_csm import ShadowCSMPass
from .pbr import DepthNormalPrepass, OpaquePBRPass, ResolvePass
from .ssao import SSAOPass
from .grass import GrassPass
from .ssr_probes import SSRPass
from .contact import ContactShadowPass
from .practical import PracticalLightPass
from .glass import GlassPass
from .taa_fxaa import TAAPass, FXAAPass
from .tonemap import TonemapPass
from .edges import EdgesPass
from .present import PresentPass

PASS_ORDER: list = [
    SkyIBLPass,          # env bake when sky/hour changes; publishes IBL textures
    ShadowCSMPass,       # 2-4 cascades in one depth atlas, meshes + grass casters
    DepthNormalPrepass,  # depth + view normals for SSAO
    SSAOPass,            # SSAO or GTAO (Tier.ao_mode), half res + bilateral blur; SSGI bounce (High/Ultra)
    OpaquePBRPass,       # GGX + CSM + IBL + SSAO, MRT (hdr, normal/rough, velocity, spec weight)
    GrassPass,           # instanced blades, wind, LOD + far grass-card ring
    PracticalLightPass,  # porch / wall lamp glow at dusk / night (task 9.3)
    SkyBackgroundPass,   # sky where depth == 1
    ResolvePass,         # MSAA resolve of the MRT set (Ultra); no-op otherwise
    ContactShadowPass,   # screen-space contact shadows toward the sun (Medium+, task 9.1)
    SSRPass,             # SSR + env replacement of specular (High/Ultra)
    GlassPass,           # thin glass transmission + fresnel, back to front
    TAAPass,             # HDR temporal resolve (High/Ultra)
    TonemapPass,         # auto exposure, ACES, sRGB (legacy bloom behind Tier.bloom, off)
    EdgesPass,           # architectural edge lines (widget edges toggle)
    FXAAPass,            # LDR FXAA (Low/Medium)
    PresentPass,         # final LDR -> Frame.targets['screen']
]

# Plug-in slots (plugins.py): denngl_passes/veg_*.py and atmos_*.py with PASSES = [...].
# 'pre_opaque' runs right before OpaquePBRPass (publish veg_mask etc. for the same frame);
# 'veg' runs right after GrassPass (scene MRT bound, before Sky/Resolve/SSR/Glass/TAA);
# 'post_hdr' runs right before TonemapPass (linear HDR, before exposure/bloom/ACES).
CORE_PASS_ORDER: list = list(PASS_ORDER)
PLUGIN_ANCHORS = {'pre_opaque': (OpaquePBRPass, 'before'), 'veg': (GrassPass, 'after'),
                  'post_hdr': (TonemapPass, 'before')}
from . import plugins as _plugins  # noqa: E402
PLUGIN_PASSES = _plugins.discover()
PLUGIN_STATUS = _plugins.PLUGIN_STATUS
PASS_ORDER = _plugins.build_order(CORE_PASS_ORDER, PLUGIN_ANCHORS, PLUGIN_PASSES)

# Every (vertex, fragment) program the passes build; compile-checked per tier by
# cp_ps6_checks/check_rend_look.py.
PROGRAMS = {
    'pbr': ('pbr.vert', 'pbr.frag'),
    'depth_normal': ('pbr.vert', 'depth_normal.frag'),
    'shadow_depth': ('shadow_depth.vert', 'shadow_depth.frag'),
    'grass': ('grass.vert', 'grass.frag'),
    'grass_shadow': ('grass.vert', 'grass_shadow.frag'),
    'glass': ('pbr.vert', 'glass.frag'),
    'ssao': ('fullscreen.vert', 'ssao.frag'),
    'ssao_blur': ('fullscreen.vert', 'ssao_blur.frag'),
    'gtao': ('fullscreen.vert', 'gtao.frag'),
    'ssgi': ('fullscreen.vert', 'ssgi.frag'),
    'ssgi_blur': ('fullscreen.vert', 'ssgi_blur.frag'),
    'grass_card': ('grass_card.vert', 'grass_card.frag'),
    'edges': ('fullscreen.vert', 'edges.frag'),
    'present': ('fullscreen.vert', 'present.frag'),
    'sky': ('sky.vert', 'sky.frag'),
    'ibl_env': ('fullscreen.vert', 'ibl_env.frag'),
    'ibl_irradiance': ('fullscreen.vert', 'ibl_irradiance.frag'),
    'ibl_prefilter': ('fullscreen.vert', 'ibl_prefilter.frag'),
    'brdf_lut': ('fullscreen.vert', 'brdf_lut.frag'),
    'lum_log': ('fullscreen.vert', 'lum_log.frag'),
    'exposure_adapt': ('fullscreen.vert', 'exposure_adapt.frag'),
    'bloom_down': ('fullscreen.vert', 'bloom_down.frag'),
    'bloom_up': ('fullscreen.vert', 'bloom_up.frag'),
    'tonemap': ('fullscreen.vert', 'tonemap.frag'),
    'contact': ('fullscreen.vert', 'contact.frag'),
    'plight': ('plight.vert', 'plight.frag'),
    'fxaa': ('fullscreen.vert', 'fxaa.frag'),
    'taa': ('fullscreen.vert', 'taa.frag'),
    'ssr': ('fullscreen.vert', 'ssr.frag'),
    'ssr_composite': ('fullscreen.vert', 'ssr_composite.frag'),
}


STILL_TAA_FRAMES = 24


def still_frames(tier_name) -> int:
    """How many frames render_image runs for one still (Save Image).  TAA tiers replay the
    screen's last STILL_TAA_FRAMES frames (same times, jitter sequence and history blend, see
    frame_view.adapt), so the still is what the screen shows; other tiers need one frame."""
    from . import tiers
    return STILL_TAA_FRAMES if tiers.tier(tier_name or 'high').taa else 1


def create_passes():
    return [cls() for cls in PASS_ORDER]


def compile_all(ctx, tier_names=None):
    """Compile every program for every tier's #define set. Returns a list of result dicts."""
    import time
    from . import tiers
    from .frame_view import shader_source
    res = []
    for tn in tier_names or tiers.TIER_NAMES:
        d = tiers.shader_defines(tiers.TIERS[tn])
        for name, (vs, fs) in PROGRAMS.items():
            t0 = time.perf_counter()
            try:
                p = ctx.program(vertex_shader=shader_source(vs, d), fragment_shader=shader_source(fs, d))
                n = len(list(p))
                p.release()
                res.append({'tier': tn, 'program': name, 'ok': True, 'members': n,
                            'ms': round((time.perf_counter() - t0) * 1000, 1)})
            except Exception as e:  # report and continue
                res.append({'tier': tn, 'program': name, 'ok': False, 'error': str(e)[:2000]})
    return res
