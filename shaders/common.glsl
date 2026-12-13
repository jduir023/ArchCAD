// common.glsl - shared helpers for DennGL (CP, cp-rend-look). Included via #include.
// World space = the Quick (QML) frame of scene3d.camera_params / MeshSpec.verts (RENDERER_PLAN
// errata E1): inches, **Y up**; model (x, y, z) -> world (x, z, -y).  Sky/IBL/grass math that is
// easier in plan space (Z up) converts with world_to_zup / zup_to_world.
#ifndef DENNGL_COMMON
#define DENNGL_COMMON
const float PI = 3.14159265358979;
const float INV_PI = 0.31830988618;
const vec3 WORLD_UP = vec3(0.0, 1.0, 0.0);
// cq-walk9: plan Y runs down the sheet, so world Z = +plan Y (quick_frame.py). The map is a
// reflection: plan-built meshes face the other way, read ZUP_FRONT_FACING not gl_FrontFacing.
vec3 world_to_zup(vec3 q) { return vec3(q.x, q.z, q.y); }
vec3 zup_to_world(vec3 m) { return vec3(m.x, m.z, m.y); }
#define ZUP_FRONT_FACING (!gl_FrontFacing)
float saturate(float x) { return clamp(x, 0.0, 1.0); }
vec3 saturate(vec3 x) { return clamp(x, 0.0, 1.0); }
float luminance(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
// NaN / Inf guards (task 8.6).  Bit test on the exponent, so a fast-math compiler cannot fold
// it away the way it may fold isnan(x).  HDR_MAX stays under half-float max (65504).
const float HDR_MAX = 60000.0;
bool bad_f(float x) { return (floatBitsToUint(x) & 0x7f800000u) == 0x7f800000u; }
bool bad_v(vec2 v) { return bad_f(v.x) || bad_f(v.y); }
bool bad_v(vec3 v) { return bad_f(v.x) || bad_f(v.y) || bad_f(v.z); }
bool bad_v(vec4 v) { return bad_v(v.xyz) || bad_f(v.w); }
vec3 hdr_safe(vec3 c) { return bad_v(c) ? vec3(0.0) : clamp(c, 0.0, HDR_MAX); }
float unit_safe(float x, float fb) { return bad_f(x) ? fb : clamp(x, 0.0, 1.0); }
vec3 safe_normalize(vec3 v, vec3 fb) {
    float l2 = dot(v, v);
    return (bad_f(l2) || l2 < 1e-12) ? fb : v * inversesqrt(l2);
}
vec3 srgb_to_linear(vec3 c) {
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}
vec3 linear_to_srgb(vec3 c) {
    c = max(c, 0.0);
    return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
}
float hash12(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}
vec2 hash22(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * vec3(0.1031, 0.1030, 0.0973));
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.xx + p3.yz) * p3.zy);
}
float value_noise(vec2 p) {
    vec2 i = floor(p), f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash12(i), hash12(i + vec2(1, 0)), u.x),
               mix(hash12(i + vec2(0, 1)), hash12(i + vec2(1, 1)), u.x), u.y);
}
// Equirect lookup for a world (Y-up) direction (u = plan azimuth, v = 1 at zenith).
vec2 dir_to_equirect(vec3 dw, float rot) {
    vec3 d = world_to_zup(dw);
    float phi = atan(d.y, d.x) + rot;
    float theta = acos(clamp(d.z, -1.0, 1.0));
    return vec2(fract(phi * (0.5 * INV_PI) + 0.5), 1.0 - theta * INV_PI);
}
vec3 equirect_to_dir(vec2 uv) {
    float phi = (uv.x - 0.5) * 2.0 * PI;
    float theta = (1.0 - uv.y) * PI;
    return zup_to_world(vec3(sin(theta) * cos(phi), sin(theta) * sin(phi), cos(theta)));
}
// Reconstruct view-space position from a [0,1] depth and screen uv.
vec3 view_pos_from_depth(vec2 uv, float depth, mat4 inv_proj) {
    vec4 ndc = vec4(uv * 2.0 - 1.0, depth * 2.0 - 1.0, 1.0);
    vec4 v = inv_proj * ndc;
    return v.xyz / (abs(v.w) > 1e-12 ? v.w : 1e-12);
}
#endif
