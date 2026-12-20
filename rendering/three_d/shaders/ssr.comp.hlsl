cbuffer SsrParams : register(b0, space2) {
    column_major float4x4 view;
    column_major float4x4 proj;
    column_major float4x4 inv_proj;
    float4 info;
    float4 zinfo;
};

Texture2D<float4> src_color : register(t0, space0);
Texture2D<float4> src_normal : register(t1, space0);
Texture2D<float> src_depth : register(t2, space0);
Texture2D<float> hiz0 : register(t3, space0);
Texture2D<float4> src_ao_bent : register(t4, space0);

SamplerState color_sampler : register(s0, space0);
SamplerState normal_sampler : register(s1, space0);
SamplerState depth_sampler : register(s2, space0);
SamplerState hiz_sampler : register(s3, space0);
SamplerState ao_bent_sampler : register(s4, space0);

RWTexture2D<float4> dst_ssr : register(u0, space1);

float3 reconstruct_view(float4x4 m, float2 uv, float depth) {
    float ndc_x = uv.x * 2.0 - 1.0;
    float ndc_y = 1.0 - uv.y * 2.0;
    float4 v = mul(m, float4(ndc_x, ndc_y, depth, 1.0));
    return v.xyz / max(v.w, 1e-6);
}

float3 project_uv_z(float4x4 p, float3 vp) {
    float4 c = mul(p, float4(vp, 1.0));
    if (c.w <= 1e-5) return float3(-1.0, -1.0, -1.0);
    float3 ndc = c.xyz / c.w;
    return float3(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5, ndc.z);
}

float view_depth_from_ndc(float4x4 m, float2 uv, float depth) {
    return -reconstruct_view(m, uv, depth).z;
}

[numthreads(8, 8, 1)]
void main(uint3 dispatch_id : SV_DispatchThreadID) {
    uint2 gid = dispatch_id.xy;
    uint w = uint(info.x), h = uint(info.y);
    if (gid.x >= w || gid.y >= h) return;

    if (zinfo.w < 0.5) {
        dst_ssr[gid] = float4(0.0, 0.0, 0.0, 0.0);
        return;
    }

    float2 inv_res = float2(1.0 / info.x, 1.0 / info.y);
    float2 uv = (float2(gid) + 0.5) * inv_res;
    float d = src_depth.SampleLevel(depth_sampler, uv, 0.0).r;
    float4 nr = src_normal.SampleLevel(normal_sampler, uv, 0.0);
    float roughness = abs(nr.w), nlen = length(nr.xyz);
    if (d <= 1e-6 || nlen < 1e-4 || roughness > info.z) {
        dst_ssr[gid] = float4(0.0, 0.0, 0.0, 0.0);
        return;
    }

    float3 P = reconstruct_view(inv_proj, uv, d);
    float3 N = normalize(mul(view, float4(nr.xyz / nlen, 0.0)).xyz);
    float3 V = normalize(-P);
    float3 R = reflect(-V, N);
    if (R.z > 0.333) {
        dst_ssr[gid] = float4(0.0, 0.0, 0.0, 0.0);
        return;
    }

    float max_dist = info.w, thickness = zinfo.z;
    float z_near = zinfo.x, z_far = zinfo.y;
    float ray_len = max_dist;
    if (R.z > 1e-5) {
        float dist_to_near = (-z_near - 1e-4 - P.z) / R.z;
        if (dist_to_near <= 1e-4) {
            dst_ssr[gid] = float4(0.0, 0.0, 0.0, 0.0);
            return;
        }
        ray_len = min(ray_len, dist_to_near);
    }
    float3 end_vs = P + R * ray_len;

    float4 c0 = mul(proj, float4(P, 1.0));
    float4 c1 = mul(proj, float4(end_vs, 1.0));
    if (c0.w <= 1e-5 || c1.w <= 1e-5) {
        dst_ssr[gid] = float4(0.0, 0.0, 0.0, 0.0);
        return;
    }
    float k0 = 1.0 / c0.w, k1 = 1.0 / c1.w;
    float3 ndc0 = c0.xyz * k0, ndc1 = c1.xyz * k1;
    float2 uv0 = float2(ndc0.x * 0.5 + 0.5, 0.5 - ndc0.y * 0.5);
    float2 uv1 = float2(ndc1.x * 0.5 + 0.5, 0.5 - ndc1.y * 0.5);
    float2 duv = uv1 - uv0;

    float s_max = 1.0;
    if (duv.x > 1e-6) s_max = min(s_max, (1.0 - uv0.x) / duv.x);
    else if (duv.x < -1e-6) s_max = min(s_max, (0.0 - uv0.x) / duv.x);
    if (duv.y > 1e-6) s_max = min(s_max, (1.0 - uv0.y) / duv.y);
    else if (duv.y < -1e-6) s_max = min(s_max, (0.0 - uv0.y) / duv.y);
    s_max = max(s_max, 0.0);
    if (s_max <= 1e-5) {
        dst_ssr[gid] = float4(0.0, 0.0, 0.0, 0.0);
        return;
    }

    float2 uv_end = uv0 + duv * s_max;
    float px_dist = length((uv_end - uv0) * info.xy);
    int step_count = min(48, max(16, int(ceil(px_dist))));
    float s_start = min(0.75 / max(px_dist, 1.0), 0.04 * s_max);
    float jitter = frac(52.9829189 * frac(dot(float2(gid), float2(0.06711056, 0.00583715))));
    float pz_k0 = P.z * k0, pz_k1 = end_vs.z * k1;

    bool hit = false;
    float2 hit_uv = float2(0.0, 0.0);
    float prev_s = s_start, hit_s = s_start;

    for (int i = 1; i <= 48; ++i) {
        if (i > step_count) break;
        float u = (float(i) - 1.0 + max(jitter, 0.05)) / float(step_count);
        float s = lerp(s_start, s_max, u);
        float2 cuv = uv0 + duv * s;
        if (cuv.x <= 0.0 || cuv.x >= 1.0 || cuv.y <= 0.0 || cuv.y >= 1.0) break;
        float k = lerp(k0, k1, s);
        float ray_dist = -lerp(pz_k0, pz_k1, s) / max(k, 1e-6);
        if (ray_dist <= z_near || ray_dist >= z_far) break;

        float fine_z = src_depth.SampleLevel(depth_sampler, cuv, 0.0).r;
        if (fine_z <= 1e-6) { prev_s = s; continue; }
        float surf_dist = view_depth_from_ndc(inv_proj, cuv, fine_z);
        float delta = ray_dist - surf_dist;
        if (delta > 0.002 && delta < thickness) {
            float3 hnw = src_normal.SampleLevel(normal_sampler, cuv, 0.0).xyz;
            float hnlen = length(hnw);
            if (hnlen > 1e-4) {
                float3 hit_n_vs = normalize(mul(view, float4(hnw / hnlen, 0.0)).xyz);
                if (dot(R, hit_n_vs) > 0.25) {
                    prev_s = s;
                    continue;
                }
            }
            hit = true;
            hit_uv = cuv;
            hit_s = s;
            break;
        }
        prev_s = s;
    }

    if (!hit) { dst_ssr[gid] = float4(0.0, 0.0, 0.0, 0.0); return; }

    float lo = prev_s, hi = hit_s;
    for (int r = 0; r < 4; ++r) {
        float mid = 0.5 * (lo + hi);
        float2 cuv = uv0 + duv * mid;
        if (cuv.x > 0.0 && cuv.x < 1.0 && cuv.y > 0.0 && cuv.y < 1.0) {
            float fz = src_depth.SampleLevel(depth_sampler, cuv, 0.0).r;
            if (fz > 1e-6) {
                float k = lerp(k0, k1, mid);
                float ray_dist = -lerp(pz_k0, pz_k1, mid) / max(k, 1e-6);
                float sd = view_depth_from_ndc(inv_proj, cuv, fz);
                float delta = ray_dist - sd;
                if (delta > 0.002 && delta < thickness) { hi = mid; hit_uv = cuv; hit_s = mid; }
                else lo = mid;
            } else {
                lo = mid;
            }
        }
    }

    float3 hnw_final = src_normal.SampleLevel(normal_sampler, hit_uv, 0.0).xyz;
    float hnlen_final = length(hnw_final);
    if (hnlen_final > 1e-4) {
        float3 hit_n_vs = normalize(mul(view, float4(hnw_final / hnlen_final, 0.0)).xyz);
        if (dot(R, hit_n_vs) > 0.25) {
            dst_ssr[gid] = float4(0.0, 0.0, 0.0, 0.0);
            return;
        }
    }

    float k_hit = lerp(k0, k1, hit_s);
    float hit_t = ((hit_s * k1) / max(k_hit, 1e-6)) * ray_len;
    float3 refl_color = src_color.SampleLevel(color_sampler, hit_uv, 0.0).rgb;
    float edge_x = min(hit_uv.x, 1.0 - hit_uv.x), edge_y = min(hit_uv.y, 1.0 - hit_uv.y);
    float edge_fade = clamp(min(edge_x, edge_y) * 8.0, 0.0, 1.0);
    float max_rough = max(info.z, 1e-4);
    float rough_fade = 1.0 - smoothstep(max_rough * 0.25, max_rough, roughness);
    float nv = clamp(dot(N, V), 0.0, 1.0);
    float fresnel = 0.04 + 0.96 * pow(1.0 - nv, 5.0);
    float dist_fade = 1.0 - smoothstep(max_dist * 0.75, max_dist, hit_t);
    float vz_fade = 1.0 - smoothstep(0.05, 0.333, R.z);

    float so_strength = clamp(zinfo.w - 1.0, 0.0, 1.0);
    float spec_occ = 1.0;
    if (so_strength > 1e-4) {
        float4 ao_bent = src_ao_bent.SampleLevel(ao_bent_sampler, uv, 0.0);
        float ao = clamp(ao_bent.x, 0.0, 1.0);
        float so_lagarde = clamp(pow(max(nv + ao, 1e-5), exp2(-16.0 * roughness - 1.0)) - 1.0 + ao, 0.0, 1.0);
        float cone_vis = 1.0;
        float b_len = length(ao_bent.yzw);
        if (b_len > 1e-4 && ao < 0.995) {
            float3 B_vs = normalize(mul(view, float4(ao_bent.yzw / b_len, 0.0)).xyz);
            float theta_v = acos(sqrt(clamp(1.0 - ao, 0.0, 1.0)));
            float theta_s = max(0.06, roughness * 1.15);
            float theta_rb = acos(clamp(dot(R, B_vs), -1.0, 1.0));
            float min_edge = max(0.0, theta_v - theta_s);
            float max_edge = max(min_edge + 1e-3, theta_v + theta_s);
            cone_vis = 1.0 - smoothstep(min_edge, max_edge, theta_rb);
        }
        spec_occ = lerp(1.0, so_lagarde * lerp(0.25, 1.0, cone_vis), so_strength);
    }

    float weight = clamp(edge_fade * rough_fade * fresnel * dist_fade * vz_fade * spec_occ, 0.0, 1.0);
    dst_ssr[gid] = float4(refl_color, weight);
}
