# -*- coding: utf-8 -*-
"""
DennCad material list in the owner's own format (template 2026-11-27 9:46 PM CT,
MATERIAL-LIST-FORMAT-owner-20261127.md).

- A synthetic pole-barn report renders line for line in the template layout:
  lumber 'qty-size-length [use]', trusses, concrete bags, Metal Walls/Roof
  'qty@inches"', trim 'qty@10'6"' with a profile, corners, soffit, closures,
  screws, butyl, sealant, carriage bolts, hurricane ties, nails, doors, windows.
- Wren's house renders in house build order.
- Every line's category, description, qty, unit and notes is unchanged from
  the anchor-bolt commit (sha256 per scenario below).

Run:  python test_material_list_format.py
"""
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from estimator import (EstimatorSettings, HOUSE_SECTIONS, LIST_FIELDS,  # noqa: E402
                       MaterialEstimator, MaterialReport, render_material_list)
import test_takeoff_accuracy as T  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))

POLE_BARN_EXPECTED = """\
Posts
22-6x6x22 treated
6-2x6x8 treated uplift blocks

Skirt
5-2x8x16 treated

Girts
29-2x6x16
3-2x6x8 treated

Bands (trusses sit on these. Full run interior and exterior.)
9-2x12x16

Purlins
22-2x6x18

Bracing
14-2x6x8

Trusses
5-30' 4/12
2-end wall trusses

Concrete
6-80lb bags per 24" hole x12
152-80lb bags total

Metal

Walls
25@192"
6@48"

Roof
32@203"

Drip edge
11@10'6"  3" face 2" lip

Ridge cap
6@10'6"

Fascia
11@10'6"

Rake
9@10'6"

Corners
9-4" corner 10'6"

Base trim
15@10'6"

Jmold
11@10'6"

OH door trim
10@10'6"

Soffit
9@12ft vented
18@12ft channel

Closures
93

Screws
1251-roof
769-lap

Butyl
13-45ft rolls

Sealant
28 tubes

Carriage bolts
53-1/2"x10" with nut and washer

Hurricane ties
14-truss to band
132-purlin to truss

Nails
35lb 16d HDG

Doors
2-14x14 overhead
1-3-0x6-8 prehung steel
5-2x6x14 treated nailers
3-2x6x8 opener blocking

Windows
6-3x3
"""

C = 'Pole Barn – Columns'
G = 'Pole Barn – Girts & Framing'
R = 'Pole Barn – Roof Structure'
K = 'Pole Barn – Cladding'
B = 'Pole Barn – Foundation & Floor'
H = 'Pole Barn – Hardware'
O = 'Pole Barn – Doors & Windows'


def synthetic_pole_barn():
    r = MaterialReport(list_style='pole_barn')
    for a in [
        (C,"6x6 column × 22' PT",22,'pcs'),(C,"2x6 × 8' PT uplift blocks",6,'pcs'),
        (B,"2x8 PT skirt board × 16'",5,'pcs'),(G,"2x6 girt × 16'",29,'pcs'),(G,"2x6 PT girt × 8'",3,'pcs'),
        (G,"2x12 band × 16'",9,'pcs'),(R,"2x6 purlin × 18'",22,'pcs'),(G,"2x6 brace × 8'",14,'pcs'),
        (R,"Prefab roof truss (span 30' / 4/12 pitch)",5,'each'),(R,"Gable-end truss",2,'each'),
        (B,'80lb bags per 24" hole x12',6,'bags'),(B,'80lb bags total',152,'bags'),
        (K,'Metal wall panel × 192"',25,'pcs'),(K,'Metal wall panel × 48"',6,'pcs'),(K,'Metal roof panel × 203"',32,'pcs'),
        (K,'Drip edge 10\'6" (3" face 2" lip)',11,'pcs'),(K,'Ridge cap 10\'6"',6,'pcs'),(K,'Fascia 10\'6"',11,'pcs'),
        (K,'Rake trim 10\'6"',9,'pcs'),(K,'Corner trim 4" 10\'6"',9,'pcs'),(K,'Base trim 10\'6"',15,'pcs'),
        (K,'J-mold 10\'6"',11,'pcs'),(K,'Overhead door trim 10\'6"',10,'pcs'),
        (K,'Soffit panel vented (12 ft)',9,'pcs'),(K,'Soffit channel (12 ft)',18,'pcs'),
        (K,'Foam closure strip',93,'each'),(K,'Metal roof screws',1251,'each'),(K,'Lap screws',769,'each'),
        (K,'Butyl tape (45 ft roll)',13,'rolls'),(K,'Tube sealant',28,'tube'),
        (H,'Carriage bolt 1/2"×10" with nut and washer',53,'each'),(H,'Hurricane tie truss-to-band',14,'each'),
        (H,'Hurricane tie purlin to truss',132,'each'),(H,'16d HDG nails (5 lb box)',7,'boxes'),
        (O,'Overhead door 14x14',2,'each'),(O,'36"×80" prehung steel door',1,'each'),
        (O,'2x6 × 14\' PT door nailers',5,'pcs'),(O,'36"×36" window unit',6,'each')
    ]:
        r.add(*a)
    # A list field can be set directly; here the section.
    r.add(O, "2x6 × 8' opener blocking", 3, 'pcs', section='Doors')
    return r


def test_pole_barn_renders_in_the_owner_template_layout():
    got = synthetic_pole_barn().render_list().split('\n')
    want = POLE_BARN_EXPECTED.split('\n')
    for i, (g, w) in enumerate(zip(got, want), 1):
        assert g == w, f'line {i}: got {g!r}, want {w!r}'
    assert len(got) == len(want), (len(got), len(want))


def test_template_lines_appear_verbatim():
    # One line of each style, copied from the owner's template.
    text = render_material_list(synthetic_pole_barn())
    lines = text.split('\n')
    for want in ('Posts', '22-6x6x22 treated', '6-2x6x8 treated uplift blocks',
                 'Bands (trusses sit on these. Full run interior and exterior.)',
                 "5-30' 4/12", '2-end wall trusses',
                 '6-80lb bags per 24" hole x12', '152-80lb bags total',
                 'Metal', 'Walls', '25@192"', 'Roof', '32@203"',
                 '11@10\'6"  3" face 2" lip', '9-4" corner 10\'6"',
                 '9@12ft vented', '93', '1251-roof', '13-45ft rolls', '28 tubes',
                 '53-1/2"x10" with nut and washer', '14-truss to band',
                 '35lb 16d HDG', '2-14x14 overhead', '1-3-0x6-8 prehung steel',
                 '5-2x6x14 treated nailers', '6-3x3'):
        assert want in lines, want
    # Header, its lines, one blank line between sections.
    i = lines.index('Trusses')
    assert lines[i - 1] == '' and lines[i + 1] == "5-30' 4/12"
    assert lines[i + 2] == '2-end wall trusses' and lines[i + 3] == ''
    j = lines.index('Metal')
    assert lines[j + 1:j + 3] == ['', 'Walls']


def test_lines_carry_the_structured_fields():
    r = synthetic_pole_barn()
    for ln in r.lines:
        for f in LIST_FIELDS:
            assert hasattr(ln, f), f
        assert ln.section and ln.key and ln.display
    post = r.lines[0]
    assert (post.section, post.size, post.length_ft, post.use_note,
            post.display) == ('Posts', '6x6', 22.0, 'treated', '22-6x6x22 treated')
    panel = next(ln for ln in r.lines if ln.display == '25@192"')
    assert (panel.section, panel.subsection, panel.length_in) == ('Metal', 'Walls', 192.0)
    drip = next(ln for ln in r.lines if ln.section == 'Drip edge')
    assert drip.profile == '3" face 2" lip' and drip.length_ft == 10.5


def test_same_key_lines_sum_on_the_list():
    r = MaterialReport(list_style='pole_barn')
    r.add(C, "6x6 column × 22' PT", 10, 'pcs')
    r.add(C, "6x6 column × 22' PT", 12, 'pcs')
    assert len(r.lines) == 2
    sec, note, lines = r.list_sections()[0]
    assert (sec, [ln.display for ln in lines]) == ('Posts', ['22-6x6x22 treated'])


def wren_report():
    with open(T.ACAD, encoding='utf-8') as fh:
        items = json.load(fh)['items']
    return MaterialEstimator().run(items, T._settings(T._sections(False)))


def test_wren_house_renders_in_house_build_order():
    rep = wren_report()
    assert rep.list_style == 'house'
    names = [s for s, _, _ in rep.list_sections()]
    # Round 3 item 3: gutters/soffit get their own section after the siding,
    # and the deck has its own section after the fasteners.
    assert names[:13] == ['Footings', 'Foundation', 'Sill', 'Floor', 'Walls', 'Roof',
                          'Sheathing', 'Roofing', 'Siding/trim', 'Gutters & soffit',
                          'Doors/windows', 'Fasteners', 'Deck'], names
    idx = [HOUSE_SECTIONS.index(s) for s in names]
    assert idx == sorted(idx), names
    text = rep.render_list()
    assert text.startswith('Footings\n')
    # Owner-style wording (round 3 item 3): no estimator note in parentheses.
    # Owner (r5): his count-size style under a material label line.
    assert '\nSill\nAnchor bolts\n43-1/2"x10" with nut and washer\n' in text
    assert "\n19-28' 6/12 hip\n" in text and "\n11-24' 6/12 hip\n" in text


def test_pole_barn_run_uses_pole_barn_order():
    rep = MaterialEstimator().run(
        [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}],
        EstimatorSettings(building_type='pole_barn'))
    names = [s for s, _, _ in rep.list_sections()]
    # r7: bands (both faces of the posts) sit between girts and purlins,
    # as in the owner's template.
    assert names[:5] == ['Posts', 'Skirt', 'Girts', 'Bands', 'Purlins'], names
    # qb-r8 (GC N3): ceil(30 / 4) + 1 = 9 trusses, no bay over 4 ft (was 8).
    assert "9-20' 4/12" in rep.render_list().split('\n')


# sha256 of category|description|repr(qty)|unit|notes per line. Pinned at the
# anchor-bolt commit (before the list format), then re-pinned in round 3
# (denncad-qb-r3) for the seven house scenarios only: walls from the rooms,
# rafters from the drawn roof, hip girder / hip jack lines. Re-pinned again
# for round 3 items 3-4 (list cleanup, deck section, allowances): concrete is
# ready-mix OR bags (no 'Total concrete volume' / self-mix lines, so deck and
# garage/shed change too) and one vapor-barrier line. Pole barn, pergola,
# carport, gazebo and porch still match the anchor-bolt commit exactly.
# Round 4 (denncad-qb-r4): house girder named 'girder' (not 'cantilever
# beam'), snap-tie wording, wall sheathing includes the rim band; deck,
# pole barn, pergola, carport, gazebo and porch unchanged.
# Round 5 (denncad-qb-r5): snap ties on a 12" x 24" layout, supply
# registers by room size, deck boards from the deck room, one concrete
# threshold (deck/garage/shed post footings 2.04 cu yd now ready-mix).
# Pole barn, pergola, carport, gazebo, porch and kyle2 footer_block / slab
# unchanged.
# Round 6 (denncad-qb-r6): house deck framed from the deck room (11x16),
# not the joist fill; one stock piece for a short deck run. Wren only.
# Round 7 (denncad-qb-r7, GC audit 2026-11-28): wall junctions (corner 3
# studs, free end 1, splice keeps its stud, wall-Ts keep the layout,
# crossings, allowance pieces end in Ts), corner bead on outside drywall
# corners only, siding corner posts per building corner (+ inside post),
# 10% waste on J-channel, starter, housewrap, drip edge, starter shingles
# and ridge cap; pole barn posts round up, bands, knee braces, post holes,
# gable cut sheets + 4 extra. Pergola, carport and gazebo unchanged.
# Round 8 Wren D (owner's pick 11/28 3:32 AM CT): pole barn gable-end wall
# sheets ordered full length (eave panel + rise), eave walls per wall run,
# 2 spare full-height sheets (was 4 extra). Pole barn only.
# qb-r9 (CQ 11/28 3:47 AM): crawl cantilever posts each on a 12" x 3.5 ft footing
# (tube form + concrete); kyle2 crawl posts are the cantilever posts only (48,
# was the 136 grid). Wren and kyle2 crawl only.
PINNED_DIGESTS = {
    'wren_acad': '0a583b7c8612de85348e1ec29425b950134a4db16280f7b36aee961702df04b8',  # B3 10:29 R507.5(1) columns (was d5a71cf76fc6d984...); B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was 657f90bc835e4165...); 302 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was 2c9b883861ae0600..., 288 lines, qb-roof: truss bracing 10/12/16 ft + 10% waste (was 2e16a641e86b6be62c4afad7697bce10a4ec5ea5a906c20ca7d958e63a17d47d, 287 lines, qb-gc3: owner default A (3-ply 2x10 girder, posts 8 ft, code warning), fix 6 (10% waste on footing concrete and mudsill) (was 0c277e21f64cfe20..., 286 lines: port1h c3: stud-length ties, jack head note, waste helper, plate seat (was: 287 lines, port1h c2: cripples and jacks nested boards (was: 286 lines, port1h c))))  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was a87d6f03ad50a1dc...)  # B3 GC 12:00 least-LF runs (fill_run_best), pole barn attached/heated (was c6fef797257b1311...)
    'wren_fixture': 'a3a0fcab0f2c5c11c48092ed0b22301135da8062d566ec47caf1744b91437ece',  # B3 10:29 R507.5(1) columns (was f51bacbe33d6f5cf...); B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was 612e5e09119b567c...); 241 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was e1005deb142a7871..., 230 lines, qb-roof: truss bracing 10/12/16 ft + 10% waste (was af83197781549bf169dd9bac2a6e2a2cd7b628cc2920b2393abde78658f70f37, 229 lines, qb-gc3: owner default A (3-ply 2x10 girder, posts 8 ft, code warning), fix 6 (10% waste on footing concrete and mudsill) (was 19a56c8d8d79f64f..., 228 lines: port1h c3: stud-length ties, jack head note, waste helper, plate seat (was: 229 lines, port1h c2: cripples and jacks nested boards (was: 228 lines, port1h c))))  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was 6c255e2385bf09c8...)  # B3 GC 12:00 least-LF runs (fill_run_best), pole barn attached/heated (was ebc0bc03f8f5c787...)
    'wren_entered': 'bae73fb70e0e1cddc20e338f36f647715fedc1f378ec0b85e3f43f7be916926a',  # B3 10:29 R507.5(1) columns (was 937f609c9afd10b4...); B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was 6540e5cfde87db5b...); 243 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was caa132467c822597..., 232 lines, qb-roof: truss bracing 10/12/16 ft + 10% waste (was 808f954e27b230afa4a059a06a9eba835884c89508c6a51652fa2cae7729cd43, 231 lines, qb-gc3: owner default A (3-ply 2x10 girder, posts 8 ft, code warning), fix 6 (10% waste on footing concrete and mudsill) (was d87f2efbda9b2606..., 230 lines: port1h c3: stud-length ties, jack head note, waste helper, plate seat (was: 231 lines, port1h c2: cripples and jacks nested boards (was: 230 lines, port1h c))))  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was e56b7e078b9e580b...)  # B3 GC 12:00 least-LF runs (fill_run_best), pole barn attached/heated (was 71b77c04d5b11147...)
    'wren_entered_story': 'bae73fb70e0e1cddc20e338f36f647715fedc1f378ec0b85e3f43f7be916926a',  # B3 10:29 R507.5(1) columns (was 937f609c9afd10b4...); B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was 6540e5cfde87db5b...); 243 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was caa132467c822597..., 232 lines, qb-roof: truss bracing 10/12/16 ft + 10% waste (was 808f954e27b230afa4a059a06a9eba835884c89508c6a51652fa2cae7729cd43, 231 lines, qb-gc3: owner default A (3-ply 2x10 girder, posts 8 ft, code warning), fix 6 (10% waste on footing concrete and mudsill) (was d87f2efbda9b2606..., 230 lines: port1h c3: stud-length ties, jack head note, waste helper, plate seat (was: 231 lines, port1h c2: cripples and jacks nested boards (was: 230 lines, port1h c))))  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was e56b7e078b9e580b...)  # B3 GC 12:00 least-LF runs (fill_run_best), pole barn attached/heated (was 71b77c04d5b11147...)
    'kyle2_concrete_wall': 'c620782829198bac72bdf7c3021d1b259e4446d0ca6fd38f8dbd8b20d1ab0302',  # B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was e6a1a47d0b6d6d1b...); 107 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was d8df69f408d63f52..., 108 lines, qb-gc3: owner defaults A/B (3-ply 2x10, one center girder up to 40 ft), fix 6 (10% waste on footing concrete, CMU and mudsill) (was 2892c65e53f3ea3c..., 106 lines: port1h c4: last-pass stud-length preference, whole-unit nesting, header-fit warning (was: 105 lines, port1h c3: stud-length ties, jack head note, waste helper, plate seat (was: 106)))  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was 95eb47823067156d...)  # B3 GC 12:00 least-LF runs (fill_run_best), pole barn attached/heated (was c48c42c035c80f82...)
    'kyle2_footer_block': 'b8352c216e6fd7cd39eac0be17cd088ed1640d1cbca717f13d3117463b136344',  # B3 16:06 footing bar laps (was 67d3a2d3...)  # B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was 372d2132b266a864...); 107 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was b09aeef08e17b3a2..., 105 lines, qb-gc3: owner defaults A/B (3-ply 2x10, one center girder up to 40 ft), fix 6 (10% waste on footing concrete, CMU and mudsill) (was cdbd4a2fb7646e34..., 103 lines: port1h c4: last-pass stud-length preference, whole-unit nesting, header-fit warning (was: 102 lines, port1h c3: stud-length ties, jack head note, waste helper, plate seat (was: 103)))  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was 0eb4108e845efc1b...)  # B3 GC 12:00 least-LF runs (fill_run_best), pole barn attached/heated (was 0fbb3a539835c41e...)  # B3 GC 14:53 24 in frost floor (was f8123ef2858dc931...)
    'kyle2_slab': '39b9460856ce52a906e22ea322c7bd18b18500cde9d2425bf39f66f8e2597248',  # B3 16:06 corners/forms/laps (was e8e10bb9...)  # B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was 0c5f418da067f49c...); 75 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was 63c1051f1933cf4d..., 77 lines, qb-gc3: owner defaults A/B (3-ply 2x10, one center girder up to 40 ft), fix 6 (10% waste on footing concrete, CMU and mudsill) (was 77be5b6bbe5da014..., 75 lines: port1h c4: last-pass stud-length preference, whole-unit nesting, header-fit warning (was: 74 lines, port1h c3: stud-length ties, jack head note, waste helper, plate seat (was: 75 l)))  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was 35a997b31bdeaf9a...)  # B3 GC 12:00 least-LF runs (fill_run_best), pole barn attached/heated (was 0db54e5ead5ce578...)
    'pole_barn': '162f94e5bb3fee05f516fccaab3c7b4711d4670488d8c8e1321b015f2f69e09e',  # 28 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was 57ca6e31f1550a18..., 26 lines, qb-gc3: owner default D (wall sheet = wall height) and fix 10 (purlin note) (was 637916552423caa8..., 26 lines: qb-r10 girts: eave walls get one girt row less (the truss-carrier band is the top row); 30x40x16 at 36in 119 -> 108))
    'deck': '5c3dcbda34dc1d56dd22584ffd01893c7acdc02471fcaed2301022fff5ad924b',  # B3 10:29 R507.5(1) columns (was bec0e8dd23936d32...); B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was aef91418b568a5f0...); 52 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was 63351e387d2b009e..., 52 lines, qb-gc3 fix 9: freestanding deck, no ledger lags, end beam line, posts under beams only (was 2f935bca44750809..., 53 lines: port1h c3: stud-length ties, jack head note, waste helper, plate seat (was: 53 lines, port1h c2: cripples and jacks nested boards (was: 53 lines, port1h c1:)))  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was 94de730e942c95d3...)  # B3 GC 12:00 least-LF runs (fill_run_best), pole barn attached/heated (was 69e05618db41ead9...)
    'pergola': 'd52b62e10b9026911a6276646a39c8a51f8ec1d2d4b4102e1a65aa5d2cca030f',  # B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was bdb7e37ac8d23b08...); 12 lines, commit A
    'carport': 'a838ae63015b5c10aa5895bce5e485e18d18f76076d5e76d2bcf92d1d1718ab3',  # B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was 373defb41b1a879b...); 17 lines, r8 item 5 trim waste, trusses ceil+1  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was b5c5f18f484d752f...)
    'gazebo': 'ce93b431f91fbc1ae5495241ab38a7cc7da02349b474d46e794bc030495cdd91',  # 21 lines, cq-r20 gazebo hurricane-tie note  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was e096f578f3f16251...)  # B3 GC 12:00 least-LF runs (fill_run_best), pole barn attached/heated (was f27bad1ca816c010...)
    'porch': '371d3f3c1c21cd708a75bb863dd06d836ec2934447ba5d4f4d15bf83f69e64d9',  # B3 10:29 R507.5(1) columns (was d2ad2181e0c5d115...); B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was 5685bf230881abc6...); 28 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was fc7f77552fb24c71..., 28 lines, qb-r15)  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was 3817102a8e2c6b26...)
    'garage': 'b16534856ae3d28db444270b0308bc982cc36c517f55581685a661659fb7f2f1',  # B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was 0185e41ee3311c90...); 63 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was 55433f21016988b1..., 64 lines, port1h c3: stud-length ties, jack head note, waste helper, plate seat (was: 64 lines, port1h c2: cripples and jacks nested boards (was: 64 lines, port1h c1:))  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was b5aeff88c453df88...)  # B3 GC 12:00 least-LF runs (fill_run_best), pole barn attached/heated (was 44733e40f5b7df24...)
    'shed': 'b16534856ae3d28db444270b0308bc982cc36c517f55581685a661659fb7f2f1',  # B3 9:26 (2024-only cites, roof stations ceil(L/s)+1, ice barrier default off) (was 0185e41ee3311c90...); 63 lines, B3 2024 IRC code accuracy (cq-fix-b3) (was 55433f21016988b1..., 64 lines, port1h c3: stud-length ties, jack head note, waste helper, plate seat (was: 64 lines, port1h c2: cripples and jacks nested boards (was: 64 lines, port1h c1:))  # B3 GC 11:15 14 ft stock, 2-ply first, all 360 R507.5(1) cells (was b5aeff88c453df88...)  # B3 GC 12:00 least-LF runs (fill_run_best), pole barn attached/heated (was 44733e40f5b7df24...)
}


def _scenarios():
    yield 'wren_acad', wren_report()
    yield 'wren_fixture', T.drawing_report()
    yield 'wren_entered', T.entered_report(False)
    yield 'wren_entered_story', T.entered_report(True)
    with open(os.path.join(HERE, 'kyle2.acad'), encoding='utf-8') as fh:
        k = json.load(fh)['items']
    for fd in ('concrete_wall', 'footer_block', 'slab'):
        yield 'kyle2_' + fd, MaterialEstimator().run(
            [dict(i) for i in k], EstimatorSettings(foundation_type=fd))
    barn = [{'type': 'room', 'x': 0, 'y': 0, 'w': 360, 'h': 480, 'label': 'Barn'}]
    for bt in ('pole_barn', 'deck', 'pergola', 'carport', 'gazebo', 'porch',
               'garage', 'shed'):
        yield bt, MaterialEstimator().run([dict(i) for i in barn],
                                          EstimatorSettings(building_type=bt))


def test_descriptions_unchanged_from_the_pinned_lines():
    bad = []
    for name, rep in _scenarios():
        blob = '\n'.join(f'{ln.category}|{ln.description}|{ln.qty!r}|{ln.unit}|{ln.notes}'
                         for ln in rep.lines)
        got = hashlib.sha256(blob.encode('utf-8')).hexdigest()
        if got != PINNED_DIGESTS[name]:
            bad.append(name)
    assert not bad, f'report lines changed: {bad}'


if __name__ == '__main__':
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith('test_') and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f'  PASS  {name}')
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f'  FAIL  {name}\n        {exc}')
    print(f'\n  {len(tests) - failed}/{len(tests)} passed')
    sys.exit(1 if failed else 0)
