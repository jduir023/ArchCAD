// wet.glsl - rain wetness (CP task 9.4), shared so any opaque shader can use it (pbr.frag;
// QB's props_lot.frag can include it for the generated drive / walks: u_wet = Frame.targets['wet']).
// Porous finishes darken, everything glossier where rain lands (up-facing / sloped), vertical
// faces only damp; flat paving (k >= 0.9) pools into puddles that mirror the sky (SSR on
// High / Ultra picks the low roughness up from o_normal_rough).  NaN-safe: bad inputs = dry.
#ifndef DENNGL_WET
#define DENNGL_WET
#include "common.glsl"
void cp_wet(inout vec3 albedo, inout float rough, inout vec3 N, float metal, vec3 Ng, vec3 world,
            float wet, float k) {
    if (bad_f(wet) || bad_f(k) || !(wet > 0.0) || !(k > 0.0)) return;
    float w = saturate(wet) * saturate(k);
    float up = saturate(Ng.y);
    float wk = w * mix(0.25, 1.0, up);
    albedo *= 1.0 - 0.42 * wk * (1.0 - saturate(metal));
    rough = mix(rough, mix(0.32, 0.14, up), 0.85 * wk);
    if (k >= 0.9 && Ng.y > 0.97) {
        vec2 pz = world.xz;
        float n = value_noise(pz / 90.0) * 0.7 + value_noise(pz / 23.0 + 7.3) * 0.3;
        float pm = smoothstep(0.52, 0.68, n) * saturate(saturate(wet) * 1.6 - 0.4);
        rough = mix(rough, 0.03, pm);
        N = safe_normalize(mix(N, Ng, pm), Ng);
        albedo *= 1.0 - 0.2 * pm;
    }
}
#endif
