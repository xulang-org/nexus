static const uint MAX_LIGHTS_PER_CLUSTER = 64u;

struct LightGpu { float4 position_kind; float4 direction_range; float4 radiance_inner; float4 cone; };
struct ProbeShGpu { float4 dc; float4 px; float4 py; float4 pz; };
struct DecalInstanceGpu {
    column_major float4x4 model;
    column_major float4x4 inv_model;
    float4 decal_up_angle;
    float4 albedo_opacity;
    float4 emission_rough;
    float4 meta0;
    float4 shape_layer;
};

cbuffer DecalBatchFragUniform : register(b0, space3) {
    column_major float4x4 inv_vp;
    float4 viewport_layers;
    float4 view_row2;
};

cbuffer LightingBlock : register(b1, space3) {
    float4 ambient_count; float4 eye_exposure; float4 screen_depth; float4 grid_mode; float4 log_info;
};

cbuffer IrrBlock : register(b2, space3) {
    float4 origin_nx;
    float4 spacing_ny;
    float4 dims_mode;
    float4 ao_bent_params;
    float4 shadow_mask_params;
};

Texture2DArray<float4> albedo_array_tex : register(t0, space2);
Texture2D<float> scene_depth_tex : register(t1, space2);
Texture2D<float4> scene_normal_tex : register(t2, space2);
Texture2D<float4> ao_bent_tex : register(t3, space2);
Texture2D<float4> shadow_mask_tex : register(t4, space2);

SamplerState albedo_samp : register(s0, space2);
SamplerState depth_samp : register(s1, space2);
SamplerState norm_samp : register(s2, space2);
SamplerState ao_bent_samp : register(s3, space2);
SamplerState shadow_mask_samp : register(s4, space2);

StructuredBuffer<DecalInstanceGpu> decals : register(t5, space2);
StructuredBuffer<LightGpu> lights : register(t6, space2);
StructuredBuffer<uint> cluster_counts : register(t7, space2);
StructuredBuffer<uint> cluster_indices : register(t8, space2);
StructuredBuffer<ProbeShGpu> probes : register(t9, space2);

struct Input {
    float4 position : SV_Position;
    nointerpolation uint decal_idx : TEXCOORD0;
};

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

float4 main(Input input) : SV_Target0 {
    DecalInstanceGpu d = decals[input.decal_idx];

    float2 screen_uv = clamp(input.position.xy / max(viewport_layers.xy, float2(1.0, 1.0)), float2(0.0, 0.0), float2(1.0, 1.0));
    float scene_d = scene_depth_tex.SampleLevel(depth_samp, screen_uv, 0.0).r;
    float safe_d = max(scene_d, 1e-6);

    float ndc_x = screen_uv.x * 2.0 - 1.0;
    float ndc_y = 1.0 - screen_uv.y * 2.0;
    float4 wp4 = mul(inv_vp, float4(ndc_x, ndc_y, safe_d, 1.0));
    float3 world_pos = wp4.xyz / max(wp4.w, 1e-6);

    float3 local = mul(d.inv_model, float4(world_pos, 1.0)).xyz;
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
    float3 decal_up = unit_safe(d.decal_up_angle.xyz);
    float3 n = length(scene_n_raw) > 1e-4 ? unit_safe(scene_n_raw) : decal_up;

    float angle_min = d.decal_up_angle.w, afade = 1.0;
    if (angle_min > 0.0) {
        float ndot = max(0.0, dot(n, decal_up));
        afade = smoothstep(angle_min, min(angle_min + 0.15, 0.999), ndot);
        if (afade <= 1e-4) discard;
    }

    float edge_fade = d.meta0.w, yfade = 1.0;
    if (edge_fade > 0.0) {
        yfade = 1.0 - smoothstep(max(0.0, 0.5 - edge_fade), 0.5, abs(local.y));
        if (yfade <= 1e-4) discard;
    }

    int smode = int(d.meta0.z + 0.5);
    float shape_a = 1.0;
    float2 centered = duv * 2.0 - 1.0;
    float r2 = dot(centered, centered);
    if (smode == 1) shape_a = pow(clamp(1.0 - r2, 0.0, 1.0), max(d.shape_layer.y, 0.25));
    else if (smode == 2) {
        float r = sqrt(r2), inner = clamp(d.shape_layer.x, 0.05, 0.9);
        shape_a = smoothstep(inner, inner + 0.10, r) * (1.0 - smoothstep(0.88, 1.0, r));
    }

    float4 texel = float4(1.0, 1.0, 1.0, 1.0);
    if (d.shape_layer.z >= 0.0 && viewport_layers.z > 0.5) {
        uint aw = 1u;
        uint ah = 1u;
        uint alayers = 1u;
        albedo_array_tex.GetDimensions(aw, ah, alayers);
        uint max_layer = max(alayers, 1u) - 1u;
        float layer_f = float(min(uint(d.shape_layer.z + 0.5), max_layer));
        texel = albedo_array_tex.SampleGrad(albedo_samp, float3(duv, layer_f), grad_x, grad_y);
    }
    float alpha = clamp(d.albedo_opacity.w * texel.a * shape_a * afade * yfade, 0.0, 1.0);
    if (alpha <= 1e-4) discard;

    float3 base = d.albedo_opacity.rgb * texel.rgb;
    float3 emission = d.emission_rough.rgb;
    int bmode = int(d.meta0.y + 0.5);
    if (bmode == 1) return float4((base + emission) * alpha, 0.0);

    float roughness = (bmode == 2) ? 0.9 : max(0.045, d.emission_rough.w);
    float metallic = (bmode == 2) ? 0.0 : clamp(d.meta0.x, 0.0, 1.0);

    float3 n_gi = n;
    float3 diff_ao = float3(1.0, 1.0, 1.0);
    if (ao_bent_params.w > 0.5) {
        float4 ab = ao_bent_tex.SampleLevel(ao_bent_samp, screen_uv, 0.0);
        float ao_val = clamp(ab.x, 0.0, 1.0);
        float b_l2 = dot(ab.yzw, ab.yzw);
        if (b_l2 > 1e-8) {
            float3 b_unit = ab.yzw * rsqrt(b_l2);
            float bent_str = clamp(ao_bent_params.y, 0.0, 1.0);
            n_gi = unit_safe(lerp(n, b_unit, bent_str));
            float ndb = dot(n_gi, n);
            if (ndb < 0.05) n_gi = unit_safe(n_gi + n * (0.05 - ndb));
        }
        if (ao_bent_params.x > 1e-4) {
            float ao_eff = lerp(1.0, ao_val, clamp(ao_bent_params.x, 0.0, 1.0));
            float3 base_c = clamp(base, float3(0.0, 0.0, 0.0), float3(1.0, 1.0, 1.0));
            float3 mb_a = 2.0404 * base_c - 0.3324;
            float3 mb_b = -4.7951 * base_c + 0.6417;
            float3 mb_c = 2.7552 * base_c + 0.6903;
            float3 ao_mb = ((ao_eff * mb_a + mb_b) * ao_eff + mb_c) * ao_eff;
            diff_ao = clamp(max(float3(ao_eff, ao_eff, ao_eff), ao_mb), float3(0.0, 0.0, 0.0), float3(1.0, 1.0, 1.0));
        }
    }

    float3 indirect_ambient = ambient_count.xyz;
    if (dims_mode.y > 0.5) indirect_ambient += xu_sample_irradiance(world_pos, n_gi, origin_nx, spacing_ny, dims_mode, probes) * dims_mode.z;
    float3 linear_color = indirect_ambient * base * (1.0 - metallic) * diff_ao + ((bmode == 2) ? float3(0.0, 0.0, 0.0) : emission);

    float shadow_vis = 1.0;
    int shadow_light_idx = -1;
    if (shadow_mask_params.x > 0.5) {
        shadow_light_idx = int(shadow_mask_params.y + 0.5);
        shadow_vis = clamp(shadow_mask_tex.SampleLevel(shadow_mask_samp, screen_uv, 0.0).r, 0.0, 1.0);
    }

    uint total_clusters = uint(grid_mode.x) * uint(grid_mode.y) * uint(grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
        linear_color += pbr_source_direct(base, metallic, roughness, n, world_pos, eye_exposure.xyz,
            lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
    }
    if (ambient_count.w > 0.5) {
        float view_depth = -(dot(view_row2.xyz, world_pos) + view_row2.w);
        uint cid = xu_cluster_index(input.position.xy, view_depth, screen_depth, grid_mode, log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER), base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
            linear_color += pbr_source_direct(base, metallic, roughness, n, world_pos, eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
        }
    }

    if (bmode == 2) return float4(max(linear_color, float3(0.0, 0.0, 0.0)) * 0.20 * alpha, alpha);
    return float4(max(linear_color, float3(0.0, 0.0, 0.0)) * alpha, alpha);
}
