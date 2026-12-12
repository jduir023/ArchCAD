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

uniform int u_proc;                 // procedural set: 0 none, 1 asphalt 3-tab shingles (task 7.2), 2 vinyl lap (r9), 3 framing (r12)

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

// Asphalt 3-tab shingles (task 7.2, own procedural).  uv in strip units (36 x 33.75 in, the
// PROC_SETS size), turned into inches: US 36 in strips of three 12 in tabs laid at a 5 in
// exposure (QB-A20; was a metric 5-5/8 in course on a US strip); v runs up-slope
// (t = 0 at the butt edge).  Granules fade out with the pixel footprint (no shimmer).
const float SHINGLE_EXPOSURE_IN = 5.0;
void proc_asphalt(vec2 uv, mat3 tbn, inout Surface s) {
    vec2 inch = uv * vec2(36.0, 33.75);
    float cv = inch.y / SHINGLE_EXPOSURE_IN;
    float course = floor(cv), t = fract(cv);
    float off = mod(course, 2.0) * 0.5 + (hash12(vec2(course, 3.1)) - 0.5) * 0.16;
    float tu = inch.x / 12.0 + off;
    float tab = floor(tu), fu = fract(tu);
    float fw = max(max(fwidth(inch.x), fwidth(inch.y)), 1e-4);
    float aa = fw;
    // keyway slots (1/4 in) between tabs, from the butt up through the exposure
    float slot = 1.0 - smoothstep(0.125, 0.125 + aa, min(fu, 1.0 - fu) * 12.0);
    // shadow line: the course above overhangs this one by its butt thickness
    float edge_in = (1.0 - t) * SHINGLE_EXPOSURE_IN;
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

// r12 framing members (framing_mat.py, CQ's member hook): sawn SPF / fir (rings, fibres, knots, per-piece colour),
// LVL (veneer layers + glue lines on the cut ends and edges), OSB (oriented strands, a plain ink stencil: boxes
// and bars, no text, logos or brand names), pressure-treated (green, blotchy, optional incising).  uv in inches
// along the member (side faces) or across its section (cut ends); T = member axis, |B| / |T| - 1 = piece seed.
// Own procedural code, no texture files.
uniform vec4 u_frame;               // r12: type (1 sawn, 2 LVL, 3 OSB, 4 PT), species (0 SPF .. 1 fir), incised, veneer stack (0 b2, 1 b1)
uniform vec4 u_panel;               // QB-A19 sheathing joints: panel size in uv units (x, y), stagger per course, on

// 4x8 sheathing joints (QB-A19): 1/8 in gaps on the panel grid, staggered half a panel per course,
// faded out once a gap is under a pixel (no moire at distance).
void panel_joints(vec2 uv, inout Surface s) {
    vec2 p = uv / max(u_panel.xy, vec2(1e-4));
    float row = floor(p.y);
    vec2 f = fract(vec2(p.x + u_panel.z * mod(row, 2.0), p.y));
    vec2 d_in = min(f, 1.0 - f) * vec2(96.0, 48.0);
    float d = min(d_in.x, d_in.y);
    float fw = max(fwidth(d), 1e-4);
    float gap = 1.0 - smoothstep(0.0625, 0.0625 + fw, d);
    float vis = 1.0 - smoothstep(0.6, 2.5, fw);
    s.albedo *= 1.0 - 0.6 * gap * vis;
    s.ao *= 1.0 - 0.45 * gap * vis;
}

float fr_h(float n) { return fract(sin(n * 12.9898 + 4.1414) * 43758.5453); }

void fr_frame(vec3 a, out vec3 b1, out vec3 b2) {     // = framing_mat.member_frame (Quick frame, +Y up)
    vec3 ref = abs(a.y) < 0.9 ? vec3(0.0, 1.0, 0.0) : vec3(1.0, 0.0, 0.0);
    b2 = normalize(ref - a * dot(ref, a));
    b1 = cross(b2, a);
}

// oriented strand board: flat strands (2.8-5.8 in x 0.8-1.6 in, within +/-12 deg of the panel's long axis) scattered
// three per 3.2 x 1.6 in cell; a point shows the top strand covering it, a thin shadow line along strand edges
vec3 fr_osb(vec2 p, float seed, float det, out float gap) {
    vec2 cs = vec2(3.2, 1.6);
    vec2 cell = floor(p / cs);
    float bz = -1.0, bid = 0.35, be = 0.0;
    vec2 bl = vec2(0.0);
    for (int j = -1; j <= 1; ++j) for (int i = -1; i <= 1; ++i) for (int k = 0; k < 3; ++k) {
        vec2 c = cell + vec2(float(i), float(j));
        float fk = float(k) * 13.7 + seed * 7.0;
        vec2 ctr = (c + hash22(c + fk)) * cs;
        float ang = (hash12(c * 1.31 + fk) - 0.5) * 0.42;
        vec2 hs = vec2(1.4 + 1.5 * hash12(c + 2.1 + fk), 0.4 + 0.4 * hash12(c + 8.3 + fk));
        vec2 d = p - ctr;
        float ca = cos(ang), sa = sin(ang);
        vec2 l = vec2(ca * d.x + sa * d.y, -sa * d.x + ca * d.y);
        vec2 e = hs - abs(l);
        if (e.x > 0.0 && e.y > 0.0) {
            float z = hash12(c * 2.7 + fk * 1.9);
            if (z > bz) { bz = z; bid = hash12(c * 0.7 + fk + 3.7); be = min(e.x * 0.35, e.y); bl = l; }
        }
    }
    gap = (1.0 - smoothstep(0.0, 0.05, be)) * det;
    float streak = value_noise(bl * vec2(0.7, 9.0) + bid * 31.0);
    float t = (bz < 0.0 ? 0.78 : 0.84 + 0.24 * bid) + 0.10 * (streak - 0.5) * det;
    vec3 hue = mix(vec3(1.04, 1.0, 0.88), vec3(0.96, 0.93, 0.92), fract(bid * 7.3));
    return hue * t;
}

// plain ink stencil on an OSB face every 48 in: an outlined box, three bars and a row of dots (no glyphs)
float fr_stencil(vec2 p, float seed, float fw) {
    vec2 l = vec2(mod(p.x + seed * 48.0, 48.0) - 24.0, p.y);
    float aa = max(fw, 0.02);
    vec2 bh = vec2(4.5, 1.2);
    vec2 d = abs(l) - bh;
    float box = max(d.x, d.y);
    float outline = 1.0 - smoothstep(0.06, 0.06 + aa, abs(box));
    float bars = 0.0;
    for (int i = 0; i < 3; ++i) {
        vec2 bc = vec2(-2.6 + 2.6 * float(i), 0.25);
        vec2 e = abs(l - bc) - vec2(1.0, 0.28);
        bars = max(bars, 1.0 - smoothstep(0.0, aa, max(e.x, e.y)));
    }
    float dots = 0.0;
    for (int i = 0; i < 5; ++i) {
        dots = max(dots, 1.0 - smoothstep(0.12, 0.12 + aa, length(l - vec2(-3.2 + 1.6 * float(i), -0.65))));
    }
    float wear = 0.55 + 0.45 * value_noise(l * 2.3 + seed * 11.0);
    return clamp(max(outline, max(bars, dots)) * wear, 0.0, 1.0);
}

void proc_framing(vec2 uv, vec3 T, vec3 B, vec3 Nn, mat3 tbn, inout Surface s) {
    vec4 fr = bad_v(u_frame) ? vec4(1.0, 0.5, 0.0, 0.0) : u_frame;
    int typ = int(clamp(fr.x, 0.0, 4.0) + 0.5);
    if (typ < 1) typ = 1;
    float species = clamp(fr.y, 0.0, 1.0);
    float lt = length(T), lb = length(B);
    float seed = 0.0;
    if (!bad_f(lt) && !bad_f(lb) && lt > 1e-6 && lb > 1e-6) seed = clamp(lb / lt - 1.0, 0.0, 0.999);
    if (bad_v(uv)) uv = vec2(0.0);
    uv = clamp(uv, vec2(-1e5), vec2(1e5));
    vec3 a = (lt > 1e-6 && !bad_v(T)) ? T / lt : vec3(1.0, 0.0, 0.0);
    bool endf = abs(dot(a, Nn)) > 0.7;
    vec3 b1, b2;
    fr_frame(a, b1, b2);
    float fw = max(max(fwidth(uv.x), fwidth(uv.y)), 1e-4);      // inches per pixel
    float det = 1.0 - smoothstep(0.06, 0.45, fw);                // fine detail fades with distance (no shimmer)
    float h1 = fract(seed * 7.13 + 0.17), h2 = fract(seed * 13.71 + 0.53), h3 = fract(seed * 3.31 + 0.71);
    vec3 col = max(u_base_color, vec3(0.0));
    // per piece: species for the mixed 'lumber' tag, brightness and a slight warm / cool shift
    float sp = (species > 0.25 && species < 0.75 && (typ == 1 || typ == 4)) ? step(0.5, h3) : species;
    col *= mix(vec3(1.02, 1.01, 0.97), vec3(1.0, 0.95, 0.90), sp);
    col *= 0.90 + 0.18 * h1;
    col *= mix(vec3(0.98, 1.0, 1.025), vec3(1.025, 1.0, 0.965), h2);
    float rough = u_roughness;
    vec2 nts = vec2(0.0);                                        // tangent-space slope (u, v)
    float ao = 1.0;
    if (typ == 1 || typ == 4) {
        float rpi = mix(10.0, 7.0, sp) * (0.8 + 0.4 * h3);          // rings per inch
        float r;
        float u = uv.x + seed * 211.0;
        float knot_k = 0.0, knot_ring = 0.0;
        if (endf) {
            vec2 pith = vec2((h1 - 0.5) * 7.0, (h2 > 0.5 ? 1.0 : -1.0) * (2.5 + 4.0 * h3));
            r = length(uv - pith);
            r += 0.04 * (value_noise(uv * 3.0 + seed * 9.0) - 0.5);
        } else {
            float cx = (h1 - 0.5) * 4.0 + 1.6 * (value_noise(vec2(u * 0.025, seed * 10.0)) - 0.5);
            float D = 1.2 + 4.0 * h2 + 1.5 * fract(dot(Nn, vec3(0.37, 0.61, 0.83)) * 3.0);
            float dv = uv.y - cx;
            r = sqrt(dv * dv + D * D) + 0.35 * (value_noise(vec2(u * 0.04, uv.y * 0.25 + seed)) - 0.5);
            // knots: one chance per 18 in cell (SPF more than fir), oval along the grain, the grain bends round
            float kp = mix(0.45, 0.30, sp);
            float ci = floor(u / 18.0);
            for (int k = -1; k <= 1; ++k) {
                float c = ci + float(k);
                float hk = fr_h(c * 1.73 + seed * 91.0);
                if (hk > kp) continue;
                float ku = (c + 0.2 + 0.6 * fr_h(c * 2.91 + seed * 37.0)) * 18.0;
                float kv = (fr_h(c * 5.13 + seed * 13.0) - 0.5) * 2.6;
                float kr = 0.22 + 0.38 * fr_h(c * 7.77 + seed * 3.0);
                vec2 kd = vec2((u - ku) / (kr * 1.7), (uv.y - kv) / kr);
                float dk = length(kd);
                knot_k = max(knot_k, 1.0 - smoothstep(0.85, 1.0 + 0.2 * fw / kr, dk));
                knot_ring = max(knot_ring, exp(-dk * dk * 0.35));
                r += 0.9 * kr * exp(-dk * dk * 0.25);
            }
        }
        if (has_map(0)) {
            // UX1: CC0 Wood049 grain (the pre-r12 lumber look) along the member: 48 in along u, stretched across
            // (the old lumber uv_scale 1 x 0.25).  It carries the grain at framing-view distances, where the
            // procedural rings below fade out; end grain keeps the rings only.
            if (!endf) {
                vec3 gt = srgb_to_linear(tex_tiled(u_albedo_map, vec2(u, uv.y) * vec2(1.0 / 48.0, 0.25 / 48.0)).rgb);
                float g = luminance(gt) / max(u_tint_ref, 1e-3);
                col *= mix(1.0, clamp(g, 0.45, 1.6), 0.9);
            }
        }
        float ring = fract(r * rpi);
        float lw = smoothstep(0.55, 0.80, ring) * (1.0 - smoothstep(0.88, 1.0, ring));   // latewood band
        float ring_k = endf ? 0.30 : 0.22;
        ring_k *= det + (1.0 - det) * 0.25;
        col *= 1.0 - ring_k * lw;
        col *= 1.0 + 0.12 * (value_noise(vec2(u * 0.18, uv.y * 1.2) + seed * 3.0) - 0.5);    // broad streaks
        if (!endf) {
            float fib = value_noise(vec2(u * 0.9, uv.y * 26.0));
            col *= 1.0 + 0.07 * (fib - 0.5) * det;
            nts.y += 0.10 * (lw - 0.4) * det;
            vec3 kc = mix(vec3(0.55, 0.36, 0.22), vec3(0.62, 0.42, 0.24), h2);
            col = mix(col, col * 0.86, 0.6 * knot_ring * det);
            col = mix(col, col * kc, knot_k);
            rough -= 0.12 * knot_k;
        } else {
            col *= 0.84;                                         // end grain soaks light
            rough += 0.08;
            // faint saw arcs across the cut
            float arc = value_noise(vec2(length(uv - vec2(-30.0, 0.0)) * 6.0, seed * 5.0));
            col *= 1.0 + 0.05 * (arc - 0.5) * det;
        }
        if (typ == 4) {
            // pressure treated: green, blotchy (uneven take-up), darker round knots and ends
            float bl = value_noise(uv * vec2(0.06, 0.5) + seed * 9.0);
            col *= mix(vec3(0.93, 1.0, 0.90), vec3(1.05, 1.0, 1.03), bl);
            col *= mix(1.0, 0.85, smoothstep(0.6, 0.95, value_noise(uv * vec2(0.03, 0.2) + 4.0 + seed)));
            if (fr.z > 0.5 && !endf) {
                // incising: staggered slits along the grain (5/16 x 1/32 in, 2 in x 3/4 in grid)
                vec2 g = vec2(u / 2.0, uv.y / 0.75);
                g.x += mod(floor(g.y), 2.0) * 0.5;
                vec2 f = (fract(g) - 0.5) * vec2(2.0, 0.75);
                float sd = max(abs(f.x) / 0.16, abs(f.y) / 0.022);
                float slit = (1.0 - smoothstep(1.0, 1.0 + 2.0 * fw / 0.16, sd)) * det;
                col *= 1.0 - 0.32 * slit;
                ao *= 1.0 - 0.2 * slit;
                nts.y += slit * (f.y > 0.0 ? 0.5 : -0.5);
            }
        }
    } else if (typ == 2) {
        // LVL: 1/8 in veneers glued flat; layer lines show on the faces that cut across the stack, a peeled veneer
        // face (long wavy figure, lathe streaks) on the faces parallel to it
        vec3 sa = fr.w > 0.5 ? b1 : b2;
        float coord;
        float vis;
        if (endf) {
            coord = fr.w > 0.5 ? uv.x : uv.y;
            vis = 1.0;
        } else {
            vec3 w = normalize(cross(Nn, a));
            vis = smoothstep(0.4, 0.7, abs(dot(w, sa)));
            coord = uv.y;
        }
        float vc = coord * 8.0 + 0.5;
        float vi = floor(vc), vf = fract(vc);
        float tone = 0.88 + 0.22 * fr_h(vi * 3.17 + seed * 29.0);
        float glue = (1.0 - smoothstep(0.0, 0.10 + 8.0 * fw, min(vf, 1.0 - vf))) * det;
        float u = uv.x + seed * 173.0;
        float streak = value_noise(vec2(u * 0.35, coord * 8.0 + vi * 0.3));
        vec3 layer = vec3(tone) * (1.0 + 0.10 * (streak - 0.5) * det);
        layer *= mix(vec3(1.0), vec3(1.03, 0.98, 0.92), fr_h(vi * 1.31 + seed * 7.0));
        layer *= 1.0 - 0.45 * glue;
        float fig = value_noise(vec2(u * 0.05, uv.y * 0.9) + seed * 4.0);
        float lathe = value_noise(vec2(u * 0.7, uv.y * 14.0));
        vec3 face = vec3(0.95 + 0.12 * fig) * (1.0 + 0.06 * (lathe - 0.5) * det);
        face *= 1.0 - 0.10 * smoothstep(0.62, 0.9, value_noise(vec2(u * 0.12, uv.y * 0.4) + 9.0));
        col *= endf ? layer * 0.86 : mix(face, layer, vis);
        if (endf) rough += 0.08;
        nts.y += 0.25 * glue * vis * (vf > 0.5 ? 1.0 : -1.0);
    } else {
        // OSB: strands on the faces, compressed strand layers on the cut ends / edges, plain stencil on the faces
        float gap;
        vec3 sa = fr.w > 0.5 ? b1 : b2;
        vec3 w = endf ? sa : normalize(cross(Nn, a));
        float edge = endf ? 1.0 : smoothstep(0.4, 0.7, abs(dot(w, sa)));   // a narrow face cut across the thickness
        vec3 strands = fr_osb(uv, seed, det, gap);
        float lc = endf ? (fr.w > 0.5 ? uv.x : uv.y) : uv.y;
        float lay = value_noise(vec2(lc * 18.0, uv.x * (endf ? 1.2 : 0.4) + uv.y * (endf ? 1.2 : 0.0)) + seed * 3.0);
        vec3 layers = vec3(0.72 + 0.40 * lay) * mix(vec3(1.04, 0.98, 0.86), vec3(0.95, 0.9, 0.88), lay);
        col *= mix(strands * (1.0 - 0.28 * gap), layers * 0.9, edge);
        ao *= 1.0 - 0.35 * gap * (1.0 - edge);
        nts += vec2(0.0, 0.35 * gap * (1.0 - edge));
        if (!endf && edge < 0.5) {
            float st = fr_stencil(uv, seed, fw);
            col = mix(col, vec3(0.06, 0.09, 0.16), 0.7 * st);
        }
        rough += 0.04 * gap;
    }
    vec3 n = normalize(vec3(nts * u_normal_strength, 1.0));
    s.N = endf ? Nn : normalize(tbn * n);
    s.albedo = clamp(col, vec3(0.0), vec3(1.0));
    if (bad_v(s.albedo)) s.albedo = clamp(max(u_base_color, vec3(0.0)), 0.0, 1.0);
    if (bad_v(s.N)) s.N = Nn;
    s.rough = bad_f(rough) ? 0.8 : clamp(rough, 0.45, 0.97);
    s.metal = 0.0;
    s.ao = bad_f(ao) ? 1.0 : clamp(ao, 0.3, 1.0);
}

Surface sample_surface(vec2 uv, vec3 Ng, vec3 T, vec3 B, vec3 V) {
    Surface s;
    vec3 Nn = normalize(Ng);
    vec3 Tn = T - Nn * dot(Nn, T);
    float tl = length(Tn);
    Tn = tl > 1e-5 ? Tn / tl : normalize(cross(abs(Nn.z) < 0.9 ? vec3(0, 0, 1) : vec3(1, 0, 0), Nn));
    vec3 Bn = cross(Nn, Tn) * (dot(cross(Nn, Tn), B) < 0.0 ? -1.0 : 1.0);
    mat3 tbn = mat3(Tn, Bn, Nn);
    vec2 uv_tile = uv;                  // repeats of the spec tile (before the set-size scale)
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
    if (u_proc == 3) proc_framing(uv, T, B, Nn, tbn, s);
    if (u_panel.w > 0.5 && !bad_v(u_panel)) panel_joints(uv_tile, s);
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
