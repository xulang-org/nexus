struct IndexedIndirectCmd {
    uint num_indices;
    uint num_instances;
    uint first_index;
    int vertex_offset;
    uint first_instance;
};

cbuffer CompactParams : register(b0, space2) {
    uint4 info;
};

StructuredBuffer<uint> results_in : register(t0, space0);
RWStructuredBuffer<uint> dispatch_args : register(u0, space1);
RWStructuredBuffer<uint> candidate_ids : register(u1, space1);
RWStructuredBuffer<IndexedIndirectCmd> commands : register(u2, space1);

[numthreads(64, 1, 1)]
void main(uint3 dispatch_id : SV_DispatchThreadID) {
    uint gid = dispatch_id.x;
    if (info.y == 0u) {
        if (gid == 0u) {
            dispatch_args[0] = 0u;
            dispatch_args[1] = 1u;
            dispatch_args[2] = 1u;
            [unroll]
            for (uint i = 3u; i < 8u; ++i) {
                dispatch_args[i] = 0u;
            }
        }
        return;
    }

    if (gid >= info.x) return;

    uint res = results_in[gid];
    uint prev = 0u;
    if (res == 1u) {
        commands[gid].num_indices = 0u;
        commands[gid].num_instances = 0u;
        InterlockedAdd(dispatch_args[4], 1u, prev);
    } else if (res == 4u) {
        uint slot = 0u;
        InterlockedAdd(dispatch_args[3], 1u, slot);
        candidate_ids[slot] = gid;
        if ((slot & 63u) == 0u) {
            InterlockedAdd(dispatch_args[0], 1u, prev);
        }
    } else if (res == 6u) {
        InterlockedAdd(dispatch_args[5], 1u, prev);
    } else if (res == 2u) {
        InterlockedAdd(dispatch_args[6], 1u, prev);
    } else if (res == 3u) {
        InterlockedAdd(dispatch_args[7], 1u, prev);
    }
}
