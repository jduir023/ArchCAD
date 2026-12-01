// exposure_adapt.frag - temporal eye adaptation into a 1x1 R32F (ping-pong).
in vec2 v_uv;
uniform sampler2D u_lum;          // mipmapped log-lum
uniform sampler2D u_prev;         // previous adapted exposure (1x1)
uniform float u_lum_lod;
uniform float u_dt;
uniform float u_speed;
uniform float u_key;
uniform vec2 u_ev_clamp;          // min/max exposure
uniform int u_reset;
out float o_exposure;
bool bad_x(float x) { return (floatBitsToUint(x) & 0x7f800000u) == 0x7f800000u; }
void main() {
    float avg = exp(textureLod(u_lum, vec2(0.5), u_lum_lod).r);
    float target = clamp(u_key / max(avg, 1e-4), u_ev_clamp.x, u_ev_clamp.y);
    if (bad_x(target)) target = clamp(u_key / 0.18, u_ev_clamp.x, u_ev_clamp.y);
    float prev = texture(u_prev, vec2(0.5)).r;
    if (bad_x(prev) || prev <= 0.0) prev = target;     // task 8.6: a bad exposure never sticks
    o_exposure = u_reset != 0 ? target : prev + (target - prev) * (1.0 - exp(-u_dt * u_speed));
}
