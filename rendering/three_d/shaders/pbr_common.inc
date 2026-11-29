// Canonical cross-backend PBR, tangent normal, and tone-mapping helpers (GLSL/HLSL/MSL).
// Callers define XU_VEC2, XU_VEC3, XU_VEC4, XU_MIX, XU_FINITE, and optional XU_INLINE.
#ifndef XU_PBR_COMMON_INC
#define XU_PBR_COMMON_INC

#ifndef XU_INLINE
#define XU_INLINE
#endif

XU_INLINE XU_VEC3 unit_safe(XU_VEC3 value) {
    float largest = max(abs(value.x), max(abs(value.y), abs(value.z)));
    if (!XU_FINITE(largest) || largest == 0.0) return XU_VEC3(0.0, 0.0, 0.0);
    XU_VEC3 scaled = value / largest;
    return scaled / sqrt(dot(scaled, scaled));
}

XU_INLINE float srgb_channel(float value) {
    return value <= 0.0031308 ? 12.92 * value : 1.055 * pow(value, 1.0 / 2.4) - 0.055;
}

XU_INLINE XU_VEC3 finish_lighting(XU_VEC3 linear_color, float exposure) {
    XU_VEC3 exposed = max(linear_color * exposure, XU_VEC3(0.0, 0.0, 0.0));
    XU_VEC3 mapped = exposed / (XU_VEC3(1.0, 1.0, 1.0) + exposed);
    return XU_VEC3(srgb_channel(mapped.x), srgb_channel(mapped.y), srgb_channel(mapped.z));
}

XU_INLINE XU_VEC3 aces_srgb(XU_VEC3 hdr_rgb, float exposure) {
    XU_VEC3 c = max(hdr_rgb * exposure * 0.6, XU_VEC3(0.0, 0.0, 0.0));
    XU_VEC3 mapped = clamp((c * (2.51 * c + 0.03)) / (c * (2.43 * c + 0.59) + 0.14), 0.0, 1.0);
    return XU_VEC3(srgb_channel(mapped.x), srgb_channel(mapped.y), srgb_channel(mapped.z));
}

XU_INLINE XU_VEC3 normal_map_direction(
    XU_VEC3 normal,
    XU_VEC3 tangent,
    XU_VEC3 bitangent,
    XU_VEC3 texel,
    float scale
) {
    XU_VEC3 n = unit_safe(normal);
    if (scale == 0.0) return n;
    XU_VEC3 t = unit_safe(tangent);
    t = unit_safe(t - n * dot(n, t));
    XU_VEC3 b = unit_safe(cross(n, t));
    if (dot(b, unit_safe(bitangent)) < 0.0) b = -b;
    XU_VEC3 mapped = texel * 2.0 - XU_VEC3(1.0, 1.0, 1.0);
    mapped.x *= scale;
    mapped.y *= scale;
    mapped = unit_safe(mapped);
    XU_VEC3 result = unit_safe(t * mapped.x + b * mapped.y + n * mapped.z);
    if (dot(result, result) == 0.0) return n;
    return result;
}

XU_INLINE XU_VEC3 pbr_direct_ext(
    XU_VEC3 base,
    float metallic,
    float roughness,
    float clearcoat,
    float clearcoat_roughness,
    float ior,
    XU_VEC3 sheen_color,
    float sheen_roughness,
    XU_VEC3 normal,
    XU_VEC3 position,
    XU_VEC3 eye,
    XU_VEC3 light,
    XU_VEC3 radiance
) {
    XU_VEC3 n = unit_safe(normal);
    XU_VEC3 v = unit_safe(eye - position);
    XU_VEC3 lvec = unit_safe(light);
    XU_VEC3 h = unit_safe(v + lvec);
    float nv = max(dot(n, v), 0.0001);
    float nl = max(dot(n, lvec), 0.0);
    float nh = max(dot(n, h), 0.0);
    float vh = clamp(dot(v, h), 0.0, 1.0);
    float alpha = roughness * roughness;
    float a2 = alpha * alpha;
    float denominator = (nh * a2 - nh) * nh + 1.0;
    float distribution = a2 / (3.14159265359 * max(denominator * denominator, 1e-12));
    float visibility = 0.5 / max(nl * sqrt(nv * nv * (1.0 - a2) + a2) +
        nv * sqrt(nl * nl * (1.0 - a2) + a2), 0.000001);
    float ior_ratio = (ior - 1.0) / max(ior + 1.0, 1e-4);
    float f0_dielectric = ior_ratio * ior_ratio;
    XU_VEC3 f0 = XU_MIX(XU_VEC3(f0_dielectric, f0_dielectric, f0_dielectric), base, metallic);
    float factor = pow(1.0 - vh, 5.0);
    XU_VEC3 fresnel = f0 + (XU_VEC3(1.0, 1.0, 1.0) - f0) * factor;
    // Fdez-Aguera analytical GGX multi-scattering energy compensation.
    XU_VEC4 r_ms = roughness * XU_VEC4(-1.0, -0.0275, -0.572, 0.022) + XU_VEC4(1.0, 0.0425, 1.04, -0.04);
    float a004 = min(r_ms.x * r_ms.x, exp2(-9.28 * nv)) * r_ms.x + r_ms.y;
    XU_VEC2 ab_ms = XU_VEC2(-1.04, 1.04) * a004 + r_ms.zw;
    float ess = clamp(ab_ms.x + ab_ms.y, 0.05, 1.0);
    XU_VEC3 ms_comp = XU_VEC3(1.0, 1.0, 1.0) + f0 * (1.0 / ess - 1.0);
    XU_VEC3 diffuse = (XU_VEC3(1.0, 1.0, 1.0) - fresnel) * (1.0 - metallic) * base / 3.14159265359;
    XU_VEC3 brdf = diffuse + distribution * visibility * fresnel * ms_comp;

    float max_sheen = max(sheen_color.x, max(sheen_color.y, sheen_color.z));
    if (max_sheen > 0.0) {
        float inv_r = 1.0 / max(sheen_roughness * sheen_roughness, 0.002);
        float sin2h = max(1.0 - nh * nh, 1e-6);
        float d_charlie = (2.0 + inv_r) * pow(sin2h, inv_r * 0.5) / (2.0 * 3.14159265359);
        float v_sheen = 1.0 / max(4.0 * (nl + nv - nl * nv), 1e-4);
        XU_VEC3 sheen_brdf = sheen_color * d_charlie * v_sheen;
        float sheen_scale = max(0.0, 1.0 - max_sheen * pow(1.0 - nv, 3.0) * 0.5);
        brdf = brdf * sheen_scale + sheen_brdf;
    }

    if (clearcoat > 0.0) {
        float cc_alpha = clearcoat_roughness * clearcoat_roughness;
        float cc_a2 = cc_alpha * cc_alpha;
        float cc_denom = (nh * cc_a2 - nh) * nh + 1.0;
        float cc_d = cc_a2 / (3.14159265359 * max(cc_denom * cc_denom, 1e-12));
        float cc_v = 0.5 / max(nl * sqrt(nv * nv * (1.0 - cc_a2) + cc_a2) +
            nv * sqrt(nl * nl * (1.0 - cc_a2) + cc_a2), 0.000001);
        float cc_f = 0.04 + 0.96 * factor;
        float cc_v3 = clearcoat * cc_d * cc_v * cc_f;
        brdf = brdf * (1.0 - clearcoat * cc_f) + XU_VEC3(cc_v3, cc_v3, cc_v3);
    }
    return brdf * radiance * nl;
}

XU_INLINE XU_VEC3 pbr_direct(
    XU_VEC3 base,
    float metallic,
    float roughness,
    XU_VEC3 normal,
    XU_VEC3 position,
    XU_VEC3 eye,
    XU_VEC3 light,
    XU_VEC3 radiance
) {
    return pbr_direct_ext(
        base, metallic, roughness, 0.0, 0.08, 1.5, XU_VEC3(0.0, 0.0, 0.0), 0.5,
        normal, position, eye, light, radiance
    );
}

XU_INLINE XU_VEC3 pbr_source_direct_ext(
    XU_VEC3 base,
    float metallic,
    float roughness,
    float clearcoat,
    float clearcoat_roughness,
    float ior,
    XU_VEC3 sheen_color,
    float sheen_roughness,
    XU_VEC3 normal,
    XU_VEC3 position,
    XU_VEC3 eye,
    XU_VEC4 position_kind,
    XU_VEC4 direction_range,
    XU_VEC4 radiance_inner,
    XU_VEC4 cone
) {
    XU_VEC3 light = direction_range.xyz;
    float attenuation = 1.0;
    if (position_kind.w > 0.5) {
        XU_VEC3 delta = position_kind.xyz - position;
        float distance2 = dot(delta, delta);
        float radius2 = direction_range.w * direction_range.w;
        if (distance2 < 1e-12 || distance2 >= radius2) return XU_VEC3(0.0, 0.0, 0.0);
        light = delta / sqrt(distance2);
        float relative2 = distance2 / radius2;
        float edge = max(0.0, 1.0 - relative2 * relative2);
        attenuation = edge * edge / max(distance2, 0.0001);
        if (position_kind.w > 1.5) {
            float cosine = dot(direction_range.xyz, -light);
            float transition = clamp((cosine - cone.x) / max(radiance_inner.w - cone.x, 0.000001), 0.0, 1.0);
            attenuation *= transition * transition * (3.0 - 2.0 * transition);
        }
    }
    return pbr_direct_ext(
        base, metallic, roughness, clearcoat, clearcoat_roughness, ior,
        sheen_color, sheen_roughness, normal, position, eye, light, radiance_inner.xyz * attenuation
    );
}

XU_INLINE XU_VEC3 pbr_source_direct(
    XU_VEC3 base,
    float metallic,
    float roughness,
    XU_VEC3 normal,
    XU_VEC3 position,
    XU_VEC3 eye,
    XU_VEC4 position_kind,
    XU_VEC4 direction_range,
    XU_VEC4 radiance_inner,
    XU_VEC4 cone
) {
    return pbr_source_direct_ext(
        base, metallic, roughness, 0.0, 0.08, 1.5, XU_VEC3(0.0, 0.0, 0.0), 0.5,
        normal, position, eye, position_kind, direction_range, radiance_inner, cone
    );
}

#endif
