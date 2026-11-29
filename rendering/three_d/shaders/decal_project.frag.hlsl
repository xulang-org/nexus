static const uint MAX_LIGHTS_PER_CLUSTER = 64u;

struct LightGpu { float4 position_kind; float4 direction_range; float4 radiance_inner; float4 cone; };
struct ProbeShGpu { float4 dc; float4 px; float4 py; float4 pz; };

cbuffer DecalFragUniform : register(b0, space3) {
    column_major float4x4 inv_vp;
    column_major float4x4 inv_model;
    float4 decal_up_angle;
    float4 albedo_opacity;
    float4 emission_rough;
    float4 meta0;
    float4 viewport_shape;
    float4 view_row2;
};

cbuffer LightingBlock : register(b1, space3) {
    float4 ambient_count; float4 eye_exposure; float4 screen_depth; float4 grid_mode; float4 log_info;
};

cbuffer IrrBlock : register(b2, space3) {
    float4 origin_nx; float4 spacing_ny; float4 dims_mode;
};

Texture2D<float4> albedo_tex : register(t0, space2);
Texture2D<float> scene_depth_tex : register(t1, space2);
Texture2D<float4> scene_normal_tex : register(t2, space2);
SamplerState albedo_samp : register(s0, space2);
SamplerState depth_samp : register(s1, space2);
SamplerState norm_samp : register(s2, space2);

StructuredBuffer<LightGpu> lights : register(t3, space2);
StructuredBuffer<uint> cluster_counts : register(t4, space2);
StructuredBuffer<uint> cluster_indices : register(t5, space2);
StructuredBuffer<ProbeShGpu> probes : register(t6, space2);

#define XU_INLINE
#define XU_VEC2 float2
#define XU_VEC3 float3
#define XU_VEC4 float4
#define XU_MIX lerp
#define XU_FINITE isfinite
#define XU_PROBE_PARAMS , StructuredBuffer<ProbeShGpu> probes
#define XU_PROBE_AT(idx) probes[idx]
#include "pbr_common.inc"
#include "cluster_common.inc"
#include "irradiance_common.inc"

float4 main(float4 pos : SV_Position) : SV_Target0 {
    float2 screen_uv = clamp(pos.xy / max(viewport_shape.xy, float2(1.0, 1.0)), float2(0.0, 0.0), float2(1.0, 1.0));
    float scene_d = scene_depth_tex.SampleLevel(depth_samp, screen_uv, 0.0).r;
    float safe_d = max(scene_d, 1e-6);

    float ndc_x = screen_uv.x * 2.0 - 1.0;
    float ndc_y = 1.0 - screen_uv.y * 2.0;
    float4 wp4 = mul(inv_vp, float4(ndc_x, ndc_y, safe_d, 1.0));
    float3 world_pos = wp4.xyz / max(wp4.w, 1e-6);

    float3 local = mul(inv_model, float4(world_pos, 1.0)).xyz;
    float2 duv = float2(local.x + 0.5, local.z + 0.5);
    float2 grad_x = ddx(duv);
    float2 grad_y = ddy(duv);
    float gx_len = length(grad_x);
    if (!isfinite(gx_len)) grad_x = float2(0.0, 0.0);
    else if (gx_len > 0.125) grad_x *= (0.125 / gx_len);
    float gy_len = length(grad_y);
    if (!isfinite(gy_len)) grad_y = float2(0.0, 0.0);
    else if (gy_len > 0.125) grad_y *= (0.125 / gy_len);

    if (scene_d <= 1e-6) discard;
    if (abs(local.x) > 0.5 || abs(local.y) > 0.5 || abs(local.z) > 0.5) discard;
    float3 scene_n_raw = scene_normal_tex.SampleLevel(norm_samp, screen_uv, 0.0).xyz;
    float3 decal_up = unit_safe(decal_up_angle.xyz);
    float3 n = length(scene_n_raw) > 1e-4 ? unit_safe(scene_n_raw) : decal_up;

    float angle_min = decal_up_angle.w, afade = 1.0;
    if (angle_min > 0.0) {
        float ndot = max(0.0, dot(n, decal_up));
        afade = smoothstep(angle_min, min(angle_min + 0.15, 0.999), ndot);
        if (afade <= 1e-4) discard;
    }

    float edge_fade = meta0.w, yfade = 1.0;
    if (edge_fade > 0.0) {
        yfade = 1.0 - smoothstep(max(0.0, 0.5 - edge_fade), 0.5, abs(local.y));
        if (yfade <= 1e-4) discard;
    }

    int smode = int(meta0.z + 0.5);
    float shape_a = 1.0;
    float2 centered = duv * 2.0 - 1.0;
    float r2 = dot(centered, centered);
    if (smode == 1) shape_a = pow(clamp(1.0 - r2, 0.0, 1.0), max(viewport_shape.w, 0.25));
    else if (smode == 2) {
        float r = sqrt(r2), inner = clamp(viewport_shape.z, 0.05, 0.9);
        shape_a = smoothstep(inner, inner + 0.10, r) * (1.0 - smoothstep(0.88, 1.0, r));
    }

    float4 texel = albedo_tex.SampleGrad(albedo_samp, duv, grad_x, grad_y);
    float alpha = clamp(albedo_opacity.w * texel.a * shape_a * afade * yfade, 0.0, 1.0);
    if (alpha <= 1e-4) discard;

    float3 base = albedo_opacity.rgb * texel.rgb;
    float3 emission = emission_rough.rgb;
    int bmode = int(meta0.y + 0.5);
    if (bmode == 1) return float4((base + emission) * alpha, 0.0);

    float roughness = (bmode == 2) ? 0.9 : max(0.045, emission_rough.w);
    float metallic = (bmode == 2) ? 0.0 : clamp(meta0.x, 0.0, 1.0);
    float3 indirect_ambient = ambient_count.xyz;
    if (dims_mode.y > 0.5) indirect_ambient += xu_sample_irradiance(world_pos, n, origin_nx, spacing_ny, dims_mode, probes) * dims_mode.z;
    float3 linear_color = indirect_ambient * base * (1.0 - metallic) + ((bmode == 2) ? float3(0.0, 0.0, 0.0) : emission);

    uint total_clusters = uint(grid_mode.x) * uint(grid_mode.y) * uint(grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        linear_color += pbr_source_direct(base, metallic, roughness, n, world_pos, eye_exposure.xyz,
            lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone);
    }
    if (ambient_count.w > 0.5) {
        float view_depth = -(dot(view_row2.xyz, world_pos) + view_row2.w);
        uint cid = xu_cluster_index(pos.xy, view_depth, screen_depth, grid_mode, log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER), base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            linear_color += pbr_source_direct(base, metallic, roughness, n, world_pos, eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone);
        }
    }

    if (bmode == 2) return float4(max(linear_color, float3(0.0, 0.0, 0.0)) * 0.20 * alpha, alpha);
    return float4(max(linear_color, float3(0.0, 0.0, 0.0)) * alpha, alpha);
}
