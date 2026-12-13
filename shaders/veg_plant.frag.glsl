// veg_plant.frag - QB: plant shading.  Bark: lambert + small spec; leaves/fronds: alpha-
// tested atlas, wrapped diffuse + back-lit transmission (veg_leaf.glsl), CSM shadow, IBL
// irradiance x baked crown AO.  LOD hand-over: dithered v_fade (no blending, no sorting).
// Fog: CP's exp distance fog (u_fog_density/u_fog_color) like every opaque pass; the
// height fog / aerial perspective is added later by atmos_fog in post_hdr.
// MRT layout = pbr.frag (hdr, view normal + rough, velocity, spec weight).
#include "common.glsl"
#include "brdf.glsl"
#include "lights.glsl"
#include "csm.glsl"
#include "ibl.glsl"
#include "veg_leaf.glsl"
in vec3 v_world;
in vec3 v_nrm;
in vec2 v_uv;
in vec3 v_tint;
in float v_ao;
in float v_mat;
in float v_fade;
flat in int v_sp;
in float v_seed;
in float v_view_dist;
in vec4 v_cur_clip;
in vec4 v_prev_clip;
uniform vec3 u_cam_pos;
uniform mat4 u_view;
uniform sampler2D u_leaf_atlas;
uniform sampler2D u_bark;
uniform vec3 u_bark_tints[8];     // bark multiplier per mesh family (u_sp_leaf[sp].w), QB-15x13: one static array, no per-draw write
uniform float u_alpha_cut;
uniform float u_fog_density;
uniform vec3 u_fog_color;
layout(location = 0) out vec4 o_color;
layout(location = 1) out vec4 o_normal_rough;
layout(location = 2) out vec2 o_velocity;
layout(location = 3) out vec4 o_spec_weight;
void main() {
    if (v_fade < 0.999 && v_fade <= hash12(gl_FragCoord.xy)) discard;   // card side: 1 - hash (veg_card.frag)
    vec3 L = normalize(u_sun_dir);
    vec3 V = normalize(u_cam_pos - v_world);
    vec3 N = normalize(v_nrm);
    vec3 albedo;
    float rough;
    vec3 col;
    float sh;
    if (v_mat < 0.5) {
        if (!ZUP_FRONT_FACING) N = -N;
        albedo = srgb_to_linear(texture(u_bark, v_uv).rgb) * u_bark_tints[int(u_sp_leaf[v_sp].w + 0.5)];
        rough = 0.9;
        sh = csm_shadow(v_world, N, L, v_view_dist);
        col = brdf_direct(N, V, L, albedo, 0.0, rough, 0.3) * u_sun_color * sh;
        col += irradiance(N) * albedo * v_ao * u_ibl_intensity;
    } else {
        bool moss = v_mat > 3.5 && v_mat < 4.5;                  // Spanish moss: procedural strands
        bool fan = v_mat > 4.5;                                  // sabal fan blade (5, 6 dry): procedural
        vec4 tx = moss ? vec4(0.55, 0.57, 0.48, veg_moss_alpha(v_uv))
                : fan ? vec4(veg_fan_rgb(v_uv), veg_fan_alpha(v_uv)) : texture(u_leaf_atlas, v_uv);
        if (tx.a < u_alpha_cut) discard;
        albedo = srgb_to_linear(tx.rgb) * (moss ? vec3(1.0) : v_tint);
        if ((v_mat > 2.5 && v_mat < 3.5) || v_mat > 5.5) albedo *= vec3(1.55, 1.05, 0.42);   // dry fronds / fans
        // blooms on leaf cards (atlas leaf regions are 0.5 wide -> uv * 2 = cells per card)
        float bl = v_mat < 1.5 ? veg_bloom(v_uv * 2.0, v_sp, v_seed, saturate(v_ao * 1.6 - 0.4)) : 0.0;
        if (bl > 0.5) albedo = u_sp_bloom[v_sp] * (0.85 + 0.3 * veg_hash(floor(v_uv * 97.0)));
        if (v_mat > 1.5 && !ZUP_FRONT_FACING) N = -N;              // fronds are real strips
        rough = 0.7;
        sh = csm_shadow(v_world, N, L, v_view_dist);
        float wrap = saturate((dot(N, L) + 0.5) / 1.5);
        // thickness: species (u_sp_leaf[v_sp].x); petals thinner, moss strands mostly air
        float thick = u_sp_leaf[v_sp].x * (moss ? 0.4 : 1.0) * (bl > 0.5 ? 1.3 : 1.0);
        float tr = veg_transmission(N, V, L, thick);
        vec3 H = normalize(V + L);
        float spec = D_GGX(saturate(dot(N, H)), 0.35) * 0.03 * saturate(dot(N, L));
        // transmission is lit through the leaf: half the crown AO (light crosses the outer shell)
        col = (albedo * INV_PI * wrap * v_ao + veg_trans_color(albedo) * INV_PI * tr * (0.5 + 0.5 * v_ao)
               + spec * v_ao) * u_sun_color * sh;
        col += irradiance(N) * albedo * v_ao * u_ibl_intensity;
    }
    float fog = 1.0 - exp(-u_fog_density * v_view_dist);
    col = mix(col, u_fog_color, fog);
    o_color = vec4(col, 1.0);
    o_normal_rough = vec4(normalize(mat3(u_view) * N) * 0.5 + 0.5, rough);
    o_velocity = (v_cur_clip.xy / v_cur_clip.w - v_prev_clip.xy / v_prev_clip.w) * 0.5;
    o_spec_weight = vec4(0.0);
}
