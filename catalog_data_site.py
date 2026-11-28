"""Catalog data — Site & landscape, vehicles & parking."""

SITE = 'Site & Landscape'
VEH  = 'Vehicles & Parking'


def rows():
    R = []

    # ── Trees ─────────────────────────────────────────────────────────────────
    R += [
        ('si_tree_dec_s', 'Tree – Deciduous Small', SITE, 120, 120, 'tree', ''),
        ('si_tree_dec_m', 'Tree – Deciduous Med',   SITE, 240, 240, 'tree', ''),
        ('si_tree_dec_l', 'Tree – Deciduous Large', SITE, 360, 360, 'tree', ''),
        ('si_tree_ev_s',  'Tree – Evergreen Small', SITE, 96, 96, 'tree', 'EV'),
        ('si_tree_ev_m',  'Tree – Evergreen Med',   SITE, 180, 180, 'tree', 'EV'),
        ('si_tree_ev_l',  'Tree – Evergreen Large', SITE, 300, 300, 'tree', 'EV'),
        ('si_tree_palm',  'Tree – Palm',            SITE, 144, 144, 'tree', 'PALM'),
        ('si_tree_col',   'Tree – Columnar',        SITE, 72, 72, 'tree', 'COL'),
        ('si_tree_fruit', 'Tree – Fruit',           SITE, 144, 144, 'tree', 'FRT'),
        ('si_tree_orn',   'Tree – Ornamental',      SITE, 120, 120, 'tree', 'ORN'),
        ('si_tree_exist', 'Tree – Existing/Remain', SITE, 180, 180, 'tree', 'EX'),
        ('si_tree_shade', 'Tree – Shade',           SITE, 300, 300, 'tree', 'SH'),
        ('si_stump',      'Tree Stump / Remove',    SITE, 36, 36, 'circle', 'X'),
    ]

    # ── Shrubs / plants ───────────────────────────────────────────────────────
    R += [
        ('si_shrub_s',   'Shrub – Small',          SITE, 36, 36, 'shrub', ''),
        ('si_shrub_m',   'Shrub – Medium',         SITE, 60, 60, 'shrub', ''),
        ('si_shrub_l',   'Shrub – Large',          SITE, 96, 96, 'shrub', ''),
        ('si_hedge',     'Hedge Row',              SITE, 240, 36, 'shrub', 'HEDGE'),
        ('si_foundation','Foundation Planting',    SITE, 120, 36, 'shrub', 'FND'),
        ('si_perennial', 'Perennial Bed',          SITE, 96, 48, 'plant', ''),
        ('si_annual',    'Annual Bed',             SITE, 96, 48, 'plant', ''),
        ('si_grass_orn', 'Ornamental Grass',       SITE, 48, 48, 'plant', 'GR'),
        ('si_groundcov', 'Ground Cover',           SITE, 96, 96, 'shrub', 'GC'),
        ('si_vine',      'Vine / Climber',         SITE, 48, 24, 'plant', 'VINE'),
        ('si_flowerpot', 'Flower Pot',             SITE, 24, 24, 'plant', ''),
        ('si_veg_bed',   'Vegetable / Raised Bed', SITE, 96, 48, 'box', 'GARDEN'),
    ]

    # ── Hardscape ─────────────────────────────────────────────────────────────
    R += [
        ('si_boulder',   'Boulder',                SITE, 36, 30, 'shrub', 'ROCK'),
        ('si_rock_bed',  'Rock / Gravel Bed',      SITE, 96, 60, 'box', 'GRAVEL'),
        ('si_mulch',     'Mulch Bed',              SITE, 96, 60, 'box', 'MULCH'),
        ('si_paver',     'Paver Patio',            SITE, 144, 120, 'box', 'PAVERS'),
        ('si_patio_conc','Concrete Patio',         SITE, 144, 120, 'box', 'PATIO'),
        ('si_walkway',   'Walkway',                SITE, 48, 180, 'box', 'WALK'),
        ('si_driveway',  'Driveway',               SITE, 240, 240, 'box', 'DRIVE'),
        ('si_steps_site','Site Steps',             SITE, 60, 48, 'stairs', 'STEPS'),
        ('si_stepping',  'Stepping Stones',        SITE, 48, 120, 'box', 'STEP'),
        ('si_deck_site', 'Deck',                   SITE, 168, 144, 'box', 'DECK'),
        ('si_retain',    'Retaining Wall',         SITE, 240, 18, 'box', 'RETAIN'),
        ('si_planter_wl','Planter Wall',           SITE, 120, 18, 'box', 'PLTR'),
        ('si_fence',     'Fence Panel',            SITE, 96, 4, 'box', 'FENCE'),
        ('si_fence_gate','Fence Gate',             SITE, 48, 4, 'box', 'GATE'),
        ('si_wall_site', 'Site Wall',              SITE, 240, 12, 'box', 'WALL'),
        ('si_curb',      'Curb & Gutter',          SITE, 240, 12, 'box', 'CURB'),
    ]

    # ── Water features ────────────────────────────────────────────────────────
    R += [
        ('si_pool_rect', 'Pool – Rectangular',     SITE, 192, 384, 'box', 'POOL'),
        ('si_pool_kidney','Pool – Kidney',         SITE, 192, 300, 'shrub', 'POOL'),
        ('si_pool_round','Pool – Round',           SITE, 240, 240, 'circle', 'POOL'),
        ('si_pool_lap',  'Pool – Lap',             SITE, 120, 600, 'box', 'LAP'),
        ('si_spa',       'Spa / Hot Tub',          SITE, 84, 84, 'circle', 'SPA'),
        ('si_pond',      'Pond',                   SITE, 144, 120, 'shrub', 'POND'),
        ('si_fountain',  'Fountain',               SITE, 60, 60, 'circle', 'FTN'),
        ('si_waterfall', 'Waterfall Feature',      SITE, 72, 48, 'box', 'FALL'),
        ('si_stream',    'Stream / Creek',         SITE, 60, 240, 'shrub', 'STRM'),
        ('si_rain_gdn',  'Rain Garden',            SITE, 120, 96, 'shrub', 'RAIN'),
    ]

    # ── Site amenities & utilities ────────────────────────────────────────────
    R += [
        ('si_mailbox',   'Mailbox',                SITE, 12, 20, 'box', 'MAIL'),
        ('si_bollard',   'Bollard',                SITE, 8, 8, 'circle', 'BOL'),
        ('si_flagpole',  'Flagpole',               SITE, 12, 12, 'circle', 'FLAG'),
        ('si_bench_site','Site Bench',             SITE, 60, 20, 'box', 'BENCH'),
        ('si_trash',     'Trash Receptacle',       SITE, 24, 24, 'circle', 'TRASH'),
        ('si_bikerack',  'Bike Rack',              SITE, 72, 24, 'box', 'BIKE'),
        ('si_shelter',   'Picnic Shelter',         SITE, 240, 240, 'box', 'SHLTR'),
        ('si_arbor',     'Arbor',                  SITE, 60, 48, 'box', 'ARBOR'),
        ('si_trellis',   'Trellis',                SITE, 72, 12, 'box', 'TRLLS'),
        ('si_gazebo',    'Gazebo',                 SITE, 144, 144, 'hex', 'GAZ'),
        ('si_pergola',   'Pergola',                SITE, 144, 168, 'box', 'PRGL'),
        ('si_shed',      'Shed',                   SITE, 120, 144, 'box', 'SHED'),
        ('si_dog_house', 'Dog House',              SITE, 36, 42, 'box', 'DOG'),
        ('si_playset',   'Play Set',               SITE, 144, 144, 'box', 'PLAY'),
        ('si_sandbox',   'Sandbox',                SITE, 60, 60, 'box', 'SAND'),
        ('si_sign',      'Site Sign',              SITE, 48, 12, 'box', 'SIGN'),
        ('si_lightpole', 'Site Light Pole',        SITE, 12, 12, 'circle', 'LP'),
        ('si_hydrant',   'Fire Hydrant',           SITE, 10, 10, 'circle', 'FH'),
        ('si_utilbox',   'Utility Box',            SITE, 24, 18, 'box', 'UTIL'),
        ('si_xfmr_pad',  'Transformer Pad',        SITE, 48, 48, 'box', 'XFMR'),
        ('si_ac_pad',    'AC / Equipment Pad',     SITE, 36, 36, 'box', 'PAD'),
        ('si_well',      'Well Head',              SITE, 12, 12, 'circle', 'WELL'),
        ('si_septic',    'Septic Tank',            SITE, 60, 108, 'box', 'SEPTIC'),
        ('si_leach',     'Leach / Drain Field',    SITE, 240, 180, 'box', 'FIELD'),
        ('si_propane',   'Propane Tank',           SITE, 48, 120, 'box', 'LP'),
        ('si_generator', 'Generator Pad',          SITE, 60, 36, 'box', 'GEN'),
        ('si_dumpster',  'Dumpster',               SITE, 72, 42, 'box', 'DUMP'),
        ('si_catch',     'Catch Basin / Inlet',    SITE, 24, 24, 'box', 'CB'),
        ('si_manhole',   'Manhole',                SITE, 30, 30, 'circle', 'MH'),
        ('si_swale',     'Drainage Swale',         SITE, 240, 48, 'shrub', 'SWALE'),
    ]

    # ── Vehicles ──────────────────────────────────────────────────────────────
    R += [
        ('v_car_compact', 'Car – Compact',         VEH, 66, 168, 'car', ''),
        ('v_car_std',     'Car – Standard',        VEH, 72, 192, 'car', ''),
        ('v_car_large',   'Car – Full-Size',       VEH, 78, 210, 'car', ''),
        ('v_sedan',       'Car – Sedan',           VEH, 72, 195, 'car', ''),
        ('v_suv',         'SUV',                   VEH, 78, 200, 'car', 'SUV'),
        ('v_pickup',      'Pickup Truck',          VEH, 80, 230, 'car', 'TRUCK'),
        ('v_van',         'Van',                   VEH, 80, 220, 'car', 'VAN'),
        ('v_minivan',     'Minivan',               VEH, 78, 200, 'car', 'MINI'),
        ('v_sports',      'Sports Car',            VEH, 74, 175, 'car', ''),
        ('v_motorcycle',  'Motorcycle',            VEH, 36, 90, 'box', 'MC'),
        ('v_bicycle',     'Bicycle',               VEH, 24, 68, 'box', 'BIKE'),
        ('v_scooter',     'Scooter',               VEH, 24, 72, 'box', 'SCTR'),
        ('v_boxtruck',    'Box Truck',             VEH, 96, 288, 'car', 'BOX'),
        ('v_semi',        'Semi Truck + Trailer',  VEH, 102, 636, 'box', 'SEMI'),
        ('v_bus',         'Bus',                   VEH, 102, 480, 'box', 'BUS'),
        ('v_rv',          'RV / Motorhome',        VEH, 102, 360, 'box', 'RV'),
        ('v_boat',        'Boat + Trailer',        VEH, 102, 300, 'box', 'BOAT'),
        ('v_forklift',    'Forklift',              VEH, 48, 96, 'box', 'FORK'),
    ]

    # ── Parking ───────────────────────────────────────────────────────────────
    R += [
        ('v_stall_std',   'Parking – Standard 9×18', VEH, 108, 216, 'box', ''),
        ('v_stall_compact','Parking – Compact 8×16', VEH, 96, 192, 'box', 'C'),
        ('v_stall_ada',   'Parking – ADA + Aisle',   VEH, 144, 216, 'box', 'ADA'),
        ('v_stall_van',   'Parking – Van ADA',       VEH, 156, 216, 'box', 'VAN'),
        ('v_stall_parallel','Parking – Parallel',    VEH, 96, 264, 'box', 'PAR'),
        ('v_stall_angle', 'Parking – Angled',        VEH, 108, 240, 'box', '45°'),
        ('v_stall_ev',    'Parking – EV Stall',      VEH, 108, 216, 'box', 'EV'),
        ('v_stall_mc',    'Parking – Motorcycle',    VEH, 48, 96, 'box', 'MC'),
        ('v_stall_bike',  'Parking – Bike',          VEH, 24, 72, 'box', 'BIKE'),
        ('v_dock',        'Loading Dock',            VEH, 120, 48, 'box', 'DOCK'),
        ('v_wheelstop',   'Wheel Stop',              VEH, 72, 6, 'box', 'STOP'),
    ]

    return R
