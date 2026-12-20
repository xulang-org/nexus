static const uint MAX_LIGHTS_PER_CLUSTER = 64u;

struct LightGpu {
    float4 position_kind;
    float4 direction_range;
    float4 radiance_inner;
    float4 cone;
};

struct MaterialGpu {
    float4 base_metallic;
    float4 emission_roughness;
    float4 maps_normal;
    float4 surface;
    float4 uv_rect;
};

struct Input {
    float4 position : SV_Position;
    float4 vertex_color : TEXCOORD0;
    float3 world : TEXCOORD1;
    float3 world_normal : TEXCOORD2;
    float2 texture_uv : TEXCOORD3;
    float3 world_tangent : TEXCOORD4;
    float3 world_bitangent : TEXCOORD5;
    float view_depth : TEXCOORD6;
    nointerpolation uint material_id : TEXCOORD7;
    nointerpolation float orientation : TEXCOORD8;
};

StructuredBuffer<MaterialGpu> materials : register(t0, space2);
StructuredBuffer<LightGpu> lights : register(t1, space2);
StructuredBuffer<uint> cluster_counts : register(t2, space2);
StructuredBuffer<uint> cluster_indices : register(t3, space2);

cbuffer LightingBlock : register(b0, space3) {
    float4 ambient_count;
    float4 eye_exposure;
    float4 screen_depth;
    float4 grid_mode;
    float4 log_info;
};

#define XU_INLINE
#define XU_VEC2 float2
#define XU_VEC3 float3
#define XU_VEC4 float4
#define XU_MIX lerp
#define XU_FINITE isfinite
#include "pbr_common.inc"
#include "cluster_common.inc"

float4 main(Input input, bool is_front : SV_IsFrontFace) : SV_Target0 {
    bool surface_front = is_front;
    if (input.orientation < 0.0) surface_front = !surface_front;
    if (log_info.y > 0.5 && !surface_front) discard;

    MaterialGpu p = materials[input.material_id];
    if (p.surface.z < 0.5) return input.vertex_color;
    float3 base = p.base_metallic.xyz * input.vertex_color.xyz;
    float alpha = input.vertex_color.a;
    float out_alpha = 1.0;
    if (p.surface.w < -0.5) {
        out_alpha = clamp(alpha * (-p.surface.w - 1.0), 0.0, 1.0);
    } else if (p.surface.w > 0.0) {
        clip(alpha - p.surface.w);
    }
    if (p.surface.z > 1.5) {
        float3 clamped = saturate(base);
        return float4(srgb_channel(clamped.x), srgb_channel(clamped.y), srgb_channel(clamped.z), out_alpha);
    }

    float3 shading_normal = input.world_normal;
    if (p.maps_normal.w == 1.0 && !surface_front) shading_normal = -shading_normal;

    float metallic = p.base_metallic.w;
    float roughness = max(0.045, p.emission_roughness.w);
    float3 linear_color = ambient_count.xyz * base * (1.0 - metallic) + p.emission_roughness.xyz;

    uint total_clusters = uint(grid_mode.x) * uint(grid_mode.y) * uint(grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        linear_color += pbr_source_direct(base, metallic, roughness, shading_normal, input.world, eye_exposure.xyz,
            lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone);
    }

    if (ambient_count.w > 0.5) {
        uint cid = xu_cluster_index(input.position.xy, input.view_depth, screen_depth, grid_mode, log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER);
        uint base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            linear_color += pbr_source_direct(base, metallic, roughness, shading_normal, input.world, eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone);
        }
    }

    return float4(finish_lighting(linear_color, eye_exposure.w), out_alpha);
}
