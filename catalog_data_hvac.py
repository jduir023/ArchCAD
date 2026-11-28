"""Catalog data — HVAC air distribution, equipment, piping & controls."""

AIR = 'HVAC • Air Distribution'
EQ  = 'HVAC • Equipment'
CTL = 'HVAC • Piping & Controls'


def rows():
    R = []

    # ── Supply registers ──────────────────────────────────────────────────────
    for wd, ht in [(4, 10), (4, 12), (4, 14), (6, 10), (6, 12), (6, 14),
                   (8, 12), (8, 14), (10, 6), (12, 6), (14, 6), (16, 8),
                   (20, 8), (24, 8), (30, 8)]:
        R.append((f'h_sup_{wd}x{ht}', f'Supply Register {wd}×{ht}"', AIR,
                  max(wd, ht), min(wd, ht), 'register', 'SA'))
    # ── Return grilles ────────────────────────────────────────────────────────
    for wd, ht in [(12, 12), (14, 14), (16, 16), (20, 20), (20, 14), (24, 12),
                   (24, 24), (30, 14), (30, 20), (36, 24)]:
        R.append((f'h_ret_{wd}x{ht}', f'Return Grille {wd}×{ht}"', AIR,
                  wd, ht, 'register', 'RA'))
    # ── Ceiling diffusers ─────────────────────────────────────────────────────
    for d in (6, 8, 10, 12, 14):
        R.append((f'h_diff_rnd{d}', f'Ceiling Diffuser Round {d}"', AIR,
                  max(d, 12), max(d, 12), 'diffuser_rnd', ''))
    for neck in (6, 8, 10, 12):
        R.append((f'h_diff_sq{neck}', f'Ceiling Diffuser 24×24 ({neck}" neck)', AIR,
                  24, 24, 'diffuser_sq', ''))
    R += [
        ('h_diff_12', 'Ceiling Diffuser 12×12', AIR, 12, 12, 'diffuser_sq', ''),
        ('h_diff_15', 'Ceiling Diffuser 15×15', AIR, 15, 15, 'diffuser_sq', ''),
    ]
    # ── Linear / slot diffusers ───────────────────────────────────────────────
    for n in (1, 2, 3, 4):
        R.append((f'h_slot{n}', f'Linear Slot Diffuser {n}-Slot', AIR,
                  48, 3 + n, 'register', 'SLOT'))
    R += [
        ('h_linear_bar', 'Linear Bar Grille', AIR, 48, 6, 'register', 'LBG'),
        ('h_floor_410', 'Floor Register 4×10', AIR, 10, 4, 'register', 'FR'),
        ('h_floor_412', 'Floor Register 4×12', AIR, 12, 4, 'register', 'FR'),
        ('h_floor_610', 'Floor Register 6×10', AIR, 10, 6, 'register', 'FR'),
        ('h_floor_612', 'Floor Register 6×12', AIR, 12, 6, 'register', 'FR'),
        ('h_toekick',   'Toe-Kick Register',   AIR, 12, 3, 'register', 'TK'),
        ('h_transfer',  'Transfer Grille',     AIR, 12, 12, 'register', 'TG'),
        ('h_exhaust_gr','Exhaust Grille',      AIR, 12, 12, 'register', 'EA'),
        ('h_eggcrate',  'Egg-Crate Return',    AIR, 24, 24, 'register', 'EC'),
        ('h_sidewall',  'Sidewall Supply',     AIR, 14, 6, 'register', 'SW'),
        ('h_drum',      'Drum Louver',         AIR, 12, 12, 'circle', 'DL'),
        ('h_door_grille','Door Grille',        AIR, 12, 6, 'register', 'DG'),
    ]
    # ── Duct fittings / dampers ───────────────────────────────────────────────
    R += [
        ('h_vd',      'Volume Damper',      AIR, 10, 10, 'box', 'VD'),
        ('h_fd',      'Fire Damper',        AIR, 12, 12, 'box', 'FD'),
        ('h_sd',      'Smoke Damper',       AIR, 12, 12, 'box', 'SD'),
        ('h_bdd',     'Backdraft Damper',   AIR, 10, 10, 'box', 'BDD'),
        ('h_mzd',     'Motorized Damper',   AIR, 10, 10, 'box', 'MD'),
        ('h_boot',    'Duct Boot',          AIR, 12, 8, 'box', 'BOOT'),
        ('h_takeoff', 'Take-Off Collar',    AIR, 8, 8, 'circle', 'TO'),
        ('h_flex',    'Flex Duct Run',      AIR, 8, 8, 'circle', 'FLEX'),
        ('h_spiral',  'Spiral Duct',        AIR, 12, 12, 'circle', 'SPRL'),
        ('h_elbow',   'Duct Elbow',         AIR, 12, 12, 'box', 'ELL'),
        ('h_tee',     'Duct Tee / Wye',     AIR, 14, 12, 'box', 'TEE'),
        ('h_reducer', 'Duct Reducer',       AIR, 14, 10, 'box', 'RED'),
        ('h_plenum',  'Supply Plenum',      AIR, 20, 20, 'box', 'PLEN'),
        ('h_offset',  'Duct Offset',        AIR, 14, 10, 'box', 'OFF'),
        ('h_saddle',  'Saddle Tap',         AIR, 8, 8, 'circle', 'TAP'),
        ('h_turnvane','Turning Vanes',      AIR, 12, 12, 'box', 'TV'),
    ]

    # ── Equipment ─────────────────────────────────────────────────────────────
    R += [
        ('h_furnace_up', 'Furnace – Upflow',    EQ, 24, 30, 'box', 'FURN'),
        ('h_furnace_dn', 'Furnace – Downflow',  EQ, 24, 30, 'box', 'FURN'),
        ('h_furnace_hz', 'Furnace – Horizontal', EQ, 30, 24, 'box', 'FURN'),
        ('h_ahu',        'Air Handler (AHU)',   EQ, 24, 30, 'box', 'AHU'),
        ('h_coil',       'Evaporator Coil',     EQ, 24, 10, 'box', 'COIL'),
    ]
    for tons in (1.5, 2, 2.5, 3, 3.5, 4, 5):
        t = str(tons).rstrip('0').rstrip('.')
        R.append((f'h_cond_{t}', f'AC Condenser {t} Ton', EQ, 30, 30, 'box', f'{t}T'))
        R.append((f'h_hp_{t}', f'Heat Pump {t} Ton', EQ, 34, 34, 'box', f'HP {t}T'))
    R += [
        ('h_ms_wall',   'Mini-Split – Wall Head',   EQ, 32, 8, 'box', 'MSW'),
        ('h_ms_ceil',   'Mini-Split – Ceiling Cassette', EQ, 24, 24, 'box', 'CAS'),
        ('h_ms_ducted', 'Mini-Split – Ducted',      EQ, 36, 12, 'box', 'DUCT'),
        ('h_ms_floor',  'Mini-Split – Floor Console', EQ, 28, 8, 'box', 'MSF'),
        ('h_ms_out',    'Mini-Split – Outdoor',     EQ, 32, 14, 'box', 'ODU'),
        ('h_rtu',       'Rooftop Unit (RTU)',       EQ, 48, 88, 'box', 'RTU'),
        ('h_boiler',    'Boiler',                   EQ, 24, 30, 'box', 'BLR'),
        ('h_radiator',  'Radiator',                 EQ, 36, 8, 'box', 'RAD'),
        ('h_baseboard', 'Baseboard Heater',         EQ, 48, 4, 'box', 'BB'),
        ('h_unitheater','Unit Heater',              EQ, 24, 20, 'box', 'UH'),
        ('h_erv',       'ERV Unit',                 EQ, 24, 16, 'box', 'ERV'),
        ('h_hrv',       'HRV Unit',                 EQ, 24, 16, 'box', 'HRV'),
        ('h_humid',     'Humidifier',               EQ, 12, 14, 'box', 'HUM'),
        ('h_dehumid',   'Dehumidifier',             EQ, 20, 24, 'box', 'DEHU'),
        ('h_exh_bath',  'Exhaust Fan – Bath',       EQ, 12, 12, 'box', 'EF'),
        ('h_exh_inline','Exhaust Fan – Inline',     EQ, 12, 8, 'box', 'IEF'),
        ('h_exh_roof',  'Exhaust Fan – Roof',       EQ, 24, 24, 'box', 'REF'),
        ('h_exh_wall',  'Exhaust Fan – Wall',       EQ, 16, 16, 'box', 'WEF'),
        ('h_ceilfan',   'Ceiling Fan',              EQ, 52, 52, 'diffuser_rnd', ''),
        ('h_ptac',      'PTAC Unit',                EQ, 42, 16, 'box', 'PTAC'),
        ('h_vrf',       'VRF Outdoor Unit',         EQ, 48, 30, 'box', 'VRF'),
        ('h_fancoil',   'Fan Coil Unit',            EQ, 36, 12, 'box', 'FCU'),
        ('h_chiller',   'Chiller',                  EQ, 72, 36, 'box', 'CHLR'),
        ('h_ct',        'Cooling Tower',            EQ, 60, 48, 'box', 'CT'),
        ('h_aircurtain','Air Curtain',              EQ, 48, 8, 'box', 'AC'),
        ('h_mau',       'Makeup Air Unit',          EQ, 40, 60, 'box', 'MAU'),
        ('h_dryerboost','Dryer Booster Fan',        EQ, 10, 8, 'box', 'DBF'),
        ('h_evap',      'Evaporative Cooler',       EQ, 40, 40, 'box', 'EVAP'),
        ('h_radiant',   'Radiant Ceiling Panel',    EQ, 24, 48, 'box', 'RCP'),
        ('h_poolheat',  'Pool Heater',              EQ, 30, 30, 'box', 'PH'),
        ('h_geo',       'Geothermal Unit',          EQ, 30, 30, 'box', 'GEO'),
        ('h_wshp',      'Water-Source Heat Pump',   EQ, 30, 24, 'box', 'WSHP'),
    ]

    # ── Piping & controls ─────────────────────────────────────────────────────
    R += [
        ('h_c_thermo',  'Thermostat',           CTL, 5, 4, 'box', 'T'),
        ('h_c_sensor',  'Space Sensor',         CTL, 4, 4, 'box', 'S'),
        ('h_c_co2',     'CO₂ Sensor',           CTL, 4, 4, 'box', 'CO2'),
        ('h_c_vav',     'VAV Box',              CTL, 24, 16, 'box', 'VAV'),
        ('h_c_cav',     'CAV Box',              CTL, 24, 16, 'box', 'CAV'),
        ('h_c_mixbox',  'Mixing Box',           CTL, 24, 16, 'box', 'MIX'),
        ('h_c_zone',    'Zone Damper',          CTL, 10, 10, 'box', 'ZD'),
        ('h_c_actuator','Damper Actuator',      CTL, 6, 6, 'circle', 'ACT'),
        ('h_c_sp',      'Static Pressure Sensor', CTL, 4, 4, 'box', 'SP'),
        ('h_c_flow',    'Flow Station',         CTL, 8, 8, 'circle', 'FL'),
        ('h_c_balval',  'Balancing Valve',      CTL, 8, 8, 'valve', 'BAL'),
        ('h_c_pump',    'Hydronic Pump',        CTL, 10, 10, 'circle', 'P'),
        ('h_c_airsep',  'Air Separator',        CTL, 10, 12, 'box', 'AS'),
        ('h_c_buffer',  'Buffer Tank',          CTL, 24, 40, 'box', 'BUF'),
        ('h_c_glycol',  'Glycol Feeder',        CTL, 12, 16, 'box', 'GLY'),
        ('h_c_exp',     'Expansion Tank',       CTL, 12, 16, 'box', 'EXP'),
        ('h_c_strainer','Y-Strainer',           CTL, 8, 8, 'valve', 'STR'),
        ('h_c_panel',   'HVAC Control Panel',   CTL, 14, 18, 'box', 'DDC'),
        ('h_c_condpump','Condensate Pump',      CTL, 8, 6, 'box', 'CP'),
        ('h_c_gasline', 'Gas Regulator',        CTL, 8, 8, 'valve', 'REG'),
    ]

    return R
