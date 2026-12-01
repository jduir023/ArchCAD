// ssgi_blur.frag - 4x4 depth- and normal-aware blur of the half-res SSGI, upsampled to full res.
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_gi;
uniform sampler2D u_depth;
uniform sampler2D u_normal;
uniform mat4 u_inv_proj;
out vec4 o_gi;
void main() {
    vec2 ts = 1.0 / vec2(textureSize(u_gi, 0));
    float zc = view_pos_from_depth(v_uv, texture(u_depth, v_uv).r, u_inv_proj).z;
    vec3 nc = texture(u_normal, v_uv).xyz * 2.0 - 1.0;
    vec4 sum = vec4(0.0);
    float wsum = 0.0;
    for (int y = -2; y < 2; ++y)
        for (int x = -2; x < 2; ++x) {
            vec2 uv = v_uv + (vec2(x, y) + 0.5) * ts * 1.5;
            float z = view_pos_from_depth(uv, texture(u_depth, uv).r, u_inv_proj).z;
            vec3 n = texture(u_normal, uv).xyz * 2.0 - 1.0;
            float w = pow(saturate(dot(n, nc)), 8.0) / (1e-3 + abs(z - zc) * 0.25);
            vec4 g = texture(u_gi, uv);
            if (bad_f(w) || bad_v(g)) continue;         // task 8.6: skip non-finite taps
            sum += max(g, 0.0) * w;
            wsum += w;
        }
    o_gi = wsum > 1e-5 ? vec4(hdr_safe(sum.rgb / wsum), saturate(sum.a / wsum)) : vec4(0.0);
}
