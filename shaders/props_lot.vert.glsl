// props_lot.vert - QB: static lot props (one VBO, plan inches, Z up -> Quick world).
#include "common.glsl"
in vec3 in_pos;
in vec3 in_nrm;
in vec3 in_col;
in vec2 in_rm;
in vec4 in_wet;                    // QB-15x15: (wet_k, pool) = pbr_materials WET_KIND / WET_POOL, film on, gloss share
uniform mat4 u_view_proj;
uniform mat4 u_cur_view_proj;
uniform mat4 u_prev_view_proj;
uniform vec3 u_cam_pos;
out vec3 v_world;
out vec3 v_nrm;
out vec3 v_col;
out vec2 v_rm;
out vec4 v_wet;
out float v_view_dist;
out vec4 v_cur_clip;
out vec4 v_prev_clip;
void main() {
    vec3 w = zup_to_world(in_pos);
    v_world = w;
    v_nrm = zup_to_world(in_nrm);
    v_col = in_col;
    v_rm = in_rm;
    v_wet = in_wet;
    v_view_dist = length(w - u_cam_pos);
    v_cur_clip = u_cur_view_proj * vec4(w, 1.0);
    v_prev_clip = u_prev_view_proj * vec4(w, 1.0);
    gl_Position = u_view_proj * vec4(w, 1.0);
}
