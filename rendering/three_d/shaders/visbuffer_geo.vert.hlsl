struct MeshletGpu {
    float4 bound_sphere;
    float4 cone;
    uint4 info;
};

struct MeshletInstanceGpu {
    column_major float4x4 model;
    column_major float4x4 normals;
    float4 scale_info;
    float4 base_metallic;
    float4 emission_roughness;
    float4 maps_normal;
    float4 surface;
    float4 uv_rect;
};

cbuffer ViewUniform : register(b0, space1) {
    column_major float4x4 view_proj;
    column_major float4x4 view;
    float4 flags;
};

StructuredBuffer<MeshletGpu> meshlets : register(t0, space0);
StructuredBuffer<MeshletInstanceGpu> instances : register(t1, space0);

struct Input {
    float3 position : TEXCOORD0;
    float4 color : TEXCOORD1;
    float3 normal : TEXCOORD2;
    float2 uv : TEXCOORD3;
    float4 tangent : TEXCOORD4;
    uint draw_id : TEXCOORD5;
};

struct Output {
    float4 position : SV_Position;
    nointerpolation uint meshlet_id : TEXCOORD0;
    nointerpolation uint cull_mode : TEXCOORD1;
};

Output main(Input input) {
    MeshletGpu m = meshlets[input.draw_id];
    MeshletInstanceGpu inst = instances[m.info.x];
    Output output;
    output.position = mul(view_proj, mul(inst.model, float4(input.position, 1.0)));
    output.meshlet_id = input.draw_id;
    bool two_sided = (flags.x > 0.5) || (inst.maps_normal.w > 0.5);
    output.cull_mode = two_sided ? 0u : ((inst.scale_info.w < 0.0) ? 2u : 1u);
    return output;
}
