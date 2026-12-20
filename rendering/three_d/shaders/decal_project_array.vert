#version 450

struct DecalInstanceGpu {
    mat4 model;
    mat4 inv_model;
    vec4 decal_up_angle;
    vec4 albedo_opacity;
    vec4 emission_rough;
    vec4 meta0;
    vec4 shape_layer;
};

layout(location = 0) in vec3 position;

layout(set = 1, binding = 0, std140) uniform DecalBatchVertUniform {
    mat4 view_proj;
} u;

layout(set = 0, binding = 0, std430) readonly buffer DecalsBuf {
    DecalInstanceGpu decals[];
};

layout(location = 0) flat out uint decal_idx;

void main() {
    uint iid = uint(gl_InstanceIndex);
    DecalInstanceGpu d = decals[iid];
    gl_Position = u.view_proj * (d.model * vec4(position, 1.0));
    decal_idx = iid;
}
