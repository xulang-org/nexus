cbuffer CompositeParams : register(b0, space3) {
    float4 gains;
    float4 mode;
};

Texture2D<float4> hdr_tex : register(t0, space2);
Texture2D<float4> ao_tex : register(t1, space2);
Texture2D<float4> ssr_tex : register(t2, space2);
Texture2D<float4> bloom_tex : register(t3, space2);

SamplerState hdr_sampler : register(s0, space2);
SamplerState ao_sampler : register(s1, space2);
SamplerState ssr_sampler : register(s2, space2);
SamplerState bloom_sampler : register(s3, space2);

struct Input {
    float4 position : SV_Position;
    float2 uv : TEXCOORD0;
};

float srgb_channel(float value) {
    return value <= 0.0031308 ? 12.92 * value : 1.055 * pow(value, 1.0 / 2.4) - 0.055;
}

float3 aces_filmic(float3 x) {
    float3 t = x * 0.6;
    float3 a = t * (2.51 * t + 0.03);
    float3 b = t * (2.43 * t + 0.59) + 0.14;
    return clamp(a / max(b, float3(1e-6, 1e-6, 1e-6)), float3(0.0, 0.0, 0.0), float3(1.0, 1.0, 1.0));
}

float4 main(Input input) : SV_Target0 {
    float3 hdr = hdr_tex.SampleLevel(hdr_sampler, input.uv, 0.0).rgb;
    float ao = ao_tex.SampleLevel(ao_sampler, input.uv, 0.0).r;
    float4 ssr = ssr_tex.SampleLevel(ssr_sampler, input.uv, 0.0);
    float3 bloom = bloom_tex.SampleLevel(bloom_sampler, input.uv, 0.0).rgb;

    float hdr_luma = max(dot(hdr, float3(0.2126, 0.7152, 0.0722)), 0.0);
    float hdr_peak = max(hdr.r, max(hdr.g, hdr.b));
    float hdr_energy = max(hdr_luma, hdr_peak * 0.65);
    float ao_scope = 1.0 - smoothstep(1.0, 3.0, hdr_energy);
    float ao_raw = lerp(1.0, ao, clamp(gains.x, 0.0, 1.0) * ao_scope);
    float3 safe_hdr = max(hdr, float3(0.0, 0.0, 0.0));
    float3 approx_albedo = clamp(safe_hdr / (float3(1.0, 1.0, 1.0) + safe_hdr), float3(0.0, 0.0, 0.0), float3(1.0, 1.0, 1.0));
    float3 mb_a = 2.0404 * approx_albedo - 0.3324;
    float3 mb_b = -4.7951 * approx_albedo + 0.6417;
    float3 mb_c = 2.7552 * approx_albedo + 0.6903;
    float3 ao_mb = ((ao_raw * mb_a + mb_b) * ao_raw + mb_c) * ao_raw;
    float3 ao_factor = clamp(max(float3(ao_raw, ao_raw, ao_raw), ao_mb), float3(0.0, 0.0, 0.0), float3(1.0, 1.0, 1.0));
    float3 combined = hdr * ao_factor + ssr.rgb * (ssr.a * gains.y) + bloom * gains.z;
    float3 exposed = max(combined * gains.w, float3(0.0, 0.0, 0.0));
    float3 mapped = mode.x > 0.5 ? aces_filmic(exposed) : (exposed / (1.0 + exposed));
    float3 srgb = float3(srgb_channel(mapped.x), srgb_channel(mapped.y), srgb_channel(mapped.z));
    if (mode.w > 0.001 && max(srgb.x, max(srgb.y, srgb.z)) > 0.0005) {
        float ign = frac(52.9829189 * frac(dot(input.position.xy, float2(0.06711056, 0.00583715))));
        float dither = (ign - 0.5) * (1.0 / 255.0) * clamp(mode.w, 0.0, 1.0);
        srgb = clamp(srgb + float3(dither, dither, dither), float3(0.0, 0.0, 0.0), float3(1.0, 1.0, 1.0));
    }
    return float4(srgb, 1.0);
}
