// veg_plant.vert - QB: instanced near-LOD plants (shade tree, palm, shrub) with wind.
// Vertex: in_pos/in_nrm/in_uv (plan space, unit scale), in_attr = (wind w, ao, material).
// SHADOW_PASS: depth only (for CP's cascades, see PROPOSE_TO_CP.md).
#include "common.glsl"
#include "veg_wind.glsl"
in vec3 in_pos;
in vec3 in_nrm;
in vec2 in_uv;
in vec3 in_attr;
in vec4 in_i0;
in vec4 in_i1;
in vec4 in_i2;
in vec4 in_i3;                 // QB-15x16 (lean x, lean y, width mul, height mul)
uniform mat4 u_view_proj;
uniform mat4 u_cur_view_proj;
uniform mat4 u_prev_view_proj;
uniform vec3 u_cam_pos;
uniform float u_time;
uniform float u_prev_time;
out vec3 v_world;
out vec3 v_nrm;
out vec2 v_uv;
out vec3 v_tint;
out float v_ao;
out float v_mat;
out float v_fade;
flat out int v_sp;
out float v_seed;
out float v_view_dist;
out vec4 v_cur_clip;
out vec4 v_prev_clip;
void main() {
    float scale = in_i1.x;
    float sh = scale * in_i3.w;                 // sway follows the instance's height
    vec3 p = veg_xform(in_pos, in_i0, scale, in_i3);
    vec3 n = veg_xform_n(in_nrm, in_i0, in_i3);
    vec3 pc = p + veg_wind(in_i0.xyz, p, n, in_attr.x, in_attr.z, in_i2.z, in_i2.y, sh, u_time) * sh;
    vec3 pp = p + veg_wind(in_i0.xyz, p, n, in_attr.x, in_attr.z, in_i2.z, in_i2.y, sh, u_prev_time) * sh;
    vec3 wc = zup_to_world(pc);
    v_world = wc;
    v_nrm = zup_to_world(n);
    v_uv = in_uv;
    v_tint = in_i1.yzw;
    v_ao = in_attr.y;
    v_mat = in_attr.z;
    v_fade = in_i2.w;
    v_seed = in_i2.y;
    v_sp = int(clamp(mod(in_i2.z, float(VEG_NSP)), 0.0, float(VEG_NSP - 1)) + 0.5);
    v_view_dist = distance(wc, u_cam_pos);
    v_cur_clip = u_cur_view_proj * vec4(wc, 1.0);
    v_prev_clip = u_prev_view_proj * vec4(zup_to_world(pp), 1.0);
    gl_Position = u_view_proj * vec4(wc, 1.0);
}
