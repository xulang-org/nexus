static const uint MAX_LIGHTS_PER_CLUSTER = 64u;

struct LightGpu { float4 position_kind; float4 direction_range; float4 radiance_inner; float4 cone; };
struct ProbeShGpu { float4 dc; float4 px; float4 py; float4 pz; };

struct Shadow {
    column_major float4x4 mvp[4];
    float4 direction_bias;
    float4 shadow_filter;
    float4 depth;
    float4 camera_depth;
    float4 ranges[4];
    float4 limits;
    float4 gradient_scales;
};

cbuffer FoliageMatUniform : register(b0, space3) {
    float4 base_rough;
    float4 tip_sss;
    float4 params;
};

cbuffer LightingBlock : register(b1, space3) {
    float4 ambient_count; float4 eye_exposure; float4 screen_depth; float4 grid_mode; float4 log_info;
};

cbuffer ShadowBlock : register(b2, space3) {
    Shadow s;
};

cbuffer IrrBlock : register(b3, space3) {
    float4 origin_nx; float4 spacing_ny; float4 dims_mode; float4 ao_bent_params;
};

Texture2D<float4> albedo_tex : register(t0, space2);
SamplerState albedo_samp : register(s0, space2);
Texture2D<float4> shadow_texture : register(t1, space2);
SamplerState shadow_sampler : register(s1, space2);
Texture2D<float4> ao_bent_tex : register(t2, space2);
SamplerState ao_bent_samp : register(s2, space2);
StructuredBuffer<LightGpu> lights : register(t3, space2);
StructuredBuffer<uint> cluster_counts : register(t4, space2);
StructuredBuffer<uint> cluster_indices : register(t5, space2);
StructuredBuffer<ProbeShGpu> probes : register(t6, space2);

struct Input {
    float4 position : SV_Position;
    float4 vertex_color : TEXCOORD0;
    float3 world : TEXCOORD1;
    float3 world_normal : TEXCOORD2;
    float2 texture_uv : TEXCOORD3;
    float3 instance_tint : TEXCOORD4;
    float height_frac : TEXCOORD5;
    float fade : TEXCOORD6;
    float view_depth : TEXCOORD7;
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
#define XU_SHADOW_RESOURCES Texture2D<float4> shadow_map, SamplerState shadow_sampling
#define XU_SHADOW_READ(uv) shadow_map.SampleLevel(shadow_sampling,uv,0.0).r
#define XU_SHADOW_ARGS shadow_map,shadow_sampling
#define XU_PROBE_PARAMS , StructuredBuffer<ProbeShGpu> probes
#define XU_PROBE_AT(idx) probes[idx]
#include "pbr_common.inc"
#include "cluster_common.inc"
#include "irradiance_common.inc"
#include "shadow.inc"

float3 foliage_light(float3 base, float roughness, float translucency, float h_frac,
    float3 normal, float3 position, float3 eye, LightGpu src) {
    float3 ldir = src.direction_range.xyz;
    float atten = 1.0;
    if (src.position_kind.w > 0.5) {
        float3 delta = src.position_kind.xyz - position;
        float d2 = dot(delta, delta), r2 = src.direction_range.w * src.direction_range.w;
        if (d2 < 1e-12 || d2 >= r2) return float3(0.0, 0.0, 0.0);
        ldir = delta / sqrt(d2);
        float rel2 = d2 / r2, edge = max(0.0, 1.0 - rel2 * rel2);
        atten = edge * edge / max(d2, 0.0001);
        if (src.position_kind.w > 1.5) {
            float cos_a = dot(src.direction_range.xyz, -ldir);
            float t = clamp((cos_a - src.cone.x) / max(src.radiance_inner.w - src.cone.x, 1e-6), 0.0, 1.0);
            atten *= t * t * (3.0 - 2.0 * t);
        }
    }
    float3 direct = pbr_direct(base, 0.0, roughness, normal, position, eye, ldir, src.radiance_inner.xyz * atten);
    float3 v = unit_safe(eye - position), l = unit_safe(ldir);
    float back_dot = clamp(dot(v, -l), 0.0, 1.0);
    float sss = pow(back_dot, 2.2) * translucency * (0.35 + 0.65 * h_frac);
    float3 translucent = base * src.radiance_inner.xyz * atten * sss * 0.45;
    return direct + translucent;
}

float bayer4x4(uint2 pt) {
    uint idx = (pt.y & 3u) * 4u + (pt.x & 3u);
    static const float tbl[16] = {
        0.0/16.0, 8.0/16.0, 2.0/16.0, 10.0/16.0,
       12.0/16.0, 4.0/16.0, 14.0/16.0, 6.0/16.0,
        3.0/16.0, 11.0/16.0, 1.0/16.0, 9.0/16.0,
       15.0/16.0, 7.0/16.0, 13.0/16.0, 5.0/16.0
    };
    return tbl[idx];
}

Output main(Input input, bool is_front : SV_IsFrontFace) {
    float2 duv_dx = ddx(input.texture_uv);
    float2 duv_dy = ddy(input.texture_uv);
    float3 n = unit_safe(input.world_normal);
    if (!is_front) n = -n;

    float shadow_vis = 1.0;
    int shadow_light_idx = -1;
    if (s.shadow_filter.w > 0.5 && s.shadow_filter.w < 4.5) {
        shadow_light_idx = int(s.shadow_filter.z);
        if (s.shadow_filter.w > 3.5) {
            shadow_vis = cascade_shadow_visibility(input.world, n,
                XU_MUL(s.mvp[0], XU_VEC4(input.world, 1.0)), XU_MUL(s.mvp[1], XU_VEC4(input.world, 1.0)),
                XU_MUL(s.mvp[2], XU_VEC4(input.world, 1.0)), XU_MUL(s.mvp[3], XU_VEC4(input.world, 1.0)),
                s.camera_depth, s.ranges[0], s.ranges[1], s.ranges[2], s.ranges[3], s.limits,
                s.direction_bias, s.shadow_filter, s.depth, s.gradient_scales, input.position.xy, shadow_texture, shadow_sampler);
        } else {
            shadow_vis = shadow_visibility(input.world, n, s.mvp[0], s.direction_bias,
                s.shadow_filter, s.depth, s.gradient_scales.x, input.position.xy, shadow_texture, shadow_sampler);
        }
    }

    if (input.fade <= 0.001) discard;
    if (params.z > 0.5 && input.fade < 0.999) {
        if (input.fade < bayer4x4(uint2(input.position.xy))) discard;
    }

    float4 texel = albedo_tex.SampleGrad(albedo_samp, input.texture_uv, duv_dx, duv_dy);
    float alpha = texel.a * input.vertex_color.a;
    if (params.x > 0.0) clip(alpha - params.x);

    if (s.shadow_filter.w > 4.5) {
        shadow_light_idx = int(s.shadow_filter.z);
        float2 mask_uv = input.position.xy / max(screen_depth.xy, float2(1.0, 1.0));
        shadow_vis = clamp(shadow_texture.SampleLevel(shadow_sampler, mask_uv, 0.0).r, 0.0, 1.0);
    }

    float3 gradient_tint = lerp(base_rough.rgb, tip_sss.rgb, clamp(input.height_frac, 0.0, 1.0));
    float ao = lerp(params.y, 1.0, clamp(input.height_frac, 0.0, 1.0));
    float3 leaf_chroma = texel.rgb * input.vertex_color.rgb * input.instance_tint * gradient_tint;
    float3 base = leaf_chroma * ao;
    float roughness = clamp(base_rough.w, 0.045, 1.0);
    float translucency = max(tip_sss.w, 0.0);

    float3 n_gi = n;
    float3 diff_ao = float3(1.0, 1.0, 1.0);
    if (ao_bent_params.w > 0.5) {
        float2 px_uv = input.position.xy / max(screen_depth.xy, float2(1.0, 1.0));
        float4 ab = ao_bent_tex.SampleLevel(ao_bent_samp, px_uv, 0.0);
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
            float3 base_c = clamp(leaf_chroma, float3(0.0, 0.0, 0.0), float3(1.0, 1.0, 1.0));
            float3 mb_a = 2.0404 * base_c - 0.3324;
            float3 mb_b = -4.7951 * base_c + 0.6417;
            float3 mb_c = 2.7552 * base_c + 0.6903;
            float3 ao_mb = ((ao_eff * mb_a + mb_b) * ao_eff + mb_c) * ao_eff;
            diff_ao = clamp(max(float3(ao_eff, ao_eff, ao_eff), ao_mb), float3(0.0, 0.0, 0.0), float3(1.0, 1.0, 1.0));
        }
    }

    float3 indirect_ambient = ambient_count.xyz;
    if (dims_mode.y > 0.5) indirect_ambient += xu_sample_irradiance(input.world, n_gi, origin_nx, spacing_ny, dims_mode, probes) * dims_mode.z;
    float3 linear_color = indirect_ambient * base * diff_ao;

    uint total_clusters = uint(grid_mode.x) * uint(grid_mode.y) * uint(grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
        linear_color += foliage_light(base, roughness, translucency, input.height_frac, n, input.world, eye_exposure.xyz, lights[li]) * vis;
    }
    if (ambient_count.w > 0.5) {
        uint cid = xu_cluster_index(input.position.xy, input.view_depth, screen_depth, grid_mode, log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER), base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
            linear_color += foliage_light(base, roughness, translucency, input.height_frac, n, input.world, eye_exposure.xyz, lights[li]) * vis;
        }
    }

    Output output;
    output.hdr_color = (params.w > 0.5)
        ? float4(aces_srgb(linear_color, eye_exposure.w), 1.0)
        : float4(max(linear_color, float3(0.0, 0.0, 0.0)), 1.0);
    output.normal_roughness = float4(n, roughness);
    return output;
}
