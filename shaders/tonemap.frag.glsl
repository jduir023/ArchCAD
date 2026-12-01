// tonemap.frag - exposure, small bloom, ACES fitted (Stephen Hill RRT+ODT), one sRGB encode.
// Then the Florida grade: 33^3 display-space LUT baked by grade.py (task 6.5).
// Output alpha = luma (for FXAA). Defines: TONEMAP_NARKOWICZ for the cheap curve (Low tier).
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_hdr;
uniform sampler2D u_bloom;
uniform sampler2D u_exposure;     // 1x1 adapted exposure
uniform float u_manual_exposure;  // used when u_auto == 0
uniform int u_auto;
uniform float u_bloom_strength;   // 0 off
uniform sampler3D u_lut;          // Florida grade LUT (sRGB in -> sRGB out)
uniform float u_lut_mix;          // 0 off
uniform float u_lut_size;
uniform float u_white_balance;    // unused placeholder for owner grading (0)
uniform float u_ev_comp;         // task 9.2: camera exposure compensation, 2^stops (1 = none)
uniform float u_grain;           // film grain amplitude in display space (0 = off; Low tier)
uniform float u_vignette;        // corner darkening (0 = off)
uniform float u_grain_seed;      // frame index mod 64 (animated grain; TAA is upstream)
out vec4 o_color;
const mat3 ACES_IN = mat3(0.59719, 0.07600, 0.02840, 0.35458, 0.90834, 0.13383, 0.04823, 0.01566, 0.83777);
const mat3 ACES_OUT = mat3(1.60475, -0.10208, -0.00327, -0.53108, 1.10813, -0.07276, -0.07367, -0.00605, 1.07602);
vec3 rrt_odt(vec3 v) {
    vec3 a = v * (v + 0.0245786) - 0.000090537;
    vec3 b = v * (0.983729 * v + 0.4329510) + 0.238081;
    return a / b;
}
vec3 aces_hill(vec3 c) { return saturate(ACES_OUT * rrt_odt(ACES_IN * c)); }
vec3 aces_narkowicz(vec3 x) { x *= 0.6; return saturate((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14)); }
void main() {
    vec3 c = hdr_safe(texture(u_hdr, v_uv).rgb);       // task 8.6: sanitised HDR and bloom
    if (u_bloom_strength > 0.0) c = mix(c, hdr_safe(texture(u_bloom, v_uv).rgb), u_bloom_strength);
    float ex = u_auto != 0 ? texture(u_exposure, vec2(0.5)).r : u_manual_exposure;
    if (bad_f(ex) || ex <= 0.0) ex = 1.0;
    float evc = (bad_f(u_ev_comp) || u_ev_comp <= 0.0) ? 1.0 : clamp(u_ev_comp, 0.0625, 16.0);
    c *= ex * evc;
    if (u_vignette > 0.0) {         // natural lens fall-off, a little stronger on the long axis
        vec2 d = (v_uv - 0.5) * 2.0;
        float r = saturate(length(d) * 0.7071);
        c *= 1.0 - saturate(u_vignette) * smoothstep(0.25, 1.0, r) * (0.6 + 0.4 * r);
    }
#ifdef TONEMAP_NARKOWICZ
    vec3 m = aces_narkowicz(c);
#else
    vec3 m = aces_hill(c);
#endif
    vec3 s = linear_to_srgb(m);
    if (u_lut_mix > 0.0) {
        vec3 uvw = saturate(s) * ((u_lut_size - 1.0) / u_lut_size) + 0.5 / u_lut_size;
        s = mix(s, texture(u_lut, uvw).rgb, u_lut_mix);
    }
    // tiny blue-noise style dither against 8-bit banding in the sky
    s += (hash12(gl_FragCoord.xy) - 0.5) / 255.0;
    if (u_grain > 0.0) {            // task 9.2: fine luma grain, strongest in the mid-tones
        float l = saturate(dot(s, vec3(0.299, 0.587, 0.114)));
        float g = hash12(gl_FragCoord.xy + vec2(u_grain_seed * 17.13, u_grain_seed * 5.71))
                + hash12(gl_FragCoord.yx * 1.31 + u_grain_seed * 3.7) - 1.0;   // triangular -1..1
        s += g * min(u_grain, 0.05) * (0.35 + 2.6 * l * (1.0 - l));
    }
    s = bad_v(s) ? vec3(0.0) : saturate(s);
    o_color = vec4(s, dot(s, vec3(0.299, 0.587, 0.114)));
}
