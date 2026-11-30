// atmos_bloom_comp.frag - QB: HDR + restrained bloom (additive, before exposure and ACES).
in vec2 v_uv;
uniform sampler2D u_hdr;
uniform sampler2D u_bloom;
uniform float u_strength;
out vec4 o_color;
void main() {
    o_color = vec4(texture(u_hdr, v_uv).rgb + texture(u_bloom, v_uv).rgb * u_strength, 1.0);
}
