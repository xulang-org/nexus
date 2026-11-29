#version 450
#extension GL_GOOGLE_include_directive : require

const uint MAX_LIGHTS_PER_CLUSTER = 64u;

struct LightGpu {
    vec4 position_kind;
    vec4 direction_range;
    vec4 radiance_inner;
    vec4 cone;
};

struct MaterialGpu {
    vec4 base_metallic;
    vec4 emission_roughness;
    vec4 maps_normal;
    vec4 surface;
    vec4 uv_rect;
};

layout(location = 0) in vec4 vertex_color;
layout(location = 1) in vec3 world;
layout(location = 2) in vec3 world_normal;
layout(location = 3) in vec2 texture_uv;
layout(location = 4) in vec3 world_tangent;
layout(location = 5) in vec3 world_bitangent;
layout(location = 6) in float view_depth;
layout(location = 7) flat in uint material_id;
layout(location = 8) flat in float orientation;

layout(set = 2, binding = 0, std430) readonly buffer MaterialsBuf { MaterialGpu materials[]; };
layout(set = 2, binding = 1, std430) readonly buffer LightsBuf { LightGpu lights[]; };
layout(set = 2, binding = 2, std430) readonly buffer CountsBuf { uint cluster_counts[]; };
layout(set = 2, binding = 3, std430) readonly buffer IndicesBuf { uint cluster_indices[]; };

layout(set = 3, binding = 0, std140) uniform ClusteredLighting {
    vec4 ambient_count;
    vec4 eye_exposure;
    vec4 screen_depth;
    vec4 grid_mode;
    vec4 log_info;
} l;

layout(location = 0) out vec4 output_color;

#define XU_INLINE
#define XU_VEC2 vec2
#define XU_VEC3 vec3
#define XU_VEC4 vec4
#define XU_MIX mix
#define XU_FINITE(x) (!(isnan(x) || isinf(x)))
#include "pbr_common.inc"
#include "cluster_common.inc"

void main() {
    bool surface_front = gl_FrontFacing;
    if (orientation < 0.0) surface_front = !surface_front;
    if (l.log_info.y > 0.5 && !surface_front) discard;

    MaterialGpu p = materials[material_id];
    if (p.surface.z < 0.5) { output_color = vertex_color; return; }
    vec3 base = p.base_metallic.xyz * vertex_color.xyz;
    float alpha = vertex_color.a;
    float out_alpha = 1.0;
    if (p.surface.w < -0.5) {
        out_alpha = clamp(alpha * (-p.surface.w - 1.0), 0.0, 1.0);
    } else if (p.surface.w > 0.0 && alpha < p.surface.w) {
        discard;
    }
    if (p.surface.z > 1.5) {
        vec3 clamped = clamp(base, vec3(0.0), vec3(1.0));
        output_color = vec4(srgb_channel(clamped.x), srgb_channel(clamped.y), srgb_channel(clamped.z), out_alpha);
        return;
    }

    vec3 shading_normal = world_normal;
    if (p.maps_normal.w == 1.0 && !surface_front) shading_normal = -shading_normal;

    float metallic = p.base_metallic.w;
    float roughness = max(0.045, p.emission_roughness.w);
    vec3 linear_color = l.ambient_count.xyz * base * (1.0 - metallic) + p.emission_roughness.xyz;

    uint total_clusters = uint(l.grid_mode.x) * uint(l.grid_mode.y) * uint(l.grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        linear_color += pbr_source_direct(base, metallic, roughness, shading_normal, world, l.eye_exposure.xyz,
            lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone);
    }

    if (l.ambient_count.w > 0.5) {
        uint cid = xu_cluster_index(gl_FragCoord.xy, view_depth, l.screen_depth, l.grid_mode, l.log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER);
        uint base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            linear_color += pbr_source_direct(base, metallic, roughness, shading_normal, world, l.eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone);
        }
    }

    output_color = vec4(finish_lighting(linear_color, l.eye_exposure.w), out_alpha);
}
