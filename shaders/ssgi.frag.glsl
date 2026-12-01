// ssgi.frag - screen-space one-bounce diffuse GI (CP, task 6.2), half res.
// For each pixel: SSGI_SAMPLES cosine-weighted hemisphere rays (view space, around the prepass
// normal) marched in SSGI_STEPS steps out to u_radius; the first step hidden behind the visible
// surface (within u_thickness) "hits" that surface, which then lights this pixel with its radiance from the
// previous frame's HDR (reprojected with u_cur_to_prev).  Misses add nothing: the sky / env
// part of those directions is the IBL term, already occluded by GTAO.  Output: E / PI estimate
// (= mean hit radiance) in rgb, hit fraction in a.  Blurred by ssgi_blur.frag, added in pbr.frag
// as albedo * gi.  Multi-bounce converges over frames (albedo < 1).
#include "common.glsl"
#ifndef SSGI_SAMPLES
#define SSGI_SAMPLES 8
#endif
#ifndef SSGI_STEPS
#define SSGI_STEPS 6
#endif
in vec2 v_uv;
uniform sampler2D u_depth;          // full-res depth [0,1] (prepass)
uniform sampler2D u_normal;         // view normal * 0.5 + 0.5 (prepass)
uniform sampler2D u_prev_hdr;       // last frame's linear HDR radiance
uniform mat4 u_proj;                // jittered projection (matches the depth)
uniform mat4 u_inv_proj;
uniform mat4 u_cur_to_prev;         // view space (this frame) -> previous frame clip
uniform float u_radius;             // inches
uniform float u_thickness;          // inches a hit surface is assumed to extend behind its depth
uniform float u_max_lum;            // firefly clamp on the bounced radiance
uniform float u_frame;              // temporal rotation index (0 when TAA is off)
out vec4 o_gi;

vec3 vpos(vec2 uv) { return view_pos_from_depth(uv, texture(u_depth, uv).r, u_inv_proj); }

void main() {
    float d = texture(u_depth, v_uv).r;
    if (d >= 1.0) { o_gi = vec4(0.0); return; }
    vec3 P = vpos(v_uv);
    vec3 N = safe_normalize(texture(u_normal, v_uv).xyz * 2.0 - 1.0, vec3(0.0));
    if (dot(N, N) < 0.5 || bad_v(P)) { o_gi = vec4(0.0); return; }   // no prepass normal here
    vec3 T = safe_normalize(abs(N.y) < 0.95 ? cross(N, vec3(0.0, 1.0, 0.0)) : cross(N, vec3(1.0, 0.0, 0.0)), vec3(1.0, 0.0, 0.0));
    vec3 B = cross(N, T);
    float rot = hash12(gl_FragCoord.xy + u_frame * 5.17) * 2.0 * PI;
    float jit = hash12(gl_FragCoord.yx * 1.31 + u_frame * 2.71);
    vec3 sum = vec3(0.0);
    float hits = 0.0;
    for (int i = 0; i < SSGI_SAMPLES; ++i) {
        float fi = (float(i) + jit) / float(SSGI_SAMPLES);
        float phi = rot + float(i) * 2.39996;                    // golden angle spiral
        float r2 = fract(fi * 7.0 + jit);                        // cosine-weighted: sin(theta) = sqrt(u)
        float st = sqrt(r2), ct = sqrt(1.0 - r2);
        vec3 dir = T * (cos(phi) * st) + B * (sin(phi) * st) + N * ct;
        // march SSGI_STEPS points out to u_radius (quadratic spacing): the first one hidden
        // behind the depth buffer (by <= u_thickness) is the hit
        vec2 uv = vec2(-1.0);
        float qd = 1.0;
        vec3 Q = vec3(0.0);
        bool hit = false;
        for (int k = 1; k <= SSGI_STEPS; ++k) {
            float tk = (float(k) - 0.5 + 0.5 * jit) / float(SSGI_STEPS);
            vec3 S = P + dir * (u_radius * (0.04 + 0.96 * tk * tk));
            if (S.z > -1.0) break;                               // behind the camera
            vec4 c = u_proj * vec4(S, 1.0);
            if (c.w <= 1e-6) break;
            uv = c.xy / c.w * 0.5 + 0.5;
            if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) break;
            qd = texture(u_depth, uv).r;
            if (qd >= 1.0) continue;                             // sky: the IBL term covers it
            Q = view_pos_from_depth(uv, qd, u_inv_proj);
            float behind = Q.z - S.z;                            // > 0: the ray point is hidden by Q
            // thickness grows with distance: at grazing views a point just under the lawn is
            // far behind the depth of the lawn in front of it
            if (behind > 0.5) { hit = behind <= u_thickness - 0.1 * S.z; break; }
        }
        if (!hit) continue;
        vec3 Nq = safe_normalize(texture(u_normal, uv).xyz * 2.0 - 1.0, vec3(0.0));
        vec3 qp = P - Q;
        float ql = length(qp);
        if (ql < 1.0 || dot(Nq, qp / ql) <= 0.05) continue;     // Q must face this pixel
        vec4 pc = u_cur_to_prev * vec4(Q, 1.0);
        if (pc.w <= 1e-6) continue;
        vec2 puv = pc.xy / pc.w * 0.5 + 0.5;
        if (any(lessThan(puv, vec2(0.0))) || any(greaterThan(puv, vec2(1.0)))) continue;
        // last frame's HDR feeds back into this frame (task 8.6): a NaN / Inf / negative texel
        // there must not come back as light, or it grows frame by frame around the house
        vec3 L = hdr_safe(textureLod(u_prev_hdr, puv, 0.0).rgb);
        float l = luminance(L);
        L *= l > u_max_lum ? u_max_lum / l : 1.0;
        float fade = 1.0 - smoothstep(0.6 * u_radius, 1.4 * u_radius, ql);
        sum += L * fade;
        hits += 1.0;
    }
    o_gi = vec4(hdr_safe(sum / float(SSGI_SAMPLES)), hits / float(SSGI_SAMPLES));
}
