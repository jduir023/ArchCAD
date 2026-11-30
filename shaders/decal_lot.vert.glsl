// decal_lot.vert - QB: instanced decal quads (oil, crack, rust, dirt) on drive / walls.
// Instance: centre, half-axis u, half-axis v (plan inches, Z up), atlas cell, strength.
#include "common.glsl"
in vec2 in_corner;                 // -1..1
in vec3 in_c;
in vec3 in_u;
in vec3 in_v;
in vec2 in_cell_k;
uniform mat4 u_view_proj;
uniform vec3 u_cam_pos;
out vec2 v_uv;
out float v_cell;
out float v_k;
out float v_view_dist;
void main() {
    vec3 p = in_c + in_u * in_corner.x + in_v * in_corner.y;
    vec3 w = zup_to_world(p);
    v_uv = in_corner * 0.5 + 0.5;
    v_cell = in_cell_k.x;
    v_k = in_cell_k.y;
    v_view_dist = length(w - u_cam_pos);
    vec4 c = u_view_proj * vec4(w, 1.0);
    c.z -= 2e-5 * c.w;              // tiny depth bias toward the camera (no z-fight)
    gl_Position = c;
}
