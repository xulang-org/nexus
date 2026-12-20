static const uint MAX_LIGHTS_PER_CLUSTER = 64u;

struct LightGpu {
    float4 position_kind;
    float4 direction_range;
    float4 radiance_inner;
    float4 cone;
};

struct ProbeShGpu {
    float4 dc;
    float4 px;
    float4 py;
    float4 pz;
};

cbuffer TerrainMatUniform : register(b0, space3) {
    float4 layer_albedo[4];
    float4 layer_pbr[4];
    float4 terrain_info0;
    float4 terrain_info1;
};

cbuffer LightingBlock : register(b1, space3) {
    float4 ambient_count;
    float4 eye_exposure;
    float4 screen_depth;
    float4 grid_mode;
    float4 log_info;
};

cbuffer ShadowBlock : register(b2, space3) {
    column_major float4x4 shadow_mvp[4];
    float4 direction_bias;
    float4 shadow_filter;
    float4 shadow_depth;
    float4 camera_depth;
    float4 ranges[4];
    float4 limits;
    float4 gradient_scales;
};

cbuffer IrrBlock : register(b3, space3) {
    float4 origin_nx;
    float4 spacing_ny;
    float4 dims_mode;
    float4 ao_bent_params;
};

Texture2D<float4> splat_tex : register(t0, space2);
Texture2DArray<float4> biome_array_tex : register(t1, space2);
Texture2D<float4> shadow_texture : register(t2, space2);
Texture2D<float4> ao_bent_tex : register(t3, space2);

SamplerState splat_samp : register(s0, space2);
SamplerState biome_samp : register(s1, space2);
SamplerState shadow_samp : register(s2, space2);
SamplerState ao_bent_samp : register(s3, space2);

StructuredBuffer<LightGpu> lights : register(t4, space2);
StructuredBuffer<uint> cluster_counts : register(t5, space2);
StructuredBuffer<uint> cluster_indices : register(t6, space2);
StructuredBuffer<ProbeShGpu> probes : register(t7, space2);

struct Input {
    float4 position : SV_Position;
    float4 vertex_color : TEXCOORD0;
    float3 world : TEXCOORD1;
    float3 world_normal : TEXCOORD2;
    float2 splat_uv : TEXCOORD3;
    float view_depth : TEXCOORD4;
};

struct Output {
    float4 hdr_color : SV_Target0;
    float4 normal_roughness : SV_Target1;
};

#define XU_INLINE
#define XU_VEC2 float2
#define XU_VEC3 float3
#define XU_VEC4 float4
#define XU_MIX lerp
#define XU_FINITE isfinite
#define XU_DDX(v) ddx(v)
#define XU_DDY(v) ddy(v)
#define XU_MAT4 float4x4
#define XU_MUL(m,v) mul(m,v)
#define XU_SHADOW_RESOURCES int _xu_unused
#define XU_SHADOW_READ(uv) shadow_texture.SampleLevel(shadow_samp, uv, 0.0).r
#define XU_SHADOW_ARGS 0
#define XU_PROBE_PARAMS , StructuredBuffer<ProbeShGpu> probes
#define XU_PROBE_AT(idx) probes[idx]
#include "pbr_common.inc"
#include "cluster_common.inc"
#include "irradiance_common.inc"
#include "shadow.inc"

float xu_terrain_spec_occlusion(
    float nv,
    float3 r_geom,
    float3 b_unit,
    bool has_bent,
    float ao_val,
    float rough,
    float so_str
) {
    float so_lagarde = clamp(pow(max(nv + ao_val, 1e-5), exp2(-16.0 * rough - 1.0)) - 1.0 + ao_val, 0.0, 1.0);
    float cone_vis = 1.0;
    if (has_bent && ao_val < 0.995) {
        float theta_v = acos(sqrt(clamp(1.0 - ao_val, 0.0, 1.0)));
        float theta_s = max(0.06, rough * 1.15);
        float theta_rb = acos(clamp(dot(r_geom, b_unit), -1.0, 1.0));
        float min_edge = max(0.0, theta_v - theta_s);
        float max_edge = max(min_edge + 1e-3, theta_v + theta_s);
        cone_vis = 1.0 - smoothstep(min_edge, max_edge, theta_rb);
    }
    return lerp(1.0, so_lagarde * lerp(0.25, 1.0, cone_vis), clamp(so_str, 0.0, 1.0));
}

Output main(Input input) {
    Output output;
    float3 shading_normal = unit_safe(input.world_normal);
    if (terrain_info1.w > 1.5) {
        output.hdr_color = float4(0.0, 0.0, 0.0, 1.0);
        output.normal_roughness = float4(shading_normal, 0.85);
        return output;
    }

    float2 suv = input.splat_uv;
    if (terrain_info1.y > 0.5) {
        float2 norm_uv = clamp((input.world.xz - terrain_info0.xy) * terrain_info0.zw, float2(0.0, 0.0), float2(1.0, 1.0));
        uint sw = 1u;
        uint sh = 1u;
        splat_tex.GetDimensions(sw, sh);
        float2 tex_size = max(float2(float(sw), float(sh)), float2(1.0, 1.0));
        suv = (norm_uv * (tex_size - float2(1.0, 1.0)) + float2(0.5, 0.5)) / tex_size;
    }
    float4 w = max(splat_tex.Sample(splat_samp, suv), float4(0.0, 0.0, 0.0, 0.0));

    float2 dx_xz = ddx(input.world.xz);
    float2 dy_xz = ddy(input.world.xz);
    uint bw = 1u;
    uint bh = 1u;
    uint blayers = 1u;
    biome_array_tex.GetDimensions(bw, bh, blayers);
    uint max_layer = max(blayers, 1u) - 1u;

    float l0 = float(min(uint(max(layer_pbr[0].w, 0.0) + 0.5), max_layer));
    float l1 = float(min(uint(max(layer_pbr[1].w, 0.0) + 0.5), max_layer));
    float l2 = float(min(uint(max(layer_pbr[2].w, 0.0) + 0.5), max_layer));
    float l3 = float(min(uint(max(layer_pbr[3].w, 0.0) + 0.5), max_layer));

    float s0 = layer_albedo[0].w;
    float s1 = layer_albedo[1].w;
    float s2 = layer_albedo[2].w;
    float s3 = layer_albedo[3].w;

    float3 a0 = layer_albedo[0].rgb * biome_array_tex.SampleGrad(biome_samp, float3(input.world.xz * s0, l0), dx_xz * s0, dy_xz * s0).rgb;
    float3 a1 = layer_albedo[1].rgb * biome_array_tex.SampleGrad(biome_samp, float3(input.world.xz * s1, l1), dx_xz * s1, dy_xz * s1).rgb;
    float3 a2 = layer_albedo[2].rgb * biome_array_tex.SampleGrad(biome_samp, float3(input.world.xz * s2, l2), dx_xz * s2, dy_xz * s2).rgb;
    float3 a3 = layer_albedo[3].rgb * biome_array_tex.SampleGrad(biome_samp, float3(input.world.xz * s3, l3), dx_xz * s3, dy_xz * s3).rgb;

    if (terrain_info1.x > 0.0) {
        float sharpness = terrain_info1.x;
        float4 h = float4(
            dot(a0, float3(0.3, 0.6, 0.1)) + layer_pbr[0].z,
            dot(a1, float3(0.3, 0.6, 0.1)) + layer_pbr[1].z,
            dot(a2, float3(0.3, 0.6, 0.1)) + layer_pbr[2].z,
            dot(a3, float3(0.3, 0.6, 0.1)) + layer_pbr[3].z
        );
        float4 weighted = w * (0.25 + h * 0.75);
        float max_w = max(max(weighted.x, weighted.y), max(weighted.z, weighted.w));
        float depth_h = max(0.02, 0.25 / (1.0 + sharpness * 0.5));
        w = max(weighted - (max_w - depth_h), float4(0.0, 0.0, 0.0, 0.0));
    }

    float wsum = w.x + w.y + w.z + w.w;
    w = (wsum <= 1e-5) ? float4(1.0, 0.0, 0.0, 0.0) : (w / wsum);

    float3 base = (a0 * w.x + a1 * w.y + a2 * w.z + a3 * w.w) * input.vertex_color.rgb;
    float roughness = clamp(layer_pbr[0].x * w.x + layer_pbr[1].x * w.y + layer_pbr[2].x * w.z + layer_pbr[3].x * w.w, 0.045, 1.0);
    float metallic = clamp(layer_pbr[0].y * w.x + layer_pbr[1].y * w.y + layer_pbr[2].y * w.z + layer_pbr[3].y * w.w, 0.0, 1.0);

    float ao_val = 1.0;
    float3 diff_ao = float3(1.0, 1.0, 1.0);
    float3 n_gi = shading_normal;
    float3 b_unit = shading_normal;
    bool has_bent = false;
    float bent_str = 0.0;
    if (ao_bent_params.w > 0.5) {
        float2 px_uv = input.position.xy / max(screen_depth.xy, float2(1.0, 1.0));
        float4 ab = ao_bent_tex.SampleLevel(ao_bent_samp, px_uv, 0.0);
        ao_val = clamp(ab.x, 0.0, 1.0);
        float b_l2 = dot(ab.yzw, ab.yzw);
        if (b_l2 > 1e-8) {
            b_unit = ab.yzw * rsqrt(b_l2);
            has_bent = true;
            bent_str = clamp(ao_bent_params.y, 0.0, 1.0);
            n_gi = unit_safe(lerp(shading_normal, b_unit, bent_str));
            float ndb = dot(n_gi, shading_normal);
            if (ndb < 0.05) n_gi = unit_safe(n_gi + shading_normal * (0.05 - ndb));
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
    if (dims_mode.y > 0.5) indirect_ambient += xu_sample_irradiance(input.world, n_gi, origin_nx, spacing_ny, dims_mode, probes) * dims_mode.z;
    float3 linear_color = indirect_ambient * base * (1.0 - metallic) * diff_ao;
    if (metallic > 0.001) {
        float3 v_ind = unit_safe(eye_exposure.xyz - input.world);
        float nv_ind = clamp(dot(shading_normal, v_ind), 0.001, 0.999);
        float3 r_geom = unit_safe(reflect(-v_ind, shading_normal));
        float3 refl_dir = has_bent ? unit_safe(lerp(r_geom, reflect(-v_ind, n_gi), roughness * roughness * 0.5 * bent_str)) : r_geom;
        float spec_so = 1.0;
        if (ao_bent_params.w > 0.5 && ao_bent_params.z > 1e-4) {
            spec_so = xu_terrain_spec_occlusion(nv_ind, r_geom, b_unit, has_bent, ao_val, roughness, ao_bent_params.z);
        }
        float3 f0_ind = lerp(float3(0.04, 0.04, 0.04), base, metallic);
        float3 f_rough = f0_ind + (max(float3(1.0 - roughness, 1.0 - roughness, 1.0 - roughness), f0_ind) - f0_ind) * pow(1.0 - nv_ind, 5.0);
        float sky_t = clamp(refl_dir.y * 0.5 + 0.5, 0.0, 1.0);
        float3 env_hemi = indirect_ambient * lerp(float3(0.42, 0.40, 0.38), float3(1.50, 1.58, 1.72), sky_t);
        linear_color += env_hemi * spec_so * f_rough * metallic * (1.0 - roughness * 0.45);
    }

    float shadow_vis = 1.0;
    int shadow_light_idx = -1;
    if (shadow_filter.w > 0.5) {
        shadow_light_idx = int(shadow_filter.z);
        if (shadow_filter.w > 4.5) {
            float2 mask_uv = input.position.xy / max(screen_depth.xy, float2(1.0, 1.0));
            shadow_vis = clamp(shadow_texture.SampleLevel(shadow_samp, mask_uv, 0.0).r, 0.0, 1.0);
        } else if (shadow_filter.w > 3.5) {
            shadow_vis = cascade_shadow_visibility(input.world, input.world_normal,
                mul(shadow_mvp[0], float4(input.world, 1.0)), mul(shadow_mvp[1], float4(input.world, 1.0)),
                mul(shadow_mvp[2], float4(input.world, 1.0)), mul(shadow_mvp[3], float4(input.world, 1.0)),
                camera_depth, ranges[0], ranges[1], ranges[2], ranges[3], limits,
                direction_bias, shadow_filter, shadow_depth, gradient_scales, input.position.xy, 0);
        } else {
            shadow_vis = shadow_visibility(input.world, input.world_normal, shadow_mvp[0], direction_bias,
                shadow_filter, shadow_depth, gradient_scales.x, input.position.xy, 0);
        }
    }

    uint total_clusters = uint(grid_mode.x) * uint(grid_mode.y) * uint(grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
        linear_color += pbr_source_direct(base, metallic, roughness, shading_normal, input.world, eye_exposure.xyz,
            lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
    }
    if (ambient_count.w > 0.5) {
        uint cid = xu_cluster_index(input.position.xy, input.view_depth, screen_depth, grid_mode, log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER), base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
            linear_color += pbr_source_direct(base, metallic, roughness, shading_normal, input.world, eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
        }
    }

    output.hdr_color = (terrain_info1.w > 0.5)
        ? float4(aces_srgb(linear_color, max(terrain_info1.z, 0.01)), 1.0)
        : float4(max(linear_color, float3(0.0, 0.0, 0.0)), 1.0);
    output.normal_roughness = float4(shading_normal, roughness);
    return output;
}
