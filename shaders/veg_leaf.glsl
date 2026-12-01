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
uniform vec4 u_sp_leaf[VEG_NSP];  // per species: translucency, bloom density, bloom size, unused
uniform float u_trans_haze;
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
