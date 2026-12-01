// ibl.glsl - split-sum image based lighting + box-projected reflection probe.
#ifndef DENNGL_IBL
#define DENNGL_IBL
uniform sampler2D u_irradiance;     // equirect (Z up)
uniform sampler2D u_prefilter;      // row atlas: u_prefilter_levels equirect rows, roughness 0..1
uniform sampler2D u_brdf_lut;
uniform int u_prefilter_levels;
uniform float u_ibl_intensity;
// r7: per-fragment cap on the IBL specular weight (1 = off).  wet.glsl lowers it on wet flat paving
// away from puddles, so the grazing sky reflection cannot cancel the wet darkening at eye level.
float cp_specw_cap = 1.0;
uniform vec3 u_ambient_sh[9];       // irradiance SH (Low tier: used instead of the irradiance cube)
uniform int u_use_sh;
// Sky / ground bounce probe (task 6.2): rgb = radiance / PI leaving the lit ground around the
// lot (ground albedo x (sun on the ground + sky)), in irradiance-map units; w = 1 on.  The
// lower hemisphere of the env (HDRI / analytic sky) is far too dark for a sunlit lawn, so
// soffits, porch ceilings and other down-facing surfaces read flat; irradiance() replaces that
// lower half with the probe, weighted by the ground's view factor (1 - N.y) / 2.
uniform vec4 u_bounce;
// one reflection probe per building (box projected); u_probe_on = 0 -> env only
uniform samplerCube u_probe;
uniform int u_probe_on;
uniform vec3 u_probe_min;
uniform vec3 u_probe_max;
uniform vec3 u_probe_pos;

// returns irradiance / PI (same convention as the irradiance map: diffuse = value * albedo)
vec3 sh_irradiance(vec3 nw) {
    vec3 n = world_to_zup(nw);       // SH is projected in plan Z-up space (sky_ibl.sh9_project)
    return INV_PI * max(u_ambient_sh[0] * 0.886227
         + u_ambient_sh[1] * 1.023328 * n.y + u_ambient_sh[2] * 1.023328 * n.z + u_ambient_sh[3] * 1.023328 * n.x
         + u_ambient_sh[4] * 0.858086 * n.x * n.y + u_ambient_sh[5] * 0.858086 * n.y * n.z
         + u_ambient_sh[6] * 0.247708 * (3.0 * n.z * n.z - 1.0)
         + u_ambient_sh[7] * 0.858086 * n.x * n.z + u_ambient_sh[8] * 0.429043 * (n.x * n.x - n.y * n.y), 0.0);
}
vec3 box_project(vec3 wp, vec3 R) {
    vec3 a = (u_probe_max - wp) / R;
    vec3 b = (u_probe_min - wp) / R;
    vec3 f = max(a, b);
    float t = min(min(f.x, f.y), f.z);
    return normalize(wp + R * t - u_probe_pos);
}
vec3 env_prefilter(vec3 R, float rough) {
    vec2 uv = dir_to_equirect(R, 0.0);
    float rows = float(u_prefilter_levels);
    float hv = 0.5 / float(textureSize(u_prefilter, 0).y) * rows;
    uv.y = clamp(uv.y, hv, 1.0 - hv);
    float f = saturate(rough) * (rows - 1.0);
    float i0 = floor(f), i1 = min(i0 + 1.0, rows - 1.0);
    vec3 a = textureLod(u_prefilter, vec2(uv.x, (i0 + uv.y) / rows), 0.0).rgb;
    vec3 b = textureLod(u_prefilter, vec2(uv.x, (i1 + uv.y) / rows), 0.0).rgb;
    return mix(a, b, f - i0);
}
vec3 env_irradiance(vec3 N) {
    return u_use_sh != 0 ? sh_irradiance(N) : textureLod(u_irradiance, dir_to_equirect(N, 0.0), 0.0).rgb;
}
vec3 irradiance(vec3 N) {
    vec3 e = env_irradiance(N);
    if (u_bounce.w > 0.5) {
        // task 7.3: the lower half of the env is the sky model's generic grey ground; replace it
        // with the probe's lit-ground colour (lawn albedo x warm sun + sky), so surfaces facing
        // the lawn take its green-warm bounce (view factor x radiance).  Luminance: the larger
        // of the two, so a dim lawn re-tints the bounce without darkening shaded walls, and no
        // energy is added beyond what the env or the probe already carries
        float gv = saturate(0.5 - 0.5 * N.y);                     // ground view factor (Y up)
        vec3 dn = env_irradiance(-WORLD_UP);
        vec3 gb = u_bounce.rgb * max(1.0, luminance(dn) / max(luminance(u_bounce.rgb), 1e-5));
        e = max(e + (gb - dn) * gv, vec3(0.0));
    }
    return e;
}
vec3 env_specular(vec3 wp, vec3 R, float rough) {
    vec3 env = env_prefilter(R, rough);
    float lod = rough * 6.0;
    if (u_probe_on != 0 && all(greaterThan(wp, u_probe_min)) && all(lessThan(wp, u_probe_max))) {
        vec3 pr = textureLod(u_probe, box_project(wp, R), lod).rgb;
        env = mix(env, pr, 1.0 - rough * 0.5);
    }
    return env;
}
// Returns ambient diffuse + specular. spec_weight (F0*A+B) is also returned for SSR compositing.
vec3 ibl_ambient(vec3 wp, vec3 N, vec3 V, vec3 albedo, float metal, float rough, float spec, float ao,
                 out vec3 spec_weight) {
    float NoV = max(dot(N, V), 1e-4);
    vec3 f0 = mix(vec3(0.16 * spec * spec), albedo, metal);
    vec3 F = F_SchlickRoughness(NoV, f0, rough);
    vec2 ab = texture(u_brdf_lut, vec2(NoV, rough)).rg;
    spec_weight = f0 * ab.x + ab.y;
    float cap = bad_f(cp_specw_cap) ? 1.0 : clamp(cp_specw_cap, 0.0, 1.0);
    spec_weight = min(spec_weight, vec3(cap));                   // r7: wet paving cap
    vec3 irr = irradiance(N);
    vec3 diffuse = irr * albedo * (1.0 - metal) * (1.0 - F);
    vec3 R = reflect(-V, N);
    vec3 specular = env_specular(wp, R, rough) * spec_weight;
    // specular occlusion (Lagarde) from AO
    float so = saturate(pow(NoV + ao, exp2(-16.0 * rough - 1.0)) - 1.0 + ao);
    return (diffuse * ao + specular * so) * u_ibl_intensity;
}
#endif
