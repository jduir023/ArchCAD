// atmos_fog.frag - QB (qb-rend-veg): height fog + aerial perspective + sun shafts, in
// linear HDR (post_hdr slot: after TAA, before CP's TonemapPass).
// Combines with CP's fog without double counting:
//  * CP's opaque/grass/card shaders already mix toward u_fog_color by 1 - exp(-d * u_cp_fog),
//    a grey homogeneous term.  Height fog here is only the EXTRA density that pools near the
//    ground (a * exp(-b * height)), integrated analytically along the view ray.
//  * Aerial perspective is wavelength dependent (blue-ish extinction past u_aerial.y), minus
//    CP's grey part per channel: beta_eff = max(beta - u_cp_fog, 0).
//  * Both in-scatter toward the SAME horizon colour (u_fog_color = CP's sky horizon x 0.9)
//    plus a sun-tinted forward lobe (Henyey-Greenstein), so the sky seam stays invisible.
//  * Sky pixels (depth = 1): CP's sky.frag already has its horizon haze, so only the height
//    term along the ray to u_hfog.w is added (rays that climb out of the layer get ~none).
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_hdr;
uniform sampler2D u_depth;
uniform sampler2D u_shafts;
uniform mat4 u_inv_view_proj;
uniform vec3 u_cam_pos;
uniform vec3 u_sun_dir;
uniform vec3 u_sun_color;
uniform vec3 u_fog_color;
uniform float u_cp_fog;          // CP's exp fog density (per inch)
uniform vec4 u_hfog;             // a (per inch at ground), b (1/inch falloff), ground y, sky distance
uniform vec4 u_aerial;           // k (per inch, blue channel), start (inches), unused, on
uniform vec3 u_aerial_rgb;       // relative extinction per channel (Rayleigh-like)
uniform float u_sun_lobe;        // strength of the sun in-scatter lobe
uniform float u_shaft_strength;  // 0 = off
uniform vec4 u_haze_warm;        // rgb = sun air-mass tint (unit luminance), a = azimuth weight (0 = off)
uniform float u_haze_falloff;    // CP sky_ibl.WARM_HORIZON_FALLOFF (e-folding in dir.y)
out vec4 o_color;
float hg(float c, float g) {
    float g2 = g * g;
    return (1.0 - g2) / (4.0 * PI * pow(max(1.0 + g2 - 2.0 * g * c, 1e-4), 1.5));
}
void main() {
    vec3 col = texture(u_hdr, v_uv).rgb;
    float z = texture(u_depth, v_uv).r;
    bool sky = z >= 0.99999;
    vec4 wp = u_inv_view_proj * vec4(v_uv * 2.0 - 1.0, (sky ? 1.0 : z) * 2.0 - 1.0, 1.0);
    vec3 p = wp.xyz / wp.w;
    vec3 ray = p - u_cam_pos;
    float dist = length(ray);
    vec3 dir = ray / max(dist, 1e-3);
    if (sky) dist = u_hfog.w;
    // height fog: integral of a * exp(-b * (y - ground)) along the ray
    float h0 = max(u_cam_pos.y - u_hfog.z, 0.0);
    float dy = dir.y * dist;
    float bdy = u_hfog.y * dy;
    float shape = abs(bdy) > 1e-4 ? (1.0 - exp(-bdy)) / bdy : 1.0;
    float od_h = u_hfog.x * exp(-u_hfog.y * h0) * dist * shape;
    float sunc = dot(dir, normalize(u_sun_dir));
    // CP's sky (14957f6) is warmer toward the sun's azimuth near the horizon; u_fog_color is
    // its ring mean, so add only the azimuth deviation (mean of toward over the ring = 1/pi)
    vec3 fogc = u_fog_color;
    if (u_haze_warm.a > 0.0) {
        vec2 sh = u_sun_dir.xz / max(length(u_sun_dir.xz), 1e-4);
        float toward = max(dot(normalize(dir.xz + 1e-6), sh), 0.0);
        float wk = u_haze_warm.a * exp(-max(dir.y, 0.0) / u_haze_falloff) * (toward - 1.0 / PI);
        fogc = max(mix(u_fog_color, luminance(u_fog_color) * u_haze_warm.rgb, wk), vec3(0.0));
    }
    vec3 inscatter = fogc + u_sun_color * u_sun_lobe * hg(sunc, 0.6) * 4.0 * PI * 0.08;
    float th = exp(-od_h);
    col = mix(inscatter, col, th);
    if (!sky && u_aerial.w > 0.5) {
        float d = max(dist - u_aerial.y, 0.0);
        vec3 beta = max(u_aerial.x * u_aerial_rgb - vec3(u_cp_fog), vec3(0.0));
        vec3 ta = exp(-beta * d);
        col = col * ta + inscatter * (1.0 - ta);
    }
    if (u_shaft_strength > 0.0) {
        float s = texture(u_shafts, v_uv).r;
        col += u_sun_color * s * u_shaft_strength * (1.0 - th * 0.5);
    }
    o_color = vec4(col, 1.0);
}
