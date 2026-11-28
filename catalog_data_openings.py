"""Catalog data — Doors, windows, stairs & vertical circulation."""

DR = 'Doors'
WN = 'Windows'
ST = 'Stairs & Circulation'


def rows():
    R = []

    # ── Doors ─────────────────────────────────────────────────────────────────
    for wd in (24, 28, 30, 32, 36):
        R.append((f'd_single_{wd}', f'Door – Single {wd}"', DR, wd, wd, 'door', '', {'leaf': 1}))
    for wd in (48, 60, 72):
        R.append((f'd_double_{wd}', f'Door – Double {wd}"', DR, wd, wd // 2, 'door', '', {'leaf': 2}))
    for wd in (24, 30, 36, 48, 60):
        R.append((f'd_bifold_{wd}', f'Door – Bifold {wd}"', DR, wd, 12, 'bifold', ''))
    for wd in (48, 60, 72):
        R.append((f'd_bypass_{wd}', f'Door – Bypass Closet {wd}"', DR, wd, 6, 'box', 'BYPASS'))
    for wd in (30, 36):
        R.append((f'd_pocket_{wd}', f'Door – Pocket {wd}"', DR, wd, 5, 'box', 'POCKET'))
    for wd in (36, 42):
        R.append((f'd_barn_{wd}', f'Door – Barn Slider {wd}"', DR, wd, 6, 'box', 'BARN'))
    R += [
        ('d_french_s',  'Door – French Single',  DR, 32, 32, 'door', 'FR', {'leaf': 1}),
        ('d_french_d',  'Door – French Double',   DR, 60, 30, 'door', 'FR', {'leaf': 2}),
        ('d_patio_60',  'Door – Sliding Patio 60"', DR, 60, 6, 'box', 'PATIO'),
        ('d_patio_72',  'Door – Sliding Patio 72"', DR, 72, 6, 'box', 'PATIO'),
        ('d_patio_96',  'Door – Sliding Patio 96"', DR, 96, 6, 'box', 'PATIO'),
        ('d_entry',     'Door – Entry 36"',       DR, 36, 36, 'door', 'ENTRY', {'leaf': 1}),
        ('d_entry_side','Door – Entry + Sidelites', DR, 60, 36, 'door', 'ENTRY', {'leaf': 1}),
        ('d_storm',     'Door – Storm / Screen',  DR, 36, 36, 'door', 'STORM', {'leaf': 1}),
        ('d_dutch',     'Door – Dutch',           DR, 36, 36, 'door', 'DUTCH', {'leaf': 1}),
        ('d_ada',       'Door – ADA Swing',       DR, 36, 36, 'door', 'ADA', {'leaf': 1}),
        ('d_fire',      'Door – Fire-Rated',      DR, 36, 36, 'door', 'FIRE', {'leaf': 1}),
        ('d_pet',       'Pet Door',               DR, 12, 8, 'box', 'PET'),
        ('d_access',    'Access Panel',           DR, 18, 18, 'box', 'AP'),
        ('d_revolving', 'Door – Revolving',       DR, 84, 84, 'circle', 'REV'),
        ('d_gar_8',     'Garage Door – 8 ft',     DR, 96, 8, 'box', 'GAR 8'),
        ('d_gar_9',     'Garage Door – 9 ft',     DR, 108, 8, 'box', 'GAR 9'),
        ('d_gar_10',    'Garage Door – 10 ft',    DR, 120, 8, 'box', 'GAR 10'),
        ('d_gar_16',    'Garage Door – 16 ft',    DR, 192, 8, 'box', 'GAR 16'),
        ('d_gar_18',    'Garage Door – 18 ft',    DR, 216, 8, 'box', 'GAR 18'),
        ('d_overhead',  'Overhead Coiling Door',  DR, 120, 10, 'box', 'OH'),
        ('d_rollup',    'Roll-Up Door',           DR, 120, 10, 'box', 'ROLL'),
        ('d_gate',      'Gate',                   DR, 48, 6, 'box', 'GATE'),
    ]
    for wd in (24, 30, 32, 36, 48, 60, 72, 96):
        R.append((f'o_cased_{wd}', f'Opening – Cased {wd}"', DR, wd, 8,
                  'cased_opening', 'CO'))
    R.append(('o_cased_custom', 'Opening – Cased (Custom)', DR, 36, 8,
              'cased_opening', 'CO'))

    # ── Windows ───────────────────────────────────────────────────────────────
    for wd in (24, 30, 36, 48):
        R.append((f'w_dh_{wd}', f'Window – Double Hung {wd}"', WN, wd, 6, 'window', ''))
    for wd in (24, 30, 36):
        R.append((f'w_sh_{wd}', f'Window – Single Hung {wd}"', WN, wd, 6, 'window', ''))
    R += [
        ('w_casement',   'Window – Casement',      WN, 30, 6, 'window', 'CAS'),
        ('w_casement_d', 'Window – Casement Double', WN, 60, 6, 'window', 'CAS'),
        ('w_awning',     'Window – Awning',        WN, 36, 6, 'window', 'AWN'),
        ('w_slider2',    'Window – Slider 2-Lite', WN, 48, 6, 'window', 'SL'),
        ('w_slider3',    'Window – Slider 3-Lite', WN, 72, 6, 'window', 'SL'),
        ('w_picture',    'Window – Picture',       WN, 60, 6, 'window', 'PIC'),
        ('w_bay',        'Window – Bay',           WN, 72, 24, 'box', 'BAY'),
        ('w_bow',        'Window – Bow',           WN, 84, 24, 'box', 'BOW'),
        ('w_garden',     'Window – Garden',        WN, 48, 18, 'box', 'GDN'),
        ('w_transom',    'Window – Transom',       WN, 48, 6, 'window', 'TR'),
        ('w_clerestory', 'Window – Clerestory',    WN, 72, 6, 'window', 'CL'),
        ('w_egress',     'Window – Egress',        WN, 36, 6, 'window', 'EGR'),
        ('w_glassblock', 'Window – Glass Block',   WN, 32, 8, 'box', 'GB'),
        ('w_hopper',     'Window – Hopper',        WN, 32, 6, 'window', 'HOP'),
        ('w_jalousie',   'Window – Jalousie',      WN, 30, 6, 'window', 'JAL'),
        ('w_arched',     'Window – Arched',        WN, 36, 12, 'box', 'ARCH'),
        ('w_round',      'Window – Round',         WN, 24, 24, 'circle', 'RND'),
        ('w_octagon',    'Window – Octagon',       WN, 24, 24, 'hex', 'OCT'),
        ('w_fixed',      'Window – Fixed',         WN, 36, 6, 'window', 'FIX'),
        ('w_corner',     'Window – Corner',        WN, 48, 48, 'corner_cab', 'CNR'),
        ('w_skylight',   'Skylight',               WN, 24, 48, 'box', 'SKY'),
        ('w_suntunnel',  'Sun Tunnel',             WN, 14, 14, 'circle', 'SUN'),
        ('w_storm',      'Storm Window',           WN, 36, 6, 'window', 'STM'),
    ]

    # ── Stairs & circulation ──────────────────────────────────────────────────
    R += [
        ('st_straight',  'Stair – Straight',      ST, 36, 120, 'stairs', ''),
        ('st_l',         'Stair – L-Shape',       ST, 72, 72, 'stairs', 'L'),
        ('st_u',         'Stair – U-Shape',       ST, 84, 96, 'stairs', 'U'),
        ('st_winder',    'Stair – Winder',        ST, 60, 96, 'stairs', 'W'),
        ('st_spiral',    'Stair – Spiral',        ST, 60, 60, 'stairs', '', {'shape': 'spiral'}),
        ('st_curved',    'Stair – Curved',        ST, 84, 96, 'stairs', 'C'),
        ('st_ships',     'Stair – Ship\'s Ladder', ST, 30, 96, 'stairs', 'SH'),
        ('st_switchback','Stair – Switchback',    ST, 96, 120, 'stairs', 'SB'),
        ('st_monumental','Stair – Monumental',    ST, 120, 144, 'stairs', 'MON'),
        ('st_ramp',      'Ramp',                  ST, 48, 144, 'arrow', 'RAMP'),
        ('st_ramp_ada',  'Ramp – ADA (1:12)',     ST, 48, 240, 'arrow', 'ADA'),
        ('st_ramp_sb',   'Ramp – Switchback',     ST, 96, 144, 'box', 'RAMP'),
        ('st_elev_pass', 'Elevator – Passenger',  ST, 84, 84, 'box', 'ELEV'),
        ('st_elev_res',  'Elevator – Residential', ST, 48, 60, 'box', 'ELEV'),
        ('st_elev_frt',  'Elevator – Freight',    ST, 120, 120, 'box', 'FRT'),
        ('st_escalator', 'Escalator',             ST, 48, 192, 'box', 'ESC'),
        ('st_movingwalk','Moving Walkway',        ST, 60, 240, 'box', 'WALK'),
        ('st_dumbwaiter','Dumbwaiter',            ST, 30, 30, 'box', 'DW'),
        ('st_attic',     'Attic Pull-Down Ladder', ST, 25, 54, 'box', 'ATTIC'),
        ('st_fire_esc',  'Fire Escape',           ST, 36, 96, 'stairs', 'FE'),
        ('st_landing',   'Landing / Platform',    ST, 48, 48, 'box', 'LAND'),
        ('st_step',      'Single Step',           ST, 36, 12, 'box', 'STEP'),
        ('st_handrail',  'Handrail',              ST, 96, 3, 'box', 'RAIL'),
        ('st_guardrail', 'Guardrail',             ST, 96, 3, 'box', 'GUARD'),
    ]

    return R
