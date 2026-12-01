// veg_leaf.glsl - QB-15x6: leaf light shared by veg_plant.frag and veg_card.frag.
// Translucency of back-lit leaves: a cheap transmission term instead of real subsurface.
//   wrapped back-face irradiance  saturate(0.6 * dot(-N, L) + 0.4)
//   x forward lobe toward the sun 0.35 + 0.65 * pow(saturate(dot(-V, L)), 4)
//   x species thickness u_sp_leaf[sp].x (0..1) x haze u_trans_haze (0.6..1: in thick haze
//     less of the sun is a direct beam, matching atmos_fog's in-scatter)
// The transmitted light takes the leaf's own colour, pushed a little more saturated (light
// crossing the blade), and the caller multiplies by the sun colour and the CSM shadow, so a
// low warm sun gives warm glowing edges and a shadowed leaf never glows.
#ifndef QB_VEG_LEAF
#define QB_VEG_LEAF
#ifndef VEG_NSP
#define VEG_NSP 16
#endif
uniform vec4 u_sp_leaf[VEG_NSP];  // per species: translucency, bloom density, bloom cells, impostor cell
uniform vec3 u_sp_bloom[VEG_NSP]; // per species bloom colour (linear)
uniform float u_trans_haze;
float veg_hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
// QB-15x7 Spanish moss (material 4): ~7 wavy hanging strands across the card (u), each its own
// length from the top (v = 1), thinning toward the tip.  No texture.  Also used by veg_shadow.
float veg_moss_alpha(vec2 uv) {
    float wav = uv.x * 7.0 + 0.18 * sin(uv.y * 17.0 + uv.x * 3.0);
    float id = floor(wav);
    float f = abs(fract(wav) - 0.5);
    float len = 0.45 + 0.55 * veg_hash(vec2(id, 7.0));
    float down = 1.0 - uv.y;
    float thick = 0.32 * (1.0 - 0.6 * down / len);
    return (down < len && f < thick) ? 1.0 : 0.0;
}
// QB-15x9 sabal fan blade (materials 5 / 6, veg_lib.meshes._fan): solid procedural colour
// (FAN_RGB = veg_lib.bake.FAN_RGB, sRGB), darker in the pleat folds, the outer fifth split into
// ~24 segment tips.  uv = (across the blade 0..1, out from the hub 0..1).  Also used by veg_shadow.
const vec3 FAN_RGB = vec3(0.36, 0.47, 0.27);
float veg_fan_alpha(vec2 uv) {
    return (uv.y > 0.8 && fract(uv.x * 24.0) < 0.14 * (uv.y - 0.8) / 0.2) ? 0.0 : 1.0;
}
vec3 veg_fan_rgb(vec2 uv) {
    return FAN_RGB * (0.82 + 0.18 * abs(cos(uv.x * 3.14159265 * 12.0)));
}
// QB-15x7 blooms: round flower cells on the leaf texels, density per species (u_sp_leaf.y),
// mostly on the outer / upper crown (outer 0..1), varied per instance (seed).  1 = flower.
float veg_bloom(vec2 uv, int sp, float seed, float outer) {
    vec4 lf = u_sp_leaf[sp];
    if (lf.y <= 0.0) return 0.0;
    vec2 g = uv * lf.z;
    float h = veg_hash(floor(g) + vec2(seed * 91.7, seed * 13.1));
    return (h < lf.y * outer && length(fract(g) - 0.5) < 0.38) ? 1.0 : 0.0;
}
float veg_transmission(vec3 N, vec3 V, vec3 L, float thick) {
    float back = saturate(0.6 * dot(-N, L) + 0.4);
    float lobe = 0.35 + 0.65 * pow(saturate(dot(-V, L)), 4.0);
    return back * lobe * thick * u_trans_haze;
}
vec3 veg_trans_color(vec3 albedo) {
    float y = max(luminance(albedo), 1e-4);
    return max(albedo + (albedo - vec3(y)) * 0.5, vec3(0.0));
}
#endif
