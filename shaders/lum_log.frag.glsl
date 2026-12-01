// lum_log.frag - log luminance of the HDR target into a small R16F texture (mipmapped to 1x1).
#include "common.glsl"
in vec2 v_uv;
uniform sampler2D u_hdr;
out float o_lum;
void main() { o_lum = log(max(luminance(hdr_safe(texture(u_hdr, v_uv).rgb)), 1e-4)); }
