// brdf.glsl - Cook-Torrance metal/rough: GGX NDF, height-correlated Smith, Schlick Fresnel.
#ifndef DENNGL_BRDF
#define DENNGL_BRDF
float D_GGX(float NoH, float a) {
    float a2 = a * a;
    float d = (NoH * a2 - NoH) * NoH + 1.0;
    return a2 / (PI * d * d + 1e-7);
}
float V_SmithGGXCorrelated(float NoV, float NoL, float a) {
    float a2 = a * a;
    float gv = NoL * sqrt(NoV * NoV * (1.0 - a2) + a2);
    float gl = NoV * sqrt(NoL * NoL * (1.0 - a2) + a2);
    return 0.5 / max(gv + gl, 1e-5);
}
vec3 F_Schlick(float VoH, vec3 f0) {
    float f = pow(1.0 - VoH, 5.0);
    return f0 + (1.0 - f0) * f;
}
vec3 F_SchlickRoughness(float NoV, vec3 f0, float rough) {
    return f0 + (max(vec3(1.0 - rough), f0) - f0) * pow(1.0 - NoV, 5.0);
}
// Direct light from one punctual/directional source (radiance already * NoL outside).
vec3 brdf_direct(vec3 N, vec3 V, vec3 L, vec3 albedo, float metal, float rough, float spec) {
    vec3 H = normalize(V + L);
    float NoV = max(dot(N, V), 1e-4), NoL = saturate(dot(N, L));
    float NoH = saturate(dot(N, H)), VoH = saturate(dot(V, H));
    float a = max(rough * rough, 0.002);
    vec3 f0 = mix(vec3(0.16 * spec * spec), albedo, metal);
    vec3 F = F_Schlick(VoH, f0);
    vec3 Fr = D_GGX(NoH, a) * V_SmithGGXCorrelated(NoV, NoL, a) * F;
    vec3 Fd = albedo * (1.0 - metal) * INV_PI * (1.0 - F);
    return (Fr + Fd) * NoL;
}
// GGX importance sample (for IBL prefilter / BRDF LUT).
vec2 hammersley(uint i, uint n) {
    uint b = i;
    b = (b << 16u) | (b >> 16u);
    b = ((b & 0x55555555u) << 1u) | ((b & 0xAAAAAAAAu) >> 1u);
    b = ((b & 0x33333333u) << 2u) | ((b & 0xCCCCCCCCu) >> 2u);
    b = ((b & 0x0F0F0F0Fu) << 4u) | ((b & 0xF0F0F0F0u) >> 4u);
    b = ((b & 0x00FF00FFu) << 8u) | ((b & 0xFF00FF00u) >> 8u);
    return vec2(float(i) / float(n), float(b) * 2.3283064365386963e-10);
}
vec3 importance_sample_ggx(vec2 xi, vec3 N, float rough) {
    float a = rough * rough;
    float phi = 2.0 * PI * xi.x;
    float ct = sqrt((1.0 - xi.y) / (1.0 + (a * a - 1.0) * xi.y));
    float st = sqrt(1.0 - ct * ct);
    vec3 H = vec3(cos(phi) * st, sin(phi) * st, ct);
    vec3 up = abs(N.z) < 0.999 ? vec3(0, 0, 1) : vec3(1, 0, 0);
    vec3 T = normalize(cross(up, N));
    vec3 B = cross(N, T);
    return normalize(T * H.x + B * H.y + N * H.z);
}
#endif
