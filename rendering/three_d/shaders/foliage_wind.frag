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
layout(set = 2, binding = 1) uniform sampler2D shadow_texture;
layout(set = 2, binding = 2) uniform sampler2D ao_bent_tex;
layout(set = 2, binding = 3, std430) readonly buffer LightsBuf { LightGpu lights[]; };
layout(set = 2, binding = 4, std430) readonly buffer CountsBuf { uint cluster_counts[]; };
layout(set = 2, binding = 5, std430) readonly buffer IndicesBuf { uint cluster_indices[]; };
layout(set = 2, binding = 6, std430) readonly buffer ProbesBuf { ProbeShGpu probes[]; };

layout(set = 3, binding = 0, std140) uniform FoliageMatUniform {
    vec4 base_rough;
    vec4 tip_sss;
    vec4 params;
} fm_u;

layout(set = 3, binding = 1, std140) uniform ClusteredLighting {
    vec4 ambient_count; vec4 eye_exposure; vec4 screen_depth; vec4 grid_mode; vec4 log_info;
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
    vec4 origin_nx; vec4 spacing_ny; vec4 dims_mode; vec4 ao_bent_params;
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
    vec3 n = unit_safe(world_normal);
    if (!gl_FrontFacing) n = -n;

    float shadow_vis = 1.0;
    int shadow_light_idx = -1;
    if (s.shadow_filter.w > 0.5 && s.shadow_filter.w < 4.5) {
        shadow_light_idx = int(s.shadow_filter.z);
        if (s.shadow_filter.w > 3.5) {
            shadow_vis = cascade_shadow_visibility(world, n,
                s.mvp[0] * vec4(world, 1.0), s.mvp[1] * vec4(world, 1.0),
                s.mvp[2] * vec4(world, 1.0), s.mvp[3] * vec4(world, 1.0),
                s.camera_depth, s.ranges[0], s.ranges[1], s.ranges[2], s.ranges[3], s.limits,
                s.direction_bias, s.shadow_filter, s.depth, s.gradient_scales, gl_FragCoord.xy, 0);
        } else {
            shadow_vis = shadow_visibility(world, n, s.mvp[0], s.direction_bias,
                s.shadow_filter, s.depth, s.gradient_scales.x, gl_FragCoord.xy, 0);
        }
    }

    if (fade <= 0.001) discard;
    if (fm_u.params.z > 0.5 && fade < 0.999) {
        if (fade < bayer4x4(uvec2(gl_FragCoord.xy))) discard;
    }

    vec4 texel = textureGrad(albedo_tex, texture_uv, duv_dx, duv_dy);
    float alpha = texel.a * vertex_color.a;
    if (fm_u.params.x > 0.0 && alpha < fm_u.params.x) discard;

    if (s.shadow_filter.w > 4.5) {
        shadow_light_idx = int(s.shadow_filter.z);
        vec2 mask_uv = gl_FragCoord.xy / max(l.screen_depth.xy, vec2(1.0));
        shadow_vis = clamp(textureLod(shadow_texture, mask_uv, 0.0).r, 0.0, 1.0);
    }

    vec3 gradient_tint = mix(fm_u.base_rough.rgb, fm_u.tip_sss.rgb, clamp(height_frac, 0.0, 1.0));
    float ao = mix(fm_u.params.y, 1.0, clamp(height_frac, 0.0, 1.0));
    vec3 leaf_chroma = texel.rgb * vertex_color.rgb * instance_tint * gradient_tint;
    vec3 base = leaf_chroma * ao;
    float roughness = clamp(fm_u.base_rough.w, 0.045, 1.0);
    float translucency = max(fm_u.tip_sss.w, 0.0);

    vec3 n_gi = n;
    vec3 diff_ao = vec3(1.0);
    if (irr.ao_bent_params.w > 0.5) {
        vec2 px_uv = gl_FragCoord.xy / max(l.screen_depth.xy, vec2(1.0));
        vec4 ab = textureLod(ao_bent_tex, px_uv, 0.0);
        float ao_val = clamp(ab.x, 0.0, 1.0);
        float b_l2 = dot(ab.yzw, ab.yzw);
        if (b_l2 > 1e-8) {
            vec3 b_unit = ab.yzw * inversesqrt(b_l2);
            float bent_str = clamp(irr.ao_bent_params.y, 0.0, 1.0);
            n_gi = unit_safe(mix(n, b_unit, bent_str));
            float ndb = dot(n_gi, n);
            if (ndb < 0.05) n_gi = unit_safe(n_gi + n * (0.05 - ndb));
        }
        if (irr.ao_bent_params.x > 1e-4) {
            float ao_eff = mix(1.0, ao_val, clamp(irr.ao_bent_params.x, 0.0, 1.0));
            vec3 base_c = clamp(leaf_chroma, vec3(0.0), vec3(1.0));
            vec3 mb_a = 2.0404 * base_c - 0.3324;
            vec3 mb_b = -4.7951 * base_c + 0.6417;
            vec3 mb_c = 2.7552 * base_c + 0.6903;
            vec3 ao_mb = ((ao_eff * mb_a + mb_b) * ao_eff + mb_c) * ao_eff;
            diff_ao = clamp(max(vec3(ao_eff), ao_mb), vec3(0.0), vec3(1.0));
        }
    }

    vec3 indirect_ambient = l.ambient_count.xyz;
    if (irr.dims_mode.y > 0.5) indirect_ambient += xu_sample_irradiance(world, n_gi, irr.origin_nx, irr.spacing_ny, irr.dims_mode) * irr.dims_mode.z;
    vec3 linear_color = indirect_ambient * base * diff_ao;

    uint total_clusters = uint(l.grid_mode.x) * uint(l.grid_mode.y) * uint(l.grid_mode.z);
    uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
    for (uint di = 0u; di < dir_count; ++di) {
        uint li = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
        float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
        linear_color += foliage_light(base, roughness, translucency, height_frac, n, world, l.eye_exposure.xyz, lights[li]) * vis;
    }
    if (l.ambient_count.w > 0.5) {
        uint cid = xu_cluster_index(gl_FragCoord.xy, view_depth, l.screen_depth, l.grid_mode, l.log_info);
        uint local_count = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER), base_idx = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint ci = 0u; ci < local_count; ++ci) {
            uint li = cluster_indices[base_idx + ci];
            float vis = (int(li) == shadow_light_idx) ? shadow_vis : 1.0;
            linear_color += foliage_light(base, roughness, translucency, height_frac, n, world, l.eye_exposure.xyz, lights[li]) * vis;
        }
    }

    hdr_color = (fm_u.params.w > 0.5)
        ? vec4(aces_srgb(linear_color, l.eye_exposure.w), 1.0)
        : vec4(max(linear_color, vec3(0.0)), 1.0);
    normal_roughness = vec4(n, roughness);
}
