cbuffer CsmMaskParams : register(b0, space2) {
    column_major float4x4 inv_view_proj;
    column_major float4x4 light_vp0;
    column_major float4x4 light_vp1;
    column_major float4x4 light_vp2;
    column_major float4x4 light_vp3;
    float4 screen_info;
    float4 light_bias;
    float4 shadow_filter;
    float4 camera_plane;
    float4 range0;
    float4 range1;
    float4 range2;
    float4 range3;
    float4 limits;
    float4 grad_scales;
    float4 depth_coeffs; // x=c0, y=c1, z=depth_only, w=contact_shadow_strength
    float4 reserved;     // x=temporal_phase, y=contact_len, z=contact_thickness, w=contact_steps
    column_major float4x4 view_proj;
};

Texture2D<float> hw_depth_shadow : register(t0, space0);
Texture2DArray<float4> csm_array_tex : register(t1, space0);
Texture2D<float> scene_depth_tex : register(t2, space0);
Texture2D<float4> scene_normal_tex : register(t3, space0);

SamplerComparisonState hw_cmp_samp : register(s0, space0);
SamplerState csm_samp : register(s1, space0);
SamplerState depth_samp : register(s2, space0);
SamplerState normal_samp : register(s3, space0);

RWTexture2D<float4> out_shadow_mask : register(u0, space1);

float csm_fract(float x) {
    return x - floor(x);
}

float3 csm_unit_safe(float3 v) {
    float l2 = dot(v, v);
    return (l2 > 1e-12) ? (v * rsqrt(l2)) : float3(0.0, 1.0, 0.0);
}

float trace_contact_shadow(float3 world, float3 normal, float3 toward_light, float2 frag_xy) {
    float contact_len = reserved.y;
    float strength = clamp(depth_coeffs.w, 0.0, 1.0);
    if (contact_len <= 1e-4 || strength <= 1e-4) return 1.0;
    if (dot(normal, toward_light) <= -0.05) return 1.0;

    int steps = clamp(int(reserved.w + 0.5), 4, 32);
    float base_thick = max(reserved.z, 1e-4);
    float3 ray_origin = world + normal * max(0.002, contact_len * 0.015);

    float2 cell = floor(frag_xy + float2(reserved.x * 29.0, reserved.x * 53.0));
    float ign = csm_fract(52.9829189 * csm_fract(dot(cell, float2(0.06711056, 0.00583715))));

    float contact_occ = 0.0;
    for (int s = 0; s < 32; ++s) {
        if (s >= steps) break;
        float t = (float(s) + max(ign, 0.08)) / float(steps);
        float3 p_ray = ray_origin + toward_light * (t * contact_len);
        float4 c_ray = mul(view_proj, float4(p_ray, 1.0));
        if (c_ray.w <= 1e-5) break;
        float3 ray_ndc = c_ray.xyz / c_ray.w;
        float2 suv = float2(ray_ndc.x * 0.5 + 0.5, 0.5 - ray_ndc.y * 0.5);
        if (suv.x <= 0.001 || suv.x >= 0.999 || suv.y <= 0.001 || suv.y >= 0.999 ||
            ray_ndc.z <= 1e-6 || ray_ndc.z >= 1.0) {
            break;
        }
        float sd = scene_depth_tex.SampleLevel(depth_samp, suv, 0.0).r;
        if (sd > ray_ndc.z + 1e-5) {
            float4 occ_raw = mul(inv_view_proj, float4(suv.x * 2.0 - 1.0, 1.0 - suv.y * 2.0, sd, 1.0));
            float3 w_occ = occ_raw.xyz / max(occ_raw.w, 1e-6);
            float thick_limit = base_thick * max(1.0, c_ray.w * 0.04);
            float occ_dist = length(p_ray - w_occ);
            if (occ_dist > 1e-4 && occ_dist < thick_limit) {
                float edge = clamp(min(min(suv.x, 1.0 - suv.x), min(suv.y, 1.0 - suv.y)) * 12.0, 0.0, 1.0);
                float tip_fade = 1.0 - smoothstep(0.7, 1.0, t);
                float thick_fade = 1.0 - smoothstep(thick_limit * 0.65, thick_limit, occ_dist);
                contact_occ = max(contact_occ, clamp(strength * edge * tip_fade * thick_fade, 0.0, 1.0));
                if (contact_occ > 0.85) break;
            }
        }
    }
    return 1.0 - contact_occ;
}

float sample_layered_csm_pcss(
    float2 uv,
    float receiver_z,
    uint layer,
    float bias,
    float slope,
    float texel,
    float pcss_radius,
    float2 frag_xy
) {
    float2 cell = floor(frag_xy + float2(reserved.x * 47.0, reserved.x * 17.0));
    float ign = csm_fract(52.9829189 * csm_fract(dot(cell, float2(0.06711056, 0.00583715))));
    float ang = 6.2831853 * ign;
    float search_r = pcss_radius * texel;
    float blocker_sum = 0.0;
    float blocker_count = 0.0;

    for (int k = 0; k < 16; ++k) {
        float r = sqrt((float(k) + 0.5) / 16.0);
        float theta = float(k) * 2.39996323 + ang;
        float2 offset = float2(cos(theta), sin(theta)) * (r * search_r);
        float2 clamped = clamp(uv + offset, float2(0.5 * texel, 0.5 * texel), float2(1.0 - 0.5 * texel, 1.0 - 0.5 * texel));
        float sample_d = csm_array_tex.SampleLevel(csm_samp, float3(clamped, float(layer)), 0.0).r;
        float tap_bias = bias + r * search_r * slope * 0.35;
        if (sample_d > receiver_z + tap_bias) {
            blocker_sum += max(0.0, sample_d - receiver_z);
            blocker_count += 1.0;
        }
    }
    if (blocker_count < 0.5) return 1.0;

    float avg_blocker_delta = blocker_sum / blocker_count;
    float penumbra_texels = clamp(0.75 + avg_blocker_delta * pcss_radius * 18.0, 0.75, pcss_radius * 2.5);
    float filter_r = penumbra_texels * texel;
    float vis = 0.0;
    for (int k = 0; k < 16; ++k) {
        float r = sqrt((float(k) + 0.5) / 16.0);
        float theta = float(k) * 2.39996323 + ang;
        float2 raw_at = uv + float2(cos(theta), sin(theta)) * (r * filter_r);
        if (raw_at.x < 0.0 || raw_at.x > 1.0 || raw_at.y < 0.0 || raw_at.y > 1.0) {
            vis += 1.0;
            continue;
        }
        float sample_d = csm_array_tex.SampleLevel(csm_samp, float3(raw_at, float(layer)), 0.0).r;
        float tap_bias = bias + r * filter_r * slope * 0.35;
        vis += (receiver_z + tap_bias >= sample_d) ? 1.0 : 0.0;
    }
    return vis / 16.0;
}

float sample_layered_cascade(
    float3 p,
    uint layer,
    float bias,
    float slope,
    float texel,
    float pcss_radius,
    float2 frag_xy
) {
    if (p.x < -1.0 || p.x > 1.0 || p.y < -1.0 || p.y > 1.0 || p.z < 0.0 || p.z > 1.0) return 1.0;
    float2 uv = float2(p.x * 0.5 + 0.5, 0.5 - p.y * 0.5);
    if (pcss_radius > 0.0001) {
        return sample_layered_csm_pcss(uv, p.z, layer, bias, slope, texel, pcss_radius, frag_xy);
    }
    float visible = 0.0;
    float total = 0.0;
    for (int y = -1; y <= 1; ++y) {
        for (int x = -1; x <= 1; ++x) {
            float2 at = (floor(uv / texel) + float2(float(x), float(y)) + 0.5) * texel;
            float2 weights = max(float2(1.5, 1.5) - abs((at - uv) / texel), float2(0.0, 0.0));
            float w = weights.x * weights.y;
            total += w;
            if (w <= 0.0) continue;
            if (at.x < 0.0 || at.x > 1.0 || at.y < 0.0 || at.y > 1.0) {
                visible += w;
                continue;
            }
            float sample_d = csm_array_tex.SampleLevel(csm_samp, float3(at, float(layer)), 0.0).r;
            float tap_bias = bias + length(at - uv) * slope * 0.35;
            visible += ((p.z + tap_bias >= sample_d) ? 1.0 : 0.0) * w;
        }
    }
    return visible / max(total, 1e-5);
}

float sample_hardware_depth_compare(float3 world, float3 normal, float3 toward_light, float2 frag_xy) {
    float4 proj = mul(light_vp0, float4(world, 1.0));
    if (proj.w <= 1e-6) return 1.0;
    float3 p = proj.xyz / proj.w;
    if (p.x < -1.0 || p.x > 1.0 || p.y < -1.0 || p.y > 1.0 || p.z < 0.0 || p.z > 1.0) return 1.0;

    float2 uv = float2(p.x * 0.5 + 0.5, 0.5 - p.y * 0.5);
    float slope = 1.0 - max(0.0, dot(normal, toward_light));
    float bias = light_bias.w + shadow_filter.y * slope;
    float texel = shadow_filter.x;
    float radius_texels = max(1.25, shadow_filter.z);

    float2 cell = floor(frag_xy + float2(reserved.x * 47.0, reserved.x * 17.0));
    float ign = csm_fract(52.9829189 * csm_fract(dot(cell, float2(0.06711056, 0.00583715))));
    float ang = 6.2831853 * ign;
    int tap_count = (shadow_filter.z > 0.0001) ? 16 : 4;
    float vis = 0.0;
    for (int k = 0; k < tap_count; ++k) {
        float r = sqrt((float(k) + 0.5) / float(tap_count));
        float theta = float(k) * 2.39996323 + ang;
        float2 offset = float2(cos(theta), sin(theta)) * (r * radius_texels * texel);
        float2 tap_uv = uv + offset;
        if (tap_uv.x < 0.0 || tap_uv.x > 1.0 || tap_uv.y < 0.0 || tap_uv.y > 1.0) {
            vis += 1.0;
            continue;
        }
        float ref_z = saturate(p.z + bias + length(offset) * slope * 0.35);
        vis += hw_depth_shadow.SampleCmpLevelZero(hw_cmp_samp, tap_uv, ref_z);
    }
    return vis / float(tap_count);
}

[numthreads(8, 8, 1)]
void main(uint3 dispatch_id : SV_DispatchThreadID) {
    uint2 gid = dispatch_id.xy;
    uint w = uint(screen_info.x);
    uint h = uint(screen_info.y);
    if (gid.x >= w || gid.y >= h) return;

    float2 frag_xy = float2(gid) + 0.5;
    float2 uv = frag_xy / screen_info.xy;
    float d = scene_depth_tex.SampleLevel(depth_samp, uv, 0.0).r;
    if (d <= 1e-6) {
        out_shadow_mask[gid] = float4(1.0, 0.0, 0.0, 1.0);
        return;
    }

    float ndc_x = uv.x * 2.0 - 1.0;
    float ndc_y = 1.0 - uv.y * 2.0;
    float4 w_raw = mul(inv_view_proj, float4(ndc_x, ndc_y, d, 1.0));
    float3 world = w_raw.xyz / max(w_raw.w, 1e-6);
    float3 nw = scene_normal_tex.SampleLevel(normal_samp, uv, 0.0).xyz;
    float3 normal = float3(0.0, 1.0, 0.0);
    if (depth_coeffs.z < 0.5 && dot(nw, nw) > 1e-8) {
        normal = csm_unit_safe(nw);
    } else {
        float2 inv_wh = 1.0 / max(screen_info.xy, float2(1.0, 1.0));
        float sx = (gid.x + 1u < w) ? 1.0 : -1.0;
        float sy = (gid.y + 1u < h) ? 1.0 : -1.0;
        float2 uv_x = uv + float2(inv_wh.x * sx, 0.0);
        float2 uv_y = uv + float2(0.0, inv_wh.y * sy);
        float dx_d = scene_depth_tex.SampleLevel(depth_samp, uv_x, 0.0).r;
        float dy_d = scene_depth_tex.SampleLevel(depth_samp, uv_y, 0.0).r;
        if (dx_d > 1e-6 && dy_d > 1e-6) {
            float4 wx_raw = mul(inv_view_proj, float4(uv_x.x * 2.0 - 1.0, 1.0 - uv_x.y * 2.0, dx_d, 1.0));
            float4 wy_raw = mul(inv_view_proj, float4(uv_y.x * 2.0 - 1.0, 1.0 - uv_y.y * 2.0, dy_d, 1.0));
            float3 dvx = (wx_raw.xyz / max(wx_raw.w, 1e-6) - world) * sx;
            float3 dvy = (world - wy_raw.xyz / max(wy_raw.w, 1e-6)) * sy;
            normal = csm_unit_safe(cross(dvx, dvy));
        }
    }

    float3 toward_light = (shadow_filter.w > 1.5)
        ? csm_unit_safe(light_bias.xyz - world)
        : csm_unit_safe(light_bias.xyz);

    if (screen_info.z > 0.5) {
        float hw_vis = sample_hardware_depth_compare(world, normal, toward_light, frag_xy);
        if (hw_vis > 0.001) {
            hw_vis *= trace_contact_shadow(world, normal, toward_light, frag_xy);
        }
        out_shadow_mask[gid] = float4(hw_vis, 0.0, 0.0, 1.0);
        return;
    }

    float distance = dot(camera_plane, float4(world, 1.0));
    if (distance < limits.x || distance > limits.y) {
        float c_vis = trace_contact_shadow(world, normal, toward_light, frag_xy);
        out_shadow_mask[gid] = float4(c_vis, 0.0, 0.0, 1.0);
        return;
    }

    float4 p0 = mul(light_vp0, float4(world, 1.0));
    float4 p1 = mul(light_vp1, float4(world, 1.0));
    float4 p2 = mul(light_vp2, float4(world, 1.0));
    float4 p3 = mul(light_vp3, float4(world, 1.0));

    uint layer = 0u;
    if (distance > range0.y && limits.z > 1.5) layer = 1u;
    if (distance > range1.y && limits.z > 2.5) layer = 2u;
    if (distance > range2.y && limits.z > 3.5) layer = 3u;

    float3 p = p0.xyz / max(p0.w, 1e-6);
    float4 range = range0;
    float grad_scale = 1.0;
    float3 next_p = p1.xyz / max(p1.w, 1e-6);
    float4 next_range = range1;
    float next_grad_scale = grad_scales.y;

    if (layer == 1u) {
        p = p1.xyz / max(p1.w, 1e-6);
        range = range1;
        grad_scale = grad_scales.y;
        next_p = p2.xyz / max(p2.w, 1e-6);
        next_range = range2;
        next_grad_scale = grad_scales.z;
    } else if (layer == 2u) {
        p = p2.xyz / max(p2.w, 1.0e-6);
        range = range2;
        grad_scale = grad_scales.z;
        next_p = p3.xyz / max(p3.w, 1e-6);
        next_range = range3;
        next_grad_scale = grad_scales.w;
    } else if (layer == 3u) {
        p = p3.xyz / max(p3.w, 1e-6);
        range = range3;
        grad_scale = grad_scales.w;
    }

    float pcss_radius = max(0.0, shadow_filter.z);
    float slope = 1.0 - max(0.0, dot(normal, toward_light));
    float texel = shadow_filter.x;
    float layer_bias = light_bias.w * range.w + shadow_filter.y * slope * grad_scale;
    float layer_pcss = (pcss_radius > 0.0001)
        ? max(0.75, pcss_radius / max(grad_scale / max(range.w, 1e-4), 1.0))
        : 0.0;

    float current = sample_layered_cascade(p, layer, layer_bias, slope, texel, layer_pcss, frag_xy);
    if (range.y > range.z && distance > range.z) {
        float next_vis = 1.0;
        if (float(layer + 1u) < limits.z) {
            float next_bias = light_bias.w * next_range.w + shadow_filter.y * slope * next_grad_scale;
            float next_pcss = (pcss_radius > 0.0001)
                ? max(0.75, pcss_radius / max(next_grad_scale / max(next_range.w, 1e-4), 1.0))
                : 0.0;
            next_vis = sample_layered_cascade(next_p, layer + 1u, next_bias, slope, texel, next_pcss, frag_xy);
        }
        float alpha = clamp((distance - range.z) / (range.y - range.z), 0.0, 1.0);
        alpha = alpha * alpha * (3.0 - 2.0 * alpha);
        current = lerp(current, next_vis, alpha);
    }

    if (current > 0.001) {
        current *= trace_contact_shadow(world, normal, toward_light, frag_xy);
    }

    float cascade_norm = float(layer) / max(limits.z - 1.0, 1.0);
    out_shadow_mask[gid] = float4(current, cascade_norm, 0.0, 1.0);
}
