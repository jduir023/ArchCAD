// csm.glsl - cascaded shadow map lookup: cascade select by view depth, normal-offset bias,
// PCF (3x3 / 5x5) and PCSS-lite (blocker search + variable kernel) at Ultra.
// Defines: SHADOW_PCF_TAPS (3 or 5), SHADOW_PCSS (0/1), MAX_CASCADES (4).
#ifndef DENNGL_CSM
#define DENNGL_CSM
#ifndef MAX_CASCADES
#define MAX_CASCADES 4
#endif
#ifndef SHADOW_PCF_TAPS
#define SHADOW_PCF_TAPS 5
#endif
#ifndef SHADOW_PCSS
#define SHADOW_PCSS 0
#endif
uniform sampler2DShadow u_shadow;           // depth atlas, compare mode on
uniform sampler2D u_shadow_raw;             // same texture via a sampler object without compare
uniform vec4 u_cascade_rect[MAX_CASCADES];  // atlas offset.xy, scale.xy per cascade
uniform mat4 u_cascade_vp[MAX_CASCADES];
uniform float u_cascade_far[MAX_CASCADES];  // view-space distance (inches) where each cascade ends
uniform int u_cascades;
uniform float u_shadow_texel[MAX_CASCADES]; // world inches per shadow texel per cascade
uniform float u_shadow_strength;            // 0 = shadows off

int csm_cascade(float view_dist) {
    for (int i = 0; i < MAX_CASCADES; ++i)
        if (i < u_cascades && view_dist < u_cascade_far[i]) return i;
    return -1;
}

vec2 csm_atlas(int c, vec2 uv) {
    vec2 ts = 1.0 / vec2(textureSize(u_shadow, 0).xy);
    vec4 r = u_cascade_rect[c];
    return r.xy + clamp(uv * r.zw, ts * 2.0, r.zw - ts * 2.0);
}
float csm_pcf(int c, vec3 p, float radius_texels) {
    vec2 ts = 1.0 / vec2(textureSize(u_shadow, 0).xy);
    float sum = 0.0, n = 0.0;
    const int R = SHADOW_PCF_TAPS / 2;
    for (int y = -R; y <= R; ++y)
        for (int x = -R; x <= R; ++x) {
            vec2 o = vec2(x, y) * ts * radius_texels / float(max(R, 1));
            sum += texture(u_shadow, vec3(csm_atlas(c, p.xy) + o, p.z));
            n += 1.0;
        }
    return sum / n;
}

float csm_pcss_radius(int c, vec3 p) {
    vec2 ts = 1.0 / vec2(textureSize(u_shadow_raw, 0).xy);
    vec2 base = csm_atlas(c, p.xy);
    float blockers = 0.0, nb = 0.0;
    for (int y = -2; y <= 2; ++y)
        for (int x = -2; x <= 2; ++x) {
            float d = texture(u_shadow_raw, base + vec2(x, y) * ts * 3.0).r;
            if (d < p.z) { blockers += d; nb += 1.0; }
        }
    if (nb < 0.5) return 1.0;
    float avg = blockers / nb;
    return clamp((p.z - avg) * 400.0, 1.0, 6.0);   // light-size heuristic, tuned on goldens
}

// world_pos/normal in model inches; view_dist = distance along the camera forward axis.
float csm_shadow(vec3 world_pos, vec3 N, vec3 L, float view_dist) {
    if (u_shadow_strength <= 0.0) return 1.0;
    int c = csm_cascade(view_dist);
    if (c < 0) return 1.0;
    float NoL = saturate(dot(N, L));
    // normal-offset bias: push along the normal by ~1.5 texels, more at grazing light
    vec3 wp = world_pos + N * u_shadow_texel[c] * (1.5 + 2.0 * (1.0 - NoL));
    vec4 lp = u_cascade_vp[c] * vec4(wp, 1.0);
    vec3 p = lp.xyz / lp.w * 0.5 + 0.5;
    if (any(lessThan(p.xy, vec2(0.0))) || any(greaterThan(p.xy, vec2(1.0))) || p.z >= 1.0) return 1.0;
    p.z -= 0.0005;
    float r = 1.0;
#if SHADOW_PCSS
    r = csm_pcss_radius(c, p);
#endif
    float s = csm_pcf(c, p, r);
    // fade out the last cascade's far edge so the shadow end does not pop
    float fade = saturate((u_cascade_far[u_cascades - 1] - view_dist) / (0.1 * u_cascade_far[u_cascades - 1]));
    s = mix(1.0, s, fade);
    return mix(1.0, s, u_shadow_strength);
}
#endif
