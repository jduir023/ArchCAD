// veg_wind.glsl - QB (qb-rend-veg): plant instancing + wind, shared by veg_plant.vert and
// veg_card.vert.  Plants are built in plan space (Z up, inches) and emitted in the world
// (Quick, Y-up) frame like CP's grass (common.glsl zup_to_world).
// Instance: i0 = (x, y, z, yaw), i1 = (scale, tint r, g, b), i2 = (class, seed, species, fade),
// i3 = (lean x, lean y, width mul, height mul) (QB-15x16: plan-radian lean vector, the top tilts
// along it; proportions per instance).  veg_xform is the one transform the near mesh, its shadow
// casters and the far card all use, so the LODs and the shadows agree.
// Wind (QB-15x5): trunk / crown bend (tip^2, length kept), per-instance phase AND frequency
// (seed; bigger plants sway slower), a travelling gust field (targets['wind'], the same one
// CP's grass can read, PROPOSE_TO_CP.md sec. 7), leaf flutter along the card normal and a
// wave running out along palm / cycad fronds.  Amplitudes per species (u_sp_wind), clamped.
#ifndef QB_VEG_WIND
#define QB_VEG_WIND
#define VEG_NSP 16
uniform vec2 u_wind_dir;          // normalized, plan XY
uniform float u_wind_strength;    // 0..1 (same feel as CP's grass: 0.35)
uniform vec2 u_gust;              // gust cell size (inches), gust travel (cells / s)
uniform vec4 u_sp_wind[VEG_NSP];  // per species: tip sway (in), flutter (in), sway rate (rad/s), frond wave
uniform float u_flutter_mul;      // 1 colour pass, 0 shadow casters (no flutter shimmer in the maps)
vec3 veg_rotate(vec3 n, float yaw) {
    float c = cos(yaw), s = sin(yaw);
    return vec3(c * n.x - s * n.y, s * n.x + c * n.y, n.z);
}
// Rotate q (plan, about the root) so +z tilts by |lean| toward lean's direction (Rodrigues).
vec3 veg_lean(vec3 q, vec2 lean) {
    float a = length(lean);
    if (a < 1e-5) return q;
    vec3 k = vec3(-lean.y, lean.x, 0.0) / a;
    float c = cos(a), s = sin(a);
    return q * c + cross(k, q) * s + k * dot(k, q) * (1.0 - c);
}
// Plan-space position of a unit-scale mesh vertex: proportions, scale, yaw, lean, root.
vec3 veg_xform(vec3 p, vec4 i0, float scale, vec4 i3) {
    vec3 q = p * vec3(i3.z, i3.z, i3.w) * scale;
    return veg_lean(veg_rotate(q, i0.w), i3.xy) + i0.xyz;
}
vec3 veg_xform_n(vec3 n, vec4 i0, vec4 i3) {
    vec3 m = n / max(vec3(i3.z, i3.z, i3.w), vec3(1e-3));
    return normalize(veg_lean(veg_rotate(m, i0.w), i3.xy));
}
vec4 veg_sp_wind(float sp) {
    return u_sp_wind[int(clamp(mod(sp, float(VEG_NSP)), 0.0, float(VEG_NSP - 1)) + 0.5)];
}
// Crown sway at the tip (w = 1) in inches along the wind, at unit instance scale.
float veg_sway(vec3 root, float sp, float seed, float scale, float t) {
    vec4 k = veg_sp_wind(sp);
    float rate = k.z * (0.85 + 0.3 * fract(seed * 7.31)) / sqrt(max(scale, 0.3));
    float phase = dot(root.xy, u_wind_dir) * 0.004 + seed * 6.2831;
    float sway = sin(t * rate + phase) * 0.6 + sin(t * rate * 2.3 + phase * 1.3) * 0.25;
    float gust = value_noise(root.xy / u_gust.x - u_wind_dir * t * u_gust.y);
    return clamp(u_wind_strength * (0.5 * sway + 0.9 * gust), -1.0, 1.0) * k.x;
}
// w: 0 at the root .. 1 at the tips; mat: 0 bark, 1 leaf card, 2 / 3 frond, 4 moss, 5 / 6 fan.
vec3 veg_wind(vec3 root, vec3 p, vec3 n, float w, float mat, float sp, float seed, float scale, float t) {
    vec4 k = veg_sp_wind(sp);
    float bend = veg_sway(root, sp, seed, scale, t) * w * w;
    vec3 d = vec3(u_wind_dir * bend, -0.12 * abs(bend) * w);
    if (mat > 0.5 && u_flutter_mul > 0.0) {
        float amp = k.y * w * (0.4 + u_wind_strength) * u_flutter_mul;
        float fl;
        if ((mat > 1.5 && mat < 3.5) || mat > 4.5) {   // fronds / fans: a wave running base -> tip
            float s = saturate((w - 0.6) / 0.4);
            fl = sin(t * (3.0 + k.w) - s * 5.0 + seed * 19.0 + dot(root.xy, vec2(0.011, 0.007))) * (0.3 + 0.7 * s);
        } else {                                    // leaves / moss: fast per-cluster flutter
            fl = sin(t * 6.3 + dot(p, vec3(0.071, 0.053, 0.091)) + seed * 19.0);
        }
        d += n * fl * amp;
    }
    return d;
}
#endif
