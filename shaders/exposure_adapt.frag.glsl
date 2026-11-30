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
void main() {
    float avg = exp(textureLod(u_lum, vec2(0.5), u_lum_lod).r);
    float target = clamp(u_key / max(avg, 1e-4), u_ev_clamp.x, u_ev_clamp.y);
    float prev = texture(u_prev, vec2(0.5)).r;
    o_exposure = u_reset != 0 ? target : prev + (target - prev) * (1.0 - exp(-u_dt * u_speed));
}
