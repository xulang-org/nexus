static const uint MAX_LIGHTS_PER_CLUSTER = 64u;

struct ShadowData {
    column_major float4x4 mvp[4];
    float4 direction_bias;
    float4 shadow_filter;
    float4 depth;
    float4 camera_depth;
    float4 ranges[4];
    float4 limits;
    float4 gradient_scales;
};

struct MeshletGpu {
    float4 bound_sphere;
    float4 cone;
    uint4 info;
};

struct MeshletInstanceGpu {
    column_major float4x4 model;
    column_major float4x4 normals;
    float4 scale_info;
    float4 base_metallic;
    float4 emission_roughness;
    float4 maps_normal;
    float4 surface;
    float4 uv_rect;
};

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

cbuffer VisShadeUniform : register(b0, space2) {
    column_major float4x4 view_proj;
    column_major float4x4 view;
    float4 ambient_count;
    float4 eye_exposure;
    float4 screen_depth;
    float4 grid_mode;
    float4 log_info;
    float4 sky_color;
    float4 irr_origin_nx;
    float4 irr_spacing_ny;
    float4 irr_dims;
    ShadowData s;
};

Texture2D<float4> ibl_brdf : register(t0, space0);
Texture2D<float4> ibl_env : register(t1, space0);
Texture2D<float> shadow_map : register(t2, space0);
Texture2D<float4> albedo0 : register(t3, space0);
Texture2D<float4> albedo1 : register(t4, space0);
Texture2D<float4> albedo2 : register(t5, space0);
Texture2D<float4> albedo3 : register(t6, space0);
Texture2D<uint> vis_tex : register(t7, space0);

SamplerState ibl_brdf_samp : register(s0, space0);
SamplerState ibl_env_samp : register(s1, space0);
SamplerState shadow_samp : register(s2, space0);
SamplerState albedo_samp0 : register(s3, space0);
SamplerState albedo_samp1 : register(s4, space0);
SamplerState albedo_samp2 : register(s5, space0);
SamplerState albedo_samp3 : register(s6, space0);

StructuredBuffer<MeshletGpu> meshlets : register(t8, space0);
StructuredBuffer<MeshletInstanceGpu> instances : register(t9, space0);
StructuredBuffer<float> verts : register(t10, space0);
StructuredBuffer<uint> indices : register(t11, space0);
StructuredBuffer<LightGpu> lights : register(t12, space0);
StructuredBuffer<uint> cluster_counts : register(t13, space0);
StructuredBuffer<uint> cluster_indices : register(t14, space0);
StructuredBuffer<ProbeShGpu> probes : register(t15, space0);

RWTexture2D<float4> out_hdr : register(u0, space1);
RWTexture2D<float4> out_norm_rough : register(u1, space1);

float3 unit_safe(float3 value) {
    float largest = max(abs(value.x), max(abs(value.y), abs(value.z)));
    if (!isfinite(largest) || largest == 0.0) return float3(0.0, 0.0, 0.0);
    float3 scaled = value / largest;
    return scaled / sqrt(dot(scaled, scaled));
}

float3 compute_bary(float4 c0, float4 c1, float4 c2, float2 px_ndc) {
    float3 v0 = float3(c0.x, c0.y, c0.w);
    float3 v1 = float3(c1.x, c1.y, c1.w);
    float3 v2 = float3(c2.x, c2.y, c2.w);
    float3 r0 = cross(v1, v2);
    float3 r1 = cross(v2, v0);
    float3 r2 = cross(v0, v1);
    float3 p = float3(px_ndc.x, px_ndc.y, 1.0);
    float3 lambda = float3(dot(r0, p), dot(r1, p), dot(r2, p));
    float sum_l = lambda.x + lambda.y + lambda.z;
    if (abs(sum_l) < 1e-12) return float3(1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0);
    return lambda / sum_l;
}

float3 material_direct(float3 base, float metallic, float roughness,
    float3 normal, float3 position, float3 eye, float3 light, float3 radiance) {
    float3 n = unit_safe(normal), v = unit_safe(eye - position), l = unit_safe(light), h = unit_safe(v + l);
    float nv = max(dot(n, v), 0.0001), nl = max(dot(n, l), 0.0);
    float nh = max(dot(n, h), 0.0), vh = clamp(dot(v, h), 0.0, 1.0);
    float alpha = roughness * roughness, a2 = alpha * alpha;
    float denominator = (nh * a2 - nh) * nh + 1.0;
    float distribution = a2 / (3.14159265359 * max(denominator * denominator, 1e-12));
    float visibility = 0.5 / max(nl * sqrt(nv * nv * (1.0 - a2) + a2) +
        nv * sqrt(nl * nl * (1.0 - a2) + a2), 0.000001);
    float3 f0 = lerp(float3(0.04, 0.04, 0.04), base, metallic);
    float factor = pow(1.0 - vh, 5.0);
    float3 fresnel = f0 + (float3(1.0, 1.0, 1.0) - f0) * factor;
    // Fdez-Aguera analytical GGX multi-scattering energy compensation.
    float4 r_ms = roughness * float4(-1.0, -0.0275, -0.572, 0.022) + float4(1.0, 0.0425, 1.04, -0.04);
    float a004 = min(r_ms.x * r_ms.x, exp2(-9.28 * nv)) * r_ms.x + r_ms.y;
    float2 ab_ms = float2(-1.04, 1.04) * a004 + r_ms.zw;
    float ess = clamp(ab_ms.x + ab_ms.y, 0.05, 1.0);
    float3 ms_comp = float3(1.0, 1.0, 1.0) + f0 * (1.0 / ess - 1.0);
    float3 diffuse = (float3(1.0, 1.0, 1.0) - fresnel) * (1.0 - metallic) * base / 3.14159265359;
    return (diffuse + distribution * visibility * fresnel * ms_comp) * radiance * nl;
}

float3 source_direct(float3 base, float metallic, float roughness,
    float3 normal, float3 position, float3 eye, LightGpu src) {
    float3 light = src.direction_range.xyz;
    float attenuation = 1.0;
    if (src.position_kind.w > 0.5) {
        float3 delta = src.position_kind.xyz - position;
        float distance2 = dot(delta, delta), radius2 = src.direction_range.w * src.direction_range.w;
        if (distance2 < 1e-12 || distance2 >= radius2) return float3(0.0, 0.0, 0.0);
        light = delta / sqrt(distance2);
        float relative2 = distance2 / radius2;
        float edge = max(0.0, 1.0 - relative2 * relative2);
        attenuation = edge * edge / max(distance2, 0.0001);
        if (src.position_kind.w > 1.5) {
            float cosine = dot(src.direction_range.xyz, -light);
            float transition = clamp((cosine - src.cone.x) / max(src.radiance_inner.w - src.cone.x, 0.000001), 0.0, 1.0);
            attenuation *= transition * transition * (3.0 - 2.0 * transition);
        }
    }
    return material_direct(base, metallic, roughness, normal, position, eye, light, src.radiance_inner.xyz * attenuation);
}

float3 eval_probe(uint idx, float3 n) {
    ProbeShGpu sh = probes[idx];
    return max(sh.dc.xyz + sh.px.xyz * n.x + sh.py.xyz * n.y + sh.pz.xyz * n.z, float3(0.0, 0.0, 0.0));
}

float3 sample_irradiance(float3 wpos, float3 n) {
    int nx = int(irr_origin_nx.w), ny = int(irr_spacing_ny.w), nz = int(irr_dims.x);
    float3 f = (wpos - irr_origin_nx.xyz) / irr_spacing_ny.xyz;
    int x0 = clamp(int(floor(f.x)), 0, nx - 1), y0 = clamp(int(floor(f.y)), 0, ny - 1), z0 = clamp(int(floor(f.z)), 0, nz - 1);
    int x1 = min(x0 + 1, nx - 1), y1 = min(y0 + 1, ny - 1), z1 = min(z0 + 1, nz - 1);
    float tx = clamp(f.x - float(x0), 0.0, 1.0), ty = clamp(f.y - float(y0), 0.0, 1.0), tz = clamp(f.z - float(z0), 0.0, 1.0);
    float3 c000 = eval_probe(uint((z0 * ny + y0) * nx + x0), n), c100 = eval_probe(uint((z0 * ny + y0) * nx + x1), n);
    float3 c010 = eval_probe(uint((z0 * ny + y1) * nx + x0), n), c110 = eval_probe(uint((z0 * ny + y1) * nx + x1), n);
    float3 c001 = eval_probe(uint((z1 * ny + y0) * nx + x0), n), c101 = eval_probe(uint((z1 * ny + y0) * nx + x1), n);
    float3 c011 = eval_probe(uint((z1 * ny + y1) * nx + x0), n), c111 = eval_probe(uint((z1 * ny + y1) * nx + x1), n);
    float3 c00 = lerp(c000, c100, tx), c10 = lerp(c010, c110, tx), c01 = lerp(c001, c101, tx), c11 = lerp(c011, c111, tx);
    return lerp(lerp(c00, c10, ty), lerp(c01, c11, ty), tz);
}

float2 shadow_slope_grad(float3 p, float3 px, float3 py) {
    float3 n = unit_safe(cross(px - p, py - p));
    if (abs(n.z) <= 0.00001) return float2(0.0, 0.0);
    return clamp(float2(-2.0 * n.x, 2.0 * n.y) / n.z, float2(-8.0, -8.0), float2(8.0, 8.0));
}

float cascade_layer_pcf(float3 p, float2 gradient, int layer, float bias, float texel, float2 atlas_size, float raster_bias) {
    if (p.x < -1.0 || p.x > 1.0 || p.y < -1.0 || p.y > 1.0 || p.z < 0.0 || p.z > 1.0) return 1.0;
    float adj_bias = bias + max(abs(gradient.x), abs(gradient.y)) * texel * raster_bias;
    float2 uv = float2(p.x * 0.5 + 0.5, 0.5 - p.y * 0.5);
    float visible = 0.0, total = 0.0;
    for (int y = -1; y <= 1; ++y) {
        for (int x = -1; x <= 1; ++x) {
            float2 at = (floor(uv / texel) + float2(float(x), float(y)) + float2(0.5, 0.5)) * texel;
            float2 weights = max(float2(1.5, 1.5) - abs((at - uv) / texel), float2(0.0, 0.0));
            float weight = weights.x * weights.y;
            total += weight;
            if (weight <= 0.0) continue;
            if (at.x < 0.0 || at.x > 1.0 || at.y < 0.0 || at.y > 1.0) { visible += weight; continue; }
            float2 atlas = (at + float2(float(layer % 2), float(layer / 2))) / atlas_size;
            float ref_d = shadow_map.SampleLevel(shadow_samp, atlas, 0.0).r;
            visible += (p.z + clamp(dot(gradient, at - uv), -0.025, 0.025) + adj_bias >= ref_d ? 1.0 : 0.0) * weight;
        }
    }
    return visible / max(total, 1e-6);
}

int point_shadow_face(float3 d) {
    float3 a = abs(d);
    if (a.x >= a.y && a.x >= a.z) return d.x >= 0.0 ? 0 : 1;
    if (a.y >= a.z) return d.y >= 0.0 ? 2 : 3;
    return d.z >= 0.0 ? 4 : 5;
}

float2 point_shadow_uv(float3 d, int face) {
    float2 p;
    if (face == 0) p = float2(d.z, d.y) / abs(d.x);
    else if (face == 1) p = float2(-d.z, d.y) / abs(d.x);
    else if (face == 2) p = float2(d.x, d.z) / abs(d.y);
    else if (face == 3) p = float2(-d.x, d.z) / abs(d.y);
    else if (face == 4) p = float2(-d.x, d.y) / abs(d.z);
    else p = float2(d.x, d.y) / abs(d.z);
    return p * float2(0.5, -0.5) + float2(0.5, 0.5);
}

float3 point_shadow_ray(float2 uv, int face) {
    float2 p = uv * float2(2.0, -2.0) + float2(-1.0, 1.0);
    if (face == 0) return float3(1.0, p.y, p.x);
    if (face == 1) return float3(-1.0, p.y, -p.x);
    if (face == 2) return float3(p.x, 1.0, p.y);
    if (face == 3) return float3(-p.x, -1.0, p.y);
    if (face == 4) return float3(-p.x, p.y, 1.0);
    return float3(p.x, p.y, -1.0);
}

float eval_point_vis_shadow(float3 world, float3 world_x, float3 world_y, float3 normal) {
    float3 delta = world - s.direction_bias.xyz;
    float major = max(abs(delta.x), max(abs(delta.y), abs(delta.z)));
    float receiver_z = s.depth.x / max(major, 0.000001) - s.depth.y;
    if (major <= 0.000001 || receiver_z < 0.0 || receiver_z > 1.0) return 1.0;
    int face = point_shadow_face(delta);
    float2 uv = point_shadow_uv(delta, face);
    float3 n = unit_safe(cross(world_x - world, world_y - world));
    if (dot(n, n) == 0.0) n = unit_safe(normal);
    float plane_distance = dot(n, delta);
    float bias = s.direction_bias.w + s.shadow_filter.y * (1.0 - max(0.0, dot(unit_safe(normal), unit_safe(-delta))));
    float visibility = 0.0, weight_sum = 0.0;
    for (int y = -1; y <= 1; ++y) {
        for (int x = -1; x <= 1; ++x) {
            float2 tap = (floor(uv / s.shadow_filter.x) + float2(float(x), float(y)) + float2(0.5, 0.5)) * s.shadow_filter.x;
            float2 dist_tex = tap / s.shadow_filter.x - uv / s.shadow_filter.x;
            float2 weights = max(float2(1.5, 1.5) - abs(dist_tex), float2(0.0, 0.0));
            float weight = weights.x * weights.y;
            weight_sum += weight;
            if (weight <= 0.0) continue;
            float3 ray = point_shadow_ray(tap, face);
            int adjacent = point_shadow_face(ray);
            float2 at = (clamp(floor(point_shadow_uv(ray, adjacent) / s.shadow_filter.x), float2(0.0, 0.0), float2(1.0 / s.shadow_filter.x - 1.0, 1.0 / s.shadow_filter.x - 1.0)) + float2(0.5, 0.5)) * s.shadow_filter.x;
            ray = point_shadow_ray(at, adjacent);
            float denom = dot(n, ray);
            if (abs(denom) <= 0.000001) { visibility += weight; continue; }
            float distance = plane_distance / denom;
            if (distance <= 0.0) { visibility += weight; continue; }
            float reference = s.depth.x / distance - s.depth.y;
            if (reference < 0.0 || reference > 1.0) { visibility += weight; continue; }
            float2 atlas = (at + float2(float(adjacent % 3), float(adjacent / 3))) / s.depth.zw;
            visibility += (reference + bias >= shadow_map.SampleLevel(shadow_samp, atlas, 0.0).r ? 1.0 : 0.0) * weight;
        }
    }
    return visibility / max(weight_sum, 1e-6);
}

float eval_vis_shadow(float3 world, float3 world_x, float3 world_y, float3 normal) {
    if (s.shadow_filter.w < 0.5) return 1.0;
    if (s.shadow_filter.w > 3.5) {
        float4 c0 = mul(s.mvp[0], float4(world, 1.0)), c0x = mul(s.mvp[0], float4(world_x, 1.0)), c0y = mul(s.mvp[0], float4(world_y, 1.0));
        float2 g0 = shadow_slope_grad(c0.xyz, c0x.xyz, c0y.xyz);
        float dist = dot(s.camera_depth, float4(world, 1.0));
        if (dist < s.limits.x || dist > s.limits.y) return 1.0;
        int layer = 0;
        if (dist > s.ranges[0].y && s.limits.z > 1.5) layer = 1;
        if (dist > s.ranges[1].y && s.limits.z > 2.5) layer = 2;
        if (dist > s.ranges[2].y && s.limits.z > 3.5) layer = 3;
        float4 p_cur = mul(s.mvp[layer], float4(world, 1.0));
        float scale = (layer == 0) ? 1.0 : ((layer == 1) ? s.gradient_scales.y : ((layer == 2) ? s.gradient_scales.z : s.gradient_scales.w));
        float bias = s.direction_bias.w + s.shadow_filter.y * (1.0 - max(0.0, dot(unit_safe(normal), s.direction_bias.xyz)));
        float4 range = s.ranges[layer];
        float vis = cascade_layer_pcf(p_cur.xyz, clamp(g0 * scale, float2(-8.0, -8.0), float2(8.0, 8.0)), layer, bias * range.w, s.shadow_filter.x, s.depth.zw, s.limits.w);
        if (range.y > range.z && dist > range.z) {
            float next_vis = 1.0;
            if (layer < 3 && float(layer + 1) < s.limits.z) {
                int next_layer = layer + 1;
                float4 p_next = mul(s.mvp[next_layer], float4(world, 1.0));
                float next_scale = (next_layer == 1) ? s.gradient_scales.y : ((next_layer == 2) ? s.gradient_scales.z : s.gradient_scales.w);
                next_vis = cascade_layer_pcf(p_next.xyz, clamp(g0 * next_scale, float2(-8.0, -8.0), float2(8.0, 8.0)), next_layer, bias * s.ranges[next_layer].w, s.shadow_filter.x, s.depth.zw, s.limits.w);
            }
            float alpha = clamp((dist - range.z) / (range.y - range.z), 0.0, 1.0);
            alpha = alpha * alpha * (3.0 - 2.0 * alpha);
            vis = lerp(vis, next_vis, alpha);
        }
        return vis;
    }
    if (s.shadow_filter.w > 2.5) {
        return eval_point_vis_shadow(world, world_x, world_y, normal);
    }
    float4 proj = mul(s.mvp[0], float4(world, 1.0)), proj_x = mul(s.mvp[0], float4(world_x, 1.0)), proj_y = mul(s.mvp[0], float4(world_y, 1.0));
    float3 p = proj.xyz / max(proj.w, 0.000001), px = proj_x.xyz / max(proj_x.w, 0.000001), py = proj_y.xyz / max(proj_y.w, 0.000001);
    if (proj.w <= 0.000001 || p.x < -1.0 || p.x > 1.0 || p.y < -1.0 || p.y > 1.0 || p.z < 0.0 || p.z > 1.0) return 1.0;
    float2 grad = shadow_slope_grad(p, px, py);
    float2 uv = float2(p.x * 0.5 + 0.5, 0.5 - p.y * 0.5);
    float3 to_l = s.shadow_filter.w > 1.5 ? unit_safe(s.direction_bias.xyz - world) : s.direction_bias.xyz;
    float bias = s.direction_bias.w + s.shadow_filter.y * (1.0 - max(0.0, dot(unit_safe(normal), to_l)));
    float vis = 0.0;
    for (int y = -1; y <= 1; ++y) {
        for (int x = -1; x <= 1; ++x) {
            float2 at = (floor(uv / s.shadow_filter.x) + float2(float(x), float(y)) + float2(0.5, 0.5)) * s.shadow_filter.x;
            if (at.x < 0.0 || at.x > 1.0 || at.y < 0.0 || at.y > 1.0) vis += 1.0;
            else vis += (p.z + clamp(dot(grad, at - uv), -0.025, 0.025) + bias >= shadow_map.SampleLevel(shadow_samp, at, 0.0).r ? 1.0 : 0.0);
        }
    }
    return vis / 9.0;
}

float4 sample_albedo_grad(int slot, float2 uv, float2 grad_x, float2 grad_y) {
    if (slot == 1) return albedo0.SampleGrad(albedo_samp0, uv, grad_x, grad_y);
    if (slot == 2) return albedo1.SampleGrad(albedo_samp1, uv, grad_x, grad_y);
    if (slot == 3) return albedo2.SampleGrad(albedo_samp2, uv, grad_x, grad_y);
    if (slot == 4) return albedo3.SampleGrad(albedo_samp3, uv, grad_x, grad_y);
    return float4(1.0, 1.0, 1.0, 1.0);
}

[numthreads(8, 8, 1)]
void main(uint3 dispatch_id : SV_DispatchThreadID) {
    uint2 gid = dispatch_id.xy;
    uint sw = uint(screen_depth.x), sh = uint(screen_depth.y);
    if (gid.x >= sw || gid.y >= sh) return;

    uint vis_id = vis_tex.Load(int3(gid, 0));
    if (vis_id == 0u) {
        out_hdr[gid] = float4(sky_color.rgb, 1.0);
        out_norm_rough[gid] = float4(0.0, 0.0, 0.0, 1.0);
        return;
    }

    uint raw = vis_id - 1u, mid = raw >> 8u, prim = raw & 0xFFu;
    MeshletGpu m = meshlets[mid];
    MeshletInstanceGpu inst = instances[m.info.x];
    uint base_idx = m.info.y + prim * 3u;
    uint i0 = indices[base_idx + 0u], i1 = indices[base_idx + 1u], i2 = indices[base_idx + 2u];
    uint v0b = i0 * 16u, v1b = i1 * 16u, v2b = i2 * 16u;

    float3 lp0 = float3(verts[v0b + 0u], verts[v0b + 1u], verts[v0b + 2u]);
    float3 lp1 = float3(verts[v1b + 0u], verts[v1b + 1u], verts[v1b + 2u]);
    float3 lp2 = float3(verts[v2b + 0u], verts[v2b + 1u], verts[v2b + 2u]);
    float4 w0_4 = mul(inst.model, float4(lp0, 1.0)), w1_4 = mul(inst.model, float4(lp1, 1.0)), w2_4 = mul(inst.model, float4(lp2, 1.0));
    float4 c0 = mul(view_proj, w0_4), c1 = mul(view_proj, w1_4), c2 = mul(view_proj, w2_4);

    float2 inv_wh = float2(1.0 / screen_depth.x, 1.0 / screen_depth.y);
    float2 px_ndc = float2((float(gid.x) + 0.5) * inv_wh.x * 2.0 - 1.0, 1.0 - (float(gid.y) + 0.5) * inv_wh.y * 2.0);
    float2 dx_ndc = float2(2.0 * inv_wh.x, 0.0), dy_ndc = float2(0.0, -2.0 * inv_wh.y);

    float3 bary = compute_bary(c0, c1, c2, px_ndc);
    float3 bary_dx = compute_bary(c0, c1, c2, px_ndc + dx_ndc);
    float3 bary_dy = compute_bary(c0, c1, c2, px_ndc + dy_ndc);

    float3 world_pos = w0_4.xyz * bary.x + w1_4.xyz * bary.y + w2_4.xyz * bary.z;
    float3 world_x = w0_4.xyz * bary_dx.x + w1_4.xyz * bary_dx.y + w2_4.xyz * bary_dx.z;
    float3 world_y = w0_4.xyz * bary_dy.x + w1_4.xyz * bary_dy.y + w2_4.xyz * bary_dy.z;

    float4 col0 = float4(verts[v0b + 3u], verts[v0b + 4u], verts[v0b + 5u], verts[v0b + 6u]);
    float4 col1 = float4(verts[v1b + 3u], verts[v1b + 4u], verts[v1b + 5u], verts[v1b + 6u]);
    float4 col2 = float4(verts[v2b + 3u], verts[v2b + 4u], verts[v2b + 5u], verts[v2b + 6u]);
    float4 vcol = col0 * bary.x + col1 * bary.y + col2 * bary.z;

    float3 ln0 = float3(verts[v0b + 7u], verts[v0b + 8u], verts[v0b + 9u]);
    float3 ln1 = float3(verts[v1b + 7u], verts[v1b + 8u], verts[v1b + 9u]);
    float3 ln2 = float3(verts[v2b + 7u], verts[v2b + 8u], verts[v2b + 9u]);
    float3 local_n = unit_safe(ln0 * bary.x + ln1 * bary.y + ln2 * bary.z);
    if (dot(local_n, local_n) == 0.0) local_n = unit_safe(cross(lp1 - lp0, lp2 - lp0));
    float3 wn = unit_safe(mul(inst.normals, float4(local_n, 0.0)).xyz);
    float3 to_eye = unit_safe(eye_exposure.xyz - world_pos);
    if (inst.maps_normal.w > 0.5 && dot(wn, to_eye) < 0.0) wn = -wn;

    float2 uv0 = float2(verts[v0b + 10u], verts[v0b + 11u]);
    float2 uv1 = float2(verts[v1b + 10u], verts[v1b + 11u]);
    float2 uv2 = float2(verts[v2b + 10u], verts[v2b + 11u]);
    float2 uv_c = uv0 * bary.x + uv1 * bary.y + uv2 * bary.z;
    float2 uv_x = uv0 * bary_dx.x + uv1 * bary_dx.y + uv2 * bary_dx.z;
    float2 uv_y = uv0 * bary_dy.x + uv1 * bary_dy.y + uv2 * bary_dy.z;
    float2 sample_uv = inst.uv_rect.xy + uv_c * inst.uv_rect.zw;
    float2 grad_x = (uv_x - uv_c) * inst.uv_rect.zw;
    float2 grad_y = (uv_y - uv_c) * inst.uv_rect.zw;

    float3 base = clamp(inst.base_metallic.rgb * vcol.rgb, 0.0, 1.0);
    int tex_slot = int(inst.scale_info.y + 0.5);
    if (tex_slot >= 1 && tex_slot <= 4) base *= sample_albedo_grad(tex_slot, sample_uv, grad_x, grad_y).rgb;

    float metallic = clamp(inst.base_metallic.w, 0.0, 1.0);
    float roughness = clamp(inst.emission_roughness.w, 0.045, 1.0);
    float3 emission = max(inst.emission_roughness.rgb, 0.0);

    float shadow_vis = eval_vis_shadow(world_pos, world_x, world_y, wn);
    uint shadow_lid = uint(s.shadow_filter.z + 0.5);

    uint gx = max(uint(grid_mode.x), 1u), gy = max(uint(grid_mode.y), 1u), gz = max(uint(grid_mode.z), 1u);
    uint total_clusters = gx * gy * gz;
    float3 direct = float3(0.0, 0.0, 0.0);

    if (ambient_count.w > 0.5) {
        uint dir_count = min(cluster_counts[total_clusters], MAX_LIGHTS_PER_CLUSTER);
        for (uint di = 0u; di < dir_count; ++di) {
            uint lid = cluster_indices[total_clusters * MAX_LIGHTS_PER_CLUSTER + di];
            float vis = (s.shadow_filter.w > 0.5 && lid == shadow_lid) ? shadow_vis : 1.0;
            direct += source_direct(base, metallic, roughness, wn, world_pos, eye_exposure.xyz, lights[lid]) * vis;
        }
        float view_depth = -mul(view, float4(world_pos, 1.0)).z;
        uint cx = min(uint((float(gid.x) + 0.5) * inv_wh.x * float(gx)), gx - 1u);
        uint cy = min(uint((float(gid.y) + 0.5) * inv_wh.y * float(gy)), gy - 1u);
        float zn = screen_depth.z, zf = screen_depth.w, z_clamped = clamp(view_depth, zn, zf);
        float z_norm = (grid_mode.w < 0.5) ? clamp(log(max(z_clamped, zn) / zn) / max(log_info.x, 1e-6), 0.0, 0.999999)
            : clamp((z_clamped - zn) / max(zf - zn, 1e-6), 0.0, 0.999999);
        uint cz = min(uint(z_norm * float(gz)), gz - 1u), cid = (cz * gy + cy) * gx + cx;
        uint lcount = min(cluster_counts[cid], MAX_LIGHTS_PER_CLUSTER), list_base = cid * MAX_LIGHTS_PER_CLUSTER;
        for (uint i = 0u; i < lcount; ++i) {
            uint lid = cluster_indices[list_base + i];
            float vis = (s.shadow_filter.w > 0.5 && lid == shadow_lid) ? shadow_vis : 1.0;
            direct += source_direct(base, metallic, roughness, wn, world_pos, eye_exposure.xyz, lights[lid]) * vis;
        }
    }

    float3 irr = ambient_count.xyz;
    if (log_info.y > 0.5) irr += sample_irradiance(world_pos, wn) * log_info.z;

    float nv = clamp(dot(wn, to_eye), 0.001, 0.999);
    float3 f0 = lerp(float3(0.04, 0.04, 0.04), base, metallic);
    float kd_scalar = 1.0 - metallic;
    float3 kd_ibl = float3(kd_scalar, kd_scalar, kd_scalar);
    float3 specular_ibl = float3(0.0, 0.0, 0.0);
    if (irr_dims.y > 0.5) {
        float3 r_vec = unit_safe(reflect(-to_eye, wn));
        float u_eq = atan2(r_vec.z, r_vec.x) * (0.5 / 3.14159265359) + 0.5;
        float v_eq = acos(clamp(r_vec.y, -1.0, 1.0)) / 3.14159265359;
        float lod = clamp(roughness * 4.0, 0.0, 4.0);
        float3 prefiltered = ibl_env.SampleLevel(ibl_env_samp, float2(u_eq, v_eq), lod).rgb;
        float2 env_brdf = ibl_brdf.SampleLevel(ibl_brdf_samp, float2(nv, roughness), 0.0).rg;
        // Fdez-Aguera (JCGT 2019) / Turquin multi-scattering specular IBL energy conservation.
        float3 FssEss = f0 * env_brdf.x + env_brdf.y;
        float Ess = env_brdf.x + env_brdf.y;
        float Ems = max(1.0 - Ess, 0.0);
        float3 Favg = f0 + (float3(1.0, 1.0, 1.0) - f0) / 21.0;
        float3 Fms = FssEss * Favg / max(float3(1.0, 1.0, 1.0) - Ems * Favg, float3(1e-4, 1e-4, 1e-4));
        float3 spec_energy = FssEss + Fms * Ems;
        kd_ibl = max(float3(1.0, 1.0, 1.0) - spec_energy, float3(0.0, 0.0, 0.0)) * (1.0 - metallic);
        specular_ibl = prefiltered * spec_energy * log_info.w;
    }

    float3 hdr_rgb = max(direct + irr * base * kd_ibl + specular_ibl + emission, 0.0);
    out_hdr[gid] = float4(hdr_rgb, 1.0);
    out_norm_rough[gid] = float4(wn, roughness);
}
