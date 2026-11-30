// atmos_bloom_down.frag - QB: 13-tap (Jimenez 2014) downsample.  First level only: soft-knee
// threshold (u_threshold, u_knee) and a Karis luma weight against fireflies, so only
// practicals, the sun and hot speculars bloom - not lit stucco.
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_src;
uniform float u_threshold;       // 0 = pass through (lower levels)
uniform float u_knee;
out vec4 o_color;
vec3 tap(vec2 o) { return texture(u_src, v_uv + o).rgb; }
void main() {
    vec2 t = 1.0 / vec2(textureSize(u_src, 0));
    vec3 a = tap(t * vec2(-2, 2)), b = tap(t * vec2(0, 2)), c = tap(t * vec2(2, 2));
    vec3 d = tap(t * vec2(-2, 0)), e = tap(vec2(0.0)), f = tap(t * vec2(2, 0));
    vec3 g = tap(t * vec2(-2, -2)), h = tap(t * vec2(0, -2)), i = tap(t * vec2(2, -2));
    vec3 j = tap(t * vec2(-1, 1)), k = tap(t * vec2(1, 1)), l = tap(t * vec2(-1, -1)), m = tap(t * vec2(1, -1));
    vec3 c0 = e * 0.125 + (a + c + g + i) * 0.03125 + (b + d + f + h) * 0.0625 + (j + k + l + m) * 0.125;
    if (u_threshold > 0.0) {
        c0 /= 1.0 + luminance(c0) * 0.25;                       // Karis-style anti-firefly
        float br = max(c0.r, max(c0.g, c0.b));
        float rq = clamp(br - u_threshold + u_knee, 0.0, 2.0 * u_knee);
        rq = rq * rq / (4.0 * u_knee + 1e-4);
        c0 *= max(rq, br - u_threshold) / max(br, 1e-4);
    }
    o_color = vec4(min(c0, vec3(256.0)), 1.0);
}
