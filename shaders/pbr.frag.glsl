// pbr.frag - opaque metal/rough Cook-Torrance GGX: sun (CSM shadowed) + IBL + SSAO.
// MRT: 0 HDR radiance (RGBA16F), 1 view normal.xyz + roughness, 2 velocity (uv delta), 3 spec weight.
#include "common.glsl"
#include "brdf.glsl"
#include "lights.glsl"
#include "csm.glsl"
#include "material.glsl"
#include "ibl.glsl"
in vec3 v_world;
in vec3 v_nrm;
in vec2 v_uv;
in vec3 v_tan;
in vec3 v_bin;
in float v_view_dist;
in vec4 v_cur_clip;
in vec4 v_prev_clip;
uniform vec3 u_cam_pos;
uniform mat4 u_view;
uniform vec3 u_emissive;
uniform float u_opacity;
uniform sampler2D u_ssao;          // screen-space AO (1 = open); white texture when off
uniform vec2 u_screen;             // target size in px
uniform float u_fog_density;       // per inch
uniform vec3 u_fog_color;
uniform vec4 u_ground_fade;       // ground quad: (centre x, centre z, radius, on) - fades into the fog like Phase 1
layout(location = 0) out vec4 o_color;
layout(location = 1) out vec4 o_normal_rough;
layout(location = 2) out vec2 o_velocity;
layout(location = 3) out vec4 o_spec_weight;
void main() {
    vec3 V = normalize(u_cam_pos - v_world);
    vec3 Ng = normalize(v_nrm);
    if (!gl_FrontFacing) Ng = -Ng;      // CAD faces can be single-sided
    Surface s = sample_surface(v_uv, Ng, v_tan, v_bin, V);
    vec3 L = normalize(u_sun_dir);
    float sh = csm_shadow(v_world, Ng, L, v_view_dist);
    vec3 col = brdf_direct(s.N, V, L, s.albedo, s.metal, s.rough, s.spec) * u_sun_color * sh;
    float ssao = texture(u_ssao, gl_FragCoord.xy / u_screen).r;
    vec3 specw;
    col += ibl_ambient(v_world, s.N, V, s.albedo, s.metal, s.rough, s.spec, s.ao * ssao, specw);
    col += u_emissive;
    float fog = 1.0 - exp(-u_fog_density * v_view_dist);
    if (u_ground_fade.w > 0.5) {
        float r = length(v_world.xz - u_ground_fade.xy);
        fog = max(fog, smoothstep(0.45 * u_ground_fade.z, 0.95 * u_ground_fade.z, r));
    }
    col = mix(col, u_fog_color, fog);
    o_color = vec4(col, u_opacity);
    o_normal_rough = vec4(normalize(mat3(u_view) * s.N) * 0.5 + 0.5, s.rough);
    vec2 cur = v_cur_clip.xy / v_cur_clip.w, prev = v_prev_clip.xy / v_prev_clip.w;
    o_velocity = (cur - prev) * 0.5;
    o_spec_weight = vec4(specw * (1.0 - fog), s.metal);
}
