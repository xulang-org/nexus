cbuffer ShadowDenoiseParams : register(b0, space2) {
    column_major float4x4 reproj;
    column_major float4x4 inv_view_proj;
    float4 screen_mode;
    float4 filter_cfg;
};

Texture2D<float4> curr_mask : register(t0, space0);
Texture2D<float4> prev_history : register(t1, space0);
Texture2D<float> scene_depth : register(t2, space0);
Texture2D<float4> scene_normal : register(t3, space0);

SamplerState s_curr : register(s0, space0);
SamplerState s_prev : register(s1, space0);
SamplerState s_depth : register(s2, space0);
SamplerState s_norm : register(s3, space0);

RWTexture2D<float4> dst_mask : register(u0, space1);

float3 sd_unit_safe(float3 v) {
    float l2 = dot(v, v);
    return (l2 > 1e-12) ? (v * rsqrt(l2)) : float3(0.0, 1.0, 0.0);
}

float3 reconstruct_world(float4x4 inv_vp, float2 uv, float d) {
    float4 raw = mul(inv_vp, float4(uv.x * 2.0 - 1.0, 1.0 - uv.y * 2.0, d, 1.0));
    return raw.xyz / max(raw.w, 1e-6);
}

float3 resolve_normal(uint2 px, uint w, uint h, float2 uv, float2 inv_res, float3 world_c, float depth_only_flag) {
    if (depth_only_flag < 0.5) {
        float3 nw = scene_normal.SampleLevel(s_norm, uv, 0.0).xyz;
        if (dot(nw, nw) > 1e-8) {
            return sd_unit_safe(nw);
        }
    }
    float sx = (px.x + 1u < w) ? 1.0 : -1.0;
    float sy = (px.y + 1u < h) ? 1.0 : -1.0;
    float2 uv_x = uv + float2(inv_res.x * sx, 0.0);
    float2 uv_y = uv + float2(0.0, inv_res.y * sy);
    float dx_d = scene_depth.SampleLevel(s_depth, uv_x, 0.0).r;
    float dy_d = scene_depth.SampleLevel(s_depth, uv_y, 0.0).r;
    if (dx_d > 1e-6 && dy_d > 1e-6) {
        float3 dvx = (reconstruct_world(inv_view_proj, uv_x, dx_d) - world_c) * sx;
        float3 dvy = (world_c - reconstruct_world(inv_view_proj, uv_y, dy_d)) * sy;
        return sd_unit_safe(cross(dvx, dvy));
    }
    return float3(0.0, 1.0, 0.0);
}

[numthreads(8, 8, 1)]
void main(uint3 dispatch_id : SV_DispatchThreadID) {
    uint2 gid = dispatch_id.xy;
    uint w = uint(screen_mode.x);
    uint h = uint(screen_mode.y);
    if (gid.x >= w || gid.y >= h) return;

    float2 inv_res = 1.0 / max(screen_mode.xy, float2(1.0, 1.0));
    float2 uv = (float2(gid) + 0.5) * inv_res;
    float d_c = scene_depth.SampleLevel(s_depth, uv, 0.0).r;
    float4 c_val = curr_mask.SampleLevel(s_curr, uv, 0.0);
    if (d_c <= 1e-6) {
        dst_mask[gid] = float4(1.0, 0.0, 0.0, 0.0);
        return;
    }

    if (screen_mode.z < 0.5) {
        float m1 = 0.0, m2 = 0.0, v_min = c_val.r, v_max = c_val.r, w_cnt = 0.0;
        for (int dy = -1; dy <= 1; ++dy) {
            for (int dx = -1; dx <= 1; ++dx) {
                float2 suv = clamp(uv + float2(float(dx), float(dy)) * inv_res, inv_res * 0.5, 1.0 - inv_res * 0.5);
                float sd = scene_depth.SampleLevel(s_depth, suv, 0.0).r;
                if (sd <= 1e-6) continue;
                float sv = curr_mask.SampleLevel(s_curr, suv, 0.0).r;
                m1 += sv;
                m2 += sv * sv;
                v_min = min(v_min, sv);
                v_max = max(v_max, sv);
                w_cnt += 1.0;
            }
        }
        float inv_n = 1.0 / max(w_cnt, 1.0);
        float mean = m1 * inv_n;
        float variance = max(m2 * inv_n - mean * mean, 0.0);
        float sigma = sqrt(variance);

        if (filter_cfg.x < 0.5) {
            dst_mask[gid] = float4(c_val.r, c_val.g, variance, 1.0);
            return;
        }

        float4 clip_prev = mul(reproj, float4(uv.x * 2.0 - 1.0, 1.0 - uv.y * 2.0, d_c, 1.0));
        if (clip_prev.w <= 1e-5) {
            dst_mask[gid] = float4(c_val.r, c_val.g, variance, 1.0);
            return;
        }
        float2 ndc_prev = clip_prev.xy / clip_prev.w;
        float2 prev_uv = float2(ndc_prev.x * 0.5 + 0.5, 0.5 - ndc_prev.y * 0.5);
        if (prev_uv.x <= 0.0 || prev_uv.x >= 1.0 || prev_uv.y <= 0.0 || prev_uv.y >= 1.0) {
            dst_mask[gid] = float4(c_val.r, c_val.g, variance, 1.0);
            return;
        }

        float4 hist = prev_history.SampleLevel(s_prev, prev_uv, 0.0);
        if (hist.a < 0.1) {
            dst_mask[gid] = float4(c_val.r, c_val.g, variance, 1.0);
            return;
        }

        float box_lo = max(v_min, mean - 1.5 * sigma);
        float box_hi = min(v_max, mean + 1.5 * sigma);
        float clamped_hist = clamp(hist.r, box_lo, box_hi);
        float motion_px = length((prev_uv - uv) * screen_mode.xy);
        float vel_atten = 1.0 / (1.0 + motion_px * 0.15);
        float alpha = clamp(screen_mode.w * vel_atten, 0.0, 0.95);
        float out_vis = lerp(c_val.r, clamped_hist, alpha);
        float out_var = lerp(variance, hist.b, alpha * 0.5);
        dst_mask[gid] = float4(clamp(out_vis, 0.0, 1.0), c_val.g, out_var, 1.0);
        return;
    }

    float3 world_c = reconstruct_world(inv_view_proj, uv, d_c);
    float3 norm_c = resolve_normal(gid, w, h, uv, inv_res, world_c, filter_cfg.y);
    float step_px = max(screen_mode.w, 1.0);
    float plane_sigma = max(0.015 * step_px, 0.008);
    float phi_v = max(filter_cfg.z, 0.25) * sqrt(max(c_val.b, 1e-5)) + 1e-3;
    float norm_pow = max(filter_cfg.w, 4.0);

    static const float kw[5] = { 0.0625, 0.25, 0.375, 0.25, 0.0625 };
    float sum_vis = 0.0, sum_var = 0.0, sum_w = 0.0;

    for (int ky = -2; ky <= 2; ++ky) {
        for (int kx = -2; kx <= 2; ++kx) {
            int sx_i = clamp(int(gid.x) + kx * int(step_px), 0, int(w) - 1);
            int sy_i = clamp(int(gid.y) + ky * int(step_px), 0, int(h) - 1);
            uint2 spx = uint2(uint(sx_i), uint(sy_i));
            float2 suv = (float2(spx) + 0.5) * inv_res;
            float sd = scene_depth.SampleLevel(s_depth, suv, 0.0).r;
            if (sd <= 1e-6) continue;

            float4 sval = curr_mask.SampleLevel(s_curr, suv, 0.0);
            float3 world_s = reconstruct_world(inv_view_proj, suv, sd);
            float plane_dist = abs(dot(norm_c, world_s - world_c));
            float w_z = exp(-plane_dist / plane_sigma);

            float w_n = 1.0;
            if (filter_cfg.y < 0.5) {
                float3 sn_raw = scene_normal.SampleLevel(s_norm, suv, 0.0).xyz;
                if (dot(sn_raw, sn_raw) > 1e-8) {
                    w_n = pow(max(dot(norm_c, sd_unit_safe(sn_raw)), 0.0), norm_pow);
                }
            }
            float w_v = (kx == 0 && ky == 0) ? 1.0 : exp(-abs(sval.r - c_val.r) / phi_v);
            float k_spatial = kw[kx + 2] * kw[ky + 2];
            float weight = k_spatial * w_z * w_n * w_v;
            sum_vis += sval.r * weight;
            sum_var += sval.b * weight * weight;
            sum_w += weight;
        }
    }

    float inv_sum = (sum_w > 1e-6) ? (1.0 / sum_w) : 0.0;
    float final_vis = (sum_w > 1e-6) ? (sum_vis * inv_sum) : c_val.r;
    float final_var = (sum_w > 1e-6) ? (sum_var * inv_sum * inv_sum) : c_val.b;
    dst_mask[gid] = float4(clamp(final_vis, 0.0, 1.0), c_val.g, final_var, 1.0);
}
