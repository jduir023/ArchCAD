"""Validate merged engine: (1) byte-parity with VPS on existing types,
(2) new types/trusses produce output."""
import importlib.util, sys
from dataclasses import fields as dcf

BASE = r'F:\Free_apps\ArchCAD\_vps_merge'
sys.path.insert(0, BASE)          # resolve `from code_tables import ...`


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


V = load('vps_e', BASE + r'\vps_estimator.py')
M = load('merged_e', BASE + r'\merged_estimator.py')


def build(mod, common):
    names = {f.name for f in dcf(mod.EstimatorSettings)}
    return mod.EstimatorSettings(**{k: v for k, v in common.items() if k in names})


def run(mod, items, common):
    rep = mod.MaterialEstimator().run(items, build(mod, common))
    if isinstance(rep, tuple):
        rep = rep[0]
    return {(l.category, l.description): l.qty for l in rep.lines}


def parity(name, items, common):
    Vo, Mo = run(V, items, common), run(M, items, common)
    allk = set(Vo) | set(Mo)
    d = [(k, Vo.get(k), Mo.get(k)) for k in sorted(allk) if Vo.get(k) != Mo.get(k)]
    print(f'PARITY {name}: vps={len(Vo)} merged={len(Mo)} DIFFS={len(d)} '
          + ('<< OK (identical)' if not d else '<< REGRESSION!'))
    for (c, de), vv, mv in d[:20]:
        print(f'   ({c}) {de}: vps={vv} merged={mv}')


def newfeat(name, items, common, tags):
    Mo = run(M, items, common)
    ok = bool(Mo)
    print(f'NEW {name}: {len(Mo)} lines ' + ('<< OK' if ok else '<< EMPTY!'))
    shown = 0
    for (c, de), q in Mo.items():
        if any(t in c.lower() or t in de.lower() for t in tags) and shown < 5:
            print(f'   ({c}) {de} = {q}')
            shown += 1


IN = 12
deck_items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 12 * IN, 'h': 16 * IN}]
deck_common = dict(
    building_type='deck', foundation_type='posts',
    building_sections=[{'label': 'Main', 'width_ft': 12, 'length_ft': 16}],
    include_substructure=True, include_decking=True, include_walls=False,
    include_concrete=True, include_hardware=True, include_roof=False,
    include_doors_windows=False, include_siding=False, include_flooring=False,
    include_drywall=False, include_insulation=False, waste_pct=10.0,
    post_spacing_x_ft=8.0, post_spacing_y_ft=8.0, joist_size='2x10',
    decking_type='deck_board', deck_board_width=5.5, stock_lengths_ft=[8, 10, 12, 16])

bldg_items = [{'type': 'room', 'x': 0, 'y': 0, 'w': 24 * IN, 'h': 30 * IN}]
bldg_common = dict(
    building_type='building', foundation_type='slab',
    building_sections=[{'label': 'Main', 'width_ft': 24, 'length_ft': 30}],
    include_substructure=False, include_decking=False, include_walls=True,
    include_concrete=True, include_hardware=True, include_roof=True,
    include_roofing=True, include_siding=True, include_doors_windows=True,
    include_drywall=True, include_insulation=True, include_flooring=True,
    stud_size='2x4', stud_spacing=16, ceiling_ht_ft=8.0, roof_pitch=4,
    door_count=2, window_count=6, siding_type='vinyl', roofing_type='shingles',
    stock_lengths_ft=[8, 10, 12, 16], waste_pct=10.0)

# ── (1) parity ──
parity('DECK 12x16', deck_items, deck_common)
parity('BUILDING 24x30', bldg_items, bldg_common)

# ── (2) new features ──
bt = dict(bldg_common); bt['roof_framing'] = 'truss'; bt['truss_type'] = 'fink'
newfeat('BUILDING+TRUSS 24x30', bldg_items, bt, ['truss'])

sect = lambda w, l: [{'label': 'Main', 'width_ft': w, 'length_ft': l}]
for t in ('pergola', 'carport', 'gazebo', 'porch'):
    newfeat(t.upper(), [], dict(building_type=t, building_sections=sect(12, 14),
            include_roof=True, include_concrete=True, waste_pct=10.0,
            stock_lengths_ft=[8, 10, 12, 16]), [t])
