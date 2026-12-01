// veg_shadow.frag - QB: depth-only plant casters (alpha-tested leaves, procedural moss) for CP's cascades.
#include "common.glsl"
#include "veg_leaf.glsl"
in vec2 v_uv;
in float v_mat;
uniform sampler2D u_leaf_atlas;
uniform float u_alpha_cut;
void main() {
    if (v_mat > 4.5) {
        if (veg_fan_alpha(v_uv) < u_alpha_cut) discard;        // sabal fan blade
    } else if (v_mat > 3.5) {
        if (veg_moss_alpha(v_uv) < u_alpha_cut) discard;
    } else if (v_mat > 0.5 && texture(u_leaf_atlas, v_uv).a < u_alpha_cut) discard;
}
