// props_lot.frag - QB: lot props, CP's BRDF + CSM + IBL ambient, CP's exp fog, MRT like pbr.frag.
#include "common.glsl"
#include "brdf.glsl"
#include "lights.glsl"
#include "csm.glsl"
#include "ibl.glsl"
in vec3 v_world;
in vec3 v_nrm;
in vec3 v_col;
in vec2 v_rm;
in float v_view_dist;
in vec4 v_cur_clip;
in vec4 v_prev_clip;
uniform vec3 u_cam_pos;
uniform mat4 u_view;
uniform float u_fog_density;
uniform vec3 u_fog_color;
layout(location = 0) out vec4 o_color;
layout(location = 1) out vec4 o_normal_rough;
layout(location = 2) out vec2 o_velocity;
layout(location = 3) out vec4 o_spec_weight;
void main() {
    vec3 N = normalize(v_nrm);
    vec3 V = normalize(u_cam_pos - v_world);
    if (dot(N, V) < 0.0) N = -N;                       // wires / dish shell are two-sided
    vec3 L = normalize(u_sun_dir);
    float rough = clamp(v_rm.x, 0.05, 1.0), metal = v_rm.y;
    float sh = csm_shadow(v_world, N, L, v_view_dist);
    vec3 col = brdf_direct(N, V, L, v_col, metal, rough, 0.5) * u_sun_color * sh;
    vec3 specw;
    col += ibl_ambient(v_world, N, V, v_col, metal, rough, 0.5, 1.0, specw);
    float fog = 1.0 - exp(-u_fog_density * v_view_dist);
    col = mix(col, u_fog_color, fog);
    o_color = vec4(col, 1.0);
    o_normal_rough = vec4(normalize(mat3(u_view) * N) * 0.5 + 0.5, rough);
    o_velocity = (v_cur_clip.xy / v_cur_clip.w - v_prev_clip.xy / v_prev_clip.w) * 0.5;
    o_spec_weight = vec4(specw * (1.0 - fog), metal);
}
