"""Door access takeoff (owner t800u, t801u): stairs, landing, deck, porch, awning and the
concrete / precast options for every exterior door access the user added.  Nothing is
listed for a door that has no access.  Quantities come from the same plan the 3D view
builds, and every option (material, deck colour, joists, beam, footings, rails, balusters,
caps, lattice, skirt boards, open risers, awning supports and roofing) changes the lines."""
from __future__ import annotations

import math
from takeoff_rules import ceil_qty

import door_access3d as da

CAT = 'Door Access'
WASTE = 1.10
PT = 'treated'

_MAT_NAME = {'wood': 'treated', 'cedar': 'cedar', 'composite': 'composite', 'pvc': 'PVC',
             'concrete': 'concrete', 'precast': 'precast'}


def drawn(cfg: dict) -> bool:
    """True when the door carries added access (stairs, porch, deck, porch roof or awning)."""
    return bool(cfg) and (cfg.get('kind') in ('stairs', 'porch', 'deck')
                          or cfg.get('awning', 'none') != 'none'
                          or cfg.get('roof', 'none') != 'none')


def _stock(lf_each: float) -> int:
    """Shortest stock length (ft) for a piece of lf_each feet."""
    for s in (8, 10, 12, 14, 16, 20):
        if lf_each <= s + 1e-6:
            return s
    return int(ceil_qty(lf_each / 2.0) * 2)


def _pcs(total_lf, stock=None, waste=WASTE):
    return int(ceil_qty(total_lf * waste / stock - 1e-9))


def _slope(pitch):
    return math.sqrt(1.0 + (pitch / 12.0) ** 2)


def plan_lines(p: dict, roofing: str = 'shingles') -> list[tuple]:
    """[(section, description, qty, unit, note)] for one door plan."""
    L: list[tuple] = []
    kind = p['kind']
    cfg = p['cfg']
    n, rise = p['n'], p['rise']
    W, D = p['W'], p['D']
    sw, run = p['sw'], p['run']
    label = {'stairs': 'stairs + landing', 'porch': 'porch', 'deck': 'deck'}.get(kind, '')
    note = f"door access ({label or 'awning'})"
    mat = cfg['mat']
    concrete = mat == 'concrete'
    precast = mat == 'precast'
    solid = concrete or precast
    comp = mat in ('composite', 'pvc')
    mname = _MAT_NAME[mat]
    color = cfg['color'] or ('brown' if mat == 'composite' else 'gray')

    def add(sec, desc, qty, unit, nt=''):
        if qty and qty > 0:
            L.append((sec, desc, qty, unit, (nt + '; ' if nt else '') + note))

    if kind != 'none':
        sdir = p['dir'] if n else 'none'
        # ---- stairs -------------------------------------------------------------
        if n:
            run_len = (n - 1) * run
            sl = math.hypot(rise, run_len) / 12.0 + 1.0
            where = {'out': 'straight out', 'left': 'to the left', 'right': 'to the right'}[sdir]
            snote = f'{n} risers, rise {rise:.1f} in, run {run_len:.1f} in, {sw:.0f} in wide, {where}'
            if precast:
                add('Stairs', f'Precast concrete steps, {n} risers x {sw:.0f} in wide', 1, 'ea', snote)
                add('Concrete', 'Compacted gravel base 4 in (cubic yard)',
                    round((sw + 12) * (run_len + 48) * 4 / 1728.0 / 27.0 * 1.15, 2), 'cy', 'under the steps')
            elif not concrete:
                s = _stock(sl)
                ns = da.stringer_count(cfg, sw)
                add('Stairs', f'2x12x{s} treated stair stringer ({ns} @ {12 if comp else 16} in oc)', ns, 'pcs', snote)
                per = max(2, int(ceil_qty((run + da.TREAD_LIP - 0.25) / 5.625)))
                tl = per * (n - 1) * sw / 12.0
                if mat == 'wood':
                    tread = '5/4x6x8 treated stair tread board'
                elif mat == 'cedar':
                    tread = '5/4x6x8 cedar stair tread board'
                else:
                    tread = f'Composite {color} stair tread board 5.5 in x 8 ft' if mat == 'composite' \
                        else f'PVC {color} stair tread board 5.5 in x 8 ft'
                add('Stairs', f'{tread} ({per} per tread)', _pcs(tl, 8), 'pcs', f'{n - 1} treads x {sw:.0f} in')
                if not cfg['open']:
                    if mat == 'wood':
                        riser = '1x8x8 PT riser board'
                    elif mat == 'cedar':
                        riser = '1x8x8 cedar riser board'
                    else:
                        riser = f'{mname.capitalize()} {color} riser board 8 ft'
                    add('Stairs', riser, _pcs(n * sw / 12.0, 8), 'pcs', f'{n} risers x {sw:.0f} in, closed risers')
                if cfg['skirt']:
                    sk = f'{mname.capitalize()} stair skirt board 2x12x{_stock(sl)}' if mat != 'wood' \
                        else f'2x12x{_stock(sl)} treated stair skirt board'
                    add('Stairs', sk, 2, 'pcs', 'both sides of the flight')
                add('Stairs', 'Simpson stair stringer connector LSC', ns, 'pcs', 'stringer to rim')
                add('Concrete', f'Concrete stair landing pad {sw:.0f} x 36 x 4 in (80 lb bags)',
                    int(ceil_qty(sw * 36 * 4 / 1728.0 / 0.6)), 'bags', 'bottom step bearing pad')
                if comp:
                    nclip = int(ceil_qty((n - 1) * per * (ns))) 
                    add('Fasteners', 'Composite hidden fastener clips + screws (90 ct)',
                        int(ceil_qty(nclip / 90.0)), 'box', 'stair treads')
                else:
                    add('Fasteners', 'Deck screws 3" exterior (1 lb box)',
                        int(ceil_qty(((n - 1) * per * 8 + (0 if cfg['open'] else n * 6)) / 90.0)), 'lb',
                        'treads and risers')
        # ---- platform / landing / deck / porch floor ---------------------------------
        if rise > 0 or kind in ('deck', 'porch'):
            if solid:
                area = W * D / 144.0 + n * sw * run / 144.0
                if concrete:
                    cy = (W * D * rise / 46656.0)
                    for i in range(1, n):
                        cy += sw * run * (rise - i * rise / max(n, 1)) / 46656.0
                    cy = round(cy, 2)
                    add('Concrete', 'Ready-mix concrete 3000 psi (cubic yard)', round(cy * 1.10, 2), 'cy',
                        f'{W:.0f} x {D:.0f} in landing, rise {rise:.1f} in, plus {n} steps, 10% waste')
                    add('Concrete', '#4 rebar 20 ft, 12 in grid', int(ceil_qty(area * 2 / 20.0 * WASTE)), 'pcs',
                        f'{area:.0f} sqft')
                    add('Concrete', '2x6x8 form board', int(ceil_qty((2 * (W + D) / 12.0) / 8 * WASTE)), 'pcs',
                        'perimeter forms')
                else:
                    add('Concrete', f'Precast concrete landing slab {W:.0f} x {D:.0f} in', 1, 'ea',
                        f'{W:.0f} x {D:.0f} in, top {rise:.1f} in above grade')
                    fill = W * D * max(rise - 4.0, 0.0) / 46656.0 * 1.15
                    add('Concrete', 'Compacted gravel fill under precast landing (cubic yard)', round(fill, 2), 'cy',
                        f'{W:.0f} x {D:.0f} in, {rise:.1f} in up')
                add('Concrete', 'Compacted gravel base 4 in (cubic yard)',
                    round(area * 4 / 12.0 / 27.0 * 1.15, 2), 'cy', f'{area:.0f} sqft')
            else:
                jsz = cfg['joist'] or ('2x10' if D > 96 else '2x8')
                sp = cfg['sp'] or 16
                nj = int(ceil_qty(W / float(sp))) + 1
                size = jsz
                s = _stock(D / 12.0)
                add('Deck', f'{size}x{s} treated joist @{sp} in oc', nj, 'pcs', f'{W:.0f} in wide, {D:.0f} in deep')
                sr = _stock(W / 12.0)
                add('Deck', f'{size}x{sr} treated ledger board', 1, 'pcs', 'bolted to the wall')
                add('Deck', f'{size}x{sr} treated rim / band board', int(ceil_qty(W / 12.0 / sr * 1.0 - 1e-9)), 'pcs', 'outer band')
                add('Deck', f'{size}x{s} treated side rim board', 2, 'pcs', 'both sides')
                beam = cfg['beam'] or ('2x10x2' if D > 96 else '')
                if beam:
                    bs, bplies = '2x' + beam.split('x')[1], int(beam.split('x')[2])
                    add('Deck', f'{bs}x{sr} treated beam ({bplies}-ply)', bplies * int(ceil_qty(W / 12.0 / sr)), 'pcs',
                        f'outer beam, {bplies} plies')
                add('Fasteners', 'Joist hanger LUS28', 2 * nj, 'pcs', 'ledger and rim ends')
                add('Fasteners', '1/2" x 4" structural ledger screw (LedgerLOK)',
                    2 * int(ceil_qty(W / 16.0)), 'pcs', '2 rows @16 in')
                add('Fasteners', 'Self-adhesive ledger flashing 6 in (ft)', int(ceil_qty(W / 12.0)), 'ft', 'above and behind the ledger')
                add('Fasteners', 'H2.5A tie, door access joist to beam / rim', nj, 'pcs', 'joist to beam / rim')
                sf = W * D / 144.0
                lf = sf * 12.0 / 5.625
                waste = 1.15 if cfg['picture'] else WASTE
                perp = cfg['boards'] == 'perp'
                st = _stock((D if perp else W) / 12.0)
                if mat == 'wood':
                    dk = f'5/4x6x{st} treated decking (1/8 in gaps)'
                elif mat == 'cedar':
                    dk = f'5/4x6x{st} cedar decking (1/8 in gaps)'
                elif mat == 'composite':
                    dk = f'Composite decking {color} 5.5 in x {st} ft (grooved edge)'
                else:
                    dk = f'PVC decking {color} 5.5 in x {st} ft (grooved edge)'
                opts = ['boards run out from the wall' if perp else 'boards run along the wall']
                if cfg['picture']:
                    opts.append('picture-frame border, 15% waste')
                add('Deck', dk, _pcs(lf, st, waste), 'pcs', f'{sf:.1f} sqft, ' + ', '.join(opts))
                fl = (2 * D + W) / 12.0
                if mat == 'wood':
                    add('Deck', '5/4x6x12 rim fascia board', _pcs(fl, 12), 'pcs', 'outside of the rim')
                else:
                    add('Deck', f'{mname.capitalize()} {color if comp else ""} rim fascia board 12 ft'.replace('  ', ' '),
                        _pcs(fl, 12), 'pcs', 'outside of the rim')
                if comp:
                    nb = int(ceil_qty(D * 12.0 / 5.625 / 12.0)) if not perp else int(ceil_qty(W / 5.625))
                    add('Fasteners', 'Composite hidden fastener clips + screws (90 ct)',
                        int(ceil_qty(nb * (nj) / 90.0)), 'box', f'{sf:.0f} sqft decking, 1 clip per joist crossing')
                else:
                    add('Fasteners', 'Deck screws 3" exterior (1 lb box)', int(ceil_qty(sf / 20.0)), 'lb', f'{sf:.0f} sqft decking')
                add('Fasteners', 'Joist hanger nails 1-1/2" 10d (1 lb)', max(1, int(ceil_qty(2 * nj / 12.0))), 'lb', 'hangers')
                # lattice skirting under a raised deck
                if cfg['lattice'] and rise > 12.0:
                    ht = max(rise - JD(jsz) - 2.0, 0.0)
                    opening = sw if (n and sdir == 'out') else (sw + 3.0 if n else 0.0)
                    llf = (2.0 * D + W - opening) / 12.0
                    sheets = int(ceil_qty(llf * ht / 12.0 / 32.0 * 1.15))
                    add('Deck', '4x8 lattice panel (privacy skirting)', sheets, 'sheets',
                        f'{llf:.1f} lf x {ht:.0f} in high skirt')
                    add('Deck', '2x2x8 treated lattice frame', _pcs(llf * 2 + ht / 12.0 * 4, 8), 'pcs', 'top and bottom frame')
        # ---- posts and footings (raised) ------------------------------------------------
        if rise > 6 and not solid:
            posts = max(2, int(ceil_qty(W / 96.0)) + 1) + (2 if D > 96.0 else 0)
            plen = _stock((rise + 36.0 + (96.0 if cfg['roof'] != 'none' and kind == 'porch' else 0.0)) / 12.0)
            fk = cfg['footing']
            add('Footings', f'6x6x{plen} treated post', posts, 'pcs', f'rise {rise:.1f} in')
            if fk == 'sonotube':
                add('Footings', '12 in sonotube footing form 4 ft', posts, 'pcs', '12 in dia x 42 in')
                add('Footings', 'Concrete 80 lb bag (12 in x 42 in footing)', int(ceil_qty(posts * 3.3 / 0.6)), 'bags',
                    f'{posts} footings')
                add('Footings', 'Post base ABU66', posts, 'pcs', 'footing to post')
            elif fk == 'pier':
                add('Footings', 'Precast concrete deck pier block 12 x 12 x 8 in', posts, 'pcs', 'on compacted gravel')
                add('Footings', 'Compacted gravel pad 12 in (cubic yard)', round(posts * 2.0 * 2.0 * 1.0 / 27.0 * 1.15, 2),
                    'cy', f'{posts} pads')
                add('Footings', 'Post base ABU66', posts, 'pcs', 'pier to post')
            else:
                add('Footings', 'Helical pile 2-7/8 in x 5 ft with post bracket', posts, 'pcs',
                    f'{posts} piles, no concrete')
            add('Fasteners', 'Beam-to-post / post cap BC60', posts, 'pcs', '6x6 post caps')
            add('Fasteners', '1/2" x 8" carriage bolt kit', posts * 2, 'pcs', 'beam to post')
        # ---- guards, handrails, balusters ----------------------------------------------
        q = da.quantities(p)
        lf = q.get('railing_lf', 0.0)
        if lf > 0:
            guard = rise > da.GUARD_TRIGGER
            spans = int(ceil_qty(lf / 6.0))
            rm, bal, cap = cfg['rail_mat'], cfg['bal'], cfg['cap']
            what = f'{lf:.1f} lf of {"guard" if guard else "handrail"}'
            if rm == 'wood':
                rdesc = '2x4x8 cedar top / bottom rail' if mat == 'cedar' else '2x4x8 treated top / bottom rail'
                add('Walls', rdesc, _pcs(lf * 2, 8), 'pcs', what)
                pdesc = '4x4x8 cedar rail post' if mat == 'cedar' else '4x4x8 treated rail post'
            elif rm == 'composite':
                add('Walls', 'Composite rail (top + bottom) 6 ft section', spans, 'pcs', what)
                pdesc = '4x4x8 composite-sleeved rail post'
            else:
                add('Walls', 'Aluminum rail (top + bottom) 6 ft section, black', spans, 'pcs', what)
                pdesc = 'Aluminum rail post 2-1/2 in x 42 in, black'
            if bal == 'wood':
                bd = '2x2x36 cedar baluster (3-3/4 in max gap)' if mat == 'cedar' else '2x2x36 treated baluster (3-3/4 in max gap)'
                add('Walls', bd, int(ceil_qty(lf * 12.0 / (da.BAL_W + da.BAL_CLEAR_MAX))), 'pcs', f'{lf:.1f} lf')
            elif bal == 'composite':
                # Barndo walk bug 10: composite rail kits use composite balusters, not 2x2 wood.
                add('Walls', 'Composite baluster 1-1/4 in sq x 32 in, color-matched (3-3/4 in max gap)',
                    int(ceil_qty(lf * 12.0 / (da.COMP_BAL_W + da.BAL_CLEAR_MAX))), 'pcs', f'{lf:.1f} lf')
            elif bal in ('metal_sq', 'metal_round'):
                nb = int(ceil_qty(lf * 12.0 / (0.75 + da.BAL_CLEAR_MAX)))
                bd = 'Metal square baluster 3/4 in x 32 in, black' if bal == 'metal_sq' \
                    else 'Round metal baluster 5/8 in x 32 in, black'
                add('Walls', bd + ' (3-3/4 in max gap)', nb, 'pcs', f'{lf:.1f} lf')
                add('Walls', 'Baluster connector set (50 ct)', int(ceil_qty(nb * 2 / 50.0)), 'box', 'top and bottom rail')
            else:
                rows = int(ceil_qty((da.GUARD_H - 7.5) / 3.0))
                add('Walls', 'Cable rail 1/8 in stainless cable (ft)', int(ceil_qty(lf * rows * 1.1)), 'ft',
                    f'{rows} runs @ 3 in, {lf:.1f} lf')
                add('Walls', 'Cable rail tensioner + end fitting set', 2 * rows * spans, 'pcs', f'{rows} runs x {spans} spans')
            add('Walls', pdesc, spans + 1, 'pcs', 'rail posts @ 6 ft')
            if cap == 'pyramid':
                add('Walls', '4x4 post cap, dark pyramid (rail post)', spans + 1, 'pcs', 'one per rail post')
            elif cap == 'flat':
                add('Walls', '4x4 post cap, flat (rail post)', spans + 1, 'pcs', 'one per rail post')
            add('Fasteners', '3-1/2" structural post screw', (spans + 1) * 4, 'pcs', 'rail posts')
            if not guard:
                hd = {'wood': '2x4x8 treated handrail (stair)', 'composite': 'Composite handrail 6 ft (stair)',
                      'metal': 'Aluminum handrail 6 ft (stair), black'}[rm]
                add('Walls', hd, _pcs(lf, 8) if rm == 'wood' else spans, 'pcs', 'graspable rail')
    # ---- roofs: porch roof or awning ----------------------------------------------------
    roof = cfg['roof'] if kind == 'porch' else 'none'
    aw = p.get('aw') if roof == 'none' else None
    if roof != 'none' or aw:
        form = roof if roof != 'none' else aw['style']
        if roof != 'none':
            wa = W + 12.0
            da_ = p['gap'] + D + 8.0
            pitch = cfg.get('roof_pitch') or cfg.get('pitch') or da.PITCH_DEFAULT[form]
            what = 'porch roof'
            rf = roofing
        else:
            wa = aw['w']
            da_ = aw['depth']
            pitch = aw['pitch']
            what = 'door awning'
            rf = 'metal' if cfg['aw_roofing'] == 'metal' else roofing
        sl = _slope(pitch)
        nt = f'{what}, {form.replace("_", "-")} {pitch:g}/12, {wa:.0f} x {da_:.0f} in'
        rsize = '2x6' if da_ > 48 else '2x4'
        if form == 'lean_to':
            nr = int(ceil_qty(wa / 24.0)) + 1
            rl = (da_ * sl + 6.0) / 12.0
            area = wa * da_ * sl / 144.0
            add('Roof', f'{rsize}x{_stock(rl)} treated rafter @24 in oc', nr, 'pcs', nt)
            add('Roof', f'{rsize}x{_stock(wa / 12.0)} ledger / wall plate', 1, 'pcs', nt)
            edge = wa / 12.0 + 2 * da_ * sl / 12.0
        else:
            ne = int(ceil_qty(da_ / 24.0)) + 1
            rl = ((wa / 2.0) * sl + 6.0) / 12.0
            area = wa * da_ * sl / 144.0
            add('Roof', f'{rsize}x{_stock(rl)} rafter @24 in oc (pairs)', 2 * ne, 'pcs', nt)
            add('Roof', f'2x6x{_stock(da_ / 12.0)} ridge board', 1, 'pcs', nt)
            add('Roof', f'2x4x{_stock(wa / 12.0)} collar tie / rafter tie', ne, 'pcs', nt)
            edge = 2 * da_ / 12.0 + 2 * (wa / 2.0) * sl / 12.0 * 2 / 2.0
        if aw:
            sup = cfg['aw_support']
            if sup == 'knee':
                add('Roof', '2x4x8 knee brace (awning, 2 each)', 2 * 1, 'pcs', '45 deg brace to the wall')
            elif sup == 'brackets':
                add('Roof', 'Steel awning bracket, black (pair)', 1, 'pair', 'wall to two thirds of the depth')
            elif sup == 'posts':
                post_h = p['door_h'] + aw['mount'] + (1.0 if p['kind'] != 'none' else p['z_thr'] - p['grade'])
                add('Roof', f'4x4x{_stock(post_h / 12.0 + 1.0)} treated awning post', 2, 'pcs', 'front corners')
                add('Footings', 'Post base ABU44 (awning post)', 2, 'pcs', 'front corners')
        if roof != 'none':
            bsz = 'x'.join(['2', '10'])
            add('Roof', f'4x4x{_stock((da.PORCH_ROOF_H / 12.0) + 1.0)} treated porch roof post'
                if cfg['post'] == 4 else f'6x6x{_stock((da.PORCH_ROOF_H / 12.0) + 1.0)} treated porch roof post',
                2, 'pcs', nt)
            add('Roof', f'{bsz}x12 treated porch roof beam (doubled)', 2 * int(ceil_qty(W / 12.0 / 12)), 'pcs', nt)
            if cfg['ceiling'] == 'beadboard':
                add('Roof', 'Beadboard porch ceiling panel 4x8 (PVC)', int(ceil_qty(wa * da_ / 144.0 * 1.1 / 32.0)),
                    'sheets', nt)
        add('Roof', '1/2" CDX roof sheathing 4x8', int(ceil_qty(area * WASTE / 32.0)), 'sheets', f'{area:.0f} sqft; {nt}')
        if rf == 'metal':
            add('Roofing', 'Metal roof panel 29 ga (sqft)', round(area * 1.10, 1), 'sqft', nt)
            add('Roofing', 'Metal roof screws w/ washer (250 ct)', int(ceil_qty(area / 100.0)), 'pcs', nt)
        else:
            add('Roofing', 'Architectural shingles (squares)', round(area * 1.15 / 100.0, 2), 'squares', nt)
            add('Roofing', 'Roofing nails 1-3/4" (5 lb box)', 1, 'box', nt)
        add('Roofing', 'Synthetic roof underlayment (400 sqft roll)', int(ceil_qty(area * 1.1 / 400.0)), 'rolls', nt)
        add('Roofing', 'Drip edge (10 ft section)', int(ceil_qty(edge * WASTE / 10.0)), 'pcs', nt)
        add('Roofing', 'Step / wall flashing (10 ft)', int(ceil_qty(wa / 120.0 + 0.001)), 'pcs', 'roof to wall')
        add('Fasteners', 'H2.5A tie, door access rafter to plate', (nr if form == 'lean_to' else 2 * ne), 'pcs', nt)
        add('Fasteners', '3" framing screws (1 lb)', 2, 'lb', nt)
    return L


def JD(size):
    return da.JOIST_DEPTH.get(size, 7.25)


def door_access_plans(items, settings, wall_h, structure='stick'):
    """Plans for the doors that carry added access, from the same walls the 3D view uses."""
    try:
        import viewer3d as v
    except Exception:
        return []
    kind = {'slab': 'slab', 'footer_block': 'crawl', 'concrete_wall': 'poured',
            'posts': 'piers'}.get(str(getattr(settings, 'foundation_type', '') or ''), 'slab')
    its, _n = v._prepare([dict(d) for d in items], 1)
    if not any(d.get('type') == 'door' and da.is_drawn({k: d[k] for k in da.DOOR_KEYS if k in d})
               for d in its):
        return []                         # nothing added: nothing listed (and nothing built here)
    bb = v._bbox_of(its)
    prev = v._RICH
    v._RICH = True
    try:
        walls = v._build_walls([], its, float(wall_h), 0, 0, 'none')
        # The project's crawl / post height, not the 3D defaults (B4-10).
        plans = da.plan_door_access(v, walls, bb, v.framing_layout.grade_z(kind, settings),
                                    structure)
    finally:
        v._RICH = prev
    return plans


def add_to_report(report, items, settings, wall_h, structure='stick'):
    roofing = str(getattr(settings, 'roofing_type', 'shingles') or 'shingles')
    for p in door_access_plans(items, settings, wall_h, structure):
        for sec, desc, qty, unit, nt in plan_lines(p, roofing):
            report.add(CAT, desc, qty, unit, nt, section=sec)
