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

uniform int u_proc;                 // procedural set: 0 none, 1 asphalt 3-tab shingles (task 7.2), 2 vinyl lap (r9)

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

// Asphalt 3-tab shingles (task 7.2, own procedural).  uv in strips: u = one 36 in strip of three
// 12 in tabs, v = six 5-5/8 in courses; v runs up-slope (the classic texture_maps convention:
// t = 0 at the butt edge).  Granules fade out with the pixel footprint (no shimmer).
void proc_asphalt(vec2 uv, mat3 tbn, inout Surface s) {
    vec2 inch = uv * vec2(36.0, 33.75);
    float cv = uv.y * 6.0;
    float course = floor(cv), t = fract(cv);
    float off = mod(course, 2.0) * 0.5 + (hash12(vec2(course, 3.1)) - 0.5) * 0.16;
    float tu = uv.x * 3.0 + off;
    float tab = floor(tu), fu = fract(tu);
    float fw = max(max(fwidth(inch.x), fwidth(inch.y)), 1e-4);
    float aa = fw;
    // keyway slots (1/4 in) between tabs, from the butt up through the exposure
    float slot = 1.0 - smoothstep(0.125, 0.125 + aa, min(fu, 1.0 - fu) * 12.0);
    // shadow line: the course above overhangs this one by its butt thickness
    float edge_in = (1.0 - t) * 5.625;
    float shadow = 1.0 - smoothstep(0.0, 0.45 + aa, edge_in);
    float h1 = hash12(vec2(tab, course) + 17.0), h2 = hash12(vec2(tab, course) * 1.7 + 5.0);
    float g1 = value_noise(inch * 11.0), g2 = value_noise(inch * 3.1 + 7.3);
    float f1 = 1.0 - smoothstep(0.05, 0.14, fw), f2 = 1.0 - smoothstep(0.18, 0.55, fw);
    float lot = value_noise(inch * 0.02 + 3.7);          // blend lots / fading, ~4 ft blotches
    float gran = (g1 - 0.5) * f1 * 0.55 + (g2 - 0.5) * f2 * 0.4;
    float m = 1.0 + 0.25 * gran + 0.16 * (h1 - 0.5) + 0.10 * (lot - 0.5);
    s.albedo *= m * mix(vec3(1.025, 1.0, 0.97), vec3(0.975, 1.0, 1.03), h2);
    s.albedo *= 1.0 - 0.5 * slot;
    s.albedo *= 1.0 - 0.4 * shadow;
    s.ao *= (1.0 - 0.45 * shadow) * (1.0 - 0.45 * slot);
    // tangent-space slope: the tab tilts (butt lifted by the course below), a rounded butt
    // bevel, keyway walls, granule bumps
    float dv = -0.05 + 0.7 * (1.0 - smoothstep(0.0, 0.035, t));
    float du = slot * (fu < 0.5 ? 0.6 : -0.6);
    vec2 gb = (vec2(g1, value_noise(inch * 11.0 + 41.0)) - 0.5) * 0.35 * f1;
    vec3 n = normalize(vec3((vec2(-du, -dv) + gb) * u_normal_strength, 1.0));
    s.N = normalize(tbn * n);
    s.rough = clamp(u_roughness + 0.10 * (h1 - 0.5) + 0.14 * gran + 0.06 * shadow + 0.05 * (0.5 - lot), 0.55, 0.98);
}

// r9 vinyl lap siding: one uniform satin colour, flat face (no grain, nails or seams); the courses,
// their tilt and the soft shadow under each butt are pbr.frag u_lap.  Maps are ignored even if bound.
void proc_vinyl(vec3 Nn, inout Surface s) {
    s.albedo = max(u_base_color, vec3(0.0));
    s.N = Nn;
    s.rough = clamp(u_roughness, 0.45, 0.75);
    s.metal = 0.0;
    s.ao = 1.0;
}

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
    if (u_proc == 1) proc_asphalt(uv, tbn, s);
    if (u_proc == 2) proc_vinyl(Nn, s);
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
