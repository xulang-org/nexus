struct MeshletGpu {
    float4 bound_sphere;
    float4 cone;
    uint4 info;
};

cbuffer TileClassifyParams : register(b0, space2) {
    float4 sky_mode;
    uint4 dims;
};

Texture2D<uint> vis_tex : register(t0, space0);
StructuredBuffer<MeshletGpu> meshlets : register(t1, space0);

RWTexture2D<float4> out_hdr : register(u0, space1);
RWTexture2D<float4> out_norm_rough : register(u1, space1);
RWTexture2D<uint> out_active_tiles : register(u2, space1);
RWStructuredBuffer<uint> tile_args : register(u3, space1);

groupshared uint tg_geo_count;
groupshared uint tg_min_inst;
groupshared uint tg_max_inst;

[numthreads(8, 8, 1)]
void main(uint3 dispatch_id : SV_DispatchThreadID, uint3 group_id : SV_GroupID, uint tindex : SV_GroupIndex) {
    uint2 gid = dispatch_id.xy;
    uint2 wgid = group_id.xy;

    if (sky_mode.w < 0.5) {
        if (gid.x == 0u && gid.y == 0u) {
            tile_args[0] = 0u;
            tile_args[1] = 1u;
            tile_args[2] = 1u;
            tile_args[3] = 0u;
            tile_args[4] = 0u;
            tile_args[5] = 0u;
            tile_args[6] = 0u;
            tile_args[7] = dims.z * dims.w;
        }
        return;
    }

    if (tindex == 0u) {
        tg_geo_count = 0u;
        tg_min_inst = 0xFFFFFFFFu;
        tg_max_inst = 0u;
    }
    GroupMemoryBarrierWithGroupSync();

    bool in_bounds = (gid.x < dims.x && gid.y < dims.y);
    if (in_bounds) {
        uint vis_id = vis_tex.Load(int3(gid, 0));
        if (vis_id != 0u) {
            uint mid = (vis_id - 1u) >> 8u;
            uint inst_id = meshlets[mid].info.x;
            uint prev = 0u;
            InterlockedAdd(tg_geo_count, 1u, prev);
            InterlockedMin(tg_min_inst, inst_id, prev);
            InterlockedMax(tg_max_inst, inst_id, prev);
        }
    }
    GroupMemoryBarrierWithGroupSync();

    if (tg_geo_count == 0u) {
        if (in_bounds) {
            out_hdr[gid] = float4(sky_mode.rgb, 1.0);
            out_norm_rough[gid] = float4(0.0, 0.0, 0.0, 1.0);
        }
        if (tindex == 0u && wgid.x < dims.z && wgid.y < dims.w) {
            uint prev_s = 0u;
            InterlockedAdd(tile_args[4], 1u, prev_s);
        }
        return;
    }

    if (tindex == 0u && wgid.x < dims.z && wgid.y < dims.w) {
        uint slot = 0u;
        uint prev_g = 0u;
        InterlockedAdd(tile_args[3], 1u, slot);
        InterlockedAdd(tile_args[0], 1u, prev_g);
        uint single_flag = (tg_min_inst == tg_max_inst) ? 0x80000000u : 0u;
        if (tg_min_inst == tg_max_inst) {
            InterlockedAdd(tile_args[5], 1u, prev_g);
        } else {
            InterlockedAdd(tile_args[6], 1u, prev_g);
        }
        uint tx_out = slot % max(dims.z, 1u);
        uint ty_out = slot / max(dims.z, 1u);
        uint packed = (wgid.x & 0xFFFFu) | ((wgid.y & 0x7FFFu) << 16u) | single_flag;
        out_active_tiles[uint2(tx_out, ty_out)] = packed;
    }
}
