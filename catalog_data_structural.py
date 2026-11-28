"""Catalog data — Structural columns, beams, foundations, framing, connectors."""

STR = 'Structural'


def rows():
    R = []

    # ── Columns ───────────────────────────────────────────────────────────────
    for sz in ('4x4', '6x6', '8x8'):
        R.append((f's_col_wood_{sz}', f'Column – Wood {sz}', STR, 8, 8, 'column', sz, {'shape': 'square'}))
    R += [
        ('s_col_steel_w',  'Column – Steel W-Shape', STR, 10, 10, 'column', 'W', {'shape': 'steel'}),
        ('s_col_hss_sq',   'Column – HSS Square',    STR, 8, 8, 'column', 'HSS', {'shape': 'square'}),
        ('s_col_hss_rnd',  'Column – HSS Round',     STR, 8, 8, 'column', 'HSS', {'shape': 'round'}),
        ('s_col_pipe',     'Column – Pipe',          STR, 6, 6, 'column', 'PIPE', {'shape': 'round'}),
        ('s_col_lally',    'Column – Lally',         STR, 4, 4, 'column', 'LALLY', {'shape': 'round'}),
        ('s_col_conc_r',   'Column – Concrete Round', STR, 16, 16, 'column', 'CONC', {'shape': 'round'}),
        ('s_col_conc_sq',  'Column – Concrete Square', STR, 16, 16, 'column', 'CONC', {'shape': 'square'}),
        ('s_col_cmu',      'Column – CMU Pier',      STR, 16, 16, 'column', 'CMU', {'shape': 'square'}),
        ('s_col_brick',    'Column – Brick Pier',    STR, 16, 16, 'column', 'BRK', {'shape': 'square'}),
        ('s_col_glulam',   'Column – Glulam',        STR, 7, 7, 'column', 'GL', {'shape': 'square'}),
    ]

    # ── Beams ─────────────────────────────────────────────────────────────────
    R += [
        ('s_bm_2ply',  'Beam – 2-Ply Dimensional', STR, 96, 6, 'beam', '2-PLY'),
        ('s_bm_3ply',  'Beam – 3-Ply Dimensional', STR, 96, 8, 'beam', '3-PLY'),
        ('s_bm_lvl',   'Beam – LVL',               STR, 96, 6, 'beam', 'LVL'),
        ('s_bm_lsl',   'Beam – LSL',               STR, 96, 6, 'beam', 'LSL'),
        ('s_bm_psl',   'Beam – PSL (Parallam)',    STR, 96, 7, 'beam', 'PSL'),
        ('s_bm_glulam','Beam – Glulam',            STR, 120, 9, 'beam', 'GLULAM'),
        ('s_bm_steel_w','Beam – Steel W-Shape',    STR, 120, 8, 'beam', 'W-BM'),
        ('s_bm_channel','Beam – Steel Channel',    STR, 96, 6, 'beam', 'C'),
        ('s_bm_angle', 'Angle / Lintel',           STR, 60, 4, 'beam', 'L'),
        ('s_bm_header','Header',                    STR, 48, 6, 'beam', 'HDR'),
        ('s_bm_ridge', 'Ridge Beam',               STR, 144, 8, 'beam', 'RIDGE'),
        ('s_bm_flitch','Flitch Beam',              STR, 96, 6, 'beam', 'FLITCH'),
        ('s_bm_grade', 'Grade Beam',               STR, 120, 10, 'beam', 'GB'),
        ('s_bm_transfer','Transfer Beam',          STR, 144, 12, 'beam', 'TB'),
    ]

    # ── Posts & framing members ───────────────────────────────────────────────
    R += [
        ('s_post_4x4', 'Post – 4x4',              STR, 4, 4, 'column', '4x4', {'shape': 'square'}),
        ('s_post_6x6', 'Post – 6x6 PT',           STR, 6, 6, 'column', '6x6', {'shape': 'square'}),
        ('s_ijoist',   'I-Joist',                 STR, 96, 12, 'beam', 'I-JST'),
        ('s_ojoist',   'Open-Web Floor Truss',    STR, 120, 14, 'beam', 'OWT'),
        ('s_barjoist', 'Steel Bar Joist',         STR, 240, 24, 'beam', 'BJ'),
        ('s_dimjoist', 'Dimensional Joist',       STR, 96, 10, 'beam', 'JST'),
        ('s_truss_roof','Roof Truss',             STR, 288, 96, 'beam', 'TRUSS'),
        ('s_truss_scissor','Scissor Truss',       STR, 288, 96, 'beam', 'SCIS'),
        ('s_truss_floor','Floor Truss',           STR, 240, 14, 'beam', 'FT'),
        ('s_rafter',   'Rafter',                  STR, 120, 8, 'beam', 'RAF'),
        ('s_purlin',   'Purlin',                  STR, 96, 4, 'beam', 'PUR'),
        ('s_girt',     'Girt',                    STR, 96, 4, 'beam', 'GIRT'),
        ('s_stud',     'Stud',                    STR, 4, 96, 'beam', 'STUD'),
        ('s_ledger',   'Ledger Board',            STR, 120, 10, 'beam', 'LEDG'),
        ('s_blocking', 'Blocking',                STR, 14, 8, 'beam', 'BLK'),
    ]

    # ── Foundations ───────────────────────────────────────────────────────────
    R += [
        ('s_ftg_spread', 'Footing – Spread',      STR, 24, 24, 'box', 'FTG'),
        ('s_ftg_cont',   'Footing – Continuous',  STR, 120, 16, 'box', 'CFTG'),
        ('s_ftg_pier',   'Footing – Pier',        STR, 24, 24, 'box', 'PIER'),
        ('s_ftg_pile',   'Pile / Caisson',        STR, 18, 18, 'column', 'PILE', {'shape': 'round'}),
        ('s_ftg_helical','Helical Pier',          STR, 12, 12, 'column', 'HP', {'shape': 'round'}),
        ('s_ftg_pilecap','Pile Cap',              STR, 36, 36, 'box', 'CAP'),
        ('s_ftg_mat',    'Mat / Raft Foundation', STR, 120, 120, 'box', 'MAT'),
        ('s_fdn_wall',   'Foundation Wall',       STR, 120, 8, 'beam', 'FDN'),
        ('s_stem_wall',  'Stem Wall',             STR, 120, 8, 'beam', 'STEM'),
        ('s_slab',       'Slab on Grade',         STR, 120, 120, 'box', 'SLAB'),
        ('s_pilaster',   'Pilaster',              STR, 16, 24, 'box', 'PIL'),
        ('s_sonotube',   'Sonotube Pier',         STR, 12, 12, 'column', 'TUBE', {'shape': 'round'}),
    ]

    # ── Walls & frames ────────────────────────────────────────────────────────
    R += [
        ('s_bearing_wall','Bearing Wall',         STR, 120, 6, 'beam', 'BRG'),
        ('s_shear_wall', 'Shear Wall',            STR, 120, 6, 'beam', 'SW'),
        ('s_brace_frame','Braced Frame',          STR, 96, 96, 'box', 'BF'),
        ('s_moment',     'Moment Frame',          STR, 120, 96, 'box', 'MF'),
        ('s_cmu_wall',   'CMU Wall',              STR, 120, 8, 'beam', 'CMU'),
        ('s_retaining',  'Retaining Wall (struct)', STR, 120, 12, 'beam', 'RET'),
    ]

    # ── Connectors & hardware ─────────────────────────────────────────────────
    R += [
        ('s_holddown',  'Hold-Down',              STR, 6, 10, 'box', 'HD'),
        ('s_hanger',    'Joist Hanger',           STR, 6, 8, 'box', 'HGR'),
        ('s_strap',     'Strap Tie',              STR, 3, 16, 'box', 'STRAP'),
        ('s_anchor',    'Anchor Bolt',            STR, 4, 4, 'circle', 'AB'),
        ('s_baseplate', 'Steel Base Plate',       STR, 12, 12, 'box', 'BP'),
        ('s_saddle',    'Beam Saddle',            STR, 8, 8, 'box', 'SDL'),
        ('s_postbase',  'Post Base',              STR, 6, 6, 'box', 'PB'),
        ('s_postcap',   'Post Cap',               STR, 6, 6, 'box', 'PC'),
        ('s_hurricane', 'Hurricane Tie',          STR, 4, 5, 'box', 'H'),
        ('s_bearingplt','Bearing Plate',          STR, 10, 6, 'box', 'BRGP'),
    ]

    return R
