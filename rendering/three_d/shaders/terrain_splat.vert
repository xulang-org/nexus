#version 450

layout(location = 0) in vec3 position;
layout(location = 1) in vec4 color;
layout(location = 2) in vec3 normal;
layout(location = 3) in vec2 uv;
layout(location = 4) in vec4 tangent;

layout(set = 1, binding = 0, std140) uniform TerrainVertUniform {
    mat4 view_proj;
    mat4 model;
    mat4 view;
} u;

layout(location = 0) out vec4 vertex_color;
layout(location = 1) out vec3 world;
layout(location = 2) out vec3 world_normal;
layout(location = 3) out vec2 splat_uv;
layout(location = 4) out float view_depth;

void main() {
    vec4 world4 = u.model * vec4(position, 1.0);
    gl_Position = u.view_proj * world4;
    vertex_color = color;
    world = world4.xyz;
    vec3 c0 = u.model[0].xyz;
    vec3 c1 = u.model[1].xyz;
    vec3 c2 = u.model[2].xyz;
    vec3 cof0 = cross(c1, c2);
    vec3 cof1 = cross(c2, c0);
    vec3 cof2 = cross(c0, c1);
    float det = dot(c0, cof0);
    vec3 wn_raw = cof0 * normal.x + cof1 * normal.y + cof2 * normal.z;
    if (det < 0.0) wn_raw = -wn_raw;
    world_normal = normalize(wn_raw);
    splat_uv = uv;
    view_depth = -(u.view * vec4(world4.xyz, 1.0)).z;
}
