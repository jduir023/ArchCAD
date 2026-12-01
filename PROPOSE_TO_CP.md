# PROPOSE_TO_CP - hooks QB's vegetation / atmosphere plug-ins need from CP (qb-rend-veg)

QB never edits CP's files. Everything below is a proposal for CP to apply (or reject) on
cp-rend-look. QB's side is already in `denngl_passes/veg_*.py`, `atmos_*.py`, `veg_lib/`,
`props_lot.py`, `decal_lot.py` and `shaders/veg_*`, `atmos_*`, `props_*`, `decal_*`. It runs today
through CP's `plugins.py` (6d95764) with no CP change. Without these hooks the passes still draw;
only the items marked **needs hook** wait for CP.

## 1. Grass breakup (gap 6), **needs hook**: one line per field, zero GPU cost

`denngl_passes/veg_lib/breakup.py::apply(inst, spec)` takes CP's `scatter_grass` instance table
and returns a modified copy with the same shape, dtype and row order, so the chunk starts and
counts and the rank-sorted LOD prefix stay valid. Blades shrink to nothing on dirt patches and under
the eave drip line, dry patches turn straw, the lawn edge grows tall, and every clump varies a
little. It is deterministic from the footprint seed and runtime only.

```python
# grass.py, GrassField.__init__ and CardField.__init__, right after scatter_grass(...):
        inst, chunks = scatter_grass(spec, density_override=dens)
        if getattr(tier, 'grass_breakup', True):                      # proposed tier key (sec. 5)
            from .veg_lib import breakup
            inst = breakup.apply(inst, spec)
```

GPU side (optional, for the ground quad under the blades and the far cards):
`VegPlantsPass` publishes `frame.targets['veg_mask'] = {'tex': <RGBA8 256^2>, 'rect': (x0, y0, 1/width, 1/height) plan in}`
(R dirt, G dry, B variation, A tall). `shaders/veg_breakup.glsl` gives:

```glsl
#include "veg_breakup.glsl"        // uniforms u_veg_mask, u_veg_mask_rect, u_veg_mask_on
// pbr.frag, ground material only:
//     albedo = veg_ground_tint(albedo, veg_mask(plan_xy));       // dirt -> soil, dry -> straw
// grass_card.vert (height):  h *= veg_grass_scale(veg_mask(plan_xy));
// grass_card.frag (tint):    tint = veg_ground_tint(tint, veg_mask(plan_xy));
```

Binding: `bind_tex(prog, 'u_veg_mask', T['veg_mask']['tex'], <free unit>)`, then
`set_all(prog, {'u_veg_mask_rect': T['veg_mask']['rect'], 'u_veg_mask_on': 1})`.
Ordering: the `veg` slot runs after GrassPass, so on frame 0 the mask is not there yet. Either
publish it from a pre-opaque slot (proposal: `slot 'pre_opaque'`, which runs before OpaquePass) or
accept a one-frame delay (the mask is static per lot).

## 2. Vegetation shadows, **needs hook**

`VegPlantsPass.shadow_casters(frame, view_proj)` draws the near plants depth-only, with alpha-tested
leaves, into whatever cascade FBO and viewport is bound.

```python
# shadow_csm.py, per cascade, after the mesh + grass casters:
        for p in frame.targets.get('shadow_casters_extra', ()):      # list of callables
            p(frame, cascade_vp)
```

`VegPlantsPass` would register `T.setdefault('shadow_casters_extra', []).append(self.shadow_casters)`
from its run. **Static cache:** the cache key `_content` must include the plug-in casters, e.g.
`T['veg_pass']._inst_key`. Otherwise tier changes keep stale tree shadows. As with grass, wind sway is
frozen in the cached map.

## 3. Bloom conflict, **decision needed**

The 4:07 PM steering said "no bloom from CP", but `TonemapPass` (0d4218a..6d95764) still blooms when
`Tier.bloom` is True (medium and up, strength 0.04, threshold 1.0). `atmos_bloom` (post_hdr, soft knee
at 2.0, strength 0.035, 4-6 levels) therefore **skips itself while `tier.bloom` is True**, so there is
no double bloom. Proposal: set `bloom=False` on every tier (or drop the TonemapPass bloom), and
atmos_bloom takes over. Until then, `frame.targets['atmos_bloom'] == 'skipped: cp tonemap bloom on'`.

## 4. Fog: no change needed (for the record)

CP's homogeneous exp fog stays in pbr, grass and grass_card (and in QB's veg, props and decal
shaders). `atmos_fog` (post_hdr) adds only:
- the extra ground-hugging height density;
- per-channel aerial extinction minus CP's grey density.

Both scatter toward the same `frame.fog_color` (horizon x 0.9). Sky pixels get the height term only,
because CP's `sky.frag` keeps its horizon haze. Haze scales with the sky preset's `turbidity`.

## 5. Proposed tier keys (QB will not edit tiers.py)

`veg_lib/common.py::VEG_TIER_KEYS` is the fallback that QB reads today. When CP adds the fields to
`Tier`, they win (`veg_tier()` prefers `getattr(tier, key)`).

| key | low | medium | high | ultra |
|---|---|---|---|---|
| veg_plants | False | True | True | True |
| veg_max_plants | 0 | 60 | 140 | 220 |
| veg_trees / veg_palms | 0 / 0 | 1 / 2 | 1 / 4 | 2 / 6 |
| veg_treeline | 0 | 0 | 24 | 40 |
| veg_lod_near_ft / veg_cull_ft | 0 / 0 | 60 / 250 | 90 / 400 | 120 / 500 |
| veg_shadows | False | False | True | True |
| grass_breakup | True | True | True | True |
| props_on / props_power_lines | True / False | True / True | True / True | True / True |
| decals_on / decal_max | False / 0 | True / 8 | True / 16 | True / 16 |
| atmos_height_fog / atmos_aerial | True / False | True / True | True / True | True / True |
| atmos_bloom / atmos_bloom_levels | False / 0 | True / 4 | True / 5 | True / 5 |
| atmos_shafts / atmos_shaft_samples | False / 0 | False / 0 | True / 24 | True / 32 |

(Authoritative values: `VEG_TIER_KEYS` in code; this table is a copy.)

## 6. Notes

- **MSAA (Ultra):** `T['depth']` is the prepass depth, which has no grass, veg or props in it. atmos_fog
  therefore fogs plants by the depth behind them (slightly too much fog on far trees). Proposal: after
  opaque/veg, resolve the main depth into `T['depth']`, or publish `T['depth_full']`.
- **`cp_ps6_checks/test_cp_pass_plugins.py::test_package_has_no_plugins_and_core_order_unchanged`**
  asserts `dp.PLUGIN_PASSES == []` and `PASS_ORDER == CORE_PASS_ORDER`. It is true on 6d95764, but it fails
  as soon as QB's plug-ins are in the package (QB cannot edit it). Proposal: assert that
  `CORE_PASS_ORDER` is an ordered subsequence of `PASS_ORDER`, and that every plug-in name is in a known
  slot (veg after grass; post_hdr after taa and before tonemap).
- **Slot names:** QB uses only `veg` and `post_hdr`. `pre_opaque` (sec. 1) would be new.
- **Budget (High, ≤ 3 ms total for QB):** design estimates are `BUDGET_MS_HIGH` in common.py:
  veg 0.60, props 0.15, decals 0.10, fog 0.15, shafts 0.15, bloom 0.25, which sums to 1.40 ms.
  GPU timing is pending the guarded live_ps6 run.

## 7. Shared yard wind (QB-15x5), **optional hook**: grass sways with the tree gusts

QB's plants sway with a travelling gust field (`shaders/veg_wind.glsl`: tip-squared crown bend,
per-instance phase and rate, leaf flutter, a frond wave). Every frame `VegPrePass` (slot
`pre_opaque`, before GrassPass) publishes the wind it uses:

```python
frame.targets['wind'] = {'dir': (0.8, 0.6), 'strength': 0.35,      # = grass.py literals today
                         'gust_cell_in': 900.0, 'gust_cells_per_s': 0.5}
```

QB does not edit `grass.py` or `grass*.glsl`. Proposed patch for CP: read the shared wind (it
falls back to today's literals, so nothing changes without QB), and add the large gust term on
top of the existing per-clump gust, so a gust front crosses the lawn and the trees together.

```python
# grass.py, both uniform dicts (GrassField draw ~l.134 and CardField draw ~l.226):
        w = frame.targets.get('wind') or {}
        wdir, wstr = tuple(w.get('dir', (0.8, 0.6))), float(w.get('strength', 0.35))
        ... 'u_wind_dir': wdir, 'u_wind_strength': wstr,
            'u_gust2': (float(w.get('gust_cell_in', 900.0)), float(w.get('gust_cells_per_s', 0.5))),
```

```glsl
// grass.vert.glsl wind_offset(), after `float gust = ...`:
uniform vec2 u_gust2;            // shared yard gust (cell inches, cells / s); (0, 0) = off
    float big = u_gust2.x > 0.0 ? value_noise(root.xy / u_gust2.x - u_wind_dir * time * u_gust2.y) : 0.0;
    float amt = u_wind_strength * (0.35 * sway + 1.1 * gust + 0.6 * big);
// grass_card.vert.glsl: the same `big` term added to `sway` (cards are the far ring).
```

Cost: one extra value_noise per blade vertex. Unset `u_gust2` is (0, 0) = off, identical to
today.

## QB-15x15 (round 11): lot props wet through CP's wet.glsl (no hook missing)

QB's props_lot now includes `wet.glsl` after `ibl.glsl` and calls `cp_wet_pool_m`,
`cp_film_reflect` and `cp_puddle_reflect` exactly as pbr.frag does, with `u_wet` and
`look.puddle_uniforms(look)` set the way pbr.py sets them. Per vertex it carries
(wet_k, pool, film, gloss); wet_k / pool come from `pbr_materials.WET_KIND` / `WET_POOL`.
Nothing in CP's files was changed and no new hook is required. Two optional asks:

1. Foliage / mulch kinds. `cp_wet_pool_m`'s roof film turns thin, near-flat leaves (sago fronds)
   into sky mirrors (up to 16x brighter), and its wet gloss brightens very dark porous finishes
   (bark mulch 2.6x). QB works around it on its side: mulch uses WET_KIND['soil'] with film 0 and
   none of the gloss; plant leaves use WET_KIND['grass'] with film 0 and 0.3 of the gloss
   (QB mixes rough / spec back toward dry). If CP prefers, `WET_KIND['mulch']` / `['foliage']`
   plus a `film` scale argument (or a `WET_FILM` table) in wet.glsl would let QB drop the mix.
2. Pool grade. QB scales `pool` per vertex by a plan grade (slab rect -> 0.55 at the house end
   to 1.0 at the street end). If CP grades its own paving later, a shared `pool_grade(rect, front)`
   helper in pbr_materials would keep the two consistent.
