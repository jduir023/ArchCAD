// horizon.glsl - CP r10: the far field behind the ground plane (background sky pass only: not the IBL
// bake, the puddle / film reflections or the fog colour).  A ring of distant tree lines and low hills
// drawn as silhouettes (elevation sin vs azimuth): a hazy far ridge, a mid tree line and a near tree line
// with crowns and open-field gaps.  Each is lit by the sky dome + the low sun and blended toward the sky
// behind it by its distance (aerial perspective: transmittance exp(-haze x miles)), so the day reads
// blue-grey, dusk dark against the glow and the wet overcast faint.  u_horizon = (strength 0..1, haze
// per mile, height scale, seed); strength 0 = off.  Procedural (no textures), a few hashes per pixel of
// the thin band only.
#ifndef DENNGL_HORIZON
#define DENNGL_HORIZON
uniform vec4 u_horizon;
#ifndef HORIZON_FOLIAGE
#define HORIZON_FOLIAGE vec3(0.040, 0.056, 0.026)   // linear canopy albedo (live oak / slash pine)
#endif
#ifndef HORIZON_RIDGE
#define HORIZON_RIDGE vec3(0.048, 0.058, 0.040)     // far ridge: woods + fields averaged
#endif
#ifndef HORIZON_MILES
#define HORIZON_MILES vec3(0.8, 2.5, 7.0)           // near tree line, mid tree line, far ridge
#endif
#ifndef HORIZON_TOP
#define HORIZON_TOP 0.03                             // nothing above this elevation (sin) x height scale
#endif
#ifndef HORIZON_FOG_EASE
#define HORIZON_FOG_EASE 0.7                         // share of sky.frag's horizon haze line taken off the ring
#endif
#ifndef HORIZON_MIST
#define HORIZON_MIST 0.45                            // ground haze at the tree bases: share of the sky blended in at the foot
#endif
#ifndef HORIZON_FOOT
#define HORIZON_FOOT vec2(-0.024, -0.006)            // below the horizon the far field fades back into the haze
#endif

float hz_hash(float n, float seed) {
    uint x = uint(mod(n, 65536.0)) * 747796405u + uint(seed * 977.0) * 2891336453u + 1u;
    x ^= x >> 16u; x *= 0x7feb352du; x ^= x >> 15u; x *= 0x846ca68bu; x ^= x >> 16u;
    return float(x) * (1.0 / 4294967295.0);
}
// periodic value noise: x in cells, n cells around the ring (no seam at the azimuth wrap)
float hz_noise(float x, float n, float seed) {
    float i = floor(x), f = x - i;
    float a = hz_hash(mod(i, n), seed), b = hz_hash(mod(i + 1.0, n), seed);
    return mix(a, b, f * f * (3.0 - 2.0 * f));
}
float hz_far(float u, float seed) {
    float h = 0.55 * hz_noise(u * 9.0, 9.0, seed) + 0.30 * hz_noise(u * 23.0, 23.0, seed + 1.0)
            + 0.15 * hz_noise(u * 61.0, 61.0, seed + 2.0);
    return 0.0022 + 0.0090 * h * h;
}
float hz_mid(float u, float seed) {
    return 0.0020 + 0.0030 * hz_noise(u * 40.0, 40.0, seed + 3.0) + 0.0016 * hz_noise(u * 340.0, 340.0, seed + 4.0);
}
float hz_near(float u, float seed) {
    float stand = smoothstep(0.22, 0.42, hz_noise(u * 22.0, 22.0, seed + 5.0));   // open fields between stands
    float base = 0.0030 + 0.0040 * hz_noise(u * 70.0, 70.0, seed + 6.0);
    float x = u * 560.0;                              // crowns ~0.65 deg apart
    float i = floor(x), top = base * 0.6;
    for (int k = -1; k <= 1; ++k) {
        float j = i + float(k), jm = mod(j, 560.0);
        float c = j + 0.2 + 0.6 * hz_hash(jm, seed + 7.0);
        float r = 0.55 + 0.55 * hz_hash(jm, seed + 8.0);
        float d = (x - c) / r;
        float hc = base * (0.6 + 0.7 * hz_hash(jm, seed + 9.0)) + 0.0040 * r * sqrt(max(1.0 - d * d, 0.0));
        top = max(top, abs(d) < 1.0 ? hc : 0.0);
    }
    return mix(0.0006, top, stand);
}
// radiance of a canopy wall seen along dir: sky dome + the low sun on the side we see (the sun behind
// the camera lights it, toward the sun it is back-lit)
vec3 hz_lit(vec3 alb, vec3 dir, vec3 amb, vec3 sw) {
    vec2 dh = dir.xz / max(length(dir.xz), 1e-4);
    vec2 sh = sw.xz / max(length(sw.xz), 1e-4);
    float up = max(sw.y, 0.0);
    float side = sqrt(max(1.0 - up * up, 0.0)) * max(dot(-dh, sh), 0.0);
    float e = up * 0.5 + side * 0.6 + 0.08 * step(0.0, sw.y);
    return alb * INV_PI * (amb + hdr_safe(u_sun_color) * e);
}
// c = the sky behind (after the dusk background gain); aa = fwidth(dir.y), taken in uniform control flow;
// cov = how much of the pixel the ring covers (sky.frag eases its own horizon haze line there: the ring
// carries its aerial perspective already)
vec3 horizon_apply(vec3 c, vec3 dir, float aa, out float cov) {
    cov = 0.0;
    if (!(u_horizon.x > 0.0) || bad_v(u_horizon) || bad_v(dir))
        return c;
    float on = min(u_horizon.x, 1.0);
    float haze = clamp(u_horizon.y, 0.0, 4.0);
    float s = clamp(u_horizon.z, 0.0, 4.0);
    float seed = clamp(u_horizon.w, 0.0, 1000.0);
    float y = dir.y;
    if (!(s > 0.0) || y > HORIZON_TOP * s || y < HORIZON_FOOT.x)
        return c;
    aa = clamp(bad_f(aa) ? 1e-3 : aa, 1e-5, 0.01);
    float u = atan(dir.z, dir.x) * (0.5 * INV_PI) + 0.5;
    float foot = smoothstep(HORIZON_FOOT.x, HORIZON_FOOT.y, y);
    vec3 sw = safe_normalize(u_sun_dir, vec3(0.0, 1.0, 0.0));
    vec3 amb = PI * 0.8 * sky_radiance(vec3(0.0, 1.0, 0.0), false);
    vec3 tr = exp(-haze * HORIZON_MILES);            // transmittance near, mid, far
    float tF = s * hz_far(u, seed), tM = s * hz_mid(u, seed), tN = s * hz_near(u, seed);
    float cF = (1.0 - smoothstep(tF - aa, tF + aa, y)) * foot;
    float cM = (1.0 - smoothstep(tM - aa, tM + aa, y)) * foot;
    float cN = (1.0 - smoothstep(tN - aa, tN + aa, y)) * foot;
    vec3 mf = HORIZON_MIST * (1.0 - smoothstep(vec3(-0.002), max(vec3(tN, tM, tF) * 0.55, vec3(1e-4)), vec3(y)));
    vec3 o = c;
    o = mix(o, mix(c, hz_lit(HORIZON_RIDGE, dir, amb, sw), tr.z * (1.0 - mf.z)), cF);
    o = mix(o, mix(c, hz_lit(HORIZON_FOLIAGE, dir, amb, sw), tr.y * (1.0 - mf.y)), cM);
    o = mix(o, mix(c, hz_lit(HORIZON_FOLIAGE * 0.85, dir, amb, sw), tr.x * (1.0 - mf.x)), cN);
    cov = saturate(max(cF, max(cM, cN)) * on);
    return hdr_safe(mix(c, o, on));
}
#endif