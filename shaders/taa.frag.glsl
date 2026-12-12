// taa.frag - temporal AA resolve in HDR: reprojection by velocity, YCoCg neighbourhood clamp,
// luminance-weighted blend (reduces fireflies), history rejection off-screen.
// Static accumulation: while the camera and lighting hold still, pixels that do not move
// (|velocity| < u_static_px) skip the clamp and take u_static_blend (a running mean), so the
// jitter / GTAO-rotation noise converges instead of shimmering.  Moving pixels (wind) keep
// the clamp.  Save Image stills use the same rule, so they match the screen.
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_current;      // jittered HDR frame
uniform sampler2D u_history;      // previous resolved HDR
uniform sampler2D u_velocity;     // NDC delta * 0.5 (uv units)
uniform float u_blend;            // ~0.1 new frame weight
uniform int u_reset;
uniform float u_static_px;        // > 0: static accumulation on, velocity threshold in px
uniform float u_static_blend;     // running-mean weight of the new frame
out vec4 o_color;
vec3 rgb2ycocg(vec3 c) { return vec3(0.25 * c.r + 0.5 * c.g + 0.25 * c.b, 0.5 * c.r - 0.5 * c.b, -0.25 * c.r + 0.5 * c.g - 0.25 * c.b); }
vec3 ycocg2rgb(vec3 c) { return vec3(c.x + c.y - c.z, c.x + c.z, c.x - c.y - c.z); }
// task 8.6: every input is sanitised (NaN / Inf -> 0, negatives -> 0, <= HDR_MAX) and a
// non-finite history pixel is dropped (that pixel restarts from the current frame), so one
// bad pixel can never live on in the running mean or spread through the 3x3 clamp.
// UX1 (owner: glow while panning): the old pair was c / (1 + luma) and c / (1 - luma).  A tm() colour can have a
// channel above 1 (saturated blue), and the YCoCg clamp + mix in the moving-pixel path can leave a colour whose
// luma reaches 1, so itm() divided by ~1e-4 and wrote HDR_MAX; bloom then spread it into a glow that only showed
// while the camera moved.  Max-channel (Karis) pair: every tm() channel is < 1 and itm() is bounded.
float max3(vec3 c) { return max(c.r, max(c.g, c.b)); }
vec3 tm(vec3 c) { c = hdr_safe(c); return c / (1.0 + max3(c)); }
vec3 itm(vec3 c) { c = clamp(c, 0.0, 0.995); return hdr_safe(c / max(1.0 - max3(c), 5e-3)); }
void main() {
    vec2 ts = 1.0 / vec2(textureSize(u_current, 0));
    vec3 cur = tm(texture(u_current, v_uv).rgb);
    if (u_reset != 0) { o_color = vec4(itm(cur), 1.0); return; }
    vec3 mn = vec3(1e9), mx = vec3(-1e9), m1 = vec3(0.0), m2 = vec3(0.0);
    for (int y = -1; y <= 1; ++y)
        for (int x = -1; x <= 1; ++x) {
            vec3 s = rgb2ycocg(tm(texture(u_current, v_uv + vec2(x, y) * ts).rgb));
            mn = min(mn, s); mx = max(mx, s); m1 += s; m2 += s * s;
        }
    m1 /= 9.0;
    vec3 sigma = sqrt(max(m2 / 9.0 - m1 * m1, 0.0));
    mn = max(mn, m1 - 1.25 * sigma); mx = min(mx, m1 + 1.25 * sigma);
    vec2 vel = texture(u_velocity, v_uv).rg;
    vec2 huv = v_uv - vel;
    float blend = u_blend;
    if (any(lessThan(huv, vec2(0.0))) || any(greaterThan(huv, vec2(1.0)))) blend = 1.0;
    vec3 hraw = texture(u_history, huv).rgb;
    if (bad_v(hraw)) blend = 1.0;                       // non-finite history: reset this pixel
    vec3 hist = rgb2ycocg(tm(hraw));
    bool still_px = u_static_px > 0.0 && length(vel / ts) < u_static_px && blend < 1.0;
    if (still_px) {
        hist = ycocg2rgb(hist);
        blend = u_static_blend;
    } else {
        hist = ycocg2rgb(clamp(hist, mn, mx));
    }
    vec3 res = max(mix(hist, cur, blend), 0.0);         // the YCoCg clamp can leave gamut
    o_color = vec4(itm(res), 1.0);
}
