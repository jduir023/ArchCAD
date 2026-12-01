// wet.glsl - rain wetness (CP task 9.4), shared so any opaque shader can use it (pbr.frag;
// QB's props_lot.frag can include it for the generated drive / walks: u_wet = Frame.targets['wet']).
// Porous finishes darken, everything glossier where rain lands (up-facing / sloped), vertical
// faces only damp; flat paving (k >= 0.9) pools into puddles that mirror the sky (SSR on
// High / Ultra picks the low roughness up from o_normal_rough).  NaN-safe: bad inputs = dry.
#ifndef DENNGL_WET
#define DENNGL_WET
#include "common.glsl"
#ifndef WET_DARKEN
#define WET_DARKEN 0.72         // r5.6 albedo x (1 - this x wet x up-weight) on porous finishes
#endif
#ifndef WET_SOIL_K
#define WET_SOIL_K 0.85         // r6: pbr.frag bare-soil (dirt mask) wet amount = pbr_materials WET_KIND soil
#endif
#ifndef WET_ROUGH_SLOPE
#define WET_ROUGH_SLOPE 0.16    // r6 (r5: 0.28): wet roughness on vertical / steep faces .. flat
#endif
#ifndef WET_ROUGH_FLAT
#define WET_ROUGH_FLAT 0.06     // r6 (r5: 0.09)
#endif
#ifndef WET_SPEC
#define WET_SPEC 0.85           // r6 (r5: 0.8): specular floor (F0 = 0.16 x spec^2 ~0.12)
#endif
#ifndef WET_SATURATE
#define WET_SATURATE 0.6        // r6: chroma x (1 + this x ...): wet lawn / soil / paving read saturated
#endif
// r5: darker / glossier (roof, deck, paving), and puddles on flat parts by the material's pool
// amount (pbr_materials.WET_POOL: paving 1, deck 0.6): mirror-flat, F0 ~0.09 so the sky reads
// in them from the aerial view too (IBL / SSR pick the roughness up from o_normal_rough).
void cp_wet_pool(inout vec3 albedo, inout float rough, inout vec3 N, inout float spec, float metal,
                 vec3 Ng, vec3 world, float wet, float k, float pool) {
    if (bad_f(wet) || bad_f(k) || !(wet > 0.0) || !(k > 0.0)) return;
    float w = saturate(wet) * saturate(k);
    float up = saturate(Ng.y);
    float wk = w * mix(0.3, 1.0, up);
    float porous = wk * (1.0 - saturate(metal));
    albedo *= 1.0 - WET_DARKEN * porous;                   // r5.6: darker so it reads from the air
    // r6: wet finishes are richer, not just darker (water fills the pores, less white scatter)
    albedo = max(mix(vec3(luminance(albedo)), albedo, 1.0 + WET_SATURATE * porous), 0.0);
    // r6: water film: glossier on the roof slopes and deck (visible sky / sun highlights at eye level)
    rough = mix(rough, mix(WET_ROUGH_SLOPE, WET_ROUGH_FLAT, up), 0.92 * wk);
    spec = mix(spec, max(spec, WET_SPEC), wk);   // r5: wet film sheen (F0 ~0.1) reads from above
    if (!bad_f(pool) && pool > 0.0 && Ng.y > 0.97) {
        vec2 pz = world.xz;
        float n = value_noise(pz / 70.0) * 0.65 + value_noise(pz / 19.0 + 7.3) * 0.35;
        float t = 0.56 - 0.16 * saturate(pool);   // r5.6: wider puddles (paving ~40% cover)
        float pm = smoothstep(t, t + 0.08, n) * saturate(saturate(wet) * 1.6 - 0.4);
        rough = mix(rough, 0.02, pm);
        N = safe_normalize(mix(N, Ng, pm), Ng);
        albedo *= 1.0 - 0.35 * pm;
        spec = mix(spec, 0.75, pm);
    }
}
// task 9.4 signature (QB props can keep calling it): k >= 0.9 pools like paving
void cp_wet(inout vec3 albedo, inout float rough, inout vec3 N, float metal, vec3 Ng, vec3 world,
            float wet, float k) {
    float spec = 0.5;
    cp_wet_pool(albedo, rough, N, spec, metal, Ng, world, wet, k, k >= 0.9 ? 1.0 : 0.0);
}
#endif
