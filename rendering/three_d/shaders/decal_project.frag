#version 450
#extension GL_GOOGLE_include_directive : require

const uint MAX_LIGHTS_PER_CLUSTER = 64u;

struct LightGpu { vec4 position_kind; vec4 direction_range; vec4 radiance_inner; vec4 cone; };
struct ProbeShGpu { vec4 dc; vec4 px; vec4 py; vec4 pz; };

layout(set = 2, binding = 0) uniform sampler2D albedo_tex;
layout(set = 2, binding = 1) uniform sampler2D scene_depth_tex;
layout(set = 2, binding = 2) uniform sampler2D scene_normal_tex;

layout(set = 2, binding = 3, std430) readonly buffer LightsBuf { LightGpu lights[]; };
layout(set = 2, binding = 4, std430) readonly buffer CountsBuf { uint cluster_counts[]; };
layout(set = 2, binding = 5, std430) readonly buffer IndicesBuf { uint cluster_indices[]; };
layout(set = 2, binding = 6, std430) readonly buffer ProbesBuf { ProbeShGpu probes[]; };

layout(set = 3, binding = 0, std140) uniform DecalFragUniform {
    mat4 inv_vp;
    mat4 inv_model;
    vec4 decal_up_angle;
    vec4 albedo_opacity;
    vec4 emission_rough;
    vec4 meta0;
    vec4 viewport_shape;
    vec4 view_row2;
} u;

layout(set = 3, binding = 1, std140) uniform ClusteredLighting {
    vec4 ambient_count; vec4 eye_exposure; vec4 screen_depth; vec4 grid_mode; vec4 log_info;
} l;

layout(set = 3, binding = 2, std140) uniform IrradianceUniform {
    vec4 origin_nx; vec4 spacing_ny; vec4 dims_mode;
} irr;

layout(location = 0) out vec4 output_color;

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
    vec2 screen_uv = clamp(gl_FragCoord.xy / max(u.viewport_shape.xy, vec2(1.0)), vec2(0.0), vec2(1.0));
    float scene_d = textureLod(scene_depth_tex, screen_uv, 0.0).r;
    float safe_d = max(scene_d, 1e-6);

    float ndc_x = screen_uv.x * 2.0 - 1.0;
    float ndc_y = 1.0 - screen_uv.y * 2.0;
    vec4 wp4 = u.inv_vp * vec4(ndc_x, ndc_y, safe_d, 1.0);
    vec3 world_pos = wp4.xyz / max(wp4.w, 1e-6);

    vec3 local = (u.inv_model * vec4(world_pos, 1.0)).xyz;
    vec2 duv = vec2(local.x + 0.5, local.z + 0.5);
    vec2 grad_x = dFdx(duv);
    vec2 grad_y = dFdy(duv);
    float gx_len = length(grad_x);
    if (isnan(gx_len) || isinf(gx_len)) grad_x = vec2(0.0);
    else if (gx_len > 0.125) grad_x *= (0.125 / gx_len);
    float gy_len = length(grad_y);
    if (isnan(gy_len) || isinf(gy_len)) grad_y = vec2(0.0);
    else if (gy_len > 0.125) grad_y *= (0.125 / gy_len);

    if (scene_d <= 1e-6) discard;
    if (abs(local.x) > 0.5 || abs(local.y) > 0.5 || abs(local.z) > 0.5) discard;
    vec3 scene_n_raw = textureLod(scene_normal_tex, screen_uv, 0.0).xyz;
    vec3 decal_up = unit_safe(u.decal_up_angle.xyz);
    vec3 n = length(scene_n_raw) > 1e-4 ? unit_safe(scene_n_raw) : decal_up;

    float angle_min = u.decal_up_angle.w, afade = 1.0;
    if (angle_min > 0.0) {
        float ndot = max(0.0, dot(n, decal_up));
        afade = smoothstep(angle_min, min(angle_min + 0.15, 0.999), ndot);
        if (afade <= 1e-4) discard;
    }

    float edge_fade = u.meta0.w, yfade = 1.0;
    if (edge_fade > 0.0) {
        yfade = 1.0 - smoothstep(max(0.0, 0.5 - edge_fade), 0.5, abs(local.y));
        if (yfade <= 1e-4) discard;
    }

    int smode = int(u.meta0.z + 0.5);
    float shape_a = 1.0;
    vec2 centered = duv * 2.0 - 1.0;
    float r2 = dot(centered, centered);
    if (smode == 1) shape_a = pow(clamp(1.0 - r2, 0.0, 1.0), max(u.viewport_shape.w, 0.25));
    else if (smode == 2) {
        float r = sqrt(r2), inner = clamp(u.viewport_shape.z, 0.05, 0.9);
        shape_a = smoothstep(inner, inner + 0.10, r) * (1.0 - smoothstep(0.88, 1.0, r));
    }

    vec4 texel = textureGrad(albedo_tex, duv, grad_x, grad_y);
    float alpha = clamp(u.albedo_opacity.w * texel.a * shape_a * afade * yfade, 0.0, 1.0);
    if (alpha <= 1e-4) discard;

    vec3 base = u.albedo_opacity.rgb * texel.rgb;
    vec3 emission = u.emission_rough.rgb;
    int bmode = int(u.meta0.y + 0.5);
    if (bmode == 1) { output_color = vec4((base + emission) * alpha, 0.0); return; }

    float roughness = (bmode == 2) ? 0.9 : max(0.045, u.emission_rough.w);
    float metallic = (bmode == 2) ? 0.0 : clamp(u.meta0.x, 0.0, 1.0);
    vec3 indirect_ambient = l.ambient_count.xyz;
    if (irr.dims_mode.y > 0.5) indirect_ambient += xu_sample_irradiance(world_pos, n, irr.origin_nx, irr.spacing_ny, irr.dims_mode) * irr.dims_mode.z;
    vec3 linear_color = indirect_ambient * base * (1.0 - metallic) + ((bmode == 2) ? vec3(0.0) : emission);

    uint total_clusters = uint(l.grid_mode.x) * uint(l.grid_mode.y) * uint(l.grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        linear_color += pbr_source_direct(base, metallic, roughness, n, world_pos, l.eye_exposure.xyz,
            lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone);
    }
    if (l.ambient_count.w > 0.5) {
        float view_depth = -(dot(u.view_row2.xyz, world_pos) + u.view_row2.w);
        uint cid = xu_cluster_index(gl_FragCoord.xy, view_depth, l.screen_depth, l.grid_mode, l.log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER), base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            linear_color += pbr_source_direct(base, metallic, roughness, n, world_pos, l.eye_exposure.xyz,
                lights[li].position_kind, lights[li].direction_range, lights[li].radiance_inner, lights[li].cone);
        }
    }

    if (bmode == 2) { output_color = vec4(max(linear_color, vec3(0.0)) * 0.20 * alpha, alpha); return; }
    output_color = vec4(max(linear_color, vec3(0.0)) * alpha, alpha);
}
