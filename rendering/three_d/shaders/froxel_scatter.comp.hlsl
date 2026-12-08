struct LightGpu { float4 position_kind; float4 direction_range; float4 radiance_inner; float4 cone; };

cbuffer FroxelScatterParams : register(b0, space2) {
    column_major float4x4 inv_vp;
    float4 eye_time;
    float4 cam_fwd_count;
    float4 grid_near;
    float4 fog_far_dens;
    float4 fog_phase_ext;
    float4 fog_albedo_scat;
    float4 fog_ambient_lboost;
    float4 sun_dir_en;
    float4 sun_rad_boost;
    float4 wind_vel_pad;
    float4 temporal_info;
    column_major float4x4 sun_shadow_vp;
    float4 sun_shadow_info;
    column_major float4x4 csm_vp1;
    column_major float4x4 csm_vp2;
    column_major float4x4 csm_vp3;
    column_major float4x4 prev_vp;
    float4 csm_camera_plane;
    float4 csm_splits;
    float4 csm_bias_scales;
    float4 prev_eye_far;
    float4 prev_fwd_near;
};

Texture2D<float> shadow_tex : register(t0, space0);
Texture2DArray<float4> csm_array_tex : register(t1, space0);
SamplerState shadow_samp : register(s0, space0);
SamplerState csm_samp : register(s1, space0);
StructuredBuffer<LightGpu> lights : register(t2, space0);
StructuredBuffer<float4> prev_scatter : register(t3, space0);
RWStructuredBuffer<float4> froxel_scatter : register(u0, space1);

float hg_phase(float cos_theta, float g) {
    float g2 = g * g;
    float denom = max(1.0 + g2 - 2.0 * g * cos_theta, 1e-4);
    return (1.0 - g2) / (4.0 * 3.14159265359 * pow(denom, 1.5));
}

float hash31(float3 pt) {
    pt = frac(pt * 0.1031);
    pt += dot(pt, pt.yzx + 33.33);
    return frac((pt.x + pt.y) * pt.z);
}

float noise3d(float3 x) {
    float3 i = floor(x), f = frac(x);
    f = f * f * (3.0 - 2.0 * f);
    return lerp(
        lerp(lerp(hash31(i + float3(0,0,0)), hash31(i + float3(1,0,0)), f.x),
             lerp(hash31(i + float3(0,1,0)), hash31(i + float3(1,1,0)), f.x), f.y),
        lerp(lerp(hash31(i + float3(0,0,1)), hash31(i + float3(1,0,1)), f.x),
             lerp(hash31(i + float3(0,1,1)), hash31(i + float3(1,1,1)), f.x), f.y),
        f.z
    );
}

float froxel_ign(uint fx, uint fy, uint fz, float phase) {
    float px = float(fx) + 17.0 * phase;
    float py = float(fy) + 29.0 * phase;
    float pz = float(fz) + 11.0 * phase;
    return frac(52.9829189 * frac(0.06711056 * px + 0.00583715 * py + 0.38196601 * pz));
}

float sample_csm_layer_pcf(float4 sc, uint layer, float bias, float texel) {
    if (sc.w <= 1e-6) return 1.0;
    float3 ndc = sc.xyz / sc.w;
    if (ndc.x < -1.0 || ndc.x > 1.0 || ndc.y < -1.0 || ndc.y > 1.0 || ndc.z < 0.0 || ndc.z > 1.0) {
        return 1.0;
    }
    float2 suv = float2(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5);
    float vis_sum = 0.0;
    for (int sy = 0; sy < 2; ++sy) {
        for (int sx = 0; sx < 2; ++sx) {
            float2 off = (float2(float(sx), float(sy)) - float2(0.5, 0.5)) * texel;
            float2 at = clamp(suv + off, float2(0.0, 0.0), float2(1.0, 1.0));
            float depth_sample = csm_array_tex.SampleLevel(csm_samp, float3(at, float(layer)), 0.0).r;
            vis_sum += (depth_sample - bias > ndc.z) ? 0.0 : 1.0;
        }
    }
    return vis_sum * 0.25;
}

float eval_layered_csm_sun_vis(float3 world_pos) {
    float dist = dot(csm_camera_plane, float4(world_pos, 1.0));
    if (dist < sun_shadow_info.w || dist > csm_splits.w) {
        return 1.0;
    }
    float casc_n = max(temporal_info.z, 1.0);
    uint layer = 0u;
    if (dist > csm_splits.x && casc_n > 1.5) layer = 1u;
    if (dist > csm_splits.y && casc_n > 2.5) layer = 2u;
    if (dist > csm_splits.z && casc_n > 3.5) layer = 3u;

    float4 sc = mul(sun_shadow_vp, float4(world_pos, 1.0));
    float bscale = csm_bias_scales.x;
    float split_end = csm_splits.x;
    float4 next_sc = mul(csm_vp1, float4(world_pos, 1.0));
    float next_bscale = csm_bias_scales.y;

    if (layer == 1u) {
        sc = mul(csm_vp1, float4(world_pos, 1.0));
        bscale = csm_bias_scales.y;
        split_end = csm_splits.y;
        next_sc = mul(csm_vp2, float4(world_pos, 1.0));
        next_bscale = csm_bias_scales.z;
    } else if (layer == 2u) {
        sc = mul(csm_vp2, float4(world_pos, 1.0));
        bscale = csm_bias_scales.z;
        split_end = csm_splits.z;
        next_sc = mul(csm_vp3, float4(world_pos, 1.0));
        next_bscale = csm_bias_scales.w;
    } else if (layer == 3u) {
        sc = mul(csm_vp3, float4(world_pos, 1.0));
        bscale = csm_bias_scales.w;
        split_end = csm_splits.w;
    }

    float texel = max(temporal_info.w, 1.0 / 4096.0);
    float base_bias = sun_shadow_info.y * max(bscale, 1e-4) + sun_shadow_info.z * 0.35;
    float vis = sample_csm_layer_pcf(sc, layer, base_bias, texel);

    if (float(layer + 1u) < casc_n && split_end > 1e-4) {
        float blend_start = split_end * 0.88;
        if (dist > blend_start && split_end > blend_start) {
            float next_bias = sun_shadow_info.y * max(next_bscale, 1e-4) + sun_shadow_info.z * 0.35;
            float next_vis = sample_csm_layer_pcf(next_sc, layer + 1u, next_bias, texel);
            float t = clamp((dist - blend_start) / (split_end - blend_start), 0.0, 1.0);
            vis = lerp(vis, next_vis, t * t * (3.0 - 2.0 * t));
        }
    }
    return vis;
}

float4 sample_prev_froxel_trilinear(float2 uv, float z_norm, uint fx_n, uint fy_n, uint fz_n) {
    float fx = clamp(uv.x * float(fx_n) - 0.5, 0.0, float(fx_n - 1u));
    float fy = clamp(uv.y * float(fy_n) - 0.5, 0.0, float(fy_n - 1u));
    float fz = clamp(z_norm * float(fz_n) - 0.5, 0.0, float(fz_n - 1u));

    uint x0 = uint(floor(fx)), y0 = uint(floor(fy)), z0 = uint(floor(fz));
    uint x1 = min(x0 + 1u, fx_n - 1u), y1 = min(y0 + 1u, fy_n - 1u), z1 = min(z0 + 1u, fz_n - 1u);
    float tx = fx - float(x0), ty = fy - float(y0), tz = fz - float(z0);

    uint slice_xy = fx_n * fy_n;
    float4 c00 = lerp(prev_scatter[z0 * slice_xy + y0 * fx_n + x0], prev_scatter[z0 * slice_xy + y0 * fx_n + x1], tx);
    float4 c10 = lerp(prev_scatter[z0 * slice_xy + y1 * fx_n + x0], prev_scatter[z0 * slice_xy + y1 * fx_n + x1], tx);
    float4 c01 = lerp(prev_scatter[z1 * slice_xy + y0 * fx_n + x0], prev_scatter[z1 * slice_xy + y0 * fx_n + x1], tx);
    float4 c11 = lerp(prev_scatter[z1 * slice_xy + y1 * fx_n + x0], prev_scatter[z1 * slice_xy + y1 * fx_n + x1], tx);
    return lerp(lerp(c00, c10, ty), lerp(c01, c11, ty), tz);
}

[numthreads(64, 1, 1)]
void main(uint3 dispatch_id : SV_DispatchThreadID) {
    uint gid = dispatch_id.x;
    uint fx_n = uint(grid_near.x), fy_n = uint(grid_near.y), fz_n = uint(grid_near.z);
    uint total = fx_n * fy_n * fz_n;
    if (gid >= total) return;

    if (sun_dir_en.w < 0.5) {
        froxel_scatter[gid] = float4(0.0, 0.0, 0.0, 0.0);
        return;
    }

    uint slice_xy = fx_n * fy_n;
    uint fz = gid / slice_xy, rem = gid - fz * slice_xy, fy = rem / fx_n, fx = rem - fy * fx_n;

    float2 uv = float2((float(fx) + 0.5) / float(fx_n), (float(fy) + 0.5) / float(fy_n));
    float ndc_x = uv.x * 2.0 - 1.0, ndc_y = 1.0 - uv.y * 2.0;
    float4 far4 = mul(inv_vp, float4(ndc_x, ndc_y, 0.001, 1.0));
    float3 far_p = far4.xyz / max(far4.w, 1e-6);
    float3 eye = eye_time.xyz, ray_dir = normalize(far_p - eye), cam_fwd = normalize(cam_fwd_count.xyz);
    float cos_ang = max(dot(ray_dir, cam_fwd), 0.1);

    float fog_near = grid_near.w, fog_far = fog_far_dens.x, ratio = fog_far / max(fog_near, 1e-4);
    float z0 = fog_near * pow(ratio, float(fz) / float(fz_n)), z1 = fog_near * pow(ratio, float(fz + 1u) / float(fz_n));
    float z_mid = 0.5 * (z0 + z1);
    float3 p_center = eye + ray_dir * (z_mid / cos_ang);

    float temporal_blend = clamp(wind_vel_pad.w, 0.0, 0.95);
    float z_sample = z_mid;
    if (temporal_blend > 0.001) {
        float jitter = clamp(froxel_ign(fx, fy, fz, temporal_info.y), 0.08, 0.92);
        z_sample = lerp(z0, z1, jitter);
    }
    float3 world_pos = eye + ray_dir * (z_sample / cos_ang);

    float h_above = max(world_pos.y - fog_far_dens.w, 0.0);
    float dens = fog_far_dens.y * exp(-h_above * fog_far_dens.z);
    if (fog_phase_ext.z > 0.0) {
        float3 sample_p = (world_pos + wind_vel_pad.xyz * eye_time.w) * fog_phase_ext.w;
        dens *= max(0.0, lerp(1.0, 0.35 + 1.3 * noise3d(sample_p), fog_phase_ext.z));
    }

    float g = fog_phase_ext.x;
    float3 albedo = fog_albedo_scat.rgb, sun_dir = normalize(sun_dir_en.xyz);
    float sun_phase = hg_phase(dot(ray_dir, sun_dir), g);
    float sun_vis = 1.0;
    if (sun_shadow_info.x > 1.5) {
        sun_vis = eval_layered_csm_sun_vis(world_pos);
    } else if (sun_shadow_info.x > 0.5) {
        float4 sc = mul(sun_shadow_vp, float4(world_pos, 1.0));
        if (sc.w > 1e-6) {
            float3 ndc = sc.xyz / sc.w;
            float2 suv = float2(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5);
            if (suv.x >= 0.0 && suv.x <= 1.0 && suv.y >= 0.0 && suv.y <= 1.0 && ndc.z >= 0.0 && ndc.z <= 1.0) {
                float bias = sun_shadow_info.y;
                uint sw = 1u, sh = 1u;
                shadow_tex.GetDimensions(sw, sh);
                float2 texel = 1.0 / max(float2(float(sw), float(sh)), float2(1.0, 1.0));
                float vis_sum = 0.0;
                for (int sy = 0; sy < 2; ++sy) {
                    for (int sx = 0; sx < 2; ++sx) {
                        float2 off = (float2(float(sx), float(sy)) - float2(0.5, 0.5)) * texel;
                        float2 at = clamp(suv + off, float2(0.0, 0.0), float2(1.0, 1.0));
                        float depth_sample = shadow_tex.SampleLevel(shadow_samp, at, 0.0).r;
                        vis_sum += (depth_sample - bias > ndc.z) ? 0.0 : 1.0;
                    }
                }
                sun_vis = vis_sum * 0.25;
            }
        }
    }
    float3 in_scatter = fog_ambient_lboost.rgb * albedo + sun_rad_boost.rgb * albedo * sun_phase * sun_rad_boost.w * sun_vis;

    uint lcount = min(uint(cam_fwd_count.w), 1024u);
    float lboost = fog_ambient_lboost.w;
    if (lboost > 0.0) {
        for (uint li = 0u; li < lcount; ++li) {
            LightGpu src = lights[li];
            if (src.position_kind.w < 0.5) continue;
            float3 delta = src.position_kind.xyz - world_pos;
            float d2 = dot(delta, delta), r2 = src.direction_range.w * src.direction_range.w;
            if (d2 >= r2) continue;
            float3 ldir = delta / sqrt(max(d2, 1e-6));
            float rel2 = d2 / r2, edge = max(0.0, 1.0 - rel2 * rel2);
            float atten = edge * edge / max(d2, 0.25);
            if (src.position_kind.w > 1.5) {
                float cos_a = dot(src.direction_range.xyz, -ldir);
                float sp = clamp((cos_a - src.cone.x) / max(src.radiance_inner.w - src.cone.x, 1e-6), 0.0, 1.0);
                atten *= sp * sp * (3.0 - 2.0 * sp);
            }
            float lphase = hg_phase(dot(ray_dir, ldir), g * 0.65);
            in_scatter += src.radiance_inner.xyz * atten * albedo * lphase * lboost;
        }
    }

    float3 scat = in_scatter * (dens * fog_albedo_scat.w);
    float ext = dens * fog_phase_ext.y;
    float4 curr = float4(max(scat, float3(0.0, 0.0, 0.0)), max(ext, 0.0));

    if (temporal_info.x > 0.5 && temporal_blend > 0.001) {
        float4 pclip = mul(prev_vp, float4(p_center, 1.0));
        if (pclip.w > 1e-5) {
            float3 pndc = pclip.xyz / pclip.w;
            float2 puv = float2(pndc.x * 0.5 + 0.5, 0.5 - pndc.y * 0.5);
            float pnear = max(prev_fwd_near.w, 1e-4);
            float pfar = max(prev_eye_far.w, pnear + 1e-3);
            float pview_z = dot(p_center - prev_eye_far.xyz, prev_fwd_near.xyz);
            if (puv.x >= 0.0 && puv.x <= 1.0 && puv.y >= 0.0 && puv.y <= 1.0 &&
                pview_z >= pnear && pview_z <= pfar) {
                float pz_norm = log(pview_z / pnear) / max(log(pfar / pnear), 1e-4);
                float4 hist = sample_prev_froxel_trilinear(puv, pz_norm, fx_n, fy_n, fz_n);
                float4 hi_cap = max(curr * 4.0 + float4(0.35, 0.35, 0.35, 0.15), float4(0.5, 0.5, 0.5, 0.5));
                hist = clamp(hist, float4(0.0, 0.0, 0.0, 0.0), hi_cap);
                curr = lerp(curr, hist, temporal_blend);
            }
        }
    }

    froxel_scatter[gid] = curr;
}
