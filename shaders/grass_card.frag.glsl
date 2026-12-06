// grass_card.frag - procedural grass-tuft card (no texture asset): 12 fine, even (mown) tapered, leaning blade
// silhouettes per card, alpha-tested with a dithered ring fade (so cards and blades cross-fade
// without blending).  Shading matches grass.frag (wrapped diffuse + translucency + IBL + CSM).
#include "common.glsl"
#include "brdf.glsl"
#include "lights.glsl"
#include "csm.glsl"
#include "ibl.glsl"
#ifndef GRASS_WET_DARKEN
#define GRASS_WET_DARKEN 0.35   // r6: wet blade albedo x (1 - this x wet)
#endif
#ifndef GRASS_WET_SATURATE
#define GRASS_WET_SATURATE 0.5  // r6: wet blade chroma x (1 + this x wet)
#endif
#ifndef GRASS_WET_SHEEN
#define GRASS_WET_SHEEN 0.35    // r6: water-film sky reflection weight x Schlick x wet
#endif
in vec3 v_world;
in vec2 v_uv;
in vec3 v_tint;
in float v_fade;
in float v_seed;
in float v_view_dist;
in float v_far;
in vec4 v_cur_clip;
in vec4 v_prev_clip;
uniform vec3 u_cam_pos;
uniform mat4 u_view;
uniform vec3 u_grass_root;
uniform vec3 u_grass_tip;
uniform float u_translucency;
uniform float u_wet;               // r6: rain wetness 0..1 (look option 'wet'): darker, richer, glossy blades
#ifndef GROUND_FILL_SHADE
#define GROUND_FILL_SHADE 2.0      // r9: dusk ground fill x this in the sun's shadow (lawn in the house's shadow read near-black)
#endif
#ifndef GROUND_FILL_SHADE_CAP
#define GROUND_FILL_SHADE_CAP 0.8  // QB-5b A06: the extra shadow fill <= this x the sun it replaces
#endif
uniform float u_ground_fill;       // r8: dusk sky fill on the blades (look.ground_fill; 0 = off)
uniform float u_fog_density;
uniform vec3 u_fog_color;
layout(location = 0) out vec4 o_color;
layout(location = 1) out vec4 o_normal_rough;
layout(location = 2) out vec2 o_velocity;
layout(location = 3) out vec4 o_spec_weight;
float tuft(vec2 uv, float seed) {
    float a = 0.0;
    for (int i = 0; i < 12; ++i) {
        float fi = float(i);
        vec2 h = hash22(vec2(seed * 13.1 + fi, fi * 7.7 + seed));
        float x0 = 0.08 + 0.84 * h.x;                  // root position across the card
        float hgt = 0.7 + 0.3 * h.y;                    // blade height (card fraction): even, mown
        float lean = (hash12(vec2(fi, seed)) - 0.5) * 0.3;
        float t = uv.y / hgt;
        if (t > 1.0) continue;
        float cx = x0 + lean * t * t;
        float half_w = 0.026 * (1.0 - t);
        a = max(a, 1.0 - smoothstep(half_w * 0.6, half_w, abs(uv.x - cx)));
    }
    return a;
}
void main() {
    float dither = hash12(gl_FragCoord.xy);
    if (v_fade <= dither) discard;
    if (tuft(v_uv, v_seed) < 0.5) discard;
    vec3 L = normalize(u_sun_dir);
    vec3 V = normalize(u_cam_pos - v_world);
    vec3 N = normalize(mix(WORLD_UP, V, 0.35));
    vec3 albedo = mix(u_grass_root, u_grass_tip, smoothstep(0.0, 1.0, v_uv.y)) * v_tint;
    albedo = mix(albedo, u_grass_tip * 1.1, 0.5 * v_far);       // far tufts flatten toward the lawn colour
    float ao = mix(0.45, 1.0, smoothstep(0.0, 0.8, v_uv.y));
    float wet = (u_wet > 0.0 && !bad_f(u_wet)) ? saturate(u_wet) : 0.0;
    if (wet > 0.0) {                    // r6: wet tufts, same as grass.frag
        albedo *= 1.0 - GRASS_WET_DARKEN * wet;
        albedo = max(mix(vec3(luminance(albedo)), albedo, 1.0 + GRASS_WET_SATURATE * wet), 0.0);
    }
    float sh = csm_shadow(v_world, WORLD_UP, L, v_view_dist);
    float wrap = saturate((dot(N, L) + 0.4) / 1.4);
    float back = pow(saturate(dot(-V, L)), 4.0) * u_translucency * (0.3 + v_uv.y);
    vec3 sun_direct = albedo * INV_PI * (wrap + back) * u_sun_color;
    vec3 col = sun_direct * sh;
    col += irradiance(N) * albedo * ao * u_ibl_intensity;
    if (u_ground_fill > 0.0 && !bad_f(u_ground_fill)) {   // r8: dusk: lawn reads dark green, not black
        vec3 gfill = hdr_safe(irradiance(WORLD_UP)) * albedo * ao * max(u_ibl_intensity, 0.0) * min(u_ground_fill, 8.0);
        // r9: more fill in the sun's shadow (a house shadow read near-black).  QB-5b A06: that extra
        // never exceeds GROUND_FILL_SHADE_CAP x the sun the shadow took away, so at a low dusk sun the
        // house shadow is never brighter than the sunlit lawn beside it (the bright wedge behind the house)
        col += gfill + min(gfill * (mix(GROUND_FILL_SHADE, 1.0, unit_safe(sh, 1.0)) - 1.0),
                           max(sun_direct, vec3(0.0)) * GROUND_FILL_SHADE_CAP * (1.0 - unit_safe(sh, 1.0)));
    }
    if (wet > 0.0) {
        float fr = 0.02 + 0.98 * pow(1.0 - saturate(abs(dot(N, V))), 5.0);
        col += env_prefilter(reflect(-V, N), 0.3) * fr * GRASS_WET_SHEEN * wet * ao * u_ibl_intensity;
    }
    float fog = 1.0 - exp(-u_fog_density * v_view_dist);
    col = mix(col, u_fog_color, fog);
    o_color = vec4(col, 1.0);
    o_normal_rough = vec4(normalize(mat3(u_view) * N) * 0.5 + 0.5, 0.9);
    o_velocity = (v_cur_clip.xy / v_cur_clip.w - v_prev_clip.xy / v_prev_clip.w) * 0.5;
    o_spec_weight = vec4(0.0);
}
