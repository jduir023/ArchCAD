// veg_mask.glsl - CP side of QB's grass-breakup mask (qb-rend-veg PROPOSE_TO_CP.md sec. 1).
// QB publishes frame.targets['veg_mask'] = {'tex': RGBA8, 'rect': (x0, y0, 1/w, 1/h) plan in}
// (R dirt, G dryness, B variation, A tall).  Same uniform names and maths as QB's
// veg_breakup.glsl; CP shaders include this file (never QB's, so CP compiles without QB).
// u_veg_mask_on = 0 (nothing published, or not the ground item) gives the neutral result.
#ifndef CP_VEG_MASK
#define CP_VEG_MASK
uniform sampler2D u_veg_mask;
uniform vec4 u_veg_mask_rect;
uniform float u_veg_mask_on;
vec4 cp_veg_mask(vec2 plan_xy) {
    if (u_veg_mask_on < 0.5) return vec4(0.0, 0.0, 0.5, 0.0);
    vec2 uv = (plan_xy - u_veg_mask_rect.xy) * u_veg_mask_rect.zw;
    if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) return vec4(0.0, 0.0, 0.5, 0.0);
    return texture(u_veg_mask, uv);
}
// ground albedo (linear): dirt -> soil, dry -> straw, small variation (QB veg_ground_tint)
vec3 cp_veg_ground_tint(vec3 albedo, vec4 m) {
    vec3 soil = vec3(0.20, 0.155, 0.10);
    vec3 straw = albedo * vec3(1.55, 1.22, 0.55);
    vec3 c = mix(albedo, straw, 0.85 * m.g);
    c *= 0.92 + 0.16 * m.b;
    return mix(c, soil, smoothstep(0.35, 0.8, m.r));
}
// tint multiplier for blades / cards: straw + variation, no soil (height goes to 0 there)
vec3 cp_veg_tint(vec3 tint, vec4 m) {
    return mix(tint, tint * vec3(1.55, 1.22, 0.55), 0.85 * m.g) * (0.92 + 0.16 * m.b);
}
// card / blade height multiplier: 0 on bare dirt, taller on unmowed edges (QB veg_grass_scale)
float cp_veg_grass_scale(vec4 m) {
    return (1.0 - smoothstep(0.45, 0.75, m.r)) * (0.82 + 0.36 * m.b) * (1.0 + 1.1 * m.a);
}
#endif
