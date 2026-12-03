"""Exterior wainscot materials for houses, sheds and other non-pole buildings
(owner t795u).

Data comes from real product lines and the color names printed on supply-house
and maker sites (Lowe's, Home Depot, Hardie, LP, Royal, Ply Gem, Union
Corrugating, Quikrete, Cultured Stone, Boral, GenStone). Research notes and
every source URL live in ops/denncad/wainscot-materials.json and .md.
Color hex values are a render approximation of the printed name, not maker
data. Pole barns keep their own metal wainscot path (estimator pb_wainscot).

Everything here is pure data and arithmetic, so tests need no Qt.
"""
from __future__ import annotations

import math

MIN_HEIGHT_FT = 3.0
MAX_HEIGHT_FT = 6.0
DEFAULT_HEIGHT_FT = 3.0
DEFAULT_MATERIAL = 'stone_veneer'
WASTE_PCT = 10.0            # owner rule: 10% waste on cladding

_SHORT = {
    'stone_veneer': 'Stone veneer (ledgestone)',
    'faux_stone_panel': 'Faux stone panel (stacked)',
    'thin_brick': 'Thin brick',
    'fc_lap': 'Fiber-cement lap',
    'fc_panel_bb': 'Fiber-cement board & batten',
    'lp_lap': 'Engineered-wood lap (LP SmartSide)',
    'lp_panel_bb': 'Engineered-wood board & batten (LP)',
    'vinyl_lap': 'Vinyl lap',
    'vinyl_shake': 'Vinyl shake',
    'metal_panel': 'Metal wall panel',
    'cedar_bb': 'Cedar board & batten',
    'stucco': 'Stucco',
    'split_face_block': 'Split-face block',
}

MATERIALS = [{'id': 'stone_veneer',
  'label': 'Manufactured stone veneer (Cultured Stone Country Ledgestone)',
  'family': 'stone',
  'renderer': 'stone_ledge',
  'mode': 'area_box',
  'brand': 'Owens Corning Cultured Stone',
  'product': 'Country Ledgestone flats and corners',
  'coverage': {'unit': 'box',
               'sqft_per_unit': 12.25,
               'unit_label': 'HandiPak flat',
               'big_box_sqft': 124,
               'corner_lf_per_box': 8.0},
  'cov_note': 'coverage assumes 1/2 in mortar joints; stones 4-1/4 to 22 in long, 1-1/2 to 6-1/2 in high',
  'cap': {'name': 'Stone sill / water-table cap',
          'product': 'Evolve Stone Universal Sill (25 lin ft per box)',
          'unit': 'box',
          'lf_per_unit': 25.0},
  'color_sources': ['https://stonesdirect.com/products/cultured-stone-country-ledgestone-veneer-massachusetts'],
  'product_urls': ['https://stonesdirect.com/products/cultured-stone-country-ledgestone-veneer-massachusetts',
                   'https://www.mutualmaterials.com/product/cultured-stone-country-ledgestone/',
                   'https://www.eriematerials.com/catalog/92/'],
  'colors': (('Ashfall', '#9a9a94'),
             ('Aspen', '#bdb8aa'),
             ('Black Rundle', '#3b3b3d'),
             ('Bucks County', '#a9a095'),
             ('Caramel', '#b58a5a'),
             ('Chardonnay', '#cdbf9e'),
             ('Echo Ridge', '#8c8579'),
             ('Grand Mesa', '#a8896b'),
             ('Gunnison', '#8a8883'),
             ('Hudson Bay', '#6e747a'),
             ('Mojave', '#b09a78'),
             ('Sevilla', '#9b6a4c'),
             ('Skyline', '#a3a6a8'),
             ('Wheaton', '#c2ab82'),
             ('White Oak', '#c7b79a'),
             ('Wolf Creek', '#7b756b'))},
 {'id': 'faux_stone_panel',
  'label': 'Faux stone panels (GenStone Stacked Stone)',
  'family': 'stone',
  'renderer': 'stone_stack',
  'mode': 'piece_panel',
  'brand': 'GenStone',
  'product': 'Stacked Stone panels, ledger, outside corners',
  'coverage': {'unit': 'panel',
               'sqft_per_unit': 3.2,
               'unit_label': '41 x 11.25 in panel (HD lists 42 x 12 in)'},
  'cov_note': 'genstone.com: 3.2 SQFT per panel; HD model G2SSxxHP',
  'cap': {'name': 'Ledger (wainscot cap)',
          'product': 'GenStone Stacked Stone Ledger 2 x 3.5 x 42 in (3.5 lin ft)',
          'unit': 'piece',
          'lf_per_unit': 3.5},
  'color_sources': ['https://genstone.com/stacked-stone'],
  'product_urls': ['https://www.homedepot.com/b/Building-Materials-Siding-Stone-Veneer-Siding/GenStone/Stacked-Stone/N-5yc1vZc85vZfxcZ1z0r6qn',
                   'https://genstone.com/stacked-stone',
                   'https://genstone.com/inspiration-gallery/exterior/tims-stacked-stone-wainscoting'],
  'colors': (('Coffee', '#6b4a37'),
             ('Desert Sunrise', '#b79a79'),
             ('Iron Ore', '#4a4a4d'),
             ('Kenai', '#8e7b66'),
             ('Keystone', '#9c9486'),
             ('Northern Slate', '#6f7378'),
             ('Stratford', '#a69f95'),
             ('Vanilla Bean', '#d5c8a8'),
             ('Arctic Smoke', '#8f9396'))},
 {'id': 'thin_brick',
  'label': 'Thin brick veneer (Boral Thin Brick)',
  'family': 'brick',
  'renderer': 'brick',
  'mode': 'area_box',
  'brand': 'Boral',
  'product': 'Thin Brick Clay Veneer Queen flats and corners',
  'coverage': {'unit': 'box',
               'sqft_per_unit': 4.26,
               'unit_label': '24 queen flats',
               'corner_lf_per_box': 3.2},
  'cov_note': '5.63 brick/sqft, 3/8 in joint; brick 2-3/4 x 7-5/8 x 5/8 in',
  'cap': {'name': 'Brick/stone sill cap',
          'product': 'Evolve Stone Universal Sill (25 lin ft per box)',
          'unit': 'box',
          'lf_per_unit': 25.0},
  'color_sources': ['https://doczz.net/doc/934248/boral-thin-brick-brochure'],
  'product_urls': ['https://www.siteone.com/en/b022-09240-boral-thin-brick-clay-veneer-queen-size-flats-tobacco-road-426-sq-ftbox/p/1007381',
                   'http://www.allthingsstone.com/ca-en/wp-content/uploads/2017/07/CSI-Boral%C2%AE-Thin-Brick-Brochure.pdf'],
  'colors': (('Alamo', '#a45a3f'),
             ('Capers Island', '#c9b79a'),
             ('Coastal Bluff', '#b9a58a'),
             ('Olde Columbia', '#9d5a43'),
             ('Old Edisto', '#a88e72'),
             ('Old Guignard', '#8f4a38'),
             ('Marsh Pointe', '#7d6a5a'),
             ('Mt Rushmore', '#8a8480'),
             ('Sandy Creek', '#b49a78'),
             ('Tobacco Road', '#6b4a3a'))},
 {'id': 'fc_lap',
  'label': 'Fiber-cement lap siding (HardiePlank ColorPlus)',
  'family': 'lap',
  'renderer': 'lap',
  'mode': 'piece_lap',
  'brand': 'James Hardie',
  'product': 'HardiePlank HZ5/HZ10 5/16 x 8.25 in x 12 ft, 7 in exposure',
  'coverage': {'unit': 'piece', 'piece_len_ft': 12.0, 'exposure_in': 7.0, 'pcs_per_100sqft': 14.3},
  'cov_note': '8.25 in plank, 7 in exposure; 14.3 pcs per square (catalog)',
  'cap': {'name': 'Trim board + Z flashing at the break',
          'product': 'HardieTrim 5/4 x 4 x 12 ft ColorPlus (water-table board) with 10 ft Z-flashing above',
          'unit': 'piece',
          'lf_per_unit': 12.0,
          'z_flash_lf_per_piece': 10.0},
  'color_sources': ['https://www.lowes.com/pdf/RS29455_HS2436_ColorPlusTechnology_DesignGuide_0525.pdf'],
  'product_urls': ['https://www.homedepot.com/p/James-Hardie-Hardie-Plank-HZ10-8-25-in-x-144-in-Statement-Collection-Mountain-Sage-Cedarmill-Fiber-Cement-Lap-Siding-980131/305476951',
                   'https://bmc.a.bigcontent.io/v1/static/James_Hardie_South_Plains_Product_Catalog_2026.pdf'],
  'colors': (('Arctic White', '#f1f0ea'),
             ('Light Mist', '#d6d8d6'),
             ('Pearl Gray', '#bdbfbf'),
             ('Gray Slate', '#7b8083'),
             ('Aged Pewter', '#8d8f8a'),
             ('Night Gray', '#4b4f52'),
             ('Iron Gray', '#44484b'),
             ('Midnight Black', '#26282a'),
             ('Cobble Stone', '#c4b9a5'),
             ('Navajo Beige', '#d3c3a0'),
             ('Monterey Taupe', '#a39682'),
             ('Khaki Brown', '#8b7b62'),
             ('Timber Bark', '#6b5a48'),
             ('Rich Espresso', '#4a3a30'),
             ('Mountain Sage', '#7e8c75'),
             ('Boothbay Blue', '#6f8399'),
             ('Evening Blue', '#4f627a'),
             ('Deep Ocean', '#3e5468'),
             ('Countrylane Red', '#8a3b34'))},
 {'id': 'fc_panel_bb',
  'label': 'Fiber-cement board-and-batten (HardiePanel + batten)',
  'family': 'board_batten',
  'renderer': 'board_batten',
  'mode': 'piece_panel',
  'brand': 'James Hardie',
  'product': 'HardiePanel 4x8 / 48 x 120 in vertical siding with HardieTrim batten',
  'coverage': {'unit': 'panel',
               'sqft_per_unit': 32.0,
               'panel_w_in': 48,
               'panel_h_in': 96,
               'batten_oc_in': 12},
  'cov_note': '4x8x5/16 panel = 32 sqft; 4x10 (48 x 120 in) = 40 sqft; battens over joints/at even spacing',
  'cap': {'name': 'Trim board + Z flashing at the break',
          'product': 'HardieTrim 5/4 x 4 x 12 ft + 10 ft Z-flashing',
          'unit': 'piece',
          'lf_per_unit': 12.0,
          'z_flash_lf_per_piece': 10.0},
  'color_sources': ['https://griffbuildingsupplies.com/products/hardiepanel-4x8-colorplus'],
  'product_urls': ['https://www.lowes.com/pd/James-Hardie-48-in-x-120-in-ColorPlus-HZ10-HardiePanel-Mountain-Sage-Cedarmill-Fiber-Cement-Vertical-Siding/3554700',
                   'https://griffbuildingsupplies.com/products/hardiepanel-4x8-colorplus',
                   'https://ubrothersconstruction.com/catalog/siding/item/james-hardie-board-and-batten'],
  'colors': (('Arctic White', '#f1f0ea'),
             ('Light Mist', '#d6d8d6'),
             ('Pearl Gray', '#bdbfbf'),
             ('Gray Slate', '#7b8083'),
             ('Aged Pewter', '#8d8f8a'),
             ('Night Gray', '#4b4f52'),
             ('Iron Gray', '#44484b'),
             ('Midnight Black', '#26282a'),
             ('Cobble Stone', '#c4b9a5'),
             ('Navajo Beige', '#d3c3a0'),
             ('Monterey Taupe', '#a39682'),
             ('Khaki Brown', '#8b7b62'),
             ('Timber Bark', '#6b5a48'),
             ('Rich Espresso', '#4a3a30'),
             ('Mountain Sage', '#7e8c75'),
             ('Boothbay Blue', '#6f8399'),
             ('Evening Blue', '#4f627a'),
             ('Deep Ocean', '#3e5468'),
             ('Countrylane Red', '#8a3b34'))},
 {'id': 'lp_lap',
  'label': 'Engineered-wood lap siding (LP SmartSide ExpertFinish)',
  'family': 'lap',
  'renderer': 'lap',
  'mode': 'piece_lap',
  'brand': 'LP Building Solutions',
  'product': 'SmartSide ExpertFinish Brushed Smooth 3/8 x 8 in x 16 ft lap',
  'coverage': {'unit': 'piece', 'piece_len_ft': 16.0, 'exposure_in': 6.5},
  'cov_note': 'exposure 6.5 in per supplier coverage guides (verify at install); 16 ft x 6.5 in = 8.67 sqft '
              'per piece',
  'cap': {'name': 'Trim board + Z flashing at the break',
          'product': 'SmartSide trim (matching ExpertFinish) with 10 ft Z-flashing',
          'unit': 'piece',
          'lf_per_unit': 16.0,
          'z_flash_lf_per_piece': 10.0},
  'color_sources': ['https://www.lpcorp.com/products/siding-trim/colors-inspiration/expertfinish-colors'],
  'product_urls': ['https://www.homedepot.com/p/3-8-in-x-8-in-x-16-ft-Composite-SmartSide-ExpertFinish-Brushed-Smooth-Lap-Garden-Sage-45659/336860132',
                   'https://www.lpcorp.com/products/siding-trim/colors-inspiration/expertfinish-colors'],
  'colors': (('Snowscape White', '#f2f1ec'),
             ('Sand Dunes', '#d9cdb4'),
             ('Desert Stone', '#b8a78c'),
             ('Prairie Clay', '#a98f74'),
             ('Quarry Gray', '#8d9091'),
             ('Terra Brown', '#6f5a4a'),
             ('Harvest Honey', '#b98f4f'),
             ('Timberland Suede', '#8a6f55'),
             ('Garden Sage', '#8a9a80'),
             ('Redwood Red', '#7c3a32'),
             ('Tundra Gray', '#a9adb0'),
             ('Summit Blue', '#5b7088'),
             ('Rapids Blue', '#6c8aa3'),
             ('Cavern Steel', '#5d6468'),
             ('Midnight Shadow', '#2f3336'),
             ('Abyss Black', '#1f2123'))},
 {'id': 'lp_panel_bb',
  'label': 'Engineered-wood board-and-batten (LP SmartSide panel)',
  'family': 'board_batten',
  'renderer': 'board_batten',
  'mode': 'piece_panel',
  'brand': 'LP Building Solutions',
  'product': 'SmartSide ExpertFinish 4x8 no-groove panel + trim batten',
  'coverage': {'unit': 'panel',
               'sqft_per_unit': 32.0,
               'panel_w_in': 48,
               'panel_h_in': 96,
               'batten_oc_in': 12},
  'cov_note': '4x8 panel = 32 sqft',
  'cap': {'name': 'Trim board + Z flashing at the break',
          'product': 'SmartSide trim + 10 ft Z-flashing',
          'unit': 'piece',
          'lf_per_unit': 16.0,
          'z_flash_lf_per_piece': 10.0},
  'color_sources': ['https://www.lpcorp.com/products/siding-trim/colors-inspiration/expertfinish-colors'],
  'product_urls': ['https://www.lpcorp.com/products/siding-trim/colors-inspiration/expertfinish-colors',
                   'https://downloads.ctfassets.net/89s5b832f23c/4tDIMdDK3zVfSDdDhJjDKk/a3e575397a891c365be19f302c543cac/LP_SmartSide_2026_Product_Catalog.pdf'],
  'colors': (('Snowscape White', '#f2f1ec'),
             ('Sand Dunes', '#d9cdb4'),
             ('Desert Stone', '#b8a78c'),
             ('Prairie Clay', '#a98f74'),
             ('Quarry Gray', '#8d9091'),
             ('Terra Brown', '#6f5a4a'),
             ('Harvest Honey', '#b98f4f'),
             ('Timberland Suede', '#8a6f55'),
             ('Garden Sage', '#8a9a80'),
             ('Redwood Red', '#7c3a32'),
             ('Tundra Gray', '#a9adb0'),
             ('Summit Blue', '#5b7088'),
             ('Rapids Blue', '#6c8aa3'),
             ('Cavern Steel', '#5d6468'),
             ('Midnight Shadow', '#2f3336'),
             ('Abyss Black', '#1f2123'))},
 {'id': 'vinyl_lap',
  'label': 'Vinyl lap siding (Royal / Durabuilt Double 4 Dutch Lap)',
  'family': 'lap',
  'renderer': 'lap',
  'mode': 'carton_square',
  'brand': 'Westlake Royal / Durabuilt',
  'product': 'Double 4 Dutch Lap 8 in x 150 in panels, 24 per carton',
  'coverage': {'unit': 'carton',
               'sqft_per_unit': 200.0,
               'unit_label': 'carton = 2 squares',
               'exposure_in': 4.0},
  'cov_note': '24 panels per carton, 200 sqft',
  'cap': {'name': 'Undersill / J-channel at the break',
          'product': 'Matching-color undersill trim, 12 ft (EDCO) with 10 ft Z-flashing',
          'unit': 'piece',
          'lf_per_unit': 12.0,
          'z_flash_lf_per_piece': 10.0},
  'color_sources': ['https://westlakeroyal.canto.com/direct/document/sp38h5cpr50jb88nr01fsg1q5i/bUu_Qh8Pj592XAx2b-wFLIotc4A/original?amp=&content-type=application%2Fpdf&name=WRBP_US_ProductGuide_2025_v5_FNL_LR.pdf'],
  'product_urls': ['https://www.lowes.com/pd/Durabuilt-440-Vinyl-Siding-Panel-Double-4-Dutch-Lap-White-8-in-x-150-in/50152288',
                   'https://westlakeroyal.canto.com/direct/document/sp38h5cpr50jb88nr01fsg1q5i/bUu_Qh8Pj592XAx2b-wFLIotc4A/original?amp=&content-type=application%2Fpdf&name=WRBP_US_ProductGuide_2025_v5_FNL_LR.pdf'],
  'colors': (('Cypress', '#7a8a72'),
             ('Pebble Clay', '#b2a08a'),
             ('Storm', '#6d7479'),
             ('Walnut', '#6a5446'),
             ('Tree Moss', '#76815e'),
             ('Rockslide', '#8a8782'),
             ('Soft Maple', '#c9aa80'),
             ('Vintage Cream', '#e6dcc0'),
             ('Sand', '#cdbd9d'),
             ('Brownstone', '#7b6657'),
             ('Royal White', '#f0efe9'),
             ('Heather', '#9a9aa0'),
             ('Wicker', '#c7b99c'),
             ('Harvard Slate', '#5f666c'),
             ('Linen', '#e2dccb'),
             ('Flagstone', '#9b9487'),
             ('Blue Gray', '#7b8d9c'),
             ('Sterling', '#b4b7b8'),
             ('Silver Mist', '#c9ccce'),
             ('Toasted Almond', '#bba17f'))},
 {'id': 'vinyl_shake',
  'label': 'Vinyl shake / shingle siding (Ply Gem Cedar Dimensions)',
  'family': 'shake',
  'renderer': 'shake',
  'mode': 'carton_square',
  'brand': 'Ply Gem',
  'product': 'Cedar Dimensions Double 7 in straight-edge shingle panels, 67.5 in long, 14 in exposure',
  'coverage': {'unit': 'carton',
               'sqft_per_unit': 50.0,
               'unit_label': '10 panels = 1/2 square',
               'exposure_in': 14.0},
  'cov_note': 'carton covers 1/2 square (50 sqft)',
  'cap': {'name': 'Undersill trim at the break',
          'product': 'Matching-color undersill trim 12 ft (EDCO) + 10 ft Z-flashing',
          'unit': 'piece',
          'lf_per_unit': 12.0,
          'z_flash_lf_per_piece': 10.0},
  'color_sources': ['https://images.thdstatic.com/catalog/pdfImages/d5/d57864f5-6bb9-4a62-8e6a-957b4da19eed.pdf'],
  'product_urls': ['https://www.homedepot.com/p/Ply-Gem-Cedar-Dimensions-Double-7-in-0-100-in-Polypropylene-Shingle-4-ft-6-in-Woodgrain-Sand-CEDAR7-M4-CEDAR7-M4/305982786',
                   'https://www.plygem.com/siding/collections/cedar-dimensions/',
                   'https://images.thdstatic.com/catalog/pdfImages/d5/d57864f5-6bb9-4a62-8e6a-957b4da19eed.pdf'],
  'colors': (('White', '#efefe9'),
             ('Pewter', '#8c8e8d'),
             ('Sand', '#cbbb9a'),
             ('Sunrise Yellow', '#d5b25a'),
             ('Wicker', '#c3b08e'),
             ('Khaki', '#b7a67f'),
             ('Nantucket Gray', '#9aa0a3'),
             ('Thistle', '#a99aa1'),
             ('Brunswick', '#5d6b5a'),
             ('Canyon', '#a9714a'),
             ('Dublin', '#4b6a55'),
             ('Granite', '#7f8386'),
             ('Iron', '#55595c'),
             ('Montana Suede', '#8b6f58'),
             ('Russet Red', '#8a4036'),
             ('Shadow', '#4a4d50'),
             ('Wedgewood', '#7390ab'),
             ('Willow', '#8b9a7e'),
             ('Shaded Cedar', '#9a7a58'),
             ('Shaded Gray', '#8a8d8f'))},
 {'id': 'metal_panel',
  'label': 'Metal wall panel (Union Corrugating MasterRib, 29 ga SMP)',
  'family': 'metal',
  'renderer': 'metal_rib',
  'mode': 'piece_metal',
  'brand': 'Union Corrugating',
  'product': "MasterRib 29 ga residential/post-frame colors (Gibraltar SM-Rib also sold at HD/Lowe's)",
  'coverage': {'unit': 'piece', 'cover_ft': 3.0},
  'cov_note': '3 ft cover, cut to length; same rule as pole-barn wall metal',
  'cap': {'name': 'Wainscot trim (transition/Z, chair rail)',
          'product': '10 ft metal transition/Z trim',
          'unit': 'piece',
          'lf_per_unit': 10.0},
  'color_sources': ['https://www.unioncorrugating.com/wp-content/uploads/Widen%20Assets/Color%20ChartsResidentialColorChart-2022-Web.pdf'],
  'product_urls': ['https://www.unioncorrugating.com/union-products/masterrib/',
                   'https://www.unioncorrugating.com/wp-content/uploads/Widen%20Assets/Color%20ChartsResidentialColorChart-2022-Web.pdf',
                   'https://www.lowes.com/pd/Gibraltar-Building-Products-8-ft-SM-Rib-Galvalume-Steel-29-Gauge-Roof-Siding-Panel-in-Green/5014838051'],
  'colors': (('Arctic White', '#f0f0ec'),
             ('White', '#e8e8e4'),
             ('Ivory', '#e5dfc9'),
             ('Light Stone', '#c5bda0'),
             ('Sahara Tan', '#b39f7c'),
             ('Pearl Gray', '#a9aaa8'),
             ('Cocoa Brown', '#5c4637'),
             ('Burnished Slate', '#4f5559'),
             ('Light Brown', '#8a6a4c'),
             ('Clay', '#a08a70'),
             ('Charcoal Gray', '#535654'),
             ('Black', '#292d2d'),
             ('Patriot Red', '#9a2f2f'),
             ('Barn Red', '#7a3028'),
             ('Burgundy', '#5e2a30'),
             ('Copper Metallic', '#a8693f'),
             ('Gallery Blue', '#4a6b86'),
             ('Royal Blue', '#2f4f86'),
             ('Evergreen', '#2f5a46'),
             ('Marine Green', '#2f6a58'))},
 {'id': 'cedar_bb',
  'label': 'Cedar board-and-batten (Western Red Cedar 1x12 + batten)',
  'family': 'board_batten',
  'renderer': 'cedar_bb',
  'mode': 'piece_board',
  'brand': 'Western Red Cedar',
  'product': '1 x 12 x 8 ft cedar boards (11.25 in actual), 1x3 battens; finish with Sherwin-Williams '
             'SuperDeck semi-transparent',
  'coverage': {'unit': 'board', 'board_w_in': 11.25, 'gap_in': 0.5, 'board_len_ft': 8.0, 'batten_w_in': 2.5},
  'cov_note': 'board 11.25 in + 1/2 in gap = 11.75 in per board; 1x3 batten (2.5 in actual) over gaps',
  'cap': {'name': 'Cedar cap / chair rail',
          'product': '1x4 or 5/4 cedar cap rail 8 ft + Z-flashing',
          'unit': 'piece',
          'lf_per_unit': 8.0},
  'color_sources': ['https://woodstainguide.com/colors/sherwin-williams-stain-colors'],
  'product_urls': ['https://www.homedepot.com/p/1-in-x-12-in-x-8-ft-Natural-Western-Red-Cedar-Board-Appearance-Grade-S1S2E-CES0112-08/338308520',
                   'https://woodstainguide.com/colors/sherwin-williams-stain-colors',
                   'https://www.calcbuilt.com/board-and-batten-calculator/'],
  'colors': (('Natural Cedar (unstained)', '#b9805a'),
             ('Cedar SW 3561', '#a8683f'),
             ('Banyan Brown SW 3522', '#6f4a33'),
             ('Redwood SW 3501', '#8a4b34'),
             ('Riverwood SW 3507', '#8c7a68'),
             ('Weathered Gray SW 3568', '#8d8c88'))},
 {'id': 'stucco',
  'label': 'Stucco (Quikrete finish coat tinted with Stucco & Mortar Color)',
  'family': 'stucco',
  'renderer': 'stucco',
  'mode': 'area_sqft',
  'brand': 'Quikrete',
  'product': 'Finish Coat Stucco (white or gray) + Stucco & Mortar Color (20 colors, 10 oz per bag)',
  'coverage': {'unit': 'sqft'},
  'cov_note': 'takeoff in sqft + 10%; bag coverage per supplier/PE (not verified from the source pages)',
  'cap': {'name': 'Stucco casing bead / Z screed at the break',
          'product': '10 ft galvanized or vinyl casing bead / weep screed',
          'unit': 'piece',
          'lf_per_unit': 10.0},
  'color_sources': ['https://poolimages.azureedge.net/insite/Product/Documents/QK/C-/37/QKC-37-2024-bro.pdf'],
  'product_urls': ['https://poolimages.azureedge.net/insite/Product/Documents/QK/C-/37/QKC-37-2024-bro.pdf',
                   'https://images.thdstatic.com/catalog/pdfImages/ad/ad0bfdf4-075e-4d8d-beca-7cdc58f3e2ff.pdf',
                   'https://www.lowes.com/questions/quikrete-113980-concrete-cement-and-stucco-mixes/3043247/1b53ab9a-607c-5363-9d8f-7a941b0514f3'],
  'colors': (('Shell', '#e9e1d3'),
             ('Champagne', '#dccfae'),
             ('Cream', '#e4d9bd'),
             ('Ivory', '#e8e0cc'),
             ('Opal', '#d8d6cf'),
             ('Aspen', '#c9c4b4'),
             ('Sandstone', '#c0a98a'),
             ('Wheat', '#cdb98c'),
             ('Canyon', '#b07a5a'),
             ('Palomino', '#b89a74'),
             ('Desert', '#c4a57e'),
             ('Dune', '#bba98a'),
             ('Coral', '#c98a73'),
             ('Blush', '#d3a99a'),
             ('Sage', '#a3ac90'),
             ('Birch', '#cfc9bb'),
             ('Twilight', '#8d8f98'),
             ('Charcoal', '#5a5c5e'),
             ('Pewter', '#85888a'),
             ('Mocha', '#7a6250'))},
 {'id': 'split_face_block',
  'label': 'Split-face concrete block (8x8x16 CMU)',
  'family': 'block',
  'renderer': 'block',
  'mode': 'piece_block',
  'brand': "Best Block / Lowe's CMU",
  'product': '8 x 8 x 16 split-face block',
  'coverage': {'unit': 'block', 'block_w_in': 16, 'block_h_in': 8},
  'cov_note': '8 x 16 in face = 0.889 sqft; 1.125 blocks per sqft',
  'cap': {'name': 'Block cap / sill',
          'product': 'Cap block or cast-stone sill per supplier',
          'unit': 'piece',
          'lf_per_unit': 1.333},
  'color_sources': ['https://www.homedepot.com/p/8x8x16-Split-Face-Concrete-Block-803000100/320451434',
                    'https://www.lowes.com/pd/MW-SP1S1E-8x8x16/5020294493'],
  'product_urls': ['https://www.homedepot.com/p/8x8x16-Split-Face-Concrete-Block-803000100/320451434',
                   'https://www.lowes.com/pd/8x8x16-LW-Split-Face-Gray-Concrete-Block/5013686153',
                   'https://www.lowes.com/pd/MW-SP1S1E-8x8x16/5020294493'],
  'colors': (('Gray', '#9a9a96'), ('Tan', '#b8a384'))}]

for _m in MATERIALS:
    _m['short'] = _SHORT.get(_m['id'], _m['label'])
    _m['menu'] = f"{_m['short']} - {_m['brand']}" if _m.get('brand') else _m['short']

MATERIAL_BY_ID = {m['id']: m for m in MATERIALS}

# How far the band stands proud of the wall in 3D (inches, roughly the product
# thickness), by renderer. Stone and brick sit out furthest.
PROUD_IN = {
    'stone_ledge': 1.5, 'stone_stack': 1.25, 'brick': 0.9, 'block': 1.0,
    'board_batten': 0.75, 'cedar_bb': 0.75, 'lap': 0.6, 'shake': 0.75,
    'metal_rib': 0.5, 'stucco': 0.5,
}
# Masonry-type bands get a lighter sill cap in 3D; the rest cap in their own color.
MASONRY_RENDERERS = ('stone_ledge', 'stone_stack', 'brick', 'block')


def proud_in(mid):
    return PROUD_IN.get(material(mid)['renderer'], 0.75)


def material(mid):
    """The material dict for an id (falls back to the default)."""
    return MATERIAL_BY_ID.get(str(mid or ''), MATERIAL_BY_ID[DEFAULT_MATERIAL])


def material_choices():
    """[(menu text, id)] in list order for the dropdown."""
    return [(m['menu'], m['id']) for m in MATERIALS]


def color_choices(mid):
    """[(color name exactly as the source prints it, '#rrggbb')]."""
    return list(material(mid)['colors'])


def default_color(mid):
    return material(mid)['colors'][0][0]


def color_hex(mid, name):
    """Approximate render hex for a color name (case-insensitive); the first
    color of the material when the name is not in its list."""
    want = str(name or '').strip().lower()
    cols = material(mid)['colors']
    for n, hx in cols:
        if n.lower() == want:
            return hx
    return cols[0][1]


def color_name(mid, name):
    """The listed spelling of a color name, or the material's first color."""
    want = str(name or '').strip().lower()
    for n, _hx in material(mid)['colors']:
        if n.lower() == want:
            return n
    return default_color(mid)


def clamp_height_ft(value):
    try:
        h = float(value)
    except (TypeError, ValueError):
        h = DEFAULT_HEIGHT_FT
    return max(MIN_HEIGHT_FT, min(MAX_HEIGHT_FT, h))


def _ceil(x):
    return int(math.ceil(x - 1e-9))


def cap_label(mid):
    return material(mid)['cap']['name']


def wainscot_lines(mid, color, net_sqft, wall_lfs, cap_lf, height_in,
                   corners=0, waste=WASTE_PCT, trim_waste=10.0):
    """Takeoff lines for one wainscot band.

    ``net_sqft`` is the band area less the openings inside it, ``wall_lfs`` the
    length of each wall carrying the band (a metal panel run is counted per
    wall), ``cap_lf`` the run of cap trim (door gaps already out) and
    ``corners`` the outside corner count (stone and brick corner pieces).
    Returns dicts with desc, qty, unit, note and an optional display.
    """
    m = material(mid)
    color = color_name(mid, color)
    cov = m['coverage']
    mode = m['mode']
    short = m['short']
    h_ft = float(height_in) / 12.0
    f = 1.0 + float(waste) / 100.0
    net = max(0.0, float(net_sqft))
    band_lf = float(sum(wall_lfs))
    out = []

    def add(desc, qty, unit, note, display=None):
        row = dict(desc=desc, qty=int(qty), unit=unit, note=note)
        if display:
            row['display'] = display
        out.append(row)

    base = (f'{net:.0f} sqft of wainscot ({band_lf:.0f} lf x '
            f'{height_in / 12.0:g} ft, openings out), +{waste:.0f}% waste')
    if mode == 'area_box':
        per = float(cov['sqft_per_unit'])
        add(f'{short} wainscot, {color} ({per:g} sqft box)',
            _ceil(net * f / per), 'box',
            f'{base}, {per:g} sqft per box, rounded up. Color per supplier.')
        cpb = cov.get('corner_lf_per_box')
        if corners and cpb:
            lf = corners * h_ft
            add(f'{short} corners, {color} ({float(cpb):g} lf box)',
                _ceil(lf * f / float(cpb)), 'box',
                f'{corners} outside corner(s) x {h_ft:g} ft = {lf:.0f} lf, '
                f'+{waste:.0f}% waste, {float(cpb):g} lf per box.')
    elif mode == 'piece_panel':
        per = float(cov['sqft_per_unit'])
        add(f'{short} wainscot panel, {color} ({per:g} sqft)',
            _ceil(net * f / per), 'pcs',
            f'{base}, {per:g} sqft per panel, rounded up.')
        oc = cov.get('batten_oc_in')
        if oc:
            n_bat = _ceil(band_lf * 12.0 / float(oc))
            per_stock = max(1, int(8.0 // max(h_ft, 0.1)))
            add(f'{short} batten strip, {color} (8 ft)',
                _ceil(_ceil(n_bat / per_stock) * f), 'pcs',
                f'{n_bat} battens at {float(oc):g}" o.c. x {h_ft:g} ft, '
                f'{per_stock} per 8 ft stick, +{waste:.0f}% waste. '
                'Stock length per supplier.')
    elif mode == 'piece_lap':
        e = float(cov['exposure_in'])
        length = float(cov['piece_len_ft'])
        per = e / 12.0 * length
        add(f'{short} wainscot, {color} ({length:g} ft, {e:g}" exposure)',
            _ceil(net * f / per), 'pcs',
            f'{base}, {per:.2f} sqft per piece ({length:g} ft at {e:g}" '
            f'exposure), rounded up.')
    elif mode == 'carton_square':
        per = float(cov['sqft_per_unit'])
        add(f'{short} wainscot, {color} ({per:g} sqft carton)',
            _ceil(net * f / per), 'box',
            f'{base}, {per:g} sqft per carton, rounded up.')
    elif mode == 'piece_metal':
        cover = float(cov.get('cover_ft', 3.0))
        panels = sum(max(1, _ceil(lf / cover)) for lf in wall_lfs)
        h_cut = int(math.ceil(height_in - 1e-9))
        add(f'{short} wainscot, {color} ({h_cut}" cut)',
            _ceil(panels * f), 'pcs',
            f'{band_lf:.0f} lf of wainscot at {cover:g} ft cover, cut to '
            f'{h_cut}", +{waste:.0f}% waste, rounded up. Profile per supplier.',
            display='{q}@' + f'{h_cut}" {color} wainscot panel')
    elif mode == 'piece_board':
        pitch = float(cov['board_w_in']) + float(cov['gap_in'])
        cols = _ceil(band_lf * 12.0 / pitch)
        blen = float(cov['board_len_ft'])
        per_stock = max(1, int(blen // max(h_ft, 0.1)))
        sticks = _ceil(cols / per_stock)
        add(f'{short} boards, {color} (1x12 x {blen:g} ft)',
            _ceil(sticks * f), 'pcs',
            f'{cols} boards at {pitch:g}" with the gap, {per_stock} per '
            f'{blen:g} ft board cut to {h_ft:g} ft, +{waste:.0f}% waste.')
        add(f'{short} battens, {color} (1x3 x {blen:g} ft)',
            _ceil(sticks * f), 'pcs',
            f'One batten over each gap, {per_stock} per stick, '
            f'+{waste:.0f}% waste.')
    elif mode == 'piece_block':
        per = float(cov['block_w_in']) * float(cov['block_h_in']) / 144.0
        add(f'{short} wainscot, {color} (8x8x16)',
            _ceil(net * f / per), 'pcs',
            f'{base}, {per:.3f} sqft per block, rounded up.')
    else:                                        # area_sqft (stucco)
        add(f'{short} wainscot, {color} (sqft)', _ceil(net * f), 'sqft',
            f'{base}, rounded up. Bag coverage per supplier.')
    cap = m['cap']
    if cap_lf > 0:
        per = float(cap['lf_per_unit'])
        tw = float(trim_waste)
        unit = 'box' if cap.get('unit') == 'box' else 'pcs'
        add(f"Wainscot cap trim, {cap['name']}",
            _ceil(cap_lf * (1 + tw / 100.0) / per), unit,
            f"{cap_lf:.0f} lf at the top of the wainscot, +{tw:.0f}% waste, "
            f"{per:g} lf per {cap.get('unit', 'piece')}. {cap['product']}.")
        z = cap.get('z_flash_lf_per_piece')
        if z:
            add(f'Wainscot Z-flashing ({float(z):g} ft)',
                _ceil(cap_lf * (1 + tw / 100.0) / float(z)), 'pcs',
                f'{cap_lf:.0f} lf over the cap trim, +{tw:.0f}% waste.')
    return out
