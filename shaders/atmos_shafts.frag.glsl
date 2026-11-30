// atmos_shafts.frag - QB: screen-space sun shafts at quarter resolution (High/Ultra only).
// Occluder mask = sky pixels (depth == 1) weighted by closeness to the sun; radial march of
// SHAFT_SAMPLES taps toward the sun's screen position with exponential decay.  Cheap
// stand-in for froxel volumetrics (those cost 1.5-3 ms and do not fit the 3 ms budget).
#ifndef SHAFT_SAMPLES
#define SHAFT_SAMPLES 24
#endif
in vec2 v_uv;
uniform sampler2D u_depth;
uniform vec2 u_sun_uv;
uniform float u_sun_vis;          // 0..1: sun above the horizon and near the view
uniform float u_aspect;
out vec4 o_color;
float occ(vec2 uv) {
    if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) return 0.0;
    float sky = step(0.99999, texture(u_depth, uv).r);
    vec2 d = (uv - u_sun_uv) * vec2(u_aspect, 1.0);
    return sky * exp(-dot(d, d) * 9.0);
}
void main() {
    if (u_sun_vis <= 0.0) { o_color = vec4(0.0); return; }
    vec2 delta = (u_sun_uv - v_uv) / float(SHAFT_SAMPLES) * 0.85;
    vec2 uv = v_uv;
    float decay = 1.0, acc = 0.0;
    for (int i = 0; i < SHAFT_SAMPLES; ++i) {
        uv += delta;
        acc += occ(uv) * decay;
        decay *= 0.955;
    }
    o_color = vec4(acc / float(SHAFT_SAMPLES) * u_sun_vis, 0.0, 0.0, 1.0);
}
