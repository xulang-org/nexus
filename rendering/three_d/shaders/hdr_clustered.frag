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

layout(set = 2, binding = 6, std430) readonly buffer LightsBuf { LightGpu lights[]; };
layout(set = 2, binding = 7, std430) readonly buffer CountsBuf { uint cluster_counts[]; };
layout(set = 2, binding = 8, std430) readonly buffer IndicesBuf { uint cluster_indices[]; };
layout(set = 2, binding = 9, std430) readonly buffer ProbesBuf { ProbeShGpu probes[]; };

layout(set = 3, binding = 0, std140) uniform Material {
    vec4 base_metallic;
    vec4 emission_roughness;
    vec4 maps_normal;
    vec4 surface;
    vec4 uv_rect;
    vec4 pbr_ext0;
    vec4 pbr_ext1;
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
    vec4 dims_mode;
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

void main() {
    int mask = int(p.maps_normal.x);
    vec2 sample_uv = p.uv_rect.xy + texture_uv * p.uv_rect.zw;
    vec3 base = p.base_metallic.xyz * vertex_color.xyz;
    float alpha = vertex_color.a;
    if ((mask & 1) != 0) {
        vec4 base_texel = texture(base_texture, sample_uv);
        base *= base_texel.rgb;
        alpha *= base_texel.a;
    }
    alpha *= p.pbr_ext0.x;
    bool cutout_discard = (p.surface.w > 0.0 && alpha < p.surface.w);

    float clearcoat = clamp(p.pbr_ext0.y, 0.0, 1.0);
    float clearcoat_roughness = max(0.045, p.pbr_ext0.z);
    float ior = max(1.0, p.pbr_ext0.w);
    vec3 sheen_color = max(p.pbr_ext1.xyz, vec3(0.0));
    float sheen_roughness = max(0.045, p.pbr_ext1.w);

    vec3 shading_normal = unit_safe(world_normal);
    if ((mask & 8) != 0) {
        vec3 adj_tangent = p.uv_rect.z < 0.0 ? -world_tangent : world_tangent;
        vec3 adj_bitangent = p.uv_rect.w < 0.0 ? -world_bitangent : world_bitangent;
        shading_normal = normal_map_direction(world_normal, adj_tangent, adj_bitangent,
            texture(normal_texture, sample_uv).rgb, p.maps_normal.z);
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

    vec3 indirect_ambient = l.ambient_count.xyz;
    if (irr.dims_mode.y > 0.5) {
        indirect_ambient += xu_sample_irradiance(world, shading_normal, irr.origin_nx, irr.spacing_ny, irr.dims_mode) * irr.dims_mode.z;
    }
    vec3 linear_color = indirect_ambient * occlusion * base * (1.0 - metallic) + emission;
    vec3 v_ind = unit_safe(l.eye_exposure.xyz - world);
    float nv_ind = max(dot(shading_normal, v_ind), 0.0001);
    float max_sheen_ind = max(sheen_color.x, max(sheen_color.y, sheen_color.z));
    if (max_sheen_ind > 0.0) {
        linear_color += indirect_ambient * occlusion * sheen_color * pow(1.0 - nv_ind, 2.0) * 0.35;
    }
    vec3 refl_dir = reflect(-v_ind, shading_normal);
    float sky_t = clamp(refl_dir.y * 0.5 + 0.5, 0.0, 1.0);
    vec3 env_hemi = indirect_ambient * mix(vec3(0.42, 0.40, 0.38), vec3(1.50, 1.58, 1.72), sky_t);
    if (metallic > 0.001) {
        float ior_r_ind = (ior - 1.0) / max(ior + 1.0, 1e-4);
        vec3 f0_ind = mix(vec3(ior_r_ind * ior_r_ind), base, metallic);
        vec3 f_rough = f0_ind + (max(vec3(1.0 - roughness), f0_ind) - f0_ind) * pow(1.0 - nv_ind, 5.0);
        linear_color += env_hemi * occlusion * f_rough * metallic * (1.0 - roughness * 0.45);
    }
    if (clearcoat > 0.001) {
        float cc_f_ind = 0.04 + 0.96 * pow(1.0 - nv_ind, 5.0);
        linear_color += env_hemi * occlusion * (clearcoat * cc_f_ind * (1.0 - clearcoat_roughness * 0.55));
    }

    float shadow_vis = 1.0;
    int shadow_light_idx = -1;
    if (s.shadow_filter.w > 0.5) {
        shadow_light_idx = int(s.shadow_filter.z);
        if (s.shadow_filter.w > 3.5) {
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
        linear_color += pbr_source_direct_ext(base, metallic, roughness, clearcoat, clearcoat_roughness, ior,
            sheen_color, sheen_roughness, shading_normal, world, l.eye_exposure.xyz,
            lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
    }

    if (l.ambient_count.w > 0.5) {
        uint cid = xu_cluster_index(gl_FragCoord.xy, view_depth, l.screen_depth, l.grid_mode, l.log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER);
        uint base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
            linear_color += pbr_source_direct_ext(base, metallic, roughness, clearcoat, clearcoat_roughness, ior,
                sheen_color, sheen_roughness, shading_normal, world, l.eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone) * vis;
        }
    }

    if (cutout_discard) discard;
    hdr_color = vec4(max(linear_color, vec3(0.0)), alpha);
    normal_roughness = vec4(shading_normal, roughness);
}
