// veg_card.vert - QB: far-LOD impostor cards (one camera-facing quad per plant, yaw only),
// the distant treeline too.  Same instance layout as veg_plant.vert.  The card covers the
// impostor cell exactly (u_card_ext = veg_lib.meshes.impostor_extent per mesh family, the crown
// bounds; u_card_uv = its aspect-fit cell in the packed atlas, QB-15x10).
#include "common.glsl"
#include "veg_wind.glsl"
#include "veg_leaf.glsl"
in vec2 in_corner;            // (-1..1 across, 0..1 up)
in vec4 in_i0;
in vec4 in_i1;
in vec4 in_i2;
uniform mat4 u_view_proj;
uniform mat4 u_cur_view_proj;
uniform mat4 u_prev_view_proj;
uniform vec3 u_cam_pos;
uniform float u_time;
uniform float u_prev_time;
uniform vec2 u_card_ext[8];   // (half width, height) inches at scale 1, per mesh family (impostor cell)
uniform vec4 u_card_uv[8];    // (u0, v0, u1, v1) per mesh family (veg_lib.meshes.impostor_uv)
uniform vec2 u_card_inset;    // QB-15x11: IMPOSTOR_INSET px / atlas size (keeps mip taps off the gutter)
out vec3 v_world;
out vec2 v_uv;
out vec2 v_luv;               // 0..1 across / up the cell (blooms)
out vec3 v_tint;
out float v_fade;
flat out int v_sp;
out float v_seed;
out float v_view_dist;
out vec3 v_nrm;
out vec4 v_cur_clip;
out vec4 v_prev_clip;
void main() {
    int spc = int(clamp(mod(in_i2.z, float(VEG_NSP)), 0.0, float(VEG_NSP - 1)) + 0.5);
    int sp = int(u_sp_leaf[spc].w + 0.5);          // impostor cell = the species' mesh family
    vec2 ext = u_card_ext[sp] * in_i1.x;
    // QB-15x11: the card samples its cell inset by u_card_inset on every side and shrinks by the
    // same fraction, so the px/in scale is unchanged and a mip-2 bilinear tap never reaches the
    // neighbouring cell across the 4 px gutter of the packed atlas
    vec4 r = u_card_uv[sp];
    vec2 fr = u_card_inset / max(r.zw - r.xy, vec2(1e-6));      // inset as a fraction of the cell
    vec3 rootw = zup_to_world(in_i0.xyz);
    vec2 to_cam = u_cam_pos.xz - rootw.xz;
    to_cam /= max(length(to_cam), 1e-3);
    vec3 right = vec3(-to_cam.y, 0.0, to_cam.x);
    float flip = in_i2.y > 0.5 ? -1.0 : 1.0;
    // same crown sway as the near mesh (veg_wind.glsl), so the LOD hand-over does not jump
    float sway_c = veg_sway(in_i0.xyz, in_i2.z, in_i2.y, in_i1.x, u_time);
    float sway_p = veg_sway(in_i0.xyz, in_i2.z, in_i2.y, in_i1.x, u_prev_time);
    float t2 = in_corner.y * in_corner.y;
    vec3 base = rootw + right * in_corner.x * ext.x * (1.0 - 2.0 * fr.x)
              + vec3(0.0, (fr.y + in_corner.y * (1.0 - 2.0 * fr.y)) * ext.y, 0.0);
    vec3 wd = zup_to_world(vec3(u_wind_dir, 0.0));
    vec3 pc = base + wd * sway_c * in_i1.x * t2;
    vec3 pp = base + wd * sway_p * in_i1.x * t2;
    v_world = pc;
    v_luv = vec2(0.5 + 0.5 * in_corner.x * flip, in_corner.y);
    v_uv = mix(r.xy + u_card_inset, r.zw - u_card_inset, v_luv);
    v_tint = in_i1.yzw;
    v_fade = in_i2.w;
    v_seed = in_i2.y;
    v_sp = spc;
    v_view_dist = distance(pc, u_cam_pos);
    v_nrm = normalize(vec3(to_cam.x, 0.0, to_cam.y) * 0.75 + right * in_corner.x * 0.45 + vec3(0.0, 0.45, 0.0));
    v_cur_clip = u_cur_view_proj * vec4(pc, 1.0);
    v_prev_clip = u_prev_view_proj * vec4(pp, 1.0);
    gl_Position = u_view_proj * vec4(pc, 1.0);
}
