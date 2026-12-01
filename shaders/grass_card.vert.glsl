// grass_card.vert - the far grass-card ring (CP).  One camera-facing (yaw only) textured quad
// per instance, same per-instance layout as grass.vert (plan-space root, yaw/height/width/bend,
// tint + inside-the-blade-lawn flag).  Cards cross-fade in where blades fade out (u_ring.x .. u_ring.y) and fade out
// toward u_ring.w; the fragment shader dithers that fade so the two never double up.
#include "common.glsl"
#include "veg_mask.glsl"
in vec2 in_corner;            // (-1..1 across, 0..1 up)
in vec3 in_ipos;
in vec4 in_iparam;
in vec4 in_itint;
uniform mat4 u_view_proj;
uniform mat4 u_prev_view_proj;
uniform mat4 u_cur_view_proj;
uniform vec3 u_cam_pos;
uniform float u_time;
uniform vec2 u_wind_dir;
uniform float u_wind_strength;
uniform vec2 u_gust2;          // shared yard gust (cell inches, cells / s); (0, 0) = off
uniform vec4 u_ring;           // fade-in start, fade-in end, fade-out start, fade-out end (inches)
uniform vec2 u_card_size;      // (width, height) scale in inches
uniform vec2 u_outside_fade;   // fade-in range for cards outside the blade lawn (in_itint.a == 0)
out vec3 v_world;
out vec2 v_uv;
out vec3 v_tint;
out float v_fade;
out float v_seed;
out float v_view_dist;
out float v_far;
out vec4 v_cur_clip;
out vec4 v_prev_clip;
void main() {
    vec3 rootw = zup_to_world(in_ipos);
    float dist = distance(rootw, u_cam_pos);
    vec2 ring_in = mix(u_outside_fade, u_ring.xy, in_itint.a);   // a = 1 inside the blade lawn
    float fin = smoothstep(ring_in.x, ring_in.y, dist);
    float fout = 1.0 - smoothstep(u_ring.z, u_ring.w, dist);
    v_fade = fin * fout;
    // face the camera around the vertical axis
    vec2 to_cam = (u_cam_pos.xz - rootw.xz);
    to_cam /= max(length(to_cam), 1e-3);
    vec3 right = vec3(-to_cam.y, 0.0, to_cam.x);
    float w = u_card_size.x * (0.8 + 0.4 * in_iparam.z / 0.17);
    vec4 vm = cp_veg_mask(in_ipos.xy);                         // QB breakup (neutral when off)
    float h = u_card_size.y * in_iparam.y / 3.5 * step(1e-3, v_fade) * cp_veg_grass_scale(vm);
    float big = u_gust2.x > 0.0 ? value_noise(in_ipos.xy / u_gust2.x - u_wind_dir * u_time * u_gust2.y) : 0.0;
    float sway = sin(u_time * 1.7 + dot(in_ipos.xy, u_wind_dir) * 0.045) * u_wind_strength * 0.15 * h;
    sway += u_wind_strength * 0.6 * big * h;   // same big term as grass.vert; zero when u_gust2 is unset
    vec3 wind = vec3(u_wind_dir.x, 0.0, -u_wind_dir.y) * sway * in_corner.y * in_corner.y;
    vec3 p = rootw + right * in_corner.x * 0.5 * w + WORLD_UP * in_corner.y * h + wind;
    v_world = p;
    v_uv = vec2(in_corner.x * 0.5 + 0.5, in_corner.y);
    v_tint = cp_veg_tint(in_itint.rgb, vm);
    v_seed = in_iparam.x;
    v_view_dist = dist;
    v_far = smoothstep(u_ring.y, u_ring.w, dist);
    v_cur_clip = u_cur_view_proj * vec4(p, 1.0);
    v_prev_clip = u_prev_view_proj * vec4(p, 1.0);
    gl_Position = u_view_proj * vec4(p, 1.0);
}
