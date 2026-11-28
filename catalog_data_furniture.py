"""Catalog data — Furniture: living, dining, bedroom, office, outdoor."""

LIV = 'Furniture • Living'
DIN = 'Furniture • Dining'
BED = 'Furniture • Bedroom'
OFF = 'Furniture • Office'
OUT = 'Furniture • Outdoor'


def rows():
    R = []

    # ── Living ────────────────────────────────────────────────────────────────
    R += [
        ('f_loveseat',   'Loveseat',            LIV, 60, 34, 'sofa', '', {'seats': 2}),
        ('f_sofa3',      'Sofa – 3-Seat',       LIV, 84, 34, 'sofa', '', {'seats': 3}),
        ('f_sofa4',      'Sofa – 4-Seat',       LIV, 108, 34, 'sofa', '', {'seats': 4}),
        ('f_sofa_sleep', 'Sofa – Sleeper',      LIV, 84, 38, 'sofa', 'SLEEP', {'seats': 3}),
        ('f_sectional_l','Sectional – L-Shape', LIV, 96, 96, 'sofa', 'SECT', {'seats': 4}),
        ('f_sectional_u','Sectional – U-Shape', LIV, 120, 96, 'sofa', 'SECT', {'seats': 5}),
        ('f_chaise',     'Chaise Lounge',       LIV, 66, 32, 'sofa', 'CHAISE', {'seats': 1}),
        ('f_settee',     'Settee',              LIV, 48, 30, 'sofa', '', {'seats': 2}),
        ('f_recliner',   'Recliner',            LIV, 38, 40, 'chair', 'REC'),
        ('f_club',       'Club Chair',          LIV, 36, 36, 'chair', ''),
        ('f_wingback',   'Wingback Chair',      LIV, 34, 34, 'chair', ''),
        ('f_accent',     'Accent Chair',        LIV, 30, 30, 'chair', ''),
        ('f_glider',     'Glider / Rocker',     LIV, 30, 34, 'chair', 'GLDR'),
        ('f_coffee_r',   'Coffee Table – Rect', LIV, 48, 24, 'table', ''),
        ('f_coffee_rnd', 'Coffee Table – Round', LIV, 36, 36, 'table', '', {'round_': True}),
        ('f_coffee_sq',  'Coffee Table – Square', LIV, 36, 36, 'table', ''),
        ('f_coffee_oval','Coffee Table – Oval', LIV, 48, 28, 'table', '', {'round_': True}),
        ('f_endtable',   'End Table',           LIV, 22, 22, 'table', ''),
        ('f_sidetable',  'Side Table',          LIV, 18, 18, 'table', ''),
        ('f_console',    'Console Table',       LIV, 48, 16, 'table', 'CONS'),
        ('f_sofatable',  'Sofa Table',          LIV, 54, 14, 'table', ''),
        ('f_nesting',    'Nesting Tables',      LIV, 24, 20, 'table', ''),
        ('f_ottoman_r',  'Ottoman – Round',     LIV, 24, 24, 'table', '', {'round_': True}),
        ('f_ottoman_sq', 'Ottoman – Square',    LIV, 24, 24, 'table', ''),
        ('f_ottoman_st', 'Ottoman – Storage',   LIV, 40, 20, 'box', 'OTT'),
        ('f_pouf',       'Pouf',                LIV, 20, 20, 'circle', ''),
        ('f_tvstand',    'TV Stand / Media',    LIV, 60, 18, 'box', 'MEDIA'),
        ('f_entctr',     'Entertainment Center', LIV, 84, 20, 'box', 'ENT'),
        ('f_bookshelf',  'Bookshelf',           LIV, 36, 12, 'box', 'BOOKS'),
        ('f_bookshelf_t','Bookshelf – Tall',    LIV, 30, 12, 'box', 'BOOKS'),
        ('f_bench',      'Bench',               LIV, 48, 16, 'box', 'BENCH'),
        ('f_beanbag',    'Bean Bag',            LIV, 36, 36, 'circle', ''),
        ('f_floorlamp',  'Floor Lamp',          LIV, 16, 16, 'circle', 'LAMP'),
        ('f_barcart',    'Bar Cart',            LIV, 32, 18, 'box', 'CART'),
        ('f_piano_up',   'Piano – Upright',     LIV, 58, 24, 'box', 'PIANO'),
        ('f_piano_grand','Piano – Grand',       LIV, 60, 78, 'box', 'GRAND'),
        ('f_piano_bench','Piano Bench',         LIV, 30, 14, 'box', ''),
        ('f_planter_in', 'Indoor Planter',      LIV, 16, 16, 'plant', ''),
        ('f_rug_r',      'Area Rug – Rect',     LIV, 96, 60, 'box', 'RUG'),
        ('f_rug_rnd',    'Area Rug – Round',    LIV, 72, 72, 'circle', 'RUG'),
        ('f_fireplace',  'Fireplace',           LIV, 48, 18, 'box', 'FP'),
        ('f_fireplace_c','Fireplace – Corner',  LIV, 42, 42, 'corner_cab', 'FP'),
        ('f_woodstove',  'Wood Stove',          LIV, 30, 24, 'box', 'STOVE'),
        ('f_curio',      'Curio Cabinet',       LIV, 36, 16, 'box', 'CURIO'),
        ('f_bar_home',   'Home Bar',            LIV, 60, 24, 'box', 'BAR'),
    ]

    # ── Dining ────────────────────────────────────────────────────────────────
    for d in (36, 48, 60):
        R.append((f'f_dtbl_rnd{d}', f'Dining Table – Round {d}"', DIN, d, d, 'table', '', {'round_': True}))
    for s, wd, ht in [(4, 48, 36), (6, 72, 40), (8, 96, 42), (10, 120, 44)]:
        R.append((f'f_dtbl_rect{s}', f'Dining Table – Rect {s}-Seat', DIN, wd, ht, 'table', f'{s}'))
    R += [
        ('f_dtbl_sq',    'Dining Table – Square', DIN, 48, 48, 'table', ''),
        ('f_dtbl_oval',  'Dining Table – Oval',   DIN, 84, 42, 'table', '', {'round_': True}),
        ('f_dtbl_bar',   'Bar-Height Table',      DIN, 60, 30, 'table', 'BAR'),
        ('f_dtbl_pub',   'Pub Table',             DIN, 36, 36, 'table', 'PUB'),
        ('f_dchair',     'Dining Chair',          DIN, 18, 20, 'chair', ''),
        ('f_darmchair',  'Dining Arm Chair',      DIN, 22, 22, 'chair', ''),
        ('f_dbench',     'Dining Bench',          DIN, 48, 15, 'box', 'BENCH'),
        ('f_barstool',   'Bar Stool',             DIN, 16, 16, 'circle', ''),
        ('f_counterstool','Counter Stool',        DIN, 16, 16, 'circle', ''),
        ('f_buffet',     'Buffet',                DIN, 60, 18, 'box', 'BUFFET'),
        ('f_hutch',      'Hutch',                 DIN, 54, 18, 'box', 'HUTCH'),
        ('f_china',      'China Cabinet',         DIN, 48, 18, 'box', 'CHINA'),
        ('f_sideboard',  'Sideboard',             DIN, 60, 18, 'box', 'SIDE'),
        ('f_server',     'Server',                DIN, 42, 16, 'box', 'SRVR'),
        ('f_winerack',   'Wine Rack',             DIN, 24, 14, 'box', 'WINE'),
        ('f_highchair',  'High Chair',            DIN, 18, 20, 'chair', 'HC'),
        ('f_bakers',     "Baker's Rack",          DIN, 30, 16, 'box', 'RACK'),
    ]

    # ── Bedroom ───────────────────────────────────────────────────────────────
    for key, lbl, wd, ht in [
        ('twin', 'Twin 38×75', 38, 75), ('twinxl', 'Twin XL 38×80', 38, 80),
        ('full', 'Full 54×75', 54, 75), ('queen', 'Queen 60×80', 60, 80),
        ('king', 'King 76×80', 76, 80), ('calking', 'Cal King 72×84', 72, 84),
    ]:
        R.append((f'f_bed_{key}', f'Bed – {lbl}', BED, wd, ht, 'bed', ''))
    R += [
        ('f_bed_bunk',   'Bed – Bunk',         BED, 42, 80, 'bed', 'BUNK', {'pillows': 1}),
        ('f_bed_loft',   'Bed – Loft',         BED, 42, 80, 'bed', 'LOFT', {'pillows': 1}),
        ('f_bed_day',    'Bed – Daybed',       BED, 42, 80, 'bed', 'DAY', {'pillows': 1}),
        ('f_bed_trundle','Bed – Trundle',      BED, 42, 80, 'bed', 'TRND', {'pillows': 1}),
        ('f_bed_murphy', 'Bed – Murphy',       BED, 60, 84, 'box', 'MURPHY'),
        ('f_bed_platform','Bed – Platform Queen', BED, 62, 82, 'bed', ''),
        ('f_bed_canopy', 'Bed – Canopy King',  BED, 78, 84, 'bed', 'CANOPY'),
        ('f_crib',       'Crib',               BED, 30, 54, 'bed', 'CRIB', {'pillows': 1}),
        ('f_toddler',    'Toddler Bed',        BED, 30, 55, 'bed', 'TOD', {'pillows': 1}),
        ('f_bassinet',   'Bassinet',           BED, 20, 34, 'box', 'BASS'),
        ('f_nightstand', 'Nightstand',         BED, 20, 18, 'box', 'NS'),
        ('f_dresser',    'Dresser',            BED, 60, 20, 'box', 'DRESS'),
        ('f_dresser_d',  'Dresser – Double',   BED, 66, 20, 'box', 'DRESS'),
        ('f_chest',      'Chest of Drawers',   BED, 36, 20, 'box', 'CHEST'),
        ('f_chest_tall', 'Chest – Tall',       BED, 32, 18, 'box', 'CHEST'),
        ('f_armoire',    'Armoire',            BED, 48, 24, 'box', 'ARM'),
        ('f_wardrobe',   'Wardrobe',           BED, 48, 24, 'cabinet', 'WRDR', {'doors': 2}),
        ('f_vanity',     'Vanity + Bench',     BED, 48, 20, 'box', 'VAN'),
        ('f_cedar',      'Cedar Chest',        BED, 44, 18, 'box', 'CEDAR'),
        ('f_blanket',    'Blanket Chest',      BED, 40, 18, 'box', 'BLKT'),
        ('f_mirror_fl',  'Floor Mirror',       BED, 24, 6, 'box', 'MIRR'),
        ('f_reading',    'Reading Chair',      BED, 32, 34, 'chair', ''),
        ('f_changing',   'Changing Table',     BED, 34, 20, 'box', 'CHG'),
        ('f_ottoman_bed','Bed Ottoman',        BED, 48, 18, 'box', 'OTT'),
    ]

    # ── Office ────────────────────────────────────────────────────────────────
    for wd in (48, 60, 72):
        R.append((f'f_desk_{wd}', f'Desk – Straight {wd}"', OFF, wd, 30, 'desk', ''))
    R += [
        ('f_desk_l',     'Desk – L-Shape',     OFF, 66, 66, 'desk', '', {'shape': 'l'}),
        ('f_desk_u',     'Desk – U-Shape',     OFF, 72, 84, 'desk', 'U', {'shape': 'l'}),
        ('f_desk_exec',  'Desk – Executive',   OFF, 72, 36, 'desk', 'EXEC'),
        ('f_desk_corner','Desk – Corner',      OFF, 48, 48, 'desk', '', {'shape': 'l'}),
        ('f_desk_stand', 'Desk – Standing',    OFF, 48, 30, 'desk', 'STND'),
        ('f_credenza',   'Credenza',           OFF, 60, 20, 'box', 'CRED'),
        ('f_return',     'Desk Return',        OFF, 42, 24, 'box', 'RET'),
        ('f_task',       'Chair – Task',       OFF, 26, 26, 'chair', ''),
        ('f_execchair',  'Chair – Executive',  OFF, 28, 28, 'chair', 'EXEC'),
        ('f_guestchair', 'Chair – Guest',      OFF, 24, 24, 'chair', ''),
    ]
    for dr in (2, 3, 4):
        R.append((f'f_file_v{dr}', f'File – Vertical {dr}-Drawer', OFF, 15, 28, 'box', f'{dr}DR'))
    for dr in (2, 3, 4, 5):
        R.append((f'f_file_l{dr}', f'File – Lateral {dr}-Drawer', OFF, 36, 20, 'box', f'{dr}DR'))
    R += [
        ('f_bookcase_o', 'Bookcase',           OFF, 36, 12, 'box', 'BOOKS'),
        ('f_bookcase_t', 'Bookcase – Tall',    OFF, 30, 12, 'box', 'BOOKS'),
        ('f_storage_cab','Storage Cabinet',    OFF, 36, 18, 'cabinet', 'STOR', {'doors': 2}),
        ('f_conf_rnd',   'Conference – Round',   OFF, 48, 48, 'table', 'CONF', {'round_': True}),
        ('f_conf_boat',  'Conference – Boat 10', OFF, 120, 48, 'table', 'CONF'),
        ('f_conf_rect6', 'Conference – Rect 6',  OFF, 72, 42, 'table', 'CONF'),
        ('f_conf_rect8', 'Conference – Rect 8',  OFF, 96, 48, 'table', 'CONF'),
        ('f_conf_rect12','Conference – Rect 12', OFF, 144, 54, 'table', 'CONF'),
        ('f_cubicle',    'Workstation / Cubicle', OFF, 60, 60, 'box', 'CUBE'),
        ('f_cube_cluster','Cubicle Cluster (4)',  OFF, 120, 120, 'box', 'POD'),
        ('f_reception',  'Reception Desk',       OFF, 72, 36, 'desk', 'RECP', {'shape': 'l'}),
        ('f_whiteboard', 'Whiteboard',           OFF, 72, 4, 'box', 'WB'),
        ('f_printer',    'Printer / Copier',     OFF, 24, 24, 'box', 'COPY'),
        ('f_mailsort',   'Mail Sorter',          OFF, 36, 14, 'box', 'MAIL'),
        ('f_lockers',    'Lockers (bank)',       OFF, 48, 18, 'box', 'LOCK'),
        ('f_coatrack',   'Coat Rack',            OFF, 24, 24, 'circle', 'COAT'),
        ('f_safe',       'Safe',                 OFF, 24, 24, 'box', 'SAFE'),
        ('f_water_cooler','Water Cooler',        OFF, 12, 12, 'box', 'H2O'),
        ('f_vending',    'Vending Machine',      OFF, 40, 34, 'box', 'VEND'),
    ]

    # ── Outdoor ───────────────────────────────────────────────────────────────
    R += [
        ('f_patio_tbl_r','Patio Table – Round',  OUT, 48, 48, 'table', '', {'round_': True}),
        ('f_patio_tbl_x','Patio Table – Rect',   OUT, 72, 40, 'table', ''),
        ('f_patio_chair','Patio Chair',          OUT, 24, 24, 'chair', ''),
        ('f_chaise_out', 'Chaise Lounge',        OUT, 26, 76, 'box', 'CHAISE'),
        ('f_umbrella',   'Patio Umbrella',       OUT, 96, 96, 'circle', 'UMB'),
        ('f_grill_gas',  'Grill – Gas',          OUT, 52, 24, 'box', 'GRILL'),
        ('f_grill_char', 'Grill – Charcoal',     OUT, 30, 30, 'circle', 'BBQ'),
        ('f_grill_bi',   'Built-In Grill',       OUT, 36, 24, 'box', 'GRILL'),
        ('f_firepit_r',  'Fire Pit – Round',     OUT, 36, 36, 'circle', 'FIRE'),
        ('f_firepit_sq', 'Fire Pit – Square',    OUT, 36, 36, 'box', 'FIRE'),
        ('f_out_sofa',   'Outdoor Sofa',         OUT, 78, 34, 'sofa', '', {'seats': 3}),
        ('f_out_sect',   'Outdoor Sectional',    OUT, 96, 96, 'sofa', 'SECT', {'seats': 4}),
        ('f_out_bench',  'Garden Bench',         OUT, 48, 20, 'box', 'BENCH'),
        ('f_adirondack', 'Adirondack Chair',     OUT, 30, 34, 'chair', 'ADK'),
        ('f_picnic',     'Picnic Table',         OUT, 60, 60, 'table', 'PICNIC'),
        ('f_planter_r',  'Planter – Round',      OUT, 24, 24, 'plant', ''),
        ('f_planter_sq', 'Planter – Square',     OUT, 24, 24, 'box', 'PLTR'),
        ('f_planter_x',  'Planter Box – Rect',   OUT, 48, 16, 'box', 'PLTR'),
        ('f_hammock',    'Hammock',              OUT, 48, 84, 'box', 'HMK'),
        ('f_out_kitchen','Outdoor Kitchen',      OUT, 96, 30, 'box', 'OK'),
        ('f_out_bar',    'Outdoor Bar',          OUT, 60, 24, 'box', 'BAR'),
        ('f_cooler',     'Cooler / Ice Chest',   OUT, 30, 18, 'box', 'COOL'),
        ('f_swing',      'Porch Swing',          OUT, 60, 26, 'box', 'SWING'),
        ('f_bistro',     'Bistro Set',           OUT, 30, 30, 'table', 'BISTRO', {'round_': True}),
        ('f_glider_out', 'Outdoor Glider',       OUT, 54, 30, 'box', 'GLDR'),
    ]

    return R
