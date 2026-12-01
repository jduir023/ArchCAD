"""Look options for the round-4 effects (CP task 9.x).

look_options(targets, gpu) -> dict merged from LOOK_DEFAULTS, the widget attribute
``gpu.view._denngl_look`` (a dict; the live harness and a future UI toggle set it) and
``Frame.targets['look']`` (per frame, highest priority).  Unknown keys are ignored and values are
coerced to the default's type, so a bad setting can never reach a shader as NaN.
"""
from __future__ import annotations

import math

EV_LIMIT = 4.0                # exposure compensation clamp (stops)

LOOK_DEFAULTS = {
    'contact': True,          # screen-space contact shadows (Tier.contact_shadows gates it too)
    'film': True,             # film grain + vignette (Tier.film_grain / Tier.vignette; off on Low)
    'ev': 0.0,                # camera exposure compensation in stops, on top of auto exposure
    'lights': 'auto',         # porch / wall lights at the plan's exterior doors: auto (dusk / night), on, off
    'window_glow': 'auto',    # warm lit interiors behind the window panes: auto (dusk / night), on, off
    'wet': 0.0,               # task 9.4: rain wetness 0..1 (wet drive / walks / slabs, roof sheen)
    'dusk_fill': True,        # r6: more sky / ambient fill at dusk (x DUSK_FILL by night_k) so walls are not silhouettes
    'puddle_refl': True,      # r6: puddles mirror the sky (sky_ibl at the reflected view, Schlick, SSR)
    'facade_fill': True,      # r7: extra sky-dome fill on walls at dusk (siding / window frames read at eye level)
    'dusk_ev_cap': True,      # r8: auto exposure may not open up past dusk_exposure_max at dusk (sky stays darker than day)
    'dusk_exposure_max': 0.0, # r8: that cap (0 = DUSK_EXPOSURE_MAX); a tuning knob, clamped to the adaptation range
    'ground_fill': True,      # r8: dusk sky fill on the lawn / ground / grass blades (dark green, not black)
    'dusk_sky_bg': True,      # r8: the dusk sky background is darker above the horizon glow (eye-level sky < day)
    'dusk_sky_gain': 0.0,     # r8: that gain (0 = DUSK_SKY_BG[0]); a tuning knob, clamped 0.05..1
    'wall_neutral': True,     # r9: daylight walls keep their own colour (sky-blue / lawn-green ambient hue taken out)
    'wall_neutral_k': 0.0,    # r9: that share (0 = WALL_NEUTRAL); a tuning knob, clamped 0..1
    'facade_fill_k': 0.0,     # r9: dusk facade fill strength (0 = FACADE_FILL); a tuning knob, clamped 0..6
    'ground_fill_k': 0.0,     # r9: dusk ground fill strength (0 = GROUND_FILL); a tuning knob, clamped 0..8
    'dusk_exposure_min': 0.0, # r9: dusk exposure floor (0 = DUSK_EXPOSURE_MIN); a tuning knob, clamped to the cap
    'horizon': True,          # r10: distant tree lines / low ridge behind the ground plane with aerial perspective (sky pass)
    'horizon_haze_k': 0.0,    # r10: its haze per mile (0 = HORIZON_HAZE by sky); a tuning knob, clamped 0..4
    'horizon_height_k': 0.0,  # r10: its height scale (0 = HORIZON_HEIGHT); a tuning knob, clamped 0..4
    'facade_away_k': 0.0,     # r10: share of the dusk facade fill on walls facing away from the sun (0 = FACADE_AWAY); clamped 0..1
    'glass_interior': True,   # r11: window panes show the room behind dimmer than outdoors (sky reflection reads on the glass)
    'glass_interior_k': 0.0,  # r11: that share of the room (0 = GLASS_INTERIOR); a tuning knob, clamped 0..1
}


def _coerce(default, v):
    try:
        if isinstance(default, bool):
            if isinstance(v, str):
                return v.strip().lower() not in ('0', 'off', 'false', 'no', '')
            return bool(v)
        if isinstance(default, float):
            f = float(v)
            return f if math.isfinite(f) else default
        if isinstance(default, str):
            return str(v).strip().lower()
    except (TypeError, ValueError):
        return default
    return v


def look_options(targets=None, gpu=None) -> dict:
    out = dict(LOOK_DEFAULTS)
    srcs = []
    v = getattr(gpu, 'view', None) if gpu is not None else None
    srcs.append(getattr(v, '_denngl_look', None))
    srcs.append((targets or {}).get('look'))
    for src in srcs:
        if not isinstance(src, dict):
            continue
        for k, val in src.items():
            if k in LOOK_DEFAULTS:
                out[k] = _coerce(LOOK_DEFAULTS[k], val)
    out['ev'] = min(max(out['ev'], -EV_LIMIT), EV_LIMIT)
    out['wet'] = min(max(out['wet'], 0.0), 1.0)
    out['dusk_exposure_max'] = min(max(out['dusk_exposure_max'], 0.0), EXPOSURE_MAX)
    out['dusk_sky_gain'] = min(max(out['dusk_sky_gain'], 0.0), 1.0)
    out['wall_neutral_k'] = min(max(out['wall_neutral_k'], 0.0), 1.0)
    out['facade_fill_k'] = min(max(out['facade_fill_k'], 0.0), 6.0)
    out['ground_fill_k'] = min(max(out['ground_fill_k'], 0.0), 8.0)
    out['dusk_exposure_min'] = min(max(out['dusk_exposure_min'], 0.0), EXPOSURE_MAX)
    out['horizon_haze_k'] = min(max(out['horizon_haze_k'], 0.0), 4.0)
    out['horizon_height_k'] = min(max(out['horizon_height_k'], 0.0), 4.0)
    out['facade_away_k'] = min(max(out['facade_away_k'], 0.0), 1.0)
    out['glass_interior_k'] = min(max(out['glass_interior_k'], 0.0), 1.0)
    return out


# ---- practical lights (task 9.3) ---------------------------------------------------------------
# Wall lights beside every exterior door of the plan (any plan: doors come from the scene's
# 'opening' items, the outside is the side without interior floor), lit at dusk / night.
MAX_PLIGHTS = 8
PL_COLOR = (1.0, 0.71, 0.42)         # ~2700 K warm white (linear)
PL_INTENSITY = 8000.0                # radiant intensity in scene units (irradiance = I / d^2, d in inches); r5: x2 so porch light pools read at dusk
PL_RANGE_IN = 300.0                  # smooth cut-off radius
PL_MOUNT_IN = (60.0, 76.0)           # fixture centre above the door sill (clamped 0.8 x door height)
PL_SIDE_IN = 10.0                    # beside the door leaf / casing
PL_OUT_IN = 4.0                      # off the wall face
PL_OVER_IN = 8.0                     # over-door fixture above the head when neither side is free
DOOR_KINDS = ('doorpaint', 'garage', 'alu')
DOOR_MIN_H_IN = 70.0
DOOR_MIN_W_IN = 24.0
WIDE_DOOR_IN = 84.0                  # garage / double doors: a light on both sides
WINDOW_GLOW = (1.0, 0.50, 0.17)      # r6: amber lit interior seen through the panes (radiance at k = 1; r5 1/.66/.36 read white)
WINDOW_GLOW_GAIN = 1.5              # r5: was 0.12 (lit rooms read from the aerial view at dusk)

# ---- dusk (CP round 5, task 1a) ------------------------------------------------------------------
# The 'dusk' sky gets a real low warm sun whatever the hour: the app's sun direction keeps its
# azimuth, the elevation is clamped into DUSK_SUN_EL_DEG (long shadows, ~6-11 x the height), the
# colour is the air-mass sun eased toward DUSK_SUN_TINT and lifted by DUSK_SUN_GAIN so the direct
# light still beats the (darker) dusk sky.  The sky darkens toward the zenith (DUSK_ZENITH, the
# HDRI and the IBL bake alike) and auto exposure keys NIGHT_EV_BIAS stops lower at night_k = 1,
# so dusk reads as dusk instead of being exposed back up to midday grey.
DUSK_SUN_EL_DEG = (8.0, 12.0)
DUSK_SUN_TINT = (1.0, 0.52, 0.22)
DUSK_SUN_GAIN = 3.2
DUSK_TINT_MIX = 0.7
DUSK_ZENITH = (0.30, 0.36, 0.62, 1.0)  # rgb multiplier at the zenith, w = strength (0 = off)
NIGHT_EV_BIAS = 1.0
WET_SUN_DIM = 0.6                     # wet: sun x (1 - this x wet), after-rain light (r6: 0.35 -> 0.6, the
                                      # bright overcast is the main light so puddles / sheen mirror it)
WET_EV_BIAS = 0.6                     # r5.6: auto exposure keyed this many stops lower x wet, so the
                                      # darker wet finishes are not exposed back up to the dry look


def _finite3(v, default):
    try:
        t = tuple(float(x) for x in v)[:3]
    except (TypeError, ValueError):
        return default
    return t if len(t) == 3 and all(math.isfinite(x) for x in t) else default


def dusk_sun(sun_dir, sky_name=''):
    """Toward-the-sun unit vector for the frame: unchanged unless the sky is 'dusk', where the
    elevation is clamped into DUSK_SUN_EL_DEG (azimuth kept; a zenith / bad sun -> west-south-west)."""
    d = _finite3(sun_dir, (0.0, 1.0, 0.0))
    if str(sky_name or '').lower() != 'dusk':
        return d
    h = math.hypot(d[0], d[2])
    if h < 1e-6:
        ax, az = -0.9326 / 0.99999578, 0.3609 / 0.99999578    # unit, west-south-west
    else:
        ax, az = d[0] / h, d[2] / h
    n = math.sqrt(d[0] * d[0] + d[1] * d[1] + d[2] * d[2]) or 1.0
    el = math.degrees(math.asin(max(-1.0, min(1.0, d[1] / n))))
    lo, hi = DUSK_SUN_EL_DEG
    e = math.radians(min(max(el, lo), hi))
    return (math.cos(e) * ax, math.sin(e), math.cos(e) * az)


def dusk_sun_color(col, sky_name=''):
    """Frame sun colour: at dusk eased toward DUSK_SUN_TINT (same luminance) and x DUSK_SUN_GAIN."""
    c = _finite3(col, (0.0, 0.0, 0.0))
    if str(sky_name or '').lower() != 'dusk':
        return c
    lum = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    tl = 0.2126 * DUSK_SUN_TINT[0] + 0.7152 * DUSK_SUN_TINT[1] + 0.0722 * DUSK_SUN_TINT[2]
    t = tuple(max(lum, 0.0) * x / tl for x in DUSK_SUN_TINT)
    return tuple(max(0.0, (a + (b - a) * DUSK_TINT_MIX) * DUSK_SUN_GAIN) for a, b in zip(c, t))


def ev_bias(night_k) -> float:
    """Stops added to the exposure compensation: 0 in daylight, -NIGHT_EV_BIAS at night_k = 1."""
    try:
        k = float(night_k)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(k):
        return 0.0
    return -NIGHT_EV_BIAS * min(max(k, 0.0), 1.0)


def wet_ev_bias(wet) -> float:
    """r5.6: stops added to the exposure compensation for rain: 0 dry .. -WET_EV_BIAS at wet 1."""
    try:
        w = float(wet)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(w):
        return 0.0
    return -WET_EV_BIAS * min(max(w, 0.0), 1.0)


# ---- wet (CP round 6) -------------------------------------------------------------------------
# After rain the sky is a grey overcast, not the clear blue of the preset's HDRI: the sky (background
# and IBL bake alike) is eased toward a brighter neutral grey by WET_SKY_STRENGTH x wet
# (sky_ibl.sky_grey -> u_sky_grey), and the sun disk fades with it.
WET_SKY_GREY = (1.30, 1.37, 1.48)      # r6: cool overcast grey; its luminance (~1.37) = how much brighter the
                                      # overcast is than the clear sky (wet ground reads dark against it)
WET_SKY_STRENGTH = 0.88


PUDDLE_F0 = 0.02                       # r6: water
PUDDLE_REFL_MIN = 0.2                  # r6: reflectance floor (ripples / film): sky reads from above too
PUDDLE_GAIN = 1.0


def puddle_uniforms(look=None):
    """r6: pbr.frag u_puddle = (F0, reflectance floor, gain, on); off with look option puddle_refl=off."""
    on = bool((look or {}).get('puddle_refl', True))
    return {'u_puddle': (PUDDLE_F0, PUDDLE_REFL_MIN, PUDDLE_GAIN, 1.0 if on else 0.0)}


DUSK_FILL = 2.2                        # r6: IBL (ambient + reflections) x this at night_k = 1; the sky


def dusk_fill(night_k, look=None) -> float:
    """r6: ambient fill multiplier for the frame's IBL: 1 in daylight .. DUSK_FILL at dusk / night
    (night_k = 1), so walls facing away from the low sun keep readable form.  The sky background
    is untouched (sky pass uses hdri_intensity), so the low-sun look stays.  Bad input -> 1."""
    if not bool((look or {}).get('dusk_fill', True)):
        return 1.0
    try:
        k = float(night_k)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(k):
        return 1.0
    return 1.0 + (DUSK_FILL - 1.0) * min(max(k, 0.0), 1.0)


# r7: facade-only dusk fill.  The r6 IBL fill (DUSK_FILL) lifts the whole frame, so auto exposure takes
# most of it back on the walls; this one adds sky-dome irradiance only on vertical faces (pbr.frag
# u_facade_fill x the mean of the wall's and the zenith irradiance), so the facades gain on the lawn,
# roof and sky and the low warm sun / dark-sky look stays.
FACADE_FILL = 3.0                      # r8: 2.0 -> 2.6 (the exposure cap holds it; facade ~150-165); r9: 3.0 (t13e house dusk 2.8: 148.3, 3.0: 150.8 sat .274)


def _knob(look, name, hi):
    """r9: a look tuning knob (0 / missing / bad = use the default constant) -> value in (0, hi] or None."""
    try:
        v = float((look or {}).get(name, 0.0) or 0.0)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v <= 0.0:
        return None
    return min(v, hi)


def facade_fill(night_k, look=None) -> float:
    """r7: pbr.frag u_facade_fill: 0 in daylight .. FACADE_FILL at night_k = 1; 0 with look option
    facade_fill=off or a bad night_k."""
    if not bool((look or {}).get('facade_fill', True)):
        return 0.0
    try:
        k = float(night_k)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(k):
        return 0.0
    g = _knob(look, 'facade_fill_k', 6.0) or FACADE_FILL
    return g * min(max(k, 0.0), 1.0)


# r10: the dusk glow sits on the sun's side of the sky, so walls facing away from the low sun get only
# FACADE_AWAY of the facade fill (pbr.frag u_facade_away; smooth over the wall's facing).  gen:twostory's
# long wall (in shade by day, away from the dusk sun) read brighter at dusk than by day with the full fill.
# r11: .55 -> .85.  At .55 that long wall fell from 122 to 99 (CQ v12); .85 lifts it to ~115 while the
# sun-side gable keeps its fill (156) and the house box stays under daylight (t15a: 115.7 vs 116.6).
FACADE_AWAY = 0.85


def facade_away(night_k, look=None) -> float:
    """r10: pbr.frag u_facade_away: FACADE_AWAY (or look 'facade_away_k') whenever the facade fill is on
    (night_k > 0); 0 (= no directional cut) in daylight, with facade_fill=off or a bad night_k."""
    if facade_fill(night_k, look) <= 0.0:
        return 0.0
    g = _knob(look, 'facade_away_k', 1.0) or FACADE_AWAY
    return float(min(max(g, 0.01), 1.0))


# r11: window glass.  The rooms behind the panes get the same sky light as the yard (there is no interior
# lighting model), so a pane showed a bright room and read as an open hole by day.  Indoors is darker than
# out: a vertical pane shows GLASS_INTERIOR of the room behind it (glass.frag u_interior_dim), so the
# Fresnel sky reflection reads on the glass.  The dusk window glow is added on top as before.
GLASS_INTERIOR = 0.3


def glass_interior(look=None) -> float:
    """r11: glass.frag u_interior_dim: GLASS_INTERIOR (or look 'glass_interior_k'); 1.0 (= the room at full
    brightness, pre-r11) with look option glass_interior=off."""
    if not bool((look or {}).get('glass_interior', True)):
        return 1.0
    g = _knob(look, 'glass_interior_k', 1.0) or GLASS_INTERIOR
    return float(min(max(g, 0.01), 1.0))


# r8: dusk exposure cap.  Auto exposure keys the frame to a mid grey, so a dark dusk frame is opened
# up until the bright horizon sky reads brighter than the midday sky (t11 eye: 189.8 vs 139.2).  At
# dusk the adaptation's upper bound eases (log-space, by night_k) from EXPOSURE_MAX to
# DUSK_EXPOSURE_MAX, so the scene is not exposed back up; the facade and ground fills (which the
# cap now keeps instead of exposing away) carry the walls and the lawn.
EXPOSURE_MIN = 0.05
EXPOSURE_MAX = 8.0                     # tonemap exposure_adapt u_ev_clamp (daylight range)
DUSK_EXPOSURE_MAX = 1.1
# r9: dusk exposure floor.  A big bright facade (the dusk facade fill on gen:twostory's gable) keyed the
# whole frame down (exposure 0.35 vs 0.45 on the house), so its lawn read near-black (22.8) whatever
# the ground fill; at dusk the adaptation's lower bound eases (log-space, by night_k) up to this.
DUSK_EXPOSURE_MIN = 0.45
DUSK_FLOOR_K = 0.8                     # r9: the floor is fully on from this night_k (the 'dusk' sky's minimum)


def exposure_clamp(night_k, look=None):
    """r8: (min, max) for exposure_adapt u_ev_clamp: (EXPOSURE_MIN, EXPOSURE_MAX) in daylight; at dusk the
    max eases geometrically to DUSK_EXPOSURE_MAX (or look 'dusk_exposure_max') by night_k, and (r9) the
    min up to DUSK_EXPOSURE_MIN (or look 'dusk_exposure_min'), never above the max.  Off with look
    option dusk_ev_cap=off; a bad night_k / knob falls back to the daylight range."""
    lk = look or {}
    if not bool(lk.get('dusk_ev_cap', True)):
        return (EXPOSURE_MIN, EXPOSURE_MAX)
    try:
        k = float(night_k)
        cap = float(lk.get('dusk_exposure_max', 0.0) or 0.0) or DUSK_EXPOSURE_MAX
    except (TypeError, ValueError):
        return (EXPOSURE_MIN, EXPOSURE_MAX)
    if not (math.isfinite(k) and math.isfinite(cap)):
        return (EXPOSURE_MIN, EXPOSURE_MAX)
    k = min(max(k, 0.0), 1.0)
    cap = min(max(cap, EXPOSURE_MIN * 2.0), EXPOSURE_MAX)
    hi = float(EXPOSURE_MAX * (cap / EXPOSURE_MAX) ** k)
    flo = _knob(lk, 'dusk_exposure_min', EXPOSURE_MAX) or DUSK_EXPOSURE_MIN
    flo = min(max(flo, EXPOSURE_MIN), cap)
    lo = float(min(EXPOSURE_MIN * (flo / EXPOSURE_MIN) ** min(k / DUSK_FLOOR_K, 1.0), hi))
    return (lo, hi)


# r8: dusk sky background.  At eye level the frame's top is the sky 5-25 deg up, which the dusk
# HDRI keeps bright, so even keyed down it read brighter than the midday sky.  The sky pass (background
# only: not the IBL bake, puddle / film reflections or the fog colour) scales the dusk sky by
# DUSK_SKY_BG gain, eased in with elevation (dir.y lo .. hi) so the warm horizon glow the aerial view
# sees stays.  A darker sky also lets auto exposure lift the house and lawn a little (the cap above
# stops it opening the frame back up).
DUSK_SKY_BG = (0.30, 0.02, 0.30)       # gain above the glow, elevation ramp (sin) start, end


def sky_bg(sky_name, look=None):
    """r8: sky.frag u_sky_bg (gain, lo, hi, on): on only for the 'dusk' sky; (1, 0, 1, 0) = off (other skies,
    look dusk_sky_bg=off).  Knob look 'dusk_sky_gain' (0 = default) clamped to 0.05 .. 1."""
    off = (1.0, 0.0, 1.0, 0.0)
    lk = look or {}
    if str(sky_name or '').lower() != 'dusk' or not bool(lk.get('dusk_sky_bg', True)):
        return off
    g, lo, hi = DUSK_SKY_BG
    try:
        kn = float(lk.get('dusk_sky_gain', 0.0) or 0.0)
    except (TypeError, ValueError):
        kn = 0.0
    if math.isfinite(kn) and kn > 0.0:
        g = kn
    return (float(min(max(g, 0.05), 1.0)), float(lo), float(hi), 1.0)


# r8: ground fill.  The lawn faces the dark zenith of the dusk sky and the r6 IBL fill is mostly
# taken back by exposure, so at dusk the lawn read near-black (t11 eye 19.0).  pbr.frag / grass.frag
# u_ground_fill adds the up-facing sky irradiance x albedo x AO on near-horizontal ground (lawn quad,
# dirt, paving) and on the grass blades, x GROUND_FILL by night_k.  Like the facade fill it is
# exposure-aware through the dusk cap: the cap holds exposure, so the fill shows instead of being
# exposed away, and the sky stays darker than day.
GROUND_FILL = 4.5                      # r9: 3.5 -> 4.5 with the dusk exposure floor (gen:twostory lawn 22.8 -> ~33); look 'ground_fill_k' overrides it


def ground_fill(night_k, look=None) -> float:
    """r8: u_ground_fill: 0 in daylight .. GROUND_FILL at night_k = 1; 0 with look option ground_fill=off
    or a bad night_k."""
    if not bool((look or {}).get('ground_fill', True)):
        return 0.0
    try:
        k = float(night_k)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(k):
        return 0.0
    g = _knob(look, 'ground_fill_k', 8.0) or GROUND_FILL
    return g * min(max(k, 0.0), 1.0)


# r9: daylight wall colour.  Under the blue midday dome a white / cream vinyl wall in shade read blue
# (t12 gen:twostory shaded wall saturation 0.445) and its lap edges picked up the green lawn bounce.
# pbr.frag u_wall_neutral keeps the ambient's strength on vertical faces but swaps its hue for the
# surface's own (a hair warm), by this share; it eases out by night_k so the dusk facade fill / warm
# sun keep the dusk look.
WALL_NEUTRAL = 0.7


def wall_neutral(night_k, look=None) -> float:
    """r9: u_wall_neutral: WALL_NEUTRAL (or look 'wall_neutral_k') in daylight .. 0 at night_k = 1;
    0 with look option wall_neutral=off or a bad night_k."""
    if not bool((look or {}).get('wall_neutral', True)):
        return 0.0
    try:
        k = float(night_k)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(k):
        return 0.0
    g = _knob(look, 'wall_neutral_k', 1.0) or WALL_NEUTRAL
    return float(g * (1.0 - min(max(k, 0.0), 1.0)))


# r10: distant horizon.  At eye level the ground plane ran out into a flat, empty haze line.  The sky pass
# (background only) draws a ring of far tree lines / a low ridge just above the horizon (sky.frag
# horizon.glsl), lit by the sky dome + sun and hazed toward the sky behind by distance: transmittance
# exp(-haze x miles) for the near tree line (0.8 mi), mid tree line (2.5) and far ridge (7).  Haze per mile
# by sky: clear day, dusk a little thicker (low sun through more air), the wet overcast thickest.
HORIZON_HAZE = 0.12
HORIZON_HAZE_DUSK = 0.18
HORIZON_HAZE_WET = 0.45
HORIZON_HEIGHT = 2.4                    # the silhouettes are thin at 1 (near tree line ~0.4 deg); x2.4 reads at eye level
HORIZON_SEED = 17.0


def horizon_ring(sky_name='', wet=0.0, night_k=0.0, look=None):
    """r10: sky.frag u_horizon (strength, haze per mile, height scale, seed); (0, 0, 1, 0) = off (look
    horizon=off).  Haze eases from HORIZON_HAZE toward HORIZON_HAZE_DUSK by night_k and toward
    HORIZON_HAZE_WET by wetness; knobs horizon_haze_k / horizon_height_k (0 = default).  Always finite."""
    lk = look or {}
    if not bool(lk.get('horizon', True)):
        return (0.0, 0.0, 1.0, 0.0)

    def _unit(v):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return 0.0
        return min(max(f, 0.0), 1.0) if math.isfinite(f) else 0.0
    k, w = _unit(night_k), _unit(wet)
    if str(sky_name or '').lower() == 'dusk':
        k = max(k, 1.0)
    h = HORIZON_HAZE + (HORIZON_HAZE_DUSK - HORIZON_HAZE) * k
    h = h + (HORIZON_HAZE_WET - h) * w
    h = _knob(lk, 'horizon_haze_k', 4.0) or h
    s = _knob(lk, 'horizon_height_k', 4.0) or HORIZON_HEIGHT
    return (1.0, float(round(h, 4)), float(round(s, 4)), HORIZON_SEED)


def wet_sky_grade(wet):
    """r6: (r, g, b, strength) overcast grade for the sky at rain wetness wet; (1, 1, 1, 0) = off.
    Bad / dry values -> off, so nothing non-finite reaches the sky shader or the IBL bake key."""
    try:
        w = float(wet)
    except (TypeError, ValueError):
        return (1.0, 1.0, 1.0, 0.0)
    if not math.isfinite(w) or w <= 0.0:
        return (1.0, 1.0, 1.0, 0.0)
    return WET_SKY_GREY + (round(WET_SKY_STRENGTH * min(w, 1.0), 4),)


def night_factor(sun_dir, sky_name='') -> float:
    """0 in daylight .. 1 at night: from the sun elevation, raised by the 'dusk' / 'night' skies."""
    try:
        y = float(sun_dir[1])
    except (TypeError, ValueError, IndexError):
        y = 1.0
    if not math.isfinite(y):
        y = 1.0
    t = min(max((y - 0.02) / (0.16 - 0.02), 0.0), 1.0)
    k = 1.0 - t * t * (3.0 - 2.0 * t)
    s = str(sky_name or '').lower()
    if s == 'night':
        k = 1.0
    elif s == 'dusk':
        k = max(k, 0.8)
    return k


def _mode_k(mode, k):
    m = str(mode or 'auto').lower()
    if m in ('off', '0', 'false', 'no'):
        return 0.0
    if m in ('on', '1', 'true', 'yes'):
        return 1.0
    return k


def _floor_tris(sc):
    """Up-facing interior-floor triangles: (a, b, c) plan (x, z) arrays (n, 2) and their mean y."""
    import numpy as np
    tris, ys = [], []
    for m in getattr(sc, 'meshes', []) or []:
        if getattr(m, 'pick_only', False) or str(getattr(m, 'part', '') or '') != 'floor':
            continue
        v = getattr(m, 'verts', None)
        ix = getattr(m, 'index', None)
        if v is None or ix is None or len(ix) < 3:
            continue
        p = np.asarray(v, 'f8').reshape(len(v), -1)[:, :3]
        t = p[np.asarray(ix, np.int64).reshape(-1, 3)]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        ln = np.linalg.norm(n, axis=1)
        ok = (ln > 1e-6) & (np.abs(n[:, 1]) > 0.9 * np.maximum(ln, 1e-9))
        if ok.any():
            tris.append(t[ok][:, :, [0, 2]])
            ys.append(t[ok][:, :, 1].mean(axis=1))
    if not tris:
        return None
    return np.concatenate(tris), np.concatenate(ys)


def _inside_count(ft, pts, y0, dy=10.0):
    """How many of pts (k, 2) lie on an interior floor at level y0 (+- dy)."""
    import numpy as np
    if ft is None:
        return None
    t, ys = ft
    sel = np.abs(ys - y0) <= dy
    if not sel.any():
        return None
    t = t[sel]
    a, b, c = t[:, 0][None], t[:, 1][None], t[:, 2][None]
    p = np.asarray(pts, 'f8')[:, None, :]

    def cr(u, v, w):
        return (v[..., 0] - u[..., 0]) * (w[..., 1] - u[..., 1]) - (v[..., 1] - u[..., 1]) * (w[..., 0] - u[..., 0])
    d1, d2, d3 = cr(a, b, p), cr(b, c, p), cr(c, a, p)
    neg = (d1 < 0) | (d2 < 0) | (d3 < 0)
    pos = (d1 > 0) | (d2 > 0) | (d3 > 0)
    return int((~(neg & pos)).any(axis=1).sum())


def _on_opening(p, ax, ua, key, groups, pad=4.0):
    """True when wall-light position p falls on another opening in the same wall."""
    for k2, (lo, hi, _kinds) in groups.items():
        if k2 == key:
            continue
        if not (lo[ax] - 16.0 <= p[ax] <= hi[ax] + 16.0):
            continue
        if lo[ua] - pad <= p[ua] <= hi[ua] + pad and lo[1] - pad <= p[1] <= hi[1] + pad:
            return True
    return False


def _on_wall(p, ax, ua, walls, pad=2.0):
    """True when p is in front of some wall item (along the wall and in height)."""
    for lo, hi in walls:
        if lo[ax] - 16.0 <= p[ax] <= hi[ax] + 16.0 and lo[ua] + pad <= p[ua] <= hi[ua] - pad \
                and lo[1] <= p[1] <= hi[1]:
            return True
    return False


def door_lights(sc):
    """[(pos (x, y, z), out normal (x, 0, z))] in the Quick frame (inches) for the plan's exterior
    doors, at most MAX_PLIGHTS; cached on the scene object (keyed by its mesh count)."""
    import numpy as np
    if sc is None:
        return []
    meshes = getattr(sc, 'meshes', None) or []
    c = getattr(sc, '_cp_plights', None)
    if c is not None and c[0] == len(meshes):
        return c[1]
    groups = {}
    for m in meshes:
        if getattr(m, 'pick_only', False) or str(getattr(m, 'part', '') or '') != 'opening':
            continue
        lo, hi = np.asarray(m.bmin, 'f8'), np.asarray(m.bmax, 'f8')
        if not (np.all(np.isfinite(lo)) and np.all(np.isfinite(hi))):
            continue
        uid = getattr(m, 'uid', -1)
        key = int(uid) if uid is not None and int(uid) >= 0 else ('b',) + tuple(np.round(lo / 6.0).astype(int))
        g = groups.setdefault(key, [lo.copy(), hi.copy(), set()])
        g[0] = np.minimum(g[0], lo)
        g[1] = np.maximum(g[1], hi)
        g[2].add(str(getattr(m, 'material', '') or '').partition(':')[0])
    ft = _floor_tris(sc)
    walls = [(np.asarray(m.bmin, 'f8'), np.asarray(m.bmax, 'f8')) for m in meshes
             if not getattr(m, 'pick_only', False) and str(getattr(m, 'part', '') or '') == 'wall']
    from .frame_view import site_metrics
    site = site_metrics(sc) or {}
    cx, cz = float(site.get('cx', 0.0)), float(site.get('cz', 0.0))
    entry, wide = [], []
    for key, (lo, hi, kinds) in sorted(groups.items(), key=lambda kv: str(kv[0])):
        if not kinds & set(DOOR_KINDS) or 'glass' in kinds and not kinds & {'doorpaint', 'garage'}:
            continue
        h = float(hi[1] - lo[1])
        ex, ez = float(hi[0] - lo[0]), float(hi[2] - lo[2])
        if h < DOOR_MIN_H_IN or max(ex, ez) < DOOR_MIN_W_IN or min(ex, ez) > 16.0:
            continue
        ax = 0 if ex < ez else 2                     # thin axis = wall normal
        ua = 2 - ax                                  # along the wall
        w, th = max(ex, ez), min(ex, ez)
        ctr = (lo + hi) * 0.5
        n = np.zeros(3)
        n[ax] = 1.0
        y0 = float(lo[1])
        side = {}
        for s in (1.0, -1.0):
            pts = [(ctr[0] + n[0] * s * d, ctr[2] + n[2] * s * d) for d in (20.0, 40.0, 72.0)]
            side[s] = _inside_count(ft, pts, y0)
        if side[1.0] is not None and side[-1.0] is not None:
            if side[1.0] >= 2 and side[-1.0] >= 2:
                continue                              # interior door
            if side[1.0] != side[-1.0]:
                s_out = 1.0 if side[1.0] < side[-1.0] else -1.0
            else:
                s_out = 1.0 if (ctr[ax] - (cx if ax == 0 else cz)) >= 0.0 else -1.0
        else:                                         # no floor data: away from the site centre
            s_out = 1.0 if (ctr[ax] - (cx if ax == 0 else cz)) >= 0.0 else -1.0
        nout = n * s_out
        y = y0 + min(max(0.8 * h, PL_MOUNT_IN[0]), PL_MOUNT_IN[1])
        base = ctr.copy()
        base[ax] += s_out * (th * 0.5 + PL_OUT_IN)
        base[1] = y
        host = any(lo2[ax] - 16.0 <= ctr[ax] <= hi2[ax] + 16.0 and lo2[ua] < hi[ua] and hi2[ua] > lo[ua]
                   and lo2[1] < hi[1] and hi2[1] > lo[1] for lo2, hi2 in walls)
        out = []
        for sd in (1.0, -1.0):
            p = base.copy()
            p[ua] += sd * (w * 0.5 + PL_SIDE_IN)
            if _on_opening(p, ax, ua, key, groups):
                continue                              # would sit on a neighbouring door / window
            if host and not _on_wall(p, ax, ua, walls):
                continue                              # past the building corner
            out.append((tuple(float(x) for x in p), tuple(float(x) for x in nout)))
            if w < WIDE_DOOR_IN:
                break                                 # one light beside a single door
        if not out:                                   # no room beside it: one light over the door
            p = base.copy()
            p[1] = float(hi[1]) + PL_OVER_IN
            out.append((tuple(float(x) for x in p), tuple(float(x) for x in nout)))
        (wide if w >= WIDE_DOOR_IN else entry).extend(out)
    lights = []
    for p, nn in entry + wide:                       # entry doors first, then garage / double doors
        if all(math.dist(p, q) > 18.0 for q, _ in lights):
            lights.append((p, nn))
        if len(lights) >= MAX_PLIGHTS:
            break
    try:
        sc._cp_plights = (len(meshes), lights)
    except Exception:
        pass
    return lights


_PL_POS_ZERO = None
_PL_DIR_ZERO = None
_PL_OFF = None


def _pl_off():
    """Shared zero pack when lights are off (daylight, or 'lights=off').  Immutable at run time."""
    global _PL_POS_ZERO, _PL_DIR_ZERO, _PL_OFF
    if _PL_OFF is None:
        import numpy as np
        _PL_POS_ZERO = np.zeros((MAX_PLIGHTS, 4), 'f4')
        _PL_DIR_ZERO = np.zeros((MAX_PLIGHTS, 4), 'f4')
        _PL_OFF = {'u_pl_count': 0, 'u_pl_pos': _PL_POS_ZERO, 'u_pl_dir': _PL_DIR_ZERO,
                   'u_pl_color': (0.0, 0.0, 0.0)}
    return _PL_OFF


def practical_uniforms(lights, k):
    """pbr.frag uniforms for the wall lights at night factor k (0 = all off)."""
    import numpy as np
    if k <= 0.0 or not lights:
        return _pl_off()
    pos = np.zeros((MAX_PLIGHTS, 4), 'f4')
    nrm = np.zeros((MAX_PLIGHTS, 4), 'f4')
    n = 0
    for p, d in lights[:MAX_PLIGHTS]:
        if all(math.isfinite(x) for x in p + d):
            pos[n] = (p[0], p[1], p[2], PL_RANGE_IN)
            nrm[n] = (d[0], d[1], d[2], 0.0)
            n += 1
    if n <= 0:
        return _pl_off()
    col = tuple(float(c * PL_INTENSITY * k) for c in PL_COLOR)
    return {'u_pl_count': int(n), 'u_pl_pos': pos, 'u_pl_dir': nrm, 'u_pl_color': col}
