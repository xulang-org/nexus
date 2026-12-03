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

XU_INLINE XU_VEC3 normal_map_detail_rnm(
    XU_VEC3 geo_normal,
    XU_VEC3 tangent,
    XU_VEC3 bitangent,
    XU_VEC3 macro_texel,
    float macro_scale,
    XU_VEC2 detail_rg,
    float detail_scale
) {
    XU_VEC3 n = unit_safe(geo_normal);
    XU_VEC3 t = unit_safe(tangent);
    t = unit_safe(t - n * dot(n, t));
    XU_VEC3 b = unit_safe(cross(n, t));
    if (dot(b, unit_safe(bitangent)) < 0.0) b = -b;

    XU_VEC3 n1 = XU_VEC3(0.0, 0.0, 1.0);
    if (macro_scale > 0.0) {
        n1 = macro_texel * 2.0 - XU_VEC3(1.0, 1.0, 1.0);
        n1.x *= macro_scale;
        n1.y *= macro_scale;
        n1 = unit_safe(n1);
    }
    XU_VEC2 dxy = (detail_rg * 2.0 - XU_VEC2(1.0, 1.0)) * detail_scale;
    float dz = sqrt(max(1.0 - dot(dxy, dxy), 0.02));
    XU_VEC3 n2 = unit_safe(XU_VEC3(-dxy.x, -dxy.y, dz));
    XU_VEC3 t_rnm = n1 + XU_VEC3(0.0, 0.0, 1.0);
    XU_VEC3 rnm = unit_safe(t_rnm * dot(t_rnm, n2) - n2 * max(t_rnm.z, 1e-4));
    XU_VEC3 result = unit_safe(t * rnm.x + b * rnm.y + n * rnm.z);
    if (dot(result, result) == 0.0) return n;
    return result;
}

XU_INLINE XU_VEC3 pbr_eye_source_direct_ext(
    XU_VEC3 base,
    float iris_mask,
    XU_VEC3 cornea_n,
    XU_VEC3 iris_n,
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
    XU_VEC3 rad = radiance_inner.xyz * attenuation;
    XU_VEC3 lvec = unit_safe(light);
    XU_VEC3 v = unit_safe(eye - position);
    XU_VEC3 h = unit_safe(v + lvec);

    // 1. Sclera SSS + Concave Iris Stroma + Opposite-Hemisphere Corneal Caustics
    float ndl_sclera = clamp((dot(cornea_n, lvec) + 0.38) / 1.38, 0.0, 1.0);
    float ndl_iris = max(dot(iris_n, lvec), 0.0);
    float caustic = pow(ndl_iris, 2.2) * 0.55 * iris_mask;
    float diff_term = XU_MIX(ndl_sclera, clamp(ndl_iris * 1.15 + 0.14, 0.0, 1.25), iris_mask) + caustic;
    XU_VEC3 eye_diff = base * (diff_term / 3.14159265359);

    // 2. Dual-Lobe Wet Tear Film + Soft Studio-Window Cornea GGX Specular
    float nv = max(dot(cornea_n, v), 0.0001);
    float nl = max(dot(cornea_n, lvec), 0.0);
    float nh = max(dot(cornea_n, h), 0.0);
    float vh = clamp(dot(v, h), 0.0, 1.0);
    float a2_1 = 0.00016;
    float den1 = (nh * a2_1 - nh) * nh + 1.0;
    float d1 = a2_1 / (3.14159265359 * max(den1 * den1, 1e-12));
    float v1 = 0.5 / max(nl * sqrt(nv * nv * (1.0 - a2_1) + a2_1) + nv * sqrt(nl * nl * (1.0 - a2_1) + a2_1), 1e-6);
    float a2_2 = 0.0032;
    float den2 = (nh * a2_2 - nh) * nh + 1.0;
    float d2 = a2_2 / (3.14159265359 * max(den2 * den2, 1e-12));
    float v2 = 0.5 / max(nl * sqrt(nv * nv * (1.0 - a2_2) + a2_2) + nv * sqrt(nl * nl * (1.0 - a2_2) + a2_2), 1e-6);
    float f_cornea = 0.038 + 0.962 * pow(1.0 - vh, 5.0);
    float spec = (d1 * v1 * 1.18 + d2 * v2 * 0.44) * f_cornea * nl;
    return (eye_diff * (1.0 - f_cornea * 0.55) + XU_VEC3(spec, spec, spec)) * rad;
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

XU_INLINE float mix_hair_exp(float roughness, float sharp_exp, float wide_exp) {
    float t = clamp((roughness - 0.08) / 0.72, 0.0, 1.0);
    return sharp_exp * (1.0 - t) + wide_exp * t;
}

XU_INLINE float smoothstep_hair(float th) {
    float x = clamp((th + 1.0) / 0.25, 0.0, 1.0);
    return x * x * (3.0 - 2.0 * x);
}

XU_INLINE XU_VEC3 pbr_character_direct_ext(
    XU_VEC3 base,
    float metallic,
    float roughness,
    float clearcoat,
    float clearcoat_roughness,
    float ior,
    XU_VEC3 sheen_color,
    float sheen_roughness,
    XU_VEC3 normal,
    XU_VEC3 tangent,
    XU_VEC3 position,
    XU_VEC3 eye,
    XU_VEC3 light,
    XU_VEC3 radiance
) {
    // Skin SSS + Forward Translucency + Dual-Lobe Sebum (ior ~= 1.40)
    if (abs(ior - 1.40) < 0.025 && metallic < 0.15) {
        XU_VEC3 n = unit_safe(normal);
        XU_VEC3 v = unit_safe(eye - position);
        XU_VEC3 lvec = unit_safe(light);
        XU_VEC3 h = unit_safe(v + lvec);
        float nv = max(dot(n, v), 0.0001);
        float ndl_raw = dot(n, lvec);
        float nl_spec = max(ndl_raw, 0.0);
        // Penner RGB Pre-Integrated Skin Scattering wrap profiles
        float nl_r = clamp((ndl_raw + 0.48) / 1.48, 0.0, 1.0);
        float nl_g = clamp((ndl_raw + 0.24) / 1.24, 0.0, 1.0);
        float nl_b = clamp((ndl_raw + 0.11) / 1.11, 0.0, 1.0);
        XU_VEC3 sss_nl = XU_VEC3(nl_r * nl_r * (3.0 - 2.0 * nl_r), nl_g, nl_b);
        float term_x = ndl_raw + 0.05;
        float term_band = exp(-7.0 * term_x * term_x) * 0.20;
        XU_VEC3 sss_diff = base * (sss_nl + XU_VEC3(1.0, 0.32, 0.18) * term_band) / 3.14159265359;
        // Backlit ear / nasal alar wing forward translucency
        float back_dot = clamp(dot(v, unit_safe(-(lvec + n * 0.30))), 0.0, 1.0);
        XU_VEC3 translucency = base * XU_VEC3(1.0, 0.28, 0.14) * (pow(back_dot, 3.2) * 0.36);
        // Dual-lobe sebum + lip/tear clearcoat specular
        XU_VEC3 std_spec = pbr_direct_ext(
            XU_VEC3(0.0, 0.0, 0.0), 0.0, roughness, clearcoat, clearcoat_roughness, ior,
            sheen_color, sheen_roughness, n, position, eye, lvec, XU_VEC3(1.0, 1.0, 1.0)
        );
        XU_VEC3 micro_spec = pbr_direct_ext(
            XU_VEC3(0.0, 0.0, 0.0), 0.0, max(0.14, roughness * 0.42), 0.0, 0.08, ior,
            XU_VEC3(0.0, 0.0, 0.0), 0.5, n, position, eye, lvec, XU_VEC3(1.0, 1.0, 1.0)
        );
        return (sss_diff * 0.96 + translucency + std_spec * 0.72 + micro_spec * 0.30 * clamp(nl_spec + 0.08, 0.0, 1.0)) * radiance;
    }
    // Kajiya-Kay / Marschner Dual-Lobe Anisotropic Silk Hair (ior ~= 1.55)
    if (abs(ior - 1.55) < 0.025 && metallic < 0.25) {
        XU_VEC3 n = unit_safe(normal);
        XU_VEC3 v = unit_safe(eye - position);
        XU_VEC3 lvec = unit_safe(light);
        XU_VEC3 h = unit_safe(v + lvec);
        XU_VEC3 t_raw = tangent - n * dot(n, tangent);
        XU_VEC3 t_strand = dot(t_raw, t_raw) > 1e-6 ? unit_safe(t_raw) : unit_safe(cross(n, XU_VEC3(0.0, 1.0, 0.1)));
        float ndl_raw = dot(n, lvec);
        float nl_wrap = clamp((ndl_raw + 0.42) / 1.42, 0.0, 1.0);
        float nl_vis = clamp((ndl_raw + 0.18) / 1.18, 0.0, 1.0);
        // Primary R cuticle lobe (shifted toward root)
        XU_VEC3 t_r = unit_safe(t_strand - n * 0.15);
        float th_r = clamp(dot(t_r, h), -1.0, 1.0);
        float sin_r = sqrt(max(1.0 - th_r * th_r, 0.0001));
        float exp_r = mix_hair_exp(roughness, 96.0, 18.0);
        float lobe_r = pow(sin_r, exp_r) * smoothstep_hair(th_r);
        // Secondary TRT colored lobe (shifted toward tip)
        XU_VEC3 t_trt = unit_safe(t_strand + n * 0.24);
        float th_trt = clamp(dot(t_trt, h), -1.0, 1.0);
        float sin_trt = sqrt(max(1.0 - th_trt * th_trt, 0.0001));
        float exp_trt = mix_hair_exp(roughness, 38.0, 9.0);
        float lobe_trt = pow(sin_trt, exp_trt) * smoothstep_hair(th_trt);
        XU_VEC3 tint = max(base, XU_VEC3(0.16, 0.14, 0.13));
        XU_VEC3 hair_spec = (XU_VEC3(0.14, 0.135, 0.13) * lobe_r + (tint * 0.52 + sheen_color * 0.45) * lobe_trt) * nl_vis;
        XU_VEC3 hair_diff = base * (nl_wrap / 3.14159265359);
        return (hair_diff + hair_spec) * radiance;
    }
    return pbr_direct_ext(
        base, metallic, roughness, clearcoat, clearcoat_roughness, ior,
        sheen_color, sheen_roughness, normal, position, eye, light, radiance
    );
}

XU_INLINE XU_VEC3 pbr_character_source_direct_ext(
    XU_VEC3 base,
    float metallic,
    float roughness,
    float clearcoat,
    float clearcoat_roughness,
    float ior,
    XU_VEC3 sheen_color,
    float sheen_roughness,
    XU_VEC3 normal,
    XU_VEC3 tangent,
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
    return pbr_character_direct_ext(
        base, metallic, roughness, clearcoat, clearcoat_roughness, ior,
        sheen_color, sheen_roughness, normal, tangent, position, eye, light, radiance_inner.xyz * attenuation
    );
}

#endif
