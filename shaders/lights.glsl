// lights.glsl - sun uniforms shared by sky, PBR, grass and glass (ADAPT(P0): from Frame.sun).
#ifndef DENNGL_LIGHTS
#define DENNGL_LIGHTS
uniform vec3 u_sun_dir;             // toward the sun, world (Quick frame, Y up), normalized
uniform vec3 u_sun_color;           // linear irradiance scale
#endif
