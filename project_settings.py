"""Project-level building settings saved in the .acad estimator block (CQ-02).

One object, read by both the estimator (EstimatorSettings) and the 3D model
(build_model), so a value edited on the Materials page or in 3D is the same
value everywhere and survives save/reopen. Batch 4 (3D/estimator agreement)
adds fields here instead of reading widgets directly.

Old files have none of these keys. ``from_estimator_block`` then returns the
defaults, which are exactly the widget defaults a fresh window starts with,
so an old file opens with the same takeoff it always had.
"""
from __future__ import annotations

from dataclasses import dataclass, fields, replace

from irc2024_tables import DEFAULT_FROST_DEPTH_IN   # the one 24 in floor (2024 IRC R403.1.4.1)

ROOF_PITCHES = (3, 4, 5, 6, 8, 12)
FLOOR_SYSTEMS = ('2x10', '2x10_12', '2x12', '2x12_12', 'tji', 'floor_truss')
JOIST_SIZES = ('2x6', '2x8', '2x10', '2x12')
PLATE_COUNTS = (1, 2)
CRAWL_MIN_IN, CRAWL_MAX_IN = 18.0, 72.0
# Frost depth below grade (in). Owner 2026-12-06: 24 in is the floor
# (irc2024_tables.DEFAULT_FROST_DEPTH_IN). 2024 IRC R403.1.4 / R403.1.4.1:
# footings go below the local frost depth (Table R301.2). B3 10:29.
# B3 GC 14:27: a saved frost depth counts only if > 0 and <= 120 in.
# A value under 24 but > 0 stays saved and is used as 24 at takeoff (b3).
FROST_MIN_IN, FROST_MAX_IN = 0.0, 120.0   # exclusive min, inclusive max

# estimator-block key for each field (the EstimatorSettings names).
FILE_KEYS = {
    'roof_pitch': 'roof_pitch',
    'floor_system': 'floor_system',
    'crawl_space_ht_in': 'crawl_space_ht_in',
    'plate_count': 'plate_count',
    'joist_size': 'joist_size',
    'frost_depth_in': 'frost_depth_in',   # B3 10:29, 2024 IRC R403.1.4.1
}


@dataclass(frozen=True)
class ProjectSettings:
    roof_pitch: int = 4               # rise per 12 (Roof page default 4/12)
    floor_system: str = '2x10'        # Floor system combo data
    crawl_space_ht_in: float = 30.0   # Crawl space height (in)
    plate_count: int = 2              # Top plates: Double (2)
    joist_size: str = '2x10'          # Deck joist size
    # Frost depth (in). Default = the owner floor (2026-12-06), one constant
    # shared with the estimator and code tables (irc2024_tables).
    frost_depth_in: float = float(DEFAULT_FROST_DEPTH_IN)

    # ── file block ──────────────────────────────────────────────────────────
    @classmethod
    def from_estimator_block(cls, est) -> tuple['ProjectSettings', set, list]:
        """(settings, keys present in the file, warnings). Bad values fall back
        to the default with a warning; missing keys use the default silently."""
        d = cls()
        if not isinstance(est, dict):
            return d, set(), []
        vals, present, warns = {}, set(), []
        for field, key in FILE_KEYS.items():
            if key not in est:
                continue
            present.add(key)
            ok, v = _parse(field, est.get(key))
            if ok:
                vals[field] = v
            else:
                warns.append(f'Ignored a bad {key} value {est.get(key)!r}; '
                             f'using {getattr(d, field)!r}.')
        return replace(d, **vals), present, warns

    def to_estimator_block(self, est: dict, keep_keys=(), force=False) -> dict:
        """Write fields into ``est``. A field equal to its default is written
        only when the file already had it (``keep_keys``) or ``force``, so an
        old file that never changes these values stays free of the new keys."""
        d = ProjectSettings()
        for field, key in FILE_KEYS.items():
            v = getattr(self, field)
            if force or key in keep_keys or v != getattr(d, field):
                est[key] = v
            else:
                est.pop(key, None)
        return est

    def floor_system_for(self, enclosed: bool) -> str:
        """Floor system the takeoff and 3D use: only enclosed buildings have
        one (decks, sheds' open frames and pole barns get '')."""
        return str(self.floor_system or '') if enclosed else ''

    def as_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    # ── widget text helpers (Materials page) ────────────────────────────────
    @property
    def pitch_text(self) -> str:
        return f'{int(self.roof_pitch)}/12'

    @property
    def plates_text(self) -> str:
        return 'Single (1)' if int(self.plate_count) == 1 else 'Double (2)'


def _parse(field, v):
    try:
        if field == 'roof_pitch':
            n = int(round(float(v)))
            return (n in ROOF_PITCHES), n
        if field == 'floor_system':
            return (str(v) in FLOOR_SYSTEMS), str(v)
        if field == 'joist_size':
            return (str(v) in JOIST_SIZES), str(v)
        if field == 'plate_count':
            n = int(v)
            return (n in PLATE_COUNTS and not isinstance(v, bool)), n
        if field == 'frost_depth_in':
            x = float(v)
            return (FROST_MIN_IN < x <= FROST_MAX_IN and x == x
                    and not isinstance(v, bool)), x
        if field == 'crawl_space_ht_in':
            x = float(v)
            return (CRAWL_MIN_IN <= x <= CRAWL_MAX_IN), x
    except (TypeError, ValueError):
        pass
    return False, None


def frost_depth_saved(est) -> bool:
    """B3 GC 14:27: True only when the estimator block has a usable frost
    depth (a number > 0 and <= 120 in). Missing, zero, negative, too deep or
    non-numeric values are ignored, so the takeoff keeps the 'frost depth not
    set' warning."""
    if not isinstance(est, dict) or 'frost_depth_in' not in est:
        return False
    ok, _ = _parse('frost_depth_in', est.get('frost_depth_in'))
    return bool(ok)
