// ssao.frag - normal-oriented hemisphere SSAO (half res). Defines SSAO_SAMPLES (8..32).
#include "common.glsl"
#ifndef SSAO_SAMPLES
#define SSAO_SAMPLES 16
#endif
in vec2 v_uv;
uniform sampler2D u_depth;          // full-res depth [0,1]
uniform sampler2D u_normal;         // view normal *0.5+0.5
uniform mat4 u_proj;
uniform mat4 u_inv_proj;
uniform vec3 u_kernel[SSAO_SAMPLES];
uniform float u_radius;             // inches (view space)
uniform float u_bias;
uniform float u_power;
out float o_ao;
void main() {
    float d = texture(u_depth, v_uv).r;
    if (d >= 1.0) { o_ao = 1.0; return; }
    vec3 P = view_pos_from_depth(v_uv, d, u_inv_proj);
    vec3 N = safe_normalize(texture(u_normal, v_uv).xyz * 2.0 - 1.0, vec3(0.0));
    if (dot(N, N) < 0.5) { o_ao = 1.0; return; }       // task 8.6: no prepass normal here
    float a = hash12(gl_FragCoord.xy) * 2.0 * PI;
    vec3 rv = vec3(cos(a), sin(a), 0.0);
    vec3 T = safe_normalize(rv - N * dot(rv, N), abs(N.x) < 0.9 ? vec3(1.0, 0.0, 0.0) : vec3(0.0, 1.0, 0.0));
    vec3 B = cross(N, T);
    mat3 tbn = mat3(T, B, N);
    float occ = 0.0;
    for (int i = 0; i < SSAO_SAMPLES; ++i) {
        vec3 S = P + (tbn * u_kernel[i]) * u_radius;
        vec4 o = u_proj * vec4(S, 1.0);
        vec2 suv = o.xy / max(o.w, 1e-6) * 0.5 + 0.5;
        float sd = texture(u_depth, suv).r;
        float sz = view_pos_from_depth(suv, sd, u_inv_proj).z;
        float range = smoothstep(0.0, 1.0, u_radius / max(abs(P.z - sz), 1e-3));
        occ += (sz >= S.z + u_bias ? 1.0 : 0.0) * range;
    }
    o_ao = unit_safe(pow(saturate(1.0 - occ / float(SSAO_SAMPLES)), u_power), 1.0);
}
