"""Catalog data — Plumbing fixtures, valves & piping symbols."""

FIX = 'Plumbing Fixtures'
VAL = 'Plumbing Valves & Piping'


def rows():
    R = []

    # ── Toilets & bidets ──────────────────────────────────────────────────────
    R += [
        ('p_wc_elong',   'Toilet – Elongated',        FIX, 18, 30, 'toilet', 'WC'),
        ('p_wc_round',   'Toilet – Round Front',      FIX, 18, 28, 'toilet', 'WC'),
        ('p_wc_1pc',     'Toilet – One-Piece',        FIX, 18, 29, 'toilet', 'WC'),
        ('p_wc_2pc',     'Toilet – Two-Piece',        FIX, 18, 30, 'toilet', 'WC'),
        ('p_wc_wall',    'Toilet – Wall-Hung',        FIX, 16, 22, 'toilet', 'WC'),
        ('p_wc_ada',     'Toilet – ADA Comfort Ht',   FIX, 18, 31, 'toilet', 'ADA'),
        ('p_wc_corner',  'Toilet – Corner',           FIX, 20, 20, 'toilet', 'WC'),
        ('p_wc_btw',     'Toilet – Back-to-Wall',     FIX, 16, 26, 'toilet', 'WC'),
        ('p_wc_smart',   'Toilet – Smart / Bidet',    FIX, 18, 30, 'toilet', 'BIDET'),
        ('p_wc_macerate','Toilet – Upflush/Macerating',FIX, 20, 30, 'toilet', 'MAC'),
        ('p_bidet',      'Bidet – Floor',             FIX, 14, 24, 'toilet', 'BD'),
        ('p_bidet_wall', 'Bidet – Wall-Hung',         FIX, 14, 22, 'toilet', 'BD'),
    ]

    # ── Urinals ───────────────────────────────────────────────────────────────
    R += [
        ('p_urinal_wall', 'Urinal – Wall',      FIX, 18, 14, 'plumb' if False else 'box', 'UR'),
        ('p_urinal_ada',  'Urinal – ADA',       FIX, 18, 18, 'box', 'UR ADA'),
        ('p_urinal_wl',   'Urinal – Waterless',  FIX, 16, 14, 'box', 'UR WL'),
        ('p_urinal_trough','Urinal – Trough',    FIX, 48, 14, 'box', 'TROUGH'),
    ]

    # ── Lavatories / sinks ────────────────────────────────────────────────────
    R += [
        ('p_lav_dropin',    'Lavatory – Drop-In',      FIX, 20, 18, 'sink', 'LAV', {'bowls': 1}),
        ('p_lav_under',     'Lavatory – Undermount',   FIX, 20, 17, 'sink', 'LAV', {'bowls': 1}),
        ('p_lav_pedestal',  'Lavatory – Pedestal',     FIX, 22, 19, 'sink', 'PED', {'bowls': 1}),
        ('p_lav_wall',      'Lavatory – Wall-Hung',    FIX, 20, 17, 'sink', 'LAV', {'bowls': 1}),
        ('p_lav_vessel',    'Lavatory – Vessel',       FIX, 18, 18, 'circle', 'VSL'),
        ('p_lav_console',   'Lavatory – Console',      FIX, 30, 20, 'sink', 'CONS', {'bowls': 1}),
        ('p_lav_corner',    'Lavatory – Corner',       FIX, 18, 18, 'sink', 'CNR', {'bowls': 1}),
        ('p_lav_semi',      'Lavatory – Semi-Recessed',FIX, 20, 16, 'sink', 'LAV', {'bowls': 1}),
        ('p_lav_trough',    'Lavatory – Trough',       FIX, 48, 18, 'sink', 'TROUGH', {'bowls': 1}),
        ('p_lav_ada',       'Lavatory – ADA Wall',     FIX, 22, 20, 'sink', 'ADA', {'bowls': 1}),
        ('p_hand_sink',     'Hand Sink – Commercial',  FIX, 17, 15, 'sink', 'HAND', {'bowls': 1}),
        ('p_bar_sink',      'Bar / Prep Sink',         FIX, 15, 15, 'sink', 'BAR', {'bowls': 1}),
    ]

    # ── Kitchen sinks (plan symbols) ──────────────────────────────────────────
    R += [
        ('p_ksink_single', 'Kitchen Sink – Single',  FIX, 24, 22, 'sink', 'SINK', {'bowls': 1}),
        ('p_ksink_double', 'Kitchen Sink – Double',  FIX, 33, 22, 'sink', 'SINK', {'bowls': 2}),
        ('p_ksink_triple', 'Kitchen Sink – Triple',  FIX, 43, 22, 'sink', 'SINK', {'bowls': 2}),
        ('p_ksink_farm',   'Kitchen Sink – Farmhouse',FIX, 33, 22, 'sink', 'FARM', {'bowls': 1}),
        ('p_ksink_corner', 'Kitchen Sink – Corner',  FIX, 32, 32, 'sink', 'CNR', {'bowls': 2}),
        ('p_ksink_offset', 'Kitchen Sink – Offset',  FIX, 33, 22, 'sink', 'SINK', {'bowls': 2}),
    ]

    # ── Bathtubs ──────────────────────────────────────────────────────────────
    R += [
        ('p_tub_alcove',   'Bathtub – Alcove 60"',    FIX, 32, 60, 'tub', 'TUB'),
        ('p_tub_alcove66', 'Bathtub – Alcove 66"',    FIX, 32, 66, 'tub', 'TUB'),
        ('p_tub_alcove72', 'Bathtub – Alcove 72"',    FIX, 36, 72, 'tub', 'TUB'),
        ('p_tub_dropin',   'Bathtub – Drop-In',       FIX, 36, 60, 'tub', 'TUB', {'oval': True}),
        ('p_tub_free',     'Bathtub – Freestanding',  FIX, 32, 60, 'tub', 'FREE', {'oval': True}),
        ('p_tub_claw',     'Bathtub – Clawfoot',      FIX, 30, 60, 'tub', 'CLAW', {'oval': True}),
        ('p_tub_corner',   'Bathtub – Corner',        FIX, 48, 48, 'tub', 'CNR'),
        ('p_tub_whirl',    'Bathtub – Whirlpool/Jetted',FIX, 42, 72, 'tub', 'JET', {'oval': True}),
        ('p_tub_soak',     'Bathtub – Soaking',       FIX, 34, 66, 'tub', 'SOAK', {'oval': True}),
        ('p_tub_walkin',   'Bathtub – Walk-In',       FIX, 30, 53, 'tub', 'WALK'),
        ('p_tub_japan',    'Bathtub – Japanese Soak', FIX, 40, 40, 'tub', 'OFURO'),
    ]

    # ── Showers ───────────────────────────────────────────────────────────────
    for s in (32, 36, 42, 48):
        R.append((f'p_shwr_sq{s}', f'Shower – Square {s}"', FIX, s, s, 'shower', f'{s}"'))
    R += [
        ('p_shwr_36x48',   'Shower – 36×48',         FIX, 36, 48, 'shower', 'SHWR'),
        ('p_shwr_36x60',   'Shower – 36×60',         FIX, 36, 60, 'shower', 'SHWR'),
        ('p_shwr_neo',     'Shower – Neo-Angle',     FIX, 38, 38, 'shower', 'NEO'),
        ('p_shwr_corner',  'Shower – Corner',        FIX, 36, 36, 'shower', 'CNR'),
        ('p_shwr_round',   'Shower – Round',         FIX, 38, 38, 'circle', 'RND'),
        ('p_shwr_curved',  'Shower – Curved Front',  FIX, 36, 36, 'shower', 'CURV'),
        ('p_shwr_tubcombo','Tub/Shower Combo 60"',   FIX, 32, 60, 'tub', 'T/S'),
        ('p_shwr_ada',     'Shower – ADA Roll-In',   FIX, 36, 60, 'shower', 'ADA'),
        ('p_shwr_steam',   'Shower – Steam',         FIX, 48, 48, 'shower', 'STEAM'),
        ('p_shwr_pan',     'Shower Pan / Base',      FIX, 36, 36, 'shower', 'PAN'),
    ]

    # ── Misc fixtures ─────────────────────────────────────────────────────────
    R += [
        ('p_drink_fountain','Drinking Fountain',      FIX, 18, 14, 'box', 'DF'),
        ('p_drink_ada',    'Drinking Fountain – ADA', FIX, 18, 18, 'box', 'DF ADA'),
        ('p_bottle_fill',  'Bottle Filler Station',   FIX, 14, 12, 'box', 'BF'),
        ('p_eyewash',      'Emergency Eyewash',       FIX, 16, 16, 'circle', 'EW'),
        ('p_safety_shower','Emergency Safety Shower',  FIX, 24, 24, 'circle', 'SS'),
        ('p_janitor',      'Janitor / Service Sink',  FIX, 24, 24, 'sink', 'JAN', {'bowls': 1}),
        ('p_slop_sink',    'Slop Sink',               FIX, 22, 20, 'sink', 'SLOP', {'bowls': 1}),
        ('p_wash_fountain','Wash Fountain (circular)', FIX, 36, 36, 'circle', 'WF'),
    ]

    # ── Valves ────────────────────────────────────────────────────────────────
    R += [
        ('p_v_gate',     'Gate Valve',            VAL, 10, 8, 'valve', 'GV'),
        ('p_v_ball',     'Ball Valve',            VAL, 10, 6, 'valve', 'BV'),
        ('p_v_globe',    'Globe Valve',           VAL, 10, 8, 'valve', 'GLB'),
        ('p_v_check',    'Check Valve',           VAL, 10, 8, 'valve', 'CK'),
        ('p_v_butterfly','Butterfly Valve',       VAL, 10, 8, 'valve', 'BFV'),
        ('p_v_prv',      'Pressure Reducing Valve',VAL, 10, 10, 'valve', 'PRV'),
        ('p_v_backflow', 'Backflow Preventer',    VAL, 16, 8, 'box', 'RPZ'),
        ('p_v_mixing',   'Thermostatic Mixing Valve',VAL, 10, 10, 'valve', 'TMV'),
        ('p_v_anglestop','Angle Stop Valve',      VAL, 6, 6, 'valve', 'AS'),
        ('p_v_gascock',  'Gas Cock / Shutoff',    VAL, 8, 6, 'valve', 'GAS'),
        ('p_v_zone',     'Zone Valve',            VAL, 8, 8, 'valve', 'ZV'),
        ('p_v_solenoid', 'Solenoid Valve',        VAL, 8, 8, 'valve', 'SOL'),
        ('p_v_relief',   'Pressure Relief Valve', VAL, 8, 8, 'valve', 'PRV'),
        ('p_v_hammer',   'Water Hammer Arrestor', VAL, 6, 8, 'box', 'WHA'),
    ]

    # ── Fittings ──────────────────────────────────────────────────────────────
    R += [
        ('p_f_elbow',   'Elbow 90°',    VAL, 8, 8, 'box', 'ELL'),
        ('p_f_elbow45', 'Elbow 45°',    VAL, 8, 8, 'box', '45'),
        ('p_f_tee',     'Tee',          VAL, 10, 8, 'box', 'TEE'),
        ('p_f_wye',     'Wye',          VAL, 10, 10, 'box', 'WYE'),
        ('p_f_cross',   'Cross',        VAL, 10, 10, 'box', 'CROSS'),
        ('p_f_coupling','Coupling',     VAL, 8, 6, 'box', 'CPLG'),
        ('p_f_union',   'Union',        VAL, 8, 8, 'box', 'UN'),
        ('p_f_reducer', 'Reducer',      VAL, 10, 8, 'box', 'RED'),
        ('p_f_cap',     'Cap / Plug',   VAL, 6, 6, 'box', 'CAP'),
        ('p_f_cleanout','Cleanout (CO)',VAL, 8, 8, 'circle', 'CO'),
    ]

    # ── Piping devices ────────────────────────────────────────────────────────
    R += [
        ('p_d_meter',    'Water Meter',           VAL, 12, 6, 'box', 'MTR'),
        ('p_d_backwater','Backwater Valve',       VAL, 12, 8, 'valve', 'BWV'),
        ('p_d_ptank',    'Pressure Tank',         VAL, 18, 18, 'circle', 'PT'),
        ('p_d_exp_tank', 'Expansion Tank',        VAL, 12, 12, 'circle', 'EXP'),
        ('p_d_circ',     'Circulator Pump',       VAL, 10, 10, 'circle', 'CIRC'),
        ('p_d_well_pump','Well Pump',             VAL, 12, 20, 'box', 'WELL'),
        ('p_d_manifold', 'PEX Manifold',          VAL, 20, 8, 'box', 'MANIF'),
        ('p_d_hosebib',  'Hose Bib / Sillcock',   VAL, 8, 8, 'circle', 'HB'),
        ('p_d_yard_hyd', 'Yard Hydrant',          VAL, 8, 8, 'circle', 'YH'),
        ('p_d_frost_hyd','Frost-Free Hydrant',    VAL, 8, 8, 'circle', 'FFH'),
        ('p_d_aav',      'Air Admittance Valve',  VAL, 6, 8, 'box', 'AAV'),
        ('p_d_grease',   'Grease Interceptor',    VAL, 30, 20, 'box', 'GREASE'),
        ('p_d_catch',    'Catch Basin',           VAL, 24, 24, 'box', 'CB'),
        ('p_d_ejector',  'Sewage Ejector Pit',    VAL, 24, 24, 'circle', 'EJECT'),
        ('p_d_sump_pit', 'Sump Pit + Pump',       VAL, 18, 18, 'circle', 'SUMP'),
        ('p_d_trap',     'P-Trap',                VAL, 8, 10, 'box', 'TRAP'),
        ('p_d_floor_sink','Floor Sink',           VAL, 12, 12, 'box', 'FS'),
    ]

    return R
