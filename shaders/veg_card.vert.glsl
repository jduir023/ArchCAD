// veg_card.vert - QB: far-LOD impostor cards (one camera-facing quad per plant), the distant
// treeline too.  Same instance layout as veg_plant.vert.  The card covers the impostor cell
// exactly (u_card_ext = veg_lib.meshes.impostor_extent per mesh family, the crown bounds;
// u_card_uv = its aspect-fit cell in the packed atlas, QB-15x10).
// QB-15x16: the card shows the instance as its near mesh does: the two baked azimuth views
// (meshes.IMPOSTOR_VIEWS, u_card_step apart in u) either side of the camera's direction in the
// plant's own frame (its yaw) are blended (v_vw), the card is sized by the instance's scale x
// (width mul, height mul), tilted by its lean about the root (veg_lean, as veg_xform), sways
// with its height, and takes its tint (hue / age) like the mesh.
#include "common.glsl"
#include "veg_wind.glsl"
#include "veg_leaf.glsl"
#define VEG_VIEWS 8
in vec2 in_corner;            // (-1..1 across, 0..1 up)
in vec4 in_i0;
in vec4 in_i1;
in vec4 in_i2;
in vec4 in_i3;
uniform mat4 u_view_proj;
uniform mat4 u_cur_view_proj;
uniform mat4 u_prev_view_proj;
uniform vec3 u_cam_pos;
uniform float u_time;
uniform float u_prev_time;
uniform vec2 u_card_ext[8];   // (half width, height) inches at scale 1, per mesh family (impostor cell)
uniform vec4 u_card_uv[8];    // (u0, v0, u1, v1) of view 0 per mesh family (veg_lib.meshes.impostor_uv)
uniform float u_card_step[8]; // u from one view's cell to the next (veg_lib.meshes.impostor_step_u)
uniform vec2 u_card_inset;    // QB-15x11: IMPOSTOR_INSET px / atlas size (keeps mip taps off the gutter)
out vec3 v_world;
out vec2 v_uv;
out vec2 v_uv2;               // the next view's cell
out float v_vw;               // blend toward v_uv2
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
    vec2 ext = u_card_ext[sp] * in_i1.x * in_i3.zw;
    float sh = in_i1.x * in_i3.w;
    // QB-15x11: the card samples its cell inset by u_card_inset on every side and shrinks by the
    // same fraction, so the px/in scale is unchanged and a mip-2 bilinear tap never reaches the
    // neighbouring cell across the 4 px gutter of the packed atlas
    vec4 r = u_card_uv[sp];
    vec2 fr = u_card_inset / max(r.zw - r.xy, vec2(1e-6));      // inset as a fraction of the cell
    // camera direction from the root, plan space; the viewer's right is (-c.y, c.x)
    vec3 camp = world_to_zup(u_cam_pos);
    vec2 c = camp.xy - in_i0.xy;
    c /= max(length(c), 1e-3);
    vec3 right = vec3(-c.y, c.x, 0.0);
    // view: the camera direction in the plant's frame (yaw undone); view k sees it from rot(2 pi k / V)(0, -1)
    vec2 cl = veg_rotate(vec3(c, 0.0), -in_i0.w).xy;
    float f = mod((atan(cl.y, cl.x) + 0.5 * PI) / (2.0 * PI) * float(VEG_VIEWS), float(VEG_VIEWS));
    float k0 = floor(f);
    v_vw = f - k0;
    float k1 = mod(k0 + 1.0, float(VEG_VIEWS));
    float st = u_card_step[sp];
    // same crown sway as the near mesh (veg_wind.glsl, height-scaled), so the hand-over does not jump
    float sway_c = veg_sway(in_i0.xyz, in_i2.z, in_i2.y, sh, u_time);
    float sway_p = veg_sway(in_i0.xyz, in_i2.z, in_i2.y, sh, u_prev_time);
    float t2 = in_corner.y * in_corner.y;
    vec3 o = right * in_corner.x * ext.x * (1.0 - 2.0 * fr.x)
           + vec3(0.0, 0.0, (fr.y + in_corner.y * (1.0 - 2.0 * fr.y)) * ext.y);
    vec3 base = in_i0.xyz + veg_lean(o, in_i3.xy);
    vec3 wd = vec3(u_wind_dir, 0.0);
    vec3 pc = zup_to_world(base + wd * sway_c * sh * t2);
    vec3 pp = zup_to_world(base + wd * sway_p * sh * t2);
    v_world = pc;
    v_luv = vec2(0.5 + 0.5 * in_corner.x, in_corner.y);
    vec4 ra = r + vec4(st * k0, 0.0, st * k0, 0.0);
    vec4 rb = r + vec4(st * k1, 0.0, st * k1, 0.0);
    v_uv = mix(ra.xy + u_card_inset, ra.zw - u_card_inset, v_luv);
    v_uv2 = mix(rb.xy + u_card_inset, rb.zw - u_card_inset, v_luv);
    v_tint = in_i1.yzw;
    v_fade = in_i2.w;
    v_seed = in_i2.y;
    v_sp = spc;
    v_view_dist = distance(pc, u_cam_pos);
    vec3 cw = zup_to_world(vec3(c, 0.0)), rw = zup_to_world(right);
    v_nrm = normalize(cw * 0.75 + rw * in_corner.x * 0.45 + vec3(0.0, 0.45, 0.0));
    v_cur_clip = u_cur_view_proj * vec4(pc, 1.0);
    v_prev_clip = u_prev_view_proj * vec4(pp, 1.0);
    gl_Position = u_view_proj * vec4(pc, 1.0);
}
