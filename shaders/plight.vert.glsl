// plight.vert - camera-facing glow quad per practical (porch / wall) light (CP task 9.3).
// No vertex buffer: 6 vertices per instance, gl_InstanceID picks the light.
uniform mat4 u_view_proj;
uniform vec3 u_cam_pos;
uniform vec4 u_pl_pos[8];          // xyz world (inches), w unused here
uniform float u_size;              // quad half size (inches)
out vec2 v_q;
void main() {
    const vec2 C[6] = vec2[6](vec2(-1, -1), vec2(1, -1), vec2(1, 1), vec2(-1, -1), vec2(1, 1), vec2(-1, 1));
    vec2 q = C[gl_VertexID % 6];
    vec3 p = u_pl_pos[gl_InstanceID].xyz;
    vec3 f = u_cam_pos - p;
    float lf = length(f);
    f = lf > 1e-3 ? f / lf : vec3(0.0, 0.0, 1.0);
    vec3 r = cross(vec3(0.0, 1.0, 0.0), f);
    r = dot(r, r) > 1e-6 ? normalize(r) : vec3(1.0, 0.0, 0.0);
    vec3 u = cross(f, r);
    vec3 w = p + f * min(3.0, 0.5 * lf) + (r * q.x + u * q.y) * u_size;   // pulled 3 in toward the camera
    v_q = q;
    gl_Position = u_view_proj * vec4(w, 1.0);
}
