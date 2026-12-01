// sky.frag - background sky where depth == 1 (drawn with depth test LEQUAL at z = 1).
#include "common.glsl"
#include "sky_model.glsl"
#include "horizon.glsl"
in vec2 v_uv;
uniform mat4 u_inv_view_proj;
uniform vec3 u_cam_pos;
uniform float u_fog_density;
uniform vec3 u_fog_color;
uniform vec4 u_sky_bg;              // r8: dusk background gain above the horizon glow: x gain, y..z elevation ramp, w on
layout(location = 0) out vec4 o_color;
void main() {
    vec4 w = u_inv_view_proj * vec4(v_uv * 2.0 - 1.0, 1.0, 1.0);
    vec3 dir = safe_normalize(w.xyz / (abs(w.w) > 1e-12 ? w.w : 1e-12) - u_cam_pos, vec3(0.0, 1.0, 0.0));
    float aa_y = fwidth(dir.y);           // r10: horizon silhouette AA (uniform control flow)
    vec3 c = sky_radiance(dir, true);
    if (u_sky_bg.w > 0.5 && !bad_f(u_sky_bg.x + u_sky_bg.y + u_sky_bg.z)) {
        float up = smoothstep(u_sky_bg.y, max(u_sky_bg.z, u_sky_bg.y + 1e-3), dir.y);
        c *= mix(1.0, clamp(u_sky_bg.x, 0.0, 1.0), up);
    }
    float ring = 0.0;
    c = horizon_apply(c, dir, aa_y, ring);  // r10: distant tree lines / ridge, aerial perspective
    // horizon haze so the ground plane fog meets the sky without a seam
    c = mix(c, u_fog_color, saturate(1.0 - abs(dir.y) * 6.0) * saturate(u_fog_density * 4.0e4) * (1.0 - HORIZON_FOG_EASE * ring));
    o_color = vec4(hdr_safe(c), 1.0);
}
