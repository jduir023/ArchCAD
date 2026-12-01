// sky_model.glsl - analytic Preetham daylight sky (Z up) + sun disk, or HDRI (equirect).
// u_sky_mode: 0 = analytic (tied to set_hour through u_sun_dir), 1 = HDRI, 2 = HDRI tinted by analytic sun.
#ifndef DENNGL_SKY
#define DENNGL_SKY
#include "lights.glsl"
uniform int u_sky_mode;
uniform sampler2D u_hdri;           // RGB16F/32F equirect
uniform float u_hdri_rot;           // radians
uniform float u_hdri_intensity;
uniform float u_turbidity;          // 2 (clear) .. 10 (hazy)
uniform float u_sky_intensity;
uniform vec4 u_sky_zenith;         // r5 dusk: rgb multiplier at the zenith, w = strength (0 = off)
uniform vec4 u_sky_grey;           // r6 wet: overcast grade, rgb = grey tint (luminance-neutral), w = strength (0 = off)
// warm horizon blend, fed from sky_ibl.WARM_HORIZON_* (tiers.shader_defines); defaults match
#ifndef WARM_HORIZON_STRENGTH
#define WARM_HORIZON_STRENGTH 0.4
#endif
#ifndef WARM_HORIZON_BASE
#define WARM_HORIZON_BASE 0.7
#endif
#ifndef WARM_HORIZON_TOWARD
#define WARM_HORIZON_TOWARD 0.3
#endif
#ifndef WARM_HORIZON_FALLOFF
#define WARM_HORIZON_FALLOFF 0.1
#endif

vec3 perez(float theta, float gamma, vec3 A, vec3 B, vec3 C, vec3 D, vec3 E) {
    return (1.0 + A * exp(B / max(cos(theta), 0.01))) *
           (1.0 + C * exp(D * gamma) + E * cos(gamma) * cos(gamma));
}
vec3 xyY_to_rgb(vec3 c) {
    float Y = c.z;
    float X = c.x / max(c.y, 1e-4) * Y;
    float Z = (1.0 - c.x - c.y) / max(c.y, 1e-4) * Y;
    return mat3(3.2406, -0.9689, 0.0557, -1.5372, 1.8758, -0.2040, -0.4986, 0.0415, 1.0570) * vec3(X, Y, Z);
}
vec3 preetham(vec3 dir, vec3 sun, float T) {
    float theta = acos(clamp(dir.z, 0.001, 1.0));
    float theta_s = acos(clamp(sun.z, 0.0, 1.0));
    float gamma = acos(clamp(dot(dir, sun), -1.0, 1.0));
    vec3 A = vec3(-0.0193 * T - 0.2592, -0.0167 * T - 0.2608, 0.1787 * T - 1.4630);
    vec3 B = vec3(-0.0665 * T + 0.0008, -0.0950 * T + 0.0092, -0.3554 * T + 0.4275);
    vec3 C = vec3(-0.0004 * T + 0.2125, -0.0079 * T + 0.2102, -0.0227 * T + 5.3251);
    vec3 D = vec3(-0.0641 * T - 0.8989, -0.0441 * T - 1.6537, 0.1206 * T - 2.5771);
    vec3 E = vec3(-0.0033 * T + 0.0452, -0.0109 * T + 0.0529, -0.0670 * T + 0.3703);
    float ts = theta_s, ts2 = ts * ts, ts3 = ts2 * ts;
    float chi = (4.0 / 9.0 - T / 120.0) * (PI - 2.0 * ts);
    float Yz = ((4.0453 * T - 4.9710) * tan(chi) - 0.2155 * T + 2.4192) * 0.06;
    vec3 tv = vec3(T * T, T, 1.0);
    float xz = dot(tv, vec3(0.00166 * ts3 - 0.00375 * ts2 + 0.00209 * ts,
                            -0.02903 * ts3 + 0.06377 * ts2 - 0.03202 * ts + 0.00394,
                            0.11693 * ts3 - 0.21196 * ts2 + 0.06052 * ts + 0.25886));
    float yz = dot(tv, vec3(0.00275 * ts3 - 0.00610 * ts2 + 0.00317 * ts,
                            -0.04214 * ts3 + 0.08970 * ts2 - 0.04153 * ts + 0.00516,
                            0.15346 * ts3 - 0.26756 * ts2 + 0.06670 * ts + 0.26688));
    vec3 zen = vec3(xz, yz, Yz);
    vec3 num = perez(theta, gamma, A, B, C, D, E);
    vec3 den = perez(0.0, theta_s, A, B, C, D, E);
    vec3 xyY = zen * num / den;
    // Preetham's chromaticity fit drifts below the daylight locus toward the horizon (magenta:
    // the lavender band); measured clear skies sit on or just above it.  Clamp y up to the CIE
    // daylight locus y_D(x) (task 7.1).
    xyY.y = max(xyY.y, -3.0 * xyY.x * xyY.x + 2.87 * xyY.x - 0.275);
    return max(xyY_to_rgb(xyY), 0.0);
}
// Chromaticity (unit luminance) of direct sunlight after the air mass for elevation sine z:
// the same Kasten-Young air mass and per-channel optical depth as sky_ibl.sun_color(), computed
// here from u_sun_dir alone so the IBL bake key (sun_dir, turbidity) still covers the sky.
vec3 sun_tint(float z) {
    z = max(z, 0.0);
    float am = 1.0 / max(z + 0.15 * pow(93.885 - degrees(acos(min(z, 1.0))), -1.253), 1e-3);
    vec3 c = exp(-vec3(0.088, 0.176, 0.352) * min(am, 40.0));
    return c / max(luminance(c), 1e-4);
}
// Radiance seen along dir. with_sun adds the sun disk (background only, not IBL bake).
vec3 sky_radiance(vec3 dir_w, bool with_sun) {
    vec3 col;
    vec3 dir = world_to_zup(dir_w);          // Preetham below works with z = up
    vec3 sun = world_to_zup(safe_normalize(u_sun_dir, vec3(0.0, 1.0, 0.0)));
    if (u_sky_mode == 0) {
        vec3 d = dir;
        float below = 0.0;
        if (d.z < 0.0) { below = saturate(-d.z * 4.0); d.z = 0.001; d = safe_normalize(d, vec3(0.0, 0.0, 1.0)); }
        col = preetham(d, sun, u_turbidity) * u_sky_intensity;
        // Florida blue gradient: Preetham under-saturates the clear-sky blue; lift chroma up to
        // 60% from ~9 deg up, fading to none at the horizon (the old flat 1.3 lift amplified
        // the horizon's magenta drift into the lavender band)
        float up = smoothstep(0.0, 0.15, d.z);
        col = max(mix(vec3(luminance(col)), col, 1.0 + 0.6 * up), 0.0);
        // warm horizon: low paths are mostly aerosol (Mie) in-scatter of sunlight, which carries
        // the sun's air-mass colour; strongest toward the sun's azimuth, keeps the luminance
        vec2 sh = sun.xy / max(length(sun.xy), 1e-4);
        float toward = max(dot(d.xy / max(length(d.xy), 1e-4), sh), 0.0);
        float w = WARM_HORIZON_STRENGTH * exp(-max(d.z, 0.0) / max(WARM_HORIZON_FALLOFF, 1e-4))
                * (WARM_HORIZON_BASE + WARM_HORIZON_TOWARD * toward);
        col = mix(col, luminance(col) * sun_tint(sun.z), w);
        // ground bounce below the horizon: dim grey-green
        col = mix(col, vec3(0.06, 0.07, 0.05) * u_sky_intensity * 8.0 * max(sun.z, 0.05), below);
    } else {
        col = texture(u_hdri, dir_to_equirect(dir_w, u_hdri_rot)).rgb * u_hdri_intensity;
    }
    if (u_sky_zenith.w > 0.0 && !bad_f(u_sky_zenith.w) && !bad_f(u_sky_zenith.x + u_sky_zenith.y + u_sky_zenith.z)) {
        // r5 dusk: the sky deepens toward the zenith (background and IBL bake alike)
        float up = smoothstep(0.03, 0.85, max(dir.z, 0.0));
        col *= mix(vec3(1.0), clamp(u_sky_zenith.rgb, 0.0, 1.0), saturate(u_sky_zenith.w) * up);
    }
    float grey = 0.0;
    if (u_sky_grey.w > 0.0 && !bad_f(u_sky_grey.w) && !bad_f(u_sky_grey.x + u_sky_grey.y + u_sky_grey.z)) {
        // r6 wet: after rain the sky is a grey overcast (background and IBL bake alike): same
        // luminance, colour eased to a neutral grey, the gradient flattened a little toward the zenith
        grey = saturate(u_sky_grey.w);
        vec3 g = clamp(u_sky_grey.rgb, 0.0, 2.0);
        float l = max(luminance(col), 0.0);
        float flat_up = mix(1.0, 0.82 + 0.18 * smoothstep(0.0, 0.6, max(dir.z, 0.0)), grey);
        col = mix(col, vec3(l) * g / max(luminance(g), 1e-3), grey) * flat_up;
    }
    if (with_sun) {
        float cs = dot(dir, sun);
        float disk = smoothstep(0.99996, 0.99999, cs);
        col += u_sun_color * disk * 400.0 * (1.0 - grey);   // r6: hidden behind the overcast
    }
    return hdr_safe(col);
}
#endif
