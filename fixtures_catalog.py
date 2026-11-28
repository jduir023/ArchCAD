"""
DennCad — Fixture/Symbol catalog assembler.

Imports the pure-data catalog modules, binds each row to its parametric
renderer from fixtures_render, and exposes:

    CATALOG_SPECS       {key: (label, category, w_in, h_in, draw_fn)}
    CATALOG_CATEGORIES  ordered list of category names

fixtures.py merges these into FIXTURE_SPECS / FIXTURE_CATEGORIES.
"""
from __future__ import annotations

import importlib
from functools import partial

import fixtures_render as fr

_DATA_MODULES = [
    'catalog_data_kitchen',
    'catalog_data_plumbing',
    'catalog_data_electrical',
    'catalog_data_hvac',
    'catalog_data_furniture',
    'catalog_data_openings',
    'catalog_data_structural',
    'catalog_data_site',
    'catalog_data_misc',
    'catalog_data_layouts',
]

# Preferred dropdown order (any category not listed is appended in first-seen order).
CATALOG_CATEGORY_ORDER = [
    'Kitchen Cabinets', 'Kitchen Appliances', 'Laundry & Utility',
    'Plumbing Fixtures', 'Plumbing Valves & Piping',
    'Electrical • Receptacles', 'Electrical • Switches', 'Electrical • Lighting',
    'Electrical • Power & Distribution', 'Low Voltage / Comm / AV',
    'Fire & Life Safety', 'Security & Access',
    'HVAC • Air Distribution', 'HVAC • Equipment', 'HVAC • Piping & Controls',
    'Furniture • Living', 'Furniture • Dining', 'Furniture • Bedroom',
    'Furniture • Office', 'Furniture • Outdoor',
    'Doors', 'Windows', 'Stairs & Circulation',
    'Structural', 'Site & Landscape', 'Vehicles & Parking',
    'Bath Accessories & ADA', 'Recreation & Fitness',
    'Commercial / Medical / Retail', 'Annotation & Symbols',
    'Layout • Kitchen', 'Layout • Bathroom', 'Layout • Bedroom',
    'Layout • Living & Dining', 'Layout • Office & Commercial',
    'Layout • Garage & Shop', 'Floor Plans • Homes',
]


def _iter_rows():
    for mod_name in _DATA_MODULES:
        try:
            mod = importlib.import_module(mod_name)
            for row in mod.rows():
                yield row
        except Exception as exc:  # one bad module must not sink the catalog
            import sys
            print(f'[catalog] {mod_name} failed: {exc}', file=sys.stderr)


def _build():
    specs: dict = {}
    seen: list = []
    for row in _iter_rows():
        if len(row) < 6:
            continue
        key, label, cat, w, h, kind = row[0], row[1], row[2], row[3], row[4], row[5]
        tag = row[6] if len(row) > 6 else ''
        extra = dict(row[7]) if len(row) > 7 and isinstance(row[7], dict) else {}
        if tag != '' and 'tag' not in extra:
            extra['tag'] = tag
        elif 'tag' not in extra:
            extra['tag'] = tag
        renderer = fr.renderer_for(kind)
        draw_fn = partial(renderer, **extra) if extra else renderer
        if key in specs:
            continue
        specs[key] = (label, cat, float(w), float(h), draw_fn)
        if cat not in seen:
            seen.append(cat)

    ordered = [c for c in CATALOG_CATEGORY_ORDER if c in seen]
    ordered += [c for c in seen if c not in ordered]
    return specs, ordered


CATALOG_SPECS, CATALOG_CATEGORIES = _build()
