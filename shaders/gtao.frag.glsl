// gtao.frag - ground-truth-style horizon AO (Jimenez et al. 2016, cosine-weighted, no bent normal).
// GTAO_DIRS slices x GTAO_STEPS steps per side, view space from depth; same in/out as ssao.frag,
// blurred by ssao_blur.frag.  Tier option over SSAO (Tier.ao_mode == 'gtao').
#include "common.glsl"
#ifndef GTAO_DIRS
#define GTAO_DIRS 3
#endif
#ifndef GTAO_STEPS
#define GTAO_STEPS 6
#endif
in vec2 v_uv;
uniform sampler2D u_depth;          // full-res depth [0,1]
uniform sampler2D u_normal;         // view normal *0.5+0.5
uniform mat4 u_proj;
uniform mat4 u_inv_proj;
uniform float u_radius;             // inches (view space)
uniform float u_power;
uniform float u_frame;              // temporal rotation index (0 when TAA is off)
out float o_ao;

vec3 vpos(vec2 uv) { return view_pos_from_depth(uv, texture(u_depth, uv).r, u_inv_proj); }

void main() {
    float d = texture(u_depth, v_uv).r;
    if (d >= 1.0) { o_ao = 1.0; return; }
    vec3 P = vpos(v_uv);
    vec3 N = safe_normalize(texture(u_normal, v_uv).xyz * 2.0 - 1.0, vec3(0.0));
    if (dot(N, N) < 0.5) { o_ao = 1.0; return; }       // task 8.6: no prepass normal here
    vec3 V = safe_normalize(-P, vec3(0.0, 0.0, 1.0));
    // screen-space radius: project u_radius at this depth
    vec4 e = u_proj * vec4(P + vec3(u_radius, 0.0, 0.0), 1.0);
    vec4 c = u_proj * vec4(P, 1.0);
    vec2 size = vec2(textureSize(u_depth, 0));
    float r_px = clamp(abs(e.x / e.w - c.x / c.w) * 0.5 * size.x, 2.0, 0.25 * size.x);
    float noise = hash12(gl_FragCoord.xy + u_frame * 7.31);
    float jit = hash12(gl_FragCoord.yx * 1.37 + u_frame * 3.17);
    float vis = 0.0;
    for (int i = 0; i < GTAO_DIRS; ++i) {
        float phi = (float(i) + noise) * PI / float(GTAO_DIRS);
        vec2 dir = vec2(cos(phi), sin(phi));
        vec3 sdir = vec3(dir, 0.0);
        vec3 ortho = sdir - V * dot(sdir, V);
        vec3 axis = safe_normalize(cross(ortho, V), vec3(0.0, 1.0, 0.0));
        vec3 pn = N - axis * dot(N, axis);                 // normal projected on the slice plane
        float pl = max(length(pn), 1e-4);
        float cos_n = clamp(dot(pn / pl, V), -1.0, 1.0);
        float n = sign(dot(pn, ortho)) * acos(cos_n);
        float h0 = -1.0, h1 = -1.0;                        // cos of the horizons
        for (int s = 0; s < GTAO_STEPS; ++s) {
            float t = (float(s) + jit) / float(GTAO_STEPS);
            t = t * t;
            vec2 off = dir * (r_px * t + 1.0) / size;
            vec3 d0 = vpos(v_uv + off) - P;
            vec3 d1 = vpos(v_uv - off) - P;
            float l0 = length(d0), l1 = length(d1);
            float f0 = saturate(1.0 - l0 / u_radius), f1 = saturate(1.0 - l1 / u_radius);
            h0 = max(h0, mix(-1.0, dot(d0 / max(l0, 1e-4), V), f0));
            h1 = max(h1, mix(-1.0, dot(d1 / max(l1, 1e-4), V), f1));
        }
        float a0 = -acos(clamp(h1, -1.0, 1.0));
        float a1 = acos(clamp(h0, -1.0, 1.0));
        a0 = n + max(a0 - n, -0.5 * PI);
        a1 = n + min(a1 - n, 0.5 * PI);
        float sn = sin(n);
        float arc = 0.25 * (-cos(2.0 * a0 - n) + cos_n + 2.0 * a0 * sn)
                  + 0.25 * (-cos(2.0 * a1 - n) + cos_n + 2.0 * a1 * sn);
        vis += pl * arc;
    }
    o_ao = unit_safe(pow(saturate(vis / float(GTAO_DIRS)), u_power), 1.0);
}
