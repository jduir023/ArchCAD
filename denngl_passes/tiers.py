"""Quality tier tables for DennGL (CP owns).  Plan section 4.

`set_quality('ultra'|'high'|'medium'|'low'|'auto')`, setting `view/denngl_tier`
(the setting itself is CQ's widget/mainwindow; this module is pure data + the
auto-tier controller).  Units: shadow/grass distances in inches (model space).
"""
from __future__ import annotations

from dataclasses import dataclass, asdict, replace

FT = 12.0
TIER_NAMES = ('low', 'medium', 'high', 'ultra')


@dataclass(frozen=True)
class Tier:
    name: str
    render_scale: float          # internal resolution scale
    texture_res: int             # max PBR texture edge (2K sets downsampled at load on low)
    aniso: float
    stochastic_tiling: bool
    pom_steps: int               # 0 = off (brick/stone parallax)
    shadow_cascades: int
    shadow_res: int
    shadow_pcf: int              # 3 or 5 taps per axis
    shadow_pcss: bool
    shadow_far: float            # inches covered by the cascades
    ssao: bool
    ssao_samples: int
    ssao_half_res: bool
    ibl: str                     # 'sh' (irradiance SH only) or 'cube'
    hdri: bool                   # HDRI env on top of the analytic sky
    env_size: int                # env cube edge
    prefilter_size: int
    irradiance_size: int
    prefilter_samples: int
    ssr: bool
    ssr_steps: int
    probes: bool
    msaa: int                    # 1 = off
    taa: bool
    fxaa: bool
    bloom: bool                  # CP TonemapPass bloom; False on every tier (bloom is QB's atmos_bloom)
    auto_exposure: bool
    aces: str                    # 'hill' (fitted RRT+ODT) or 'narkowicz'
    grass_blades: bool
    grass_max_instances: int     # visible budget
    grass_density_ft2: float     # blades per square foot near the camera
    grass_lod_near: float        # full density until (inches)
    grass_lod_far: float         # min density at (inches); cards/ground texture beyond
    grass_lod_min_density: float
    grass_cards: bool            # procedural grass-card ring past grass_lod_far
    grass_shadows: bool          # blades cast into the first cascade
    ao_mode: str = 'ssao'        # 'ssao' (hemisphere) or 'gtao' (horizon based); Tier.ssao gates both
    gtao_dirs: int = 2           # GTAO slices per pixel
    gtao_steps: int = 4          # GTAO steps per slice side
    grass_card_density: float = 1.1   # cards per square foot in the ring (small mown-lawn tufts)
    grass_card_far: float = 160 * FT  # cards gone by (inches)
    edges_width: float = 1.0     # edge line width in px (EdgesPass)
    ssgi: bool = False           # screen-space one-bounce GI (SSAOPass, task 6.2)
    ssgi_samples: int = 8
    # QB vegetation / lot / atmosphere knobs (qb-rend-veg PROPOSE_TO_CP.md sec. 5); QB's
    # veg_lib.common.veg_tier() prefers these attributes.  Values per tier: VEG_TIER_KEYS.
    veg_plants: bool = False
    veg_max_plants: int = 0
    veg_trees: int = 0
    veg_palms: int = 0
    veg_treeline: int = 0
    veg_lod_near_ft: float = 0.0
    veg_cull_ft: float = 0.0
    veg_shadows: bool = False
    grass_breakup: bool = True
    props_on: bool = True
    props_power_lines: bool = False
    decals_on: bool = False
    decal_max: int = 0
    atmos_height_fog: bool = True
    atmos_aerial: bool = False
    atmos_bloom: bool = False
    atmos_bloom_levels: int = 0
    atmos_shafts: bool = False
    atmos_shaft_samples: int = 0
    # CP round 4 look keys (LOOK_TIER_KEYS)
    contact_shadows: bool = False    # screen-space contact shadows (task 9.1)
    contact_steps: int = 0
    contact_len_in: float = 0.0      # march length near the camera (inches)
    film_grain: float = 0.0          # display-space grain amplitude (task 9.2; 0 = off)
    vignette: float = 0.0            # corner darkening (0 = off)


# QB's 19 tier keys, exactly as proposed (qb-rend-veg bf4ed0b veg_lib/common.py VEG_TIER_KEYS):
# Low: plants off; Medium: reduced; High: full; Ultra: High + more.
VEG_TIER_KEYS = {
    'low': dict(
        veg_plants=False, veg_max_plants=0, veg_trees=0, veg_palms=0, veg_treeline=0,
        veg_lod_near_ft=0.0, veg_cull_ft=0.0, veg_shadows=False,
        grass_breakup=True,
        props_on=True, props_power_lines=False,
        decals_on=False, decal_max=0,
        atmos_height_fog=True, atmos_aerial=False,
        atmos_bloom=False, atmos_bloom_levels=0,
        atmos_shafts=False, atmos_shaft_samples=0),
    'medium': dict(
        veg_plants=True, veg_max_plants=60, veg_trees=1, veg_palms=2, veg_treeline=0,
        veg_lod_near_ft=60.0, veg_cull_ft=250.0, veg_shadows=False,
        grass_breakup=True,
        props_on=True, props_power_lines=True,
        decals_on=True, decal_max=8,
        atmos_height_fog=True, atmos_aerial=True,
        atmos_bloom=True, atmos_bloom_levels=4,
        atmos_shafts=False, atmos_shaft_samples=0),
    'high': dict(
        veg_plants=True, veg_max_plants=140, veg_trees=1, veg_palms=4, veg_treeline=24,
        veg_lod_near_ft=90.0, veg_cull_ft=400.0, veg_shadows=True,
        grass_breakup=True,
        props_on=True, props_power_lines=True,
        decals_on=True, decal_max=24,
        atmos_height_fog=True, atmos_aerial=True,
        atmos_bloom=True, atmos_bloom_levels=5,
        atmos_shafts=True, atmos_shaft_samples=24),
    'ultra': dict(
        veg_plants=True, veg_max_plants=220, veg_trees=2, veg_palms=6, veg_treeline=40,
        veg_lod_near_ft=120.0, veg_cull_ft=500.0, veg_shadows=True,
        grass_breakup=True,
        props_on=True, props_power_lines=True,
        decals_on=True, decal_max=32,
        atmos_height_fog=True, atmos_aerial=True,
        atmos_bloom=True, atmos_bloom_levels=5,
        atmos_shafts=True, atmos_shaft_samples=32),
}


TIERS: dict[str, Tier] = {
    'low': Tier('low', 1.0, 1024, 4, False, 0, 2, 2048, 3, False, 120 * FT,
                True, 8, True, 'sh', False, 128, 64, 16, 64, False, 0, True,
                1, False, True, False, False, 'narkowicz',
                True, 40_000, 20.0, 20 * FT, 45 * FT, 0.15, False, False,
                'ssao', 2, 4, 0.35, 120 * FT, 1.0),
    'medium': Tier('medium', 1.0, 2048, 8, True, 0, 3, 2048, 5, False, 180 * FT,
                   True, 12, True, 'cube', True, 256, 128, 32, 128, False, 0, True,
                   1, False, True, False, True, 'hill',
                   True, 120_000, 30.0, 25 * FT, 60 * FT, 0.2, True, False,
                   'ssao', 2, 4, 0.45, 140 * FT, 1.0),
    'high': Tier('high', 1.0, 2048, 16, True, 16, 4, 2048, 5, True, 250 * FT,
                 True, 16, True, 'cube', True, 512, 256, 32, 256, True, 48, True,
                 1, True, False, False, True, 'hill',
                 True, 520_000, 75.0, 30 * FT, 60 * FT, 0.25, True, True,
                 'gtao', 2, 6, 0.6, 160 * FT, 1.0),
    'ultra': Tier('ultra', 1.0, 2048, 16, True, 32, 4, 4096, 5, True, 300 * FT,
                  True, 32, False, 'cube', True, 1024, 512, 32, 512, True, 96, True,
                  4, True, False, False, True, 'hill',
                  True, 700_000, 100.0, 35 * FT, 80 * FT, 0.3, True, True,
                  'gtao', 3, 8, 0.8, 200 * FT, 1.0),
}

TIERS = {n: replace(t, **VEG_TIER_KEYS[n]) for n, t in TIERS.items()}
# CP task 6.2: screen-space bounce on the tiers with GTAO + TAA (TAA integrates the rotated rays)
# task 7.3: more rays (lawn-heavy views had 1-3% hits at 8); GPU headroom on High is ~4 ms
SSGI_TIER_KEYS = {'high': dict(ssgi=True, ssgi_samples=12), 'ultra': dict(ssgi=True, ssgi_samples=16)}
TIERS = {n: replace(t, **SSGI_TIER_KEYS.get(n, {})) for n, t in TIERS.items()}
# CP round 4 (task 9.x) look keys; Low keeps every one of them off.
LOOK_TIER_KEYS = {
    'low': dict(contact_shadows=False, contact_steps=0, contact_len_in=0.0, film_grain=0.0, vignette=0.0),
    'medium': dict(contact_shadows=True, contact_steps=8, contact_len_in=10.0, film_grain=0.010, vignette=0.12),
    'high': dict(contact_shadows=True, contact_steps=12, contact_len_in=14.0, film_grain=0.014, vignette=0.15),
    'ultra': dict(contact_shadows=True, contact_steps=16, contact_len_in=18.0, film_grain=0.014, vignette=0.15),
}
TIERS = {n: replace(t, **LOOK_TIER_KEYS[n]) for n, t in TIERS.items()}

# Per-pass budgets at 1080p on Alpha-Omega (plan section 4), milliseconds.
PASS_BUDGET_MS = {
    'shadow_csm': 2.0, 'opaque': 4.0, 'grass': 2.5, 'ssao': 2.0,
    'ssr': 1.5, 'taa_tonemap': 1.0, 'edges': 0.8, 'present': 0.2,
}


def with_overrides(t: 'Tier', **kw) -> 'Tier':
    """A tier with some knobs changed (e.g. ao_mode='ssao' on High)."""
    return replace(t, **kw)

AUTO = {
    'start': 'high',
    'sample_frames': 120,
    'step_down_p50_ms': 16.7,
    'step_down_p1_ms': 22.0,     # the slowest 1% of frames
    'step_up_after_s': 10.0,
    'step_up_headroom_ms': 12.0,  # p50 must be under this to step up
}


def tier(name: str) -> Tier:
    if name == 'auto':
        name = AUTO['start']
    return TIERS[name]


def shader_defines(t: Tier) -> dict:
    """Compile-time #defines the passes pass to the shader loader for a tier."""
    return {
        'SHADOW_PCF_TAPS': t.shadow_pcf,
        'SHADOW_PCSS': 1 if t.shadow_pcss else 0,
        'MAX_CASCADES': 4,
        'SSAO_SAMPLES': t.ssao_samples,
        'SSR_STEPS': max(t.ssr_steps, 8),
        'POM_STEPS': t.pom_steps,
        'TONEMAP_NARKOWICZ': t.aces == 'narkowicz',
        'GTAO_DIRS': t.gtao_dirs,
        'GTAO_STEPS': t.gtao_steps,
        'SSGI_SAMPLES': t.ssgi_samples,
        'CONTACT_STEPS': max(int(t.contact_steps), 1),
        **_warm_horizon(),
    }


def _warm_horizon() -> dict:
    from .sky_ibl import warm_horizon_defines     # sky_ibl owns the numbers (QB's haze imports them)
    return warm_horizon_defines()


class AutoTier:
    """Steps the tier down while p50 > 16.7 ms or p1 > 22 ms over 120 frames;
    steps up after 10 s of headroom.  Feed it GPU frame times from stats()."""

    def __init__(self, start: str = AUTO['start']):
        self.name = start
        self._ms: list[float] = []
        self._good_s = 0.0
        self.log: list[tuple[str, str, float, float]] = []

    def feed(self, frame_ms: float) -> str:
        self._ms.append(float(frame_ms))
        if len(self._ms) < AUTO['sample_frames']:
            return self.name
        ms = sorted(self._ms)
        self._ms.clear()
        p50 = ms[len(ms) // 2]
        p1 = ms[min(len(ms) - 1, int(len(ms) * 0.99))]
        i = TIER_NAMES.index(self.name)
        if (p50 > AUTO['step_down_p50_ms'] or p1 > AUTO['step_down_p1_ms']) and i > 0:
            self._set(TIER_NAMES[i - 1], p50, p1)
            self._good_s = 0.0
        elif p50 < AUTO['step_up_headroom_ms'] and p1 < AUTO['step_down_p50_ms']:
            self._good_s += sum(ms) / 1000.0
            if self._good_s >= AUTO['step_up_after_s'] and i < len(TIER_NAMES) - 1:
                self._set(TIER_NAMES[i + 1], p50, p1)
                self._good_s = 0.0
        else:
            self._good_s = 0.0
        return self.name

    def _set(self, new, p50, p1):
        self.log.append((self.name, new, p50, p1))
        self.name = new


def gpu_settings(t: 'Tier') -> dict:
    """gpu.TIER_SETTINGS row for a tier (gpu.py reads this table; tiers.py is the source).

    'shadows' is the forward pass's own shadows (it has none); the passes' CSM is
    'pass_shadows' / 'shadow_cascades' / 'shadow_size'."""
    ultra = TIERS['ultra'].grass_density_ft2
    return {
        'msaa': int(t.msaa) if t.msaa > 1 else 0,
        'shadows': False,
        'pass_shadows': t.shadow_cascades > 0,
        'shadow_cascades': int(t.shadow_cascades),
        'shadow_size': int(t.shadow_res),
        'ssao': bool(t.ssao),
        'ao_mode': t.ao_mode,
        'grass_density': round(t.grass_density_ft2 / ultra, 3) if t.grass_blades else 0.0,
        'grass_blades': bool(t.grass_blades),
        'grass_cards': bool(t.grass_cards),
        'aniso': int(t.aniso),
        'render_scale': float(t.render_scale),
        'taa': bool(t.taa),
        'source': 'denngl_passes.tiers',
    }


def gpu_settings_table() -> dict:
    return {n: gpu_settings(TIERS[n]) for n in ('ultra', 'high', 'medium', 'low')}


def as_table() -> list[dict]:
    return [asdict(t) for t in TIERS.values()]
