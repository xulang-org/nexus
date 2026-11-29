cbuffer GtaoParams : register(b0, space2) {
    column_major float4x4 inv_proj;
    column_major float4x4 view;
    float4 info;
};

Texture2D<float> src_depth : register(t0, space0);
Texture2D<float4> src_normal : register(t1, space0);
SamplerState depth_sampler : register(s0, space0);
SamplerState normal_sampler : register(s1, space0);
RWTexture2D<float4> dst_ao : register(u0, space1);

float3 reconstruct_view(float4x4 m, float2 uv, float depth) {
    float ndc_x = uv.x * 2.0 - 1.0;
    float ndc_y = 1.0 - uv.y * 2.0;
    float4 v = mul(m, float4(ndc_x, ndc_y, depth, 1.0));
    return v.xyz / max(v.w, 1e-6);
}

float integrate_arc(float h1, float h2, float n) {
    return 0.25 * (
        -cos(2.0 * h1 - n) + cos(n) + 2.0 * h1 * sin(n) +
        -cos(2.0 * h2 - n) + cos(n) + 2.0 * h2 * sin(n)
    );
}

[numthreads(8, 8, 1)]
void main(uint3 dispatch_id : SV_DispatchThreadID) {
    uint2 gid = dispatch_id.xy;
    uint w = uint(info.x), h = uint(info.y);
    if (gid.x >= w || gid.y >= h) return;

    float2 inv_res = float2(1.0 / info.x, 1.0 / info.y);
    float2 uv = (float2(gid) + 0.5) * inv_res;
    float d = src_depth.SampleLevel(depth_sampler, uv, 0.0).r;
    if (d <= 1e-6) {
        dst_ao[gid] = float4(1.0, 0.0, 0.0, 1.0);
        return;
    }

    float ndc_x = uv.x * 2.0 - 1.0;
    float ndc_y = 1.0 - uv.y * 2.0;
    float4 P_raw = mul(inv_proj, float4(ndc_x, ndc_y, d, 1.0));
    float inv_w = max(P_raw.w, 1e-6);
    float3 P = P_raw.xyz / inv_w;
    float3 nw = src_normal.SampleLevel(normal_sampler, uv, 0.0).xyz;
    float nlen = length(nw);
    if (nlen < 1e-4) {
        dst_ao[gid] = float4(1.0, 0.0, 0.0, 1.0);
        return;
    }
    float3 N = normalize(mul(view, float4(nw / nlen, 0.0)).xyz);
    float is_ortho = step(abs(mul(inv_proj, float4(0.0, 0.0, 1.0, 0.0)).w), 1e-6);
    float3 V = (is_ortho > 0.5) ? float3(0.0, 0.0, 1.0) : normalize(-P);

    float radius = info.z;
    float bias = info.w;
    float fx = 0.5 / max(abs(inv_proj[0][0]), 1e-5);
    float fy = 0.5 / max(abs(inv_proj[1][1]), 1e-5);
    float2 screen_r = float2(radius * inv_w, radius * inv_w) * float2(fx, fy);
    float max_sr = max(screen_r.x, screen_r.y);
    if (max_sr > 0.18) {
        screen_r *= (0.18 / max_sr);
    }
    screen_r = max(screen_r, inv_res * 2.0);

    const float PI = 3.14159265359;
    const float HALF_PI = 1.57079632679;
    const int SLICES = 4;
    const int STEPS = 3;
    uint px = gid.x & 3u;
    uint py = gid.y & 3u;
    float rot = (float(((px + py) & 3u) * 4u + px) / 16.0) * (PI / float(SLICES));
    float rad_jitter = (float((py + 4u - px) & 3u) + 0.5) * 0.25;

    float vis_sum = 0.0;
    for (int s_idx = 0; s_idx < SLICES; ++s_idx) {
        float ang = rot + float(s_idx) * (PI / float(SLICES));
        float2 dir_uv = float2(cos(ang), sin(ang));
        float3 dir_view = float3(dir_uv.x, -dir_uv.y, 0.0);
        float3 pn_raw = cross(dir_view, V);
        float pn_len = length(pn_raw);
        if (pn_len < 1e-5) {
            vis_sum += 1.0;
            continue;
        }
        float3 plane_normal = pn_raw / pn_len;
        float3 tangent = normalize(cross(V, plane_normal));

        float3 n_proj = N - plane_normal * dot(N, plane_normal);
        float n_proj_len = length(n_proj);
        if (n_proj_len < 1e-5) continue;

        float3 n_slice = n_proj / n_proj_len;
        float n_angle = clamp(atan2(dot(n_slice, tangent), dot(n_slice, V)), -HALF_PI + 1e-4, HALF_PI - 1e-4);

        float h1_unocc = n_angle + HALF_PI;
        float h2_unocc = n_angle - HALF_PI;
        float base_cos1 = cos(h1_unocc);
        float base_cos2 = cos(h2_unocc);
        float max_cos1 = base_cos1;
        float max_cos2 = base_cos2;

        for (int s_i = 1; s_i <= STEPS; ++s_i) {
            float t = (float(s_i - 1) + rad_jitter) / float(STEPS);
            float2 step_uv = dir_uv * max(screen_r * (t * t), inv_res * (0.65 * float(s_i)));

            float2 suv1 = (floor((uv + step_uv) * info.xy) + 0.5) * inv_res;
            if (suv1.x > 0.0 && suv1.x < 1.0 && suv1.y > 0.0 && suv1.y < 1.0) {
                float sd1 = src_depth.SampleLevel(depth_sampler, suv1, 0.0).r;
                if (sd1 > 1e-6) {
                    float3 diff1 = reconstruct_view(inv_proj, suv1, sd1) - P;
                    float dlen1 = length(diff1);
                    if (dlen1 > 1e-4) {
                        if (dlen1 < radius) {
                            float falloff1 = clamp(1.0 - (dlen1 / radius) * (dlen1 / radius), 0.0, 1.0);
                            float hcos1 = lerp(base_cos1, dot(diff1 / dlen1, V) - bias, falloff1);
                            max_cos1 = max(max_cos1, hcos1);
                        } else if (dlen1 > radius * 1.5) {
                            float thin1 = clamp((dlen1 - radius * 1.5) / radius, 0.0, 1.0);
                            max_cos1 = lerp(max_cos1, base_cos1, 0.35 * thin1);
                        }
                    }
                }
            }

            float2 suv2 = (floor((uv - step_uv) * info.xy) + 0.5) * inv_res;
            if (suv2.x > 0.0 && suv2.x < 1.0 && suv2.y > 0.0 && suv2.y < 1.0) {
                float sd2 = src_depth.SampleLevel(depth_sampler, suv2, 0.0).r;
                if (sd2 > 1e-6) {
                    float3 diff2 = reconstruct_view(inv_proj, suv2, sd2) - P;
                    float dlen2 = length(diff2);
                    if (dlen2 > 1e-4) {
                        if (dlen2 < radius) {
                            float falloff2 = clamp(1.0 - (dlen2 / radius) * (dlen2 / radius), 0.0, 1.0);
                            float hcos2 = lerp(base_cos2, dot(diff2 / dlen2, V) - bias, falloff2);
                            max_cos2 = max(max_cos2, hcos2);
                        } else if (dlen2 > radius * 1.5) {
                            float thin2 = clamp((dlen2 - radius * 1.5) / radius, 0.0, 1.0);
                            max_cos2 = lerp(max_cos2, base_cos2, 0.35 * thin2);
                        }
                    }
                }
            }
        }

        float h1 = acos(clamp(max_cos1, -1.0, 1.0));
        float h2 = -acos(clamp(max_cos2, -1.0, 1.0));
        h1 = n_angle + min(h1 - n_angle, HALF_PI);
        h2 = n_angle + max(h2 - n_angle, -HALF_PI);
        vis_sum += integrate_arc(h1, h2, n_angle) * n_proj_len;
    }

    float ao = clamp(vis_sum / float(SLICES), 0.0, 1.0);
    dst_ao[gid] = float4(ao, 0.0, 0.0, 1.0);
}
