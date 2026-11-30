// ibl_prefilter.frag - GGX prefiltered specular (split sum, N = V = R) for one roughness row
// of the prefilter atlas. The viewport selects the row; v_uv covers the row.
#include "common.glsl"
#include "brdf.glsl"
in vec2 v_uv;
uniform sampler2D u_env;          // mipmapped equirect
uniform float u_roughness;
uniform float u_env_width;        // texels across the env map (for the solid-angle lod)
uniform int u_samples;
out vec4 o_color;
void main() {
    vec3 N = equirect_to_dir(v_uv);
    if (u_roughness <= 0.001) { o_color = vec4(textureLod(u_env, v_uv, 0.0).rgb, 1.0); return; }
    vec3 sum = vec3(0.0);
    float w = 0.0;
    uint n = uint(u_samples);
    float sa_t = 4.0 * PI / (0.5 * u_env_width * u_env_width);
    for (uint i = 0u; i < n; ++i) {
        vec3 H = importance_sample_ggx(hammersley(i, n), N, u_roughness);
        vec3 L = normalize(2.0 * dot(N, H) * H - N);
        float NoL = dot(N, L);
        if (NoL > 0.0) {
            float a = u_roughness * u_roughness;
            float pdf = D_GGX(saturate(dot(N, H)), a) * 0.25 + 1e-4;
            float lod = 0.5 * log2((1.0 / (float(n) * pdf)) / sa_t) + 1.0;
            sum += textureLod(u_env, dir_to_equirect(L, 0.0), max(lod, 0.0)).rgb * NoL;
            w += NoL;
        }
    }
    o_color = vec4(sum / max(w, 1e-4), 1.0);
}
