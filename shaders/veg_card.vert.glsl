// veg_card.vert - QB: far-LOD impostor cards (one camera-facing quad per plant, yaw only),
// the distant treeline too.  Same instance layout as veg_plant.vert.  The card covers the
// impostor cell exactly (u_card_ext = veg_lib.meshes.impostor_extent per species).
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
uniform float u_cells;        // impostor cells in the atlas row (veg_lib.meshes.N_MESHES)
out vec3 v_world;
out vec2 v_uv;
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
    vec3 rootw = zup_to_world(in_i0.xyz);
    vec2 to_cam = u_cam_pos.xz - rootw.xz;
    to_cam /= max(length(to_cam), 1e-3);
    vec3 right = vec3(-to_cam.y, 0.0, to_cam.x);
    float flip = in_i2.y > 0.5 ? -1.0 : 1.0;
    // same crown sway as the near mesh (veg_wind.glsl), so the LOD hand-over does not jump
    float sway_c = veg_sway(in_i0.xyz, in_i2.z, in_i2.y, in_i1.x, u_time);
    float sway_p = veg_sway(in_i0.xyz, in_i2.z, in_i2.y, in_i1.x, u_prev_time);
    float t2 = in_corner.y * in_corner.y;
    vec3 base = rootw + right * in_corner.x * ext.x + vec3(0.0, in_corner.y * ext.y, 0.0);
    vec3 wd = zup_to_world(vec3(u_wind_dir, 0.0));
    vec3 pc = base + wd * sway_c * in_i1.x * t2;
    vec3 pp = base + wd * sway_p * in_i1.x * t2;
    v_world = pc;
    v_uv = vec2((float(sp) + 0.5 + 0.5 * in_corner.x * flip) / u_cells, in_corner.y);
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
