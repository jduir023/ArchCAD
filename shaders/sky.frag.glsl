// sky.frag - background sky where depth == 1 (drawn with depth test LEQUAL at z = 1).
#include "common.glsl"
#include "sky_model.glsl"
in vec2 v_uv;
uniform mat4 u_inv_view_proj;
uniform vec3 u_cam_pos;
uniform float u_fog_density;
uniform vec3 u_fog_color;
layout(location = 0) out vec4 o_color;
void main() {
    vec4 w = u_inv_view_proj * vec4(v_uv * 2.0 - 1.0, 1.0, 1.0);
    vec3 dir = safe_normalize(w.xyz / (abs(w.w) > 1e-12 ? w.w : 1e-12) - u_cam_pos, vec3(0.0, 1.0, 0.0));
    vec3 c = sky_radiance(dir, true);
    // horizon haze so the ground plane fog meets the sky without a seam
    c = mix(c, u_fog_color, saturate(1.0 - abs(dir.y) * 6.0) * saturate(u_fog_density * 4.0e4));
    o_color = vec4(hdr_safe(c), 1.0);
}
