"""Catalog data — Kitchen cabinets, appliances, laundry & utility.
Each row: (key, label, category, w_in, h_in, kind, tag[, extra_kwargs]).
"""

CAB = 'Kitchen Cabinets'
APP = 'Kitchen Appliances'
LAU = 'Laundry & Utility'


def rows():
    R = []

    # ── Base cabinets ─────────────────────────────────────────────────────────
    for wdt in (9, 12, 15, 18, 21, 24):
        R.append((f'k_base1_{wdt}', f'Base Cabinet {wdt}" (1-door)', CAB,
                  wdt, 24, 'cabinet', f'{wdt}"', {'doors': 1}))
    for wdt in (24, 27, 30, 33, 36, 39, 42, 48):
        R.append((f'k_base2_{wdt}', f'Base Cabinet {wdt}" (2-door)', CAB,
                  wdt, 24, 'cabinet', f'{wdt}"', {'doors': 2}))
    for wdt in (12, 15, 18, 24, 30, 36):
        R.append((f'k_drawer_{wdt}', f'Drawer Base {wdt}"', CAB,
                  wdt, 24, 'cabinet', f'{wdt}"', {'drawers': 3}))
    for wdt in (24, 30, 33, 36, 48):
        R.append((f'k_sinkbase_{wdt}', f'Sink Base {wdt}"', CAB,
                  wdt, 24, 'cabinet', f'SB {wdt}"', {'doors': 2}))
    for wdt in (33, 36):
        R.append((f'k_lazysusan_{wdt}', f'Corner Base / Lazy Susan {wdt}"', CAB,
                  wdt, wdt, 'corner_cab', 'LS'))
    for wdt in (42, 45, 48):
        R.append((f'k_blind_{wdt}', f'Blind Corner Base {wdt}"', CAB,
                  wdt, 24, 'cabinet', f'BC {wdt}"', {'doors': 1}))
    for wdt in (24, 30, 36):
        R.append((f'k_basedd_{wdt}', f'Base 1-Drawer/2-Door {wdt}"', CAB,
                  wdt, 24, 'cabinet', f'{wdt}"', {'doors': 2}))
    for wdt in (15, 18):
        R.append((f'k_trash_{wdt}', f'Trash Pull-Out Base {wdt}"', CAB,
                  wdt, 24, 'cabinet', 'TRASH', {'doors': 1}))
    R.append(('k_island_base', 'Kitchen Island Base', CAB, 48, 30, 'cabinet',
              'ISLAND', {'doors': 2}))

    # ── Wall cabinets (dashed = above counter) ────────────────────────────────
    for wdt in (12, 15, 18, 24, 30, 33, 36):
        for ht in (30, 36, 42):
            R.append((f'k_wall_{wdt}x{ht}', f'Wall Cabinet {wdt}×{ht}"', CAB,
                      wdt, 12, 'cabinet', f'{wdt}"', {'doors': 2, 'dashed': True}))
    for wdt in (24, 36):
        R.append((f'k_wallcorner_{wdt}', f'Wall Corner Cabinet {wdt}"', CAB,
                  wdt, 12, 'cabinet', 'CNR', {'doors': 1, 'dashed': True}))
    R.append(('k_wall_micro', 'Wall Microwave Cabinet 30"', CAB, 30, 12,
              'cabinet', 'MW', {'doors': 2, 'dashed': True}))
    R.append(('k_wall_fridge', 'Over-Fridge Cabinet 36"', CAB, 36, 12,
              'cabinet', 'OF', {'doors': 2, 'dashed': True}))
    for wdt in (30, 36):
        R.append((f'k_wall_range_{wdt}', f'Over-Range Cabinet {wdt}"', CAB,
                  wdt, 12, 'cabinet', 'OR', {'doors': 2, 'dashed': True}))

    # ── Tall cabinets ─────────────────────────────────────────────────────────
    for wdt in (18, 24, 30, 36):
        R.append((f'k_pantry_{wdt}', f'Pantry Cabinet {wdt}"', CAB,
                  wdt, 24, 'cabinet', f'PANTRY {wdt}"', {'doors': 2}))
    for wdt in (27, 30, 33):
        R.append((f'k_ovencab_{wdt}', f'Oven Tall Cabinet {wdt}"', CAB,
                  wdt, 24, 'appliance', 'OVEN'))
    for wdt in (18, 24):
        R.append((f'k_utility_{wdt}', f'Utility Cabinet {wdt}"', CAB,
                  wdt, 24, 'cabinet', f'UTIL {wdt}"', {'doors': 2}))
    R.append(('k_broom', 'Broom Cabinet 18"', CAB, 18, 24, 'cabinet',
              'BROOM', {'doors': 1}))

    # ── Kitchen appliances ────────────────────────────────────────────────────
    for wdt in (30, 36):
        R.append((f'k_range_e_{wdt}', f'Range – Electric {wdt}"', APP, wdt, 26, 'appliance', 'RANGE'))
        R.append((f'k_range_g_{wdt}', f'Range – Gas {wdt}"', APP, wdt, 26, 'appliance', 'GAS RG'))
    R.append(('k_range_slidein', 'Slide-In Range 30"', APP, 30, 26, 'appliance', 'RANGE'))
    R.append(('k_range_double', 'Double-Oven Range 30"', APP, 30, 27, 'appliance', 'DBL RG'))
    R.append(('k_range_pro', 'Pro Range 48"', APP, 48, 27, 'appliance', 'PRO RG'))
    for wdt in (30, 36):
        R.append((f'k_cooktop_g_{wdt}', f'Cooktop – Gas {wdt}"', APP, wdt, 21, 'appliance', 'COOKTOP'))
        R.append((f'k_cooktop_e_{wdt}', f'Cooktop – Electric {wdt}"', APP, wdt, 21, 'appliance', 'COOKTOP'))
        R.append((f'k_cooktop_i_{wdt}', f'Cooktop – Induction {wdt}"', APP, wdt, 21, 'appliance', 'INDUCT'))
    for wdt in (24, 27, 30):
        R.append((f'k_walloven_{wdt}', f'Wall Oven – Single {wdt}"', APP, wdt, 24, 'appliance', 'OVEN'))
    for wdt in (27, 30):
        R.append((f'k_walloven2_{wdt}', f'Wall Oven – Double {wdt}"', APP, wdt, 24, 'appliance', 'DBL OV'))
    R.append(('k_micro_otr', 'Microwave – Over-Range 30"', APP, 30, 15, 'appliance', 'MW'))
    R.append(('k_micro_built', 'Microwave – Built-In 24"', APP, 24, 15, 'appliance', 'MW'))
    R.append(('k_micro_ctr', 'Microwave – Countertop 22"', APP, 22, 14, 'appliance', 'MW'))
    R.append(('k_micro_drawer', 'Microwave Drawer 24"', APP, 24, 15, 'appliance', 'MW DR'))
    for wdt in (30, 36, 42):
        R.append((f'k_hood_{wdt}', f'Range Hood {wdt}"', APP, wdt, 18, 'appliance', 'HOOD'))
    R.append(('k_hood_island', 'Island Hood 36"', APP, 36, 24, 'appliance', 'ISL HOOD'))
    R.append(('k_hood_downdraft', 'Downdraft Vent 30"', APP, 30, 6, 'appliance', 'DOWNDRAFT'))
    for wdt in (18, 24):
        R.append((f'k_dishwasher_{wdt}', f'Dishwasher {wdt}"', APP, wdt, 24, 'appliance', 'DW'))
    R.append(('k_dishdrawer', 'Dish Drawer 24"', APP, 24, 24, 'appliance', 'DW DR'))
    for wdt in (30, 33, 36):
        R.append((f'k_fridge_tf_{wdt}', f'Refrigerator – Top Freezer {wdt}"', APP, wdt, 30, 'appliance', 'FRIDGE'))
    for wdt in (33, 36):
        R.append((f'k_fridge_fd_{wdt}', f'Refrigerator – French Door {wdt}"', APP, wdt, 32, 'appliance', 'FRIDGE'))
        R.append((f'k_fridge_sbs_{wdt}', f'Refrigerator – Side-by-Side {wdt}"', APP, wdt, 32, 'appliance', 'FRIDGE'))
    for wdt in (30, 33):
        R.append((f'k_fridge_bf_{wdt}', f'Refrigerator – Bottom Freezer {wdt}"', APP, wdt, 32, 'appliance', 'FRIDGE'))
    R.append(('k_fridge_cd', 'Refrigerator – Counter-Depth 36"', APP, 36, 26, 'appliance', 'FRIDGE'))
    for wdt in (42, 48):
        R.append((f'k_fridge_bi_{wdt}', f'Refrigerator – Built-In {wdt}"', APP, wdt, 26, 'appliance', 'FRIDGE'))
    R.append(('k_freezer_upright', 'Freezer – Upright 30"', APP, 30, 30, 'appliance', 'FREEZER'))
    R.append(('k_freezer_chest', 'Freezer – Chest 48"', APP, 48, 26, 'appliance', 'FREEZER'))
    R.append(('k_wine_cooler', 'Wine Cooler 24"', APP, 24, 24, 'appliance', 'WINE'))
    R.append(('k_beverage', 'Beverage Center 24"', APP, 24, 24, 'appliance', 'BEV'))
    R.append(('k_ice_maker', 'Ice Maker 15"', APP, 15, 24, 'appliance', 'ICE'))
    R.append(('k_disposal', 'Garbage Disposal', APP, 8, 8, 'circle', 'DISP'))
    R.append(('k_compactor', 'Trash Compactor 15"', APP, 15, 24, 'appliance', 'COMP'))
    R.append(('k_warming', 'Warming Drawer 30"', APP, 30, 10, 'appliance', 'WARM'))
    R.append(('k_coffee_bi', 'Built-In Coffee 24"', APP, 24, 18, 'appliance', 'COFFEE'))

    # ── Laundry & utility ─────────────────────────────────────────────────────
    R.append(('l_washer_top', 'Washer – Top Load 27"', LAU, 27, 27, 'appliance', 'WASH'))
    R.append(('l_washer_front', 'Washer – Front Load 27"', LAU, 27, 30, 'appliance', 'WASH'))
    R.append(('l_dryer', 'Dryer 27"', LAU, 27, 30, 'appliance', 'DRYER'))
    R.append(('l_stack', 'Stacked Washer/Dryer 27"', LAU, 27, 30, 'appliance', 'W/D'))
    R.append(('l_wd_combo', 'Washer/Dryer Combo 24"', LAU, 24, 26, 'appliance', 'W/D'))
    R.append(('l_pedestal', 'Laundry Pedestal 27"', LAU, 27, 15, 'box', 'PED'))
    R.append(('l_laundry_sink', 'Laundry Sink / Tub', LAU, 24, 22, 'sink', 'TUB', {'bowls': 1}))
    R.append(('l_mop_sink', 'Mop / Service Sink', LAU, 24, 24, 'sink', 'MOP', {'bowls': 1}))
    R.append(('l_water_softener', 'Water Softener', LAU, 18, 18, 'circle', 'SOFT'))
    R.append(('l_wh_40', 'Water Heater – 40 gal', LAU, 20, 20, 'circle', 'WH40'))
    R.append(('l_wh_50', 'Water Heater – 50 gal', LAU, 22, 22, 'circle', 'WH50'))
    R.append(('l_wh_80', 'Water Heater – 80 gal', LAU, 26, 26, 'circle', 'WH80'))
    R.append(('l_wh_tankless', 'Water Heater – Tankless', LAU, 14, 22, 'box', 'TANKLESS'))
    R.append(('l_fold_counter', 'Folding Counter 48"', LAU, 48, 24, 'box', 'FOLD'))
    R.append(('l_iron_board', 'Ironing Board', LAU, 14, 54, 'box', 'IRON'))
    R.append(('l_laundry_cab', 'Laundry Cabinet 30"', LAU, 30, 24, 'cabinet', 'LNDRY', {'doors': 2}))
    R.append(('l_utility_shelf', 'Utility Shelving 48"', LAU, 48, 18, 'box', 'SHELF'))
    R.append(('l_sump', 'Sump Pump Basin', LAU, 18, 18, 'circle', 'SUMP'))
    R.append(('l_floor_drain', 'Floor Drain', LAU, 8, 8, 'circle', 'FD'))
    R.append(('l_utility_tub', 'Utility Tub – Double', LAU, 40, 22, 'sink', 'TUB', {'bowls': 2}))

    return R
