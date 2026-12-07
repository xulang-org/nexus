struct DecalInstanceGpu {
    column_major float4x4 model;
    column_major float4x4 inv_model;
    float4 decal_up_angle;
    float4 albedo_opacity;
    float4 emission_rough;
    float4 meta0;
    float4 shape_layer;
};

cbuffer DecalBatchVertUniform : register(b0, space1) {
    column_major float4x4 view_proj;
};

StructuredBuffer<DecalInstanceGpu> decals : register(t0, space0);

struct Input {
    float3 position : TEXCOORD0;
};

struct Output {
    float4 position : SV_Position;
    nointerpolation uint decal_idx : TEXCOORD0;
};

Output main(Input input, uint iid : SV_InstanceID) {
    DecalInstanceGpu d = decals[iid];
    Output output;
    output.position = mul(view_proj, mul(d.model, float4(input.position, 1.0)));
    output.decal_idx = iid;
    return output;
}
