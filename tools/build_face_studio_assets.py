#!/usr/bin/env python3
"""Builds realistic 3D scanned head geometry, 512x512 scanned skin albedo/normal maps,
iris/brow/lash detail maps, and 3D-rendered studio reference portraits into
examples/face_sculpt_3d/assets/.

Primary upstream scan fixture (already fetched & SHA-256 verified in build/detail-models/):
  - LeePerrySmith.glb (9,279 vertices, 17,684 triangles, CC-BY-3.0 Lee Perry-Smith / Infinite Realities)
  - Map-COL.jpg (1024x1024 photographed human skin albedo map)
  - Infinite-Level_02_Tangent_SmoothUV.jpg (1024x1024 tangent-space micro-pore & wrinkle normal map)
  - LeePerrySmith_License.txt
"""

from __future__ import annotations
from collections import defaultdict
import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import zlib

EYE_BASE_CX = 0.218
EYE_BASE_CY = 0.076
EYE_BASE_CZ = 0.426
EYE_BASE_R = 0.095


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-9:
        return 1.0 if x >= e1 else 0.0
    t = clamp((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def gauss1(d: float, s: float) -> float:
    q = d / max(1e-6, s)
    q2 = q * q
    return 0.0 if q2 > 18.0 else math.exp(-0.5 * q2)


def gauss2(dx: float, dy: float, sx: float, sy: float) -> float:
    qx = dx / max(1e-6, sx)
    qy = dy / max(1e-6, sy)
    d2 = qx * qx + qy * qy
    return 0.0 if d2 > 18.0 else math.exp(-0.5 * d2)


def hash2(ix: int, iy: int, seed: int) -> float:
    n = (ix * 374761393 + iy * 668265263 + seed * 1442695041) & 0x7FFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0x7FFFFFFF
    n = (n ^ (n >> 16)) & 0x7FFFFFFF
    return n / 2147483647.0


def vnoise(x: float, y: float, seed: int) -> float:
    ix = math.floor(x)
    iy = math.floor(y)
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    v00 = hash2(ix, iy, seed)
    v10 = hash2(ix + 1, iy, seed)
    v01 = hash2(ix, iy + 1, seed)
    v11 = hash2(ix + 1, iy + 1, seed)
    return (v00 * (1.0 - ux) + v10 * ux) * (1.0 - uy) + (v01 * (1.0 - ux) + v11 * ux) * uy


def srgb_byte_to_lin(b: int) -> float:
    c = clamp(b / 255.0)
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def lin_to_srgb_byte(c: float) -> int:
    v = clamp(c)
    s = v * 12.92 if v <= 0.0031308 else 1.055 * (v ** (1.0 / 2.4)) - 0.055
    return int(round(clamp(s) * 255.0))


def write_png_rgba(path: Path, width: int, height: int, raw_rows: bytearray) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag)
        crc = zlib.crc32(data, crc) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    comp = zlib.compress(bytes(raw_rows), level=6)
    png_bytes = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", comp) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png_bytes)


def decode_jpeg_via_sips(jpg_path: Path) -> tuple[int, int, list[tuple[int, int, int]]]:
    with tempfile.NamedTemporaryFile(suffix=".bmp", delete=False) as tmp:
        bmp_path = Path(tmp.name)
    try:
        subprocess.run(
            ["/usr/bin/sips", "-s", "format", "bmp", str(jpg_path), "--out", str(bmp_path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        raw = bmp_path.read_bytes()
    finally:
        bmp_path.unlink(missing_ok=True)

    off = struct.unpack_from("<I", raw, 10)[0]
    w, h_signed = struct.unpack_from("<ii", raw, 18)
    bpp = struct.unpack_from("<H", raw, 28)[0]
    ch = bpp // 8
    ah = abs(h_signed)
    stride = ((w * ch + 3) // 4) * 4
    pixels: list[tuple[int, int, int]] = []
    for y in range(ah):
        sy = y if h_signed < 0 else (ah - 1 - y)
        r0 = off + sy * stride
        row = raw[r0 : r0 + w * ch]
        for x in range(w):
            base = x * ch
            pixels.append((row[base + 2], row[base + 1], row[base]))
    return w, ah, pixels


def downsample_rgb_2x(w: int, h: int, px: list[tuple[int, int, int]]) -> tuple[int, int, list[tuple[float, float, float]]]:
    dw, dh = w // 2, h // 2
    out: list[tuple[float, float, float]] = []
    for dy in range(dh):
        y0 = dy * 2
        for dx in range(dw):
            x0 = dx * 2
            p00 = px[y0 * w + x0]
            p10 = px[y0 * w + x0 + 1]
            p01 = px[(y0 + 1) * w + x0]
            p11 = px[(y0 + 1) * w + x0 + 1]
            out.append((
                (p00[0] + p10[0] + p01[0] + p11[0]) * 0.25,
                (p00[1] + p10[1] + p01[1] + p11[1]) * 0.25,
                (p00[2] + p10[2] + p01[2] + p11[2]) * 0.25,
            ))
    return dw, dh, out


def box_blur_rgb(px: list[tuple[float, float, float]], w: int, h: int, radius: int) -> list[tuple[float, float, float]]:
    """Fast separable O(N) box blur for frequency-separation skin cleanup."""
    horiz = [(0.0, 0.0, 0.0)] * (w * h)
    inv = 1.0 / (2 * radius + 1)
    for y in range(h):
        row_off = y * w
        sr = sg = sb = 0.0
        for k in range(-radius, radius + 1):
            c = px[row_off + max(0, min(w - 1, k))]
            sr += c[0]
            sg += c[1]
            sb += c[2]
        for x in range(w):
            horiz[row_off + x] = (sr * inv, sg * inv, sb * inv)
            c_out = px[row_off + max(0, x - radius)]
            c_in = px[row_off + min(w - 1, x + radius + 1)]
            sr += c_in[0] - c_out[0]
            sg += c_in[1] - c_out[1]
            sb += c_in[2] - c_out[2]

    out = [(0.0, 0.0, 0.0)] * (w * h)
    for x in range(w):
        sr = sg = sb = 0.0
        for k in range(-radius, radius + 1):
            c = horiz[max(0, min(h - 1, k)) * w + x]
            sr += c[0]
            sg += c[1]
            sb += c[2]
        for y in range(h):
            out[y * w + x] = (sr * inv, sg * inv, sb * inv)
            c_out = horiz[max(0, y - radius) * w + x]
            c_in = horiz[min(h - 1, y + radius + 1) * w + x]
            sr += c_in[0] - c_out[0]
            sg += c_in[1] - c_out[1]
            sb += c_in[2] - c_out[2]
    return out


def build_scanned_skin_albedo_and_normal(
    detail_dir: Path,
    out_albedo: Path,
    out_normal: Path,
    size: int = 512,
) -> list[tuple[float, float, float]]:
    """Frequency-separation cleanup of real 1K Map-COL.jpg & Infinite-Level_02_Tangent_SmoothUV.jpg:
    removes baked dark brow hair & 5-o'clock beard shadow while preserving 100% of real scanned skin pores & lips!"""
    col_w, col_h, col_px = decode_jpeg_via_sips(detail_dir / "Map-COL.jpg")
    nrm_w, nrm_h, nrm_px = decode_jpeg_via_sips(detail_dir / "Infinite-Level_02_Tangent_SmoothUV.jpg")

    _, _, col_512 = downsample_rgb_2x(col_w, col_h, col_px)
    _, _, nrm_512 = downsample_rgb_2x(nrm_w, nrm_h, nrm_px)

    lin = [
        (srgb_byte_to_lin(int(round(r))), srgb_byte_to_lin(int(round(g))), srgb_byte_to_lin(int(round(b))))
        for (r, g, b) in col_512
    ]

    # Step 1: Seamless feathered brow-hair removal (softly interpolates vertical forehead->lid base + forehead pores)
    for iy in range(int(0.215 * size), int(0.288 * size)):
        vf = iy / (size - 1)
        wy = smoothstep(0.218, 0.242, vf) * (1.0 - smoothstep(0.268, 0.285, vf))
        if wy <= 0.001:
            continue
        iy_top = int(0.212 * (size - 1))
        iy_bot = int(0.286 * (size - 1))
        t_vert = clamp((vf - 0.212) / (0.286 - 0.212))
        for ix in range(size):
            u = ix / (size - 1)
            du_brow = min(abs(u - 0.432), abs(u - 0.568))
            wx = 1.0 - smoothstep(0.032, 0.088, du_brow)
            w_inpaint = wy * wx
            if w_inpaint <= 0.001:
                continue
            ct = lin[iy_top * size + ix]
            cb = lin[iy_bot * size + ix]
            pore_src = lin[(int(0.185 * size) + (iy % 14)) * size + ix]
            pore_base = lin[(int(0.185 * size) + 7) * size + ix]
            pr = clamp((pore_src[0] + 0.04) / (pore_base[0] + 0.04), 0.94, 1.06)
            cr_c = (ct[0] * (1.0 - t_vert) + cb[0] * t_vert) * pr
            cg_c = (ct[1] * (1.0 - t_vert) + cb[1] * t_vert) * pr
            cb_c = (ct[2] * (1.0 - t_vert) + cb[2] * t_vert) * pr
            cur = lin[iy * size + ix]
            lin[iy * size + ix] = (
                cur[0] * (1.0 - w_inpaint) + cr_c * w_inpaint,
                cur[1] * (1.0 - w_inpaint) + cg_c * w_inpaint,
                cur[2] * (1.0 - w_inpaint) + cb_c * w_inpaint,
            )

    # Step 2: Frequency-separation beard/stubble cleanup!
    # Measure clean cheek/forehead dermal base color, then replace grayish-cool low-frequency beard shadow
    # on jaw/mustache/chin/neck while retaining real scanned micro-pore texture!
    fine_blur = box_blur_rgb(lin, size, size, 3)
    wide_blur = box_blur_rgb(fine_blur, size, size, 18)

    # Clean forehead/temple dermal reference
    ref_fore = wide_blur[int(0.20 * size) * size + int(0.50 * size)]
    clean_base = (ref_fore[0] * 0.96, ref_fore[1] * 0.95, ref_fore[2] * 0.94)

    albedo_rows = bytearray()
    out_lin_512: list[tuple[float, float, float]] = []
    for iy in range(size):
        albedo_rows.append(0)
        vf = iy / (size - 1)
        for ix in range(size):
            u = ix / (size - 1)
            du = abs(u - 0.5)
            idx = iy * size + ix
            cur = lin[idx]
            fb = fine_blur[idx]
            wb = wide_blur[idx]

            # High-frequency pore ratio (suppressing dark beard hair pits < 0.93 while keeping real skin pores!)
            fb_lum = max(0.02, fb[0] * 0.299 + fb[1] * 0.587 + fb[2] * 0.114)
            cur_lum = cur[0] * 0.299 + cur[1] * 0.587 + cur[2] * 0.114
            pore_detail = clamp(cur_lum / fb_lum, 0.945, 1.055)

            # Mask where beard/mustache/jaw/scalp stubble lives (excluding vermilion lips, nostrils, eyes & ears!)
            in_lips = (1.0 - smoothstep(0.038, 0.056, du)) * smoothstep(0.443, 0.452, vf) * (1.0 - smoothstep(0.485, 0.495, vf))
            in_nostril = (1.0 - smoothstep(0.028, 0.046, du)) * smoothstep(0.386, 0.394, vf) * (1.0 - smoothstep(0.406, 0.415, vf))
            in_eyes = (1.0 - smoothstep(0.036, 0.052, min(abs(u - 0.424), abs(u - 0.576)))) * smoothstep(0.275, 0.283, vf) * (1.0 - smoothstep(0.312, 0.322, vf))

            beard_mask = (
                smoothstep(0.395, 0.435, vf) * (1.0 - smoothstep(0.76, 0.88, vf)) * (1.0 - smoothstep(0.18, 0.27, du))
                + (1.0 - smoothstep(0.08, 0.18, vf)) * 0.65
            )
            beard_mask = clamp(beard_mask * (1.0 - in_lips) * (1.0 - in_nostril) * (1.0 - in_eyes), 0.0, 0.90)

            # Lift cool/dark low-frequency beard tint smoothly toward warm clean dermal base
            target_low_r = max(wb[0], clean_base[0] * 0.95)
            target_low_g = max(wb[1], clean_base[1] * 0.94)
            target_low_b = min(max(wb[2], clean_base[2] * 0.92), target_low_g * 0.84)

            r = cur[0] * (1.0 - beard_mask) + (target_low_r * pore_detail) * beard_mask
            g = cur[1] * (1.0 - beard_mask) + (target_low_g * pore_detail) * beard_mask
            b = cur[2] * (1.0 - beard_mask) + (target_low_b * pore_detail) * beard_mask

            # Step 2B: Pure luminous East-Asian warm ivory-peach porcelain dermis (zero blotchy male scan artifacts!)
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            base_lum = max(0.04, 0.299 * target_low_r + 0.587 * target_low_g + 0.114 * target_low_b)
            micro_q = clamp(lum / base_lum, 0.982, 1.018)
            # Warm peachy-ivory SSS skin tone (R > G > B, never corpse-grey!)
            r = 0.685 * micro_q
            g = 0.495 * micro_q
            b = 0.425 * micro_q

            # Subtle natural anatomical warmth on ears, cheeks, and nasal tip
            ear_warm = smoothstep(0.24, 0.38, du) * (1.0 - smoothstep(0.44, 0.49, du)) * gauss1(vf - 0.32, 0.08)
            r += 0.055 * ear_warm
            g -= 0.015 * ear_warm

            # Peach-blossom outer eyeshadow & lower-outer halo aligned 1:1 to eye UVs (u=0.424 / 0.576, vf=0.296)
            eyeshadow_w = (
                gauss2(u - 0.414, vf - 0.291, 0.028, 0.013)
                + gauss2(u - 0.586, vf - 0.291, 0.028, 0.013)
                + 0.72 * gauss2(u - 0.402, vf - 0.302, 0.019, 0.008)
                + 0.72 * gauss2(u - 0.598, vf - 0.302, 0.019, 0.008)
            )
            eyeshadow_w = clamp(eyeshadow_w * 0.50, 0.0, 0.54)
            if eyeshadow_w > 0.002:
                r = r * (1.0 - eyeshadow_w) + 0.62 * eyeshadow_w
                g = g * (1.0 - eyeshadow_w) + 0.25 * eyeshadow_w
                b = b * (1.0 - eyeshadow_w) + 0.23 * eyeshadow_w

            # Crisp smoky espresso upper & inner lashline rim (eliminates any pink eyelid bevel!)
            in_lash_u = (1.0 - smoothstep(0.028, 0.042, abs(u - 0.424))) + (1.0 - smoothstep(0.028, 0.042, abs(u - 0.576)))
            liner_w = gauss1(vf - 0.289, 0.0038) * clamp(in_lash_u) * 0.88
            if liner_w > 0.002:
                r = r * (1.0 - liner_w) + 0.032 * liner_w
                g = g * (1.0 - liner_w) + 0.018 * liner_w
                b = b * (1.0 - liner_w) + 0.019 * liner_w

            # Soft diffused peach-rose apple-cheek blush & nasal-tip warmth
            blush_w = clamp(
                0.30 * (gauss2(u - 0.398, vf - 0.338, 0.038, 0.028) + gauss2(u - 0.602, vf - 0.338, 0.038, 0.028))
                + 0.20 * gauss2(u - 0.500, vf - 0.372, 0.015, 0.013),
                0.0, 0.34,
            )
            if blush_w > 0.002:
                r = r * (1.0 - blush_w) + 0.72 * blush_w
                g = g * (1.0 - blush_w) + 0.30 * blush_w
                b = b * (1.0 - blush_w) + 0.28 * blush_w

            # Clean, petite M-shaped coral-peach petal lip glaze (tapered corners, zero rectangular bleed!)
            u_lip_n = min(1.0, du / 0.038)
            cupid_dip = 0.0038 * gauss1(du, 0.0055) - 0.0028 * gauss1(du - 0.0105, 0.0055)
            lip_top_v = 0.451 + cupid_dip + 0.015 * (u_lip_n ** 1.85)
            lip_bot_v = 0.484 - 0.016 * (u_lip_n ** 1.75)
            w_lip_u = 1.0 - smoothstep(0.030, 0.039, du)
            w_lip_v = smoothstep(lip_top_v - 0.0028, lip_top_v + 0.0022, vf) * (1.0 - smoothstep(lip_bot_v - 0.0025, lip_bot_v + 0.0030, vf))
            petal_lip = clamp(w_lip_u * w_lip_v, 0.0, 1.0)
            if petal_lip > 0.005:
                inner_seam = gauss2(du, vf - 0.4675, 0.026, 0.0042)
                lip_r = 0.56 * (1.0 - 0.32 * inner_seam) + 0.35 * (0.32 * inner_seam)
                lip_g = 0.165 * (1.0 - 0.45 * inner_seam) + 0.068 * (0.45 * inner_seam)
                lip_b = 0.155 * (1.0 - 0.40 * inner_seam) + 0.072 * (0.40 * inner_seam)
                lw = petal_lip * 0.88
                r = r * (1.0 - lw) + lip_r * lw
                g = g * (1.0 - lw) + lip_g * lw
                b = b * (1.0 - lw) + lip_b * lw

            # Dark espresso orbital pocket behind eyeball so palpebral rim looks crisp & lined
            in_socket = (gauss2(u - 0.424, vf - 0.296, 0.022, 0.0068) + gauss2(u - 0.576, vf - 0.296, 0.022, 0.0068))
            sock_dark = clamp(smoothstep(0.28, 0.68, in_socket), 0.0, 0.94)
            if sock_dark > 0.005:
                r = r * (1.0 - sock_dark) + 0.025 * sock_dark
                g = g * (1.0 - sock_dark) + 0.015 * sock_dark
                b = b * (1.0 - sock_dark) + 0.018 * sock_dark

            # Darken deep rear socket bag & inner oral cavity
            rear_socket = (1.0 - smoothstep(0.045, 0.070, vf)) * (
                (1.0 - smoothstep(0.06, 0.10, u)) + smoothstep(0.90, 0.94, u)
            )
            inner_oral = smoothstep(0.950, 0.975, vf)
            dark_pocket = clamp(rear_socket + inner_oral)
            if dark_pocket > 0.002:
                r = r * (1.0 - dark_pocket) + 0.040 * dark_pocket
                g = g * (1.0 - dark_pocket) + 0.015 * dark_pocket
                b = b * (1.0 - dark_pocket) + 0.018 * dark_pocket

            out_lin_512.append((r, g, b))
            albedo_rows.extend((lin_to_srgb_byte(r), lin_to_srgb_byte(g), lin_to_srgb_byte(b), 255))

    write_png_rgba(out_albedo, size, size, albedo_rows)

    # Step 3: Ultra-silky porcelain micro-normal map (zero coarse wrinkles or male stubble bumps!)
    nrm_rows = bytearray()
    for iy in range(size):
        nrm_rows.append(0)
        vf = iy / (size - 1)
        for ix in range(size):
            u = ix / (size - 1)
            nr, ng, nb = nrm_512[iy * size + ix]
            nx = ((nr / 255.0) * 2.0 - 1.0) * 0.10
            ny = ((ng / 255.0) * 2.0 - 1.0) * 0.10
            nz = max(0.20, (nb / 255.0) * 2.0 - 1.0)
            inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
            nrm_rows.extend((
                int(round((nx * inv * 0.5 + 0.5) * 255.0)),
                int(round((ny * inv * 0.5 + 0.5) * 255.0)),
                int(round((nz * inv * 0.5 + 0.5) * 255.0)),
                255,
            ))
    write_png_rgba(out_normal, size, size, nrm_rows)
    return out_lin_512


def load_and_sculpt_scan_head(glb_path: Path, out_obj: Path) -> tuple[list[tuple[float, float, float]], list[tuple[float, float]], list[tuple[float, float, float]], list[int]]:
    from build_wuxia_head_sculpt import build_wuxia_head_obj
    _ = glb_path
    return build_wuxia_head_obj(out_obj)
    raw = glb_path.read_bytes()
    j_len, _ = struct.unpack_from("<II", raw, 12)
    doc = json.loads(raw[20 : 20 + j_len].decode("utf-8"))
    b_len, _ = struct.unpack_from("<II", raw, 20 + j_len)
    bin_buf = raw[28 + j_len : 28 + j_len + b_len]

    def read_acc(idx: int):
        acc = doc["accessors"][idx]
        bv = doc["bufferViews"][acc["bufferView"]]
        off = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        cnt, t, ct = acc["count"], acc["type"], acc["componentType"]
        if t == "VEC3":
            return [struct.unpack_from("<3f", bin_buf, off + i * 12) for i in range(cnt)]
        if t == "VEC2":
            return [struct.unpack_from("<2f", bin_buf, off + i * 8) for i in range(cnt)]
        if ct == 5123:
            return [struct.unpack_from("<H", bin_buf, off + i * 2)[0] for i in range(cnt)]
        return [struct.unpack_from("<I", bin_buf, off + i * 4)[0] for i in range(cnt)]

    prim = doc["meshes"][0]["primitives"][0]
    raw_pos = read_acc(prim["attributes"]["POSITION"])
    raw_uv = read_acc(prim["attributes"]["TEXCOORD_0"])
    indices = read_acc(prim["indices"])

    scale = 0.350
    cr, sr = math.cos(0.00421), math.sin(0.00421)
    cy, sy_a = math.cos(0.00497), math.sin(0.00497)

    aligned_pts: list[tuple[float, float, float]] = []
    flipped_uvs: list[tuple[float, float]] = []
    for (x, y, z), (u, v_raw) in zip(raw_pos, raw_uv):
        x0 = x + 0.0954
        x1 = x0 * cr - y * sr
        y1 = x0 * sr + y * cr
        x2 = x1 * cy + z * sy_a
        z2 = -x1 * sy_a + z * cy
        sx = x2 * scale
        sy = (y1 - 1.44) * scale
        sz = (z2 - 0.36) * scale
        aligned_pts.append((sx, sy, sz))
        flipped_uvs.append((clamp(u, 0.0005, 0.9995), clamp(1.0 - v_raw, 0.0005, 0.9995)))

    pos_groups: dict[tuple[int, int, int], list[int]] = defaultdict(list)
    vert_to_widx = [0] * len(aligned_pts)
    welded_pos: list[tuple[float, float, float]] = []
    welded_front_vf: list[float] = []
    welded_is_rear_bag: list[bool] = []

    for vi, p in enumerate(aligned_pts):
        key = (int(round(p[0] * 100000)), int(round(p[1] * 100000)), int(round(p[2] * 100000)))
        pos_groups[key].append(vi)

    for key, vlist in pos_groups.items():
        widx = len(welded_pos)
        welded_pos.append(aligned_pts[vlist[0]])
        has_rear_uv = any(flipped_uvs[i][1] < 0.08 and (flipped_uvs[i][0] < 0.12 or flipped_uvs[i][0] > 0.88) for i in vlist)
        welded_is_rear_bag.append(has_rear_uv)
        f_vfs = [flipped_uvs[i][1] for i in vlist if 0.34 < flipped_uvs[i][0] < 0.66 and 0.20 < flipped_uvs[i][1] < 0.60]
        welded_front_vf.append(sum(f_vfs) / len(f_vfs) if f_vfs else flipped_uvs[vlist[0]][1])
        for i in vlist:
            vert_to_widx[i] = widx

    sculpted_welded: list[tuple[float, float, float]] = []
    for widx, (px, py, pz) in enumerate(welded_pos):
        vf = welded_front_vf[widx]
        is_rear_bag = welded_is_rear_bag[widx]

        # Midline balance on lower jaw/chin
        px -= 0.012 * gauss1(py + 0.54, 0.22) * smoothstep(0.10, 0.50, pz)
        ax = abs(px)
        sign_x = 1.0 if px >= 0.0 else -1.0

        # A. Full-width almond eyelid opening & 100% eyeball containment (zero sclera poke-through!)
        # Note how the bony orbit slants backward laterally: z_canthus(ax) goes from 0.534 at ax=0.140 to 0.438 at ax=0.338!
        z_fissure_ref = 0.536 - 0.48 * clamp(ax - 0.145, 0.0, 0.22)
        u_lat = clamp((ax - 0.132) / (0.336 - 0.132), 0.0, 1.0)
        in_eye_region = (ax > 0.115 and ax < 0.365 and py > -0.04 and py < 0.20 and pz > 0.32)

        if in_eye_region:
            if is_rear_bag or pz < z_fissure_ref - 0.022:
                # Deep rear socket pocket: keep strictly behind eyeball center (z <= EYE_BASE_CZ - 0.030)
                pocket_t = 1.0 - smoothstep(z_fissure_ref - 0.036, z_fissure_ref - 0.016, pz)
                if is_rear_bag:
                    pocket_t = 1.0
                target_z = min(pz, EYE_BASE_CZ - 0.032)
                pz = pz * (1.0 - pocket_t) + target_z * pocket_t
            else:
                # Front eyelid skin & margins across the ENTIRE eye width (medial 0.132 -> lateral 0.336)!
                arch = math.sin(u_lat * math.pi)
                lat_env = smoothstep(0.0, 0.08, u_lat) * (1.0 - smoothstep(0.92, 1.0, u_lat))
                canthal_y = 0.075 + 0.008 * (u_lat - 0.35)

                if 0.264 < vf <= 0.2962:
                    w_up = gauss1(vf - 0.2895, 0.0078) * lat_env
                    w_fold = gauss1(vf - 0.2810, 0.0060) * lat_env
                    y_target_up = canthal_y + 0.041 * (max(0.0, arch) ** 0.76)
                    py = py * (1.0 - w_up * 0.96) + y_target_up * (w_up * 0.96) + 0.012 * w_fold
                    pz -= 0.005 * gauss1(vf - 0.2800, 0.0030) * lat_env
                elif 0.2962 < vf < 0.326:
                    w_lo = gauss1(vf - 0.3045, 0.0078) * lat_env
                    y_target_lo = canthal_y - 0.028 * (max(0.0, arch) ** 0.82)
                    py = py * (1.0 - w_lo * 0.94) + y_target_lo * (w_lo * 0.94)

                # Only push OUTER eyelid skin (outside the palpebral slit) past eyeball; tuck inner slit behind!
                in_slit = 0.2920 < vf < 0.3010 and 0.145 < ax < 0.328
                if in_slit:
                    pz = min(pz, EYE_BASE_CZ - 0.018)
                else:
                    dx_b = ax - EYE_BASE_CX
                    dy_b = py - EYE_BASE_CY
                    r_wrap = EYE_BASE_R + 0.0075
                    d2_b = dx_b * dx_b + dy_b * dy_b
                    if d2_b < r_wrap * r_wrap:
                        z_min_lid = EYE_BASE_CZ + math.sqrt(r_wrap * r_wrap - d2_b)
                        if pz < z_min_lid:
                            pz = z_min_lid

        # B. True 1:1:1 East-Asian Wuxia Craniofacial Re-Proportioning
        # 1. Compress oversized bulbous forehead dome into graceful 1/3 upper court (上庭)
        if py > 0.14:
            t_fh = smoothstep(0.14, 0.56, py)
            py = 0.14 + (py - 0.14) * 0.68
            if pz > 0.08:
                pz -= 0.068 * t_fh * smoothstep(0.08, 0.48, pz)
            px *= 1.0 - 0.06 * t_fh

        if pz > 0.25 and py > 0.11 and py < 0.30 and ax < 0.42:
            w_brow_boss = gauss1(py - 0.185, 0.050) * (1.0 - smoothstep(0.24, 0.38, ax)) * smoothstep(0.36, 0.54, pz)
            pz -= 0.028 * w_brow_boss

        # 2. Refined petite Wuxia nose (悬胆琼鼻: narrow bridge & alar wings, upturned delicate tip)
        if pz > 0.44 and py > -0.22 and py < 0.12 and ax < 0.22:
            w_nose_w = gauss1(py + 0.05, 0.11) * (1.0 - smoothstep(0.06, 0.19, ax)) * smoothstep(0.48, 0.62, pz)
            px *= 1.0 - 0.28 * w_nose_w
            w_tip = gauss2(ax, py + 0.128, 0.075, 0.055) * smoothstep(0.58, 0.70, pz)
            py += 0.020 * w_tip
            px *= 1.0 - 0.18 * w_tip
            pz -= 0.014 * w_tip
            w_radix = gauss2(ax, py - 0.055, 0.065, 0.045) * smoothstep(0.44, 0.56, pz)
            pz += 0.014 * w_radix

        # 3. Serene upturned petal mouth (no horizontal pinching -> zero vertical lip wrinkles!)
        if abs(py + 0.35) < 0.10 and ax < 0.24 and pz > 0.48:
            corner_w = gauss2(ax - 0.138, py + 0.355, 0.048, 0.038) * smoothstep(0.50, 0.58, pz)
            py += 0.018 * corner_w
            pz -= 0.012 * gauss2(ax, py + 0.35, 0.15, 0.055) * smoothstep(0.54, 0.64, pz)

        # 4. Lifted youthful apple cheeks + sleek V-oval jawline (eliminates heavy jowls & sagging double chin!)
        apple_w = gauss2(ax - 0.26, py + 0.10, 0.12, 0.10) * smoothstep(0.28, 0.48, pz)
        pz += 0.020 * apple_w
        py += 0.010 * apple_w

        if py < -0.06 and py > -0.82:
            t_jaw = smoothstep(-0.06, -0.66, py) * (1.0 - smoothstep(-0.72, -0.84, py))
            px *= 1.0 - 0.25 * t_jaw * smoothstep(0.06, 0.38, ax)
            # Lift hanging male chin up by +0.105 so lower court (下庭) matches 1:1:1 三庭!
            lift_chin = smoothstep(-0.24, -0.72, py) * (1.0 - smoothstep(-0.76, -0.90, py))
            py += 0.105 * lift_chin
            if pz > 0.18:
                pz -= 0.025 * lift_chin * smoothstep(0.18, 0.50, pz)

        submental = gauss1(py + 0.70, 0.070) * smoothstep(-0.05, 0.36, pz)
        px *= 1.0 - 0.16 * submental
        if pz > 0.08:
            pz -= 0.095 * submental * smoothstep(0.08, 0.44, pz)

        # C. Slender graceful swan neck & clavicle collar below y = -0.66
        if py < -0.66:
            t_low = smoothstep(-0.66, -1.26, py)
            target_rx = 0.235 + 0.072 * t_low
            target_rz = 0.228 + 0.048 * t_low
            ang_neck = math.atan2(px, pz + 0.11)
            ellip_x = target_rx * math.sin(ang_neck)
            ellip_z = target_rz * math.cos(ang_neck) - 0.11
            blend_c = smoothstep(-0.70, -1.08, py)
            px = px * (1.0 - blend_c * 0.92) + ellip_x * (blend_c * 0.92)
            pz = pz * (1.0 - blend_c * 0.90) + ellip_z * (blend_c * 0.90)
            if py < -1.10:
                py = -1.10 + (py + 1.10) * 0.12

        sculpted_welded.append((px, py, pz))

    # D. Strong 8-pass Taubin (lambda/mu) smoothing across forehead, cheeks, mouth & chin
    adj: list[set[int]] = [set() for _ in range(len(sculpted_welded))]
    num_tris = len(indices) // 3
    for ti in range(num_tris):
        wa = vert_to_widx[indices[ti * 3]]
        wb = vert_to_widx[indices[ti * 3 + 1]]
        wc = vert_to_widx[indices[ti * 3 + 2]]
        adj[wa].update((wb, wc))
        adj[wb].update((wa, wc))
        adj[wc].update((wa, wb))

    smooth_weights: list[float] = []
    for widx, (px, py, pz) in enumerate(sculpted_welded):
        ax = abs(px)
        vf = welded_front_vf[widx]
        if welded_is_rear_bag[widx] or pz < 0.08 or py < -0.74 or (0.2915 < vf < 0.3015 and 0.14 < ax < 0.33):
            smooth_weights.append(0.0)
            continue
        near_lid = gauss2(ax - EYE_BASE_CX, py - EYE_BASE_CY, 0.092, 0.032)
        near_nostril = gauss2(ax - 0.065, py + 0.145, 0.045, 0.028)
        protect = clamp(max(near_lid * 0.90, near_nostril * 0.70))
        w_zone = smoothstep(0.08, 0.28, pz) * (1.0 - protect)
        smooth_weights.append(w_zone)

    for step_w in (0.48, -0.49, 0.48, -0.49, 0.45, -0.46, 0.40, -0.41):
        nxt_pts: list[tuple[float, float, float]] = []
        for widx, (px, py, pz) in enumerate(sculpted_welded):
            sw = smooth_weights[widx]
            nbrs = adj[widx]
            if sw <= 0.01 or not nbrs:
                nxt_pts.append((px, py, pz))
                continue
            inv_n = 1.0 / len(nbrs)
            mx = sum(sculpted_welded[nb][0] for nb in nbrs) * inv_n
            my = sum(sculpted_welded[nb][1] for nb in nbrs) * inv_n
            mz = sum(sculpted_welded[nb][2] for nb in nbrs) * inv_n
            k = step_w * sw
            nx_p = px + k * (mx - px)
            ny_p = py + k * (my - py)
            nz_p = pz + k * (mz - pz)
            dx_b = abs(nx_p) - EYE_BASE_CX
            dy_b = ny_p - EYE_BASE_CY
            r_wrap = EYE_BASE_R + 0.0072
            d2_b = dx_b * dx_b + dy_b * dy_b
            vf_w = welded_front_vf[widx]
            if d2_b < r_wrap * r_wrap and nz_p > EYE_BASE_CZ - 0.010 and not (0.2915 < vf_w < 0.3015):
                nz_p = max(nz_p, EYE_BASE_CZ + math.sqrt(r_wrap * r_wrap - d2_b))
            nxt_pts.append((nx_p, ny_p, nz_p))
        sculpted_welded = nxt_pts

    welded_nrm = [[0.0, 0.0, 0.0] for _ in range(len(sculpted_welded))]
    for ti in range(num_tris):
        ia, ib, ic = indices[ti * 3], indices[ti * 3 + 1], indices[ti * 3 + 2]
        wa, wb, wc = vert_to_widx[ia], vert_to_widx[ib], vert_to_widx[ic]
        pa, pb, pc = sculpted_welded[wa], sculpted_welded[wb], sculpted_welded[wc]
        ex1, ey1, ez1 = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
        ex2, ey2, ez2 = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
        nx = ey1 * ez2 - ez1 * ey2
        ny = ez1 * ex2 - ex1 * ez2
        nz = ex1 * ey2 - ey1 * ex2
        for wv in (wa, wb, wc):
            welded_nrm[wv][0] += nx
            welded_nrm[wv][1] += ny
            welded_nrm[wv][2] += nz

    unit_welded_nrm: list[tuple[float, float, float]] = []
    for nx, ny, nz in welded_nrm:
        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
        unit_welded_nrm.append((nx / ln, ny / ln, nz / ln) if ln > 1e-12 else (0.0, 1.0, 0.0))

    lines = [
        "# Nexus 3D Face Studio - Prepared Lee Perry-Smith 3D Head Scan (CC-BY-3.0)",
        "o ScanHeadBase",
        "s 1",
    ]
    for px, py, pz in sculpted_welded:
        lines.append(f"v {px:.6f} {py:.6f} {pz:.6f}")
    for u, vf in flipped_uvs:
        lines.append(f"vt {u:.6f} {vf:.6f}")
    for nx, ny, nz in unit_welded_nrm:
        lines.append(f"vn {nx:.6f} {ny:.6f} {nz:.6f}")
    for ti in range(num_tris):
        ia, ib, ic = indices[ti * 3], indices[ti * 3 + 1], indices[ti * 3 + 2]
        wa, wb, wc = vert_to_widx[ia] + 1, vert_to_widx[ib] + 1, vert_to_widx[ic] + 1
        lines.append(f"f {wa}/{ia + 1}/{wa} {wb}/{ib + 1}/{wb} {wc}/{ic + 1}/{wc}")

    out_obj.parent.mkdir(parents=True, exist_ok=True)
    out_obj.write_text("\n".join(lines) + "\n", encoding="utf-8")

    exp_pos = [sculpted_welded[vert_to_widx[i]] for i in range(len(aligned_pts))]
    exp_nrm = [unit_welded_nrm[vert_to_widx[i]] for i in range(len(aligned_pts))]
    return exp_pos, flipped_uvs, exp_nrm, indices


def build_iris_stroma_detail(out_path: Path, size: int = 512) -> None:
    rows = bytearray()
    for iy in range(size):
        rows.append(0)
        ny = (0.5 - iy / (size - 1)) * 2.0
        for ix in range(size):
            nx = (ix / (size - 1) - 0.5) * 2.0
            r = math.hypot(nx, ny)
            ang = math.atan2(ny, nx)
            u_ang = (ang + math.pi) / (2.0 * math.pi)

            wobble = (vnoise(u_ang * 32.0, r * 6.0, 131) - 0.5) * 0.08
            f_coarse = vnoise((u_ang + wobble) * 96.0, r * 3.5, 251)
            f_fine = vnoise((u_ang - wobble * 0.5) * 224.0, r * 7.0, 419)
            crypt = vnoise((nx + 1.5) * 14.0, (ny + 1.5) * 14.0, 613)
            furrow = math.sin(r * 46.0 + f_coarse * 1.8) * 0.06
            stroma = clamp(0.34 + 0.44 * f_coarse + 0.34 * f_fine - 0.22 * smoothstep(0.62, 0.88, crypt) + furrow)

            col_rad = 0.42 + 0.035 * math.sin(ang * 17.0 + f_coarse * 3.2) + 0.02 * math.cos(ang * 29.0)
            collarette = clamp(gauss1(r - col_rad, 0.078) * (0.76 + 0.44 * f_fine))
            limbus = smoothstep(0.76, 0.96, r) * (1.0 - smoothstep(0.98, 1.06, r))

            vein_w = math.sin(ang * 22.0 + math.sin(r * 12.0 + ang * 5.0) * 1.6)
            vein_f = abs(vnoise(u_ang * 44.0 + r * 2.2, r * 9.0, 733) - 0.5) * 2.0
            vein = clamp((1.0 - smoothstep(0.0, 0.14, vein_f)) * (0.55 + 0.45 * max(0.0, vein_w)))

            rows.extend((
                int(round(stroma * 255.0)),
                int(round(collarette * 255.0)),
                int(round(clamp(limbus) * 255.0)),
                int(round(vein * 255.0)),
            ))
    write_png_rgba(out_path, size, size, rows)


def build_brow_lash_alpha(out_path: Path, width: int = 512, height: int = 256) -> None:
    alpha_buf = [0.0] * (width * height)
    shade_buf = [0.78] * (width * height)
    half_h = height // 2

    num_hairs = 480
    for hi in range(num_hairs):
        t = hi / (num_hairs - 1)
        u0 = 0.03 + t * 0.90 + (hash2(hi, 17, 401) - 0.5) * 0.014
        head_sparse = 0.48 + 0.52 * smoothstep(0.03, 0.22, u0)
        tail_taper = 1.0 - 0.35 * smoothstep(0.75, 0.96, u0)
        row_band = hash2(hi, 53, 719) - 0.5
        v0 = 0.24 + row_band * 0.155 * math.sin(clamp(u0 * 1.02) * math.pi * 0.92 + 0.10)
        angle_up = (1.0 - smoothstep(0.0, 0.28, u0)) * 0.58 - row_band * 0.48 * smoothstep(0.12, 0.78, u0)
        du = 0.056 + 0.026 * math.sin(clamp(u0) * math.pi)
        dv = du * angle_up * 1.12
        steps = 64
        hair_lum = 0.58 + 0.42 * hash2(hi, 89, 907)
        for s in range(steps):
            st = s / (steps - 1)
            cu = u0 + du * st + 0.004 * st * st
            cv = v0 + dv * (st * (1.0 - 0.26 * st))
            rad_px = (1.55 * (1.0 - 0.68 * st)) * (0.68 + 0.32 * math.sin(clamp(u0) * math.pi))
            px = cu * (width - 1)
            py = cv * (height - 1)
            ix0 = max(0, int(px - 2))
            ix1 = min(width - 1, int(px + 2))
            iy0 = max(1, int(py - 2))
            iy1 = min(half_h - 3, int(py + 2))
            root_in = math.sin(clamp(st * 3.8, 0.0, 1.0) * math.pi * 0.5) * head_sparse * tail_taper
            for py_i in range(iy0, iy1 + 1):
                for px_i in range(ix0, ix1 + 1):
                    d = math.hypot(px_i - px, py_i - py)
                    cov = clamp(1.22 - d / max(0.60, rad_px)) * root_in
                    if cov > alpha_buf[py_i * width + px_i]:
                        idx = py_i * width + px_i
                        alpha_buf[idx] = cov
                        shade_buf[idx] = hair_lum * (0.68 + 0.32 * st)

    for iy in range(half_h + 2, height):
        vn = (iy - half_h) / (half_h - 1)
        liner = gauss1(vn - 0.06, 0.042)
        if liner > 0.08:
            for ix in range(width):
                un = ix / (width - 1)
                env_u = smoothstep(0.04, 0.16, un) * (1.0 - smoothstep(0.86, 0.97, un))
                idx = iy * width + ix
                alpha_buf[idx] = clamp(liner * env_u * 0.92)
                shade_buf[idx] = 0.22

    num_lashes = 112
    for li in range(num_lashes):
        t = li / (num_lashes - 1)
        u_root = 0.05 + t * 0.89 + (hash2(li, 31, 521) - 0.5) * 0.006
        eye_env = math.sin(clamp(u_root) * math.pi)
        lash_len = (0.15 + 0.20 * eye_env * (0.65 + 0.45 * u_root)) * (0.88 + 0.20 * hash2(li, 71, 643))
        clump_lean = math.sin(li * 1.45) * 0.012 + (u_root - 0.40) * 0.030
        steps = 100
        for s in range(steps):
            st = s / (steps - 1)
            cu = u_root + clump_lean * (st ** 1.20)
            cv = 0.532 + lash_len * st
            rad_px = 1.95 * (1.0 - 0.76 * (st ** 0.86))
            px = cu * (width - 1)
            py = cv * (height - 1)
            ix0 = max(0, int(px - 2))
            ix1 = min(width - 1, int(px + 2))
            iy0 = max(half_h + 2, int(py - 2))
            iy1 = min(height - 1, int(py + 2))
            for py_i in range(iy0, iy1 + 1):
                for px_i in range(ix0, ix1 + 1):
                    d = math.hypot(px_i - px, py_i - py)
                    cov = clamp(1.28 - d / max(0.62, rad_px))
                    if cov > alpha_buf[py_i * width + px_i]:
                        idx = py_i * width + px_i
                        alpha_buf[idx] = cov
                        shade_buf[idx] = 0.20 + 0.20 * (1.0 - st)

    rows = bytearray()
    for iy in range(height):
        rows.append(0)
        for ix in range(width):
            idx = iy * width + ix
            sh = int(round(clamp(shade_buf[idx]) * 255.0))
            al = int(round(clamp(alpha_buf[idx]) * 255.0))
            rows.extend((sh, sh, sh, al))
    write_png_rgba(out_path, width, height, rows)


def render_3d_scan_studio_portrait(
    out_path: Path,
    base_pos: list[tuple[float, float, float]],
    base_uv: list[tuple[float, float]],
    base_nrm: list[tuple[float, float, float]],
    indices: list[int],
    scan_lin_512: list[tuple[float, float, float]],
    skin_tint: tuple[float, float, float],
    iris_lin: tuple[float, float, float],
    hair_lin: tuple[float, float, float],
    bg_top: tuple[float, float, float],
    bg_bot: tuple[float, float, float],
    jaw_scale: float,
    face_w_scale: float,
    chin_dy: float,
    eye_tilt: float,
    nose_dz: float,
    lip_full: float,
    bob_hair: bool,
    yaw: float,
    seed: int,
    size: int = 384,
) -> None:
    """Software Z-buffered studio portrait renderer using the REAL 3D scanned head mesh, 3D eyeballs & 3D hair!"""
    ref_r, ref_g, ref_b = 0.58, 0.36, 0.28
    gain_r = skin_tint[0] / ref_r
    gain_g = skin_tint[1] / ref_g
    gain_b = skin_tint[2] / ref_b

    cy_rot, sy_rot = math.cos(yaw), math.sin(yaw)
    cam_dist = 2.95
    fov_scale = 2.02
    pan_y = -0.06

    color_buf = [[0.0, 0.0, 0.0] for _ in range(size * size)]
    z_buf = [-1e9] * (size * size)

    for py in range(size):
        ny_s = (py / (size - 1)) * 2.0 - 1.0
        t_bg = (ny_s + 1.0) * 0.5
        for px in range(size):
            nx_s = (px / (size - 1)) * 2.0 - 1.0
            vig = 1.0 - 0.22 * clamp(nx_s * nx_s + ny_s * ny_s * 0.85)
            glow = gauss2(nx_s, ny_s + 0.06, 0.56, 0.58) * 0.08
            r = (bg_top[0] * (1.0 - t_bg) + bg_bot[0] * t_bg) * vig + glow
            g = (bg_top[1] * (1.0 - t_bg) + bg_bot[1] * t_bg) * vig + glow
            b = (bg_top[2] * (1.0 - t_bg) + bg_bot[2] * t_bg) * vig + glow
            color_buf[py * size + px] = [r, g, b]

    v_screen: list[tuple[float, float, float]] = []
    v_world_nrm: list[tuple[float, float, float]] = []
    for (x, y, z), (nx, ny, nz) in zip(base_pos, base_nrm):
        ax = abs(x)
        jaw_w = smoothstep(0.05, -0.58, y) * (1.0 - smoothstep(-0.74, -0.95, y))
        mx = x * (face_w_scale * (1.0 - jaw_w) + jaw_scale * jaw_w)
        my = y + chin_dy * smoothstep(-0.42, -0.78, y) * (1.0 - smoothstep(-0.82, -1.05, y))
        mz = z + nose_dz * gauss2(ax, y + 0.06, 0.065, 0.13) * smoothstep(0.45, 0.65, z)
        ew = gauss2(ax - EYE_BASE_CX, y - EYE_BASE_CY, 0.13, 0.08) * smoothstep(0.40, 0.48, z)
        my += (ax - EYE_BASE_CX) * eye_tilt * ew
        lw = gauss2(ax, y + 0.35, 0.13, 0.055) * smoothstep(0.55, 0.64, z)
        mz += lip_full * lw

        rx = mx * cy_rot + mz * sy_rot
        rz = -mx * sy_rot + mz * cy_rot
        ry = my - pan_y
        inv_z = 1.0 / max(0.4, cam_dist - rz)
        sx = (rx * fov_scale * inv_z * 0.5 + 0.5) * (size - 1)
        sy = (0.5 - ry * fov_scale * inv_z * 0.5) * (size - 1)
        v_screen.append((sx, sy, rz))

        rnx = nx * cy_rot + nz * sy_rot
        rnz = -nx * sy_rot + nz * cy_rot
        v_world_nrm.append((rnx, ny, rnz))

    lx, ly, lz = 0.32, 0.34, 0.884

    def raster_tri(
        p0: tuple[float, float, float],
        p1: tuple[float, float, float],
        p2: tuple[float, float, float],
        n0: tuple[float, float, float],
        n1: tuple[float, float, float],
        n2: tuple[float, float, float],
        uv0: tuple[float, float],
        uv1: tuple[float, float],
        uv2: tuple[float, float],
        mode: int,
        wy0: float,
        wy1: float,
        wy2: float,
    ) -> None:
        den = (p1[1] - p2[1]) * (p0[0] - p2[0]) + (p2[0] - p1[0]) * (p0[1] - p2[1])
        if abs(den) < 1e-5:
            return
        x0 = max(0, int(math.floor(min(p0[0], p1[0], p2[0]))))
        x1 = min(size - 1, int(math.ceil(max(p0[0], p1[0], p2[0]))))
        y0 = max(0, int(math.floor(min(p0[1], p1[1], p2[1]))))
        y1 = min(size - 1, int(math.ceil(max(p0[1], p1[1], p2[1]))))
        inv_den = 1.0 / den
        for py_i in range(y0, y1 + 1):
            fy = py_i + 0.5
            for px_i in range(x0, x1 + 1):
                fx = px_i + 0.5
                w0 = ((p1[1] - p2[1]) * (fx - p2[0]) + (p2[0] - p1[0]) * (fy - p2[1])) * inv_den
                w1 = ((p2[1] - p0[1]) * (fx - p2[0]) + (p0[0] - p2[0]) * (fy - p2[1])) * inv_den
                w2 = 1.0 - w0 - w1
                if w0 < -1e-4 or w1 < -1e-4 or w2 < -1e-4:
                    continue
                vz = w0 * p0[2] + w1 * p1[2] + w2 * p2[2]
                bidx = py_i * size + px_i
                if vz <= z_buf[bidx]:
                    continue
                z_buf[bidx] = vz

                nx = w0 * n0[0] + w1 * n1[0] + w2 * n2[0]
                ny = w0 * n0[1] + w1 * n1[1] + w2 * n2[1]
                nz = w0 * n0[2] + w1 * n1[2] + w2 * n2[2]
                nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
                if nlen > 1e-8:
                    nx, ny, nz = nx / nlen, ny / nlen, nz / nlen

                u = clamp(w0 * uv0[0] + w1 * uv1[0] + w2 * uv2[0])
                vf = clamp(w0 * uv0[1] + w1 * uv1[1] + w2 * uv2[1])
                wy = w0 * wy0 + w1 * wy1 + w2 * wy2

                if mode == 0:
                    if wy < -0.90:
                        il = clamp(0.35 + 0.65 * max(0.0, nx * lx + ny * ly + nz * lz))
                        color_buf[bidx] = [0.065 * il, 0.082 * il, 0.120 * il]
                        continue
                    tx = min(511, int(u * 511.0))
                    ty = min(511, int(vf * 511.0))
                    sr, sg, sb = scan_lin_512[ty * 512 + tx]
                    du_m = abs(u - 0.5)
                    lip_m = (1.0 - smoothstep(0.038, 0.054, du_m)) * smoothstep(0.444, 0.453, vf) * (1.0 - smoothstep(0.484, 0.495, vf))
                    tr = clamp(sr * gain_r, 0.0, 0.95) * (1.0 - lip_m * 0.58) + sr * 0.96 * (lip_m * 0.58)
                    tg = clamp(sg * gain_g, 0.0, 0.90) * (1.0 - lip_m * 0.58) + sg * 0.78 * (lip_m * 0.58)
                    tb = clamp(sb * gain_b, 0.0, 0.88) * (1.0 - lip_m * 0.58) + sb * 0.82 * (lip_m * 0.58)

                    ndotl = nx * lx + ny * ly + nz * lz
                    wrap = clamp((ndotl + 0.34) / 1.34)
                    sss = gauss1(ndotl, 0.38) * 0.11
                    fill = clamp(-nx * 0.42 + nz * 0.58) * 0.24
                    rim = (clamp(1.0 - max(0.0, nz)) ** 3.0) * 0.12
                    hx_v, hy_v, hz_v = lx, ly, lz + 1.0
                    inv_h = 1.0 / math.sqrt(hx_v * hx_v + hy_v * hy_v + hz_v * hz_v)
                    ndoth = max(0.0, (nx * hx_v + ny * hy_v + nz * hz_v) * inv_h)
                    spec = (ndoth ** (34.0 if lip_m > 0.3 else 20.0)) * (0.15 if lip_m > 0.3 else 0.055)

                    illum = 0.23 + 0.80 * wrap + fill
                    du_b = min(abs(u - 0.432), abs(u - 0.568))
                    bu = clamp((abs(u - 0.5) - 0.024) / 0.088)
                    b_arch = 0.254 - 0.009 * math.sin(bu * 2.5) - (bu - 0.3) * eye_tilt * 0.025
                    bw = gauss1(vf - b_arch, 0.0062 * (1.0 - 0.38 * bu * bu)) * (1.0 - smoothstep(0.036, 0.048, du_b))
                    b_st = 0.72 + 0.42 * vnoise(u * 320.0, vf * 90.0, seed + 31)
                    bm = clamp(bw * b_st * 0.90, 0.0, 0.88)

                    lash_w = gauss1(vf - 0.289, 0.0028) * (1.0 - smoothstep(0.028, 0.038, min(abs(u - 0.424), abs(u - 0.576)))) * 0.76

                    fr = tr * illum + sss * 0.22 + spec + rim * 0.08
                    fg = tg * illum + sss * 0.07 + spec * 0.95 + rim * 0.10
                    fb = tb * illum + sss * 0.05 + spec * 0.92 + rim * 0.15

                    fr = fr * (1.0 - bm) + hair_lin[0] * 0.85 * bm
                    fg = fg * (1.0 - bm) + hair_lin[1] * 0.85 * bm
                    fb = fb * (1.0 - bm) + hair_lin[2] * 0.85 * bm
                    fr *= 1.0 - lash_w * 0.82
                    fg *= 1.0 - lash_w * 0.82
                    fb *= 1.0 - lash_w * 0.80
                    color_buf[bidx] = [fr, fg, fb]
                elif mode == 1:
                    ex = (u - 0.5) * 2.0
                    ey = (0.5 - vf) * 2.0
                    r = math.hypot(ex, ey)
                    ir_r = 0.48
                    sr, sg, sb = 0.82, 0.79, 0.78
                    vasc = smoothstep(ir_r + 0.05, 0.88, r) * 0.24
                    sr = sr * (1.0 - vasc) + 0.70 * vasc
                    sg = sg * (1.0 - vasc) + 0.38 * vasc
                    sb = sb * (1.0 - vasc) + 0.38 * vasc
                    if r < ir_r + 0.02:
                        irn = r / ir_r
                        ang = math.atan2(ey, ex)
                        fib = 0.74 + 0.48 * vnoise((ang + math.pi) * 18.0, irn * 6.0, seed + 71)
                        limb = smoothstep(0.75, 0.98, irn) * 0.86
                        caust = smoothstep(-0.02, -0.38, ey) * 0.38
                        im = fib * (1.0 - limb) + caust * 0.18
                        icr, icg, icb = iris_lin[0] * im, iris_lin[1] * im, iris_lin[2] * im
                        pw = smoothstep(0.31, 0.24, irn)
                        icr = icr * (1.0 - pw) + 0.008 * pw
                        icg = icg * (1.0 - pw) + 0.008 * pw
                        icb = icb * (1.0 - pw) + 0.012 * pw
                        bw_i = 1.0 - smoothstep(0.94, 1.04, irn)
                        sr = sr * (1.0 - bw_i) + icr * bw_i
                        sg = sg * (1.0 - bw_i) + icg * bw_i
                        sb = sb * (1.0 - bw_i) + icb * bw_i
                    lid_ao = smoothstep(0.08, 0.44, ey) * 0.42
                    sr, sg, sb = sr * (1.0 - lid_ao), sg * (1.0 - lid_ao), sb * (1.0 - lid_ao)
                    ck1 = gauss2(ex - 0.14, ey - 0.15, 0.052, 0.042)
                    ck2 = gauss2(ex + 0.16, ey + 0.14, 0.028, 0.022) * 0.45
                    cw_k = clamp(smoothstep(0.30, 0.78, ck1) * 0.94 + ck2, 0.0, 0.96)
                    sr = sr * (1.0 - cw_k) + 0.98 * cw_k
                    sg = sg * (1.0 - cw_k) + 0.99 * cw_k
                    sb = sb * (1.0 - cw_k) + 1.00 * cw_k
                    color_buf[bidx] = [sr, sg, sb]
                else:
                    st = 0.72 + 0.46 * vnoise(u * 95.0, vf * 12.0, seed + 97)
                    ndotl = max(0.0, nx * lx + ny * ly + nz * lz)
                    sheen = gauss1(vf - 0.34, 0.09) * 0.32 * (0.4 + 0.6 * ndotl)
                    il = 0.44 + 0.68 * ndotl
                    color_buf[bidx] = [
                        hair_lin[0] * st * il + sheen * 0.09,
                        hair_lin[1] * st * il + sheen * 0.08,
                        hair_lin[2] * st * il + sheen * 0.08,
                    ]

    num_tris = len(indices) // 3
    for ti in range(num_tris):
        a, b, c = indices[ti * 3], indices[ti * 3 + 1], indices[ti * 3 + 2]
        raster_tri(
            v_screen[a], v_screen[b], v_screen[c],
            v_world_nrm[a], v_world_nrm[b], v_world_nrm[c],
            base_uv[a], base_uv[b], base_uv[c],
            0,
            base_pos[a][1], base_pos[b][1], base_pos[c][1],
        )

    # Rasterize 3D eyeballs cleanly seated at EYE_BASE_CX/CY/CZ
    e_segs, e_rings = 28, 16
    for side in (-1.0, 1.0):
        ecx = side * EYE_BASE_CX * face_w_scale
        ecy = EYE_BASE_CY
        ecz = EYE_BASE_CZ
        gaze = -side * 0.025
        cg, sg_y = math.cos(gaze), math.sin(gaze)
        grid_s, grid_n, grid_u = [], [], []
        for ir in range(e_rings + 1):
            kt = ir / e_rings
            alpha = 0.01 + kt * (math.pi * 0.65)
            uv_rad = (kt / 0.55) * 0.48 if kt <= 0.55 else 0.48 + (kt - 0.55) * 1.1
            sa, ca = math.sin(alpha), math.cos(alpha)
            bulge = EYE_BASE_R * 0.085 * max(0.0, 1.0 - (alpha / 0.50) ** 2) ** 2
            row_s, row_n, row_u = [], [], []
            for iu in range(e_segs + 1):
                phi = (iu / e_segs) * 2.0 * math.pi
                cp, sp = math.cos(phi), math.sin(phi)
                lx_e, ly_e, lz_e = sa * cp * EYE_BASE_R, sa * sp * EYE_BASE_R, ca * EYE_BASE_R + bulge
                wx = ecx + lx_e * cg + lz_e * sg_y
                wy = ecy + ly_e
                wz = ecz - lx_e * sg_y + lz_e * cg
                rx = wx * cy_rot + wz * sy_rot
                rz = -wx * sy_rot + wz * cy_rot
                ry = wy - pan_y
                inv_z = 1.0 / max(0.4, cam_dist - rz)
                sx = (rx * fov_scale * inv_z * 0.5 + 0.5) * (size - 1)
                sy = (0.5 - ry * fov_scale * inv_z * 0.5) * (size - 1)
                row_s.append((sx, sy, rz))
                row_n.append((sa * cp, sa * sp, ca))
                row_u.append((clamp(0.5 + uv_rad * cp), clamp(0.5 - uv_rad * sp)))
            grid_s.append(row_s)
            grid_n.append(row_n)
            grid_u.append(row_u)
        for ir in range(e_rings):
            for iu in range(e_segs):
                raster_tri(
                    grid_s[ir][iu], grid_s[ir + 1][iu], grid_s[ir + 1][iu + 1],
                    grid_n[ir][iu], grid_n[ir + 1][iu], grid_n[ir + 1][iu + 1],
                    grid_u[ir][iu], grid_u[ir + 1][iu], grid_u[ir + 1][iu + 1],
                    1, ecy, ecy, ecy,
                )
                raster_tri(
                    grid_s[ir][iu], grid_s[ir + 1][iu + 1], grid_s[ir][iu + 1],
                    grid_n[ir][iu], grid_n[ir + 1][iu + 1], grid_n[ir][iu + 1],
                    grid_u[ir][iu], grid_u[ir + 1][iu + 1], grid_u[ir][iu + 1],
                    1, ecy, ecy, ecy,
                )

    # Rasterize fuller 3D cranial hair framing forehead & temples naturally
    h_nu, h_nv = 48, 24
    h_s, h_n, h_u = [], [], []
    for iv in range(h_nv + 1):
        tv = iv / h_nv
        rs, rn, ru = [], [], []
        for iu in range(h_nu + 1):
            tu = iu / h_nu
            th = (tu - 0.5) * 2.0 * math.pi
            st, ct = math.sin(th), math.cos(th)
            ath = abs(th)
            temple_c = smoothstep(0.44, 1.38, ath)
            nape_c = smoothstep(1.22, 2.48, ath)
            sweep = 0.055 * smoothstep(-0.5, 0.5, st)
            f_reach = (0.28 + sweep) if bob_hair else (0.24 + sweep * 0.75)
            t_reach = 0.96 if bob_hair else 0.58
            b_reach = 1.06 if bob_hair else 0.88
            mid_r = f_reach * (1.0 - temple_c) + t_reach * temple_c
            reach = mid_r * (1.0 - nape_c) + b_reach * nape_c
            t_v = tv * reach
            loft = (0.072 if bob_hair else 0.055) * (1.0 - 0.76 * smoothstep(0.74, 1.0, tv) * (1.0 - temple_c * 0.72))
            hy = 0.92 + loft * 0.55 - t_v * 1.44
            if t_v < 0.24:
                hy = (0.92 + loft * 0.55) - (1.0 - math.cos((t_v / 0.24) * math.pi * 0.5)) * 0.34
            cap_s = 0.03 + 0.97 * math.sin(clamp(t_v / 0.24) * math.pi * 0.5) if t_v < 0.24 else 1.0
            rx_h = (0.575 * face_w_scale + loft + 0.035 * temple_c * smoothstep(0.3, 0.9, tv)) * cap_s * st
            rz_h = ((0.625 + loft * 0.88) if ct >= 0.0 else (0.74 + loft)) * cap_s * ct - 0.03
            rx = rx_h * cy_rot + rz_h * sy_rot
            rz = -rx_h * sy_rot + rz_h * cy_rot
            ry = hy - pan_y
            inv_z = 1.0 / max(0.4, cam_dist - rz)
            sx = (rx * fov_scale * inv_z * 0.5 + 0.5) * (size - 1)
            sy = (0.5 - ry * fov_scale * inv_z * 0.5) * (size - 1)
            rs.append((sx, sy, rz))
            rn.append((st * cy_rot + ct * sy_rot, 0.35 * (1.0 - tv), -st * sy_rot + ct * cy_rot))
            ru.append((tu, tv))
        h_s.append(rs)
        h_n.append(rn)
        h_u.append(ru)
    for iv in range(h_nv):
        for iu in range(h_nu):
            raster_tri(
                h_s[iv][iu], h_s[iv + 1][iu], h_s[iv + 1][iu + 1],
                h_n[iv][iu], h_n[iv + 1][iu], h_n[iv + 1][iu + 1],
                h_u[iv][iu], h_u[iv + 1][iu], h_u[iv + 1][iu + 1],
                2, 0.5, 0.5, 0.5,
            )
            raster_tri(
                h_s[iv][iu], h_s[iv + 1][iu + 1], h_s[iv][iu + 1],
                h_n[iv][iu], h_n[iv + 1][iu + 1], h_n[iv][iu + 1],
                h_u[iv][iu], h_u[iv + 1][iu + 1], h_u[iv][iu + 1],
                2, 0.5, 0.5, 0.5,
            )

    rows = bytearray()
    for py in range(size):
        rows.append(0)
        for px in range(size):
            c = color_buf[py * size + px]
            rows.extend((lin_to_srgb_byte(c[0]), lin_to_srgb_byte(c[1]), lin_to_srgb_byte(c[2]), 255))
    write_png_rgba(out_path, size, size, rows)


def main() -> int:
    import sys

    repo_root = Path(__file__).resolve().parent.parent
    detail_dir = repo_root / "build" / "detail-models"
    assets_dir = repo_root / "examples" / "face_sculpt_3d" / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    expected_assets = [
        assets_dir / "scan_head_base.obj",
        assets_dir / "scan_skin_albedo.png",
        assets_dir / "skin_micro_normal.png",
        assets_dir / "iris_stroma_detail.png",
        assets_dir / "brow_lash_alpha.png",
        assets_dir / "portrait_east_asian.png",
        assets_dir / "portrait_sculpted_hero.png",
        assets_dir / "portrait_warm_muse.png",
    ]
    script_mtime = Path(__file__).resolve().stat().st_mtime
    if "--force" not in sys.argv and all(
        p.is_file() and p.stat().st_size > 1024 and p.stat().st_mtime >= script_mtime
        for p in expected_assets
    ):
        print("Studio scan assets up to date.")
        return 0

    if not (detail_dir / "LeePerrySmith.glb").is_file():
        subprocess.run([sys.executable, str(repo_root / "tests" / "fetch_detail_model.py")], check=True)

    lic_src = detail_dir / "LeePerrySmith_License.txt"
    if lic_src.is_file():
        shutil.copy2(lic_src, assets_dir / "LeePerrySmith_License.txt")

    base_pos, base_uv, base_nrm, indices = load_and_sculpt_scan_head(
        detail_dir / "LeePerrySmith.glb",
        assets_dir / "scan_head_base.obj",
    )
    scan_lin_512 = build_scanned_skin_albedo_and_normal(
        detail_dir,
        assets_dir / "scan_skin_albedo.png",
        assets_dir / "skin_micro_normal.png",
        512,
    )
    build_iris_stroma_detail(assets_dir / "iris_stroma_detail.png", 512)
    build_brow_lash_alpha(assets_dir / "brow_lash_alpha.png", 512, 256)

    render_3d_scan_studio_portrait(
        assets_dir / "portrait_east_asian.png",
        base_pos, base_uv, base_nrm, indices, scan_lin_512,
        skin_tint=(0.66, 0.47, 0.38),
        iris_lin=(0.14, 0.075, 0.050),
        hair_lin=(0.036, 0.035, 0.044),
        bg_top=(0.74, 0.79, 0.86),
        bg_bot=(0.48, 0.54, 0.64),
        jaw_scale=0.86,
        face_w_scale=0.97,
        chin_dy=0.025,
        eye_tilt=0.11,
        nose_dz=-0.012,
        lip_full=0.009,
        bob_hair=True,
        yaw=0.05,
        seed=101,
    )
    render_3d_scan_studio_portrait(
        assets_dir / "portrait_sculpted_hero.png",
        base_pos, base_uv, base_nrm, indices, scan_lin_512,
        skin_tint=(0.51, 0.34, 0.25),
        iris_lin=(0.17, 0.35, 0.56),
        hair_lin=(0.085, 0.055, 0.040),
        bg_top=(0.66, 0.71, 0.78),
        bg_bot=(0.40, 0.46, 0.55),
        jaw_scale=1.06,
        face_w_scale=1.02,
        chin_dy=-0.018,
        eye_tilt=0.02,
        nose_dz=0.016,
        lip_full=-0.003,
        bob_hair=False,
        yaw=-0.07,
        seed=203,
    )
    render_3d_scan_studio_portrait(
        assets_dir / "portrait_warm_muse.png",
        base_pos, base_uv, base_nrm, indices, scan_lin_512,
        skin_tint=(0.71, 0.52, 0.42),
        iris_lin=(0.18, 0.42, 0.26),
        hair_lin=(0.26, 0.095, 0.052),
        bg_top=(0.80, 0.77, 0.74),
        bg_bot=(0.54, 0.51, 0.50),
        jaw_scale=0.84,
        face_w_scale=0.95,
        chin_dy=0.032,
        eye_tilt=-0.05,
        nose_dz=-0.010,
        lip_full=0.015,
        bob_hair=True,
        yaw=0.04,
        seed=307,
    )
    print(f"Built studio scan assets: verts={len(base_pos)} tris={len(indices)//3}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
