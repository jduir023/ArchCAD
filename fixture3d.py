"""
fixture3d.py — closed 3D masses for every selectable DennCad fixture.

The plan symbol stays the source of the footprint and the rotation. Each
object is built from boxes, cylinders, and discs in that local plan, then
turned into world inches. A face always carries its own rgb, so a fridge
is not one light-gray prism and a cooktop still reads from the side.

Scene unit is 1 inch. Local X is the symbol width, local Y is the symbol
depth, Z is up. y = 0 is the top edge of the 2D symbol (the head of a bed,
the back of a sofa, the door face of a fridge).

Floor-plan and room-layout stamps are not one object. They get a low curb
so a dropped plan does not become a building-sized block.
"""
from __future__ import annotations

import math

import numpy as np


# ── palette (per-face; the material name only controls the fixture filter) ──
WHITE = '#f4f1ea'
STEEL = '#c5ccd0'
STEEL_DK = '#8e989e'
INK = '#1a1c1f'
CHAR = '#2c3136'
HANDLE = '#3a3a3a'
KICK = '#1c1c1c'
WOOD = '#6e5344'
WOOD_DK = '#3e2c22'
WOOD_LT = '#8a6a50'
FABRIC = '#5c4a42'
FABRIC_LT = '#8d7364'
CUSHION = '#c4b09a'
MATT = '#e7e1d6'
PILLOW = '#f7f4ee'
BLANKET = '#6d7f8a'
PORC = '#f7f4ee'
SEAT = '#d9d3c8'
WATER = '#b7c9d4'
GLASS = '#c5dbe8'
GLASS_DK = '#8eb4c8'
CHROME = '#d5dbe0'
COUNTER = '#e4d8c4'
CAB = '#d9d0c2'
CAB_DK = '#b7aa96'
BURNER = '#3a342f'
SCREEN = '#1c2430'
BEZEL = '#121418'
CAR = '#3a4450'
WHEEL = '#1a1a1a'
HUB = '#c5ccd0'
PLANT = '#2f6b3a'
TRUNK = '#6b4a2a'
PINK = '#e7b7c6'
KRAFT = '#d7c4a0'
FOAM = '#efe08a'
SPRAY = '#efe6c9'
BLOWN = '#e6d7a8'
FIRE = '#4a342c'
FIREBOX = '#140e0c'
MANTEL = '#cbb89a'
BRASS = '#b08d57'
PIPE = '#8d9398'
GRILLE = '#9aa1a8'
SLAT = '#2a3036'
PANEL = '#d5d8dc'
PLATE = '#f3f1ea'
ROCKER = '#2a2e33'
LAMP = '#f4e7c3'
SHADE = '#f3efe4'
RUG = '#7a4e3a'
RUG_B = '#c4a574'
PIANO = '#1c1c1e'
IVORY = '#f4f0e6'
FELT = '#1f6b45'
TREAD = '#b08968'
RAIL = '#4a3428'
CURB = '#c4a574'
CURB_DK = '#8d6239'
MARK = '#2a3138'
MARK_LT = '#f4f1ea'


def _add(faces, verts, material, lift, rgb):
    if verts is None or len(verts) < 3:
        return
    a = np.asarray(verts[0], float)
    b = np.asarray(verts[1], float)
    c = np.asarray(verts[2], float)
    if float(np.linalg.norm(np.cross(b - a, c - a))) < 0.15:
        return
    faces.append({
        'v': [tuple(map(float, p)) for p in verts],
        'm': material,
        'lift': int(lift),
        'rgb': rgb,
    })


def _prism(faces, pts2d, z0, z1, material, lift, rgb):
    if z1 - z0 < 0.15 or len(pts2d) < 3:
        return
    bot = [(p[0], p[1], z0) for p in pts2d]
    top = [(p[0], p[1], z1) for p in pts2d]
    _add(faces, top, material, lift, rgb)
    _add(faces, list(reversed(bot)), material, lift, rgb)
    n = len(pts2d)
    for i in range(n):
        j = (i + 1) % n
        _add(faces, [bot[i], bot[j], top[j], top[i]], material, lift, rgb)


def _xform(lx, ly, w, h, rot_deg, px, py):
    """Local plan point → world inches. Qt rotation is clockwise, Y down."""
    ox, oy = w / 2.0, h / 2.0
    x, y = lx - ox, ly - oy
    rad = math.radians(float(rot_deg))
    c, s = math.cos(rad), math.sin(rad)
    return px + ox + c * x - s * y, py + oy + s * x + c * y


def _norm(text):
    s = (text or '').lower()
    for ch in ('–', '—', '-', '/', '_', '•', ',', '(', ')', '"', "'"):
        s = s.replace(ch, ' ')
    return ' '.join(s.split())


def _has(blob, *phrases):
    return any(p in blob for p in phrases)


def _word(blob, *words):
    parts = set(blob.split())
    return any(w in parts for w in words)


def _meta(draw_fn):
    fn = getattr(draw_fn, 'func', draw_fn)
    name = getattr(fn, '__name__', '') or ''
    kw = dict(getattr(draw_fn, 'keywords', None) or {})
    return name, kw


class Kit:
    """Local-inch solids. Every solid is closed and carries a face color."""

    def __init__(self, faces, corner, story):
        self.faces = faces
        self.corner = corner
        self.story = story

    def box(self, x0, y0, x1, y1, z0, z1, mat, rgb):
        if x0 > x1:
            x0, x1 = x1, x0
        if y0 > y1:
            y0, y1 = y1, y0
        if z0 > z1:
            z0, z1 = z1, z0
        if x1 - x0 < 0.18 or y1 - y0 < 0.18 or z1 - z0 < 0.15:
            return
        pts = [self.corner(x0, y0), self.corner(x1, y0),
               self.corner(x1, y1), self.corner(x0, y1)]
        _prism(self.faces, pts, z0, z1, mat, self.story, rgb)

    def poly(self, pts, z0, z1, mat, rgb):
        if z1 - z0 < 0.15 or len(pts) < 3:
            return
        world = [self.corner(x, y) for x, y in pts]
        _prism(self.faces, world, z0, z1, mat, self.story, rgb)

    def cyl(self, cx, cy, r, z0, z1, mat, rgb, sides=8):
        if r < 0.22 or z1 - z0 < 0.15:
            return
        sides = max(6, int(sides))
        pts = []
        for i in range(sides):
            a = 2 * math.pi * i / sides
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.poly(pts, z0, z1, mat, rgb)

    def disc(self, cx, cy, cz, r, thick, axis, mat, rgb, sides=12):
        """A disc whose round face is perpendicular to axis ('x', 'y', or 'z')."""
        if r < 0.25 or thick < 0.12:
            return
        sides = max(8, int(sides))
        ring = [(math.cos(2 * math.pi * i / sides) * r,
                 math.sin(2 * math.pi * i / sides) * r) for i in range(sides)]
        a_pts, b_pts = [], []
        for u, v in ring:
            if axis == 'y':
                p0 = (*self.corner(cx + u, cy), cz + v)
                p1 = (*self.corner(cx + u, cy + thick), cz + v)
            elif axis == 'x':
                p0 = (*self.corner(cx, cy + u), cz + v)
                p1 = (*self.corner(cx + thick, cy + u), cz + v)
            else:
                p0 = (*self.corner(cx + u, cy + v), cz)
                p1 = (*self.corner(cx + u, cy + v), cz + thick)
            a_pts.append(p0)
            b_pts.append(p1)
        _add(self.faces, a_pts, mat, self.story, rgb)
        _add(self.faces, list(reversed(b_pts)), mat, self.story, rgb)
        for i in range(sides):
            j = (i + 1) % sides
            _add(self.faces, [a_pts[i], a_pts[j], b_pts[j], b_pts[i]],
                 mat, self.story, rgb)

    def legs(self, x0, y0, x1, y1, z0, z1, mat, rgb, t=1.5, inset=1.6):
        if z1 - z0 < 0.2:
            return
        span_x = x1 - x0
        span_y = y1 - y0
        t = min(t, span_x * 0.3, span_y * 0.3)
        ins = min(inset, max(0.0, span_x * 0.2), max(0.0, span_y * 0.2))
        if t < 0.25:
            return
        for x in (x0 + ins, x1 - ins - t):
            for y in (y0 + ins, y1 - ins - t):
                self.box(x, y, x + t, y + t, z0, z1, mat, rgb)


def _renderer(name):
    return {
        '_r_toilet': 'toilet', '_draw_toilet': 'toilet',
        '_draw_toilet_tankless': 'toilet',
        '_r_tub': 'tub', '_draw_bathtub': 'tub', '_draw_bathtub_corner': 'tub',
        '_r_shower': 'shower', '_draw_shower_stall': 'shower',
        '_draw_shower_corner': 'shower',
        '_r_sink': 'sink', '_draw_sink_single': 'sink', '_draw_sink_double': 'sink',
        '_draw_sink_farmhouse': 'sink', '_draw_vanity_single': 'sink',
        '_draw_vanity_double': 'sink',
        '_r_sofa': 'sofa', '_draw_sofa': 'sofa', '_draw_armchair': 'chair',
        '_r_chair': 'chair', '_draw_dining_chair': 'chair',
        '_r_table': 'table', '_draw_coffee_table': 'table',
        '_draw_coffee_table_round': 'table', '_draw_dining_table_4': 'table',
        '_draw_dining_table_6': 'table',
        '_r_bed': 'bed', '_draw_bed': 'bed',
        '_r_desk': 'desk',
        '_r_car': 'vehicle',
        '_r_door': 'door', '_r_bifold': 'door',
        '_r_window': 'window',
        '_r_tree': 'tree', '_r_shrub': 'shrub', '_r_plant': 'shrub',
        '_r_column': 'column', '_draw_column_steel': 'column',
        '_draw_column_wood': 'column',
        '_r_beam': 'beam', '_draw_beam_steel': 'beam',
        '_r_stairs': 'stair', '_draw_stairs_straight': 'stair',
        '_draw_stairs_l': 'stair_l', '_draw_stairs_spiral': 'stair_spiral',
        '_r_light': 'light', '_r_fluor': 'light', '_r_recessed': 'recessed',
        '_draw_light_ceiling': 'light', '_draw_light_recessed': 'recessed',
        '_draw_ceiling_fan_elec': 'fan', '_draw_light_sconce': 'sconce',
        '_draw_light_track': 'track',
        '_r_diffuser_sq': 'diffuser', '_r_diffuser_rnd': 'diffuser',
        '_r_register': 'register',
        '_r_outlet': 'outlet', '_draw_outlet_duplex': 'outlet',
        '_draw_outlet_gfci': 'outlet', '_draw_outlet_220': 'outlet',
        '_r_switch': 'switch', '_draw_switch_single': 'switch',
        '_draw_switch_3way': 'switch', '_draw_switch_dimmer': 'switch',
        '_r_valve': 'valve',
        '_r_cabinet': 'cabinet', '_r_corner_cab': 'corner_cab',
        '_draw_nightstand': 'nightstand', '_draw_dresser': 'dresser',
        '_draw_wardrobe': 'wardrobe', '_draw_bookcase': 'bookcase',
        '_draw_tv_unit': 'tv',
        '_draw_fridge_std': 'fridge', '_draw_fridge_sbs': 'fridge',
        '_draw_range_4b': 'range', '_draw_range_6b': 'range',
        '_draw_dishwasher': 'dishwasher', '_draw_microwave': 'microwave',
        '_draw_oven_wall': 'oven', '_draw_cooktop_4': 'cooktop',
        '_draw_hood_vent': 'hood', '_draw_bidet': 'bidet',
        '_draw_fireplace': 'fireplace', '_draw_fireplace_corner': 'fireplace',
        '_draw_panel_electric': 'panel',
        '_draw_smoke_detector': 'detector', '_draw_co_detector': 'detector',
        '_draw_thermostat': 'thermostat',
        '_r_north': 'mark', '_r_bubble': 'mark', '_r_hex': 'mark',
        '_r_diamond': 'mark', '_r_arrow': 'mark', '_r_layout': 'layout',
    }.get(name)


def classify_fixture(ftype, label, cat, draw_fn=None):
    """Return the mesh family for one catalog key. Layouts stay layouts."""
    cat_l = _norm(cat)
    ft = _norm(ftype)
    blob = _norm(f'{ftype} {label} {cat}')
    name, kw = _meta(draw_fn)
    if (ft.startswith('fp ') or 'layout' in cat_l or cat_l.startswith('floor plan')
            or name == '_r_layout'):
        return 'layout'
    if kw.get('shape') == 'spiral' or _has(blob, 'spiral'):
        return 'stair_spiral'
    if _has(blob, 'l shape') or ft in ('stairs l', 'st l'):
        return 'stair_l'
    if _has(blob, 'u shape', 'switchback'):
        return 'stair_u'
    if _word(blob, 'stair', 'stairs') or name in ('_r_stairs',):
        return 'stair'
    if 'site' in cat_l or 'landscape' in cat_l:
        return _site_family(blob, name)
    if 'parking' in blob or 'wheel stop' in blob:
        return 'stall'

    # Specific objects before the short words that hide inside other names.
    if _has(blob, 'skylight', 'sun tunnel', 'suntunnel'):
        return 'skylight'
    if _has(blob, 'garage door', 'roll up', 'rollup', 'coiling'):
        return 'garage'
    if _has(blob, 'bay window', 'bow window'):
        return 'bay'
    if _word(blob, 'window', 'windows') or _has(blob, 'glass block', 'casement',
                                                'clerestory', 'jalousie'):
        return 'window'
    if _has(blob, 'shower door', 'shower curtain'):
        return 'glass_panel'
    if (_word(blob, 'door', 'doors', 'bifold', 'gate')
            or _has(blob, 'french door', 'pocket door', 'barn slider', 'sliding patio')):
        return 'door'

    if _has(blob, 'treadmill'):
        return 'treadmill'
    if _has(blob, 'elliptical'):
        return 'elliptical'
    if _has(blob, 'rowing', 'rower'):
        return 'rower'
    if _word(blob, 'bike') and _has(blob, 'exercise', 'spin'):
        return 'bike'
    if _has(blob, 'pool table', 'billiard'):
        return 'pool_table'
    if _has(blob, 'ping pong', 'foosball', 'air hockey'):
        return 'game_table'
    if _has(blob, 'basketball', 'hoop'):
        return 'hoop'
    if _has(blob, 'hot tub', 'jacuzzi') or (_word(blob, 'spa') and 'bath' not in blob):
        return 'hottub'
    if _word(blob, 'piano'):
        return 'piano'
    if _word(blob, 'rug', 'rugs') or _has(blob, 'carpet'):
        return 'rug'
    if _has(blob, 'turning circle', 'clear floor', 't turn', 'clearance'):
        return 'mark'

    if _has(blob, 'refrigerat', 'fridge'):
        return 'fridge'
    if _has(blob, 'dishwasher'):
        return 'dishwasher'
    if _has(blob, 'microwave'):
        return 'microwave'
    if _has(blob, 'cooktop') or (_word(blob, 'induction') and 'cook' in blob):
        return 'cooktop'
    if _word(blob, 'hood') or _has(blob, 'range hood', 'vent hood'):
        return 'hood'
    if _word(blob, 'range') and 'receptacle' not in blob and 'electrical' not in cat_l:
        return 'range'
    if _word(blob, 'oven'):
        return 'oven'
    if _word(blob, 'washer', 'dryer') or _has(blob, 'washer', 'dryer'):
        return 'laundry'

    if _has(blob, 'urinal') or _word(blob, 'toilet', 'bidet') or _has(blob, 'water closet'):
        return 'bidet' if _word(blob, 'bidet') else 'toilet'
    if (_word(blob, 'sink', 'sinks', 'vanity', 'lavatory', 'lav')
            or _has(blob, 'utility tub', 'mop sink', 'service sink')):
        return 'sink'
    if _has(blob, 'bathtub') or _word(blob, 'tub', 'tubs'):
        return 'tub'
    if _word(blob, 'shower', 'showers'):
        return 'shower'

    if _word(blob, 'bed', 'beds') or _has(blob, 'bunk', 'headboard'):
        return 'bed'
    if _has(blob, 'sofa', 'couch', 'loveseat', 'sectional', 'settee', 'chaise'):
        return 'sofa'
    if _word(blob, 'recliner'):
        return 'chair'
    if _has(blob, 'armchair', 'wingback', 'dining chair') or _word(
            blob, 'chair', 'chairs', 'stool', 'stools'):
        return 'chair'
    if _word(blob, 'bench', 'benches') or _has(blob, 'weight bench', 'piano bench'):
        return 'bench'
    if _has(blob, 'ottoman', 'pouf', 'bean bag', 'beanbag'):
        return 'ottoman'
    if _word(blob, 'desk', 'desks') or name == '_r_desk':
        return 'desk'
    if _has(blob, 'nightstand', 'night stand'):
        return 'nightstand'
    if _has(blob, 'wardrobe', 'armoire'):
        return 'wardrobe'
    if _has(blob, 'bookcase', 'bookshelf', 'shelving', 'book shelf'):
        return 'bookcase'
    if _word(blob, 'dresser') or _has(blob, 'chest of'):
        return 'dresser'
    if _has(blob, 'television') or _word(blob, 'tv') or _has(
            blob, 'media unit', 'entertainment center', 'tv stand'):
        return 'tv'
    if _word(blob, 'table', 'tables') or _has(blob, 'countertop'):
        return 'table'

    if _has(blob, 'ceiling fan'):
        return 'fan'
    if _has(blob, 'recessed', 'can light', 'downlight'):
        return 'recessed'
    if _word(blob, 'sconce') or _has(blob, 'wall sconce'):
        return 'sconce'
    if _has(blob, 'track light'):
        return 'track'
    if _word(blob, 'lamp', 'chandelier', 'pendant') or _has(blob, 'ceiling light'):
        return 'light'
    if name in ('_r_light', '_r_fluor'):
        return 'light'
    if name == '_r_recessed':
        return 'recessed'

    if (_word(blob, 'outlet', 'outlets', 'receptacle', 'receptacles', 'switch',
              'switches', 'dimmer') or 'gfci' in blob or name in (
              '_r_outlet', '_r_switch')):
        return 'switch' if (_word(blob, 'switch', 'switches', 'dimmer')
                            and 'receptacle' not in blob and 'outlet' not in blob) else 'outlet'
    if _has(blob, 'breaker', 'load center', 'electrical panel') or ft.startswith('panel'):
        return 'panel'
    if name == '_r_device' and _has(blob, 'panel', 'breaker'):
        return 'panel'
    if _has(blob, 'smoke', 'carbon', 'co detector', 'detector'):
        return 'detector'
    if _word(blob, 'thermostat'):
        return 'thermostat'

    if _has(blob, 'water heater'):
        return 'water_heater'
    if _has(blob, 'furnace', 'air handler', 'airhandler') or _word(blob, 'ahu', 'boiler'):
        return 'furnace'
    if _has(blob, 'condenser', 'heat pump', 'mini split', 'minisplit'):
        return 'condenser'
    if _has(blob, 'baseboard'):
        return 'baseboard'
    if (_word(blob, 'register', 'grille', 'diffuser') or name in (
            '_r_register', '_r_diffuser_sq', '_r_diffuser_rnd')
            or _has(blob, 'exhaust fan')):
        return 'diffuser' if ('diffuser' in blob or 'ceiling' in blob
                              or 'exhaust' in blob) else 'register'

    if _has(blob, 'fireplace', 'fire place', 'wood stove', 'woodstove'):
        return 'fireplace'
    if _word(blob, 'column', 'columns') or name == '_r_column' or (
            _word(blob, 'post') and 'lamp' not in blob and 'sign' not in blob):
        return 'column'
    if _word(blob, 'beam', 'beams') or name == '_r_beam':
        return 'beam'
    if _has(blob, 'insulation', 'batt', 'rigid foam', 'spray foam', 'blown'):
        return 'insulation'

    if _has(blob, 'medicine cabinet'):
        return 'med_cab'
    if _word(blob, 'mirror', 'mirrors'):
        return 'mirror'
    if _has(blob, 'towel', 'grab bar', 'grabbar'):
        return 'bar'
    if _has(blob, 'toilet paper', 'tp holder', 'tp dispenser'):
        return 'holder'

    if name == '_r_valve' or _word(blob, 'valve', 'valves'):
        return 'valve'
    if _has(blob, 'hose bib', 'hose bibb', 'sillcock'):
        return 'hose'
    if _has(blob, 'water meter'):
        return 'meter'
    if _has(blob, 'sump'):
        return 'sump'
    if _has(blob, 'p trap', 'ptrap') or _word(blob, 'trap'):
        return 'trap'
    if _has(blob, 'floor drain', 'cleanout', 'clean out'):
        return 'drain'
    if _word(blob, 'pump') and 'heat' not in blob:
        return 'sump'

    if _word(blob, 'tree', 'trees', 'palm') or name == '_r_tree':
        return 'tree'
    if _has(blob, 'shrub', 'hedge', 'bush', 'planter') or _word(blob, 'plant', 'plants'):
        return 'shrub'

    if 'vehicle' in cat_l:
        if _has(blob, 'bicycle', 'motorcycle', 'scooter'):
            return 'bike'
        if 'boat' in blob:
            return 'boat'
        if _has(blob, 'dock'):
            return 'stall'
        return 'vehicle'
    if (_word(blob, 'car', 'cars', 'truck', 'trucks', 'suv', 'van', 'motorcycle')
            or name == '_r_car' or _has(blob, 'vehicle')):
        if _has(blob, 'parking', 'stall', 'dock'):
            return 'stall'
        return 'vehicle'

    if name in ('_r_cabinet',) or _word(blob, 'cabinet', 'cabinets', 'pantry', 'vanity'):
        return 'cabinet'
    if name == '_r_corner_cab':
        return 'corner_cab'
    if name == '_r_appliance':
        return 'appliance'
    if name in ('_r_north', '_r_bubble', '_r_hex', '_r_diamond', '_r_arrow'):
        return 'mark'
    if 'annotation' in cat_l:
        return 'mark'
    if name == '_r_circle':
        return 'round'
    hinted = _renderer(name)
    return hinted or 'generic'


def _site_family(blob, name):
    """Grounds, water, and yard structures. These are not indoor furniture."""
    if 'stump' in blob:
        return 'stump'
    if _word(blob, 'tree', 'trees', 'palm') or name == '_r_tree':
        return 'tree'
    if _has(blob, 'pool', 'pond', 'stream', 'creek', 'waterfall'):
        return 'pool'
    if _has(blob, 'spa', 'hot tub'):
        return 'hottub'
    if _has(blob, 'fence') and 'gate' not in blob:
        return 'fence'
    if 'gate' in blob:
        return 'door'
    if _has(blob, 'shed', 'dog house'):
        return 'shed'
    if _has(blob, 'gazebo', 'pergola', 'arbor', 'trellis', 'shelter'):
        return 'pergola'
    if _has(blob, 'gravel', 'mulch', 'paver', 'patio', 'walkway', 'driveway',
            'stepping', 'ground cover', 'leach', 'swale', 'sandbox', 'transformer',
            'annual', 'perennial', 'raised bed', 'rain garden'):
        return 'slab'
    if _has(blob, 'deck'):
        return 'deck'
    if _has(blob, 'boulder') or (_word(blob, 'rock') and 'bed' not in blob):
        return 'rock'
    if _has(blob, 'propane', 'septic'):
        return 'tank'
    if _has(blob, 'play set', 'playset', 'swing set'):
        return 'pergola'
    if _has(blob, 'retaining', 'site wall', 'planter wall'):
        return 'site_wall'
    if _has(blob, 'mailbox', 'hydrant', 'bollard', 'flagpole', 'light pole'):
        return 'site_post'
    if _has(blob, 'shrub', 'hedge', 'bush', 'vine', 'flower pot', 'ornamental grass'):
        return 'shrub'
    return 'slab'


# ── meshes ────────────────────────────────────────────────────────────────────

def _layout(k, w, h, z, wall_h, blob, kw):
    t = 3.0 if min(w, h) > 24 else max(0.6, min(w, h) * 0.12)
    z1 = z + 2.4
    k.box(0, 0, w, t, z, z1, 'shape', CURB)
    k.box(0, h - t, w, h, z, z1, 'shape', CURB)
    k.box(0, 0, t, h, z, z1, 'shape', CURB_DK)
    k.box(w - t, 0, w, h, z, z1, 'shape', CURB_DK)


def _mark(k, w, h, z, wall_h, blob, kw):
    r = min(w, h) * 0.42
    k.cyl(w / 2, h / 2, r, z, z + 1.1, 'shape', MARK_LT, sides=10)
    k.box(w * 0.42, h * 0.15, w * 0.58, h * 0.72, z + 1.0, z + 1.7, 'shape', MARK)


def _tree(k, w, h, z, wall_h, blob, kw):
    reach = max(w, h)
    cx, cy = w / 2, h / 2
    trunk_h = reach * (1.15 if 'palm' in blob else 0.85)
    k.cyl(cx, cy, max(2.2, reach * 0.045), z, z + trunk_h, 'trunk', TRUNK, sides=6)
    if 'palm' in blob:
        k.cyl(cx, cy, reach * 0.22, z + trunk_h * 0.72, z + trunk_h * 0.82, 'tree', PLANT)
        for ang in (20, 110, 200, 290):
            _blade(k, cx, cy, z + trunk_h * 0.78, ang, reach * 0.34, reach * 0.08, 'tree', PLANT)
    elif _has(blob, 'evergreen', 'spruce', 'pine') or ' ev ' in f' {blob} ':
        k.cyl(cx, cy, reach * 0.28, z + trunk_h * 0.35, z + trunk_h * 0.7, 'tree', '#245c32')
        k.cyl(cx, cy, reach * 0.16, z + trunk_h * 0.65, z + trunk_h + reach * 0.2, 'tree', PLANT)
    else:
        k.cyl(cx, cy, reach * 0.36, z + trunk_h * 0.55, z + trunk_h * 0.95, 'tree', PLANT)
        k.cyl(cx, cy, reach * 0.2, z + trunk_h * 0.88, z + trunk_h * 1.12, 'tree', '#3e7a45')


def _hash01(*vals):
    """Stable [0, 1) from a few numbers (no RNG state)."""
    h = 2166136261
    for v in vals:
        h = ((h ^ (int(round(float(v) * 8.0)) & 0xFFFFFFFF)) * 16777619) & 0xFFFFFFFF
        h ^= h >> 13
    return (h & 0xFFFFFF) / float(0x1000000)


def lump(faces, corner, story, cx, cy, cz, r, hz, seed, mat, rgb, lon=11):
    """A rounded, organic foliage mass (ellipsoid dome with a jittered, lumpy surface):
    the fallback for plant fixtures where no plant asset renders (Classic / Quick 3D).
    The Foliage material gives it the leaf texture; DennGL replaces it with the real
    veg assets (scene3d plants)."""
    rings = ((-0.25, 0.80), (0.12, 1.0), (0.46, 0.93), (0.74, 0.70), (0.93, 0.38))
    pts = []
    for k, (zf, rf) in enumerate(rings):
        row = []
        for j in range(lon):
            a = 2 * math.pi * j / lon
            jit = 0.80 + 0.34 * _hash01(seed, k, j)
            rr = r * rf * jit
            x, y = corner(cx + rr * math.cos(a), cy + rr * math.sin(a))
            row.append((x, y, cz + hz * zf + hz * 0.06 * (jit - 1.0)))
        pts.append(row)
    ax, ay = corner(cx, cy)
    apex = (ax, ay, cz + hz * 1.0)
    for k in range(len(rings) - 1):
        for j in range(lon):
            j2 = (j + 1) % lon
            _add(faces, [pts[k][j], pts[k][j2], pts[k + 1][j2], pts[k + 1][j]], mat, story, rgb)
    top = pts[-1]
    for j in range(lon):
        _add(faces, [top[j], top[(j + 1) % lon], apex], mat, story, rgb)
    low = pts[0]
    _add(faces, [low[j] for j in reversed(range(lon))], mat, story, rgb)


_BUSH_GREENS = ('#2f6b3a', '#3e7a45', '#336e3c', '#44804a', '#2a6034')


def _one_bush(k, cx, cy, size, z):
    r = max(4.0, size * 0.42)
    seed = _hash01(cx, cy, size)
    k.cyl(cx, cy, r * 0.12, z, z + 5, 'shrub', TRUNK, sides=6)
    hz = max(14.0, r * 1.5)
    # one main mass and four smaller leaning lobes, each its own green
    lobes = [(0.0, 0.0, 1.0, 1.0)]
    for i in range(4):
        a = 2 * math.pi * (i + _hash01(seed, i)) / 4
        lobes.append((math.cos(a) * 0.52, math.sin(a) * 0.52,
                      0.62 + 0.18 * _hash01(seed, i, 7), 0.62 + 0.25 * _hash01(seed, i, 9)))
    for i, (ox, oy, rs, hs) in enumerate(lobes):
        lump(k.faces, k.corner, k.story, cx + ox * r, cy + oy * r, z + 3 + (0 if i == 0 else 1),
             r * rs * (0.62 if i else 0.86), hz * hs, seed * 97 + i, 'shrub',
             _BUSH_GREENS[(i + int(seed * 5)) % len(_BUSH_GREENS)])


def _shrub(k, w, h, z, wall_h, blob, kw):
    short, long = min(w, h), max(w, h)
    if long > short * 2.2:
        n = max(2, min(8, int(long / max(short, 18.0))))
        for i in range(n):
            t = (i + 0.5) / n
            if w >= h:
                _one_bush(k, w * t, h / 2, short, z)
            else:
                _one_bush(k, w / 2, h * t, short, z)
        return
    _one_bush(k, w / 2, h / 2, long, z)


def _blade(k, cx, cy, z0, ang_deg, length, width, mat, rgb):
    a = math.radians(ang_deg)
    ca, sa = math.cos(a), math.sin(a)
    px, py = -sa, ca
    hw = width / 2
    inner = max(1.5, width)
    pts = [
        (cx + ca * inner + px * hw, cy + sa * inner + py * hw),
        (cx + ca * inner - px * hw, cy + sa * inner - py * hw),
        (cx + ca * length - px * hw * 0.45, cy + sa * length - py * hw * 0.45),
        (cx + ca * length + px * hw * 0.45, cy + sa * length + py * hw * 0.45),
    ]
    k.poly(pts, z0, z0 + 0.55, mat, rgb)


def _steps(k, x0, x1, y0, y1, z, n, rise, along, mat=TREAD):
    """Steps climbing toward the low local coordinate (the UP end of the symbol)."""
    n = max(2, int(n))
    for i in range(n):
        hz = z + (n - i) * rise
        if along == 'y':
            a0 = y0 + (y1 - y0) * i / n
            a1 = y0 + (y1 - y0) * (i + 1) / n
            k.box(x0, a0, x1, a1, z, hz, 'stair', mat)
        else:
            a0 = x0 + (x1 - x0) * i / n
            a1 = x0 + (x1 - x0) * (i + 1) / n
            k.box(a0, y0, a1, y1, z, hz, 'stair', mat)
    return n * rise


def _rail(k, x, y0, y1, z, height, along='y'):
    k.box(x - 0.5, y0, x + 0.5, y0 + 1.1, z, z + height + 32, 'stair', RAIL)
    k.box(x - 0.5, y1 - 1.1, x + 0.5, y1, z, z + 36, 'stair', RAIL)
    if along == 'y':
        k.box(x - 0.35, y0, x + 0.35, y1, z + height + 30, z + height + 32.2, 'stair', WOOD_LT)
    else:
        k.box(y0, x - 0.35, y1, x + 0.35, z + height + 30, z + height + 32.2, 'stair', WOOD_LT)


def _stair_count(length, wall_h):
    rise = 7.5
    n = max(3, int(round(length / 10.0)))
    if rise * n > wall_h - 8:
        n = max(3, int((wall_h - 8) / rise))
    return min(18, n), rise


def _stair(k, w, h, z, wall_h, blob, kw):
    n, rise = _stair_count(h, wall_h)
    height = _steps(k, 0, w, 0, h, z, n, rise, 'y')
    _rail(k, w - 1.2, 0, h, z, height)


def _stair_l(k, w, h, z, wall_h, blob, kw):
    hw, hh = w * 0.5, h * 0.5
    n1, rise = _stair_count(h - hh, wall_h)
    h1 = _steps(k, 0, hw, hh, h, z, n1, rise, 'y')
    k.box(0, 0, hw, hh, z, z + h1, 'stair', WOOD_LT)
    n2, _r = _stair_count(w - hw, wall_h)
    _steps(k, hw, w, 0, hh, z + h1 - rise, n2, rise, 'x')
    _rail(k, 1.4, hh, h, z, h1)


def _stair_u(k, w, h, z, wall_h, blob, kw):
    lane = w * 0.42
    n1, rise = _stair_count(h * 0.72, wall_h)
    h1 = _steps(k, 0, lane, h * 0.28, h, z, n1, rise, 'y')
    k.box(0, 0, w, h * 0.3, z, z + h1, 'stair', WOOD_LT)
    n2, _r = _stair_count(h * 0.72, wall_h)
    _steps(k, w - lane, w, 0, h * 0.72, z + h1 - rise, n2, rise, 'y')


def _stair_spiral(k, w, h, z, wall_h, blob, kw):
    cx, cy = w / 2.0, h / 2.0
    r = min(w, h) * 0.46
    n, rise = _stair_count(min(w, h) * 1.4, wall_h)
    n = max(n, 10)
    k.cyl(cx, cy, max(1.6, r * 0.08), z, z + n * rise + 34, 'stair', RAIL, sides=6)
    for i in range(n):
        a0 = math.radians(-80 + i * 26)
        a1 = a0 + math.radians(22)
        inner = r * 0.18
        pts = []
        for rad, rr in ((a0, inner), (a0, r), (a1, r), (a1, inner)):
            pts.append((cx + rr * math.cos(rad), cy + rr * math.sin(rad)))
        k.poly(pts, z, z + (i + 1) * rise, 'stair', TREAD if i % 2 == 0 else WOOD_LT)
    k.cyl(cx, cy, r * 0.1, z + n * rise, z + n * rise + 30, 'stair', WOOD_LT, sides=6)


def _vehicle(k, w, h, z, wall_h, blob, kw):
    body = '#6e2a2a' if _word(blob, 'truck') else CAR
    k.box(w * 0.05, h * 0.08, w * 0.95, h * 0.92, z + 7, z + 20, 'vehicle', body)
    k.box(w * 0.22, h * 0.18, w * 0.78, h * 0.62, z + 20, z + 38, 'vehicle', body)
    k.box(w * 0.26, h * 0.22, w * 0.74, h * 0.58, z + 24, z + 36, 'vehicle', GLASS)
    k.box(w * 0.04, h * 0.42, w * 0.12, h * 0.5, z + 12, z + 16, 'vehicle', LAMP)
    k.box(w * 0.88, h * 0.42, w * 0.97, h * 0.5, z + 12, z + 15, 'vehicle', '#8a2a2a')
    rw = min(w, h) * 0.11
    axis = 'y' if w >= h else 'x'
    for fx in (0.2, 0.78):
        for fy in (0.16, 0.84):
            if axis == 'y':
                k.disc(w * fx, h * fy, z + rw + 1, rw, rw * 0.55, 'y', 'vehicle', WHEEL, sides=10)
                k.disc(w * fx, h * fy + rw * 0.15, z + rw + 1, rw * 0.4, rw * 0.2, 'y', 'vehicle', HUB, sides=8)
            else:
                k.disc(w * fx, h * fy, z + rw + 1, rw, rw * 0.55, 'x', 'vehicle', WHEEL, sides=10)
    k.box(w * 0.3, h * 0.02, w * 0.7, h * 0.08, z + 16, z + 18, 'vehicle', INK)


def _door(k, w, h, z, wall_h, blob, kw):
    if 'revolv' in blob:
        k.cyl(w / 2, h / 2, min(w, h) * 0.42, z, z + 84, 'furniture', GLASS, sides=12)
        k.cyl(w / 2, h / 2, min(w, h) * 0.08, z, z + 84, 'furniture', CHAR, sides=6)
        k.box(w * 0.08, h * 0.46, w * 0.92, h * 0.54, z, z + 84, 'furniture', GLASS_DK)
        return
    height = 80.0
    thick = 1.75
    if _has(blob, 'pet door', 'pet '):
        height = 14
        z = z + 6
        thick = min(1.2, w)
    leaf = int(kw.get('leaf') or (2 if _word(blob, 'double') else 1))
    slab_h = h if h > w * 0.8 and h < w * 1.4 else h
    # A square symbol is a swing. The slab stands on the hinge edge.
    swing = abs(w - h) < max(6.0, 0.25 * max(w, h)) and min(w, h) > 16
    if swing:
        y0 = 0.0
        y1 = h
        x0, x1 = 0.0, thick
        if leaf == 2:
            k.box(w - thick, y0, w, y1, z, z + height, 'furniture', WOOD)
    else:
        # Thin symbol: the footprint is the slab itself (bypass, barn, patio).
        y0, y1 = 0.0, h
        x0, x1 = 0.0, w
        height = 80.0 if h < 14 else min(84.0, wall_h - 2)
    k.box(x0, y0, x1 if not swing else x0 + thick, y1, z, z + height, 'furniture', WOOD)
    face = x0 + thick if swing else y0
    # Panels and a knob on the face the camera sees from the swing side.
    if swing:
        k.box(x0 + thick - 0.15, h * 0.12, x0 + thick + 0.35, h * 0.48, z + 8, z + 36, 'furniture', WOOD_DK)
        k.box(x0 + thick - 0.15, h * 0.55, x0 + thick + 0.35, h * 0.9, z + 42, z + 72, 'furniture', WOOD_DK)
        k.box(x0 + thick, h * 0.08, x0 + thick + 0.7, h * 0.14, z + 36, z + 38, 'furniture', BRASS)
        if _has(blob, 'french', 'storm', 'screen'):
            k.box(x0 + 0.3, h * 0.15, x0 + thick + 0.2, h * 0.85, z + 20, z + 74, 'furniture', GLASS)
    else:
        k.box(w * 0.12, -0.25, w * 0.88, 0.45, z + 8, z + 36, 'furniture', WOOD_DK)
        k.box(w * 0.12, -0.25, w * 0.88, 0.45, z + 42, z + 72, 'furniture', WOOD_DK)
        k.box(w * 0.85, -0.55, w * 0.93, 0.15, z + 36, z + 39, 'furniture', BRASS)
        if _has(blob, 'patio', 'french', 'glass'):
            k.box(w * 0.08, -0.2, w * 0.48, 0.5, z + 8, z + 74, 'furniture', GLASS)
            k.box(w * 0.52, -0.2, w * 0.92, 0.5, z + 8, z + 74, 'furniture', GLASS)


def _garage(k, w, h, z, wall_h, blob, kw):
    height = 84.0
    k.box(0, 0, w, h, z, z + height, 'furniture', WHITE)
    rows = 4
    for i in range(rows):
        z0 = z + 4 + i * (height - 8) / rows
        z1 = z0 + (height - 8) / rows - 1.2
        k.box(1.2, -0.35, w - 1.2, h * 0.55, z0, z1, 'furniture', '#e7e2d8')
    # UX1: an overhead door has no knob or lockset: a low lift bar on the bottom section only.
    k.box(w * 0.45, -0.7, w * 0.55, 0.15, z + 8.0, z + 9.0, 'furniture', '#5b6066')


def _window(k, w, h, z, wall_h, blob, kw):
    if _has(blob, 'round', 'octagon'):
        th = min(h, 6.0)
        y0 = (h - th) / 2.0
        r = min(w, h if h > 14 else w) * 0.42
        cz = z + 60
        k.disc(w / 2, y0, cz, r + 1.4, th, 'y', 'furniture', WHITE, sides=12)
        k.disc(w / 2, y0 - 0.15, cz, r, th * 0.7, 'y', 'furniture', GLASS, sides=12)
        return
    sill = z + (64 if _has(blob, 'clerestory', 'transom') else 36)
    head = sill + (18 if _has(blob, 'transom') else 48)
    if head > z + wall_h - 4:
        head = z + wall_h - 4
    th = min(h, 6.0)
    y0 = (h - th) / 2.0
    k.box(0, y0, w, y0 + th, sill - 1.5, head + 1.5, 'furniture', WHITE)
    k.box(1.2, y0 - 0.2, w - 1.2, y0 + th * 0.45, sill + 1, head - 1, 'furniture', GLASS)
    k.box(w * 0.47, y0 - 0.15, w * 0.53, y0 + th * 0.5, sill + 1, head - 1, 'furniture', WHITE)
    if not _has(blob, 'picture', 'fixed', 'awning'):
        k.box(1.2, y0 - 0.15, w - 1.2, y0 + th * 0.5, (sill + head) / 2 - 0.4,
              (sill + head) / 2 + 0.4, 'furniture', WHITE)


def _bay(k, w, h, z, wall_h, blob, kw):
    sill, head = z + 32, z + 78
    k.box(0, h * 0.35, w, h, sill, head, 'furniture', WHITE)
    k.box(w * 0.06, h * 0.05, w * 0.94, h * 0.4, sill + 2, head - 2, 'furniture', GLASS)
    k.box(w * 0.08, h * 0.4, w * 0.92, h * 0.95, sill - 2, sill + 2, 'furniture', WOOD)


def _skylight(k, w, h, z, wall_h, blob, kw):
    z0 = z + wall_h - 3
    k.box(0, 0, w, h, z0, z0 + 2.2, 'furniture', WHITE)
    k.box(1.2, 1.2, w - 1.2, h - 1.2, z0 + 1.4, z0 + 2.6, 'furniture', GLASS)
    if 'tunnel' in blob or 'sun ' in blob:
        k.cyl(w / 2, h / 2, min(w, h) * 0.28, z + wall_h - 18, z + wall_h - 2,
              'furniture', GLASS, sides=10)


def _glass_panel(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, max(h, 0.6), z + 4, z + 76, 'plumb', GLASS)
    k.box(0, 0, 1.2, max(h, 0.6), z + 4, z + 76, 'plumb', CHROME)
    if 'curtain' in blob:
        k.box(0, 0, w, max(h, 0.6), z + 72, z + 74, 'plumb', CHROME)
        k.box(0.4, 0, w - 0.4, max(h, 0.5), z + 8, z + 72, 'plumb', FABRIC_LT)


def _bed(k, w, h, z, wall_h, blob, kw):
    pillows = int(kw.get('pillows') or (1 if 'twin' in blob or 'hospital' in blob else 2))
    for x in (1.5, w - 3.4):
        for y in (h * 0.2, h - 4):
            k.box(x, y, x + 1.8, y + 1.8, z, z + 6, 'furniture', WOOD_DK)
    k.box(0.6, 3, w - 0.6, h - 0.6, z + 6, z + 9, 'furniture', WOOD)
    k.box(0, 0, w, 3.2, z, z + 42, 'furniture', WOOD_DK)
    k.box(1.4, 3.4, w - 1.4, h - 1, z + 9, z + 17, 'furniture', MATT)
    k.box(1.6, h * 0.42, w - 1.6, h - 1.2, z + 16.2, z + 18.4, 'furniture', BLANKET)
    pw = (w * 0.84) / max(1, pillows)
    for i in range(max(1, pillows)):
        k.box(w * 0.08 + i * pw, 3.6, w * 0.08 + (i + 1) * pw - 1.2, h * 0.2,
              z + 17, z + 22, 'furniture', PILLOW)


def _sofa(k, w, h, z, wall_h, blob, kw):
    seats = int(kw.get('seats') or 0)
    if seats <= 0:
        if _has(blob, 'love', 'settee') or '2' in blob:
            seats = 2
        elif w >= 100:
            seats = 4
        elif w >= 70:
            seats = 3
        else:
            seats = 2
    if _has(blob, 'sectional') and min(w, h) > 60:
        _sofa_run(k, 0, w, h * 0.42, h, z, max(2, seats - 1))
        _sofa_run(k, 0, w * 0.42, 0, h * 0.5, z, 2)
        return
    if 'chaise' in blob:
        k.box(0, h * 0.2, w * 0.16, h, z + 4, z + 22, 'furniture', FABRIC)
        k.box(w * 0.1, h * 0.15, w, h * 0.92, z + 4, z + 16, 'furniture', FABRIC_LT)
        k.box(w * 0.12, 0, w * 0.96, h * 0.28, z + 4, z + 28, 'furniture', FABRIC)
        k.box(w * 0.14, h * 0.3, w * 0.96, h * 0.88, z + 16, z + 20, 'furniture', CUSHION)
        return
    _sofa_run(k, 0, w, 0, h, z, seats)


def _sofa_run(k, x0, x1, y0, y1, z, seats):
    span_x = x1 - x0
    span_y = y1 - y0
    if span_x < 8 or span_y < 8:
        return
    k.box(x0 + 2, y0 + span_y * 0.28, x1 - 2, y1 - 1, z, z + 4, 'furniture', WOOD_DK)
    k.box(x0 + span_x * 0.08, y0 + span_y * 0.3, x1 - span_x * 0.08, y1 - 1.2,
          z + 4, z + 16, 'furniture', FABRIC)
    k.box(x0 + span_x * 0.06, y0, x1 - span_x * 0.06, y0 + span_y * 0.32,
          z + 4, z + 34, 'furniture', FABRIC)
    k.box(x0, y0 + span_y * 0.22, x0 + span_x * 0.1, y1 - 0.4, z + 4, z + 24, 'furniture', FABRIC_LT)
    k.box(x1 - span_x * 0.1, y0 + span_y * 0.22, x1, y1 - 0.4, z + 4, z + 24, 'furniture', FABRIC_LT)
    seats = max(1, min(4, seats))
    inner_x0 = x0 + span_x * 0.12
    inner_x1 = x1 - span_x * 0.12
    cw = (inner_x1 - inner_x0) / seats
    for i in range(seats):
        k.box(inner_x0 + i * cw + 0.6, y0 + span_y * 0.34,
              inner_x0 + (i + 1) * cw - 0.6, y1 - 1.6,
              z + 16, z + 21, 'furniture', CUSHION)


def _chair(k, w, h, z, wall_h, blob, kw):
    wood_seat = _has(blob, 'dining', 'stool', 'side chair')
    seat_c = WOOD_LT if wood_seat else FABRIC
    back_c = WOOD if wood_seat else FABRIC
    k.legs(w * 0.12, h * 0.28, w * 0.88, h * 0.92, z, z + 17, 'furniture', WOOD_DK, t=1.3, inset=0.4)
    k.box(w * 0.1, h * 0.3, w * 0.9, h * 0.92, z + 17, z + 19.5, 'furniture', seat_c)
    k.box(w * 0.12, 0, w * 0.88, h * 0.18, z + 17, z + 36, 'furniture', back_c)
    if not wood_seat:
        k.box(w * 0.16, h * 0.16, w * 0.84, h * 0.34, z + 24, z + 34, 'furniture', CUSHION)
    if _has(blob, 'arm', 'club', 'wing', 'recliner') or (w >= 28 and not wood_seat):
        k.box(0, h * 0.22, w * 0.14, h * 0.9, z + 17, z + 26, 'furniture', FABRIC_LT)
        k.box(w * 0.86, h * 0.22, w, h * 0.9, z + 17, z + 26, 'furniture', FABRIC_LT)
    if 'stool' in blob:
        k.cyl(w / 2, h / 2, min(w, h) * 0.32, z + 16, z + 19, 'furniture', WOOD_LT, sides=10)
        k.cyl(w / 2, h / 2, 1.3, z, z + 16, 'furniture', CHROME, sides=6)


def _bench(k, w, h, z, wall_h, blob, kw):
    k.legs(0, 0, w, h, z, z + 16, 'furniture', WOOD_DK, t=1.6, inset=1.2)
    k.box(0, h * 0.15, w, h, z + 16, z + 19, 'furniture', WOOD_LT)
    if 'weight' not in blob and 'piano' not in blob:
        k.box(0, 0, w, h * 0.28, z + 16, z + 32, 'furniture', FABRIC)


def _ottoman(k, w, h, z, wall_h, blob, kw):
    if _has(blob, 'round', 'pouf', 'bean'):
        k.cyl(w / 2, h / 2, min(w, h) * 0.46, z, z + 15, 'furniture', FABRIC, sides=10)
        k.cyl(w / 2, h / 2, min(w, h) * 0.36, z + 14, z + 17.5, 'furniture', CUSHION, sides=10)
    else:
        k.box(0, 0, w, h, z + 3, z + 16, 'furniture', FABRIC)
        k.box(1, 1, w - 1, h - 1, z + 15.2, z + 18, 'furniture', CUSHION)
        k.legs(0, 0, w, h, z, z + 3.2, 'furniture', WOOD_DK, t=1.4, inset=0.8)


def _table(k, w, h, z, wall_h, blob, kw):
    coffee = _has(blob, 'coffee', 'end table', 'side table', 'nesting')
    tall = 16.5 if coffee else (42 if _has(blob, 'bar', 'counter', 'pub') else 30)
    round_ = bool(kw.get('round_')) or _has(blob, 'round', 'oval', 'rnd')
    if round_:
        r = min(w, h) * 0.46
        k.cyl(w / 2, h / 2, r, z + tall - 1.4, z + tall, 'furniture', WOOD, sides=12)
        k.cyl(w / 2, h / 2, max(1.4, r * 0.12), z + 1, z + tall - 1.2, 'furniture', WOOD_DK, sides=8)
        k.cyl(w / 2, h / 2, r * 0.34, z, z + 1.3, 'furniture', WOOD_DK, sides=10)
    else:
        k.legs(0, 0, w, h, z, z + tall - 1.4, 'furniture', WOOD_DK)
        k.box(0, 0, w, h, z + tall - 1.4, z + tall, 'furniture', WOOD)
        if coffee:
            m = min(w, h) * 0.1
            k.box(m, m, w - m, h - m, z + tall - 0.3, z + tall + 0.5, 'furniture', GLASS)
    if _has(blob, 'dining') or int(kw.get('chairs') or 0) > 0:
        _table_chairs(k, w, h, z, 6 if '6' in blob else 4)


def _table_chairs(k, w, h, z, n):
    cw, cd = min(14.0, w * 0.28), min(14.0, h * 0.22)
    spots = []
    if n >= 6:
        spots = [(w * 0.28, 0), (w * 0.62, 0), (w * 0.28, h - cd), (w * 0.62, h - cd),
                 (0, h * 0.4), (w - cw, h * 0.4)]
    else:
        spots = [((w - cw) / 2, 0), ((w - cw) / 2, h - cd),
                 (0, (h - cw) / 2), (w - cd, (h - cw) / 2)]
    for x, y in spots:
        k.box(x, y, x + cw, y + cd, z, z + 17, 'furniture', WOOD)
        k.box(x + 0.6, y + 0.4, x + cw - 0.6, y + cd * 0.35, z + 17, z + 32, 'furniture', WOOD_LT)


def _desk(k, w, h, z, wall_h, blob, kw):
    if kw.get('shape') == 'l' or _has(blob, 'l shape'):
        k.box(0, 0, w, h * 0.42, z + 28.2, z + 30, 'furniture', WOOD)
        k.box(0, 0, w * 0.42, h, z + 28.2, z + 30, 'furniture', WOOD)
        k.legs(0, h * 0.4, w, h * 0.42 + 8, z, z + 28.2, 'furniture', WOOD_DK, t=1.6, inset=1)
        k.legs(0, 0, w * 0.42, h, z, z + 28, 'furniture', WOOD_DK, t=1.6, inset=1)
    else:
        k.legs(0, 0, w, h, z, z + 28.2, 'furniture', WOOD_DK)
        k.box(0, 0, w, h, z + 28.2, z + 30, 'furniture', WOOD)
        k.box(1, h * 0.72, w - 1, h * 0.92, z + 4, z + 26, 'furniture', WOOD_DK)
    k.box(w * 0.28, h * 0.08, w * 0.72, h * 0.22, z + 30, z + 44, 'furniture', BEZEL)
    k.box(w * 0.3, h * 0.02, w * 0.7, h * 0.12, z + 31.2, z + 42.5, 'appliance', SCREEN)


def _tv(k, w, h, z, wall_h, blob, kw):
    k.box(0, h * 0.28, w, h, z, z + 8, 'furniture', WOOD_DK)
    k.box(0.6, h * 0.32, w - 0.6, h - 0.4, z + 8, z + 18, 'furniture', WOOD)
    k.box(w * 0.15, h * 0.3, w * 0.48, h * 0.34, z + 10, z + 16, 'furniture', CAB_DK)
    k.box(w * 0.52, h * 0.3, w * 0.85, h * 0.34, z + 10, z + 16, 'furniture', CAB_DK)
    k.box(w * 0.08, 0.2, w * 0.92, h * 0.28, z + 18, z + 46, 'furniture', BEZEL)
    k.box(w * 0.11, -0.25, w * 0.89, 0.55, z + 20, z + 44, 'appliance', SCREEN)


def _case_drawers(k, w, h, z, height, n, mat=WOOD):
    k.legs(0, 0, w, h, z, z + 3.2, 'furniture', WOOD_DK, t=1.3, inset=0.6)
    k.box(0, 0.8, w, h, z + 3, z + height, 'furniture', mat)
    k.box(-0.2, 0.4, w + 0.2, h + 0.2, z + height, z + height + 1.2, 'furniture', WOOD_LT)
    gap = (height - 6) / max(1, n)
    for i in range(n):
        z0 = z + 4.2 + i * gap
        k.box(0.7, -0.25, w - 0.7, 0.85, z0, z0 + gap - 0.7, 'furniture', WOOD_LT)
        k.box(w / 2 - 0.45, -0.7, w / 2 + 0.45, -0.15, z0 + gap * 0.35, z0 + gap * 0.55,
              'furniture', BRASS)


def _nightstand(k, w, h, z, wall_h, blob, kw):
    _case_drawers(k, w, h, z, 24, 2)


def _dresser(k, w, h, z, wall_h, blob, kw):
    _case_drawers(k, w, h, z, 34, 3 if w < 50 else 4)


def _wardrobe(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0.6, w, h, z, z + 78, 'furniture', WOOD)
    k.box(0.5, -0.2, w * 0.49, 0.9, z + 2, z + 76, 'furniture', WOOD_LT)
    k.box(w * 0.51, -0.2, w - 0.5, 0.9, z + 2, z + 76, 'furniture', WOOD_LT)
    k.box(w * 0.42, -0.65, w * 0.46, 0.15, z + 36, z + 44, 'furniture', BRASS)
    k.box(w * 0.54, -0.65, w * 0.58, 0.15, z + 36, z + 44, 'furniture', BRASS)
    k.box(0, h * 0.2, w, h * 0.35, z + 44, z + 46, 'furniture', WOOD_DK)


def _bookcase(k, w, h, z, wall_h, blob, kw):
    height = 72 if 'tall' in blob or max(w, h) < 40 else 48
    k.box(0, h - 0.8, w, h, z, z + height, 'furniture', WOOD)
    k.box(0, 0, 1.1, h, z, z + height, 'furniture', WOOD)
    k.box(w - 1.1, 0, w, h, z, z + height, 'furniture', WOOD)
    shelves = 4 if height > 60 else 3
    colors = ('#8b3a3a', '#2a4a7a', '#c4a574', '#3e5c3a', '#d8d2c4')
    for i in range(shelves + 1):
        zz = z + 1 + i * ((height - 4) / shelves)
        k.box(0.4, 0.3, w - 0.4, h - 0.5, zz, zz + 0.8, 'furniture', WOOD_LT)
        if i == shelves:
            continue
        bw = (w - 3) / 4
        for b in range(4):
            bh = min(9.0, (height / shelves) - 2)
            k.box(1.3 + b * bw, 0.6, 1.3 + (b + 1) * bw - 0.5, h * 0.78,
                  zz + 0.8, zz + 0.8 + bh, 'furniture', colors[(i + b) % len(colors)])


def _fridge(k, w, h, z, wall_h, blob, kw):
    body_h = 70.0
    sbs = _has(blob, 'side by side', 'sbs', 'french') or w >= 34
    k.box(0.3, 0.8, w - 0.3, h, z + 3, z + body_h, 'appliance', WHITE)
    k.box(0.2, 0.4, w - 0.2, h, z, z + 3, 'appliance', KICK)
    if sbs:
        k.box(0.2, -0.15, w / 2 - 0.15, 1.15, z + 3.2, z + body_h - 0.4, 'appliance', WHITE)
        k.box(w / 2 + 0.15, -0.15, w - 0.2, 1.15, z + 3.2, z + body_h - 0.4, 'appliance', WHITE)
        k.box(w * 0.40, -0.55, w * 0.46, 0.15, z + 28, z + 52, 'appliance', HANDLE)
        k.box(w * 0.54, -0.55, w * 0.60, 0.15, z + 28, z + 52, 'appliance', HANDLE)
    else:
        k.box(0.25, -0.15, w - 0.25, 1.15, z + 46, z + body_h - 0.4, 'appliance', WHITE)
        k.box(0.25, -0.15, w - 0.25, 1.15, z + 3.2, z + 45.2, 'appliance', '#f7f5f0')
        k.box(w * 0.12, -0.55, w * 0.78, 0.1, z + 52, z + 54.2, 'appliance', HANDLE)
        k.box(w * 0.78, -0.55, w * 0.9, 0.15, z + 16, z + 34, 'appliance', HANDLE)
    k.box(0.4, h - 0.6, w - 0.4, h, z + body_h - 8, z + body_h, 'appliance', STEEL)


def _burners(k, w, h, z, cols, rows, y0, y1):
    for c in range(cols):
        for r in range(rows):
            cx = w * (c + 1) / (cols + 1)
            cy = y0 + (y1 - y0) * (r + 1) / (rows + 1)
            rad = min(w, h) * (0.09 if cols > 2 else 0.11)
            k.cyl(cx, cy, rad, z, z + 0.7, 'appliance', BURNER, sides=8)
            k.cyl(cx, cy, rad * 0.35, z + 0.6, z + 1.15, 'appliance', CHAR, sides=6)


def _range(k, w, h, z, wall_h, blob, kw):
    cols = 3 if (_has(blob, '6') or w >= 34) else 2
    if 'pro' in blob or w >= 46:
        cols = 4
    k.box(0, 0.4, w, h - 0.2, z, z + 34, 'appliance', STEEL)
    k.box(0.3, 0.6, w - 0.3, h - 0.6, z + 34, z + 35.6, 'appliance', INK)
    _burners(k, w, h * 0.78, z + 35.5, cols, 2, h * 0.12, h * 0.7)
    k.box(0, 0, w, 1.5, z + 34, z + 44, 'appliance', STEEL)
    ovens = 2 if _has(blob, 'double', 'dbl') else 1
    if ovens == 2:
        k.box(1.1, h - 1.3, w - 1.1, h + 0.25, z + 2, z + 15, 'appliance', INK)
        k.box(1.1, h - 1.3, w - 1.1, h + 0.25, z + 17, z + 31, 'appliance', INK)
        k.box(w * 0.2, h - 0.15, w * 0.8, h + 0.5, z + 15.2, z + 16.5, 'appliance', HANDLE)
    else:
        k.box(1.1, h - 1.35, w - 1.1, h + 0.25, z + 3, z + 26, 'appliance', INK)
        k.box(w * 0.2, h - 0.1, w * 0.8, h + 0.55, z + 26.2, z + 27.5, 'appliance', HANDLE)
        k.box(w * 0.15, h - 1.1, w * 0.85, h - 0.3, z + 27.6, z + 32.4, 'appliance', CHAR)


def _cooktop(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, h, z + 34.2, z + 35.8, 'appliance', STEEL)
    k.box(0.5, 0.5, w - 0.5, h - 0.5, z + 35.6, z + 36.6, 'appliance', INK)
    cols = 3 if w >= 34 else 2
    _burners(k, w, h, z + 36.4, cols, 2, 0, h)


def _hood(k, w, h, z, wall_h, blob, kw):
    z0 = z + max(56.0, wall_h - 32)
    z1 = z + wall_h - 4
    k.box(0, 0, w, h, z0, z0 + 8, 'appliance', STEEL)
    k.box(1.4, 1.2, w - 1.4, h - 1.2, z0 - 0.5, z0 + 0.7, 'appliance', CHAR)
    k.cyl(w / 2, h / 2, min(w, h) * 0.18, z0 + 0.4, z0 + 1.4, 'appliance', INK, sides=8)
    k.box(w * 0.32, h * 0.22, w * 0.68, h * 0.72, z0 + 7.5, z1, 'appliance', STEEL)
    k.box(w * 0.4, h * 0.3, w * 0.6, h * 0.62, z1 - 0.4, z1 + 1.2, 'appliance', PIPE)


def _microwave(k, w, h, z, wall_h, blob, kw):
    z0 = z + (54 if _has(blob, 'over', 'otr', 'above') else 36)
    k.box(0, 0.4, w, h, z0, z0 + 15, 'appliance', INK)
    k.box(0.5, -0.2, w * 0.7, 0.7, z0 + 1.2, z0 + 13.6, 'appliance', SCREEN)
    k.box(w * 0.74, -0.15, w - 0.35, 0.65, z0 + 1.2, z0 + 13.6, 'appliance', CHAR)
    k.box(w * 0.6, -0.6, w * 0.68, 0.1, z0 + 4, z0 + 11, 'appliance', HANDLE)


def _oven(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0.4, w, h, z, z + 72, 'appliance', STEEL)
    k.box(0.8, -0.2, w - 0.8, 1.15, z + 6, z + 30, 'appliance', INK)
    k.box(0.8, -0.2, w - 0.8, 1.15, z + 36, z + 64, 'appliance', INK)
    k.box(w * 0.2, -0.6, w * 0.8, 0.15, z + 30.4, z + 31.8, 'appliance', HANDLE)
    k.box(w * 0.2, -0.6, w * 0.8, 0.15, z + 64.4, z + 65.8, 'appliance', HANDLE)
    k.box(w * 0.15, 0.2, w * 0.85, h * 0.8, z + 66, z + 70, 'appliance', CHAR)


def _dishwasher(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0.5, w, h, z, z + 34, 'appliance', STEEL)
    k.box(0.4, -0.15, w - 0.4, 1.0, z + 2, z + 30, 'appliance', '#d5dbdf')
    k.box(0.6, -0.2, w - 0.6, 0.7, z + 30, z + 33.4, 'appliance', CHAR)
    k.box(w * 0.2, -0.55, w * 0.8, 0.1, z + 27.5, z + 28.8, 'appliance', HANDLE)
    k.box(0, 0, w, h, z, z + 3.2, 'appliance', KICK)


def _laundry(k, w, h, z, wall_h, blob, kw):
    dryer = _word(blob, 'dryer') and 'washer' not in blob
    stacked = 'stack' in blob
    body = '#e7e4de' if dryer else WHITE
    height = 72.0 if stacked else 36.0
    k.box(0, 0.6, w, h, z, z + height, 'appliance', body)
    k.box(0, 0, w, h, z, z + 2.4, 'appliance', KICK)
    k.box(0.4, -0.1, w - 0.4, 0.5, z + height - 6, z + height - 1.2, 'appliance', CHAR)
    if stacked:
        for cz in (z + 18, z + 50):
            k.disc(w * 0.48, -1.1, cz, min(w, 28) * 0.28, 1.15, 'y', 'appliance', INK, sides=12)
            k.disc(w * 0.48, -1.25, cz, min(w, 28) * 0.14, 0.45, 'y', 'appliance', GLASS, sides=10)
    elif 'top' in blob and 'front' not in blob:
        k.box(1.2, 1.2, w - 1.2, h - 1.2, z + height - 1.2, z + height + 0.6, 'appliance', STEEL)
        k.cyl(w / 2, h / 2, min(w, h) * 0.32, z + height - 0.4, z + height + 1.1,
              'appliance', INK, sides=10)
    else:
        k.disc(w * 0.48, -1.1, z + 18, min(w, h) * 0.28, 1.15, 'y', 'appliance', INK, sides=12)
        k.disc(w * 0.48, -1.25, z + 18, min(w, h) * 0.16, 0.5, 'y', 'appliance', GLASS, sides=10)
        k.box(w * 0.72, -0.45, w * 0.88, 0.15, z + 16, z + 20, 'appliance', HANDLE)


def _toilet(k, w, h, z, wall_h, blob, kw):
    tankless = _has(blob, 'tankless', 'wall hung', 'wall mounted')
    if not tankless:
        k.box(w * 0.16, 0, w * 0.84, h * 0.32, z, z + 30, 'plumb', PORC)
        k.box(w * 0.28, h * 0.26, w * 0.72, h * 0.4, z + 14, z + 18, 'plumb', PORC)
        k.box(w * 0.38, 0.4, w * 0.62, h * 0.14, z + 22, z + 24.2, 'plumb', CHROME)
    else:
        k.box(w * 0.3, 0, w * 0.7, h * 0.08, z + 14, z + 22, 'plumb', CHROME)
    r = min(w * 0.42, h * 0.28)
    k.cyl(w / 2, h * 0.66, r, z, z + 15.5, 'plumb', PORC, sides=10)
    k.cyl(w / 2, h * 0.66, r * 0.82, z + 15.2, z + 17.4, 'plumb', SEAT, sides=10)
    k.cyl(w / 2, h * 0.6, r * 0.72, z + 17.2, z + 18.6, 'plumb', PORC, sides=10)
    k.cyl(w / 2, h * 0.66, r * 0.28, z + 8, z + 14.6, 'plumb', WATER, sides=8)


def _bidet(k, w, h, z, wall_h, blob, kw):
    r = min(w, h) * 0.36
    k.cyl(w / 2, h * 0.58, r, z, z + 15, 'plumb', PORC, sides=10)
    k.cyl(w / 2, h * 0.58, r * 0.7, z + 14.2, z + 16.2, 'plumb', SEAT, sides=10)
    k.box(w * 0.4, h * 0.15, w * 0.6, h * 0.28, z + 12, z + 16, 'plumb', CHROME)


def _tub(k, w, h, z, wall_h, blob, kw):
    t = max(1.8, min(w, h) * 0.08)
    k.box(0, 0, w, h, z, z + 14, 'plumb', PORC)
    k.box(0, 0, w, t, z + 12, z + 18, 'plumb', PORC)
    k.box(0, h - t, w, h, z + 12, z + 18, 'plumb', PORC)
    k.box(0, 0, t, h, z + 12, z + 18, 'plumb', PORC)
    k.box(w - t, 0, w, h, z + 12, z + 18, 'plumb', PORC)
    k.box(t + 0.4, t + 0.4, w - t - 0.4, h - t - 0.4, z + 8, z + 14.2, 'plumb', WATER)
    k.cyl(w * 0.5, max(t + 1, h * 0.12), 0.55, z + 18, z + 26, 'plumb', CHROME, sides=6)
    k.box(w * 0.32, h * 0.05, w * 0.68, h * 0.16, z + 24.4, z + 25.8, 'plumb', CHROME)
    k.cyl(w * 0.5, h * 0.84, 0.7, z + 14, z + 15.1, 'plumb', CHROME, sides=8)


def _hottub(k, w, h, z, wall_h, blob, kw):
    r = min(w, h) * 0.46
    k.cyl(w / 2, h / 2, r, z, z + 34, 'plumb', WOOD, sides=12)
    k.cyl(w / 2, h / 2, r * 0.86, z + 28, z + 33, 'plumb', WATER, sides=12)
    k.cyl(w / 2, h / 2, r * 0.9, z + 32.5, z + 35, 'plumb', CAB, sides=12)


def _shower(k, w, h, z, wall_h, blob, kw):
    height = min(78.0, wall_h - 6)
    k.box(0, 0, w, h, z, z + 4.5, 'plumb', PORC)
    k.box(2, 2, w - 2, h - 2, z + 2, z + 4.2, 'plumb', '#d5e0e6')
    corner = 'corner' in blob
    k.box(0, 0, 0.55, h, z + 4, z + height, 'plumb', GLASS)
    k.box(0, 0, w, 0.55, z + 4, z + height, 'plumb', GLASS)
    if not corner:
        k.box(w - 0.55, 0, w, h, z + 4, z + height, 'plumb', GLASS)
    k.box(w * 0.15, h - 0.55, w * 0.92, h, z + 4, z + height - 2, 'plumb', GLASS)
    k.box(w * 0.08, h - 1.3, w * 0.94, h - 0.3, z + 2, z + 5.5, 'plumb', PORC)
    k.box(w * 0.72, -0.4, w * 0.8, 0.3, z + 36, z + 48, 'plumb', CHROME)
    k.cyl(w * 0.35, h * 0.16, 1.1, z + height - 10, z + height - 6, 'plumb', CHROME, sides=8)
    k.box(w * 0.2, h * 0.08, w * 0.5, h * 0.2, z + height - 6, z + height - 4.6, 'plumb', CHROME)
    k.cyl(w * 0.5, h * 0.55, 1.3, z + 4.2, z + 5.4, 'plumb', CHROME, sides=8)


def _sink(k, w, h, z, wall_h, blob, kw):
    bowls = int(kw.get('bowls') or (2 if (_has(blob, 'double') or w >= 42) else 1))
    bath = _has(blob, 'vanity', 'lav', 'bath')
    cab = CAB if bath or 'vanity' in blob else WOOD
    top = COUNTER if bath else STEEL
    basin = '#d5dde3' if bath else '#b7c0c6'
    k.box(0, 1.2, w, h, z + 4, z + 32, 'cabinet', cab)
    k.box(0.4, 0, w - 0.4, 1.3, z, z + 4, 'cabinet', KICK)
    if not bath and bowls == 1 and w > 20:
        k.box(w * 0.15, 0.3, w * 0.85, h * 0.55, z + 18, z + 32, 'cabinet', CAB_DK)
    k.box(-0.3, 0.2, w + 0.3, h + 0.2, z + 32, z + 33.6, 'cabinet', top)
    if 'farm' in blob:
        k.box(w * 0.08, -1.2, w * 0.92, h * 0.72, z + 28, z + 33.2, 'plumb', PORC)
        k.box(w * 0.16, 0.4, w * 0.84, h * 0.62, z + 30.5, z + 32.4, 'plumb', WATER)
    else:
        _basins(k, w, h, z + 31.2, bowls, basin)
    k.cyl(w * (0.5 if bowls == 1 else 0.28), h * 0.22, 0.45, z + 33.6, z + 39, 'plumb', CHROME, sides=6)
    k.box(w * (0.38 if bowls == 1 else 0.18), h * 0.14, w * (0.62 if bowls == 1 else 0.4),
          h * 0.26, z + 37.6, z + 38.8, 'plumb', CHROME)
    if bowls == 2:
        k.cyl(w * 0.72, h * 0.22, 0.45, z + 33.6, z + 39, 'plumb', CHROME, sides=6)


def _basins(k, w, h, z0, bowls, color):
    if bowls == 2:
        spans = ((w * 0.08, w * 0.46), (w * 0.54, w * 0.92))
    else:
        spans = ((w * 0.18, w * 0.82),)
    for x0, x1 in spans:
        k.box(x0, h * 0.22, x1, h * 0.82, z0, z0 + 1.6, 'plumb', color)
        k.box(x0 + 0.8, h * 0.3, x1 - 0.8, h * 0.74, z0 + 0.4, z0 + 2.4, 'plumb', WATER)
        k.cyl((x0 + x1) / 2, h * 0.55, 0.45, z0 + 1.5, z0 + 2.2, 'plumb', CHROME, sides=6)


def _cabinet(k, w, h, z, wall_h, blob, kw):
    dashed = bool(kw.get('dashed'))
    wall = dashed or _has(blob, 'wall cab', 'wall cabinet', 'upper cab', 'over fridge',
                          'over range', 'wall microwave')
    drawers = int(kw.get('drawers') or (3 if 'drawer' in blob else 0))
    doors = int(kw.get('doors') or (1 if w < 21 else 2))
    if _has(blob, 'pantry', 'utility', 'broom', 'oven cab', 'tall'):
        _wardrobe(k, w, h, z, wall_h, blob, kw)
        return
    if wall:
        z0 = z + 54
        z1 = z + min(wall_h - 4, 54 + 36)
        if z1 - z0 < 12:
            z1 = z0 + 30
        k.box(0, 0, w, h, z0, z1, 'cabinet', CAB)
        _door_faces(k, w, 0, z0 + 0.6, z1 - 0.4, doors, CAB_DK)
        return
    k.box(0, 1.0, w, h, z + 4, z + 32.2, 'cabinet', CAB)
    k.box(0.3, 0, w - 0.3, 1.15, z, z + 4, 'cabinet', KICK)
    k.box(-0.2, 0.3, w + 0.2, h + 0.15, z + 32.2, z + 33.8, 'cabinet', COUNTER)
    if drawers and 'door' not in blob:
        gap = 26 / max(1, drawers)
        for i in range(drawers):
            z0 = z + 5 + i * gap
            k.box(0.6, -0.2, w - 0.6, 0.9, z0, z0 + gap - 0.6, 'cabinet', CAB_DK)
            k.box(w / 2 - 0.4, -0.55, w / 2 + 0.4, -0.1, z0 + gap * 0.3, z0 + gap * 0.5,
                  'cabinet', BRASS)
    else:
        _door_faces(k, w, 0, z + 5, z + 31, doors, CAB_DK)
    if 'island' in blob:
        k.box(-1.5, -1.5, w + 1.5, h + 1.5, z + 33.6, z + 35.2, 'cabinet', COUNTER)


def _door_faces(k, w, y, z0, z1, doors, rgb):
    doors = 1 if doors <= 1 or w < 16 else 2
    if doors == 1:
        k.box(0.4, y - 0.2, w - 0.4, y + 0.7, z0, z1, 'cabinet', rgb)
        k.box(w * 0.78, y - 0.55, w * 0.86, y + 0.05, (z0 + z1) / 2 - 2, (z0 + z1) / 2 + 2,
              'cabinet', BRASS)
    else:
        k.box(0.4, y - 0.2, w / 2 - 0.15, y + 0.7, z0, z1, 'cabinet', rgb)
        k.box(w / 2 + 0.15, y - 0.2, w - 0.4, y + 0.7, z0, z1, 'cabinet', rgb)
        k.box(w * 0.42, y - 0.55, w * 0.46, y + 0.05, (z0 + z1) / 2 - 2, (z0 + z1) / 2 + 2,
              'cabinet', BRASS)
        k.box(w * 0.54, y - 0.55, w * 0.58, y + 0.05, (z0 + z1) / 2 - 2, (z0 + z1) / 2 + 2,
              'cabinet', BRASS)


def _corner_cab(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, h * 0.5, z, z + 34, 'cabinet', CAB)
    k.box(0, h * 0.5, w * 0.5, h, z, z + 34, 'cabinet', CAB)
    k.box(0, 0, w, h * 0.5, z + 32.4, z + 34, 'cabinet', COUNTER)
    k.box(0, h * 0.5, w * 0.5, h, z + 32.4, z + 34, 'cabinet', COUNTER)
    k.box(w * 0.15, -0.2, w * 0.7, 0.8, z + 6, z + 30, 'cabinet', CAB_DK)


def _appliance_box(k, w, h, z, wall_h, blob, kw):
    """Counter appliances that share one plan stamp. Each one has its own mass."""
    if _has(blob, 'chest'):
        k.box(0, 0, w, h, z + 1, z + 28, 'appliance', WHITE)
        k.box(1.2, 1.2, w - 1.2, h - 1.2, z + 6, z + 24, 'appliance', STEEL_DK)
        k.box(0.8, 0.8, w - 0.8, h - 0.8, z + 26.4, z + 30.2, 'appliance', STEEL)
        k.box(w * 0.38, h * 0.4, w * 0.62, h * 0.58, z + 29.6, z + 31.2, 'appliance', HANDLE)
        return
    if _has(blob, 'warming') or (_has(blob, 'drawer') and 'freezer' not in blob):
        k.box(0, 0.3, w, h, z + 6, z + 16, 'appliance', STEEL)
        k.box(0.5, -0.2, w - 0.5, 0.85, z + 7, z + 14.5, 'appliance', STEEL_DK)
        k.box(w * 0.38, -0.55, w * 0.62, 0.1, z + 9.2, z + 11.2, 'appliance', HANDLE)
        return
    if _has(blob, 'wine', 'beverage'):
        k.box(0, 0.5, w, h, z, z + 34, 'appliance', STEEL)
        k.box(1.0, -0.2, w - 1.0, 0.9, z + 3, z + 31, 'appliance', GLASS_DK)
        k.box(w * 0.35, -0.55, w * 0.65, 0.15, z + 16, z + 18, 'appliance', HANDLE)
        for i in range(3):
            k.box(2.0, h * 0.28, w - 2.0, h * 0.72, z + 6 + i * 8, z + 7.1 + i * 8, 'appliance', WOOD)
        return
    if _has(blob, 'upright') or (_has(blob, 'freezer') and 'chest' not in blob):
        k.box(0.3, 0.6, w - 0.3, h, z + 2, z + 70, 'appliance', WHITE)
        k.box(0.8, -0.15, w - 0.8, 0.9, z + 4, z + 66, 'appliance', STEEL_DK)
        k.box(w * 0.42, -0.6, w * 0.5, 0.15, z + 32, z + 40, 'appliance', HANDLE)
        return
    if _has(blob, 'coffee'):
        k.box(0, 0.3, w, h, z + 8, z + 22, 'appliance', STEEL)
        k.box(w * 0.12, -0.2, w * 0.68, 0.7, z + 12, z + 20, 'appliance', SCREEN)
        k.cyl(w * 0.8, h * 0.45, min(w, h) * 0.12, z + 10, z + 16, 'appliance', CHAR, sides=8)
        return
    k.box(0, 0.4, w, h, z, z + 34, 'appliance', STEEL)
    k.box(0.6, -0.15, w - 0.6, 0.9, z + 3, z + 30, 'appliance', STEEL_DK)
    k.box(w * 0.35, -0.55, w * 0.65, 0.1, z + 16, z + 18, 'appliance', HANDLE)
    if _has(blob, 'ice'):
        k.box(w * 0.18, h * 0.35, w * 0.82, h * 0.72, z + 32.2, z + 34.6, 'appliance', GLASS)


def _light(k, w, h, z, wall_h, blob, kw):
    if _word(blob, 'sconce') or 'wall' in blob and 'ceiling' not in blob:
        _sconce(k, w, h, z, wall_h, blob, kw)
        return
    if _has(blob, 'floor lamp', 'floorlamp'):
        k.cyl(w / 2, h / 2, max(2.4, min(w, h) * 0.18), z, z + 1.2, 'appliance', CHAR, sides=8)
        k.cyl(w / 2, h / 2, 0.45, z + 1, z + 58, 'appliance', CHAR, sides=6)
        k.cyl(w / 2, h / 2, min(w, h) * 0.32, z + 52, z + 60, 'appliance', SHADE, sides=10)
        k.cyl(w / 2, h / 2, min(w, h) * 0.12, z + 56, z + 58, 'appliance', LAMP, sides=8)
        return
    cz = z + wall_h - 2
    r = min(w, h) * 0.36
    k.cyl(w / 2, h / 2, 1.1, cz - 1.2, cz, 'appliance', CHROME, sides=6)
    k.cyl(w / 2, h / 2, r, cz - 4.5, cz - 1, 'appliance', SHADE, sides=10)
    k.cyl(w / 2, h / 2, r * 0.35, cz - 3.6, cz - 2.2, 'appliance', LAMP, sides=8)


def _sconce(k, w, h, z, wall_h, blob, kw):
    zc = z + 62
    k.box(0, h * 0.2, 0.5, h * 0.8, zc - 3, zc + 3, 'appliance', CHROME)
    k.cyl(min(w, h) * 0.4, h / 2, min(w, h) * 0.28, zc - 2.5, zc + 2.2, 'appliance', SHADE, sides=8)
    k.cyl(min(w, h) * 0.35, h / 2, min(w, h) * 0.1, zc - 1, zc + 1, 'appliance', LAMP, sides=6)


def _recessed(k, w, h, z, wall_h, blob, kw):
    cz = z + wall_h - 1.0
    r = min(min(w, h) * 0.32, 4.5)
    k.cyl(w / 2, h / 2, r, cz - 0.4, cz + 0.6, 'appliance', CHAR, sides=10)
    k.cyl(w / 2, h / 2, r * 0.62, cz - 1.3, cz, 'appliance', LAMP, sides=8)


def _fan(k, w, h, z, wall_h, blob, kw):
    cx, cy = w / 2, h / 2
    cz = z + wall_h
    k.cyl(cx, cy, 2.2, cz - 1.6, cz - 0.2, 'appliance', CHROME, sides=8)
    k.box(cx - 0.4, cy - 0.4, cx + 0.4, cy + 0.4, cz - 12, cz - 1.4, 'appliance', CHAR)
    k.cyl(cx, cy, 2.4, cz - 13.2, cz - 11.4, 'appliance', CHAR, sides=8)
    length = min(w, h) * 0.42
    for ang in (15, 105, 195, 285):
        _blade(k, cx, cy, cz - 12.4, ang, length, min(w, h) * 0.1, 'appliance', WOOD_LT)
    k.cyl(cx, cy, 2.6, cz - 16, cz - 13.2, 'appliance', SHADE, sides=8)
    k.cyl(cx, cy, 1.2, cz - 15.2, cz - 14, 'appliance', LAMP, sides=6)


def _track(k, w, h, z, wall_h, blob, kw):
    cz = z + wall_h - 1
    k.box(0, h * 0.35, w, h * 0.65, cz - 1.2, cz, 'appliance', CHAR)
    n = max(2, min(6, int(w / 12)))
    for i in range(n):
        cx = w * (i + 0.5) / n
        k.box(cx - 0.5, h * 0.4, cx + 0.5, h * 0.6, cz - 4, cz - 1, 'appliance', CHAR)
        k.cyl(cx, h / 2, min(2.2, h * 0.3), cz - 6.2, cz - 3.6, 'appliance', SHADE, sides=8)
        k.cyl(cx, h / 2, 0.8, cz - 5.4, cz - 4.4, 'appliance', LAMP, sides=6)


def _plate(k, w, h, zmid, z, face, accent):
    pw = min(2.85, w * 0.7)
    pd = min(0.55, h * 0.4)
    ph = min(4.6, max(3.2, h))
    x0 = (w - pw) / 2
    y0 = (h - pd) / 2
    k.box(x0, y0, x0 + pw, y0 + pd, z + zmid - ph / 2, z + zmid + ph / 2, 'appliance', face)
    return x0, y0, pw, pd, ph


def _outlet(k, w, h, z, wall_h, blob, kw):
    if _has(blob, 'floor', 'floorbox', 'floor box'):
        k.cyl(w / 2, h / 2, min(w, h) * 0.28, z, z + 0.8, 'appliance', CHAR, sides=8)
        k.box(w * 0.35, h * 0.4, w * 0.65, h * 0.48, z + 0.7, z + 1.2, 'appliance', INK)
        return
    zmid = 18 if 'ceiling' not in blob else wall_h - 6
    x0, y0, pw, pd, ph = _plate(k, w, h, zmid, z, PLATE, INK)
    slot = INK if 'gfci' not in blob and '220' not in blob and '240' not in blob else '#c4554a'
    k.box(x0 + pw * 0.3, y0 - 0.25, x0 + pw * 0.46, y0 + 0.12,
          z + zmid - 0.7, z + zmid + 0.5, 'appliance', slot)
    k.box(x0 + pw * 0.54, y0 - 0.25, x0 + pw * 0.7, y0 + 0.12,
          z + zmid - 0.7, z + zmid + 0.5, 'appliance', slot)
    if _has(blob, 'gfci', 'afci', 'usb'):
        k.box(x0 + pw * 0.3, y0 - 0.2, x0 + pw * 0.7, y0 + 0.1,
              z + zmid - ph * 0.38, z + zmid - ph * 0.22, 'appliance', '#d8dce0')


def _switch(k, w, h, z, wall_h, blob, kw):
    x0, y0, pw, pd, ph = _plate(k, w, h, 48, z, PLATE, ROCKER)
    n = 3 if '3' in blob and 'way' in blob else (2 if 'dimmer' not in blob and 'double' in blob else 1)
    if 'dimmer' in blob:
        k.box(x0 + pw * 0.38, y0 - 0.3, x0 + pw * 0.62, y0 + 0.15,
              z + 48 - 1.1, z + 48 + 1.1, 'appliance', ROCKER)
        k.box(x0 + pw * 0.42, y0 - 0.15, x0 + pw * 0.58, y0 + 0.05,
              z + 46, z + 50, 'appliance', BRASS)
        return
    for i in range(n):
        xx = x0 + pw * (i + 1) / (n + 1)
        k.box(xx - 0.28, y0 - 0.3, xx + 0.28, y0 + 0.12,
              z + 46.6, z + 49.4, 'appliance', ROCKER)


def _panel(k, w, h, z, wall_h, blob, kw):
    pw = min(w, 16)
    pd = min(h, 5)
    x0 = (w - pw) / 2
    y0 = (h - pd) / 2
    k.box(x0, y0, x0 + pw, y0 + pd, z + 40, z + 74, 'appliance', PANEL)
    k.box(x0 + 0.4, y0 - 0.25, x0 + pw - 0.4, y0 + 0.4, z + 42, z + 72, 'appliance', '#eef0f2')
    for i in range(6):
        zz = z + 46 + i * 4
        k.box(x0 + 1.2, y0 - 0.45, x0 + pw - 1.2, y0 - 0.05, zz, zz + 1.3, 'appliance', CHAR)
    k.box(x0 + pw * 0.75, y0 - 0.7, x0 + pw * 0.82, y0 - 0.15, z + 54, z + 58, 'appliance', BRASS)


def _detector(k, w, h, z, wall_h, blob, kw):
    cz = z + wall_h - 1.2
    r = min(min(w, h) * 0.32, 3.2)
    k.cyl(w / 2, h / 2, r, cz - 1.1, cz, 'appliance', WHITE, sides=10)
    color = '#c4554a' if (_word(blob, 'co') or 'carbon' in blob) else CHAR
    k.cyl(w / 2, h / 2, r * 0.45, cz - 1.4, cz - 0.7, 'appliance', color, sides=8)


def _thermostat(k, w, h, z, wall_h, blob, kw):
    pw, ph, pd = min(w, 3.2), min(4.4, max(h, 3)), min(h, 0.7)
    # ph is the vertical size; plan depth is pd. The symbol may be 5 x 7.
    x0 = (w - min(w * 0.8, 3.4)) / 2
    y0 = (h - min(h * 0.45, 0.8)) / 2
    ww = min(w * 0.8, 3.4)
    dd = min(h * 0.45, 0.8)
    k.box(x0, y0, x0 + ww, y0 + dd, z + 54, z + 58.6, 'appliance', PLATE)
    k.box(x0 + ww * 0.15, y0 - 0.2, x0 + ww * 0.85, y0 + dd * 0.4,
          z + 55.6, z + 57.6, 'appliance', SCREEN)


def _water_heater(k, w, h, z, wall_h, blob, kw):
    if _has(blob, 'tankless', 'tank less'):
        k.box(0, 0, w, min(h, 8), z + 42, z + 68, 'plumb', STEEL)
        k.box(w * 0.15, -0.3, w * 0.85, min(h, 8) * 0.4, z + 48, z + 62, 'plumb', CHAR)
        k.cyl(w * 0.3, min(h, 8) * 0.2, 0.5, z + 68, z + 76, 'plumb', PIPE, sides=6)
        k.cyl(w * 0.7, min(h, 8) * 0.2, 0.5, z + 68, z + 76, 'plumb', PIPE, sides=6)
        return
    r = min(w, h) * 0.42
    k.cyl(w / 2, h / 2, r, z, z + 58, 'plumb', WHITE, sides=12)
    k.cyl(w / 2, h / 2, r * 0.55, z + 58, z + 62, 'plumb', STEEL, sides=10)
    k.cyl(w * 0.4, h * 0.4, 0.55, z + 62, z + 74, 'plumb', PIPE, sides=6)
    k.cyl(w * 0.62, h * 0.4, 0.55, z + 62, z + 70, 'plumb', '#c4554a', sides=6)
    k.box(w * 0.3, h * 0.15, w * 0.7, h * 0.42, z + 24, z + 32, 'plumb', STEEL)


def _furnace(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, h, z, z + 58, 'appliance', STEEL)
    k.box(w * 0.1, -0.25, w * 0.9, h * 0.35, z + 8, z + 40, 'appliance', STEEL_DK)
    k.box(w * 0.15, -0.45, w * 0.4, 0.2, z + 44, z + 50, 'appliance', CHAR)
    k.cyl(w * 0.75, h * 0.3, 1.3, z + 58, z + min(wall_h - 2, 90), 'appliance', PIPE, sides=8)


def _condenser(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, h, z, z + 28, 'appliance', STEEL)
    k.cyl(w / 2, h / 2, min(w, h) * 0.32, z + 26, z + 30, 'appliance', CHAR, sides=12)
    k.cyl(w / 2, h / 2, min(w, h) * 0.1, z + 29.2, z + 31.2, 'appliance', STEEL_DK, sides=8)
    k.box(1, -0.3, w - 1, 0.5, z + 6, z + 22, 'appliance', GRILLE)
    k.box(w * 0.15, h - 0.4, w * 0.85, h + 0.3, z + 6, z + 22, 'appliance', GRILLE)


def _baseboard(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, h, z, z + 8, 'appliance', WHITE)
    k.box(0.4, 0.2, w - 0.4, h * 0.7, z + 1.2, z + 6.4, 'appliance', GRILLE)


def _register(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, h, z, z + 0.7, 'appliance', GRILLE)
    n = max(3, min(6, int(max(w, h) / 4)))
    for i in range(n):
        t = (i + 0.35) / n
        if w >= h:
            k.box(w * t, 0.3, w * t + 0.35, h - 0.3, z + 0.55, z + 1.15, 'appliance', SLAT)
        else:
            k.box(0.3, h * t, w - 0.3, h * t + 0.35, z + 0.55, z + 1.15, 'appliance', SLAT)


def _diffuser(k, w, h, z, wall_h, blob, kw):
    z0 = z + wall_h - 1.4
    if _has(blob, 'round', 'rnd'):
        k.cyl(w / 2, h / 2, min(w, h) * 0.4, z0, z0 + 1.1, 'appliance', WHITE, sides=12)
        k.cyl(w / 2, h / 2, min(w, h) * 0.16, z0 - 0.4, z0 + 0.5, 'appliance', CHAR, sides=8)
        return
    k.box(0, 0, w, h, z0, z0 + 1.0, 'appliance', WHITE)
    m = min(w, h) * 0.18
    k.box(m, m, w - m, h - m, z0 - 0.3, z0 + 0.5, 'appliance', GRILLE)
    k.box(w * 0.4, h * 0.4, w * 0.6, h * 0.6, z0 - 0.5, z0 + 0.3, 'appliance', CHAR)


def _fireplace(k, w, h, z, wall_h, blob, kw):
    k.box(0, h * 0.25, w, h, z, z + 48, 'furniture', FIRE)
    k.box(w * 0.18, -0.2, w * 0.82, h * 0.35, z + 8, z + 28, 'furniture', FIREBOX)
    k.box(w * 0.28, -0.5, w * 0.72, h * 0.15, z + 10, z + 18, 'furniture', '#c4552a')
    k.box(-1, h * 0.2, w + 1, h * 0.55, z + 42, z + 46, 'furniture', MANTEL)
    k.box(w * 0.35, h * 0.15, w * 0.65, h * 0.4, z + 48, z + min(wall_h - 4, 78), 'furniture', FIRE)
    if 'corner' in blob:
        k.box(0, 0, w * 0.5, h, z, z + 48, 'furniture', FIRE)


def _column(k, w, h, z, wall_h, blob, kw):
    top = z + wall_h
    if _has(blob, 'steel', 'w ') or blob.strip().endswith(' w'):
        fl = max(0.45, min(w, h) * 0.22)
        k.box(0, 0, w, fl, z, top, 'furniture', STEEL)
        k.box(0, h - fl, w, h, z, top, 'furniture', STEEL)
        k.box(w * 0.38, 0, w * 0.62, h, z, top, 'furniture', STEEL_DK)
    else:
        k.box(0, 0, w, h, z, top - 2, 'furniture', WOOD)
        k.box(-0.4, -0.4, w + 0.4, h + 0.4, top - 2.2, top, 'furniture', WOOD_DK)


def _beam(k, w, h, z, wall_h, blob, kw):
    z0 = z + wall_h - 12
    k.box(0, 0, w, h, z0, z0 + 8, 'furniture', STEEL)
    k.box(0, 0, w, max(0.5, h * 0.25), z0, z0 + 8, 'furniture', STEEL_DK)
    k.box(0, h - max(0.5, h * 0.25), w, h, z0, z0 + 8, 'furniture', STEEL_DK)


def _insulation(k, w, h, z, wall_h, blob, kw):
    if 'rigid' in blob:
        color, face = FOAM, '#d8c85a'
    elif 'spray' in blob:
        color, face = SPRAY, '#d9d0b0'
    elif 'blown' in blob:
        color, face = BLOWN, '#cbb88a'
    else:
        color, face = PINK, KRAFT
    top = z + max(24.0, wall_h - 8)
    k.box(0, 0, w, h, z, top, 'shape', color)
    k.box(0, 0, w, min(h, max(0.35, h * 0.25)), z, top, 'shape', face)


def _mirror(k, w, h, z, wall_h, blob, kw):
    tall = 'full' in blob
    z0 = z + (6 if tall else 48)
    z1 = z + (78 if tall else 76)
    k.box(0, 0, w, h, z0, z1, 'plumb', WHITE)
    k.box(0.5, -0.15, w - 0.5, max(0.35, h * 0.45), z0 + 0.8, z1 - 0.8, 'plumb', GLASS)


def _med_cab(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, h, z + 48, z + 72, 'cabinet', WHITE)
    k.box(0.4, -0.2, w - 0.4, max(0.4, h * 0.4), z + 50, z + 70, 'cabinet', GLASS)
    k.box(w * 0.42, -0.55, w * 0.5, 0.1, z + 58, z + 64, 'cabinet', BRASS)


def _bar(k, w, h, z, wall_h, blob, kw):
    if 'dispenser' in blob or ('paper' in blob and 'grab' not in blob):
        k.box(0, h * 0.15, w, h * 0.85, z + 48, z + 62, 'plumb', WHITE)
        k.box(w * 0.12, -0.15, w * 0.88, h * 0.4, z + 50, z + 58, 'plumb', CHAR)
        k.box(w * 0.32, -0.45, w * 0.68, h * 0.15, z + 45.5, z + 49, 'plumb', CHROME)
        return
    if 'hook' in blob and 'grab' not in blob:
        k.box(w * 0.28, h * 0.25, w * 0.72, h * 0.8, z + 64, z + 68.5, 'plumb', STEEL)
        k.box(w * 0.42, h * 0.1, w * 0.82, h * 0.42, z + 61.5, z + 64.5, 'plumb', CHROME)
        return
    if 'ring' in blob:
        k.box(w * 0.32, h * 0.35, w * 0.68, h * 0.85, z + 46, z + 51, 'plumb', STEEL)
        k.disc(w / 2, h * 0.15, z + 48, min(w, h) * 0.32, 0.7, 'y', 'plumb', CHROME, sides=10)
        return
    zz = z + (34 if 'grab' in blob else 52)
    k.box(0, h * 0.32, w, h * 0.7, zz - 0.5, zz + 0.45, 'plumb', STEEL)
    if 'l shape' in blob or 'corner' in blob:
        k.box(0, h * 0.3, w, h * 0.55, zz, zz + 1.4, 'plumb', CHROME)
        k.box(w * 0.35, 0, w * 0.55, h, zz, zz + 1.4, 'plumb', CHROME)
    else:
        k.box(0, h * 0.25, w, h * 0.75, zz, zz + 1.3, 'plumb', CHROME)
    k.box(0.4, h * 0.15, 1.8, h * 0.85, zz - 3, zz + 1.4, 'plumb', CHROME)
    k.box(w - 1.8, h * 0.15, w - 0.4, h * 0.85, zz - 3, zz + 1.4, 'plumb', CHROME)
    k.box(w * 0.46, h * 0.18, w * 0.54, h * 0.42, zz - 0.2, zz + 2.4, 'plumb', BRASS)


def _holder(k, w, h, z, wall_h, blob, kw):
    k.box(0, h * 0.2, w, h * 0.7, z + 26, z + 28.2, 'plumb', CHROME)
    k.cyl(w * 0.7, h / 2, min(w, h) * 0.28, z + 24.5, z + 28.5, 'plumb', WHITE, sides=8)


def _valve(k, w, h, z, wall_h, blob, kw):
    k.cyl(w / 2, h / 2, min(w, h) * 0.18, z + 10, z + 16, 'plumb', BRASS, sides=8)
    k.box(0, h * 0.4, w, h * 0.6, z + 12, z + 14.2, 'plumb', PIPE)
    k.disc(w / 2, h * 0.15, z + 16, min(w, h) * 0.28, 0.5, 'z', 'plumb', BRASS, sides=8)


def _hose(k, w, h, z, wall_h, blob, kw):
    k.box(0, h * 0.2, w * 0.45, h * 0.8, z + 18, z + 24, 'plumb', BRASS)
    k.cyl(w * 0.7, h / 2, min(w, h) * 0.16, z + 16, z + 22, 'plumb', CHROME, sides=8)


def _meter(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, h, z + 18, z + 28, 'plumb', STEEL)
    k.disc(w * 0.6, -0.2, z + 23, min(w, h) * 0.28, 1.0, 'y', 'plumb', GLASS, sides=10)
    k.cyl(w * 0.2, h * 0.5, 0.5, z + 28, z + 34, 'plumb', PIPE, sides=6)


def _sump(k, w, h, z, wall_h, blob, kw):
    k.cyl(w / 2, h / 2, min(w, h) * 0.4, z, z + 16, 'plumb', CHAR, sides=10)
    k.cyl(w / 2, h / 2, min(w, h) * 0.16, z + 16, z + 28, 'plumb', STEEL, sides=8)
    k.cyl(w * 0.72, h * 0.3, 0.6, z + 18, z + 36, 'plumb', PIPE, sides=6)


def _trap(k, w, h, z, wall_h, blob, kw):
    k.box(0, h * 0.35, w * 0.4, h * 0.65, z + 6, z + 8.2, 'plumb', PIPE)
    k.box(w * 0.3, h * 0.35, w * 0.55, h * 0.85, z + 2, z + 8.2, 'plumb', CHROME)
    k.box(w * 0.45, h * 0.35, w, h * 0.65, z + 6, z + 8.2, 'plumb', PIPE)
    k.cyl(w * 0.4, h * 0.7, min(w, h) * 0.16, z + 1.5, z + 6, 'plumb', CHROME, sides=8)


def _drain(k, w, h, z, wall_h, blob, kw):
    r = min(w, h) * 0.32
    k.cyl(w / 2, h / 2, r, z, z + 0.8, 'plumb', CHAR, sides=10)
    k.cyl(w / 2, h / 2, r * 0.45, z + 0.6, z + 1.3, 'plumb', STEEL, sides=8)


def _piano(k, w, h, z, wall_h, blob, kw):
    if 'grand' in blob:
        k.box(w * 0.15, h * 0.2, w * 0.95, h * 0.85, z + 16, z + 22, 'furniture', PIANO)
        k.box(0, h * 0.25, w * 0.55, h * 0.8, z + 22, z + 40, 'furniture', PIANO)
        k.legs(w * 0.1, h * 0.2, w * 0.9, h * 0.85, z, z + 16, 'furniture', PIANO, t=2, inset=1)
    else:
        k.box(0, h * 0.2, w, h, z, z + 48, 'furniture', PIANO)
        k.box(w * 0.06, -0.2, w * 0.94, h * 0.25, z + 24, z + 40, 'furniture', '#2a2a2e')
    k.box(w * 0.08, h * 0.02, w * 0.92, h * 0.16, z + 22, z + 24.2, 'furniture', IVORY)
    k.box(w * 0.1, -0.15, w * 0.9, h * 0.06, z + 22.4, z + 25.4, 'furniture', PIANO)


def _rug(k, w, h, z, wall_h, blob, kw):
    if _has(blob, 'round', 'rnd'):
        k.cyl(w / 2, h / 2, min(w, h) * 0.48, z, z + 0.45, 'furniture', RUG, sides=14)
        k.cyl(w / 2, h / 2, min(w, h) * 0.22, z + 0.35, z + 0.7, 'furniture', RUG_B, sides=12)
    else:
        k.box(0, 0, w, h, z, z + 0.4, 'furniture', RUG)
        k.box(w * 0.12, h * 0.12, w * 0.88, h * 0.88, z + 0.3, z + 0.65, 'furniture', RUG_B)


def _treadmill(k, w, h, z, wall_h, blob, kw):
    k.box(w * 0.15, h * 0.15, w * 0.85, h * 0.9, z + 6, z + 10, 'furniture', CHAR)
    k.box(w * 0.18, h * 0.2, w * 0.82, h * 0.85, z + 10, z + 11.2, 'furniture', INK)
    k.box(w * 0.2, h * 0.08, w * 0.35, h * 0.2, z + 6, z + 48, 'furniture', CHAR)
    k.box(w * 0.65, h * 0.08, w * 0.8, h * 0.2, z + 6, z + 48, 'furniture', CHAR)
    k.box(w * 0.18, 0, w * 0.82, h * 0.16, z + 46, z + 54, 'furniture', BEZEL)
    k.box(w * 0.25, -0.3, w * 0.75, 0.4, z + 48, z + 52, 'appliance', SCREEN)


def _bike(k, w, h, z, wall_h, blob, kw):
    k.disc(w * 0.22, h * 0.55, z + 10, min(w, h) * 0.18, 1.2, 'y', 'furniture', WHEEL, sides=10)
    k.disc(w * 0.75, h * 0.55, z + 10, min(w, h) * 0.18, 1.2, 'y', 'furniture', WHEEL, sides=10)
    k.box(w * 0.2, h * 0.4, w * 0.78, h * 0.55, z + 12, z + 16, 'furniture', CHAR)
    k.box(w * 0.55, h * 0.35, w * 0.68, h * 0.5, z + 16, z + 36, 'furniture', CHAR)
    k.box(w * 0.4, h * 0.3, w * 0.7, h * 0.5, z + 34, z + 37, 'furniture', FABRIC)


def _elliptical(k, w, h, z, wall_h, blob, kw):
    k.box(w * 0.15, h * 0.35, w * 0.85, h * 0.6, z + 8, z + 14, 'furniture', CHAR)
    k.box(w * 0.2, h * 0.15, w * 0.4, h * 0.4, z + 8, z + 50, 'furniture', STEEL)
    k.box(w * 0.15, 0.1, w * 0.55, h * 0.25, z + 46, z + 54, 'furniture', BEZEL)
    k.box(w * 0.6, h * 0.4, w * 0.85, h * 0.55, z + 6, z + 10, 'furniture', INK)


def _rower(k, w, h, z, wall_h, blob, kw):
    k.box(w * 0.15, h * 0.2, w * 0.85, h, z + 8, z + 14, 'furniture', CHAR)
    k.box(w * 0.35, h * 0.35, w * 0.6, h * 0.85, z + 14, z + 18, 'furniture', FABRIC)
    k.box(w * 0.1, h * 0.15, w * 0.3, h * 0.4, z + 10, z + 22, 'furniture', STEEL)
    k.cyl(w * 0.2, h * 0.3, 1.2, z + 14, z + 20, 'furniture', WHEEL, sides=8)


def _pool_table(k, w, h, z, wall_h, blob, kw):
    k.legs(0, 0, w, h, z, z + 28, 'furniture', WOOD_DK, t=2.2, inset=1.5)
    k.box(0, 0, w, h, z + 28, z + 32, 'furniture', WOOD)
    k.box(2.2, 2.2, w - 2.2, h - 2.2, z + 31.2, z + 32.4, 'furniture', FELT)
    for fx, fy in ((1.2, 1.2), (w / 2, 0.6), (w - 2.4, 1.2), (1.2, h - 2.4),
                   (w / 2, h - 1.8), (w - 2.4, h - 2.4)):
        k.cyl(fx, fy, 1.1, z + 30, z + 32.8, 'furniture', INK, sides=8)


def _game_table(k, w, h, z, wall_h, blob, kw):
    color = '#1d4e89' if 'hockey' in blob else ('#2e7d32' if 'ping' in blob else WOOD)
    k.legs(0, 0, w, h, z, z + 30, 'furniture', STEEL, t=1.6, inset=2)
    k.box(0, 0, w, h, z + 30, z + 34, 'furniture', color)
    k.box(1.2, 1.2, w - 1.2, h - 1.2, z + 33.2, z + 33.8, 'furniture', WHITE if 'ping' in blob else INK)


def _hoop(k, w, h, z, wall_h, blob, kw):
    k.cyl(w * 0.2, h * 0.7, 2.2, z, z + 112, 'furniture', STEEL, sides=8)
    k.box(w * 0.15, h * 0.15, w * 0.7, h * 0.45, z + 96, z + 116, 'furniture', WHITE)
    k.box(w * 0.25, h * 0.2, w * 0.6, h * 0.32, z + 100, z + 112, 'furniture', '#c4554a')
    k.cyl(w * 0.45, h * 0.12, 4.5, z + 98, z + 99.2, 'furniture', '#c4554a', sides=10)


def _slab(k, w, h, z, wall_h, blob, kw):
    if _has(blob, 'grass', 'garden', 'planting', 'annual', 'perennial', 'ground', 'rain'):
        color, band = '#3f6b3c', '#2f542e'
    elif _has(blob, 'mulch', 'sandbox'):
        color, band = '#6b4226', '#8a5a34'
    elif _has(blob, 'gravel', 'rock'):
        color, band = '#9aa1a8', '#7e858c'
    elif _has(blob, 'drive', 'walk', 'paver', 'patio', 'parking', 'stall'):
        color, band = '#8d8680', '#f4f1ea'
    else:
        color, band = '#8a8f86', '#6e756c'
    k.box(0, 0, w, h, z, z + 1.4, 'shape', color)
    k.box(w * 0.04, h * 0.04, max(w * 0.08, w - w * 0.04), max(h * 0.08, h - h * 0.04),
          z + 1.1, z + 1.9, 'shape', band)
    if _has(blob, 'parking', 'stall'):
        k.box(w * 0.46, h * 0.12, w * 0.54, h * 0.78, z + 1.5, z + 2.1, 'shape', MARK_LT)


def _deck(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, 3, z, z + 10, 'furniture', WOOD_DK)
    k.box(0, h - 3, w, h, z, z + 10, 'furniture', WOOD_DK)
    k.box(0, 0, 3, h, z, z + 10, 'furniture', WOOD_DK)
    k.box(w - 3, 0, w, h, z, z + 10, 'furniture', WOOD_DK)
    k.box(0, 0, w, h, z + 10, z + 12.2, 'furniture', '#c4a06a')
    k.box(1.2, 1.2, w - 1.2, h - 1.2, z + 12, z + 12.6, 'furniture', WOOD_LT)


def _pool(k, w, h, z, wall_h, blob, kw):
    if 'round' in blob:
        r = min(w, h) * 0.48
        k.cyl(w / 2, h / 2, r, z, z + 16, 'plumb', PORC, sides=14)
        k.cyl(w / 2, h / 2, r * 0.9, z + 8, z + 15.2, 'plumb', WATER, sides=14)
        return
    k.box(0, 0, w, h, z, z + 16, 'plumb', PORC)
    k.box(6, 6, w - 6, h - 6, z + 7, z + 15, 'plumb', WATER)
    k.box(w * 0.4, 2, w * 0.6, 8, z + 14, z + 16.5, 'plumb', STEEL)


def _fence(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, h, z + 6, z + 68, 'furniture', WOOD_LT)
    k.box(0, 0, w, h, z + 64, z + 72, 'furniture', WOOD)
    posts = max(2, min(10, int(max(w, h) / 72) + 1))
    for i in range(posts):
        t = i / (posts - 1) if posts > 1 else 0.5
        if w >= h:
            x = max(0, w * t - 1.6)
            k.box(x, -0.4, min(w, x + 3.5), h + 0.4, z, z + 74, 'furniture', WOOD_DK)
        else:
            y = max(0, h * t - 1.6)
            k.box(-0.4, y, w + 0.4, min(h, y + 3.5), z, z + 74, 'furniture', WOOD_DK)


def _gable(k, x0, y0, x1, y1, ze, rise, mat, rgb, ridge_x=True):
    """Gable roof over the local rect, ridge along x (or y): two slopes and two end triangles."""
    P = lambda x, y, zz: (*k.corner(x, y), zz)
    f = k.faces
    if ridge_x:
        yr = (y0 + y1) / 2.0
        _add(f, [P(x0, y0, ze), P(x1, y0, ze), P(x1, yr, ze + rise), P(x0, yr, ze + rise)], mat, k.story, rgb)
        _add(f, [P(x1, y1, ze), P(x0, y1, ze), P(x0, yr, ze + rise), P(x1, yr, ze + rise)], mat, k.story, rgb)
        _add(f, [P(x0, y1, ze), P(x0, y0, ze), P(x0, yr, ze + rise)], mat, k.story, rgb)
        _add(f, [P(x1, y0, ze), P(x1, y1, ze), P(x1, yr, ze + rise)], mat, k.story, rgb)
    else:
        xr = (x0 + x1) / 2.0
        _add(f, [P(x0, y1, ze), P(x0, y0, ze), P(xr, y0, ze + rise), P(xr, y1, ze + rise)], mat, k.story, rgb)
        _add(f, [P(x1, y0, ze), P(x1, y1, ze), P(xr, y1, ze + rise), P(xr, y0, ze + rise)], mat, k.story, rgb)
        _add(f, [P(x0, y0, ze), P(x1, y0, ze), P(xr, y0, ze + rise)], mat, k.story, rgb)
        _add(f, [P(x1, y1, ze), P(x0, y1, ze), P(xr, y1, ze + rise)], mat, k.story, rgb)


def _shed(k, w, h, z, wall_h, blob, kw):
    k.box(0, 0, w, h, z, z + 78, 'furniture', '#c4b49a')
    rise = min(w, h) * 0.26
    _gable(k, -4, -4, w + 4, h + 4, z + 76, rise, 'furniture', '#5c4030', ridge_x=w >= h)
    k.box(-4, -4, w + 4, h + 4, z + 74.5, z + 76, 'furniture', '#4a3326')
    k.box(w * 0.35, -0.4, w * 0.65, 1.2, z + 2, z + 64, 'furniture', WOOD_DK)
    k.box(w * 0.15, h * 0.15, w * 0.4, h * 0.4, z + 40, z + 62, 'furniture', GLASS)


def _pergola(k, w, h, z, wall_h, blob, kw):
    top = z + 96
    for x, y in ((2, 2), (w - 6, 2), (2, h - 6), (w - 6, h - 6)):
        k.box(x, y, x + 4, y + 4, z, top, 'furniture', WOOD)
    k.box(0, 2, w, 6, top - 4, top, 'furniture', WOOD_LT)
    k.box(0, h - 6, w, h - 2, top - 4, top, 'furniture', WOOD_LT)
    n = max(3, min(8, int(w / 18)))
    for i in range(n):
        x = w * (i + 0.5) / n
        k.box(x - 0.7, 0, x + 0.7, h, top - 2, top + 1.2, 'furniture', WOOD)


def _rock(k, w, h, z, wall_h, blob, kw):
    """Boulder: a few lumpy, fused stones (the old two stacked octagon pucks read as toy blocks)."""
    s = min(w, h)
    sd = _hash01(w, h, z)
    for i, (ox, oy, rr, hh, c) in enumerate(((0.45, 0.48, 0.34, 0.34, '#8a8680'), (0.68, 0.58, 0.22, 0.22, '#78746d'),
                                            (0.30, 0.62, 0.20, 0.17, '#6e6a64'))):
        lump(k.faces, k.corner, k.story, w * ox, h * oy, z - s * 0.04, s * rr, s * hh * 1.6,
             sd * 31 + i, 'shape', c, lon=9)


def _tank(k, w, h, z, wall_h, blob, kw):
    color = '#d7d2c8' if 'propane' in blob else '#6e756c'
    if w >= h:
        k.disc(w * 0.08, h / 2, z + h * 0.45, min(h, 28) * 0.4, w * 0.84, 'x', 'shape', color, sides=12)
    else:
        k.disc(w / 2, h * 0.08, z + w * 0.45, min(w, 28) * 0.4, h * 0.84, 'y', 'shape', color, sides=12)
    k.box(w * 0.4, h * 0.15, w * 0.6, h * 0.4, z + min(w, h) * 0.2, z + min(w, h) * 0.55,
          'shape', STEEL)


def _stump(k, w, h, z, wall_h, blob, kw):
    r = min(w, h) * 0.4
    k.cyl(w / 2, h / 2, r, z, z + 16, 'trunk', TRUNK, sides=10)
    k.cyl(w / 2, h / 2, r * 0.72, z + 15.2, z + 17, 'trunk', WOOD_LT, sides=10)


def _site_post(k, w, h, z, wall_h, blob, kw):
    if 'flag' in blob:
        k.cyl(w / 2, h / 2, 0.7, z, z + 240, 'furniture', STEEL, sides=6)
        k.box(w / 2, h * 0.2, w / 2 + min(36, w), h * 0.55, z + 200, z + 218, 'furniture', '#8b3a3a')
    elif 'light' in blob:
        k.cyl(w / 2, h / 2, 1.4, z, z + 180, 'furniture', CHAR, sides=6)
        k.box(w * 0.15, h * 0.15, w * 0.85, h * 0.85, z + 176, z + 184, 'appliance', SHADE)
        k.cyl(w / 2, h / 2, 1.6, z + 170, z + 176, 'appliance', LAMP, sides=8)
    elif 'hydrant' in blob:
        k.cyl(w / 2, h / 2, min(w, h) * 0.22, z, z + 26, 'plumb', '#c4554a', sides=8)
        k.box(w * 0.1, h * 0.35, w * 0.9, h * 0.6, z + 16, z + 20, 'plumb', '#c4554a')
        k.cyl(w / 2, h / 2, min(w, h) * 0.1, z + 26, z + 32, 'plumb', CHAR, sides=6)
    elif 'bollard' in blob:
        k.cyl(w / 2, h / 2, min(w, h) * 0.28, z, z + 42, 'furniture', STEEL, sides=8)
        k.cyl(w / 2, h / 2, min(w, h) * 0.3, z + 36, z + 40, 'furniture', '#c4554a', sides=8)
    else:
        k.box(w * 0.35, h * 0.2, w * 0.65, h * 0.8, z, z + 42, 'furniture', WOOD_DK)
        k.box(w * 0.1, 0, w * 0.9, h * 0.55, z + 36, z + 52, 'furniture', STEEL)
        k.box(w * 0.2, -0.3, w * 0.8, h * 0.2, z + 40, z + 48, 'furniture', INK)


def _stall(k, w, h, z, wall_h, blob, kw):
    _slab(k, w, h, z, wall_h, 'parking stall ' + blob, kw)
    k.box(w * 0.08, 0.4, w * 0.92, 2.2, z + 1.6, z + 2.3, 'shape', MARK_LT)


def _boat(k, w, h, z, wall_h, blob, kw):
    k.box(w * 0.15, h * 0.08, w * 0.85, h * 0.92, z + 8, z + 28, 'vehicle', WHITE)
    k.box(w * 0.28, h * 0.35, w * 0.72, h * 0.7, z + 28, z + 48, 'vehicle', GLASS)
    k.box(w * 0.4, h * 0.02, w * 0.6, h * 0.12, z + 18, z + 24, 'vehicle', CHAR)


def _plate_at(k, w, h, z, zmid, face, accent, ph=4.8):
    """A small wall or ceiling device, centered in an oversized plan symbol."""
    pw = min(max(2.2, w * 0.68), 10.0)
    pd = min(max(0.4, h * 0.42), 2.6)
    ph = min(max(2.8, ph), max(w, h, 3.0))
    x0 = (w - pw) / 2.0
    y0 = (h - pd) / 2.0
    k.box(x0, y0, x0 + pw, y0 + pd, z + zmid - ph / 2, z + zmid + ph / 2, 'appliance', face)
    k.box(x0 + pw * 0.18, y0 - 0.22, x0 + pw * 0.82, y0 + pd * 0.38,
          z + zmid - ph * 0.28, z + zmid + ph * 0.22, 'appliance', accent)


def _machine(k, w, h, z, height, body, lid):
    height = max(12.0, float(height))
    k.legs(0, 0, w, h, z, z + 1.8, 'appliance', CHAR, t=1.6, inset=1.0)
    k.box(0.3, 0.3, w - 0.3, h - 0.3, z + 1.5, z + height, 'appliance', body)
    k.box(0, 0, w, h, z + height - 0.4, z + height + 1.3, 'appliance', lid)
    k.box(w * 0.12, -0.35, w * 0.88, 0.7, z + height * 0.42, z + height * 0.78, 'appliance', CHAR)


def _concrete_pad(k, w, h, z, thick):
    thick = max(2.0, float(thick))
    k.box(0, 0, w, h, z, z + thick, 'shape', '#b7b5b0')
    m = max(0.4, min(w, h) * 0.08)
    k.box(m, m, max(m + 0.4, w - m), max(m + 0.4, h - m),
          z + thick * 0.55, z + thick + 0.6, 'shape', '#8e8c88')


def _wall_case(k, w, h, z, z0, height, body, face):
    pd = min(max(3.2, h * 0.38), 8.0)
    y0 = (h - pd) / 2.0
    z1 = z0 + max(8.0, height)
    k.box(0, y0, w, y0 + pd, z + z0, z + z1, 'appliance', body)
    k.box(0.4, y0 - 0.28, w - 0.4, y0 + 0.55, z + z0 + 0.8, z + z1 - 0.8, 'appliance', face)
    k.box(w * 0.72, y0 - 0.6, w * 0.8, y0 - 0.05,
          z + z0 + height * 0.42, z + z0 + height * 0.58, 'appliance', BRASS)


def _drawers_any(k, w, h, z, height, n, body, face, mat='furniture'):
    n = max(1, min(6, int(n)))
    height = max(12.0, float(height))
    k.box(0, 0.5, w, h, z + 2, z + height, mat, body)
    k.box(-0.15, 0.2, w + 0.15, h + 0.15, z + height - 0.3, z + height + 0.9, mat, face)
    gap = (height - 4.0) / n
    for i in range(n):
        z0 = z + 2.6 + i * gap
        k.box(0.55, -0.25, w - 0.55, 0.75, z0, z0 + max(0.8, gap - 0.6), mat, face)
        k.box(w / 2 - 0.5, -0.65, w / 2 + 0.5, -0.12,
              z0 + gap * 0.32, z0 + gap * 0.55, mat, BRASS)


def _shelf_stack(k, w, h, z, height, n, post, shelf):
    t = min(2.2, max(0.8, w * 0.08), max(0.8, h * 0.25))
    height = max(16.0, float(height))
    k.box(0, 0, t, h, z, z + height, 'furniture', post)
    k.box(max(t, w - t), 0, w, h, z, z + height, 'furniture', post)
    n = max(2, int(n))
    for i in range(n):
        zz = z + 1.5 + i * ((height - 4) / (n - 1))
        k.box(0, 0.3, w, max(0.8, h - 0.3), zz, zz + 0.9, 'furniture', shelf)


def _counter_run(k, w, h, z, height=36.0):
    height = max(28.0, float(height))
    k.box(0.4, 1.0, w - 0.4, h, z + 4, z + height - 1.6, 'furniture', CAB)
    k.box(0, 0, w, min(h, 1.4), z, z + 4, 'furniture', KICK)
    k.box(-0.4, -0.2, w + 0.4, h + 0.25, z + height - 1.6, z + height, 'furniture', COUNTER)
    k.box(w * 0.12, -0.2, w * 0.46, 0.75, z + 6, z + height - 4, 'cabinet', CAB_DK)


def _thin_plane(k, w, h, z, z0, z1, frame, face):
    """A board, screen, or panel standing on the long plan axis."""
    z1 = max(z1, z0 + 8)
    if w >= h:
        th = min(h, 2.4)
        y0 = (h - th) / 2.0
        k.box(0, y0, w, y0 + th, z + z0, z + z1, 'furniture', frame)
        k.box(1.4, y0 - 0.25, max(2.0, w - 1.4), y0 + th * 0.45,
              z + z0 + 2, z + z1 - 2, 'appliance', face)
    else:
        th = min(w, 2.4)
        x0 = (w - th) / 2.0
        k.box(x0, 0, x0 + th, h, z + z0, z + z1, 'furniture', frame)
        k.box(x0 - 0.25, 1.4, x0 + th * 0.45, max(2.0, h - 1.4),
              z + z0 + 2, z + z1 - 2, 'appliance', face)


def _cage(k, w, h, z, height):
    t = min(3.2, max(1.2, w * 0.08), max(1.2, h * 0.08))
    height = max(48.0, float(height))
    for x in (0.0, max(0.0, w - t)):
        for y in (0.0, max(0.0, h - t)):
            k.box(x, y, x + t, y + t, z, z + height, 'appliance', CHAR)
    k.box(0, 0, w, t, z + height - 3.2, z + height, 'appliance', STEEL)
    k.box(0, max(0.0, h - t), w, h, z + height - 3.2, z + height, 'appliance', STEEL)
    k.box(w * 0.12, h * 0.38, w * 0.88, h * 0.5, z + height * 0.62, z + height * 0.7,
          'appliance', CHROME)


def _steel_frame(k, w, h, z, wall_h):
    t = min(5.0, max(2.0, w * 0.05), max(2.0, h * 0.08))
    top = max(72.0, min(float(wall_h) - 2.0, 120.0))
    for x in (0.0, max(0.0, w - t)):
        for y in (0.0, max(0.0, h - t)):
            k.box(x, y, min(w, x + t), min(h, y + t), z, z + top, 'shape', STEEL)
    k.box(0, 0, w, min(h, t), z + top - 6, z + top, 'shape', STEEL_DK)
    k.box(0, 0, min(w, t), h, z + top * 0.46, z + top * 0.46 + 4, 'shape', '#8a2a2a')


def _tiers(k, w, h, z, steps, rise):
    steps = max(2, min(6, int(steps)))
    rise = max(4.0, float(rise))
    if w >= h:
        dw = w / steps
        for i in range(steps):
            color = '#c4b49a' if i % 2 == 0 else '#8d6239'
            k.box(i * dw, 0, w, h, z + i * rise, z + (i + 1) * rise + 1.2, 'furniture', color)
    else:
        dh = h / steps
        for i in range(steps):
            color = '#c4b49a' if i % 2 == 0 else '#8d6239'
            k.box(0, i * dh, w, h, z + i * rise, z + (i + 1) * rise + 1.2, 'furniture', color)


def _duct_box(k, w, h, z, wall_h):
    z1 = z + max(24.0, float(wall_h) - 2.0)
    depth = min(14.0, max(6.0, min(w, h) * 0.7))
    k.box(0, 0, w, h, z1 - depth, z1, 'appliance', STEEL)
    k.box(w * 0.12, h * 0.12, w * 0.88, h * 0.88, z1 - depth - 0.7, z1 - depth + 0.5,
          'appliance', GRILLE)


def _lamp_head(k, w, h, z, zmid):
    k.box(w * 0.08, h * 0.22, w * 0.92, h * 0.9, z + zmid - 3.2, z + zmid + 3.2, 'appliance', CHAR)
    k.box(w * 0.16, -0.15, w * 0.84, h * 0.38, z + zmid - 2.2, z + zmid + 2.2, 'appliance', LAMP)
    k.box(w * 0.28, h * 0.35, w * 0.72, h * 0.7, z + zmid + 2.4, z + zmid + 3.6, 'appliance', STEEL)


def _ceiling_shade(k, w, h, z, wall_h, deep=6.0):
    cz = z + float(wall_h) - 1.0
    r = max(2.0, min(w, h) * 0.38)
    k.cyl(w / 2, h / 2, 1.2, cz - 1.4, cz, 'appliance', CHROME, sides=6)
    k.cyl(w / 2, h / 2, r, cz - deep - 1.5, cz - 1.2, 'appliance', SHADE, sides=10)
    k.cyl(w / 2, h / 2, r * 0.35, cz - deep, cz - 2.2, 'appliance', LAMP, sides=8)


def _bin(k, w, h, z, height, body, rim):
    r = max(1.5, min(w, h) * 0.42)
    k.cyl(w / 2, h / 2, r, z, z + height, 'furniture', body, sides=10)
    k.cyl(w / 2, h / 2, r * 0.86, z + height - 1.2, z + height + 1.4, 'furniture', rim, sides=10)


def _drawers_from(blob, default):
    if 'drawer' not in blob:
        return default
    for n in (5, 4, 3, 2):
        if str(n) in blob.split():
            return n
    return default


def _special(k, w, h, z, wall_h, blob):
    """Recognizable mass for a catalog row that has no dedicated builder.

    Returns True when this row was drawn. Order is the specific object first,
    then the family it could be mistaken for.
    """
    # Yard and sports circles that are not cushions.
    if 'umbrella' in blob:
        k.cyl(w / 2, h / 2, 1.3, z, z + 86, 'furniture', CHAR, sides=6)
        k.cyl(w / 2, h / 2, min(w, h) * 0.46, z + 78, z + 83, 'furniture', '#8a2a2a', sides=12)
        k.cyl(w / 2, h / 2, 1.6, z + 82, z + 86, 'furniture', WOOD, sides=6)
        return True
    if 'trampoline' in blob:
        r = min(w, h) * 0.46
        k.legs(w * 0.15, h * 0.15, w * 0.85, h * 0.85, z, z + 32, 'furniture', CHAR, t=2.2, inset=2)
        k.cyl(w / 2, h / 2, r, z + 30, z + 34, 'furniture', STEEL, sides=14)
        k.cyl(w / 2, h / 2, r * 0.82, z + 31, z + 33.2, 'furniture', INK, sides=14)
        return True
    if _has(blob, 'fire pit', 'firepit'):
        r = min(w, h) * 0.42
        k.cyl(w / 2, h / 2, r, z, z + 16, 'furniture', '#6e6a64', sides=10)
        k.cyl(w / 2, h / 2, r * 0.62, z + 8, z + 15, 'furniture', INK, sides=10)
        k.cyl(w / 2, h / 2, r * 0.28, z + 14, z + 20, 'furniture', '#c4554a', sides=8)
        return True
    if _has(blob, 'charcoal'):
        r = min(w, h) * 0.36
        k.legs(w * 0.2, h * 0.2, w * 0.8, h * 0.8, z, z + 18, 'appliance', CHAR, t=1.4, inset=1)
        k.cyl(w / 2, h / 2, r, z + 16, z + 28, 'appliance', INK, sides=12)
        k.cyl(w / 2, h / 2, r * 0.92, z + 26, z + 34, 'appliance', CHAR, sides=12)
        k.box(w * 0.4, h * 0.08, w * 0.6, h * 0.2, z + 30, z + 32, 'appliance', HANDLE)
        return True

    # Structure. These sit on the ground as concrete, steel, or a frame.
    if 'pilaster' in blob:
        k.box(w * 0.15, 0, w * 0.85, h, z, z + wall_h - 2, 'shape', '#c8c6c1')
        k.box(w * 0.28, -0.3, w * 0.72, h * 0.35, z + 8, z + wall_h - 10, 'shape', '#8e8c88')
        return True
    if _has(blob, 'braced', 'moment'):
        _steel_frame(k, w, h, z, wall_h)
        return True
    if _has(blob, 'footing', 'pile cap', 'pilecap', 'raft', 'foundation', 'slab'):
        thick = 14 if _has(blob, 'spread', 'pier', 'pile') else (8 if 'continuous' in blob else 6)
        _concrete_pad(k, w, h, z, thick)
        return True
    if _has(blob, 'base plate', 'bearing'):
        k.box(0, 0, w, h, z, z + 1.4, 'shape', STEEL)
        k.cyl(w / 2, h / 2, min(w, h) * 0.12, z + 1.2, z + 6, 'shape', CHAR, sides=6)
        return True
    if _has(blob, 'hold down', 'hold-down', 'hanger', 'hurricane', 'strap tie', 'anchor'):
        k.box(w * 0.15, h * 0.2, w * 0.85, h * 0.8, z + 2, z + 8, 'shape', STEEL)
        k.box(w * 0.35, h * 0.05, w * 0.65, h * 0.45, z + 6, z + 14, 'shape', '#8a2a2a')
        return True

    # Power and light.
    if _has(blob, 'solar') and 'light' not in blob.split() and 'inverter' not in blob:
        k.box(w * 0.08, h * 0.18, w * 0.16, h * 0.82, z, z + 28, 'appliance', CHAR)
        k.box(w * 0.84, h * 0.18, w * 0.92, h * 0.82, z, z + 36, 'appliance', CHAR)
        k.box(0, h * 0.22, w, h * 0.8, z + 30, z + 32.4, 'appliance', '#1c3a6e')
        k.box(w * 0.06, h * 0.3, w * 0.94, h * 0.72, z + 31.6, z + 33.2, 'appliance', GLASS_DK)
        return True
    if _has(blob, 'generator'):
        tall = 42 if _has(blob, 'standby', 'stand by') else 24
        _machine(k, w, h, z, tall, '#3a4450', CHAR)
        if tall < 30:
            rw = min(w, h) * 0.16
            k.disc(w * 0.22, h * 0.08, z + rw, rw, rw * 0.4, 'y', 'appliance', WHEEL, sides=8)
            k.disc(w * 0.78, h * 0.08, z + rw, rw, rw * 0.4, 'y', 'appliance', WHEEL, sides=8)
        return True
    if _has(blob, 'charger', 'ev l', 'ev '):
        if _has(blob, 'dc', 'fast'):
            _wall_case(k, w, h, z, 0, 72, STEEL, SCREEN)
            k.box(w * 0.2, -0.4, w * 0.45, h * 0.3, z + 18, z + 48, 'appliance', CHAR)
        else:
            _wall_case(k, w, h, z, 36, 28, STEEL, SCREEN)
            k.box(w * 0.35, -0.5, w * 0.6, h * 0.25, z + 28, z + 46, 'appliance', CHAR)
        return True
    if _word(blob, 'light') or _has(blob, 'lantern', 'flood', 'wall pack', 'spotlight', 'high bay',
                                    'low bay', 'bollard', 'uplight', 'flush'):
        if _has(blob, 'high bay', 'low bay'):
            _ceiling_shade(k, w, h, z, wall_h, deep=12)
        elif _has(blob, 'flush', 'semi', 'surface', 'drum'):
            _ceiling_shade(k, w, h, z, wall_h, deep=4.5)
        elif _has(blob, 'bollard'):
            k.cyl(w / 2, h / 2, min(w, h) * 0.22, z, z + 42, 'appliance', CHAR, sides=8)
            k.cyl(w / 2, h / 2, min(w, h) * 0.32, z + 36, z + 44, 'appliance', LAMP, sides=8)
        elif _has(blob, 'path', 'well', 'uplight', 'solar'):
            k.cyl(w / 2, h / 2, min(w, h) * 0.18, z, z + 16, 'appliance', CHAR, sides=6)
            k.cyl(w / 2, h / 2, min(w, h) * 0.28, z + 14, z + 18, 'appliance', LAMP, sides=8)
        elif _has(blob, 'step', 'night'):
            _plate_at(k, w, h, z, 12, CHAR, LAMP, ph=2.4)
        elif _has(blob, 'exit'):
            _plate_at(k, w, h, z, min(84, wall_h - 12), WHITE, '#c4554a', ph=6)
        else:
            _lamp_head(k, w, h, z, min(78, wall_h - 16))
        return True
    if _has(blob, 'exit', 'sign'):
        _plate_at(k, w, h, z, min(84, wall_h - 12), WHITE, '#c4554a', ph=6.5)
        return True

    # HVAC metal, then the big outdoor machines.
    if _has(blob, 'damper', 'duct', 'elbow', 'wye', 'reducer', 'plenum', 'offset',
            'vane', 'take off', 'takeoff', 'flex', 'saddle', 'collar', 'louver', 'vav',
            'cav', 'mixing', 'air curtain', 'fan coil', 'radiant'):
        if 'radiant' in blob:
            z1 = z + wall_h - 1
            k.box(0, 0, w, h, z1 - 1.4, z1, 'appliance', WHITE)
            k.box(w * 0.08, h * 0.08, w * 0.92, h * 0.92, z1 - 1.8, z1 - 1.1, 'appliance', STEEL_DK)
        elif _has(blob, 'air curtain'):
            _thin_plane(k, w, h, z, wall_h - 14, wall_h - 4, STEEL, GRILLE)
        else:
            _duct_box(k, w, h, z, wall_h)
        return True
    if _has(blob, 'rooftop', 'rtu', 'chiller', 'cooling tower', 'makeup', 'evaporat',
            'geothermal', 'geo ', 'pool heater', 'vrf', 'dehumidifier'):
        tall = 72 if 'tower' in blob else (48 if _has(blob, 'chiller', 'rooftop', 'rtu', 'makeup') else 36)
        _machine(k, w, h, z, tall, STEEL, CHAR if 'tower' not in blob else INK)
        return True
    if _has(blob, 'ptac'):
        _wall_case(k, w, h, z, 24, 16, STEEL, GRILLE)
        return True
    if _has(blob, 'radiator'):
        _wall_case(k, w, h, z, 6, 24, WHITE, STEEL_DK)
        return True
    if _has(blob, 'unit heater'):
        _duct_box(k, w, h, z, wall_h)
        return True
    if _word(blob, 'erv', 'hrv') or _has(blob, 'humidifier', 'evaporator coil', 'coil'):
        _machine(k, w, h, z, 22 if min(w, h) < 20 else 32, STEEL, STEEL_DK)
        return True
    if _has(blob, 'buffer', 'expansion', 'glycol', 'separator', 'softener'):
        r = min(w, h) * 0.38
        k.cyl(w / 2, h / 2, max(2.0, r), z, z + max(36.0, min(w, h) * 1.6), 'plumb', STEEL, sides=10)
        k.box(w * 0.25, h * 0.25, w * 0.75, h * 0.75, z + max(34.0, min(w, h) * 1.5),
              z + max(42.0, min(w, h) * 1.8), 'plumb', CHAR)
        return True

    # Wall plates, panels, and the small life-safety devices.
    if _has(blob, 'panel', 'subpanel', 'disconnect', 'transfer', 'inverter', 'starter',
            'vfd', 'capacitor', 'media panel', 'meter main', 'metermain'
            ) and 'radiant' not in blob and 'patch' not in blob:
        _panel(k, w, h, z, wall_h, blob, {})
        k.box(w * 0.2, -0.2, w * 0.55, min(h, 1.2), z + 58, z + 66, 'appliance', SCREEN)
        return True
    if _has(blob, 'sprinkler'):
        cz = z + wall_h - 1
        k.cyl(w / 2, h / 2, 1.6, cz - 1.2, cz, 'plumb', CHROME, sides=8)
        k.cyl(w / 2, h / 2, 0.7, cz - 3.2, cz - 1, 'plumb', '#c4554a', sides=6)
        return True
    if _has(blob, 'extinguisher'):
        k.cyl(w / 2, h * 0.35, min(w, h) * 0.28, z + 22, z + 40, 'plumb', '#c4554a', sides=8)
        k.box(w * 0.35, h * 0.15, w * 0.65, h * 0.7, z + 36, z + 44, 'plumb', CHAR)
        k.box(w * 0.2, h * 0.55, w * 0.8, h * 0.9, z + 28, z + 36, 'plumb', STEEL)
        return True
    if 'standpipe' in blob:
        k.cyl(w / 2, h / 2, min(w, h) * 0.22, z, z + 72, 'plumb', CHROME, sides=8)
        k.box(w * 0.15, h * 0.2, w * 0.85, h * 0.55, z + 36, z + 42, 'plumb', '#c4554a')
        return True
    if _has(blob, 'camera', 'bullet', 'ptz', 'dome'):
        zmid = wall_h - 8 if _has(blob, 'dome', '360') else 96
        zmid = min(zmid, wall_h - 4)
        k.box(w * 0.25, h * 0.25, w * 0.75, h * 0.8, z + zmid - 3, z + zmid + 2, 'appliance', CHAR)
        k.disc(w * 0.55, h * 0.15, z + zmid, min(w, h) * 0.22, 1.2, 'y', 'appliance', INK, sides=8)
        return True
    if _has(blob, 'aed'):
        _wall_case(k, w, h, z, 42, 16, WHITE, '#c4554a')
        return True
    if _has(blob, 'first aid'):
        _wall_case(k, w, h, z, 42, 18, WHITE, WHITE)
        k.box(w * 0.4, -0.2, w * 0.6, min(h, 1.0), z + 48, z + 54, 'appliance', '#c4554a')
        return True
    if _has(blob, 'fire dept', 'fdc'):
        k.box(w * 0.1, h * 0.25, w * 0.9, h * 0.8, z + 24, z + 36, 'plumb', '#c4554a')
        k.cyl(w * 0.32, h * 0.2, 1.4, z + 28, z + 34, 'plumb', CHROME, sides=8)
        k.cyl(w * 0.68, h * 0.2, 1.4, z + 28, z + 34, 'plumb', CHROME, sides=8)
        return True
    if _has(blob, 'horn', 'strobe', 'siren', 'annunciat') or ('pull' in blob and 'box' not in blob):
        accent = '#c4554a' if _has(blob, 'pull', 'strobe', 'horn', 'siren') else LAMP
        _plate_at(k, w, h, z, 80 if 'horn' in blob or 'strobe' in blob or 'siren' in blob else 48,
                  WHITE, accent, ph=5)
        return True
    if _word(blob, 'clock') or 'time clock' in blob:
        if 'time' in blob:
            _plate_at(k, w, h, z, 56, STEEL, SCREEN, ph=6)
        else:
            k.disc(w / 2, h * 0.2, z + wall_h - 4, min(w, h) * 0.32, 1.2, 'y', 'appliance', WHITE, sides=12)
            k.disc(w / 2, h * 0.05, z + wall_h - 4, min(w, h) * 0.08, 0.6, 'y', 'appliance', CHAR, sides=8)
        return True
    if _has(blob, 'turnstile'):
        k.box(0, h * 0.15, w * 0.2, h * 0.85, z, z + 40, 'appliance', STEEL)
        k.box(w * 0.8, h * 0.15, w, h * 0.85, z, z + 40, 'appliance', STEEL)
        k.box(w * 0.15, h * 0.4, w * 0.85, h * 0.6, z + 34, z + 38, 'appliance', CHAR)
        k.box(w * 0.4, h * 0.15, w * 0.6, h * 0.85, z + 18, z + 22, 'appliance', STEEL_DK)
        return True
    if _has(blob, 'jack', 'keypad', 'reader', 'biometric', 'strike', 'maglock', 'magnetic',
            'request', 'panic', 'occupancy', 'humidistat', 'doorbell', 'chime', 'intercom',
            'volume', 'injector', 'access point', 'wap', 'motion', 'glass break', 'sensor',
            'actuator', 'flow station', 'card'):
        if _has(blob, 'access point', 'wap', 'occupancy', 'clock', 'speaker'):
            _ceiling_shade(k, w, h, z, wall_h, deep=2.2)
        elif _has(blob, 'floor'):
            k.cyl(w / 2, h / 2, min(w, h) * 0.28, z, z + 0.9, 'appliance', CHAR, sides=8)
            k.box(w * 0.3, h * 0.35, w * 0.7, h * 0.5, z + 0.7, z + 1.3, 'appliance', INK)
        else:
            zmid = 48 if _has(blob, 'keypad', 'reader', 'intercom', 'card', 'biometric') else 18
            _plate_at(k, w, h, z, zmid, PLATE, INK if 'panic' not in blob else '#c4554a')
        return True
    if _has(blob, 'speaker'):
        if 'sub' in blob:
            _bin(k, w, h, z, 18, CHAR, INK)
        elif 'ceiling' in blob:
            _ceiling_shade(k, w, h, z, wall_h, deep=2.4)
        else:
            _plate_at(k, w, h, z, 60, CHAR, GRILLE, ph=8)
        return True
    if _has(blob, 'router', 'patch', 'ups', 'amplifier', 'nvr', 'dvr', 'poe'):
        _machine(k, w, h, z, 8 if min(w, h) <= 8 else 16, CHAR, STEEL)
        return True
    if _has(blob, 'projector'):
        k.box(w * 0.1, h * 0.15, w * 0.9, h * 0.85, z + wall_h - 10, z + wall_h - 4, 'appliance', STEEL)
        k.disc(w / 2, h * 0.1, z + wall_h - 7, min(w, h) * 0.22, 1.4, 'y', 'appliance', INK, sides=8)
        return True
    if _has(blob, 'screen', 'whiteboard', 'climbing'):
        plane = SCREEN if 'screen' in blob else (WHITE if 'white' in blob else '#8a8680')
        _thin_plane(k, w, h, z, 28, min(96, wall_h - 4), CHAR, plane)
        if 'climb' in blob:
            for i, color in enumerate(('#c4554a', '#2a4a7a', '#3e7a45', LAMP)):
                k.box(w * (0.15 + i * 0.18), -0.3, w * (0.24 + i * 0.18), 0.8,
                      z + 40 + (i % 2) * 16, z + 46 + (i % 2) * 16, 'furniture', color)
        return True
    if 'golf' in blob:
        _thin_plane(k, w, h, z, 12, min(108, wall_h + 12), CHAR, SCREEN)
        k.box(w * 0.15, h * 0.55, w * 0.85, h * 0.95, z, z + 0.8, 'furniture', '#3e7a45')
        return True

    # People, retail, and gym equipment.
    if _has(blob, 'wheelchair'):
        k.box(w * 0.18, h * 0.28, w * 0.82, h * 0.72, z + 16, z + 22, 'furniture', INK)
        k.box(w * 0.22, h * 0.15, w * 0.78, h * 0.4, z + 20, z + 40, 'furniture', CHAR)
        k.disc(w * 0.2, h * 0.55, z + 12, min(w, h) * 0.28, 1.4, 'y', 'vehicle', WHEEL, sides=10)
        k.disc(w * 0.8, h * 0.55, z + 12, min(w, h) * 0.28, 1.4, 'y', 'vehicle', WHEEL, sides=10)
        k.box(w * 0.3, h * 0.72, w * 0.7, h * 0.95, z + 6, z + 8, 'furniture', STEEL)
        return True
    if _has(blob, 'gurney', 'stretcher'):
        k.box(w * 0.08, h * 0.08, w * 0.92, h * 0.92, z + 18, z + 24, 'furniture', WHITE)
        k.box(0, h * 0.2, w, h * 0.8, z + 14, z + 18, 'furniture', STEEL)
        k.box(w * 0.15, -0.2, w * 0.85, h * 0.15, z + 20, z + 28, 'furniture', CHAR)
        rw = 4.5
        for fx in (0.18, 0.82):
            k.disc(w * fx, h * 0.2, z + rw, rw, 1.5, 'y', 'vehicle', WHEEL, sides=8)
        return True
    if 'cart' in blob:
        k.box(w * 0.08, h * 0.18, w * 0.92, h * 0.78, z + 10, z + 30, 'furniture', CHROME)
        k.box(w * 0.15, h * 0.28, w * 0.85, h * 0.7, z + 14, z + 26, 'furniture', STEEL_DK)
        k.box(w * 0.2, 0, w * 0.8, h * 0.16, z + 28, z + 36, 'furniture', CHAR)
        k.disc(w * 0.2, h * 0.82, z + 3, 3.2, 1.2, 'y', 'vehicle', WHEEL, sides=8)
        k.disc(w * 0.8, h * 0.82, z + 3, 3.2, 1.2, 'y', 'vehicle', WHEEL, sides=8)
        return True
    if _has(blob, 'vending', 'atm', 'kiosk'):
        _machine(k, w, h, z, 72, STEEL, CHAR)
        k.box(w * 0.12, -0.3, w * 0.88, 0.8, z + 40, z + 64, 'appliance', SCREEN)
        k.box(w * 0.3, -0.45, w * 0.7, 0.3, z + 28, z + 36, 'appliance', INK)
        return True
    if _has(blob, 'freezer case', 'cooler case'):
        k.box(0, 0.8, w, h, z, z + 40, 'appliance', WHITE)
        k.box(1, -0.2, w - 1, h * 0.45, z + 8, z + 34, 'appliance', GLASS_DK)
        k.box(0.6, h * 0.55, w - 0.6, h - 0.4, z + 38, z + 42, 'appliance', STEEL)
        return True
    if _has(blob, 'display'):
        _counter_run(k, w, h, z, 36)
        k.box(0.8, 0.4, w - 0.8, h * 0.7, z + 36, z + 54, 'furniture', GLASS)
        return True
    if _has(blob, 'fitting'):
        t = min(3.0, w * 0.08)
        k.box(0, h - t, w, h, z, z + 80, 'furniture', CAB)
        k.box(0, 0, t, h, z, z + 80, 'furniture', CAB)
        k.box(w - t, 0, w, h, z, z + 80, 'furniture', CAB_DK)
        k.box(w * 0.3, -0.3, w * 0.7, t, z, z + 80, 'furniture', WOOD)
        return True
    if _has(blob, 'checkout', 'workbench', 'buffet line', 'outdoor kitchen'):
        _counter_run(k, w, h, z, 36)
        k.box(w * 0.08, h * 0.15, w * 0.32, h * 0.4, z + 36, z + 48, 'appliance', SCREEN)
        return True
    if _has(blob, 'podium', 'lectern', 'host'):
        k.box(w * 0.12, h * 0.2, w * 0.88, h * 0.9, z, z + 42, 'furniture', WOOD)
        k.box(w * 0.05, 0, w * 0.95, h * 0.45, z + 40, z + 48, 'furniture', WOOD_LT)
        k.box(w * 0.25, -0.2, w * 0.75, h * 0.2, z + 44, z + 50, 'appliance', SCREEN)
        return True
    if _has(blob, 'back bar'):
        _shelf_stack(k, w, h, z, 72, 4, WOOD_DK, WOOD_LT)
        k.box(0, 0, w, h, z + 34, z + 36, 'furniture', COUNTER)
        return True
    if (_word(blob, 'bar') or 'banquette' in blob) and 'grab' not in blob and 'bus' not in blob:
        if 'banquette' in blob or 'booth' in blob:
            pass
        else:
            _counter_run(k, w, h, z, 42)
            k.box(0, h * 0.7, w, h, z + 8, z + 12, 'furniture', CHROME)
            return True
    if _has(blob, 'booth', 'banquette'):
        k.box(0, h * 0.35, w, h, z + 4, z + 18, 'furniture', FABRIC)
        k.box(0, 0, w, h * 0.4, z + 4, z + 42, 'furniture', FABRIC_LT)
        k.box(1, h * 0.4, w - 1, h - 1, z + 18, z + 22, 'furniture', CUSHION)
        return True
    if _has(blob, 'stage'):
        k.box(0, 0, w, h, z, z + 24, 'furniture', WOOD_DK)
        k.box(w * 0.08, -6, w * 0.92, 2, z, z + 8, 'furniture', WOOD)
        k.box(2, 2, w - 2, h - 2, z + 23, z + 24.4, 'furniture', WOOD_LT)
        return True
    if _has(blob, 'bleacher'):
        _tiers(k, w, h, z, 5, 8)
        return True
    if _has(blob, 'cubicle'):
        t = 2.4
        k.box(0, max(0, h - t), w, h, z, z + 54, 'furniture', FABRIC)
        k.box(0, 0, min(w, t), h, z, z + 54, 'furniture', FABRIC_LT)
        k.box(max(0, w - t), 0, w, h, z, z + 54, 'furniture', FABRIC_LT)
        if min(w, h) > 80:
            k.box(w * 0.48, 0, w * 0.52, h, z, z + 54, 'furniture', FABRIC)
        k.box(t, h * 0.45, w * 0.7, h - t, z + 28, z + 30, 'furniture', WOOD)
        return True
    if _has(blob, 'sauna', 'steam'):
        t = 3.0
        k.box(0, h - t, w, h, z, z + 84, 'furniture', WOOD)
        k.box(0, 0, t, h, z, z + 84, 'furniture', WOOD)
        k.box(w - t, 0, w, h, z, z + 84, 'furniture', WOOD_DK)
        k.box(0, 0, w * 0.28, t, z, z + 84, 'furniture', WOOD)
        k.box(w * 0.62, 0, w, t, z, z + 84, 'furniture', WOOD)
        k.box(t, h * 0.4, w - t, h - t, z + 16, z + 32, 'furniture', WOOD_LT)
        k.box(w * 0.35, h * 0.15, w * 0.55, h * 0.4, z, z + 16, 'appliance', CHAR)
        return True
    if _has(blob, 'squat', 'smith', 'cable machine'):
        _cage(k, w, h, z, 90)
        if 'cable' in blob:
            k.box(w * 0.08, h * 0.15, w * 0.28, h * 0.4, z + 8, z + 70, 'appliance', STEEL_DK)
        return True
    if 'leg press' in blob:
        k.box(w * 0.15, 0, w * 0.85, h, z + 8, z + 16, 'appliance', CHAR)
        k.box(w * 0.2, h * 0.55, w * 0.8, h * 0.9, z + 16, z + 28, 'furniture', INK)
        k.box(w * 0.35, 0, w * 0.65, h * 0.3, z + 20, z + 48, 'appliance', STEEL)
        return True
    if 'dumbbell' in blob:
        _shelf_stack(k, w, h, z, 40, 3, CHAR, STEEL)
        k.cyl(w * 0.3, h * 0.4, 3.5, z + 12, z + 16, 'appliance', INK, sides=8)
        k.cyl(w * 0.6, h * 0.55, 3.5, z + 24, z + 28, 'appliance', INK, sides=8)
        return True
    if _has(blob, 'yoga'):
        k.box(0, 0, w, h, z, z + 0.5, 'furniture', '#2a4a7a')
        k.box(1, 1, w - 1, h - 1, z + 0.4, z + 0.9, 'furniture', '#c4b49a')
        return True
    if 'pinball' in blob:
        k.box(0, h * 0.15, w, h, z, z + 34, 'furniture', '#8a2a2a')
        k.box(0.6, h * 0.2, w - 0.6, h - 0.4, z + 32, z + 36, 'furniture', GLASS)
        k.box(w * 0.15, 0, w * 0.85, h * 0.25, z + 34, z + 58, 'appliance', SCREEN)
        return True
    if 'shuffle' in blob:
        k.legs(0, 0, w, h, z, z + 30, 'furniture', WOOD_DK, t=2, inset=2)
        k.box(0, 0, w, h, z + 30, z + 33, 'furniture', '#d8c7a2')
        k.box(0, 0, w, 1.2, z + 30, z + 34, 'furniture', WOOD)
        k.box(0, h - 1.2, w, h, z + 30, z + 34, 'furniture', WOOD)
        return True
    if _has(blob, 'printer', 'copier'):
        _machine(k, w, h, z, 18, STEEL, WHITE)
        k.box(w * 0.15, h * 0.2, w * 0.85, h * 0.8, z + 4, z + 8, 'appliance', CHAR)
        return True
    if _has(blob, 'water cooler'):
        k.box(w * 0.15, h * 0.15, w * 0.85, h * 0.85, z, z + 40, 'appliance', STEEL)
        k.cyl(w / 2, h / 2, min(w, h) * 0.28, z + 38, z + 52, 'plumb', GLASS_DK, sides=10)
        k.box(w * 0.3, -0.3, w * 0.55, h * 0.3, z + 24, z + 28, 'appliance', '#c4554a')
        return True
    if _has(blob, 'grill'):
        _machine(k, w, h, z, 28, STEEL, INK)
        k.box(w * 0.1, h * 0.15, w * 0.9, h * 0.8, z + 24, z + 30, 'appliance', BURNER)
        k.box(w * 0.35, -0.4, w * 0.65, h * 0.2, z + 30, z + 33, 'appliance', HANDLE)
        return True
    if _has(blob, 'cooler', 'ice chest'):
        k.box(0, 0, w, h, z, z + 16, 'appliance', STEEL)
        k.box(0.6, 0.6, w - 0.6, h - 0.6, z + 14, z + 18, 'appliance', STEEL_DK)
        k.box(w * 0.35, h * 0.4, w * 0.65, h * 0.6, z + 17, z + 19, 'appliance', HANDLE)
        return True
    if _has(blob, 'hammock'):
        k.box(0, h * 0.2, 3.5, h * 0.8, z, z + 48, 'furniture', WOOD)
        k.box(w - 3.5, h * 0.2, w, h * 0.8, z, z + 48, 'furniture', WOOD)
        k.box(2, h * 0.3, w - 2, h * 0.7, z + 16, z + 22, 'furniture', FABRIC)
        return True
    if _has(blob, 'swing', 'glider'):
        k.box(0, h * 0.35, w, h * 0.9, z + 16, z + 20, 'furniture', FABRIC)
        k.box(0, h * 0.15, w, h * 0.45, z + 18, z + 36, 'furniture', FABRIC_LT)
        if 'swing' in blob:
            k.box(1, 0, 2.2, h, z + 18, z + 84, 'furniture', CHAR)
            k.box(w - 2.2, 0, w - 1, h, z + 18, z + 84, 'furniture', CHAR)
            k.box(0, 0, w, 2, z + 82, z + 86, 'furniture', WOOD)
        else:
            k.box(0, h * 0.2, 2, h, z, z + 32, 'furniture', WOOD)
            k.box(w - 2, h * 0.2, w, h, z, z + 32, 'furniture', WOOD)
        return True
    if _has(blob, 'pallet', 'server') and 'outdoor' not in blob:
        if 'rack' in blob or 'pallet' in blob:
            _cage(k, w, h, z, 96 if 'pallet' in blob else 78)
            k.box(0, h * 0.2, w, h * 0.35, z + 24, z + 27, 'appliance', '#c4554a')
            k.box(0, h * 0.2, w, h * 0.35, z + 48, z + 51, 'appliance', '#c4554a')
            return True
    if _has(blob, 'file', 'credenza', 'buffet', 'sideboard', 'server', 'safe', 'locker',
            'tool chest', 'toolchest', 'mail'):
        if _has(blob, 'safe'):
            _drawers_any(k, w, h, z, 42, 1, CHAR, STEEL_DK, mat='appliance')
            k.disc(w * 0.7, 0.2, z + 24, 2.2, 0.6, 'y', 'appliance', BRASS, sides=8)
            return True
        if _has(blob, 'locker'):
            _drawers_any(k, w, h, z, 72, 1, STEEL, STEEL_DK, mat='appliance')
            return True
        if _has(blob, 'tool'):
            _drawers_any(k, w, h, z, 38, 5, '#8a2a2a', STEEL, mat='appliance')
            return True
        if 'file' in blob:
            n = _drawers_from(blob, 3)
            tall = {2: 28, 3: 40, 4: 52, 5: 60}.get(n, 40)
            _drawers_any(k, w, h, z, tall, n, STEEL, WHITE, mat='appliance')
            return True
        _drawers_any(k, w, h, z, 34, 2, WOOD, WOOD_LT)
        return True
    if _has(blob, 'hutch'):
        _drawers_any(k, w, h, z, 34, 2, WOOD, WOOD_LT)
        k.box(0, 0.4, w, h, z + 36, z + 76, 'furniture', WOOD)
        k.box(1, -0.15, w - 1, 0.8, z + 40, z + 72, 'furniture', GLASS)
        return True
    if _has(blob, 'chest'):
        if 'tall' in blob:
            _drawers_any(k, w, h, z, 52, 5, WOOD, WOOD_LT)
        else:
            _drawers_any(k, w, h, z, 20, 1, WOOD, WOOD_LT)
        return True
    if _has(blob, 'wine', 'baker', 'gondola'):
        _shelf_stack(k, w, h, z, 60, 4, WOOD_DK if 'gondola' not in blob else STEEL, WOOD_LT)
        if 'wine' in blob:
            k.cyl(w * 0.4, h * 0.4, 1.4, z + 14, z + 20, 'furniture', '#5c4030', sides=6)
        return True
    if _has(blob, 'clothing'):
        k.box(0, h * 0.3, 2.4, h * 0.7, z, z + 66, 'furniture', CHROME)
        k.box(w - 2.4, h * 0.3, w, h * 0.7, z, z + 66, 'furniture', CHROME)
        k.box(0, h * 0.4, w, h * 0.6, z + 62, z + 64, 'furniture', CHROME)
        k.box(w * 0.3, h * 0.45, w * 0.48, h * 0.7, z + 40, z + 62, 'furniture', '#2a4a7a')
        k.box(w * 0.55, h * 0.45, w * 0.72, h * 0.7, z + 36, z + 62, 'furniture', '#8a2a2a')
        return True
    if _has(blob, 'cable tray', 'wireway', 'busway', 'busduct'):
        z1 = z + wall_h - 8
        k.box(0, h * 0.2, w, h * 0.8, z1, z1 + 4, 'appliance', STEEL)
        k.box(0, h * 0.25, w, h * 0.75, z1 + 0.6, z1 + 1.4, 'appliance', CHAR)
        return True
    if _has(blob, 'changing'):
        k.box(0, h * 0.2, w, h * 0.85, z + 30, z + 36, 'furniture', WHITE)
        k.box(0.4, h * 0.25, w - 0.4, h * 0.8, z + 35, z + 37, 'furniture', CUSHION)
        return True
    if _has(blob, 'bassinet'):
        k.legs(w * 0.1, h * 0.1, w * 0.9, h * 0.9, z, z + 28, 'furniture', WOOD, t=1.2, inset=1)
        k.box(0, h * 0.1, w, h * 0.9, z + 26, z + 36, 'furniture', WHITE)
        k.box(1, h * 0.2, w - 1, h * 0.85, z + 34, z + 37, 'furniture', MATT)
        return True
    if _has(blob, 'scale'):
        k.box(0, 0, w, h, z, z + 1.4, 'appliance', STEEL)
        k.box(w * 0.15, h * 0.15, w * 0.85, h * 0.85, z + 1.2, z + 1.8, 'appliance', GLASS)
        return True
    if _has(blob, 'soap', 'napkin', 'sanitary', 'shelf'):
        zmid = 48 if 'shelf' in blob else 40
        _plate_at(k, w, h, z, zmid, WHITE, CHROME, ph=3.2 if 'dish' in blob or 'soap' in blob else 6)
        return True
    if _has(blob, 'fountain', 'bottle', 'eyewash'):
        if 'bottle' in blob:
            _wall_case(k, w, h, z, 28, 36, STEEL, SCREEN)
        elif 'eye' in blob:
            k.cyl(w / 2, h / 2, min(w, h) * 0.16, z, z + 36, 'plumb', STEEL, sides=8)
            k.box(w * 0.15, h * 0.2, w * 0.85, h * 0.7, z + 32, z + 38, 'plumb', WHITE)
            k.cyl(w * 0.32, h * 0.4, 0.8, z + 36, z + 40, 'plumb', CHROME, sides=6)
            k.cyl(w * 0.68, h * 0.4, 0.8, z + 36, z + 40, 'plumb', CHROME, sides=6)
        else:
            k.box(w * 0.2, h * 0.15, w * 0.8, h * 0.85, z, z + 34, 'plumb', STEEL)
            k.box(w * 0.1, h * 0.05, w * 0.9, h * 0.55, z + 30, z + 36, 'plumb', WHITE)
            k.cyl(w / 2, h * 0.2, 0.6, z + 32, z + 38, 'plumb', CHROME, sides=6)
        return True
    if _has(blob, 'pedestal') and 'laundry' in blob:
        _drawers_any(k, w, h, z, 14, 1, STEEL, WHITE, mat='appliance')
        return True
    if _has(blob, 'folding', 'ironing'):
        if 'iron' in blob:
            k.legs(0, h * 0.15, w, h * 0.85, z, z + 30, 'furniture', STEEL, t=1.1, inset=1)
            k.box(0, h * 0.2, w, h * 0.8, z + 30, z + 32, 'furniture', '#d7d2c8')
            k.box(w * 0.15, h * 0.35, w * 0.4, h * 0.6, z + 32, z + 36, 'appliance', CHAR)
        else:
            _counter_run(k, w, h, z, 36)
        return True
    if _has(blob, 'disposal'):
        k.cyl(w / 2, h / 2, min(w, h) * 0.36, z + 8, z + 18, 'appliance', STEEL, sides=8)
        k.box(w * 0.3, h * 0.15, w * 0.7, h * 0.45, z + 16, z + 20, 'appliance', CHAR)
        return True
    if _has(blob, 'coat'):
        k.cyl(w / 2, h / 2, 1.3, z, z + 68, 'furniture', WOOD, sides=6)
        k.box(w * 0.15, h * 0.35, w * 0.85, h * 0.65, z + 58, z + 60, 'furniture', WOOD_DK)
        k.box(w * 0.2, h * 0.4, w * 0.35, h * 0.7, z + 48, z + 64, 'furniture', '#2a4a7a')
        return True
    if _has(blob, 'hamper', 'waste', 'basket'):
        _bin(k, w, h, z, 22 if 'hamper' in blob else 14, STEEL if 'waste' in blob else FABRIC, WOOD_LT)
        return True
    if _has(blob, 'mannequin'):
        k.cyl(w / 2, h / 2, min(w, h) * 0.12, z, z + 34, 'furniture', WOOD_LT, sides=6)
        k.box(w * 0.25, h * 0.3, w * 0.75, h * 0.7, z + 30, z + 52, 'furniture', '#2a4a7a')
        k.cyl(w / 2, h / 2, min(w, h) * 0.16, z + 52, z + 64, 'furniture', '#e7c8b0', sides=8)
        return True
    if _has(blob, 'iv pole', 'iv '):
        k.cyl(w / 2, h / 2, 0.7, z, z + 78, 'plumb', CHROME, sides=6)
        k.box(w * 0.2, h * 0.35, w * 0.8, h * 0.65, z + 70, z + 74, 'plumb', STEEL)
        return True
    if _has(blob, 'punch'):
        k.box(w * 0.35, h * 0.35, w * 0.65, h * 0.65, z + wall_h - 6, z + wall_h, 'appliance', CHAR)
        k.cyl(w / 2, h / 2, min(w, h) * 0.28, z + 36, z + wall_h - 8, 'furniture', INK, sides=8)
        return True
    if _has(blob, 'dart'):
        k.disc(w / 2, 0.2, z + 68, min(w, h) * 0.4, 0.8, 'y', 'furniture', INK, sides=12)
        k.disc(w / 2, -0.15, z + 68, min(w, h) * 0.26, 0.5, 'y', 'furniture', '#c4554a', sides=12)
        k.disc(w / 2, -0.35, z + 68, min(w, h) * 0.1, 0.4, 'y', 'furniture', WHITE, sides=8)
        return True
    if _has(blob, 'meter') and 'main' not in blob:
        _plate_at(k, w, h, z, 60, STEEL, GLASS, ph=8)
        k.disc(w / 2, h * 0.15, z + 60, min(w, h) * 0.28, 0.8, 'y', 'appliance', GLASS_DK, sides=10)
        return True
    if _has(blob, 'transformer'):
        _machine(k, w, h, z, 28, STEEL, CHAR)
        return True
    if _has(blob, 'ground rod', 'grounding', 'electrode'):
        k.cyl(w / 2, h / 2, 0.6, z, z + 10, 'shape', STEEL, sides=6)
        k.box(w * 0.2, h * 0.2, w * 0.8, h * 0.8, z + 8, z + 10, 'shape', CHAR)
        return True
    if _has(blob, 'conduit', 'riser') and 'pole' not in blob:
        k.cyl(w / 2, h / 2, 1.1, z, z + wall_h, 'appliance', STEEL, sides=6)
        k.box(w * 0.2, h * 0.2, w * 0.8, h * 0.8, z + wall_h - 8, z + wall_h + 2, 'appliance', CHAR)
        return True
    if _has(blob, 'utility pole', 'pole'):
        k.cyl(w / 2, h / 2, 1.6, z, z + 240, 'shape', WOOD_DK, sides=6)
        k.box(0, h * 0.35, w, h * 0.65, z + 210, z + 214, 'shape', WOOD)
        return True
    if _has(blob, 'junction', 'pull box', 'surge', 'ground bus', 'floor box', 'floor data'):
        if 'floor' in blob:
            k.box(w * 0.15, h * 0.15, w * 0.85, h * 0.85, z, z + 1.2, 'appliance', CHAR)
            k.box(w * 0.3, h * 0.35, w * 0.7, h * 0.55, z + 1.0, z + 1.6, 'appliance', STEEL)
        else:
            _wall_case(k, w, h, z, 42, 12 if min(w, h) < 14 else 20, STEEL, STEEL_DK)
        return True
    return False


def _generic(k, w, h, z, wall_h, blob, kw):
    if _special(k, w, h, z, wall_h, blob):
        return
    short = min(w, h)
    if max(w, h) >= 96 and short >= 36:
        _slab(k, w, h, z, wall_h, blob, kw)
        return
    if short <= 10:
        _plate_at(k, w, h, z, 48, PLATE, INK)
        return
    # Unknown indoor piece: a case with a front, not one blank prism.
    height = 30.0 if short < 36 else 36.0
    _drawers_any(k, w, h, z, height, 3 if short > 20 else 2, WOOD, WOOD_LT)


def _round(k, w, h, z, wall_h, blob, kw):
    if _special(k, w, h, z, wall_h, blob):
        return
    if _word(blob, 'light') or _has(blob, 'lamp'):
        _ceiling_shade(k, w, h, z, wall_h, deep=5)
        return
    r = max(1.2, min(w, h) * 0.42)
    height = 16.0 if max(w, h) < 36 else 8.0
    k.cyl(w / 2, h / 2, r, z, z + height, 'furniture', FABRIC, sides=10)
    k.cyl(w / 2, h / 2, r * 0.72, z + height - 1.2, z + height + 2.2, 'furniture', CUSHION, sides=10)


_BUILDERS = {
    'layout': _layout, 'mark': _mark, 'tree': _tree, 'shrub': _shrub,
    'stair': _stair, 'stair_l': _stair_l, 'stair_u': _stair_u, 'stair_spiral': _stair_spiral,
    'vehicle': _vehicle, 'door': _door, 'garage': _garage, 'window': _window,
    'bay': _bay, 'skylight': _skylight, 'glass_panel': _glass_panel,
    'bed': _bed, 'sofa': _sofa, 'chair': _chair, 'bench': _bench, 'ottoman': _ottoman,
    'table': _table, 'desk': _desk, 'tv': _tv, 'nightstand': _nightstand,
    'dresser': _dresser, 'wardrobe': _wardrobe, 'bookcase': _bookcase,
    'fridge': _fridge, 'range': _range, 'cooktop': _cooktop, 'hood': _hood,
    'microwave': _microwave, 'oven': _oven, 'dishwasher': _dishwasher, 'laundry': _laundry,
    'toilet': _toilet, 'bidet': _bidet, 'tub': _tub, 'hottub': _hottub, 'shower': _shower,
    'sink': _sink, 'cabinet': _cabinet, 'corner_cab': _corner_cab, 'appliance': _appliance_box,
    'light': _light, 'sconce': _sconce, 'recessed': _recessed, 'fan': _fan, 'track': _track,
    'outlet': _outlet, 'switch': _switch, 'panel': _panel, 'detector': _detector,
    'thermostat': _thermostat, 'water_heater': _water_heater, 'furnace': _furnace,
    'condenser': _condenser, 'baseboard': _baseboard, 'register': _register,
    'diffuser': _diffuser, 'fireplace': _fireplace, 'column': _column, 'beam': _beam,
    'insulation': _insulation, 'mirror': _mirror, 'med_cab': _med_cab, 'bar': _bar,
    'holder': _holder, 'valve': _valve, 'hose': _hose, 'meter': _meter, 'sump': _sump,
    'trap': _trap, 'drain': _drain, 'piano': _piano, 'rug': _rug,
    'treadmill': _treadmill, 'bike': _bike, 'elliptical': _elliptical, 'rower': _rower,
    'pool_table': _pool_table, 'game_table': _game_table, 'hoop': _hoop,
    'round': _round, 'generic': _generic,
    'slab': _slab, 'deck': _deck, 'pool': _pool, 'fence': _fence, 'shed': _shed,
    'pergola': _pergola, 'rock': _rock, 'tank': _tank, 'stump': _stump,
    'site_post': _site_post, 'stall': _stall, 'boat': _boat, 'site_wall': _fence,
}


def build_placed(faces, ftype, label, cat, w, h, rot, px, py, story, wall_h, draw_fn=None, z0=None):
    """Append one fixture. Returns the family name, or '' if the size is empty."""
    w, h = float(w), float(h)
    if w < 1.0 or h < 1.0:
        return ''
    kind = classify_fixture(ftype, label, cat, draw_fn)
    _name, kw = _meta(draw_fn)
    blob = _norm(f'{ftype} {label} {cat}')
    if kind == 'stair':
        if _has(blob, 'l shape') or _norm(ftype) in ('stairs l', 'st l'):
            kind = 'stair_l'
        elif 'spiral' in blob or kw.get('shape') == 'spiral':
            kind = 'stair_spiral'
    fn = _BUILDERS.get(kind, _generic)
    corner = lambda lx, ly, _w=w, _h=h, _r=rot, _x=px, _y=py: _xform(
        lx, ly, _w, _h, _r, _x, _y)
    z = (int(story) - 1) * float(wall_h) if z0 is None else float(z0)
    kit = Kit(faces, corner, int(story))
    before = len(faces)
    fn(kit, w, h, z, float(wall_h), blob, kw)
    if len(faces) == before:
        _generic(kit, w, h, z, float(wall_h), blob, kw)
    return kind
