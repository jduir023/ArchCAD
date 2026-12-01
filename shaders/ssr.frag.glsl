// ssr.frag - view-space linear ray march + binary refine on the depth buffer (half res).
// Output: rgb = reflected HDR radiance, a = confidence (0 miss .. 1 hit). Defines SSR_STEPS.
#include "common.glsl"
#ifndef SSR_STEPS
#define SSR_STEPS 48
#endif
in vec2 v_uv;
uniform sampler2D u_depth;
uniform sampler2D u_normal_rough;   // view normal *0.5+0.5, a = roughness
uniform sampler2D u_color;          // previous-frame or current lit HDR (no SSR)
uniform mat4 u_proj;
uniform mat4 u_inv_proj;
uniform float u_max_dist;           // inches
uniform float u_thickness;          // inches
uniform float u_max_rough;          // skip rougher pixels
out vec4 o_ssr;
vec2 project(vec3 p) { vec4 c = u_proj * vec4(p, 1.0); return c.xy / c.w * 0.5 + 0.5; }
void main() {
    float d = texture(u_depth, v_uv).r;
    vec4 nr = texture(u_normal_rough, v_uv);
    if (d >= 1.0 || nr.a > u_max_rough) { o_ssr = vec4(0.0); return; }
    vec3 P = view_pos_from_depth(v_uv, d, u_inv_proj);
    vec3 N = normalize(nr.xyz * 2.0 - 1.0);
    vec3 V = normalize(P);
    vec3 R = normalize(reflect(V, N));
    if (R.z > 0.0 && -P.z < u_max_dist * 0.05) { o_ssr = vec4(0.0); return; } // toward camera, too near
    float stp = u_max_dist / float(SSR_STEPS);
    float jitter = hash12(gl_FragCoord.xy);
    vec3 ray = P + R * stp * jitter;
    vec2 hit_uv = vec2(-1.0);
    for (int i = 0; i < SSR_STEPS; ++i) {
        ray += R * stp;
        vec2 uv = project(ray);
        if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) break;
        float sz = view_pos_from_depth(uv, texture(u_depth, uv).r, u_inv_proj).z;
        float dz = sz - ray.z;
        if (dz > 0.0 && dz < u_thickness) {
            vec3 a = ray - R * stp, b = ray;
            for (int j = 0; j < 5; ++j) {
                vec3 m = 0.5 * (a + b);
                vec2 muv = project(m);
                float mz = view_pos_from_depth(muv, texture(u_depth, muv).r, u_inv_proj).z;
                if (mz - m.z > 0.0) b = m; else a = m;
            }
            hit_uv = project(b);
            break;
        }
        stp *= 1.04;
    }
    if (hit_uv.x < 0.0) { o_ssr = vec4(0.0); return; }
    vec2 edge = smoothstep(0.0, 0.1, hit_uv) * (1.0 - smoothstep(0.9, 1.0, hit_uv));
    float conf = edge.x * edge.y * (1.0 - smoothstep(u_max_rough * 0.6, u_max_rough, nr.a));
    conf *= 1.0 - smoothstep(0.7, 1.0, distance(view_pos_from_depth(hit_uv, texture(u_depth, hit_uv).r, u_inv_proj), P) / u_max_dist);
    // r6: a valid hit faces the ray (rejects back faces and the rising ray grazing the lawn / ground)
    vec3 Nh = texture(u_normal_rough, hit_uv).xyz * 2.0 - 1.0;
    conf *= dot(Nh, Nh) > 0.25 ? smoothstep(-0.05, 0.2, dot(normalize(Nh), -R)) : 1.0;
    o_ssr = vec4(texture(u_color, hit_uv).rgb, conf);
}
