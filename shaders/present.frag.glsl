// present.frag - copy the final LDR image (already sRGB-encoded) to the widget's framebuffer.
in vec2 v_uv;
uniform sampler2D u_src;
out vec4 o_color;
void main() { o_color = vec4(texture(u_src, v_uv).rgb, 1.0); }
