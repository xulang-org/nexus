#version 450
#extension GL_GOOGLE_include_directive : require

const uint MAX_LIGHTS_PER_CLUSTER = 64u;

struct LightGpu { vec4 position_kind; vec4 direction_range; vec4 radiance_inner; vec4 cone; };
struct ProbeShGpu { vec4 dc; vec4 px; vec4 py; vec4 pz; };

layout(location = 0) in vec4 vertex_color;
layout(location = 1) in vec3 world;
layout(location = 2) in vec3 world_normal;
layout(location = 3) in vec2 texture_uv;
layout(location = 4) in vec3 instance_tint;
layout(location = 5) in float height_frac;
layout(location = 6) in float fade;
layout(location = 7) in float view_depth;

layout(set = 2, binding = 0) uniform sampler2D albedo_tex;
layout(set = 2, binding = 1, std430) readonly buffer LightsBuf { LightGpu lights[]; };
layout(set = 2, binding = 2, std430) readonly buffer CountsBuf { uint cluster_counts[]; };
layout(set = 2, binding = 3, std430) readonly buffer IndicesBuf { uint cluster_indices[]; };
layout(set = 2, binding = 4, std430) readonly buffer ProbesBuf { ProbeShGpu probes[]; };

layout(set = 3, binding = 0, std140) uniform FoliageMatUniform {
    vec4 base_rough;
    vec4 tip_sss;
    vec4 params;
} fm_u;

layout(set = 3, binding = 1, std140) uniform ClusteredLighting {
    vec4 ambient_count; vec4 eye_exposure; vec4 screen_depth; vec4 grid_mode; vec4 log_info;
} l;

layout(set = 3, binding = 2, std140) uniform IrradianceUniform {
    vec4 origin_nx; vec4 spacing_ny; vec4 dims_mode;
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

vec3 foliage_light(vec3 base, float roughness, float translucency, float h_frac,
    vec3 normal, vec3 position, vec3 eye, LightGpu src) {
    vec3 ldir = src.direction_range.xyz;
    float atten = 1.0;
    if (src.position_kind.w > 0.5) {
        vec3 delta = src.position_kind.xyz - position;
        float d2 = dot(delta, delta), r2 = src.direction_range.w * src.direction_range.w;
        if (d2 < 1e-12 || d2 >= r2) return vec3(0.0);
        ldir = delta / sqrt(d2);
        float rel2 = d2 / r2, edge = max(0.0, 1.0 - rel2 * rel2);
        atten = edge * edge / max(d2, 0.0001);
        if (src.position_kind.w > 1.5) {
            float cos_a = dot(src.direction_range.xyz, -ldir);
            float t = clamp((cos_a - src.cone.x) / max(src.radiance_inner.w - src.cone.x, 1e-6), 0.0, 1.0);
            atten *= t * t * (3.0 - 2.0 * t);
        }
    }
    vec3 direct = pbr_direct(base, 0.0, roughness, normal, position, eye, ldir, src.radiance_inner.xyz * atten);
    vec3 v = unit_safe(eye - position), lvec = unit_safe(ldir);
    float back_dot = clamp(dot(v, -lvec), 0.0, 1.0);
    float sss = pow(back_dot, 2.2) * translucency * (0.35 + 0.65 * h_frac);
    vec3 translucent = base * src.radiance_inner.xyz * atten * sss * 0.45;
    return direct + translucent;
}

float bayer4x4(uvec2 pt) {
    uint idx = (pt.y & 3u) * 4u + (pt.x & 3u);
    float tbl[16] = float[16](
        0.0/16.0, 8.0/16.0, 2.0/16.0, 10.0/16.0,
       12.0/16.0, 4.0/16.0, 14.0/16.0, 6.0/16.0,
        3.0/16.0, 11.0/16.0, 1.0/16.0, 9.0/16.0,
       15.0/16.0, 7.0/16.0, 13.0/16.0, 5.0/16.0
    );
    return tbl[idx];
}

void main() {
    vec2 duv_dx = dFdx(texture_uv);
    vec2 duv_dy = dFdy(texture_uv);
    if (fade <= 0.001) discard;
    if (fm_u.params.z > 0.5 && fade < 0.999) {
        if (fade < bayer4x4(uvec2(gl_FragCoord.xy))) discard;
    }

    vec4 texel = textureGrad(albedo_tex, texture_uv, duv_dx, duv_dy);
    float alpha = texel.a * vertex_color.a;
    if (fm_u.params.x > 0.0 && alpha < fm_u.params.x) discard;

    vec3 gradient_tint = mix(fm_u.base_rough.rgb, fm_u.tip_sss.rgb, clamp(height_frac, 0.0, 1.0));
    float ao = mix(fm_u.params.y, 1.0, clamp(height_frac, 0.0, 1.0));
    vec3 base = texel.rgb * vertex_color.rgb * instance_tint * gradient_tint * ao;
    float roughness = clamp(fm_u.base_rough.w, 0.045, 1.0);
    float translucency = max(fm_u.tip_sss.w, 0.0);

    vec3 n = unit_safe(world_normal);
    if (!gl_FrontFacing) n = -n;

    vec3 indirect_ambient = l.ambient_count.xyz;
    if (irr.dims_mode.y > 0.5) indirect_ambient += xu_sample_irradiance(world, n, irr.origin_nx, irr.spacing_ny, irr.dims_mode) * irr.dims_mode.z;
    vec3 linear_color = indirect_ambient * base;

    uint total_clusters = uint(l.grid_mode.x) * uint(l.grid_mode.y) * uint(l.grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        linear_color += foliage_light(base, roughness, translucency, height_frac, n, world, l.eye_exposure.xyz, lights[li]);
    }
    if (l.ambient_count.w > 0.5) {
        uint cid = xu_cluster_index(gl_FragCoord.xy, view_depth, l.screen_depth, l.grid_mode, l.log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER), base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            linear_color += foliage_light(base, roughness, translucency, height_frac, n, world, l.eye_exposure.xyz, lights[li]);
        }
    }

    hdr_color = (fm_u.params.w > 0.5)
        ? vec4(aces_srgb(linear_color, l.eye_exposure.w), 1.0)
        : vec4(max(linear_color, vec3(0.0)), 1.0);
    normal_roughness = vec4(n, roughness);
}
