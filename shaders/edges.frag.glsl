// edges.frag - architectural edge lines on the tonemapped image (CP).
// Creases from view-normal discontinuities, silhouettes from linear-depth discontinuities
// (relative, so distant walls do not turn black).  Grass is not in the prepass, so blades
// never outline.  Output keeps luma in alpha for FXAA.
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_ldr;
uniform sampler2D u_depth;
uniform sampler2D u_normal;
uniform vec2 u_near_far;
uniform float u_ortho;
uniform float u_strength;        // 0 = off
uniform float u_width;           // px
uniform vec3 u_edge_color;       // sRGB
uniform float u_flat;            // 1 = Hidden lines: white faces (faint facing shade) instead of the lit image
out vec4 o_color;
float lin_depth(vec2 uv) {
    float d = texture(u_depth, uv).r;
    if (u_ortho > 0.5) return mix(u_near_far.x, u_near_far.y, d);
    float z = d * 2.0 - 1.0;
    return 2.0 * u_near_far.x * u_near_far.y / (u_near_far.y + u_near_far.x - z * (u_near_far.y - u_near_far.x));
}
void main() {
    vec4 src = texture(u_ldr, v_uv);
    if (u_strength <= 0.0) { o_color = src; return; }
    vec2 ts = u_width / vec2(textureSize(u_depth, 0));
    float zc = lin_depth(v_uv);
    vec3 nc = texture(u_normal, v_uv).xyz * 2.0 - 1.0;
    float ed = 0.0, en = 0.0;
    vec2 offs[4] = vec2[](vec2(1, 0), vec2(-1, 0), vec2(0, 1), vec2(0, -1));
    float zs[4];
    for (int i = 0; i < 4; ++i) {
        vec2 uv = v_uv + offs[i] * ts;
        zs[i] = lin_depth(uv);
        vec3 n = texture(u_normal, uv).xyz * 2.0 - 1.0;
        en = max(en, 1.0 - dot(nc, n));
    }
    // second difference of depth: flat sloped planes stay 0, steps light up
    float lap = abs(zs[0] + zs[1] - 2.0 * zc) + abs(zs[2] + zs[3] - 2.0 * zc);
    ed = smoothstep(0.02, 0.06, lap / max(zc, 1.0));
    en = smoothstep(0.18, 0.45, en);
    float sky = step(0.9999, texture(u_depth, v_uv).r);
    float fade = 1.0 - smoothstep(0.35, 1.0, zc / max(u_near_far.y * 0.25, 1.0));   // thin out far away
    float e = max(ed, en) * (1.0 - sky * (1.0 - ed)) * fade * u_strength;
    vec3 base = src.rgb;
    if (u_flat > 0.5) {
        // faces: near white, a hair darker as they turn away so planes still read; sky + ground white
        float facing = saturate(abs(nc.z));
        base = vec3(mix(0.90, 1.0, facing));
        if (sky > 0.5) base = vec3(1.0);
    }
    vec3 col = mix(base, u_edge_color, saturate(e));
    o_color = vec4(col, dot(col, vec3(0.299, 0.587, 0.114)));
}
