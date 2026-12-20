#version 450

struct MeshletGpu {
    vec4 bound_sphere;
    vec4 cone;
    uvec4 info;
};

struct MeshletInstanceGpu {
    mat4 model;
    mat4 normals;
    vec4 scale_info;
    vec4 base_metallic;
    vec4 emission_roughness;
    vec4 maps_normal;
    vec4 surface;
    vec4 uv_rect;
};

layout(location = 0) in vec3 position;
layout(location = 1) in vec4 color;
layout(location = 2) in vec3 normal;
layout(location = 3) in vec2 uv;
layout(location = 4) in vec4 tangent;
layout(location = 5) in uint draw_id;

layout(set = 1, binding = 0, std140) uniform ViewUniform {
    mat4 view_proj;
    mat4 view;
    vec4 flags;
} u;

layout(set = 0, binding = 0, std430) readonly buffer MeshletsBuf { MeshletGpu meshlets[]; };
layout(set = 0, binding = 1, std430) readonly buffer InstancesBuf { MeshletInstanceGpu instances[]; };

layout(location = 0) flat out uint meshlet_id;
layout(location = 1) flat out uint cull_mode;

void main() {
    MeshletGpu m = meshlets[draw_id];
    MeshletInstanceGpu inst = instances[m.info.x];
    gl_Position = u.view_proj * (inst.model * vec4(position, 1.0));
    meshlet_id = draw_id;
    bool two_sided = (u.flags.x > 0.5) || (inst.maps_normal.w > 0.5);
    cull_mode = two_sided ? 0u : ((inst.scale_info.w < 0.0) ? 2u : 1u);
}
