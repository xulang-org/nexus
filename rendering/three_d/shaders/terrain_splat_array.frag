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
layout(location = 3) in vec2 splat_uv;
layout(location = 4) in float view_depth;

layout(set = 2, binding = 0) uniform sampler2D splat_tex;
layout(set = 2, binding = 1) uniform sampler2DArray biome_array_tex;
layout(set = 2, binding = 2) uniform sampler2D shadow_texture;
layout(set = 2, binding = 3) uniform sampler2D ao_bent_tex;

layout(set = 2, binding = 4, std430) readonly buffer LightsBuf { LightGpu lights[]; };
layout(set = 2, binding = 5, std430) readonly buffer CountsBuf { uint cluster_counts[]; };
layout(set = 2, binding = 6, std430) readonly buffer IndicesBuf { uint cluster_indices[]; };
layout(set = 2, binding = 7, std430) readonly buffer ProbesBuf { ProbeShGpu probes[]; };

layout(set = 3, binding = 0, std140) uniform TerrainMatUniform {
    vec4 layer_albedo[4];
    vec4 layer_pbr[4];
    vec4 terrain_info0;
    vec4 terrain_info1;
} tm;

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
    vec4 dims_mode;
    vec4 ao_bent_params;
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
#define XU_SHADOW_RESOURCES int _xu_unused
#define XU_SHADOW_READ(uv) textureLod(shadow_texture, uv, 0.0).r
#define XU_SHADOW_ARGS 0
#define XU_PROBE_PARAMS
#define XU_PROBE_AT(idx) probes[idx]
#include "pbr_common.inc"
#include "cluster_common.inc"
#include "irradiance_common.inc"
#include "shadow.inc"

float xu_terrain_spec_occlusion(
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
    vec3 shading_normal = unit_safe(world_normal);
    if (tm.terrain_info1.w > 1.5) {
        hdr_color = vec4(0.0, 0.0, 0.0, 1.0);
        normal_roughness = vec4(shading_normal, 0.85);
        return;
    }

    vec2 suv = splat_uv;
    if (tm.terrain_info1.y > 0.5) {
        vec2 norm_uv = clamp((world.xz - tm.terrain_info0.xy) * tm.terrain_info0.zw, vec2(0.0), vec2(1.0));
        vec2 tex_size = max(vec2(textureSize(splat_tex, 0)), vec2(1.0));
        suv = (norm_uv * (tex_size - vec2(1.0)) + vec2(0.5)) / tex_size;
    }
    vec4 w = max(texture(splat_tex, suv), vec4(0.0));

    vec2 dx_xz = dFdx(world.xz);
    vec2 dy_xz = dFdy(world.xz);
    uint max_layer = uint(max(textureSize(biome_array_tex, 0).z, 1)) - 1u;

    float l0 = float(min(uint(max(tm.layer_pbr[0].w, 0.0) + 0.5), max_layer));
    float l1 = float(min(uint(max(tm.layer_pbr[1].w, 0.0) + 0.5), max_layer));
    float l2 = float(min(uint(max(tm.layer_pbr[2].w, 0.0) + 0.5), max_layer));
    float l3 = float(min(uint(max(tm.layer_pbr[3].w, 0.0) + 0.5), max_layer));

    float s0 = tm.layer_albedo[0].w;
    float s1 = tm.layer_albedo[1].w;
    float s2 = tm.layer_albedo[2].w;
    float s3 = tm.layer_albedo[3].w;

    vec3 a0 = tm.layer_albedo[0].rgb * textureGrad(biome_array_tex, vec3(world.xz * s0, l0), dx_xz * s0, dy_xz * s0).rgb;
    vec3 a1 = tm.layer_albedo[1].rgb * textureGrad(biome_array_tex, vec3(world.xz * s1, l1), dx_xz * s1, dy_xz * s1).rgb;
    vec3 a2 = tm.layer_albedo[2].rgb * textureGrad(biome_array_tex, vec3(world.xz * s2, l2), dx_xz * s2, dy_xz * s2).rgb;
    vec3 a3 = tm.layer_albedo[3].rgb * textureGrad(biome_array_tex, vec3(world.xz * s3, l3), dx_xz * s3, dy_xz * s3).rgb;

    if (tm.terrain_info1.x > 0.0) {
        float sharpness = tm.terrain_info1.x;
        vec4 h = vec4(
            dot(a0, vec3(0.3, 0.6, 0.1)) + tm.layer_pbr[0].z,
            dot(a1, vec3(0.3, 0.6, 0.1)) + tm.layer_pbr[1].z,
            dot(a2, vec3(0.3, 0.6, 0.1)) + tm.layer_pbr[2].z,
            dot(a3, vec3(0.3, 0.6, 0.1)) + tm.layer_pbr[3].z
        );
        vec4 weighted = w * (0.25 + h * 0.75);
        float max_w = max(max(weighted.x, weighted.y), max(weighted.z, weighted.w));
        float depth_h = max(0.02, 0.25 / (1.0 + sharpness * 0.5));
        w = max(weighted - (max_w - depth_h), vec4(0.0));
    }

    float wsum = w.x + w.y + w.z + w.w;
    w = (wsum <= 1e-5) ? vec4(1.0, 0.0, 0.0, 0.0) : (w / wsum);

    vec3 base = (a0 * w.x + a1 * w.y + a2 * w.z + a3 * w.w) * vertex_color.rgb;
    float roughness = clamp(tm.layer_pbr[0].x * w.x + tm.layer_pbr[1].x * w.y + tm.layer_pbr[2].x * w.z + tm.layer_pbr[3].x * w.w, 0.045, 1.0);
    float metallic = clamp(tm.layer_pbr[0].y * w.x + tm.layer_pbr[1].y * w.y + tm.layer_pbr[2].y * w.z + tm.layer_pbr[3].y * w.w, 0.0, 1.0);

    float ao_val = 1.0;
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
            if (ndb < 0.05) n_gi = unit_safe(n_gi + shading_normal * (0.05 - ndb));
        }
        if (irr.ao_bent_params.x > 1e-4) {
            float ao_eff = mix(1.0, ao_val, clamp(irr.ao_bent_params.x, 0.0, 1.0));
            vec3 base_c = clamp(base, vec3(0.0), vec3(1.0));
            vec3 mb_a = 2.0404 * base_c - 0.3324;
            vec3 mb_b = -4.7951 * base_c + 0.6417;
            vec3 mb_c = 2.7552 * base_c + 0.6903;
            vec3 ao_mb = ((ao_eff * mb_a + mb_b) * ao_eff + mb_c) * ao_eff;
            diff_ao = clamp(max(vec3(ao_eff), ao_mb), vec3(0.0), vec3(1.0));
        }
    }

    vec3 indirect_ambient = l.ambient_count.xyz;
    if (irr.dims_mode.y > 0.5) indirect_ambient += xu_sample_irradiance(world, n_gi, irr.origin_nx, irr.spacing_ny, irr.dims_mode) * irr.dims_mode.z;
    vec3 linear_color = indirect_ambient * base * (1.0 - metallic) * diff_ao;
    if (metallic > 0.001) {
        vec3 v_ind = unit_safe(l.eye_exposure.xyz - world);
        float nv_ind = clamp(dot(shading_normal, v_ind), 0.001, 0.999);
        vec3 r_geom = unit_safe(reflect(-v_ind, shading_normal));
        vec3 refl_dir = has_bent ? unit_safe(mix(r_geom, reflect(-v_ind, n_gi), roughness * roughness * 0.5 * bent_str)) : r_geom;
        float spec_so = 1.0;
        if (irr.ao_bent_params.w > 0.5 && irr.ao_bent_params.z > 1e-4) {
            spec_so = xu_terrain_spec_occlusion(nv_ind, r_geom, b_unit, has_bent, ao_val, roughness, irr.ao_bent_params.z);
        }
        vec3 f0_ind = mix(vec3(0.04), base, metallic);
        vec3 f_rough = f0_ind + (max(vec3(1.0 - roughness), f0_ind) - f0_ind) * pow(1.0 - nv_ind, 5.0);
        float sky_t = clamp(refl_dir.y * 0.5 + 0.5, 0.0, 1.0);
        vec3 env_hemi = indirect_ambient * mix(vec3(0.42, 0.40, 0.38), vec3(1.50, 1.58, 1.72), sky_t);
        linear_color += env_hemi * spec_so * f_rough * metallic * (1.0 - roughness * 0.45);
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
                s.mvp[0] * vec4(world, 1.0), s.mvp[1] * vec4(world, 1.0),
                s.mvp[2] * vec4(world, 1.0), s.mvp[3] * vec4(world, 1.0),
                s.camera_depth, s.ranges[0], s.ranges[1], s.ranges[2], s.ranges[3], s.limits,
                s.direction_bias, s.shadow_filter, s.depth, s.gradient_scales, gl_FragCoord.xy, 0);
        } else {
            shadow_vis = shadow_visibility(world, world_normal, s.mvp[0], s.direction_bias,
                s.shadow_filter, s.depth, s.gradient_scales.x, gl_FragCoord.xy, 0);
        }
    }

    uint total_clusters = uint(l.grid_mode.x) * uint(l.grid_mode.y) * uint(l.grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
        linear_color += pbr_source_direct(base, metallic, roughness, shading_normal, world, l.eye_exposure.xyz,
            lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
    }
    if (l.ambient_count.w > 0.5) {
        uint cid = xu_cluster_index(gl_FragCoord.xy, view_depth, l.screen_depth, l.grid_mode, l.log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER), base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
            linear_color += pbr_source_direct(base, metallic, roughness, shading_normal, world, l.eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
        }
    }

    hdr_color = (tm.terrain_info1.w > 0.5)
        ? vec4(aces_srgb(linear_color, max(tm.terrain_info1.z, 0.01)), 1.0)
        : vec4(max(linear_color, vec3(0.0)), 1.0);
    normal_roughness = vec4(shading_normal, roughness);
}
