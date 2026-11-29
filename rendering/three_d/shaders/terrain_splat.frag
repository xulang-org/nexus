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
layout(set = 2, binding = 1) uniform sampler2D layer0_tex;
layout(set = 2, binding = 2) uniform sampler2D layer1_tex;
layout(set = 2, binding = 3) uniform sampler2D layer2_tex;
layout(set = 2, binding = 4) uniform sampler2D layer3_tex;

layout(set = 2, binding = 5, std430) readonly buffer LightsBuf { LightGpu lights[]; };
layout(set = 2, binding = 6, std430) readonly buffer CountsBuf { uint cluster_counts[]; };
layout(set = 2, binding = 7, std430) readonly buffer IndicesBuf { uint cluster_indices[]; };
layout(set = 2, binding = 8, std430) readonly buffer ProbesBuf { ProbeShGpu probes[]; };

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

layout(set = 3, binding = 2, std140) uniform IrradianceUniform {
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
#define XU_PROBE_PARAMS
#define XU_PROBE_AT(idx) probes[idx]
#include "pbr_common.inc"
#include "cluster_common.inc"
#include "irradiance_common.inc"

void main() {
    vec2 suv = splat_uv;
    if (tm.terrain_info1.y > 0.5) {
        vec2 norm_uv = clamp((world.xz - tm.terrain_info0.xy) * tm.terrain_info0.zw, vec2(0.0), vec2(1.0));
        vec2 tex_size = max(vec2(textureSize(splat_tex, 0)), vec2(1.0));
        suv = (norm_uv * (tex_size - vec2(1.0)) + vec2(0.5)) / tex_size;
    }
    vec4 w = max(texture(splat_tex, suv), vec4(0.0));
    vec3 a0 = tm.layer_albedo[0].rgb * texture(layer0_tex, world.xz * tm.layer_albedo[0].w).rgb;
    vec3 a1 = tm.layer_albedo[1].rgb * texture(layer1_tex, world.xz * tm.layer_albedo[1].w).rgb;
    vec3 a2 = tm.layer_albedo[2].rgb * texture(layer2_tex, world.xz * tm.layer_albedo[2].w).rgb;
    vec3 a3 = tm.layer_albedo[3].rgb * texture(layer3_tex, world.xz * tm.layer_albedo[3].w).rgb;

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
        float depth = max(0.02, 0.25 / (1.0 + sharpness * 0.5));
        w = max(weighted - (max_w - depth), vec4(0.0));
    }

    float wsum = w.x + w.y + w.z + w.w;
    w = (wsum <= 1e-5) ? vec4(1.0, 0.0, 0.0, 0.0) : (w / wsum);

    vec3 base = (a0 * w.x + a1 * w.y + a2 * w.z + a3 * w.w) * vertex_color.rgb;
    float roughness = clamp(tm.layer_pbr[0].x * w.x + tm.layer_pbr[1].x * w.y + tm.layer_pbr[2].x * w.z + tm.layer_pbr[3].x * w.w, 0.045, 1.0);
    float metallic = clamp(tm.layer_pbr[0].y * w.x + tm.layer_pbr[1].y * w.y + tm.layer_pbr[2].y * w.z + tm.layer_pbr[3].y * w.w, 0.0, 1.0);
    vec3 shading_normal = unit_safe(world_normal);

    vec3 indirect_ambient = l.ambient_count.xyz;
    if (irr.dims_mode.y > 0.5) indirect_ambient += xu_sample_irradiance(world, shading_normal, irr.origin_nx, irr.spacing_ny, irr.dims_mode) * irr.dims_mode.z;
    vec3 linear_color = indirect_ambient * base * (1.0 - metallic);

    uint total_clusters = uint(l.grid_mode.x) * uint(l.grid_mode.y) * uint(l.grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        linear_color += pbr_source_direct(base, metallic, roughness, shading_normal, world, l.eye_exposure.xyz,
            lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone);
    }
    if (l.ambient_count.w > 0.5) {
        uint cid = xu_cluster_index(gl_FragCoord.xy, view_depth, l.screen_depth, l.grid_mode, l.log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER), base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            linear_color += pbr_source_direct(base, metallic, roughness, shading_normal, world, l.eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone);
        }
    }

    hdr_color = (tm.terrain_info1.w > 0.5)
        ? vec4(aces_srgb(linear_color, max(tm.terrain_info1.z, 0.01)), 1.0)
        : vec4(max(linear_color, vec3(0.0)), 1.0);
    normal_roughness = vec4(shading_normal, roughness);
}
