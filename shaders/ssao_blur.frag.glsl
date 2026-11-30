// ssao_blur.frag - 4x4 depth-aware (bilateral) blur, upsampled to full res.
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_ao;
uniform sampler2D u_depth;
uniform mat4 u_inv_proj;
out float o_ao;
void main() {
    vec2 ts = 1.0 / vec2(textureSize(u_ao, 0));
    float zc = view_pos_from_depth(v_uv, texture(u_depth, v_uv).r, u_inv_proj).z;
    float sum = 0.0, wsum = 0.0;
    for (int y = -2; y < 2; ++y)
        for (int x = -2; x < 2; ++x) {
            vec2 uv = v_uv + (vec2(x, y) + 0.5) * ts;
            float z = view_pos_from_depth(uv, texture(u_depth, uv).r, u_inv_proj).z;
            float w = 1.0 / (1e-3 + abs(z - zc) * 0.25);
            sum += texture(u_ao, uv).r * w;
            wsum += w;
        }
    o_ao = sum / max(wsum, 1e-5);
}
