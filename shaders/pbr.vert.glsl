// pbr.vert - opaque/glass mesh vertex stage. Vertex layout = scene3d STRIDE_F 14 floats:
// position 3, normal 3, uv 2 (inches/tile), tangent 3, binormal 3.  World = Quick frame (Y up), inches (errata E1).
in vec3 in_pos;
in vec3 in_nrm;
in vec2 in_uv;
in vec3 in_tan;
in vec3 in_bin;
uniform mat4 u_model;
uniform mat4 u_view;
uniform mat4 u_view_proj;        // jittered when TAA is on
uniform mat4 u_prev_view_proj;   // unjittered, previous frame
uniform mat4 u_cur_view_proj;    // unjittered, this frame
out vec3 v_world;
out vec3 v_nrm;
out vec2 v_uv;
out vec3 v_tan;
out vec3 v_bin;
out float v_view_dist;
out vec4 v_cur_clip;
out vec4 v_prev_clip;
void main() {
    vec4 w = u_model * vec4(in_pos, 1.0);
    mat3 nm = mat3(u_model);
    v_world = w.xyz;
    v_nrm = normalize(nm * in_nrm);
    v_tan = nm * in_tan;
    v_bin = nm * in_bin;
    v_uv = in_uv;
    v_view_dist = -(u_view * w).z;
    v_cur_clip = u_cur_view_proj * w;
    v_prev_clip = u_prev_view_proj * w;
    gl_Position = u_view_proj * w;
}
