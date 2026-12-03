"""Door access takeoff (owner t800u): stairs, landing, deck, porch, awning and the
concrete option for every exterior door whose access is DRAWN (a stored access key).
A door that only gets the automatic stairs adds nothing, so an old file's takeoff is
byte-identical.  Quantities come from the same plan the 3D view builds."""
from __future__ import annotations

import math

import door_access3d as da

CAT = 'Door Access'
WASTE = 1.10
PT = 'treated'


def drawn(cfg: dict) -> bool:
    """True when the door itself carries a stored access choice (not the old-file default)."""
    return bool(cfg) and (cfg.get('kind') in ('stairs', 'porch', 'deck')
                          or cfg.get('awning', 'none') != 'none'
                          or cfg.get('roof', 'none') != 'none')


def _stock(lf_each: float) -> int:
    """Shortest stock length (ft) for a piece of lf_each feet."""
    for s in (8, 10, 12, 14, 16, 20):
        if lf_each <= s + 1e-6:
            return s
    return int(math.ceil(lf_each / 2.0) * 2)


def _pcs(total_lf, stock=None):
    return int(math.ceil(total_lf * WASTE / stock - 1e-9))


def _slope(pitch):
    return math.sqrt(1.0 + (pitch / 12.0) ** 2)


def plan_lines(p: dict, roofing: str = 'shingles') -> list[tuple]:
    """[(section, description, qty, unit, note)] for one door plan."""
    L: list[tuple] = []
    kind = p['kind']
    cfg = p['cfg']
    n, rise = p['n'], p['rise']
    W, D = p['W'], p['D']
    label = {'stairs': 'stairs + landing', 'porch': 'porch', 'deck': 'deck'}.get(kind, '')
    note = f"door access ({label or 'awning'})"
    concrete = cfg['mat'] == 'concrete'

    def add(sec, desc, qty, unit, nt=''):
        if qty and qty > 0:
            L.append((sec, desc, qty, unit, (nt + '; ' if nt else '') + note))

    if kind != 'none':
        # ---- stairs -------------------------------------------------------------
        if n:
            run = (n - 1) * da.TREAD_RUN
            sl = math.hypot(rise, run) / 12.0 + 1.0
            sw = da.STAIR_W
            if not concrete:
                s = _stock(sl)
                add('Stairs', f'2x12x{s} treated stair stringer (3 per stair)', 3, 'pcs',
                    f'{n} risers, rise {rise:.1f} in, run {run:.1f} in')
                tl = 2 * (n - 1) * sw / 12.0
                add('Stairs', '5/4x6x8 treated stair tread board (2 per tread)', _pcs(tl, 8), 'pcs',
                    f'{n - 1} treads x 43 in')
                add('Stairs', '1x8x8 PT riser board', _pcs(n * sw / 12.0, 8), 'pcs', f'{n} risers x 43 in')
                add('Stairs', 'Simpson stair stringer connector LSC', 3, 'pcs', 'stringer to rim')
                add('Concrete', 'Concrete stair landing pad 43 x 36 x 4 in (80 lb bags)',
                    int(math.ceil(sw * 36 * 4 / 1728.0 / 0.6)), 'bags', 'bottom step bearing pad')
                add('Fasteners', 'Deck screws 3" exterior (1 lb box)',
                    int(math.ceil(((n - 1) * 2 * 8 + n * 6) / 90.0)), 'lb', 'treads and risers')
        # ---- platform / landing / deck / porch floor ---------------------------------
        if rise > 0 or kind in ('deck', 'porch'):
            if concrete:
                cy = (W * D * rise / 46656.0)
                for i in range(1, n):
                    cy += da.STAIR_W * da.TREAD_RUN * (rise - i * rise / max(n, 1)) / 46656.0
                cy = round(cy, 2)
                add('Concrete', 'Ready-mix concrete 3000 psi (cubic yard)', round(cy * 1.10, 2), 'cy',
                    f'{W:.0f} x {D:.0f} in landing, rise {rise:.1f} in, plus {n} steps, 10% waste')
                area = W * D / 144.0 + n * da.STAIR_W * da.TREAD_RUN / 144.0
                add('Concrete', '#4 rebar 20 ft, 12 in grid', int(math.ceil(area * 2 / 20.0 * WASTE)), 'pcs',
                    f'{area:.0f} sqft')
                add('Concrete', 'Compacted gravel base 4 in (cubic yard)',
                    round(area * 4 / 12.0 / 27.0 * 1.15, 2), 'cy', f'{area:.0f} sqft')
                add('Concrete', '2x6x8 form board', int(math.ceil((2 * (W + D) / 12.0) / 8 * WASTE)), 'pcs',
                    'perimeter forms')
            else:
                nj = int(math.ceil(W / 16.0)) + 1
                size = '2x10' if D > 96 else '2x8'
                s = _stock(D / 12.0)
                add('Deck', f'{size}x{s} treated joist @16 in oc', nj, 'pcs', f'{W:.0f} in wide, {D:.0f} in deep')
                sr = _stock(W / 12.0)
                add('Deck', f'{size}x{sr} treated ledger board', 1, 'pcs', 'bolted to the wall')
                add('Deck', f'{size}x{sr} treated rim / band board', int(math.ceil(W / 12.0 / sr * 1.0 - 1e-9)), 'pcs', 'outer band')
                add('Deck', f'{size}x{s} treated side rim board', 2, 'pcs', 'both sides')
                if D > 96:
                    add('Deck', f'2x10x{sr} treated beam (doubled)', 2 * int(math.ceil(W / 12.0 / sr)), 'pcs', 'outer beam, 2 plies')
                add('Fasteners', 'Joist hanger LUS28', 2 * nj, 'pcs', 'ledger and rim ends')
                add('Fasteners', '1/2" x 4" structural ledger screw (LedgerLOK)',
                    2 * int(math.ceil(W / 16.0)), 'pcs', '2 rows @16 in')
                add('Fasteners', 'Self-adhesive ledger flashing 6 in (ft)', int(math.ceil(W / 12.0)), 'ft', 'above and behind the ledger')
                add('Fasteners', 'Hurricane tie H2.5A', nj, 'pcs', 'joist to beam / rim')
                sf = W * D / 144.0
                lf = sf * 12.0 / 5.625
                add('Deck', '5/4x6x12 treated decking (1/8 in gaps)', _pcs(lf, 12), 'pcs',
                    f'{sf:.1f} sqft, 5.5 in face + gap, 10% waste')
                add('Deck', '5/4x6x12 rim fascia board', _pcs((2 * D + W) / 12.0, 12), 'pcs', 'outside of the rim')
                add('Fasteners', 'Deck screws 3" exterior (1 lb box)', int(math.ceil(sf / 20.0)), 'lb', f'{sf:.0f} sqft decking')
                add('Fasteners', 'Joist hanger nails 1-1/2" 10d (1 lb)', max(1, int(math.ceil(2 * nj / 12.0))), 'lb', 'hangers')
        # ---- posts and footings (raised) ------------------------------------------------
        if rise > 6 and not concrete:
            posts = max(2, int(math.ceil(W / 96.0)) + 1) + (2 if D > 96.0 else 0)
            plen = _stock((rise + 36.0 + (96.0 if cfg['roof'] != 'none' and kind == 'porch' else 0.0)) / 12.0)
            add('Footings', f'6x6x{plen} treated post', posts, 'pcs', f'rise {rise:.1f} in')
            add('Footings', '12 in sonotube footing form 4 ft', posts, 'pcs', '12 in dia x 42 in')
            add('Footings', 'Concrete 80 lb bag (12 in x 42 in footing)', int(math.ceil(posts * 3.3 / 0.6)), 'bags',
                f'{posts} footings')
            add('Footings', 'Post base ABU66', posts, 'pcs', 'footing to post')
            add('Fasteners', 'Beam-to-post / post cap BC60', posts, 'pcs', '6x6 post caps')
            add('Fasteners', '1/2" x 8" carriage bolt kit', posts * 2, 'pcs', 'beam to post')
        # ---- guards, handrails, balusters ----------------------------------------------
        q = da.quantities(p)
        lf = q.get('railing_lf', 0.0)
        if lf > 0:
            guard = rise > da.GUARD_TRIGGER
            spans = int(math.ceil(lf / 6.0))
            add('Walls', '2x4x8 treated top / bottom rail', _pcs(lf * 2, 8), 'pcs', f'{lf:.1f} lf of {"guard" if guard else "handrail"}')
            bal = int(math.ceil(lf * 12.0 / (1.5 + da.BAL_CLEAR_MAX)))
            add('Walls', '2x2x36 treated baluster (3-3/4 in max gap)', bal, 'pcs', f'{lf:.1f} lf')
            add('Walls', '4x4x8 treated rail post', spans + 1, 'pcs', 'rail posts @ 6 ft')
            add('Walls', '4x4 post cap (rail post)', spans + 1, 'pcs', 'one per rail post')
            add('Fasteners', '3-1/2" structural post screw', (spans + 1) * 4, 'pcs', 'rail posts')
            if not guard:
                add('Walls', '2x4x8 treated handrail (stair)', _pcs(lf, 8), 'pcs', 'graspable rail')
    # ---- roofs: porch roof or awning ----------------------------------------------------
    roof = cfg['roof'] if kind == 'porch' else 'none'
    aw = p['awning'] if roof == 'none' else 'none'
    if roof != 'none' or aw != 'none':
        form = roof if roof != 'none' else aw
        if roof != 'none':
            wa = W
            da_ = D
            pitch = cfg.get('pitch') or (da.PITCH_DEFAULT['gable'] if form == 'gable' else da.PITCH_DEFAULT['lean_to'])
            what = 'porch roof'
        else:
            wa = p['dw'] + 24.0
            da_ = cfg['depth'] or da.AWN_DEPTH_DEFAULT
            pitch = cfg.get('pitch') or (da.PITCH_DEFAULT['gable'] if form == 'gable' else da.PITCH_DEFAULT['lean_to'])
            what = 'door awning'
        sl = _slope(pitch)
        nt = f'{what}, {form.replace("_", "-")} {pitch:g}/12, {wa:.0f} x {da_:.0f} in'
        rsize = '2x6' if da_ > 48 else '2x4'
        if form == 'lean_to':
            nr = int(math.ceil(wa / 24.0)) + 1
            rl = (da_ * sl + 6.0) / 12.0
            area = wa * da_ * sl / 144.0
            add('Roof', f'{rsize}x{_stock(rl)} treated rafter @24 in oc', nr, 'pcs', nt)
            add('Roof', f'{rsize}x{_stock(wa / 12.0)} ledger / wall plate', 1, 'pcs', nt)
            edge = wa / 12.0 + 2 * da_ * sl / 12.0
        else:
            ne = int(math.ceil(da_ / 24.0)) + 1
            rl = ((wa / 2.0) * sl + 6.0) / 12.0
            area = wa * da_ * sl / 144.0
            add('Roof', f'{rsize}x{_stock(rl)} rafter @24 in oc (pairs)', 2 * ne, 'pcs', nt)
            add('Roof', f'2x6x{_stock(da_ / 12.0)} ridge board', 1, 'pcs', nt)
            add('Roof', f'2x4x{_stock(wa / 12.0)} collar tie / rafter tie', ne, 'pcs', nt)
            edge = 2 * da_ / 12.0 + 2 * (wa / 2.0) * sl / 12.0 * 2 / 2.0
        if aw != 'none':
            add('Roof', '2x4x8 knee brace (awning, 2 each)', 2 * 1, 'pcs', '45 deg brace to the wall')
        if roof != 'none':
            add('Roof', '2x10x12 treated porch roof beam (doubled)', 2 * int(math.ceil(W / 12.0 / 12)), 'pcs', nt)
        add('Roof', '1/2" CDX roof sheathing 4x8', int(math.ceil(area * WASTE / 32.0)), 'sheets', f'{area:.0f} sqft; {nt}')
        if roofing == 'metal':
            add('Roofing', 'Metal roof panel 29 ga (sqft)', round(area * 1.10, 1), 'sqft', nt)
            add('Roofing', 'Metal roof screws w/ washer (250 ct)', int(math.ceil(area / 100.0)), 'pcs', nt)
        else:
            add('Roofing', 'Architectural shingles (squares)', round(area * 1.15 / 100.0, 2), 'squares', nt)
            add('Roofing', 'Roofing nails 1-3/4" (5 lb box)', 1, 'box', nt)
        add('Roofing', 'Synthetic roof underlayment (400 sqft roll)', int(math.ceil(area * 1.1 / 400.0)), 'rolls', nt)
        add('Roofing', 'Drip edge (10 ft section)', int(math.ceil(edge * WASTE / 10.0)), 'pcs', nt)
        add('Roofing', 'Step / wall flashing (10 ft)', int(math.ceil(wa / 120.0 + 0.001)), 'pcs', 'roof to wall')
        add('Fasteners', 'Hurricane tie H2.5A (rafters)', (nr if form == 'lean_to' else 2 * ne), 'pcs', nt)
        add('Fasteners', '3" framing screws (1 lb)', 2, 'lb', nt)
    return L


def door_access_plans(items, settings, wall_h, structure='stick'):
    """Plans for the doors whose access is drawn, from the same walls the 3D view uses."""
    try:
        import viewer3d as v
    except Exception:
        return []
    kind = {'slab': 'slab', 'footer_block': 'crawl', 'concrete_wall': 'poured',
            'posts': 'piers'}.get(str(getattr(settings, 'foundation_type', '') or ''), 'slab')
    its, _n = v._prepare([dict(d) for d in items], 1)
    if not any(d.get('type') == 'door' and any(k in d for k in da.DOOR_KEYS) for d in its):
        return []
    bb = v._bbox_of(its)
    prev = v._RICH
    v._RICH = True
    try:
        walls = v._build_walls([], its, float(wall_h), 0, 0, 'none')
        plans = da.plan_door_access(v, walls, bb, v._grade_z(kind), structure)
    finally:
        v._RICH = prev
    return [p for p in plans if p.get('drawn')]


def add_to_report(report, items, settings, wall_h, structure='stick'):
    roofing = str(getattr(settings, 'roofing_type', 'shingles') or 'shingles')
    for p in door_access_plans(items, settings, wall_h, structure):
        for sec, desc, qty, unit, nt in plan_lines(p, roofing):
            report.add(CAT, desc, qty, unit, nt, section=sec)
