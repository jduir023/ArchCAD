// decal_lot.frag - QB: multiplicative decals.  Blend = DST_COLOR * src (+0), so outputs
// 1..3 write 1.0 and leave normals / velocity / spec weight untouched; o_color darkens /
// tints the lit HDR colour.  Faded with CP's exp fog so far decals do not tint the fog.
in vec2 v_uv;
in float v_cell;
in float v_k;
in float v_view_dist;
uniform sampler2D u_decals;        // 4 cells in a row: oil, crack, rust, dirt (sRGB + coverage)
uniform float u_fog_density;
layout(location = 0) out vec4 o_color;
layout(location = 1) out vec4 o_normal_rough;
layout(location = 2) out vec4 o_velocity;
layout(location = 3) out vec4 o_spec_weight;
void main() {
    vec4 t = texture(u_decals, vec2((v_cell + v_uv.x) * 0.25, v_uv.y));
    vec3 c = pow(t.rgb, vec3(2.2));
    // tint relative to a mid grey surface: dark colours darken, rust/dirt tint
    vec3 tint = clamp(c / 0.18, 0.0, 1.0);
    float a = t.a * v_k * exp(-u_fog_density * v_view_dist);
    o_color = vec4(mix(vec3(1.0), tint, a), 1.0);
    o_normal_rough = vec4(1.0);
    o_velocity = vec4(1.0);
    o_spec_weight = vec4(1.0);
}
