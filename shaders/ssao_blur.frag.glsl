// ssao_blur.frag - 4x4 depth-aware (bilateral) blur, upsampled to full res.
// task 8.2: x height-map AO from ShadowCSMPass's top-down depth (u_over): darker under the
// eaves / porch roofs and where walls meet the ground (both sides), world space, static.
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_ao;
uniform sampler2D u_depth;
uniform mat4 u_inv_proj;
uniform sampler2D u_normal;        // view normal *0.5+0.5 (faces the camera)
uniform sampler2D u_over;          // top-down depth: 0 = u_over_y.x, 1 = nothing
uniform float u_over_on;
uniform vec4 u_over_rect;          // centre x, centre z, 1 / (2 half), ground y
uniform vec2 u_over_y;             // top y, depth range (in)
uniform vec2 u_over_k;             // eave, contact strength
uniform mat4 u_inv_view;
out float o_ao;
float over_h(vec3 p) {
    vec2 uv = vec2(p.x - u_over_rect.x, -(p.z - u_over_rect.y)) * u_over_rect.z + 0.5;
    if (bad_v(uv) || any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) return -1e9;
    float d = texture(u_over, uv).r;
    return d > 0.9999 ? -1e9 : u_over_y.x - d * u_over_y.y;
}
float over_ao(vec3 pv, vec3 nv) {
    vec3 p = (u_inv_view * vec4(pv, 1.0)).xyz;
    vec3 n = safe_normalize(mat3(u_inv_view) * nv, vec3(0.0, 1.0, 0.0));
    float hg = p.y - u_over_rect.w;
    vec2 nh = n.xz;
    float lh = length(nh);
    float e = 0.0, c = 0.0;
    if (lh > 0.6) {                                   // wall-like
        nh /= lh;
        for (int k = 0; k < 3; ++k) {                 // just outside the face: roof close above?
            float d = 8.0 + 14.0 * float(k);
            float gap = over_h(p + vec3(nh.x * d, 0.0, nh.y * d)) - p.y;
            e += gap > 4.0 ? exp(-gap / 72.0) : 0.0;
        }
        e /= 3.0;
        if (hg > -2.0 && hg < 36.0) c = 0.6 * exp(-max(hg, 0.0) / 10.0);
    } else if (n.y > 0.5) {                           // floor / ground
        float gap = over_h(p) - p.y;
        e = gap > 8.0 ? 0.6 * exp(-gap / 140.0) : 0.0;
        if (hg < 8.0) {                               // ground: a wall / deck / slab edge nearby?
            float w = 0.0;
            for (int k = 0; k < 8; ++k) {
                float a = float(k) * 0.785398;
                vec2 dir = vec2(cos(a), sin(a));
                float h1 = over_h(p + vec3(dir.x * 12.0, 0.0, dir.y * 12.0)) - p.y;
                c += h1 > 10.0 ? 1.0 : 0.0;
                if ((k & 1) == 0) {
                    float h2 = over_h(p + vec3(dir.x * 30.0, 0.0, dir.y * 30.0)) - p.y;
                    c += h2 > 10.0 ? 0.5 : 0.0;
                }
            }
            c *= gap > 8.0 ? 0.05 : 0.1;              // under a roof the whole strip hits: half weight
        }
    }
    return (1.0 - u_over_k.x * clamp(e, 0.0, 1.0)) * (1.0 - u_over_k.y * clamp(c, 0.0, 1.0));
}
void main() {
    vec2 ts = 1.0 / vec2(textureSize(u_ao, 0));
    float dc = texture(u_depth, v_uv).r;
    vec3 pc = view_pos_from_depth(v_uv, dc, u_inv_proj);
    float zc = pc.z;
    float sum = 0.0, wsum = 0.0;
    for (int y = -2; y < 2; ++y)
        for (int x = -2; x < 2; ++x) {
            vec2 uv = v_uv + (vec2(x, y) + 0.5) * ts;
            float z = view_pos_from_depth(uv, texture(u_depth, uv).r, u_inv_proj).z;
            float w = 1.0 / (1e-3 + abs(z - zc) * 0.25);
            float a = texture(u_ao, uv).r;
            if (bad_f(w) || bad_f(a)) continue;         // task 8.6: skip non-finite taps
            sum += a * w;
            wsum += w;
        }
    o_ao = wsum > 1e-5 ? sum / wsum : 1.0;
    vec3 nv = safe_normalize(texture(u_normal, v_uv).xyz * 2.0 - 1.0, vec3(0.0));
    if (u_over_on > 0.5 && dc < 1.0 && dot(nv, nv) > 0.5 && !bad_v(pc))
        o_ao *= over_ao(pc, nv);
    o_ao = unit_safe(o_ao, 1.0);
}
