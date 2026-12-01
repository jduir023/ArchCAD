// contact.frag - screen-space contact shadows (CP task 9.1).  Short ray march toward the sun
// through the full depth buffer (scene, grass, shrubs, props: everything drawn before Resolve),
// so posts, shrubs, props and window frames sitting on a surface get the tight dark contact the
// shadow atlas is too coarse to resolve.  Only the sunlit part is darkened (cheap one-tap CSM
// test), so pixels already in cascade shadow are not darkened twice.  Output is multiplied into
// the HDR target (blend DST_COLOR, ZERO): 1 = untouched.  NaN-guarded (task 8.6 rules).
#undef SHADOW_PCF_TAPS
#define SHADOW_PCF_TAPS 1
#undef SHADOW_PCSS
#define SHADOW_PCSS 0
#include "common.glsl"
#include "lights.glsl"
#include "csm.glsl"
#ifndef CONTACT_STEPS
#define CONTACT_STEPS 12
#endif
in vec2 v_uv;
uniform sampler2D u_depth;          // full depth [0,1] (T['depth_full'])
uniform sampler2D u_normal_rough;   // view normal * 0.5 + 0.5, roughness
uniform mat4 u_proj;
uniform mat4 u_inv_proj;
uniform mat4 u_inv_view;
uniform vec3 u_sun_view;            // toward the sun, view space, normalized
uniform float u_len;                // march length (inches) near the camera
uniform float u_strength;           // max darkening of the sunlit part (0..1)
uniform float u_frame;              // jitter index (0 without TAA)
uniform float u_fade_far;           // view distance (inches) where the effect is gone
out vec4 o_mul;

vec3 vpos(vec2 uv) { return view_pos_from_depth(uv, texture(u_depth, uv).r, u_inv_proj); }

float contact(vec2 uv) {
    float d = texture(u_depth, uv).r;
    if (bad_f(d) || d >= 1.0) return 1.0;
    vec3 P = vpos(uv);
    if (bad_v(P) || P.z >= -1.0) return 1.0;
    float dist = -P.z;
    if (dist > u_fade_far) return 1.0;
    vec3 L = safe_normalize(u_sun_view, vec3(0.0));
    if (dot(L, L) < 0.5) return 1.0;
    vec3 N = safe_normalize(texture(u_normal_rough, uv).xyz * 2.0 - 1.0, vec3(0.0));
    float NoL = dot(N, L);
    if (dot(N, N) > 0.5 && NoL <= 0.02) return 1.0;      // faces away: already self-shadowed
    float len = u_len * (1.0 + dist / 2400.0);
    float bias = 0.25 + 0.0015 * dist;
    float thick = 5.0 + 0.01 * dist;
    float jit = hash12(gl_FragCoord.xy + u_frame * 5.71);
    vec3 P0 = P + N * (0.2 + 0.001 * dist);
    float occ = 0.0;
    for (int i = 0; i < CONTACT_STEPS; ++i) {
        float t = len * (float(i) + jit) / float(CONTACT_STEPS);
        vec3 Q = P0 + L * t;
        vec4 c = u_proj * vec4(Q, 1.0);
        if (c.w <= 1e-4) break;
        vec2 q = c.xy / c.w * 0.5 + 0.5;
        if (any(lessThan(q, vec2(0.0))) || any(greaterThan(q, vec2(1.0)))) break;
        float sd = texture(u_depth, q).r;
        if (sd >= 1.0) continue;
        float sz = vpos(q).z;
        float dz = sz - Q.z;                 // > 0: the depth buffer is in front of the ray point
        if (dz > bias && dz < thick) {
            occ = 1.0 - t / len * 0.6;       // nearer occluders darker (softer tail)
            break;
        }
    }
    if (occ <= 0.0) return 1.0;
    // only the sunlit part: one-tap CSM at this pixel
    vec3 wp = (u_inv_view * vec4(P, 1.0)).xyz;
    vec3 Nw = dot(N, N) > 0.5 ? safe_normalize(mat3(u_inv_view) * N, WORLD_UP) : WORLD_UP;
    float sh = csm_shadow(wp, Nw, safe_normalize(u_sun_dir, WORLD_UP), dist);
    float lit = saturate(NoL * 3.0) * unit_safe(sh, 1.0);
    float fade = 1.0 - smoothstep(0.6 * u_fade_far, u_fade_far, dist);
    return 1.0 - u_strength * occ * lit * fade;
}

void main() {
    float k = unit_safe(contact(v_uv), 1.0);
    o_mul = vec4(k, k, k, 1.0);
}
