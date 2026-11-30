"""Summary of pbr_materials.resolve() over a Scene's materials (used by the checks)."""
from __future__ import annotations


def summary(materials: dict) -> dict:
    from pbr_materials import resolve
    out = {}
    for key, spec in materials.items():
        m = resolve(spec)
        out[key] = m['set'] or ('glass' if m['kind'] == 'glass' else 'procedural')
    return out
