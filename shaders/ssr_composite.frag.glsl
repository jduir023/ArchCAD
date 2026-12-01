// ssr_composite.frag - replace the IBL/probe specular with SSR where it hit:
// color += spec_weight * (ssr - env) * confidence.
#include "common.glsl"
#include "brdf.glsl"
#include "ibl.glsl"
in vec2 v_uv;
uniform sampler2D u_color;
uniform sampler2D u_ssr;
uniform sampler2D u_spec_weight;
uniform sampler2D u_normal_rough;
uniform sampler2D u_depth;
uniform mat4 u_inv_proj;
uniform mat4 u_inv_view;
out vec4 o_color;
void main() {
    vec4 c = texture(u_color, v_uv);
    vec4 s = texture(u_ssr, v_uv);
    if (s.a <= 0.001) { o_color = c; return; }
    vec4 nr = texture(u_normal_rough, v_uv);
    vec3 P = view_pos_from_depth(v_uv, texture(u_depth, v_uv).r, u_inv_proj);
    vec3 Nv = normalize(nr.xyz * 2.0 - 1.0);
    vec3 Rw = normalize(mat3(u_inv_view) * reflect(normalize(P), Nv));
    vec3 env = env_prefilter(Rw, nr.a) * u_ibl_intensity;
    vec3 w = texture(u_spec_weight, v_uv).rgb;
    vec3 add = w * (hdr_safe(s.rgb) - env) * unit_safe(s.a, 0.0);
    o_color = vec4(hdr_safe(c.rgb + (bad_v(add) ? vec3(0.0) : add)), c.a);
}
