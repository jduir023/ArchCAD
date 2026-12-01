// bloom_down.frag - 13-tap (Jimenez) downsample; u_threshold > 0 on the first level only.
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_src;
uniform float u_threshold;
out vec4 o_color;
void main() {
    vec2 t = 1.0 / vec2(textureSize(u_src, 0));
    vec3 a = texture(u_src, v_uv + t * vec2(-2, 2)).rgb, b = texture(u_src, v_uv + t * vec2(0, 2)).rgb;
    vec3 c = texture(u_src, v_uv + t * vec2(2, 2)).rgb, d = texture(u_src, v_uv + t * vec2(-2, 0)).rgb;
    vec3 e = texture(u_src, v_uv).rgb, f = texture(u_src, v_uv + t * vec2(2, 0)).rgb;
    vec3 g = texture(u_src, v_uv + t * vec2(-2, -2)).rgb, h = texture(u_src, v_uv + t * vec2(0, -2)).rgb;
    vec3 i = texture(u_src, v_uv + t * vec2(2, -2)).rgb, j = texture(u_src, v_uv + t * vec2(-1, 1)).rgb;
    vec3 k = texture(u_src, v_uv + t * vec2(1, 1)).rgb, l = texture(u_src, v_uv + t * vec2(-1, -1)).rgb;
    vec3 m = texture(u_src, v_uv + t * vec2(1, -1)).rgb;
    vec3 c0 = e * 0.125 + (a + c + g + i) * 0.03125 + (b + d + f + h) * 0.0625 + (j + k + l + m) * 0.125;
    if (u_threshold > 0.0) {
        float br = max(c0.r, max(c0.g, c0.b));
        c0 *= max(br - u_threshold, 0.0) / max(br, 1e-4);
    }
    o_color = vec4(min(hdr_safe(c0), vec3(256.0)), 1.0);
}
