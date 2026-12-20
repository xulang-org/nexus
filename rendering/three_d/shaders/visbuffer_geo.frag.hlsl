struct Input {
    float4 position : SV_Position;
    nointerpolation uint meshlet_id : TEXCOORD0;
    nointerpolation uint cull_mode : TEXCOORD1;
};

uint main(Input input, bool is_front : SV_IsFrontFace, uint prim_id : SV_PrimitiveID) : SV_Target0 {
    if ((input.cull_mode == 1u && !is_front) || (input.cull_mode == 2u && is_front)) discard;
    return (((input.meshlet_id & 0xFFFFFFu) << 8u) | (prim_id & 0xFFu)) + 1u;
}
