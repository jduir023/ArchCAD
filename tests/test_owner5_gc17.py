"""OWNER5: GC-17 review fixes in the shared takeoff paths (Dec 6 2026).

Synthetic drawings only (no saved drawing is read). Code values come from
code_tables; the insulation R-values there are provisional (HOLD b).
"""
from __future__ import annotations

import math

import code_tables as ct
from estimator import CodeChecker, EstimatorSettings, MaterialEstimator


def _room(x, y, w, h, label):
    return {'type': 'room', 'id': f'r{label}{x}{y}', 'x': x, 'y': y, 'w': w, 'h': h,
            'label': label}


def _wall(x1, y1, x2, y2, wt='exterior_6'):
    return {'type': 'wall', 'id': f'w{x1}{y1}{x2}{y2}', 'x1': x1, 'y1': y1,
            'x2': x2, 'y2': y2, 'wall_type': wt}


def _box_walls(x, y, w, h, wt='exterior_6'):
    return [_wall(x, y, x + w, y, wt), _wall(x + w, y, x + w, y + h, wt),
            _wall(x + w, y + h, x, y + h, wt), _wall(x, y + h, x, y, wt)]


def _lines(rep, text):
    return [ln for ln in rep.lines if text in ln.description]


# ── 1. save: the ridge direction is always written ───────────────────────────

def test_roof_ridge_y_round_trips_and_old_files_upgrade_to_y():
    from PySide6.QtWidgets import QApplication
    _app = QApplication.instance() or QApplication([])
    from items import RoofItem
    new = RoofItem.from_dict({'id': 'r1', 'x': 0, 'y': 0, 'w': 120, 'h': 144,
                              'pitch': 6, 'ridge': 'y'})
    assert new.to_dict().get('ridge') == 'y'
    old = RoofItem.from_dict({'id': 'r2', 'x': 0, 'y': 0, 'w': 120, 'h': 144, 'pitch': 6})
    assert old.to_dict().get('ridge') == 'y'     # OWNER6: old file upgraded on open
    fresh = RoofItem(120, 144, 6)
    assert fresh.to_dict().get('ridge') in ('x', 'y')


# ── 2. a 6 in wall lists 2x6 studs ────────────────────────────────────────────

def test_six_inch_walls_list_2x6_and_insulate_from_the_table():
    items = [_room(0, 0, 240, 240, 'Living')] + _box_walls(0, 0, 240, 240)
    rep = MaterialEstimator().run(items, EstimatorSettings(building_type='building',
                                                           stud_size='2x4'))
    assert _lines(rep, '2x6 stud')
    assert not _lines(rep, '2x4 stud')
    batt = _lines(rep, f'Batt insulation (R-{ct.INSUL_WALL_2X6_R}, 2x6 wall)')
    assert batt and 'provisional' in batt[0].notes


# ── 4. shed / accessory ───────────────────────────────────────────────────────

def _shed():
    return ([_room(0, 0, 120, 144, 'Shed')] + _box_walls(0, 0, 120, 144)
            + [{'type': 'roof', 'id': 'rf', 'x': 0, 'y': 0, 'w': 120, 'h': 144,
                'pitch': 6, 'ridge': 'y'}])


def test_shed_on_slab_pt_bottom_plate_no_mudsill_gables_and_fascia():
    s = EstimatorSettings(building_type='shed', foundation_type='slab',
                          roof_framing='truss', include_roof=True,
                          include_drywall=False, include_insulation=False,
                          include_flooring=False, rafter_overhang_ft=1.0)
    rep = MaterialEstimator().run(_shed(), s)
    assert not _lines(rep, 'PT 2×6 mudsill (')
    assert _lines(rep, 'bottom plate (sill on the slab)')
    osb = _lines(rep, 'OSB wall sheathing')[0]
    assert 'includes 25 sqft of gable-end triangles' in osb.notes   # 2 x 1/2 x 10 x 2.5
    fascia = _lines(rep, '2x6 fascia ×')
    assert sum(ln.qty for ln in fascia) == 6                       # 2 eaves + 4 rakes
    assert not [ln for ln in _lines(rep, 'rigid foam') if 'rim' in ln.description.lower()]


# ── 5. pole barn ──────────────────────────────────────────────────────────────

def test_pole_barn_bolts_skirt_screws_bracing_and_corner_trim():
    rep = MaterialEstimator().run([_room(0, 0, 360, 480, 'Barn')],
                                  EstimatorSettings(building_type='pole_barn',
                                                    include_roofing=True))
    bolts = _lines(rep, 'through-bolt with washers and nut')[0]
    # 2 per eave post through both bands, no overhead door here.
    assert bolts.qty > 0 and f'({bolts.qty})' in bolts.notes
    skirt = _lines(rep, '2x8 PT skirt board')
    assert skirt and all("× 10'" in ln.description for ln in skirt)
    assert _lines(rep, 'truss bracing')
    corner = _lines(rep, 'Corner trim (metal) ×')
    assert corner and corner[0].qty == 5
    screws = _lines(rep, 'Metal roofing screws')[0]
    assert '/ 250' in screws.notes


def test_pole_barn_code_check_reads_barn_truss_spacing_and_door_header():
    items = [_room(0, 0, 360, 480, 'Barn'),
             {'type': 'door', 'id': 'oh', 'x': 120, 'y': 0, 'width': 120,
              'height': 96, 'rotation': 0, 'door_style': 'overhead'}]
    s = EstimatorSettings(building_type='pole_barn', pb_truss_spacing_ft=4,
                          include_roof=True)
    rep = CodeChecker().run(items, s)
    truss = [i for i in rep.issues if i.element.startswith('Roof trusses')]
    assert truss and '48" o.c.' in truss[0].provided
    hdr = [i for i in rep.issues if i.element == 'Header' and '2x10' in i.provided]
    assert hdr and hdr[0].severity == 'OK'


# ── 6. home: crawl vents per R408.2 with a ground cover ──────────────────────

def test_crawl_vents_from_r408_table_and_ground_cover():
    items = [_room(0, 0, 576, 384, 'Living')] + _box_walls(0, 0, 576, 384)
    rep = MaterialEstimator().run(items, EstimatorSettings(building_type='building',
                                                           foundation_type='footer_block'))
    vent = _lines(rep, 'Foundation crawl space vent')
    assert len(vent) == 1
    need = 48 * 32 / ct.CRAWL_VENT_SF_PER_NET_SF_COVERED
    assert vent[0].qty == max(4, math.ceil(need / ct.CRAWL_VENT_NET_SF_EACH - 1e-9))
    # OWNER6: one poly line only (the b3 crawl ground vapor retarder when present)
    poly = _lines(rep, '6-mil poly crawl')
    assert len(poly) == 1
    assert _lines(rep, f'Floor batt insulation (R-{ct.INSUL_FLOOR_R})')
