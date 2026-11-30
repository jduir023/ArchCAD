// brdf_lut.frag - split-sum DFG LUT (x = NoV, y = roughness) -> RG16F (scale, bias).
#include "common.glsl"
#include "brdf.glsl"
in vec2 v_uv;
out vec2 o_ab;
void main() {
    float NoV = max(v_uv.x, 1e-3), rough = v_uv.y;
    vec3 V = vec3(sqrt(1.0 - NoV * NoV), 0.0, NoV);
    vec3 N = vec3(0, 0, 1);
    float A = 0.0, B = 0.0;
    const uint n = 256u;
    for (uint i = 0u; i < n; ++i) {
        vec3 H = importance_sample_ggx(hammersley(i, n), N, rough);
        vec3 L = normalize(2.0 * dot(V, H) * H - V);
        float NoL = saturate(L.z), NoH = saturate(H.z), VoH = saturate(dot(V, H));
        if (NoL > 0.0) {
            float a = rough * rough;
            float Vis = V_SmithGGXCorrelated(NoV, NoL, a) * 4.0 * NoL * VoH / max(NoH, 1e-4);
            float Fc = pow(1.0 - VoH, 5.0);
            A += (1.0 - Fc) * Vis;
            B += Fc * Vis;
        }
    }
    o_ab = vec2(A, B) / float(n);
}
