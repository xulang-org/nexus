cbuffer TerrainVertUniform : register(b0, space1) {
    column_major float4x4 view_proj;
    column_major float4x4 model;
    column_major float4x4 view;
};

struct Input {
    float3 position : TEXCOORD0;
    float4 color : TEXCOORD1;
    float3 normal : TEXCOORD2;
    float2 uv : TEXCOORD3;
    float4 tangent : TEXCOORD4;
};

struct Output {
    float4 position : SV_Position;
    float4 vertex_color : TEXCOORD0;
    float3 world : TEXCOORD1;
    float3 world_normal : TEXCOORD2;
    float2 splat_uv : TEXCOORD3;
    float view_depth : TEXCOORD4;
};

Output main(Input input) {
    Output output;
    float4 world4 = mul(model, float4(input.position, 1.0));
    output.position = mul(view_proj, world4);
    output.vertex_color = input.color;
    output.world = world4.xyz;
    float3 c0 = float3(model[0][0], model[1][0], model[2][0]);
    float3 c1 = float3(model[0][1], model[1][1], model[2][1]);
    float3 c2 = float3(model[0][2], model[1][2], model[2][2]);
    float3 cof0 = cross(c1, c2);
    float3 cof1 = cross(c2, c0);
    float3 cof2 = cross(c0, c1);
    float det = dot(c0, cof0);
    float3 wn_raw = cof0 * input.normal.x + cof1 * input.normal.y + cof2 * input.normal.z;
    if (det < 0.0) wn_raw = -wn_raw;
    output.world_normal = normalize(wn_raw);
    output.splat_uv = input.uv;
    output.view_depth = -mul(view, float4(world4.xyz, 1.0)).z;
    return output;
}
