struct ProbeShGpu { float4 dc; float4 px; float4 py; float4 pz; };

cbuffer DdgiUpdateUniform : register(b0, space2) {
    float4 dims_rays; float4 depth_params; float4 rot_row0; float4 rot_row1; float4 rot_row2;
    float4 pad0; float4 pad1; float4 pad2;
};

StructuredBuffer<float4> ray_results : register(t0, space0);
StructuredBuffer<ProbeShGpu> prev_probes : register(t1, space0);
StructuredBuffer<float2> prev_vis : register(t2, space0);
RWStructuredBuffer<ProbeShGpu> out_probes : register(u0, space1);
RWStructuredBuffer<float2> out_vis : register(u1, space1);

groupshared float4 s_rr[64];
groupshared float3 s_rd[64];

float3 fibonacci_dir(uint ray_idx, uint ray_count, float3 r0, float3 r1, float3 r2) {
    float n = max(float(ray_count), 1.0), fi = float(ray_idx) + 0.5, phi = 2.399963229728653 * float(ray_idx);
    float cos_theta = 1.0 - 2.0 * fi / n, sin_theta = sqrt(max(0.0, 1.0 - cos_theta * cos_theta));
    float3 d = float3(cos(phi) * sin_theta, cos_theta, sin(phi) * sin_theta);
    return normalize(float3(dot(r0, d), dot(r1, d), dot(r2, d)));
}

float3 oct_decode(float2 uv01) {
    float2 f = uv01 * 2.0 - 1.0;
    float3 n = float3(f.x, f.y, 1.0 - abs(f.x) - abs(f.y));
    float t = clamp(-n.z, 0.0, 1.0);
    n.x += (n.x >= 0.0) ? -t : t;
    n.y += (n.y >= 0.0) ? -t : t;
    return normalize(n);
}

[numthreads(64, 1, 1)]
void main(uint3 group_id : SV_GroupID, uint3 local_id : SV_GroupThreadID) {
    uint probe_idx = group_id.x;
    uint lid = local_id.x;
    uint probe_count = uint(dims_rays.x);
    if (probe_idx >= probe_count) return;

    uint rays_per_probe = uint(dims_rays.y);
    uint ray_base = probe_idx * rays_per_probe;
    uint vis_res = max(uint(depth_params.z), 1u);
    uint vis_texels = vis_res * vis_res;
    uint vis_base = probe_idx * vis_texels;
    float max_pdist = max(dims_rays.w, 0.5);
    float sharp = max(depth_params.x, 1.0);
    bool is_first = (depth_params.w > 0.5);
    float h = is_first ? 0.0 : clamp(dims_rays.z, 0.0, 0.98);
    ProbeShGpu prev = prev_probes[probe_idx];

    float3 sum_dc = float3(0.0, 0.0, 0.0), sum_px = float3(0.0, 0.0, 0.0), sum_py = float3(0.0, 0.0, 0.0), sum_pz = float3(0.0, 0.0, 0.0);
    uint valid_rays = 0u, backface_rays = 0u;

    float3 tex_dir = float3(0.0, 1.0, 0.0);
    if (lid < vis_texels) {
        uint ty = lid / vis_res;
        uint tx = lid - ty * vis_res;
        float2 oct_uv = float2((float(tx) + 0.5) / float(vis_res), (float(ty) + 0.5) / float(vis_res));
        tex_dir = oct_decode(oct_uv);
    }
    float sum_d = 0.0, sum_d2 = 0.0, sum_w = 0.0;

    for (uint base = 0u; base < rays_per_probe; base += 64u) {
        uint r = base + lid;
        if (r < rays_per_probe) {
            s_rr[lid] = ray_results[ray_base + r];
            s_rd[lid] = fibonacci_dir(r, rays_per_probe, rot_row0.xyz, rot_row1.xyz, rot_row2.xyz);
        } else {
            s_rr[lid] = float4(0.0, 0.0, 0.0, 0.0);
            s_rd[lid] = float3(0.0, 0.0, 0.0);
        }
        GroupMemoryBarrierWithGroupSync();

        uint tile_n = min(64u, rays_per_probe - base);
        if (lid == 0u) {
            for (uint k = 0u; k < tile_n; ++k) {
                float4 rr = s_rr[k];
                if (rr.w < 0.0) { backface_rays += 1u; continue; }
                float3 d = s_rd[k];
                float3 rad = max(rr.xyz, float3(0.0, 0.0, 0.0));
                sum_dc += rad; sum_px += rad * d.x; sum_py += rad * d.y; sum_pz += rad * d.z;
                valid_rays += 1u;
            }
        }
        if (lid < vis_texels) {
            for (uint k = 0u; k < tile_n; ++k) {
                float c = max(dot(tex_dir, s_rd[k]), 0.0);
                if (c <= 1e-4) continue;
                float rw = s_rr[k].w;
                float w = pow(c, sharp), dist = (rw < 0.0) ? 0.0 : min(rw, max_pdist);
                sum_d += w * dist; sum_d2 += w * dist * dist; sum_w += w;
            }
        }
        GroupMemoryBarrierWithGroupSync();
    }

    if (lid == 0u) {
        float bf_ratio = float(backface_rays) / max(float(rays_per_probe), 1.0);
        float validity = (bf_ratio > depth_params.y || valid_rays == 0u) ? 0.0 : 1.0;
        s_rr[0].x = validity;
        float3 new_dc = float3(0.0, 0.0, 0.0), new_px = float3(0.0, 0.0, 0.0), new_py = float3(0.0, 0.0, 0.0), new_pz = float3(0.0, 0.0, 0.0);
        if (valid_rays > 0u && validity > 0.5) {
            float inv_n = 1.0 / float(valid_rays);
            new_dc = sum_dc * inv_n;
            new_px = sum_px * (2.0 * inv_n);
            new_py = sum_py * (2.0 * inv_n);
            new_pz = sum_pz * (2.0 * inv_n);
        }
        float h_sh = (is_first || prev.dc.w < 0.5 || validity < 0.5) ? 0.0 : h;
        float h_eff = h_sh;
        if (h_sh > 0.0) {
            float3 dc_diff = abs(new_dc - prev.dc.xyz);
            float max_diff = max(dc_diff.x, max(dc_diff.y, dc_diff.z));
            float max_prev = max(prev.dc.x, max(prev.dc.y, prev.dc.z));
            float delta = max_diff / max(max_prev, 0.1);
            if (delta > 0.25) {
                h_eff = h_sh * max(0.25, 1.0 - min((delta - 0.25) * 0.6, 0.75));
            }
        }
        float3 gamma_res = lerp(sqrt(max(new_dc, float3(0.0, 0.0, 0.0))), sqrt(max(prev.dc.xyz, float3(0.0, 0.0, 0.0))), h_eff);
        float3 lin_dc = lerp(new_dc, max(prev.dc.xyz, float3(0.0, 0.0, 0.0)), h_eff);
        float3 next_dc = gamma_res * gamma_res;
        float3 sh_scale = next_dc / max(lin_dc, float3(1e-6, 1e-6, 1e-6));
        ProbeShGpu next_sh;
        next_sh.dc = float4(next_dc, validity);
        next_sh.px = float4(lerp(new_px, prev.px.xyz, h_eff) * sh_scale, 0.0);
        next_sh.py = float4(lerp(new_py, prev.py.xyz, h_eff) * sh_scale, 0.0);
        next_sh.pz = float4(lerp(new_pz, prev.pz.xyz, h_eff) * sh_scale, 0.0);
        out_probes[probe_idx] = next_sh;
    }
    GroupMemoryBarrierWithGroupSync();
    float validity = s_rr[0].x;

    if (lid < vis_texels) {
        float2 cur_m = (sum_w > 1e-6) ? float2(sum_d / sum_w, sum_d2 / sum_w) : float2(max_pdist, max_pdist * max_pdist);
        float2 pm = prev_vis[vis_base + lid];
        float h_vis = h;
        if (!is_first && prev.dc.w > 0.5 && validity > 0.5) {
            float vis_delta = abs(cur_m.x - pm.x) / max(pm.x, 0.25);
            if (vis_delta > 0.25) {
                h_vis = max(min(h, 0.25), h * (1.0 - clamp((vis_delta - 0.25) * 1.1, 0.0, 0.72)));
            }
        }
        out_vis[vis_base + lid] = lerp(cur_m, pm, h_vis);
    }
}
