// veg_wind.glsl - QB (qb-rend-veg): plant instancing + wind, shared by veg_plant.vert and
// veg_card.vert.  Plants are built in plan space (Z up, inches) and emitted in the world
// (Quick, Y-up) frame like CP's grass (common.glsl zup_to_world).
// Instance: i0 = (x, y, z, yaw), i1 = (scale, tint r, g, b), i2 = (species, seed, fade).
#ifndef QB_VEG_WIND
#define QB_VEG_WIND
uniform vec2 u_wind_dir;          // normalized, plan XY
uniform float u_wind_strength;    // 0..1 (same feel as CP's grass: 0.35)
uniform float u_sway_amp;         // inches of tip sway at full strength for this species
uniform float u_flutter;          // inches of leaf flutter
vec3 veg_instance(vec3 p, vec4 i0, float scale) {
    float c = cos(i0.w), s = sin(i0.w);
    vec3 q = vec3(c * p.x - s * p.y, s * p.x + c * p.y, p.z) * scale;
    return q + i0.xyz;
}
vec3 veg_rotate(vec3 n, float yaw) {
    float c = cos(yaw), s = sin(yaw);
    return vec3(c * n.x - s * n.y, s * n.x + c * n.y, n.z);
}
// w: 0 at the root .. 1 at the tips; leaf: 1 for cards/fronds (flutter), 0 bark.
vec3 veg_wind(vec3 root, vec3 p, vec3 n, float w, float leaf, float seed, float t) {
    float phase = dot(root.xy, u_wind_dir) * 0.004 + seed * 6.2831;
    float sway = sin(t * 0.9 + phase) * 0.6 + sin(t * 2.1 + phase * 1.3) * 0.25;
    float gust = value_noise(root.xy / 900.0 - u_wind_dir * t * 0.5);
    float bend = u_wind_strength * (0.5 * sway + 0.9 * gust) * w * w * u_sway_amp;
    vec3 d = vec3(u_wind_dir * bend, -0.12 * abs(bend) * w);
    float fl = sin(t * 6.3 + dot(p, vec3(0.071, 0.053, 0.091)) + seed * 19.0);
    d += n * fl * u_flutter * leaf * w * (0.4 + u_wind_strength);
    return d;
}
#endif
