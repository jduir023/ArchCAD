// props_lot.frag - QB: lot props, CP's BRDF + CSM + IBL ambient, CP's exp fog, MRT like pbr.frag.
// QB-15x15: rain exactly as pbr.frag does it on CP's paving (wet.glsl, included after ibl.glsl so
// u_puddle / cp_puddle_reflect / cp_film_reflect exist): cp_wet_pool_m darkens / saturates / glosses
// the finish by its per-vertex (wet_k, pool) and returns the puddle mask, the puddle mirrors the sky.
// u_wet = 0 (dry) skips all of it: the dry render is unchanged.
#include "common.glsl"
#include "brdf.glsl"
#include "lights.glsl"
#include "csm.glsl"
#include "ibl.glsl"
#include "wet.glsl"
in vec3 v_world;
in vec3 v_nrm;
in vec3 v_col;
in vec2 v_rm;
in vec4 v_wet;
in float v_view_dist;
in vec4 v_cur_clip;
in vec4 v_prev_clip;
uniform vec3 u_cam_pos;
uniform mat4 u_view;
uniform float u_fog_density;
uniform vec3 u_fog_color;
uniform float u_wet;               // CP task 9.4: Frame.targets['wet'] (look option 'wet')
layout(location = 0) out vec4 o_color;
layout(location = 1) out vec4 o_normal_rough;
layout(location = 2) out vec2 o_velocity;
layout(location = 3) out vec4 o_spec_weight;
void main() {
    vec3 N = normalize(v_nrm);
    vec3 V = normalize(u_cam_pos - v_world);
    if (dot(N, V) < 0.0) N = -N;                       // wires / dish shell are two-sided
    vec3 L = normalize(u_sun_dir);
    float rough = clamp(v_rm.x, 0.05, 1.0), metal = v_rm.y;
    vec3 albedo = v_col;
    vec3 Ng = N;
    float spec = 0.5, puddle = 0.0, film = 0.0;
    if (u_wet > 0.0 && v_wet.x > 0.0) {        // wet.glsl, same call as pbr.frag
        float r0 = rough, s0 = spec;
        cp_wet_pool_m(albedo, rough, N, spec, metal, Ng, v_world, u_wet, v_wet.x, v_wet.y, puddle, film);
        // lot.MATTE_WET (mulch, potting soil, leaves): CP's darkening, only part of the water-film gloss
        float g = clamp(v_wet.w, 0.0, 1.0);
        rough = mix(r0, rough, g);
        spec = mix(s0, spec, g);
        film *= clamp(v_wet.z, 0.0, 1.0);
    }
    float sh = csm_shadow(v_world, Ng, L, v_view_dist);
    vec3 col = brdf_direct(N, V, L, albedo, metal, rough, spec) * u_sun_color * sh;
    vec3 specw;
    col += ibl_ambient(v_world, N, V, albedo, metal, rough, spec, 1.0, specw);
    if (film > 0.0)
        cp_film_reflect(col, specw, V, N, film, rough, u_ibl_intensity);
    if (puddle > 0.0)                           // the drive's puddles mirror the sky (SSR swaps in hits)
        cp_puddle_reflect(col, specw, V, Ng, puddle, u_ibl_intensity);
    float fog = 1.0 - exp(-u_fog_density * v_view_dist);
    col = mix(col, u_fog_color, fog);
    o_color = vec4(col, 1.0);
    o_normal_rough = vec4(normalize(mat3(u_view) * N) * 0.5 + 0.5, rough);
    o_velocity = (v_cur_clip.xy / v_cur_clip.w - v_prev_clip.xy / v_prev_clip.w) * 0.5;
    o_spec_weight = vec4(specw * (1.0 - fog), metal);
}
