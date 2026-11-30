// ibl_env.frag - bake the environment (analytic sky or rotated HDRI) into an equirect RGBA16F map.
// moderngl cannot attach cube faces or write cube mips, so DennGL keeps the env, irradiance and
// prefiltered specular as Z-up equirect 2D maps (mipmapped env; prefilter = row atlas).
#include "common.glsl"
#include "sky_model.glsl"
in vec2 v_uv;
out vec4 o_color;
void main() {
    vec3 dir = equirect_to_dir(v_uv);
    o_color = vec4(min(sky_radiance(dir, false), vec3(64.0)), 1.0);
}
