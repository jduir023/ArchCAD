// ibl_irradiance.frag - cosine-weighted convolution of the equirect env into a small equirect map.
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_env;
uniform float u_env_lod;
out vec4 o_color;
void main() {
    vec3 N = equirect_to_dir(v_uv);
    vec3 up = abs(N.z) < 0.999 ? vec3(0, 0, 1) : vec3(1, 0, 0);
    vec3 T = normalize(cross(up, N)), B = cross(N, T);
    vec3 sum = vec3(0.0);
    float n = 0.0;
    const float st = 0.1;
    for (float phi = 0.0; phi < 2.0 * PI; phi += st * 2.0)
        for (float th = 0.0; th < 0.5 * PI; th += st) {
            vec3 t = vec3(sin(th) * cos(phi), sin(th) * sin(phi), cos(th));
            vec3 d = T * t.x + B * t.y + N * t.z;
            sum += textureLod(u_env, dir_to_equirect(d, 0.0), u_env_lod).rgb * cos(th) * sin(th);
            n += 1.0;
        }
    o_color = vec4(PI * sum / n, 1.0);
}
