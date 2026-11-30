// veg_breakup.glsl - QB: grass / lawn breakup mask lookup (include; CP's ground and grass
// shaders opt in, see PROPOSE_TO_CP.md).  Mask from veg_lib.breakup.MaskTexture, published
// as frame.targets['veg_mask'] = {'tex', 'rect'}: R dirt, G dryness, B variation, A tall.
#ifndef QB_VEG_BREAKUP
#define QB_VEG_BREAKUP
uniform sampler2D u_veg_mask;
uniform vec4 u_veg_mask_rect;     // (x0, y0, 1/width, 1/height) plan inches
uniform float u_veg_mask_on;      // 0 = no mask bound (neutral result)
vec4 veg_mask(vec2 plan_xy) {
    if (u_veg_mask_on < 0.5) return vec4(0.0, 0.0, 0.5, 0.0);
    vec2 uv = (plan_xy - u_veg_mask_rect.xy) * u_veg_mask_rect.zw;
    if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) return vec4(0.0, 0.0, 0.5, 0.0);
    return texture(u_veg_mask, uv);
}
// Lawn/ground albedo (linear): dirt -> sandy soil, dry -> straw, small hue variation.
vec3 veg_ground_tint(vec3 albedo, vec4 m) {
    vec3 soil = vec3(0.20, 0.155, 0.10);
    vec3 straw = albedo * vec3(1.55, 1.22, 0.55);
    vec3 c = mix(albedo, straw, 0.85 * m.g);
    c *= 0.92 + 0.16 * m.b;
    return mix(c, soil, smoothstep(0.35, 0.8, m.r));
}
// Blade height multiplier (0 on bare dirt, taller on unmowed edges).
float veg_grass_scale(vec4 m) {
    return (1.0 - smoothstep(0.45, 0.75, m.r)) * (0.82 + 0.36 * m.b) * (1.0 + 1.1 * m.a);
}
#endif
