cbuffer SsssParams : register(b0, space2) {
    column_major float4x4 inv_proj;
    float4 info; // x=width, y=height, z=dir_x, w=dir_y
    float4 cfg;  // x=ssss_radius, y=ssss_strength, z=proj_scale, w=is_vertical_pass
};

Texture2D<float4> src_hdr : register(t0, space0);
Texture2D<float> src_depth : register(t1, space0);
Texture2D<float4> src_normal : register(t2, space0);
Texture2D<float4> raw_hdr : register(t3, space0);
SamplerState hdr_sampler : register(s0, space0);
SamplerState depth_sampler : register(s1, space0);
SamplerState normal_sampler : register(s2, space0);
SamplerState raw_sampler : register(s3, space0);
RWTexture2D<float4> dst_hdr : register(u0, space1);

float linear_view_depth(float4x4 m, float2 uv, float d) {
    float ndc_x = uv.x * 2.0 - 1.0;
    float ndc_y = 1.0 - uv.y * 2.0;
    float vz = dot(m[2], float4(ndc_x, ndc_y, d, 1.0));
    float vw = dot(m[3], float4(ndc_x, ndc_y, d, 1.0));
    return -(vz / max(vw, 1e-6));
}

[numthreads(8, 8, 1)]
void main(uint3 dispatch_id : SV_DispatchThreadID) {
    uint2 gid = dispatch_id.xy;
    uint w = uint(info.x), h = uint(info.y);
    if (gid.x >= w || gid.y >= h) return;

    float2 inv_res = float2(1.0 / info.x, 1.0 / info.y);
    float2 uv = (float2(gid) + 0.5) * inv_res;
    float4 center_col = src_hdr.SampleLevel(hdr_sampler, uv, 0.0);
    float center_d = src_depth.SampleLevel(depth_sampler, uv, 0.0).r;
    float4 center_nr = src_normal.SampleLevel(normal_sampler, uv, 0.0);

    if (center_d <= 1e-6 || center_nr.w >= -0.001 || cfg.y <= 0.001) {
        dst_hdr[gid] = center_col;
        return;
    }

    float center_lin = max(linear_view_depth(inv_proj, uv, center_d), 0.12);
    float cn_len = length(center_nr.xyz);
    float3 center_n = (cn_len > 1e-4) ? (center_nr.xyz / cn_len) : float3(0.0, 0.0, 1.0);

    float px_radius = clamp(cfg.x * cfg.z * info.y * 0.5 / center_lin, 0.45, 7.5);
    float2 step_uv = info.zw * inv_res * (px_radius * 0.25);
    float depth_sigma = 1.0 / max(cfg.x * 1.35, 0.006);

    static const float offsets[9] = { -4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0 };
    static const float3 kernel[9] = {
        float3(0.042, 0.010, 0.003),
        float3(0.078, 0.036, 0.016),
        float3(0.122, 0.098, 0.068),
        float3(0.168, 0.204, 0.208),
        float3(0.180, 0.304, 0.410),
        float3(0.168, 0.204, 0.208),
        float3(0.122, 0.098, 0.068),
        float3(0.078, 0.036, 0.016),
        float3(0.042, 0.010, 0.003)
    };

    float3 sum_rgb = float3(0.0, 0.0, 0.0);
    float3 sum_w = float3(0.0, 0.0, 0.0);
    for (int k = 0; k < 9; ++k) {
        float2 suv = clamp(uv + step_uv * offsets[k], float2(0.0005, 0.0005), float2(0.9995, 0.9995));
        float sd = src_depth.SampleLevel(depth_sampler, suv, 0.0).r;
        float4 snr = src_normal.SampleLevel(normal_sampler, suv, 0.0);
        if (sd <= 1e-6 || snr.w >= -0.001) continue;

        float slin = max(linear_view_depth(inv_proj, suv, sd), 0.12);
        float dz = (slin - center_lin) * depth_sigma;
        float w_depth = exp(-dz * dz);
        float sn_len = length(snr.xyz);
        float w_norm = (sn_len > 1e-4) ? pow(max(dot(center_n, snr.xyz / sn_len), 0.0), 2.5) : 1.0;
        float bilat = (k == 4) ? 1.0 : (w_depth * (0.25 + 0.75 * w_norm));

        float3 sc = src_hdr.SampleLevel(hdr_sampler, suv, 0.0).rgb;
        float3 diff_part = sc / (float3(1.0, 1.0, 1.0) + max(sc - float3(0.55, 0.55, 0.55), float3(0.0, 0.0, 0.0)) * 1.8);
        float3 kw = kernel[k] * bilat;
        sum_rgb += diff_part * kw;
        sum_w += kw;
    }

    float3 blurred = sum_rgb / max(sum_w, float3(1e-4, 1e-4, 1e-4));
    float strength = clamp(cfg.y, 0.0, 1.0);
    float3 out_rgb = lerp(center_col.rgb, blurred, strength);
    if (cfg.w > 0.5) {
        float3 orig = raw_hdr.SampleLevel(raw_sampler, uv, 0.0).rgb;
        float3 orig_diff = orig / (float3(1.0, 1.0, 1.0) + max(orig - float3(0.55, 0.55, 0.55), float3(0.0, 0.0, 0.0)) * 1.8);
        float3 crisp_spec = max(orig - orig_diff, float3(0.0, 0.0, 0.0));
        out_rgb = lerp(orig_diff, blurred, strength) + crisp_spec;
    }
    dst_hdr[gid] = float4(max(out_rgb, float3(0.0, 0.0, 0.0)), center_col.a);
}
