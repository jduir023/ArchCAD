// lawn_macro.glsl - CP round 5: low-frequency world-space variation of the mown lawn so the far
// lawn never shows a repeating stripe / tile pattern.  Sums of incommensurate long sines (periods
// ~110-700 ft, never aligned with the 42 in mow bands or the 5 ft texture repeat) so the CPU blade
// scatter (grass_scatter.lawn_macro) computes the very same values: blades and ground agree.
// pl = plan inches (world x, -z).  Returns (stripe warp in, stripe strength 0.3..1, hue 0..1, value).
#ifndef DENNGL_LAWN_MACRO
#define DENNGL_LAWN_MACRO
vec4 cp_lawn_macro(vec2 pl) {
    float x = pl.x, y = pl.y;
    float warp = 36.0 * sin(y / 530.0 + 0.6) + 18.0 * sin(y / 211.0 + x / 977.0 + 2.3);
    float k = clamp(0.62 + 0.5 * sin(x / 640.0 + 1.1) * sin(y / 415.0 + 0.4) + 0.25 * sin((x + y) / 287.0 + 2.7), 0.3, 1.0);
    float hue = clamp(0.5 + 0.32 * sin(x / 913.0 + y / 1290.0 + 0.9) + 0.22 * sin(x / 377.0 - y / 505.0 + 4.1), 0.0, 1.0);
    float val = 1.0 + 0.07 * sin(x / 611.0 - 1.7) * sin(y / 733.0 + 2.2) + 0.05 * sin((x - y) / 251.0 + 0.5);
    return vec4(warp, k, hue, val);
}
vec3 cp_lawn_macro_tint(vec4 m) {
    return mix(vec3(0.94, 1.0, 0.93), vec3(1.06, 1.0, 0.86), m.z) * m.w;
}
#endif
