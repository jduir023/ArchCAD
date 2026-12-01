// material.glsl - PBR texture set sampling with stochastic tiling (kills visible repeats),
// tint mode for user-coloured finishes, optional parallax occlusion (POM).
#ifndef DENNGL_MATERIAL
#define DENNGL_MATERIAL
uniform sampler2D u_albedo_map;
uniform sampler2D u_normal_map;     // OpenGL convention (+Y up)
uniform sampler2D u_rough_map;
uniform sampler2D u_ao_map;
uniform sampler2D u_height_map;
uniform sampler2D u_metal_map;
uniform int u_has_maps;             // bit 0 albedo, 1 normal, 2 rough, 3 ao, 4 height, 5 metal
uniform vec3 u_base_color;          // linear
uniform float u_roughness;
uniform float u_rough_min;          // floor for rough finishes (lawn, soil, concrete) so SSR/spec stay off them
uniform float u_metalness;
uniform float u_specular;
uniform float u_normal_strength;
uniform vec2 u_uv_scale;            // MaterialSpec.tile / PBR set real size (uv arrives in repeats of spec.tile)
uniform int u_tint_mode;            // 0: texture * base, 1: base * (texture luminance / u_tint_ref)
uniform float u_tint_ref;
uniform float u_stochastic;         // 0 off, 1 on
uniform float u_pom_scale;          // 0 off
uniform float u_lod_bias;           // log2(supersample) for Save Image stills, else 0
uniform float u_weather;            // 0..1 world-space weathering (pbr.frag; siding / stucco / roof)
uniform vec4 u_var;                 // per-tab variation: albedo +/-, roughness +/-, cells per repeat (u, v)

bool has_map(int bit) { return ((u_has_maps >> bit) & 1) != 0; }

// Two-sample stochastic tiling (Quilez "texture repetition" variant 3, cheap form).
vec4 tex_tiled(sampler2D s, vec2 uv) {
    if (u_stochastic <= 0.0) return texture(s, uv, u_lod_bias);
    float k = value_noise(uv * 0.37);
    float l = k * 8.0;
    float i = floor(l), f = fract(l);
    vec2 offa = sin(vec2(3.0, 7.0) * (i + 0.0));
    vec2 offb = sin(vec2(3.0, 7.0) * (i + 1.0));
    float gs = exp2(u_lod_bias);
    vec2 dx = dFdx(uv) * gs, dy = dFdy(uv) * gs;
    vec4 a = textureGrad(s, uv + offa, dx, dy);
    vec4 b = textureGrad(s, uv + offb, dx, dy);
    return mix(a, b, smoothstep(0.2, 0.8, f - 0.1 * dot(a - b, vec4(1.0))));
}

#ifndef POM_STEPS
#define POM_STEPS 0
#endif
vec2 parallax_uv(vec2 uv, vec3 view_ts) {
#if POM_STEPS > 0
    if (u_pom_scale <= 0.0 || !has_map(4)) return uv;
    float layer = 1.0 / float(POM_STEPS);
    vec2 delta = view_ts.xy / max(view_ts.z, 0.15) * u_pom_scale * layer;
    float cur = 0.0;
    vec2 p = uv;
    float h = 1.0 - texture(u_height_map, p).r;
    for (int i = 0; i < POM_STEPS; ++i) {
        if (cur >= h) break;
        p -= delta;
        h = 1.0 - texture(u_height_map, p).r;
        cur += layer;
    }
    vec2 prev = p + delta;
    float after = h - cur;
    float before = (1.0 - texture(u_height_map, prev).r) - cur + layer;
    float w = after / (after - before + 1e-5);
    return mix(p, prev, w);
#else
    return uv;
#endif
}

struct Surface { vec3 albedo; vec3 N; float rough; float metal; float ao; float spec; };

Surface sample_surface(vec2 uv, vec3 Ng, vec3 T, vec3 B, vec3 V) {
    Surface s;
    vec3 Nn = normalize(Ng);
    vec3 Tn = T - Nn * dot(Nn, T);
    float tl = length(Tn);
    Tn = tl > 1e-5 ? Tn / tl : normalize(cross(abs(Nn.z) < 0.9 ? vec3(0, 0, 1) : vec3(1, 0, 0), Nn));
    vec3 Bn = cross(Nn, Tn) * (dot(cross(Nn, Tn), B) < 0.0 ? -1.0 : 1.0);
    mat3 tbn = mat3(Tn, Bn, Nn);
    uv *= u_uv_scale;
    uv = parallax_uv(uv, transpose(tbn) * V);
    vec3 base = u_base_color;
    if (has_map(0)) {
        vec3 t = srgb_to_linear(tex_tiled(u_albedo_map, uv).rgb);
        base = u_tint_mode == 1 ? u_base_color * (luminance(t) / max(u_tint_ref, 1e-3)) : t * u_base_color;
    }
    s.albedo = base;
    s.N = Nn;
    if (has_map(1)) {
        vec3 n = tex_tiled(u_normal_map, uv).xyz * 2.0 - 1.0;
        n.xy *= u_normal_strength;
        s.N = normalize(tbn * n);
    }
    s.rough = max(has_map(2) ? clamp(tex_tiled(u_rough_map, uv).r * (u_roughness / 0.8), 0.03, 1.0) : u_roughness, u_rough_min);
    s.metal = has_map(5) ? tex_tiled(u_metal_map, uv).r : u_metalness;
    s.ao = has_map(3) ? tex_tiled(u_ao_map, uv).r : 1.0;
    if (u_var.x > 0.0 || u_var.y > 0.0) {
        // tab-scale variation (shingles): smooth noise at the tab grid, so no hard cell edges
        float n1 = value_noise(uv * u_var.zw);
        float n2 = value_noise(uv * u_var.zw * 0.5 + 13.1);
        s.albedo *= 1.0 + u_var.x * (2.0 * n1 - 1.0);
        s.rough = clamp(s.rough + u_var.y * (2.0 * n2 - 1.0), 0.05, 1.0);
    }
    s.spec = u_specular;
    return s;
}
#endif
