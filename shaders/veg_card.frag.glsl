// veg_card.frag - QB: impostor card shading (QB-15x16: two azimuth views blended) (pre-lit side view x sun/sky balance), dithered
// LOD fade.  Same MRT as pbr.frag.
#include "common.glsl"
#include "brdf.glsl"
#include "lights.glsl"
#include "csm.glsl"
#include "ibl.glsl"
#include "veg_leaf.glsl"
in vec3 v_world;
in vec2 v_uv;
in vec2 v_uv2;
in float v_vw;
in vec2 v_luv;
in vec3 v_tint;
in float v_fade;
flat in int v_sp;
in float v_seed;
in float v_view_dist;
in vec3 v_nrm;
in vec4 v_cur_clip;
in vec4 v_prev_clip;
uniform vec3 u_cam_pos;
uniform mat4 u_view;
uniform sampler2D u_impostors;
uniform float u_alpha_cut;
uniform float u_fog_density;
uniform vec3 u_fog_color;
#define IMP_GUTTER_TEXELS 4.0
layout(location = 0) out vec4 o_color;
layout(location = 1) out vec4 o_normal_rough;
layout(location = 2) out vec2 o_velocity;
layout(location = 3) out vec4 o_spec_weight;
void main() {
    // derivatives first, in uniform control flow (they are undefined after a non-uniform discard)
    vec2 dx = dFdx(v_uv), dy = dFdy(v_uv);
    // complementary to veg_plant.frag (mesh keeps hash < its fade, the card keeps hash >= 1 - fade):
    // across the hand-over band every pixel shows exactly one LOD, no see-through speckle
    if (v_fade < 0.999 && v_fade <= 1.0 - hash12(gl_FragCoord.xy)) discard;
    // QB-15x11: cap the sampling footprint at IMP_GUTTER_TEXELS (= veg_lib.meshes.IMPOSTOR_GUTTER) so a
    // far card's mip never reaches across the gutter into the neighbouring cell of the packed atlas
    vec2 tsz = vec2(textureSize(u_impostors, 0));
    float rho = max(length(dx * tsz), length(dy * tsz));
    float kf = rho > IMP_GUTTER_TEXELS ? IMP_GUTTER_TEXELS / rho : 1.0;
    // (v_uv stays IMPOSTOR_INSET px inside the cell, veg_card.vert: the capped tap stays off the neighbour)
    // QB-15x16: blend the two azimuth views either side of the camera (veg_card.vert); alpha is
    // blended before the cut, so the silhouette morphs from one view to the next without a pop
    vec4 ta = textureGrad(u_impostors, v_uv, dx * kf, dy * kf);
    vec4 tb = textureGrad(u_impostors, v_uv2, dx * kf, dy * kf);
    vec4 tx = mix(ta, tb, v_vw);
    if (tx.a < u_alpha_cut) discard;
    // the atlas's transparent texels are (0, 0, 0, 0): filtered rgb is alpha-weighted, so un-weight it
    // (no dark fringes / specks where a mip blends crown edge texels with empty ones)
    tx.rgb /= max(tx.a, 1e-3);
    vec3 N = normalize(v_nrm);
    vec3 L = normalize(u_sun_dir);
    // the bake already holds the crown's own shading (0.45 .. 1.0); rebalance it to this sun
    vec3 albedo = srgb_to_linear(tx.rgb) * v_tint * 1.35;
    // blooms at card scale: the cell spans the whole plant (~2 leaf cards across, 4 up)
    vec2 cu = vec2(v_luv.x * 2.0, v_luv.y * 4.0);
    if (veg_bloom(cu, v_sp, v_seed, smoothstep(0.2, 0.9, v_luv.y)) > 0.5) albedo = u_sp_bloom[v_sp];
    float sh = csm_shadow(v_world, WORLD_UP, L, v_view_dist);
    float wrap = saturate((dot(N, L) + 0.6) / 1.6);
    vec3 V = normalize(u_cam_pos - v_world);
    // same transmission as the near mesh at ~half weight: the card is the crown's outer shell
    float tr = veg_transmission(N, V, L, u_sp_leaf[v_sp].x) * 0.5;
    vec3 col = (albedo * wrap + veg_trans_color(albedo) * tr) * INV_PI * u_sun_color * sh
             + irradiance(N) * albedo * 0.8 * u_ibl_intensity;
    float fog = 1.0 - exp(-u_fog_density * v_view_dist);
    col = mix(col, u_fog_color, fog);
    o_color = vec4(col, 1.0);
    o_normal_rough = vec4(normalize(mat3(u_view) * N) * 0.5 + 0.5, 0.85);
    o_velocity = (v_cur_clip.xy / v_cur_clip.w - v_prev_clip.xy / v_prev_clip.w) * 0.5;
    o_spec_weight = vec4(0.0);
}
