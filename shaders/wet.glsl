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
#define WET_ROUGH_SLOPE 0.12    // r6 (r5: 0.28): wet roughness on vertical / steep faces .. flat
#endif
#ifndef WET_ROUGH_FLAT
#define WET_ROUGH_FLAT 0.06     // r6 (r5: 0.09)
#endif
#ifndef WET_SPEC
#define WET_SPEC 1.0            // r6 (r5: 0.8): specular floor (F0 = 0.16 x spec^2 = 0.16)
#endif
#ifndef WET_FILM_FLOOR
#define WET_FILM_FLOOR 0.6      // r6: roof-film reflectance floor = this x the puddle floor (u_puddle.y)
#endif
#ifndef WET_REFL_CAP
#define WET_REFL_CAP 0.08      // r7: IBL specular-weight cap on wet flat paving off the puddles (x pool)
#endif
#ifndef WET_DARKEN_PAVE
#define WET_DARKEN_PAVE 0.12   // r7: extra albedo darkening on wet flat paving (x pool) at grazing too
#endif
#ifndef PUDDLE_T
#define PUDDLE_T 0.58           // r7 (r5.6: 0.56): puddle noise threshold at pool 0 (minus 0.16 x pool)
#endif
#ifndef PUDDLE_F_MAX
#define PUDDLE_F_MAX 0.42       // r7: grazing ceiling of the puddle Fresnel (overcast mirrors read, not glare)
#endif
#ifndef WET_SATURATE
#define WET_SATURATE 0.6        // r6: chroma x (1 + this x ...): wet lawn / soil / paving read saturated
#endif
// r5: darker / glossier (roof, deck, paving), and puddles on flat parts by the material's pool
// amount (pbr_materials.WET_POOL: paving 1, deck 0.6): mirror-flat, F0 ~0.09 so the sky reads
// in them from the aerial view too (IBL / SSR pick the roughness up from o_normal_rough).
// r6: puddle = the puddle mask (0..1), film = the wet-film amount on roof slopes, for
// cp_puddle_reflect / cp_film_reflect (pbr.frag).
// r7 (QB PROPOSE_TO_CP QB-15x15 ask 1): film_scale x the roof-film amount (0 = no sky sheen: leaves,
// mulch) and gloss = share of the water-film gloss (roughness / specular floor mixed back toward the
// dry finish: 0 = darken only, 1 = full) - pbr_materials.wet_params(kind) gives (k, pool, film, gloss).
// Bad film_scale / gloss -> 1 (= cp_wet_pool_m).
void cp_wet_pool_fg(inout vec3 albedo, inout float rough, inout vec3 N, inout float spec, float metal,
                    vec3 Ng, vec3 world, float wet, float k, float pool, float film_scale, float gloss,
                    out float puddle, out float film) {
    puddle = 0.0;
    film = 0.0;
    float r0 = rough, s0 = spec;
    float g = bad_f(gloss) ? 1.0 : saturate(gloss);
    float fs = bad_f(film_scale) ? 1.0 : saturate(film_scale);
    if (bad_f(wet) || bad_f(k) || !(wet > 0.0) || !(k > 0.0)) return;
    float w = saturate(wet) * saturate(k);
    float up = saturate(Ng.y);
    float wk = w * mix(0.3, 1.0, up);
    film = wk * (1.0 - saturate(metal)) * smoothstep(0.3, 0.6, Ng.y) * (1.0 - smoothstep(0.95, 0.99, Ng.y));
    float porous = wk * (1.0 - saturate(metal));
    albedo *= 1.0 - WET_DARKEN * porous;                   // r5.6: darker so it reads from the air
    // r6: wet finishes are richer, not just darker (water fills the pores, less white scatter)
    albedo = max(mix(vec3(luminance(albedo)), albedo, 1.0 + WET_SATURATE * porous), 0.0);
    // r6: water film: glossier on the roof slopes and deck (visible sky / sun highlights at eye level)
    rough = mix(rough, mix(WET_ROUGH_SLOPE, WET_ROUGH_FLAT, up), 0.92 * wk);
    spec = mix(spec, max(spec, WET_SPEC), wk);   // r5: wet film sheen (F0 ~0.1) reads from above
    rough = mix(r0, rough, g);                   // r7: gloss share (mulch 0, foliage 0.3, else 1)
    spec = mix(s0, spec, g);
    film *= fs;
    if (!bad_f(pool) && pool > 0.0 && Ng.y > 0.97) {
        vec2 pz = world.xz;
        float n = value_noise(pz / 70.0) * 0.65 + value_noise(pz / 19.0 + 7.3) * 0.35;
        float t = PUDDLE_T - 0.16 * saturate(pool);   // r5.6: wider puddles (r7: ~33% cover on paving)
        float pm = smoothstep(t, t + 0.08, n) * saturate(saturate(wet) * 1.6 - 0.4);
        rough = mix(rough, 0.02, pm);
        N = safe_normalize(mix(N, Ng, pm), Ng);
        albedo *= 1.0 - 0.35 * pm;
        spec = mix(spec, 0.0, pm);    // r6: the water surface's reflection is cp_puddle_reflect (sky_ibl, Schlick)
        puddle = pm;
        // r7: off the puddles, the wet paving film stays dark at grazing angles: a thin rough film,
        // not a mirror (cp_specw_cap in ibl.glsl), and a little darker still
        float pave = w * saturate(2.0 * pool) * smoothstep(0.97, 0.99, Ng.y) * (1.0 - pm);
        albedo *= 1.0 - WET_DARKEN_PAVE * pave;
#ifdef DENNGL_IBL
        cp_specw_cap = min(cp_specw_cap, mix(1.0, WET_REFL_CAP, pave));
#endif
    }
}
void cp_wet_pool_m(inout vec3 albedo, inout float rough, inout vec3 N, inout float spec, float metal,
                   vec3 Ng, vec3 world, float wet, float k, float pool, out float puddle, out float film) {
    cp_wet_pool_fg(albedo, rough, N, spec, metal, Ng, world, wet, k, pool, 1.0, 1.0, puddle, film);
}
// r7 (QB ask 2): plan pool grade, same as pbr_materials.pool_grade: low (house end) .. 1 at the
// street end of a slab, along front.  rect = plan (x0, y0, x1, y1); bad input -> 1.
float cp_pool_grade(vec4 rect, vec2 front, vec2 p, float low) {
    if (bad_f(rect.x + rect.y + rect.z + rect.w) || bad_f(front.x + front.y) || bad_f(p.x + p.y) || bad_f(low)) return 1.0;
    vec4 d = vec4(dot(rect.xy, front), dot(rect.zy, front), dot(rect.xw, front), dot(rect.zw, front));
    float lo = min(min(d.x, d.y), min(d.z, d.w)), hi = max(max(d.x, d.y), max(d.z, d.w));
    float t = hi - lo > 1e-6 ? saturate((dot(p, front) - lo) / (hi - lo)) : 1.0;
    float l = saturate(low);
    return l + (1.0 - l) * t;
}
void cp_wet_pool(inout vec3 albedo, inout float rough, inout vec3 N, inout float spec, float metal,
                 vec3 Ng, vec3 world, float wet, float k, float pool) {
    float pm, fm;
    cp_wet_pool_m(albedo, rough, N, spec, metal, Ng, world, wet, k, pool, pm, fm);
}
#ifdef DENNGL_IBL
// r6: puddles mirror the sky.  x = water F0 (0.02), y = reflectance floor (ripples / thin film keep the
// sky readable from above: never a dark patch), z = gain, w = on (look option 'puddle_refl').
uniform vec4 u_puddle;
float cp_puddle_fresnel(float NoV, vec4 pu) {
    float f0 = saturate(pu.x);
    float F = f0 + (1.0 - f0) * pow(1.0 - saturate(NoV), 5.0);     // Schlick
    return saturate(max(min(F, PUDDLE_F_MAX), saturate(pu.y)) * clamp(pu.z, 0.0, 4.0));   // r7: F ceiling
}
// Water layer over the (darkened) ground: col = ground x (1 - F) + sky_ibl(R) x F, R = the view
// direction reflected on the flat puddle; spec_w carries F so ssr_composite swaps the sky for the
// screen-space hit where SSR is valid (ssr.frag rejects back-facing / ground hits).
void cp_puddle_reflect(inout vec3 col, inout vec3 spec_w, vec3 V, vec3 Ng, float pm, float ibl_int) {
    if (!(pm > 0.0) || !(u_puddle.w > 0.5) || bad_f(u_puddle.x + u_puddle.y + u_puddle.z) || bad_f(ibl_int)) return;
    float F = cp_puddle_fresnel(dot(Ng, V), u_puddle) * saturate(pm);
    vec3 sky = hdr_safe(env_prefilter(reflect(-V, Ng), 0.0)) * max(ibl_int, 0.0);
    col = col * (1.0 - F) + sky * F;
    spec_w = spec_w * (1.0 - F) + vec3(F);
}
// r6: the water film on wet roof slopes mirrors the sky as a sheen (blurred by the film roughness),
// with a reflectance floor WET_FILM_FLOOR x u_puddle.y so it reads at eye level, not only at grazing.
void cp_film_reflect(inout vec3 col, inout vec3 spec_w, vec3 V, vec3 N, float film, float rough, float ibl_int) {
    if (!(film > 0.0) || !(u_puddle.w > 0.5) || bad_f(u_puddle.x + u_puddle.y + u_puddle.z) || bad_f(ibl_int) || bad_f(rough)) return;
    vec4 pu = vec4(u_puddle.x, u_puddle.y * WET_FILM_FLOOR, u_puddle.z, u_puddle.w);
    float F = cp_puddle_fresnel(dot(N, V), pu) * saturate(film);
    vec3 sky = hdr_safe(env_prefilter(reflect(-V, N), saturate(rough))) * max(ibl_int, 0.0);
    col = col * (1.0 - F) + sky * F;
    spec_w = spec_w * (1.0 - F) + vec3(F);
}
#endif
// task 9.4 signature (QB props can keep calling it): k >= 0.9 pools like paving
void cp_wet(inout vec3 albedo, inout float rough, inout vec3 N, float metal, vec3 Ng, vec3 world,
            float wet, float k) {
    float spec = 0.5;
    cp_wet_pool(albedo, rough, N, spec, metal, Ng, world, wet, k, k >= 0.9 ? 1.0 : 0.0);
}
#endif
