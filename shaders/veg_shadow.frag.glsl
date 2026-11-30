// veg_shadow.frag - QB: depth-only plant casters (alpha-tested leaves) for CP's cascades.
in vec2 v_uv;
in float v_mat;
uniform sampler2D u_leaf_atlas;
uniform float u_alpha_cut;
void main() {
    if (v_mat > 0.5 && texture(u_leaf_atlas, v_uv).a < u_alpha_cut) discard;
}
