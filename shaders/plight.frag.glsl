// plight.frag - the lamp itself: a hot core (bloom picks it up) and a soft halo, added to HDR.
#include "common.glsl"
in vec2 v_q;
uniform vec3 u_color;              // linear radiance scale (night factor applied)
uniform float u_core;              // core radiance multiplier
out vec4 o_color;
void main() {
    float d = length(v_q);
    if (d >= 1.0) discard;
    float core = 1.0 - smoothstep(0.16, 0.24, d);
    float halo = exp(-d * d * 9.0) * (1.0 - d);
    // r5: the halo scales with the core (was 0.6 x the light intensity: a saturated white disc)
    o_color = vec4(hdr_safe(u_color * u_core * (core + 0.1 * halo)), 1.0);
}
