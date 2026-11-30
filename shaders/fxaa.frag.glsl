// fxaa.frag - FXAA 3.11 style (quality preset ~12) on an sRGB LDR target with luma in alpha.
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_ldr;
uniform vec2 u_rcp_frame;
out vec4 o_color;
#define EDGE_MIN 0.0312
#define EDGE_MAX 0.125
#define SUBPIX 0.75
float L(vec2 uv) { return textureLod(u_ldr, uv, 0.0).a; }
void main() {
    vec2 uv = v_uv, r = u_rcp_frame;
    vec4 c = textureLod(u_ldr, uv, 0.0);
    float lm = c.a, ln = L(uv + vec2(0, r.y)), ls = L(uv - vec2(0, r.y));
    float le = L(uv + vec2(r.x, 0)), lw = L(uv - vec2(r.x, 0));
    float mx = max(max(ln, ls), max(max(le, lw), lm)), mn = min(min(ln, ls), min(min(le, lw), lm));
    float range = mx - mn;
    if (range < max(EDGE_MIN, mx * EDGE_MAX)) { o_color = vec4(c.rgb, 1.0); return; }
    float lne = L(uv + r), lsw = L(uv - r), lnw = L(uv + vec2(-r.x, r.y)), lse = L(uv + vec2(r.x, -r.y));
    float horz = abs(-2.0 * lw + lnw + lsw) + 2.0 * abs(-2.0 * lm + ln + ls) + abs(-2.0 * le + lne + lse);
    float vert = abs(-2.0 * ls + lsw + lse) + 2.0 * abs(-2.0 * lm + lw + le) + abs(-2.0 * ln + lnw + lne);
    bool is_h = horz >= vert;
    float l1 = is_h ? ls : lw, l2 = is_h ? ln : le;
    float g1 = abs(l1 - lm), g2 = abs(l2 - lm);
    float step_len = is_h ? r.y : r.x;
    float lavg;
    if (g1 >= g2) { step_len = -step_len; lavg = 0.5 * (l1 + lm); } else { lavg = 0.5 * (l2 + lm); }
    float grad = 0.25 * max(g1, g2);
    vec2 cuv = uv;
    if (is_h) cuv.y += step_len * 0.5; else cuv.x += step_len * 0.5;
    vec2 off = is_h ? vec2(r.x, 0) : vec2(0, r.y);
    vec2 p1 = cuv - off, p2 = cuv + off;
    float e1 = L(p1) - lavg, e2 = L(p2) - lavg;
    bool d1 = abs(e1) >= grad, d2 = abs(e2) >= grad;
    const float Q[8] = float[8](1.0, 1.0, 1.5, 2.0, 2.0, 4.0, 8.0, 8.0);
    for (int i = 0; i < 8 && !(d1 && d2); ++i) {
        if (!d1) { p1 -= off * Q[i]; e1 = L(p1) - lavg; d1 = abs(e1) >= grad; }
        if (!d2) { p2 += off * Q[i]; e2 = L(p2) - lavg; d2 = abs(e2) >= grad; }
    }
    float dist1 = is_h ? uv.x - p1.x : uv.y - p1.y;
    float dist2 = is_h ? p2.x - uv.x : p2.y - uv.y;
    bool near1 = dist1 < dist2;
    float dmin = min(dist1, dist2), span = dist1 + dist2;
    bool good = ((near1 ? e1 : e2) < 0.0) != (lm - lavg < 0.0);
    float edge_off = good ? 0.5 - dmin / span : 0.0;
    float sub = saturate(abs((2.0 * (ln + ls + le + lw) + lne + lnw + lse + lsw) / 12.0 - lm) / range);
    sub = smoothstep(0.0, 1.0, sub);
    float sub_off = sub * sub * SUBPIX;
    float fo = max(edge_off, sub_off);
    vec2 fuv = uv;
    if (is_h) fuv.y += fo * step_len; else fuv.x += fo * step_len;
    o_color = vec4(textureLod(u_ldr, fuv, 0.0).rgb, 1.0);
}
