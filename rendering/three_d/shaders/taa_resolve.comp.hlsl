cbuffer TaaParams : register(b0, space2) {
    column_major float4x4 reproj;
    float4 info;
};

Texture2D<float4> curr_hdr : register(t0, space0);
Texture2D<float4> prev_history : register(t1, space0);
Texture2D<float> src_depth : register(t2, space0);
SamplerState curr_sampler : register(s0, space0);
SamplerState prev_sampler : register(s1, space0);
SamplerState depth_sampler : register(s2, space0);
RWTexture2D<float4> dst_history : register(u0, space1);

float karis_luma(float3 c) {
    return max(dot(c, float3(0.2126, 0.7152, 0.0722)), 0.0);
}

float3 karis_tone(float3 c) {
    float3 sc = max(c, float3(0.0, 0.0, 0.0));
    return sc / (1.0 + karis_luma(sc));
}

float3 karis_inv(float3 c) {
    float3 sc = max(c, float3(0.0, 0.0, 0.0));
    return sc / max(1.0 - karis_luma(sc), 1e-4);
}

float3 rgb_to_ycocg(float3 c) {
    return float3(
        dot(c, float3(0.25, 0.50, 0.25)),
        dot(c, float3(0.50, 0.00, -0.50)),
        dot(c, float3(-0.25, 0.50, -0.25))
    );
}

float3 ycocg_to_rgb(float3 ycc) {
    return float3(
        ycc.x + ycc.y - ycc.z,
        ycc.x + ycc.z,
        ycc.x - ycc.y - ycc.z
    );
}

float3 sample_history_catmull_rom(float2 uv, float2 tex_size, float2 inv_res) {
    float2 sample_pos = uv * tex_size;
    float2 tex_pos1 = floor(sample_pos - 0.5) + 0.5;
    float2 f = sample_pos - tex_pos1;
    float2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    float2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    float2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    float2 w3 = f * f * (-0.5 + 0.5 * f);
    float2 w12 = w1 + w2;
    float2 offset12 = w2 / max(w12, float2(1e-5, 1e-5));
    float2 uv_min = 0.5 * inv_res;
    float2 uv_max = 1.0 - 0.5 * inv_res;
    float2 tc0 = clamp((tex_pos1 - 1.0) * inv_res, uv_min, uv_max);
    float2 tc3 = clamp((tex_pos1 + 2.0) * inv_res, uv_min, uv_max);
    float2 tc12 = clamp((tex_pos1 + offset12) * inv_res, uv_min, uv_max);

    float wt = w12.x * w0.y;
    float wl = w0.x * w12.y;
    float wc = w12.x * w12.y;
    float wr = w3.x * w12.y;
    float wb = w12.x * w3.y;
    float wsum = wt + wl + wc + wr + wb;

    float3 result =
        prev_history.SampleLevel(prev_sampler, float2(tc12.x, tc0.y), 0.0).rgb * wt +
        prev_history.SampleLevel(prev_sampler, float2(tc0.x, tc12.y), 0.0).rgb * wl +
        prev_history.SampleLevel(prev_sampler, float2(tc12.x, tc12.y), 0.0).rgb * wc +
        prev_history.SampleLevel(prev_sampler, float2(tc3.x, tc12.y), 0.0).rgb * wr +
        prev_history.SampleLevel(prev_sampler, float2(tc12.x, tc3.y), 0.0).rgb * wb;
    return max(result / max(wsum, 1e-5), float3(0.0, 0.0, 0.0));
}

float3 ray_clip_aabb(float3 hist, float3 mean, float3 aabb_min, float3 aabb_max) {
    float3 dir = hist - mean;
    float t = 1.0;
    if (hist.x > aabb_max.x) t = min(t, (aabb_max.x - mean.x) / max(dir.x, 1e-6));
    else if (hist.x < aabb_min.x) t = min(t, (aabb_min.x - mean.x) / min(dir.x, -1e-6));
    if (hist.y > aabb_max.y) t = min(t, (aabb_max.y - mean.y) / max(dir.y, 1e-6));
    else if (hist.y < aabb_min.y) t = min(t, (aabb_min.y - mean.y) / min(dir.y, -1e-6));
    if (hist.z > aabb_max.z) t = min(t, (aabb_max.z - mean.z) / max(dir.z, 1e-6));
    else if (hist.z < aabb_min.z) t = min(t, (aabb_min.z - mean.z) / min(dir.z, -1e-6));
    return mean + dir * clamp(t, 0.0, 1.0);
}

[numthreads(8, 8, 1)]
void main(uint3 dispatch_id : SV_DispatchThreadID) {
    uint2 gid = dispatch_id.xy;
    uint w = uint(info.x), h = uint(info.y);
    if (gid.x >= w || gid.y >= h) return;

    float2 inv_res = float2(1.0 / info.x, 1.0 / info.y);
    float2 uv = (float2(gid) + 0.5) * inv_res;
    float3 curr = curr_hdr.SampleLevel(curr_sampler, uv, 0.0).rgb;

    if (info.w < 0.5) {
        dst_history[gid] = float4(curr, 1.0);
        return;
    }

    float d = src_depth.SampleLevel(depth_sampler, uv, 0.0).r;
    float3 m1 = float3(0.0, 0.0, 0.0);
    float3 m2 = float3(0.0, 0.0, 0.0);
    float3 min_c = rgb_to_ycocg(karis_tone(curr));
    float3 max_c = min_c;
    for (int dy = -1; dy <= 1; ++dy) {
        for (int dx = -1; dx <= 1; ++dx) {
            float2 suv = clamp(uv + float2(float(dx), float(dy)) * inv_res, float2(0.0001, 0.0001), float2(0.9999, 0.9999));
            float3 ycc = rgb_to_ycocg(karis_tone(curr_hdr.SampleLevel(curr_sampler, suv, 0.0).rgb));
            m1 += ycc;
            m2 += ycc * ycc;
            min_c = min(min_c, ycc);
            max_c = max(max_c, ycc);
        }
    }

    float4 clip_curr = float4(uv.x * 2.0 - 1.0, 1.0 - uv.y * 2.0, d, 1.0);
    float4 clip_prev = mul(reproj, clip_curr);
    if (clip_prev.w <= 1e-5) {
        dst_history[gid] = float4(curr, 1.0);
        return;
    }
    float2 ndc_prev = clip_prev.xy / clip_prev.w;
    float2 prev_uv = float2(ndc_prev.x * 0.5 + 0.5, 0.5 - ndc_prev.y * 0.5);
    float oob_scale = 1.0;
    if (prev_uv.x <= 0.0 || prev_uv.x >= 1.0 || prev_uv.y <= 0.0 || prev_uv.y >= 1.0) {
        oob_scale = 0.0;
    } else {
        float edge_d = min(min(prev_uv.x, 1.0 - prev_uv.x), min(prev_uv.y, 1.0 - prev_uv.y));
        oob_scale = smoothstep(0.0, 2.0 * max(inv_res.x, inv_res.y), edge_d);
    }

    float3 mean = m1 / 9.0;
    float3 sigma = sqrt(max(m2 / 9.0 - mean * mean, float3(0.0, 0.0, 0.0)));
    float3 aabb_min = max(min_c, mean - 1.25 * sigma);
    float3 aabb_max = min(max_c, mean + 1.25 * sigma);

    float3 curr_ycc = rgb_to_ycocg(karis_tone(curr));
    float2 sample_prev_uv = clamp(prev_uv, float2(0.0001, 0.0001), float2(0.9999, 0.9999));
    float3 hist_rgb = sample_history_catmull_rom(sample_prev_uv, info.xy, inv_res);
    float3 hist_raw_ycc = rgb_to_ycocg(karis_tone(hist_rgb));
    float3 hist_ycc = ray_clip_aabb(hist_raw_ycc, mean, aabb_min, aabb_max);

    float luma_diff = max(0.0, abs(hist_raw_ycc.x - mean.x) - sigma.x) / max(max(hist_raw_ycc.x, mean.x), 0.1);
    float disocc_scale = 1.0 / (1.0 + luma_diff * luma_diff * 8.0);
    float motion_px = length((prev_uv - uv) * info.xy);
    float vel_scale = 1.0 / (1.0 + motion_px * 0.15);
    float alpha = clamp(info.z * vel_scale * disocc_scale * oob_scale, 0.0, 0.95);
    float3 resolved = karis_inv(ycocg_to_rgb(lerp(curr_ycc, hist_ycc, alpha)));
    dst_history[gid] = float4(max(resolved, float3(0.0, 0.0, 0.0)), 1.0);
}
