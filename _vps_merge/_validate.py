"""Compare LOCAL vs VPS estimator output on identical inputs (regression check)."""
import importlib.util, sys
from dataclasses import fields as dcf

sys.path.insert(0, r'F:\Free_apps\ArchCAD')      # local estimator + fixtures
import estimator as L                             # local

spec = importlib.util.spec_from_file_location(
    'vps_est', r'F:\Free_apps\ArchCAD\_vps_merge\vps_estimator.py')
V = importlib.util.module_from_spec(spec)
sys.modules['vps_est'] = V          # register before exec (dataclasses needs it)
spec.loader.exec_module(V)


def build(mod, common):
    names = {f.name for f in dcf(mod.EstimatorSettings)}
    return mod.EstimatorSettings(**{k: v for k, v in common.items() if k in names})


def run(mod, items, common):
    rep = mod.MaterialEstimator().run(items, build(mod, common))
    if isinstance(rep, tuple):
        rep = rep[0]
    out = {}
    for ln in rep.lines:
        out[(ln.category, ln.description)] = ln.qty
    return out


def diff(name, items, common):
    Lo, Vo = run(L, items, common), run(V, items, common)
    allk = set(Lo) | set(Vo)
    d = [(k, Vo.get(k), Lo.get(k)) for k in sorted(allk) if Lo.get(k) != Vo.get(k)]
    print(f'\n=== {name}: local={len(Lo)} lines, vps={len(Vo)} lines, DIFFS={len(d)} ===')
    for (cat, desc), vv, lv in d[:60]:
        tag = 'ONLY-VPS' if lv is None else ('ONLY-LOCAL' if vv is None else 'CHANGED')
        print(f'  [{tag}] ({cat}) {desc}: VPS={vv} LOCAL={lv}')


IN = 12
# ---- Deck 12x16 on posts ----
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
diff('DECK 12x16 posts', deck_items, deck_common)

# ---- Building 24x30 single story ----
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
diff('BUILDING 24x30 slab', bldg_items, bldg_common)
