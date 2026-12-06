// pbr.frag - opaque metal/rough Cook-Torrance GGX: sun (CSM shadowed) + IBL + SSAO.
// MRT: 0 HDR radiance (RGBA16F), 1 view normal.xyz + roughness, 2 velocity (uv delta), 3 spec weight.
#include "common.glsl"
#include "brdf.glsl"
#include "lights.glsl"
#include "csm.glsl"
#include "material.glsl"
#include "ibl.glsl"
#include "veg_mask.glsl"
#include "wet.glsl"
#include "lawn_macro.glsl"
in vec3 v_world;
in vec3 v_nrm;
in vec2 v_uv;
in vec3 v_tan;
in vec3 v_bin;
in float v_view_dist;
in vec4 v_cur_clip;
in vec4 v_prev_clip;
uniform vec3 u_cam_pos;
uniform mat4 u_view;
uniform vec3 u_emissive;
uniform float u_opacity;
uniform sampler2D u_ssao;          // screen-space AO (1 = open); white texture when off
uniform vec2 u_screen;             // target size in px
uniform sampler2D u_ssgi;          // SSAOPass screen-space bounce (rgb = E / PI), full res
uniform float u_ssgi_gain;         // 0 = off
#ifndef SSGI_CAP
#define SSGI_CAP 1.5
#endif
uniform float u_fog_density;       // per inch
uniform vec3 u_fog_color;
uniform vec4 u_ground_fade;       // ground quad: (centre x, centre z, radius, on) - fades into the fog like Phase 1
// Lawn worn-dirt strip (ground quad only): grass_scatter.lawn_dirt_mask raster over the lawn square.
uniform float u_lawn_on;           // ground quad is the lawn: broad colour patches, anti-tiling, mow stripes
uniform vec2 u_mow;
uniform float u_ground_y;          // world Y of the ground quad (weathering: splash-back band)                // mow stripes: (band width in, +/- brightness); y = 0 off
uniform float u_dirt_on;
uniform sampler2D u_dirt_mask;     // R: 1 bare dirt .. 0 lawn
uniform sampler2D u_dirt_albedo;   // Ground037 colour (sRGB)
uniform vec4 u_dirt_rect;          // plan x0, y0, 1/width, 1/height (plan = world x, -z)
uniform vec2 u_dirt_uv;            // dirt albedo repeats per inch
// task 9.3: practical (porch / wall) lights beside the exterior doors; count 0 in daylight
uniform int u_pl_count;
uniform vec4 u_pl_pos[8];          // xyz world inches, w = range
uniform vec4 u_pl_dir[8];          // outward wall normal (the fixture lights the outside half-space)
uniform vec3 u_pl_color;           // intensity * colour (irradiance = I / d^2)
uniform float u_wet;               // task 9.4: rain wetness 0..1 (look option 'wet')
uniform float u_wet_k;             // per material (pbr_materials.WET_KIND)
uniform float u_wet_pool;          // r5: puddles on flat parts (pbr_materials.WET_POOL: paving 1, deck 0.6)
uniform float u_facade_fill;      // r7: dusk sky-dome fill on vertical faces (look.facade_fill; 0 = off)
#ifndef FACADE_FILL_TINT
#define FACADE_FILL_TINT vec3(1.08, 0.97, 0.86)
#endif
#ifndef FACADE_FILL_SAT
#define FACADE_FILL_SAT 3.0         // r8: fill colour = the siding's own hue, chroma x this (t10 tint back)
#endif
#ifndef GROUND_FADE_START
#define GROUND_FADE_START 0.65
#endif
uniform float u_facade_away;      // r10: share of the dusk facade fill on walls facing away from the sun (look.facade_away; 0 = off = all)
uniform vec4 u_lap;                // r8: lap siding (pbr_materials.lap_params): x courses per uv.y (world up), y shadow, z tilt, w on
#ifndef LAP_SHADOW_W
#define LAP_SHADOW_W 0.24           // r8: shadow band under each butt, share of the course (r9: 0.16 -> 0.24, squared = soft tail)
#endif
#ifndef LAP_STREAK
#define LAP_STREAK 0.2              // r8: weathering run-off streaks kept on lap siding (= pbr_materials.LAP_STREAK)
#endif
uniform float u_ground_fill;       // r8: dusk sky fill on near-horizontal ground (look.ground_fill; 0 = off)
#ifndef GROUND_FILL_SHADE
#define GROUND_FILL_SHADE 2.0      // r9: dusk ground fill x this in the sun's shadow (lawn in the house's shadow read near-black)
#endif
#ifndef GROUND_FILL_SHADE_CAP
#define GROUND_FILL_SHADE_CAP 0.8  // QB-5b A06: the extra shadow fill <= this x the sun it replaces
#endif
uniform float u_hue_neutral;       // t818u: decking: share of the sky ambient's hue taken out on any facing (0 = off)
uniform float u_wall_neutral;      // r9: daylight walls: share of the sky ambient's hue taken out (look.wall_neutral; 0 = off)
#ifndef WALL_NEUTRAL_TINT
#define WALL_NEUTRAL_TINT vec3(1.02, 1.0, 0.97)   // r9: what's left is a hair warm, never blue
#endif
layout(location = 0) out vec4 o_color;
layout(location = 1) out vec4 o_normal_rough;
layout(location = 2) out vec2 o_velocity;
layout(location = 3) out vec4 o_spec_weight;
// r10: 1 on walls facing the (low) sun, k on walls facing away; k <= 0 or bad = off (1)
float facade_away_mul(vec3 ng, vec3 sun, float k) {
    if (!(k > 0.0) || bad_f(k)) return 1.0;
    vec2 nh = ng.xz, lh = sun.xz;
    float ln = length(nh), ll = length(lh);
    if (!(ln > 1e-3) || !(ll > 1e-3) || bad_v(lh)) return 1.0;
    float tw = dot(nh / ln, lh / ll);
    return mix(min(k, 1.0), 1.0, smoothstep(-0.6, 0.4, tw));
}

void main() {
    vec3 V = normalize(u_cam_pos - v_world);
    vec3 Ng = normalize(v_nrm);
    if (!gl_FrontFacing) Ng = -Ng;      // CAD faces can be single-sided
    Surface s = sample_surface(v_uv, Ng, v_tan, v_bin, V);
    if (u_veg_mask_on > 0.5)            // QB grass-breakup mask (ground item only)
        s.albedo = cp_veg_ground_tint(s.albedo, cp_veg_mask(vec2(v_world.x, -v_world.z)));
    if (u_lawn_on > 0.5) {
        vec2 pl = vec2(v_world.x, -v_world.z);
        // anti-tiling (task 6.1): a second, rotated 3.3x larger sample of the lawn photo modulates
        // brightness only, and the far lawn eases to the photo's mean colour, so the 5 ft repeat
        // never lines up into a visible grid
        if (has_map(0)) {
            vec3 avg = srgb_to_linear(textureLod(u_albedo_map, vec2(0.5), 16.0).rgb);
            vec2 uvm = mat2(0.8, -0.6, 0.6, 0.8) * (v_uv * u_uv_scale) * 0.3 + vec2(0.37, 0.11);
            vec3 mac = srgb_to_linear(texture(u_albedo_map, uvm, u_lod_bias).rgb);
            s.albedo *= mix(1.0, clamp(luminance(mac) / max(luminance(avg), 1e-3), 0.6, 1.5), 0.55);
            float far = smoothstep(500.0, 2600.0, v_view_dist);
            s.albedo = mix(s.albedo, avg * u_base_color, 0.65 * far);
        }
        // broad lawn patches (25 ft / 8 ft): yellower and bluer-darker areas so the far lawn
        // is not one flat swatch; the blades carry their own per-blade variation
        float a = value_noise(pl / 300.0), b = value_noise(pl / 96.0 + 17.0);
        vec3 tint = mix(vec3(0.86, 0.95, 0.92), vec3(1.12, 1.06, 0.78), smoothstep(0.2, 0.8, a));
        s.albedo *= tint * (0.88 + 0.24 * b);
        // r5 macro variation (lawn_macro.glsl = grass_scatter.lawn_macro): ~100-700 ft hue / value
        // drifts, and the mow bands meander and fade in and out (weaker far away), so the far
        // lawn has no repeating stripe
        vec4 mac = cp_lawn_macro(pl);
        s.albedo *= cp_lawn_macro_tint(mac);
        if (u_mow.y > 0.0 && u_mow.x > 0.0) {   // same bands as grass_scatter.mow_stripe_macro
            float fade = mix(1.0, 0.45, smoothstep(600.0, 3000.0, v_view_dist));
            s.albedo *= 1.0 + u_mow.y * mac.y * fade * clamp(sin((pl.x + mac.x) * PI / u_mow.x) * 6.0, -1.0, 1.0);
        }
    }
    float lap_k = 0.0;                  // r8: lap siding (streaks cut); course shading fades with distance
    if (u_lap.w > 0.5 && u_lap.x > 0.0 && !bad_f(u_lap.x + u_lap.y + u_lap.z)) {
        lap_k = 1.0;
        float vert = 1.0 - smoothstep(0.35, 0.75, abs(Ng.y));
        float c = v_uv.y * min(u_lap.x, 4096.0);   // courses along world up (scene3d v = up on walls)
        float t = fract(c);
        float fw = max(fwidth(c), 1e-4);
        float vis = (1.0 - smoothstep(0.25, 0.6, fw)) * vert;   // fades before a course is ~2 px (no moire)
        float sh = smoothstep(1.0 - LAP_SHADOW_W - fw, 1.0 - 0.5 * fw, t);   // under the next course's butt
        sh *= sh;                                                             // r9: dark at the butt, soft tail
        float lip = 1.0 - smoothstep(0.0, 0.05 + fw, t);                      // the butt edge catches light
        float ks = clamp(u_lap.y, 0.0, 1.0) * sh * vis;
        s.albedo *= (1.0 - 0.5 * ks) * (1.0 + 0.06 * lip * vis);
        s.ao *= 1.0 - ks;
        s.N = normalize(s.N + WORLD_UP * clamp(u_lap.z, -0.5, 0.5) * vis);
    }
    float dirt_m = 0.0;                 // r6: bare soil amount (wets like soil)
    if (u_dirt_on > 0.5) {
        vec2 pl = vec2(v_world.x, -v_world.z);
        vec2 muv = (pl - u_dirt_rect.xy) * u_dirt_rect.zw;
        float m = 0.0;
        if (all(greaterThan(muv, vec2(0.0))) && all(lessThan(muv, vec2(1.0))))
            m = texture(u_dirt_mask, muv).r;
        if (m > 0.004) {                // almost all lawn pixels stop here (no noise, no dirt fetch)
            // small-scale break-up: grass tufts poke into the dirt, bare spots into the lawn edge
            float n = value_noise(pl * 0.07) * 0.55 + value_noise(pl * 0.23) * 0.3 + value_noise(pl * 0.9) * 0.15;
            m = smoothstep(0.3, 0.7, m + (n - 0.5) * 1.1 * m * (1.0 - m) * 4.0);
        }
        if (m > 0.0) {
            vec3 dirt = srgb_to_linear(texture(u_dirt_albedo, pl * u_dirt_uv, u_lod_bias).rgb);
            s.albedo = mix(s.albedo, dirt * vec3(0.80, 0.68, 0.54), m);   // warm, darker soil
            s.rough = mix(s.rough, 0.96, m);
            s.N = normalize(mix(s.N, Ng, 0.6 * m));
            dirt_m = m;
        }
    }
    if (u_weather > 0.0) {
        // task 6.3 weathering, world space (no UV seams, nothing repeats with the texture):
        // splash-back grime at the wall foot (ragged top), run-off streaks on vertical faces,
        // broad fading; all scaled by the material's weather amount
        float w = u_weather;
        float vert = 1.0 - smoothstep(0.35, 0.7, abs(Ng.y));
        vec2 wp = vec2(v_world.x + v_world.z, v_world.y);
        float h = v_world.y - u_ground_y;
        float edge = 14.0 + 12.0 * value_noise(vec2(wp.x * 0.06, 3.7));
        float foot = (1.0 - smoothstep(0.0, edge, h)) * vert * step(-2.0, h);
        float st = value_noise(vec2(wp.x * 0.3, wp.y * 0.006)) * value_noise(vec2(wp.x * 0.07, wp.y * 0.012 + 5.0));
        float streak = smoothstep(0.3, 0.7, st) * vert * mix(1.0, LAP_STREAK, lap_k);   // r8: not across laps
        float blot = value_noise(v_world.xz * 0.004 + v_world.y * 0.003 + 7.0);
        s.albedo *= mix(vec3(1.0), vec3(0.60, 0.53, 0.44), 0.7 * w * foot);
        s.albedo *= 1.0 - 0.16 * w * streak;
        s.albedo *= 1.0 + w * (0.08 * blot - 0.05);
        s.rough = min(1.0, s.rough + 0.15 * w * max(foot, streak));
        s.ao *= 1.0 - 0.25 * w * foot;
    }
    float wet_k = max(u_wet_k, WET_SOIL_K * dirt_m);   // r6: bare soil in the lawn wets like soil
    float puddle = 0.0, film = 0.0;
    if (u_wet > 0.0 && wet_k > 0.0)      // task 9.4 (wet.glsl)
        cp_wet_pool_m(s.albedo, s.rough, s.N, s.spec, s.metal, Ng, v_world, u_wet, wet_k, u_wet_pool, puddle, film);
    vec3 L = normalize(u_sun_dir);
    float sh = csm_shadow(v_world, Ng, L, v_view_dist);
    vec3 sun_direct = brdf_direct(s.N, V, L, s.albedo, s.metal, s.rough, s.spec) * u_sun_color;
    vec3 col = sun_direct * sh;
    for (int i = 0; i < 8; ++i) {
        if (i >= u_pl_count) break;
        vec3 d = u_pl_pos[i].xyz - v_world;
        float d2 = dot(d, d), r2 = u_pl_pos[i].w * u_pl_pos[i].w;
        if (!(d2 < r2)) continue;           // also skips NaN
        vec3 Lp = d * inversesqrt(max(d2, 1e-4));
        float win = saturate(1.0 - (d2 / r2) * (d2 / r2));
        float hemi = smoothstep(-0.7, 0.15, dot(-Lp, u_pl_dir[i].xyz));   // r5: washes the wall it hangs on
        col += brdf_direct(s.N, V, Lp, s.albedo, s.metal, s.rough, s.spec) * u_pl_color
             * (win * win * hemi / max(d2, 16.0));
    }
    float ssao = unit_safe(texture(u_ssao, gl_FragCoord.xy / u_screen).r, 1.0);
    vec3 specw;
    vec3 amb = ibl_ambient(v_world, s.N, V, s.albedo, s.metal, s.rough, s.spec, s.ao * ssao, specw);
    // r9: on walls in daylight the blue sky dome (and the green lawn bounce below) tinted white siding
    // blue / its lap edges yellow-green; keep the light's strength, take its hue out, keep the albedo's
    float wall_n = 0.0;
    if (u_wall_neutral > 0.0 && !bad_f(u_wall_neutral))
        wall_n = min(u_wall_neutral, 1.0) * (1.0 - smoothstep(0.35, 0.75, abs(Ng.y))) * (1.0 - s.metal);
    if (u_hue_neutral > 0.0 && !bad_f(u_hue_neutral))      // t818u: deck boards in shade keep their own colour
        wall_n = max(wall_n, min(u_hue_neutral, 1.0) * (1.0 - s.metal));
    vec3 a_hue = s.albedo / max(luminance(s.albedo), 1e-3) * WALL_NEUTRAL_TINT;
    if (wall_n > 0.0)
        amb = hdr_safe(mix(amb, a_hue * luminance(amb), wall_n));
    col += amb;
    if (u_facade_fill > 0.0 && !bad_f(u_facade_fill)) {   // r7: dusk facade fill (walls only, not ground / roof / sky)
        float wall = 1.0 - smoothstep(0.35, 0.75, abs(Ng.y));
        vec3 dome = 0.5 * (irradiance(s.N) + irradiance(WORLD_UP));
        dome = mix(dome, vec3(luminance(dome)) * FACADE_FILL_TINT, 0.6);   // pink dusk sky -> soft warm grey
        // r8: tinted by the surface albedo with its chroma boosted, so the siding keeps its colour
        // (r7's grey fill alone took facade saturation 0.317 -> 0.188)
        vec3 ftint = max(mix(vec3(luminance(s.albedo)), s.albedo, FACADE_FILL_SAT), vec3(0.0));
        // r10: the dusk glow is on the sun's side of the sky; walls facing away get u_facade_away of it
        float away = facade_away_mul(Ng, u_sun_dir, u_facade_away);
        col += hdr_safe(dome) * ftint * (1.0 - s.metal) * s.ao * ssao * max(u_ibl_intensity, 0.0)
             * min(u_facade_fill, 8.0) * wall * away;
    }
    if (u_ground_fill > 0.0 && !bad_f(u_ground_fill)) {   // r8: dusk sky fill on the lawn / ground / paving
        float flat_up = smoothstep(0.75, 0.95, Ng.y);
        vec3 sky_up = hdr_safe(irradiance(WORLD_UP));
        vec3 gfill = sky_up * s.albedo * (1.0 - s.metal) * s.ao * ssao * max(u_ibl_intensity, 0.0)
                   * min(u_ground_fill, 8.0) * flat_up;
        // r9: more fill in the sun's shadow; QB-5b A06: the extra never exceeds GROUND_FILL_SHADE_CAP x
        // the sun the shadow took away (no shadow brighter than the sunlit ground beside it)
        col += gfill + min(gfill * (mix(GROUND_FILL_SHADE, 1.0, unit_safe(sh, 1.0)) - 1.0),
                           max(sun_direct, vec3(0.0)) * GROUND_FILL_SHADE_CAP * (1.0 - unit_safe(sh, 1.0)));
    }
    if (u_ssgi_gain > 0.0) {            // one-bounce GI (soffits, porch ceilings, wall feet)
        vec3 gi = hdr_safe(texture(u_ssgi, gl_FragCoord.xy / u_screen).rgb) * s.albedo * (1.0 - s.metal) * s.ao * u_ssgi_gain;
        if (wall_n > 0.0) gi = hdr_safe(mix(gi, a_hue * luminance(gi), wall_n));   // r9: no green lawn bounce on walls
        // energy cap (task 7.3): the screen-space bounce saturates softly at SSGI_CAP x the
        // pixel's sky ambient, so a sunlit lawn can tint a wall but never blow it out
        float gl = luminance(gi), cap = SSGI_CAP * max(luminance(amb), 0.0) + 1e-4;
        col += gl > 1e-6 ? gi * (cap * (1.0 - exp(-gl / cap)) / gl) : gi;
    }
    if (film > 0.0)                     // r6: wet roof slopes: sky sheen of the water film
        cp_film_reflect(col, specw, V, s.N, film, s.rough, u_ibl_intensity);
    if (puddle > 0.0)                   // r6: puddles mirror the sky (Schlick), SSR swaps in hits
        cp_puddle_reflect(col, specw, V, Ng, puddle, u_ibl_intensity);
    col += u_emissive;
    float fog = 1.0 - exp(-u_fog_density * v_view_dist);
    if (u_ground_fade.w > 0.5) {
        float r = length(v_world.xz - u_ground_fade.xy);
        // r10: the fade starts at GROUND_FADE_START (was 0.45) x the radius: the lawn runs on toward the
        // horizon ring (sky.frag) instead of a wide flat fog band
        fog = max(fog, smoothstep(GROUND_FADE_START * u_ground_fade.z, 0.95 * u_ground_fade.z, r));
    }
    col = mix(col, u_fog_color, fog);
    o_color = vec4(hdr_safe(col), u_opacity);         // task 8.6: never NaN / Inf / < 0 into HDR
    o_normal_rough = vec4(normalize(mat3(u_view) * s.N) * 0.5 + 0.5, s.rough);
    vec2 cur = v_cur_clip.xy / v_cur_clip.w, prev = v_prev_clip.xy / v_prev_clip.w;
    o_velocity = (cur - prev) * 0.5;
    o_spec_weight = vec4(specw * (1.0 - fog), s.metal);
}
