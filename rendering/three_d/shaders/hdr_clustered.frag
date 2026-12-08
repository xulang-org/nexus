#version 450
#extension GL_GOOGLE_include_directive : require

const uint MAX_LIGHTS_PER_CLUSTER = 64u;

struct LightGpu {
    vec4 position_kind;
    vec4 direction_range;
    vec4 radiance_inner;
    vec4 cone;
};

struct ProbeShGpu {
    vec4 dc;
    vec4 px;
    vec4 py;
    vec4 pz;
};

layout(location = 0) in vec4 vertex_color;
layout(location = 1) in vec3 world;
layout(location = 2) in vec3 world_normal;
layout(location = 3) in vec2 texture_uv;
layout(location = 4) in vec3 world_tangent;
layout(location = 5) in vec3 world_bitangent;
layout(location = 6) in float view_depth;

layout(set = 2, binding = 0) uniform sampler2D base_texture;
layout(set = 2, binding = 1) uniform sampler2D orm_texture;
layout(set = 2, binding = 2) uniform sampler2D emission_texture;
layout(set = 2, binding = 3) uniform sampler2D normal_texture;
layout(set = 2, binding = 4) uniform sampler2D occlusion_texture;
layout(set = 2, binding = 5) uniform sampler2D shadow_texture;
layout(set = 2, binding = 6) uniform sampler2D detail_normal_texture;
layout(set = 2, binding = 7) uniform sampler2D ibl_brdf;
layout(set = 2, binding = 8) uniform sampler2D ibl_env;
layout(set = 2, binding = 9) uniform sampler2D ao_bent_tex;

layout(set = 2, binding = 10, std430) readonly buffer LightsBuf { LightGpu lights[]; };
layout(set = 2, binding = 11, std430) readonly buffer CountsBuf { uint cluster_counts[]; };
layout(set = 2, binding = 12, std430) readonly buffer IndicesBuf { uint cluster_indices[]; };
layout(set = 2, binding = 13, std430) readonly buffer ProbesBuf { ProbeShGpu probes[]; };

layout(set = 3, binding = 0, std140) uniform Material {
    vec4 base_metallic;
    vec4 emission_roughness;
    vec4 maps_normal;
    vec4 surface;
    vec4 uv_rect;
    vec4 pbr_ext0;
    vec4 pbr_ext1;
    vec4 pbr_ext2; // x=detail_uv_scale, y=detail_normal_scale, z=subsurface, w=dither_ctrl
} p;

layout(set = 3, binding = 1, std140) uniform ClusteredLighting {
    vec4 ambient_count;
    vec4 eye_exposure;
    vec4 screen_depth;
    vec4 grid_mode;
    vec4 log_info;
} l;

layout(set = 3, binding = 2, std140) uniform Shadow {
    mat4 mvp[4];
    vec4 direction_bias;
    vec4 shadow_filter;
    vec4 depth;
    vec4 camera_depth;
    vec4 ranges[4];
    vec4 limits;
    vec4 gradient_scales;
} s;

layout(set = 3, binding = 3, std140) uniform IrradianceUniform {
    vec4 origin_nx;
    vec4 spacing_ny;
    vec4 dims_mode;      // x=nz, y=gi_enabled, z=gi_strength, w=ibl_intensity
    vec4 ao_bent_params; // x=ao_strength, y=bent_strength, z=spec_occ_strength, w=enabled
} irr;

layout(location = 0) out vec4 hdr_color;
layout(location = 1) out vec4 normal_roughness;

#define XU_INLINE
#define XU_VEC2 vec2
#define XU_VEC3 vec3
#define XU_VEC4 vec4
#define XU_MIX mix
#define XU_FINITE(x) (!(isnan(x) || isinf(x)))
#define XU_DDX(v) dFdx(v)
#define XU_DDY(v) dFdy(v)
#define XU_MAT4 mat4
#define XU_MUL(m,v) ((m)*(v))
#define XU_SHADOW_RESOURCES sampler2D shadow_map
#define XU_SHADOW_READ(uv) textureLod(shadow_map,uv,0.0).r
#define XU_SHADOW_ARGS shadow_map
#define XU_PROBE_PARAMS
#define XU_PROBE_AT(idx) probes[idx]
#include "pbr_common.inc"
#include "cluster_common.inc"
#include "irradiance_common.inc"
#include "shadow.inc"

vec2 equirect_uv(vec3 d) {
    return vec2(atan(d.z, d.x) * (0.5 / 3.14159265359) + 0.5, acos(clamp(d.y, -1.0, 1.0)) / 3.14159265359);
}

float xu_bent_spec_occlusion(
    float nv,
    vec3 r_geom,
    vec3 b_unit,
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
    return mix(1.0, so_lagarde * mix(0.25, 1.0, cone_vis), clamp(so_str, 0.0, 1.0));
}

void main() {
    int mask = int(p.maps_normal.x);
    vec2 sample_uv = p.uv_rect.xy + texture_uv * p.uv_rect.zw;
    float clearcoat = clamp(p.pbr_ext0.y, 0.0, 1.0);
    float clearcoat_roughness = max(0.045, p.pbr_ext0.z);
    float ior = max(1.0, p.pbr_ext0.w);
    vec3 sheen_color = max(p.pbr_ext1.xyz, vec3(0.0));
    float sheen_roughness = max(0.045, p.pbr_ext1.w);

    vec3 geo_n = unit_safe(world_normal);
    vec3 adj_tangent = p.uv_rect.z < 0.0 ? -world_tangent : world_tangent;
    vec3 adj_bitangent = p.uv_rect.w < 0.0 ? -world_bitangent : world_bitangent;
    vec3 t_ortho = unit_safe(adj_tangent - geo_n * dot(geo_n, adj_tangent));
    vec3 b_ortho = unit_safe(cross(geo_n, t_ortho));
    if (dot(b_ortho, unit_safe(adj_bitangent)) < 0.0) b_ortho = -b_ortho;

    vec3 v_ind = unit_safe(l.eye_exposure.xyz - world);
    bool is_eye_cornea = (abs(ior - 1.38) < 0.018 && p.base_metallic.w < 0.05);
    float iris_mask = 0.0;
    vec3 cornea_n = geo_n;
    vec3 iris_n = geo_n;
    vec2 base_uv = sample_uv;
    if (is_eye_cornea) {
        vec2 duv = sample_uv - vec2(0.5, 0.5);
        float r_uv = length(duv);
        iris_mask = clamp((0.268 - r_uv) / 0.042, 0.0, 1.0);
        vec3 v_ts = vec3(dot(v_ind, t_ortho), dot(v_ind, b_ortho), max(dot(v_ind, geo_n), 0.15));
        float chamber_depth = 0.054 * iris_mask * max(0.0, 1.0 - r_uv * r_uv * 11.0);
        base_uv = clamp(sample_uv - (v_ts.xy / (v_ts.z + 0.38)) * chamber_depth, vec2(0.002), vec2(0.998));
        cornea_n = unit_safe(geo_n + (t_ortho * duv.x + b_ortho * duv.y) * (0.95 * iris_mask));
        iris_n = unit_safe(geo_n - (t_ortho * duv.x + b_ortho * duv.y) * (2.65 * iris_mask));
    }

    vec3 base = p.base_metallic.xyz * vertex_color.xyz;
    float alpha = vertex_color.a;
    if ((mask & 1) != 0) {
        vec4 base_texel = texture(base_texture, base_uv);
        base *= base_texel.rgb;
        alpha *= base_texel.a;
    }
    alpha *= p.pbr_ext0.x;
    bool cutout_discard = (p.surface.w > 0.0 && alpha < p.surface.w);
    if (p.pbr_ext2.w >= 1.0 && p.surface.w >= 0.0) {
        float phase = p.pbr_ext2.w - 1.0;
        float ign = fract(52.9829189 * fract(dot(gl_FragCoord.xy + vec2(phase * 47.0, phase * 17.0), vec2(0.06711056, 0.00583715))));
        if (alpha < clamp(ign * 0.90 + 0.05, 0.05, 0.95)) cutout_discard = true;
        alpha = 1.0;
    }

    vec4 detail_texel = vec4(0.5, 0.5, 1.0, 0.5);
    bool has_detail = ((mask & 32) != 0 && p.pbr_ext2.y > 0.001);
    if (has_detail) {
        detail_texel = texture(detail_normal_texture, sample_uv * p.pbr_ext2.x);
    }

    vec3 shading_normal = is_eye_cornea ? cornea_n : geo_n;
    if (!is_eye_cornea) {
        if (has_detail) {
            vec3 macro_tex = ((mask & 8) != 0) ? texture(normal_texture, sample_uv).rgb : vec3(0.5, 0.5, 1.0);
            float m_scale = ((mask & 8) != 0) ? p.maps_normal.z : 0.0;
            shading_normal = normal_map_detail_rnm(world_normal, adj_tangent, adj_bitangent, macro_tex, m_scale, detail_texel.rg, p.pbr_ext2.y);
        } else if ((mask & 8) != 0) {
            shading_normal = normal_map_direction(world_normal, adj_tangent, adj_bitangent, texture(normal_texture, sample_uv).rgb, p.maps_normal.z);
        }
    }
    bool surface_front = gl_FrontFacing;
    if (p.surface.x < 0.0) surface_front = !surface_front;
    if (p.maps_normal.w == 1.0 && !surface_front) shading_normal = -shading_normal;

    vec3 orm = vec3(1.0);
    if ((mask & 2) != 0) orm = texture(orm_texture, sample_uv).rgb;
    float ao_strength = p.maps_normal.y;
    if ((mask & 16) != 0) {
        orm.x = texture(occlusion_texture, sample_uv).r;
        ao_strength = p.surface.y;
    }
    float metallic = p.base_metallic.w * orm.z;
    float roughness = max(0.045, p.emission_roughness.w * orm.y);
    float occlusion = 1.0 + ao_strength * (orm.x - 1.0);
    if (has_detail) {
        occlusion *= mix(1.0, detail_texel.b, clamp(p.pbr_ext2.y * 0.55, 0.0, 0.75));
        roughness = clamp(roughness + (detail_texel.a - 0.5) * p.pbr_ext2.y * 0.16, 0.045, 1.0);
    }
    vec3 emission = p.emission_roughness.xyz;
    if ((mask & 4) != 0) emission *= texture(emission_texture, sample_uv).rgb;

    if (p.surface.z < 0.5) {
        if (cutout_discard) discard;
        hdr_color = vec4(vertex_color.rgb, alpha);
        normal_roughness = vec4(shading_normal, roughness);
        return;
    }
    if (p.surface.z > 1.5) {
        if (cutout_discard) discard;
        hdr_color = vec4(max(base + emission, vec3(0.0)), alpha);
        normal_roughness = vec4(shading_normal, roughness);
        return;
    }

    float ao_val = 1.0;
    float ao_eff = 1.0;
    vec3 diff_ao = vec3(1.0);
    vec3 n_gi = shading_normal;
    vec3 b_unit = shading_normal;
    bool has_bent = false;
    float bent_str = 0.0;
    if (irr.ao_bent_params.w > 0.5) {
        vec2 px_uv = gl_FragCoord.xy / max(l.screen_depth.xy, vec2(1.0));
        vec4 ab = textureLod(ao_bent_tex, px_uv, 0.0);
        ao_val = clamp(ab.x, 0.0, 1.0);
        float b_l2 = dot(ab.yzw, ab.yzw);
        if (b_l2 > 1e-8) {
            b_unit = ab.yzw * inversesqrt(b_l2);
            has_bent = true;
            bent_str = clamp(irr.ao_bent_params.y, 0.0, 1.0);
            n_gi = unit_safe(mix(shading_normal, b_unit, bent_str));
            float ndb = dot(n_gi, shading_normal);
            if (ndb < 0.05) {
                n_gi = unit_safe(n_gi + shading_normal * (0.05 - ndb));
            }
        }
        if (irr.ao_bent_params.x > 1e-4) {
            ao_eff = mix(1.0, ao_val, clamp(irr.ao_bent_params.x, 0.0, 1.0));
            vec3 base_c = clamp(base, vec3(0.0), vec3(1.0));
            vec3 mb_a = 2.0404 * base_c - 0.3324;
            vec3 mb_b = -4.7951 * base_c + 0.6417;
            vec3 mb_c = 2.7552 * base_c + 0.6903;
            vec3 ao_mb = ((ao_eff * mb_a + mb_b) * ao_eff + mb_c) * ao_eff;
            diff_ao = clamp(max(vec3(ao_eff), ao_mb), vec3(0.0), vec3(1.0));
        }
    }

    bool is_skin_sss = ((abs(ior - 1.40) < 0.025 || p.pbr_ext2.z > 0.05) && metallic < 0.15 && !is_eye_cornea);
    vec3 indirect_ambient = l.ambient_count.xyz;
    if (irr.dims_mode.y > 0.5) {
        indirect_ambient += xu_sample_irradiance(world, n_gi, irr.origin_nx, irr.spacing_ny, irr.dims_mode) * irr.dims_mode.z;
    }

    float nv_ind = clamp(dot(shading_normal, v_ind), 0.001, 0.999);
    float ior_r_ind = (ior - 1.0) / max(ior + 1.0, 1e-4);
    vec3 f0_ind = mix(vec3(ior_r_ind * ior_r_ind), base, metallic);
    vec3 r_geom = unit_safe(reflect(-v_ind, shading_normal));
    float spec_rough = is_eye_cornea ? 0.075 : roughness;
    vec3 refl_dir = has_bent ? unit_safe(mix(r_geom, reflect(-v_ind, n_gi), spec_rough * spec_rough * 0.5 * bent_str)) : r_geom;
    vec3 cc_refl_dir = has_bent ? unit_safe(mix(r_geom, reflect(-v_ind, n_gi), clearcoat_roughness * clearcoat_roughness * 0.5 * bent_str)) : r_geom;
    float spec_so = 1.0;
    float cc_so = 1.0;
    if (irr.ao_bent_params.w > 0.5 && irr.ao_bent_params.z > 1e-4) {
        spec_so = xu_bent_spec_occlusion(nv_ind, r_geom, b_unit, has_bent, ao_val, spec_rough, irr.ao_bent_params.z);
        cc_so = xu_bent_spec_occlusion(nv_ind, r_geom, b_unit, has_bent, ao_val, clearcoat_roughness, irr.ao_bent_params.z);
    }

    vec3 linear_color = vec3(0.0);
    if (irr.dims_mode.w > 0.001) {
        float ibl_str = irr.dims_mode.w;
        vec3 n_diff = is_eye_cornea ? (has_bent ? unit_safe(mix(iris_n, b_unit, bent_str * 0.5)) : iris_n) : n_gi;
        vec3 ibl_irr = textureLod(ibl_env, equirect_uv(n_diff), 4.0).rgb * ibl_str;
        vec3 total_irr = indirect_ambient * 0.58 + ibl_irr * 0.20;
        if (is_skin_sss) {
            vec3 back_irr = textureLod(ibl_env, equirect_uv(-shading_normal), 4.0).rgb * ibl_str;
            total_irr += back_irr * vec3(0.085, 0.026, 0.014) * max(p.pbr_ext2.z, 0.65);
        }
        vec3 prefiltered = textureLod(ibl_env, equirect_uv(refl_dir), clamp(spec_rough * 4.0, 0.0, 4.0)).rgb * ibl_str;
        vec2 env_brdf = textureLod(ibl_brdf, vec2(nv_ind, spec_rough), 0.0).rg;
        vec3 FssEss = f0_ind * env_brdf.x + env_brdf.y;
        float Ess = env_brdf.x + env_brdf.y;
        float Ems = max(1.0 - Ess, 0.0);
        vec3 Favg = f0_ind + (vec3(1.0) - f0_ind) / 21.0;
        vec3 Fms = FssEss * Favg / max(vec3(1.0) - Ems * Favg, vec3(1e-4));
        vec3 spec_energy = FssEss + Fms * Ems;
        vec3 kd_ibl = max(vec3(1.0) - spec_energy, vec3(0.0)) * (1.0 - metallic);
        linear_color = total_irr * occlusion * base * kd_ibl * diff_ao + prefiltered * spec_energy * (mix(occlusion, 1.0, 0.45) * spec_so) + emission;
        if (clearcoat > 0.001 && !is_eye_cornea) {
            vec3 cc_pref = textureLod(ibl_env, equirect_uv(cc_refl_dir), clamp(clearcoat_roughness * 4.0, 0.0, 4.0)).rgb * ibl_str;
            float cc_f = 0.04 + 0.96 * pow(1.0 - nv_ind, 5.0);
            linear_color += cc_pref * (clearcoat * cc_f * mix(occlusion, 1.0, 0.5) * cc_so);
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
        vec3 env_hemi = indirect_ambient * mix(vec3(0.42, 0.40, 0.38), vec3(1.50, 1.58, 1.72), sky_t);
        if (metallic > 0.001) {
            vec3 f_rough = f0_ind + (max(vec3(1.0 - roughness), f0_ind) - f0_ind) * pow(1.0 - nv_ind, 5.0);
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
            vec2 mask_uv = gl_FragCoord.xy / max(l.screen_depth.xy, vec2(1.0));
            shadow_vis = clamp(textureLod(shadow_texture, mask_uv, 0.0).r, 0.0, 1.0);
        } else if (s.shadow_filter.w > 3.5) {
            shadow_vis = cascade_shadow_visibility(world, world_normal,
                XU_MUL(s.mvp[0], XU_VEC4(world, 1.0)), XU_MUL(s.mvp[1], XU_VEC4(world, 1.0)),
                XU_MUL(s.mvp[2], XU_VEC4(world, 1.0)), XU_MUL(s.mvp[3], XU_VEC4(world, 1.0)),
                s.camera_depth, s.ranges[0], s.ranges[1], s.ranges[2], s.ranges[3], s.limits,
                s.direction_bias, s.shadow_filter, s.depth, s.gradient_scales, gl_FragCoord.xy, shadow_texture);
        } else {
            shadow_vis = shadow_visibility(world, world_normal, s.mvp[0], s.direction_bias,
                s.shadow_filter, s.depth, s.gradient_scales.x, gl_FragCoord.xy, shadow_texture);
        }
    }

    uint total_clusters = uint(l.grid_mode.x) * uint(l.grid_mode.y) * uint(l.grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
        vec3 vis_rgb = (is_skin_sss && vis < 0.999 && vis > 0.001)
            ? vec3(pow(vis, 0.52), pow(vis, 0.86), pow(vis, 1.08)) : vec3(vis);
        if (is_eye_cornea) {
            linear_color += pbr_eye_source_direct_ext(base, iris_mask, cornea_n, iris_n, world, l.eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
        } else {
            linear_color += pbr_character_source_direct_ext(base, metallic, roughness, clearcoat, clearcoat_roughness, ior,
                sheen_color, sheen_roughness, shading_normal, world_tangent, world, l.eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis_rgb;
        }
    }

    if (l.ambient_count.w > 0.5) {
        uint cid = xu_cluster_index(gl_FragCoord.xy, view_depth, l.screen_depth, l.grid_mode, l.log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER);
        uint base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
            vec3 vis_rgb = (is_skin_sss && vis < 0.999 && vis > 0.001)
                ? vec3(pow(vis, 0.52), pow(vis, 0.86), pow(vis, 1.08)) : vec3(vis);
            if (is_eye_cornea) {
                linear_color += pbr_eye_source_direct_ext(base, iris_mask, cornea_n, iris_n, world, l.eye_exposure.xyz,
                    lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
            } else {
                linear_color += pbr_character_source_direct_ext(base, metallic, roughness, clearcoat, clearcoat_roughness, ior,
                    sheen_color, sheen_roughness, shading_normal, world_tangent, world, l.eye_exposure.xyz,
                    lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis_rgb;
            }
        }
    }

    if (cutout_discard) discard;
    hdr_color = vec4(max(linear_color, vec3(0.0)), alpha);
    float out_rough = (is_skin_sss && p.pbr_ext2.z > 0.01) ? -roughness : roughness;
    normal_roughness = vec4(shading_normal, out_rough);
}
