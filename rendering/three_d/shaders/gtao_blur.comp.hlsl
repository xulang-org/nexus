cbuffer BlurParams : register(b0, space2) {
    column_major float4x4 inv_proj;
    float4 info;
};

Texture2D<float4> src_ao : register(t0, space0);
Texture2D<float> src_depth : register(t1, space0);
Texture2D<float4> src_normal : register(t2, space0);
SamplerState ao_sampler : register(s0, space0);
SamplerState depth_sampler : register(s1, space0);
SamplerState normal_sampler : register(s2, space0);
RWTexture2D<float4> dst_ao : register(u0, space1);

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
    float center_d = src_depth.SampleLevel(depth_sampler, uv, 0.0).r;
    float4 center_val = src_ao.SampleLevel(ao_sampler, uv, 0.0);
    if (center_d <= 1e-6) {
        dst_ao[gid] = float4(1.0, 0.0, 0.0, 0.0);
        return;
    }

    float center_lin = linear_view_depth(inv_proj, uv, center_d);
    float norm_scale = 1.0 / max(abs(center_lin) * 0.05, 0.04);
    float2 raw_dir = info.zw;
    float dir_mag = abs(raw_dir.x) + abs(raw_dir.y);
    bool depth_only = dir_mag > 1.5;

    float cn_len = 0.0;
    float3 center_n = float3(0.0, 1.0, 0.0);
    if (!depth_only) {
        float3 cn_raw = src_normal.SampleLevel(normal_sampler, uv, 0.0).xyz;
        cn_len = length(cn_raw);
        if (cn_len > 1e-4) center_n = cn_raw / cn_len;
    }

    float2 dir = (dir_mag < 0.5) ? float2(1.0, 0.0) : normalize(raw_dir);
    float2 step_uv = dir * inv_res;

    float sum_ao = 0.0, sum_w = 0.0;
    float3 sum_bent = float3(0.0, 0.0, 0.0);
    for (int i = -2; i <= 2; ++i) {
        float2 suv = clamp(uv + step_uv * float(i), float2(0.0001, 0.0001), float2(0.9999, 0.9999));
        float sd = src_depth.SampleLevel(depth_sampler, suv, 0.0).r;
        if (sd <= 1e-6) continue;
        float4 sval = src_ao.SampleLevel(ao_sampler, suv, 0.0);
        float lin_sd = linear_view_depth(inv_proj, suv, sd);
        float depth_diff = abs(lin_sd - center_lin) * norm_scale;
        float normal_w = 1.0;
        if (!depth_only && cn_len > 1e-4) {
            float3 sn_raw = src_normal.SampleLevel(normal_sampler, suv, 0.0).xyz;
            float sn_len = length(sn_raw);
            normal_w = (sn_len > 1e-4) ? pow(max(dot(center_n, sn_raw / sn_len), 0.0), 8.0) : 0.0;
        }
        float spatial = exp(-float(i * i) * 0.2);
        float weight = spatial * exp(-depth_diff * depth_diff) * normal_w;
        sum_ao += sval.x * weight;
        sum_bent += sval.yzw * weight;
        sum_w += weight;
    }
    float out_ao = (sum_w > 1e-5) ? (sum_ao / sum_w) : center_val.x;
    float3 raw_bent = (sum_w > 1e-5) ? (sum_bent / sum_w) : center_val.yzw;
    float bent_len = length(raw_bent);
    float3 out_bent = (bent_len > 1e-4) ? (raw_bent / bent_len) : center_n;
    dst_ao[gid] = float4(clamp(out_ao, 0.0, 1.0), out_bent.x, out_bent.y, out_bent.z);
}
