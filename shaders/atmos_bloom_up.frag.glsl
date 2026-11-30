// atmos_bloom_up.frag - QB: 3x3 tent upsample, blended additively onto the next level.
in vec2 v_uv;
uniform sampler2D u_src;
uniform float u_radius;
out vec4 o_color;
void main() {
    vec2 t = u_radius / vec2(textureSize(u_src, 0));
    vec3 s = texture(u_src, v_uv + t * vec2(-1, -1)).rgb + texture(u_src, v_uv + t * vec2(1, -1)).rgb
           + texture(u_src, v_uv + t * vec2(-1, 1)).rgb + texture(u_src, v_uv + t * vec2(1, 1)).rgb
           + 2.0 * (texture(u_src, v_uv + t * vec2(0, -1)).rgb + texture(u_src, v_uv + t * vec2(0, 1)).rgb
                  + texture(u_src, v_uv + t * vec2(-1, 0)).rgb + texture(u_src, v_uv + t * vec2(1, 0)).rgb)
           + 4.0 * texture(u_src, v_uv).rgb;
    o_color = vec4(s / 16.0, 1.0);
}
