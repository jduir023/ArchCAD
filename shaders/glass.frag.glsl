// glass.frag - thin glass: Fresnel (dielectric, IOR) reflection of env/probe/SSR-less + sun glint,
// transmission of the opaque scene behind (refraction offset), Beer-Lambert tint by thickness.
// Drawn back-to-front after opaque + sky; writes final HDR (blend off).
#include "common.glsl"
#include "brdf.glsl"
#include "lights.glsl"
#include "csm.glsl"
#include "ibl.glsl"
in vec3 v_world;
in vec3 v_nrm;
in vec2 v_uv;
in vec3 v_tan;
in vec3 v_bin;
in float v_view_dist;
in vec4 v_cur_clip;
in vec4 v_prev_clip;
uniform vec3 u_cam_pos;
uniform vec3 u_base_color;         // linear tint
uniform float u_roughness;
uniform float u_ior;
uniform float u_thickness;         // inches
uniform float u_transmission;      // 0..1
uniform sampler2D u_scene;         // copy of opaque HDR
uniform vec2 u_screen;
uniform float u_refract_px;
uniform vec3 u_window_glow;        // task 9.3: warm lit interior behind vertical panes (0 in daylight)
uniform float u_interior_dim;      // r11: share of the room behind a vertical pane that shows (look.glass_interior; 0 / bad = 1 = off)
layout(location = 0) out vec4 o_color;
float fresnel_dielectric(float cosi, float eta) {
    float c = abs(cosi);
    float g = eta * eta - 1.0 + c * c;
    if (g < 0.0) return 1.0;
    g = sqrt(g);
    float a = (g - c) / (g + c);
    float b = (c * (g + c) - 1.0) / (c * (g - c) + 1.0);
    return 0.5 * a * a * (1.0 + b * b);
}
void main() {
    vec3 N = normalize(v_nrm);
    vec3 V = normalize(u_cam_pos - v_world);
    if (dot(N, V) < 0.0) N = -N;
    float NoV = saturate(dot(N, V));
    float F = fresnel_dielectric(NoV, u_ior);
    vec3 R = reflect(-V, N);
    vec3 refl = env_specular(v_world, R, u_roughness) * u_ibl_intensity;
    vec3 L = normalize(u_sun_dir);
    float sh = csm_shadow(v_world, N, L, v_view_dist);
    vec3 H = normalize(L + V);
    float a = max(u_roughness * u_roughness, 0.002);
    refl += u_sun_color * sh * D_GGX(saturate(dot(N, H)), a) * V_SmithGGXCorrelated(NoV, saturate(dot(N, L)), a) * saturate(dot(N, L));
    vec2 suv = gl_FragCoord.xy / u_screen + N.xy * u_refract_px / u_screen;
    vec3 behind = texture(u_scene, clamp(suv, vec2(0.001), vec2(0.999))).rgb;
    float path = u_thickness / max(NoV, 0.2);
    vec3 absorb = exp(-(1.0 - u_base_color) * path * 0.35);
    // r11: the rooms behind a window are lit by the same sky as the yard (no interior lighting model), so the
    // pane read as an open hole; indoors is darker than out, so a vertical pane shows u_interior_dim of the
    // room and the sky reflection (Fresnel) carries the glass.  Skylights / flat glass keep all of it.
    float idim = (u_interior_dim > 0.0 && !bad_f(u_interior_dim)) ? min(u_interior_dim, 1.0) : 1.0;
    float vpane = 1.0 - smoothstep(0.5, 0.8, abs(N.y));
    vec3 trans = behind * absorb * u_transmission * mix(1.0, idim, vpane);
    // two interfaces of a thin pane: (1-F)^2 transmitted, F (1 + (1-F)^2 / (1 - F^2)) reflected
    float Ft = (1.0 - F) * (1.0 - F);
    float Fr = F + Ft * F / max(1.0 - F * F, 1e-3);
    vec3 col = refl * Fr + trans * Ft + u_base_color * (1.0 - u_transmission) * 0.05;
    if (u_window_glow.r > 0.0) {        // rooms lit unevenly: lamps, some rooms darker
        float rm = value_noise(vec2((v_world.x + v_world.z) / 70.0, v_world.y / 60.0) + 3.1);
        float vert = 1.0 - smoothstep(0.5, 0.8, abs(N.y));
        col += u_window_glow * Ft * vert * (0.25 + 1.3 * rm * rm);
    }
    o_color = vec4(hdr_safe(col), 1.0);   // tasks 8.6 / 9.3: never NaN / Inf into HDR
}
