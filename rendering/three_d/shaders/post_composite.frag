#version 450

layout(location = 0) in vec2 uv;
layout(set = 2, binding = 0) uniform sampler2D hdr_tex;
layout(set = 2, binding = 1) uniform sampler2D ao_tex;
layout(set = 2, binding = 2) uniform sampler2D ssr_tex;
layout(set = 2, binding = 3) uniform sampler2D bloom_tex;

layout(set = 3, binding = 0, std140) uniform CompositeParams {
    vec4 gains;
    vec4 mode;
} params;

layout(location = 0) out vec4 output_color;

float srgb_channel(float value) {
    return value <= 0.0031308 ? 12.92 * value : 1.055 * pow(value, 1.0 / 2.4) - 0.055;
}

vec3 aces_filmic(vec3 x) {
    vec3 t = x * 0.6;
    vec3 a = t * (2.51 * t + 0.03);
    vec3 b = t * (2.43 * t + 0.59) + 0.14;
    return clamp(a / max(b, vec3(1e-6)), vec3(0.0), vec3(1.0));
}

void main() {
    vec3 hdr = textureLod(hdr_tex, uv, 0.0).rgb;
    float ao = textureLod(ao_tex, uv, 0.0).r;
    vec4 ssr = textureLod(ssr_tex, uv, 0.0);
    vec3 bloom = textureLod(bloom_tex, uv, 0.0).rgb;

    float hdr_luma = max(dot(hdr, vec3(0.2126, 0.7152, 0.0722)), 0.0);
    float hdr_peak = max(hdr.r, max(hdr.g, hdr.b));
    float hdr_energy = max(hdr_luma, hdr_peak * 0.65);
    float ao_scope = 1.0 - smoothstep(1.0, 3.0, hdr_energy);
    float ao_raw = mix(1.0, ao, clamp(params.gains.x, 0.0, 1.0) * ao_scope);
    vec3 safe_hdr = max(hdr, vec3(0.0));
    vec3 approx_albedo = clamp(safe_hdr / (vec3(1.0) + safe_hdr), vec3(0.0), vec3(1.0));
    vec3 mb_a = 2.0404 * approx_albedo - 0.3324;
    vec3 mb_b = -4.7951 * approx_albedo + 0.6417;
    vec3 mb_c = 2.7552 * approx_albedo + 0.6903;
    vec3 ao_mb = ((ao_raw * mb_a + mb_b) * ao_raw + mb_c) * ao_raw;
    vec3 ao_factor = clamp(max(vec3(ao_raw), ao_mb), vec3(0.0), vec3(1.0));
    vec3 combined = hdr * ao_factor + ssr.rgb * (ssr.a * params.gains.y) + bloom * params.gains.z;
    vec3 exposed = max(combined * params.gains.w, vec3(0.0));
    vec3 mapped = params.mode.x > 0.5 ? aces_filmic(exposed) : (exposed / (1.0 + exposed));
    vec3 srgb = vec3(srgb_channel(mapped.x), srgb_channel(mapped.y), srgb_channel(mapped.z));
    if (params.mode.w > 0.001 && max(srgb.x, max(srgb.y, srgb.z)) > 0.0005) {
        float ign = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
        float dither = (ign - 0.5) * (1.0 / 255.0) * clamp(params.mode.w, 0.0, 1.0);
        srgb = clamp(srgb + vec3(dither), vec3(0.0), vec3(1.0));
    }
    output_color = vec4(srgb, 1.0);
}
