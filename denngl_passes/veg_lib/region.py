"""Planting region for the yard's species mix (QB-5b A23: palms by region).  Render only.

The yard palette (veg_lib.scatter) is a Florida mix: sabal / feather palms, live oaks,
hibiscus, firebush, coontie.  A house in Kentucky should not get palms.  The plan has no
location field (no ZIP, lat/long, state or climate zone), but the estimator's saved code
settings do carry two climate numbers - ground snow load (psf) and frost depth (in) - and
the 3D view reads them READ ONLY into `Scene.site_hints` (viewer3d_denngl.set_site_hints,
fed by MainWindow._veg_site_hints).  Nothing here is stored in the document or a file.

    hints = {'ground_snow_psf': 30, 'frost_depth_in': 24}      # e.g. the KY defaults
    region_from_hints(hints) -> 'temperate'

Hook: `hints['region']` (one of REGIONS) wins over the derived value.  It is where an explicit
project location / climate setting plugs in once Batch 1 adds one (format change, not done
here).  No hints at all -> None = the current default palette (DEFAULT_REGION), so generated
plans, tests and old scenes render exactly as before.

Thresholds (ASCE 7 ground snow / IRC frost depth): subtropical (palms) needs snow <= 5 psf and
frost <= 12 in; cold is snow >= 40 psf or frost >= 36 in; anything between is temperate.
SWAP[region] maps a placed species to the one used there; positions, scale draws and every
placement rule stay what they were (species / class / tint only, no RNG draw changes).
"""
from __future__ import annotations

from .meshes import TREE, PALM, SHRUB, SABAL, LIVE_OAK, CREPE, HIBISCUS, COONTIE, FIREBUSH, HAWTHORN

SUBTROPICAL, TEMPERATE, COLD = 'subtropical', 'temperate', 'cold'
REGIONS = (SUBTROPICAL, TEMPERATE, COLD)
DEFAULT_REGION = SUBTROPICAL
PALM_SNOW_MAX = 5.0             # psf
PALM_FROST_MAX = 12.0           # in
COLD_SNOW_MIN = 40.0            # psf
COLD_FROST_MIN = 36.0           # in

# species -> species per region (missing = unchanged).  Tall-accent slots (palm ring, set close
# to the house) take the crepe myrtle, the one small tree in the set, so the shade-tree wall
# clearances never come into play; card-only treeline palms become shade trees.
SWAP = {
    SUBTROPICAL: {},
    TEMPERATE: {SABAL: CREPE, PALM: CREPE, LIVE_OAK: TREE, HIBISCUS: SHRUB, COONTIE: SHRUB,
                FIREBUSH: SHRUB},
    COLD: {SABAL: CREPE, PALM: CREPE, LIVE_OAK: TREE, HIBISCUS: SHRUB, COONTIE: SHRUB,
           FIREBUSH: SHRUB, HAWTHORN: SHRUB},
}
TREELINE_SWAP = {SABAL: TREE, PALM: TREE, LIVE_OAK: TREE}       # far treeline (cards), not subtropical
PALMS = (SABAL, PALM)


def _num(v):
    try:
        return None if v is None or v == '' else float(v)
    except (TypeError, ValueError):
        return None


def region_from_hints(hints) -> str | None:
    """Region name from read-only site hints, or None when there is nothing to go on."""
    if not hints:
        return None
    r = hints.get('region') if isinstance(hints, dict) else None
    if isinstance(r, str) and r.lower() in REGIONS:
        return r.lower()
    snow = _num(hints.get('ground_snow_psf'))
    frost = _num(hints.get('frost_depth_in'))
    if snow is None and frost is None:
        return None
    if (snow is not None and snow >= COLD_SNOW_MIN) or (frost is not None and frost >= COLD_FROST_MIN):
        return COLD
    if (snow is None or snow <= PALM_SNOW_MAX) and (frost is None or frost <= PALM_FROST_MAX):
        return SUBTROPICAL
    return TEMPERATE


def site_region(site) -> str:
    return getattr(site, 'region', None) or DEFAULT_REGION


def swap_species(species: int, region: str | None, treeline: bool = False) -> int:
    region = region or DEFAULT_REGION
    if region == SUBTROPICAL:
        return int(species)
    if treeline:
        return int(TREELINE_SWAP.get(int(species), int(species)))
    return int(SWAP.get(region, {}).get(int(species), int(species)))
