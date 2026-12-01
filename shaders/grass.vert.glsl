// grass.vert - GPU-instanced real grass blades (7-vertex curved strip per blade).
// Per vertex: in_blade = (side -1/0/1, t 0 root .. 1 tip).
// Blades are built in plan space (Z up, ScatterSpec units) and emitted in the world (Quick, Y-up) frame.
// Per instance: in_ipos (root plan xyz, inches), in_iparam (yaw rad, height in, width in, bend 0..1),
//               in_itint (rgb tint multiplier, lod rank 0..1).
// LOD without popping: a blade is kept while rank < density(dist); near the cut it shrinks to zero
// height over u_lod_fade so it fades out instead of vanishing.  SHADOW_PASS: depth only.
#include "common.glsl"
in vec2 in_blade;
in vec3 in_ipos;
in vec4 in_iparam;
in vec4 in_itint;
uniform mat4 u_view_proj;
uniform mat4 u_prev_view_proj;
uniform mat4 u_cur_view_proj;
uniform vec3 u_cam_pos;
uniform float u_time;
uniform float u_prev_time;
uniform vec2 u_wind_dir;          // normalized, plan XY
uniform float u_wind_strength;    // 0..1
uniform float u_wind_gust_scale;  // inches per gust cell
uniform vec2 u_gust2;             // shared yard gust (cell inches, cells / s); (0, 0) = off
uniform vec2 u_lod_dist;          // (full density until, zero density at) inches
uniform float u_lod_min_density;  // density at u_lod_dist.y (before the card ring takes over)
uniform float u_lod_fade;         // rank band that fades (0.05)
out vec3 v_world;
out vec3 v_nrm;
out float v_t;
out vec3 v_tint;
out float v_view_dist;
out vec4 v_cur_clip;
out vec4 v_prev_clip;

float lod_density(float d) {
    float k = saturate((d - u_lod_dist.x) / max(u_lod_dist.y - u_lod_dist.x, 1.0));
    return mix(1.0, u_lod_min_density, k * k * (3.0 - 2.0 * k));
}
vec2 wind_offset(vec3 root, float t, float time) {
    float phase = dot(root.xy, u_wind_dir) * 0.045;
    float sway = sin(time * 1.7 + phase) * 0.6 + sin(time * 3.1 + phase * 2.3) * 0.25;
    float gust = value_noise(root.xy / u_wind_gust_scale - u_wind_dir * time * 0.8);
    float big = u_gust2.x > 0.0 ? value_noise(root.xy / u_gust2.x - u_wind_dir * time * u_gust2.y) : 0.0;
    float amt = u_wind_strength * (0.35 * sway + 1.1 * gust + 0.6 * big);
    return u_wind_dir * amt * t * t;     // more bend toward the tip
}
vec3 blade_point(vec3 root, float yaw, float h, float w, float bend, float side, float t, float time, out vec3 nrm) {
    vec2 fwd = vec2(cos(yaw), sin(yaw));
    vec2 rgt = vec2(-fwd.y, fwd.x);
    float width = w * (1.0 - t) * (1.0 - t * 0.15);     // taper to a point
    vec2 curve = fwd * bend * h * 0.45 * t * t;          // natural droop
    vec2 wind = wind_offset(root, t, time) * h;
    vec3 p = root + vec3(rgt * side * width * 0.5 + curve + wind, h * t * (1.0 - 0.25 * bend * t));
    // normal: across-blade x along-blade, then bent toward the sky for soft translucency
    vec3 along = normalize(vec3(fwd * bend * 0.9 * t + u_wind_dir * u_wind_strength * t, 1.0));
    vec3 n = normalize(cross(vec3(rgt, 0.0), along));
    nrm = normalize(mix(n, vec3(0, 0, 1), 0.35 + 0.3 * t));
    return p;
}
void main() {
    vec3 root = in_ipos;
    float dist = distance(zup_to_world(root), u_cam_pos);
    float dens = lod_density(dist);
    float keep = saturate((dens - in_itint.a) / u_lod_fade);   // 0 culled .. 1 full
    keep *= 1.0 - smoothstep(0.8 * u_lod_dist.y, u_lod_dist.y, dist);  // blades hand over to the ground texture
    float h = in_iparam.y * keep;
    float w = in_iparam.z * mix(1.0, 1.6, saturate(dist / u_lod_dist.y)) * step(1e-4, keep); // wider far blades fill gaps
    vec3 n;
    vec3 p = blade_point(root, in_iparam.x, h, w, in_iparam.w, in_blade.x, in_blade.y, u_time, n);
    vec3 n_prev;
    vec3 pp = blade_point(root, in_iparam.x, h, w, in_iparam.w, in_blade.x, in_blade.y, u_prev_time, n_prev);
    p = zup_to_world(p);
    pp = zup_to_world(pp);
    n = zup_to_world(n);
    v_world = p;
    v_nrm = n;
    v_t = in_blade.y;
    v_tint = in_itint.rgb;
    v_view_dist = dist;
    v_cur_clip = u_cur_view_proj * vec4(p, 1.0);
    v_prev_clip = u_prev_view_proj * vec4(pp, 1.0);
    gl_Position = u_view_proj * vec4(p, 1.0);
}
