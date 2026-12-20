static const uint MAX_LIGHTS_PER_CLUSTER = 64u;

struct LightGpu {
    float4 position_kind;
    float4 direction_range;
    float4 radiance_inner;
    float4 cone;
};

struct Material {
    float4 base_metallic;
    float4 emission_roughness;
    float4 maps_normal;
    float4 surface;
    float4 uv_rect;
    float4 pbr_ext0;
    float4 pbr_ext1;
    float4 pbr_ext2;
};

struct ClusteredLighting {
    float4 ambient_count;
    float4 eye_exposure;
    float4 screen_depth;
    float4 grid_mode;
    float4 log_info;
};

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

struct IrradianceUniform {
    float4 origin_nx;
    float4 spacing_ny;
    float4 dims_mode;
    float4 ao_bent_params;
};

struct ProbeShGpu {
    float4 dc;
    float4 px;
    float4 py;
    float4 pz;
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
};

struct Output {
    float4 hdr_color : SV_Target0;
    float4 normal_roughness : SV_Target1;
};

Texture2D<float4> base_texture : register(t0, space2);
SamplerState base_sampler : register(s0, space2);
Texture2D<float4> orm_texture : register(t1, space2);
SamplerState orm_sampler : register(s1, space2);
Texture2D<float4> emission_texture : register(t2, space2);
SamplerState emission_sampler : register(s2, space2);
Texture2D<float4> normal_texture : register(t3, space2);
SamplerState normal_sampler : register(s3, space2);
Texture2D<float4> occlusion_texture : register(t4, space2);
SamplerState occlusion_sampler : register(s4, space2);
Texture2D<float4> shadow_texture : register(t5, space2);
SamplerState shadow_sampler : register(s5, space2);
Texture2D<float4> detail_normal_texture : register(t6, space2);
SamplerState detail_normal_sampler : register(s6, space2);
Texture2D<float4> ibl_brdf : register(t7, space2);
SamplerState ibl_brdf_sampler : register(s7, space2);
Texture2D<float4> ibl_env : register(t8, space2);
SamplerState ibl_env_sampler : register(s8, space2);
Texture2D<float4> ao_bent_tex : register(t9, space2);
SamplerState ao_bent_sampler : register(s9, space2);

StructuredBuffer<LightGpu> lights : register(t10, space2);
StructuredBuffer<uint> cluster_counts : register(t11, space2);
StructuredBuffer<uint> cluster_indices : register(t12, space2);
StructuredBuffer<ProbeShGpu> probes : register(t13, space2);

cbuffer MaterialBlock : register(b0, space3) { Material p; };
cbuffer LightingBlock : register(b1, space3) { ClusteredLighting l; };
cbuffer ShadowBlock : register(b2, space3) { Shadow s; };
cbuffer IrrBlock : register(b3, space3) { IrradianceUniform irr; };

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

float2 equirect_uv(float3 d) {
    return float2(atan2(d.z, d.x) * (0.5 / 3.14159265359) + 0.5, acos(clamp(d.y, -1.0, 1.0)) / 3.14159265359);
}

float xu_bent_spec_occlusion(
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

Output main(Input input, bool is_front : SV_IsFrontFace) {
    Output output;
    int mask = int(p.maps_normal.x);
    float2 sample_uv = p.uv_rect.xy + input.texture_uv * p.uv_rect.zw;
    float clearcoat = clamp(p.pbr_ext0.y, 0.0, 1.0);
    float clearcoat_roughness = max(0.045, p.pbr_ext0.z);
    float ior = max(1.0, p.pbr_ext0.w);
    float3 sheen_color = max(p.pbr_ext1.xyz, float3(0.0, 0.0, 0.0));
    float sheen_roughness = max(0.045, p.pbr_ext1.w);

    float3 geo_n = unit_safe(input.world_normal);
    float3 adj_tangent = p.uv_rect.z < 0.0 ? -input.world_tangent : input.world_tangent;
    float3 adj_bitangent = p.uv_rect.w < 0.0 ? -input.world_bitangent : input.world_bitangent;
    float3 t_ortho = unit_safe(adj_tangent - geo_n * dot(geo_n, adj_tangent));
    float3 b_ortho = unit_safe(cross(geo_n, t_ortho));
    if (dot(b_ortho, unit_safe(adj_bitangent)) < 0.0) b_ortho = -b_ortho;

    float3 v_ind = unit_safe(l.eye_exposure.xyz - input.world);
    bool is_eye_cornea = (abs(ior - 1.38) < 0.018 && p.base_metallic.w < 0.05);
    float iris_mask = 0.0;
    float3 cornea_n = geo_n;
    float3 iris_n = geo_n;
    float2 base_uv = sample_uv;
    if (is_eye_cornea) {
        float2 duv = sample_uv - float2(0.5, 0.5);
        float r_uv = length(duv);
        iris_mask = clamp((0.268 - r_uv) / 0.042, 0.0, 1.0);
        float3 v_ts = float3(dot(v_ind, t_ortho), dot(v_ind, b_ortho), max(dot(v_ind, geo_n), 0.15));
        float chamber_depth = 0.054 * iris_mask * max(0.0, 1.0 - r_uv * r_uv * 11.0);
        base_uv = clamp(sample_uv - (v_ts.xy / (v_ts.z + 0.38)) * chamber_depth, float2(0.002, 0.002), float2(0.998, 0.998));
        cornea_n = unit_safe(geo_n + (t_ortho * duv.x + b_ortho * duv.y) * (0.95 * iris_mask));
        iris_n = unit_safe(geo_n - (t_ortho * duv.x + b_ortho * duv.y) * (2.65 * iris_mask));
    }

    float3 base = p.base_metallic.xyz * input.vertex_color.xyz;
    float alpha = input.vertex_color.a;
    if ((mask & 1) != 0) {
        float4 base_texel = base_texture.Sample(base_sampler, base_uv);
        base *= base_texel.rgb;
        alpha *= base_texel.a;
    }
    alpha *= p.pbr_ext0.x;
    bool cutout_discard = (p.surface.w > 0.0 && alpha < p.surface.w);
    if (p.pbr_ext2.w >= 1.0 && p.surface.w >= 0.0) {
        float phase = p.pbr_ext2.w - 1.0;
        float ign = frac(52.9829189 * frac(dot(input.position.xy + float2(phase * 47.0, phase * 17.0), float2(0.06711056, 0.00583715))));
        if (alpha < clamp(ign * 0.90 + 0.05, 0.05, 0.95)) cutout_discard = true;
        alpha = 1.0;
    }

    float4 detail_texel = float4(0.5, 0.5, 1.0, 0.5);
    bool has_detail = ((mask & 32) != 0 && p.pbr_ext2.y > 0.001);
    if (has_detail) {
        detail_texel = detail_normal_texture.Sample(detail_normal_sampler, sample_uv * p.pbr_ext2.x);
    }

    float3 shading_normal = is_eye_cornea ? cornea_n : geo_n;
    if (!is_eye_cornea) {
        if (has_detail) {
            float3 macro_tex = ((mask & 8) != 0) ? normal_texture.Sample(normal_sampler, sample_uv).rgb : float3(0.5, 0.5, 1.0);
            float m_scale = ((mask & 8) != 0) ? p.maps_normal.z : 0.0;
            shading_normal = normal_map_detail_rnm(input.world_normal, adj_tangent, adj_bitangent, macro_tex, m_scale, detail_texel.rg, p.pbr_ext2.y);
        } else if ((mask & 8) != 0) {
            shading_normal = normal_map_direction(input.world_normal, adj_tangent, adj_bitangent, normal_texture.Sample(normal_sampler, sample_uv).rgb, p.maps_normal.z);
        }
    }
    bool surface_front = is_front;
    if (p.surface.x < 0.0) surface_front = !surface_front;
    if (p.maps_normal.w == 1.0 && !surface_front) shading_normal = -shading_normal;

    float3 orm = float3(1.0, 1.0, 1.0);
    if ((mask & 2) != 0) orm = orm_texture.Sample(orm_sampler, sample_uv).rgb;
    float ao_strength = p.maps_normal.y;
    if ((mask & 16) != 0) {
        orm.x = occlusion_texture.Sample(occlusion_sampler, sample_uv).r;
        ao_strength = p.surface.y;
    }
    float metallic = p.base_metallic.w * orm.z;
    float roughness = max(0.045, p.emission_roughness.w * orm.y);
    float occlusion = 1.0 + ao_strength * (orm.x - 1.0);
    if (has_detail) {
        occlusion *= lerp(1.0, detail_texel.b, clamp(p.pbr_ext2.y * 0.55, 0.0, 0.75));
        roughness = clamp(roughness + (detail_texel.a - 0.5) * p.pbr_ext2.y * 0.16, 0.045, 1.0);
    }
    float3 emission = p.emission_roughness.xyz;
    if ((mask & 4) != 0) emission *= emission_texture.Sample(emission_sampler, sample_uv).rgb;

    if (p.surface.z < 0.5) {
        if (cutout_discard) discard;
        output.hdr_color = float4(input.vertex_color.rgb, alpha);
        output.normal_roughness = float4(shading_normal, roughness);
        return output;
    }
    if (p.surface.z > 1.5) {
        if (cutout_discard) discard;
        output.hdr_color = float4(max(base + emission, float3(0.0, 0.0, 0.0)), alpha);
        output.normal_roughness = float4(shading_normal, roughness);
        return output;
    }

    float ao_val = 1.0;
    float ao_eff = 1.0;
    float3 diff_ao = float3(1.0, 1.0, 1.0);
    float3 n_gi = shading_normal;
    float3 b_unit = shading_normal;
    bool has_bent = false;
    float bent_str = 0.0;
    if (irr.ao_bent_params.w > 0.5) {
        float2 px_uv = input.position.xy / max(l.screen_depth.xy, float2(1.0, 1.0));
        float4 ab = ao_bent_tex.SampleLevel(ao_bent_sampler, px_uv, 0.0);
        ao_val = clamp(ab.x, 0.0, 1.0);
        float b_l2 = dot(ab.yzw, ab.yzw);
        if (b_l2 > 1e-8) {
            b_unit = ab.yzw * rsqrt(b_l2);
            has_bent = true;
            bent_str = clamp(irr.ao_bent_params.y, 0.0, 1.0);
            n_gi = unit_safe(lerp(shading_normal, b_unit, bent_str));
            float ndb = dot(n_gi, shading_normal);
            if (ndb < 0.05) {
                n_gi = unit_safe(n_gi + shading_normal * (0.05 - ndb));
            }
        }
        if (irr.ao_bent_params.x > 1e-4) {
            ao_eff = lerp(1.0, ao_val, clamp(irr.ao_bent_params.x, 0.0, 1.0));
            float3 base_c = clamp(base, float3(0.0, 0.0, 0.0), float3(1.0, 1.0, 1.0));
            float3 mb_a = 2.0404 * base_c - 0.3324;
            float3 mb_b = -4.7951 * base_c + 0.6417;
            float3 mb_c = 2.7552 * base_c + 0.6903;
            float3 ao_mb = ((ao_eff * mb_a + mb_b) * ao_eff + mb_c) * ao_eff;
            diff_ao = clamp(max(float3(ao_eff, ao_eff, ao_eff), ao_mb), float3(0.0, 0.0, 0.0), float3(1.0, 1.0, 1.0));
        }
    }

    bool is_skin_sss = ((abs(ior - 1.40) < 0.025 || p.pbr_ext2.z > 0.05) && metallic < 0.15 && !is_eye_cornea);
    float3 indirect_ambient = l.ambient_count.xyz;
    if (irr.dims_mode.y > 0.5) {
        indirect_ambient += xu_sample_irradiance(input.world, n_gi, irr.origin_nx, irr.spacing_ny, irr.dims_mode, probes) * irr.dims_mode.z;
    }

    float nv_ind = clamp(dot(shading_normal, v_ind), 0.001, 0.999);
    float ior_r_ind = (ior - 1.0) / max(ior + 1.0, 1e-4);
    float f0_s = ior_r_ind * ior_r_ind;
    float3 f0_ind = lerp(float3(f0_s, f0_s, f0_s), base, metallic);
    float3 r_geom = unit_safe(reflect(-v_ind, shading_normal));
    float spec_rough = is_eye_cornea ? 0.075 : roughness;
    float3 refl_dir = has_bent ? unit_safe(lerp(r_geom, reflect(-v_ind, n_gi), spec_rough * spec_rough * 0.5 * bent_str)) : r_geom;
    float3 cc_refl_dir = has_bent ? unit_safe(lerp(r_geom, reflect(-v_ind, n_gi), clearcoat_roughness * clearcoat_roughness * 0.5 * bent_str)) : r_geom;
    float spec_so = 1.0;
    float cc_so = 1.0;
    if (irr.ao_bent_params.w > 0.5 && irr.ao_bent_params.z > 1e-4) {
        spec_so = xu_bent_spec_occlusion(nv_ind, r_geom, b_unit, has_bent, ao_val, spec_rough, irr.ao_bent_params.z);
        cc_so = xu_bent_spec_occlusion(nv_ind, r_geom, b_unit, has_bent, ao_val, clearcoat_roughness, irr.ao_bent_params.z);
    }

    float3 linear_color = float3(0.0, 0.0, 0.0);
    if (irr.dims_mode.w > 0.001) {
        float ibl_str = irr.dims_mode.w;
        float3 n_diff = is_eye_cornea ? (has_bent ? unit_safe(lerp(iris_n, b_unit, bent_str * 0.5)) : iris_n) : n_gi;
        float3 ibl_irr = ibl_env.SampleLevel(ibl_env_sampler, equirect_uv(n_diff), 4.0).rgb * ibl_str;
        float3 total_irr = indirect_ambient * 0.58 + ibl_irr * 0.20;
        if (is_skin_sss) {
            float3 back_irr = ibl_env.SampleLevel(ibl_env_sampler, equirect_uv(-shading_normal), 4.0).rgb * ibl_str;
            total_irr += back_irr * float3(0.085, 0.026, 0.014) * max(p.pbr_ext2.z, 0.65);
        }
        float3 prefiltered = ibl_env.SampleLevel(ibl_env_sampler, equirect_uv(refl_dir), clamp(spec_rough * 4.0, 0.0, 4.0)).rgb * ibl_str;
        float2 env_brdf = ibl_brdf.SampleLevel(ibl_brdf_sampler, float2(nv_ind, spec_rough), 0.0).rg;
        float3 FssEss = f0_ind * env_brdf.x + env_brdf.y;
        float Ess = env_brdf.x + env_brdf.y;
        float Ems = max(1.0 - Ess, 0.0);
        float3 Favg = f0_ind + (float3(1.0, 1.0, 1.0) - f0_ind) / 21.0;
        float3 Fms = FssEss * Favg / max(float3(1.0, 1.0, 1.0) - Ems * Favg, float3(1e-4, 1e-4, 1e-4));
        float3 spec_energy = FssEss + Fms * Ems;
        float3 kd_ibl = max(float3(1.0, 1.0, 1.0) - spec_energy, float3(0.0, 0.0, 0.0)) * (1.0 - metallic);
        linear_color = total_irr * occlusion * base * kd_ibl * diff_ao + prefiltered * spec_energy * (lerp(occlusion, 1.0, 0.45) * spec_so) + emission;
        if (clearcoat > 0.001 && !is_eye_cornea) {
            float3 cc_pref = ibl_env.SampleLevel(ibl_env_sampler, equirect_uv(cc_refl_dir), clamp(clearcoat_roughness * 4.0, 0.0, 4.0)).rgb * ibl_str;
            float cc_f = 0.04 + 0.96 * pow(1.0 - nv_ind, 5.0);
            linear_color += cc_pref * (clearcoat * cc_f * lerp(occlusion, 1.0, 0.5) * cc_so);
        }
        float max_sheen_ind = max(sheen_color.x, max(sheen_color.y, sheen_color.z));
        if (max_sheen_ind > 0.0) {
            linear_color += total_irr * (occlusion * ao_eff) * sheen_color * pow(1.0 - nv_ind, 2.2) * 0.32;
        }
    } else {
        linear_color = indirect_ambient * occlusion * base * (1.0 - metallic) * diff_ao + emission;
        float max_sheen_ind = max(sheen_color.x, max(sheen_color.y, sheen_color.z));
        if (max_sheen_ind > 0.0) {
            linear_color += indirect_ambient * (occlusion * ao_eff) * sheen_color * pow(1.0 - nv_ind, 2.0) * 0.35;
        }
        float sky_t = clamp(refl_dir.y * 0.5 + 0.5, 0.0, 1.0);
        float3 env_hemi = indirect_ambient * lerp(float3(0.42, 0.40, 0.38), float3(1.50, 1.58, 1.72), sky_t);
        if (metallic > 0.001) {
            float3 r1 = float3(1.0 - roughness, 1.0 - roughness, 1.0 - roughness);
            float3 f_rough = f0_ind + (max(r1, f0_ind) - f0_ind) * pow(1.0 - nv_ind, 5.0);
            linear_color += env_hemi * (occlusion * spec_so) * f_rough * metallic * (1.0 - roughness * 0.45);
        }
        if (clearcoat > 0.001) {
            float cc_f_ind = 0.04 + 0.96 * pow(1.0 - nv_ind, 5.0);
            linear_color += env_hemi * (occlusion * cc_so) * (clearcoat * cc_f_ind * (1.0 - clearcoat_roughness * 0.55));
        }
    }

    float shadow_vis = 1.0;
    int shadow_light_idx = -1;
    if (s.shadow_filter.w > 0.5) {
        shadow_light_idx = int(s.shadow_filter.z);
        if (s.shadow_filter.w > 4.5) {
            float2 mask_uv = input.position.xy / max(l.screen_depth.xy, float2(1.0, 1.0));
            shadow_vis = clamp(shadow_texture.SampleLevel(shadow_sampler, mask_uv, 0.0).r, 0.0, 1.0);
        } else if (s.shadow_filter.w > 3.5) {
            shadow_vis = cascade_shadow_visibility(input.world, input.world_normal,
                XU_MUL(s.mvp[0], XU_VEC4(input.world, 1.0)), XU_MUL(s.mvp[1], XU_VEC4(input.world, 1.0)),
                XU_MUL(s.mvp[2], XU_VEC4(input.world, 1.0)), XU_MUL(s.mvp[3], XU_VEC4(input.world, 1.0)),
                s.camera_depth, s.ranges[0], s.ranges[1], s.ranges[2], s.ranges[3], s.limits,
                s.direction_bias, s.shadow_filter, s.depth, s.gradient_scales, input.position.xy, shadow_texture, shadow_sampler);
        } else {
            shadow_vis = shadow_visibility(input.world, input.world_normal, s.mvp[0], s.direction_bias,
                s.shadow_filter, s.depth, s.gradient_scales.x, input.position.xy, shadow_texture, shadow_sampler);
        }
    }

    uint total_clusters = uint(l.grid_mode.x) * uint(l.grid_mode.y) * uint(l.grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
        float3 vis_rgb = (is_skin_sss && vis < 0.999 && vis > 0.001)
            ? float3(pow(vis, 0.52), pow(vis, 0.86), pow(vis, 1.08)) : float3(vis, vis, vis);
        if (is_eye_cornea) {
            linear_color += pbr_eye_source_direct_ext(base, iris_mask, cornea_n, iris_n, input.world, l.eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
        } else {
            linear_color += pbr_character_source_direct_ext(base, metallic, roughness, clearcoat, clearcoat_roughness, ior,
                sheen_color, sheen_roughness, shading_normal, input.world_tangent, input.world, l.eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis_rgb;
        }
    }

    if (l.ambient_count.w > 0.5) {
        uint cid = xu_cluster_index(input.position.xy, input.view_depth, l.screen_depth, l.grid_mode, l.log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER);
        uint base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
            float3 vis_rgb = (is_skin_sss && vis < 0.999 && vis > 0.001)
                ? float3(pow(vis, 0.52), pow(vis, 0.86), pow(vis, 1.08)) : float3(vis, vis, vis);
            if (is_eye_cornea) {
                linear_color += pbr_eye_source_direct_ext(base, iris_mask, cornea_n, iris_n, input.world, l.eye_exposure.xyz,
                    lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
            } else {
                linear_color += pbr_character_source_direct_ext(base, metallic, roughness, clearcoat, clearcoat_roughness, ior,
                    sheen_color, sheen_roughness, shading_normal, input.world_tangent, input.world, l.eye_exposure.xyz,
                    lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis_rgb;
            }
        }
    }

    if (cutout_discard) discard;
    output.hdr_color = float4(max(linear_color, float3(0.0, 0.0, 0.0)), alpha);
    float out_rough = (is_skin_sss && p.pbr_ext2.z > 0.01) ? -roughness : roughness;
    output.normal_roughness = float4(shading_normal, out_rough);
    return output;
}
