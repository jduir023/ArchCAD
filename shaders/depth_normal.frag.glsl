// depth_normal.frag - prepass for SSAO: view-space normal (geometric) into RGBA8/RGB10A2.
#include "common.glsl"
in vec3 v_world;
in vec3 v_nrm;
in vec2 v_uv;
in vec3 v_tan;
in vec3 v_bin;
in float v_view_dist;
in vec4 v_cur_clip;
in vec4 v_prev_clip;
uniform mat4 u_view;
out vec4 o_normal;
void main() {
    vec3 n = normalize(v_nrm);
    if (!gl_FrontFacing) n = -n;
    o_normal = vec4(normalize(mat3(u_view) * n) * 0.5 + 0.5, 1.0);
}
