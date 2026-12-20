#!/usr/bin/env python3
"""Transfer real CC-BY 3.0 photographed skin micro-variation & laser-scanned pores
from Lee Perry-Smith Infinite-Realities scan maps (build/detail-models/Map-COL.jpg
and Infinite-Level_02_Tangent_SmoothUV.jpg) into NexusFaceStudio's ICT-FaceKit UV assets:
  - examples/face_sculpt_3d/assets/skin_detail_micro.png (512x512 seamless real-scan pore/dermal tile)
  - examples/face_sculpt_3d/assets/scan_skin_albedo.png  (1024x1024 with high-pass real skin micro-variation)
  - examples/face_sculpt_3d/assets/skin_micro_normal.png (1024x1024 with real-scan directional pore relief)

Uses macOS `sips` + pure Python standard library (zero external dependencies).
"""

import math
import os
import struct
import subprocess
import tempfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(ROOT, "examples", "face_sculpt_3d", "assets")
LPS_COL_JPG = os.path.join(ROOT, "build", "detail-models", "Map-COL.jpg")
LPS_NRM_JPG = os.path.join(ROOT, "build", "detail-models", "Infinite-Level_02_Tangent_SmoothUV.jpg")


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def smoothstep(e0, e1, x):
    t = clamp((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def load_image_rgb_via_sips(path):
    """Decodes any PNG/JPG to (width, height, bytearray RGB top-to-bottom) via macOS sips."""
    with tempfile.NamedTemporaryFile(suffix=".bmp", delete=False) as tf:
        bmp_path = tf.name
    try:
        subprocess.run(
            ["sips", "-s", "format", "bmp", path, "--out", bmp_path],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with open(bmp_path, "rb") as f:
            data = f.read()
    finally:
        if os.path.exists(bmp_path):
            os.remove(bmp_path)

    pix_off = struct.unpack_from("<I", data, 10)[0]
    w, h_signed, _planes, bpp = struct.unpack_from("<iiHH", data, 18)
    top_down = h_signed < 0
    h = abs(h_signed)
    bytes_pp = bpp // 8
    row_stride = ((w * bytes_pp + 3) // 4) * 4
    rgb = bytearray(w * h * 3)
    for y in range(h):
        src_y = y if top_down else (h - 1 - y)
        s_off = pix_off + src_y * row_stride
        d_off = y * w * 3
        for x in range(w):
            b = data[s_off + x * bytes_pp]
            g = data[s_off + x * bytes_pp + 1]
            r = data[s_off + x * bytes_pp + 2]
            rgb[d_off + x * 3] = r
            rgb[d_off + x * 3 + 1] = g
            rgb[d_off + x * 3 + 2] = b
    return w, h, rgb


def write_png_rgba(path, w, h, rgba_bytes):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = bytearray()
    stride = w * 4
    for y in range(h):
        raw.append(0)
        raw.extend(rgba_bytes[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", ihdr))
        f.write(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
        f.write(chunk(b"IEND", b""))


def sample_rgb_bilinear(w, h, rgb, fx, fy):
    fx = clamp(fx, 0.0, w - 1.001)
    fy = clamp(fy, 0.0, h - 1.001)
    x0 = int(fx)
    y0 = int(fy)
    x1 = min(w - 1, x0 + 1)
    y1 = min(h - 1, y0 + 1)
    tx = fx - x0
    ty = fy - y0
    i00 = (y0 * w + x0) * 3
    i10 = (y0 * w + x1) * 3
    i01 = (y1 * w + x0) * 3
    i11 = (y1 * w + x1) * 3
    w00 = (1.0 - tx) * (1.0 - ty)
    w10 = tx * (1.0 - ty)
    w01 = (1.0 - tx) * ty
    w11 = tx * ty
    r = rgb[i00] * w00 + rgb[i10] * w10 + rgb[i01] * w01 + rgb[i11] * w11
    g = rgb[i00 + 1] * w00 + rgb[i10 + 1] * w10 + rgb[i01 + 1] * w01 + rgb[i11 + 1] * w11
    b = rgb[i00 + 2] * w00 + rgb[i10 + 2] * w10 + rgb[i01 + 2] * w01 + rgb[i11 + 2] * w11
    return r, g, b


def extract_seamless_patch(w, h, rgb, crop_x0, crop_y0, crop_size, out_size):
    """Extracts a square patch and makes it seamlessly tileable via cosine half-shift quilting."""
    # Sample raw patch at out_size x out_size
    raw = [None] * (out_size * out_size)
    scale = crop_size / float(out_size)
    for y in range(out_size):
        fy = crop_y0 + y * scale
        for x in range(out_size):
            fx = crop_x0 + x * scale
            raw[y * out_size + x] = sample_rgb_bilinear(w, h, rgb, fx, fy)

    # Compute patch mean so we can normalize low-frequency lighting gradient
    sr = sg = sb = 0.0
    n = float(out_size * out_size)
    for r, g, b in raw:
        sr += r
        sg += g
        sb += b
    mr, mg, mb = sr / n, sg / n, sb / n

    # Fast separable box blur (radius 18) to remove macro lighting slope from the patch
    rad = 18
    tmp = [None] * (out_size * out_size)
    inv_k = 1.0 / float(2 * rad + 1)
    for y in range(out_size):
        roff = y * out_size
        ar = ag = ab = 0.0
        for dx in range(-rad, rad + 1):
            cx = clamp(dx, 0, out_size - 1)
            pr, pg, pb = raw[roff + cx]
            ar += pr
            ag += pg
            ab += pb
        tmp[roff] = (ar * inv_k, ag * inv_k, ab * inv_k)
        for x in range(1, out_size):
            lx = clamp(x - rad - 1, 0, out_size - 1)
            rx = clamp(x + rad, 0, out_size - 1)
            lr, lg, lb = raw[roff + lx]
            rr, rg, rb = raw[roff + rx]
            ar += rr - lr
            ag += rg - lg
            ab += rb - lb
            tmp[roff + x] = (ar * inv_k, ag * inv_k, ab * inv_k)

    blur = [None] * (out_size * out_size)
    for x in range(out_size):
        ar = ag = ab = 0.0
        for dy in range(-rad, rad + 1):
            cy = clamp(dy, 0, out_size - 1)
            pr, pg, pb = tmp[cy * out_size + x]
            ar += pr
            ag += pg
            ab += pb
        blur[x] = (ar * inv_k, ag * inv_k, ab * inv_k)
        for y in range(1, out_size):
            ly = clamp(y - rad - 1, 0, out_size - 1)
            ry = clamp(y + rad, 0, out_size - 1)
            lr, lg, lb = tmp[ly * out_size + x]
            rr, rg, rb = tmp[ry * out_size + x]
            ar += rr - lr
            ag += rg - lg
            ab += rb - lb
            blur[y * out_size + x] = (ar * inv_k, ag * inv_k, ab * inv_k)

    # High-pass detail centered at (mr, mg, mb)
    hp = [None] * (out_size * out_size)
    for i in range(out_size * out_size):
        r, g, b = raw[i]
        br, bg, bb = blur[i]
        hp[i] = (r - br, g - bg, b - bb)

    # Seamless diamond-cosine blend with half-period shifted copy
    half = out_size // 2
    out = [None] * (out_size * out_size)
    for y in range(out_size):
        wy = 0.5 - 0.5 * math.cos(2.0 * math.pi * y / out_size)
        sy = (y + half) % out_size
        for x in range(out_size):
            wx = 0.5 - 0.5 * math.cos(2.0 * math.pi * x / out_size)
            sx = (x + half) % out_size
            w0 = wx * wy
            w1 = 1.0 - w0
            a = hp[y * out_size + x]
            b = hp[sy * out_size + sx]
            out[y * out_size + x] = (
                a[0] * w0 + b[0] * w1,
                a[1] * w0 + b[1] * w1,
                a[2] * w0 + b[2] * w1,
            )
    return out, (mr, mg, mb)


def build_real_scan_skin_detail_micro(lps_col, lps_nrm):
    """Builds 512x512 seamless tileable skin_detail_micro.png blending real laser-scanned
    cheek/forehead pores (from Infinite-Level_02_Tangent_SmoothUV.jpg) + real skin cavity AO
    from Map-COL.jpg + subtle cellular micro-grain."""
    cw, ch, crgb = lps_col
    nw, nh, nrgb = lps_nrm
    size = 512

    # Clean, beard-free upper-cheek + forehead scan patches in Lee Perry-Smith UV:
    # Forehead patch: x=[390..610], y=[100..240] -> 140x140
    # Upper-right cheek (beard-free malar zone): x=[580..700], y=[310..430] -> 120x120
    n_fh, _ = extract_seamless_patch(nw, nh, nrgb, 430, 105, 132, size)
    n_ck, _ = extract_seamless_patch(nw, nh, nrgb, 575, 305, 118, size)
    c_ck, _ = extract_seamless_patch(cw, ch, crgb, 575, 305, 118, size)
    c_fh, _ = extract_seamless_patch(cw, ch, crgb, 430, 105, 132, size)

    # Also read existing Voronoi micro-pore map to keep ultra-fine cellular ridges at 512px
    vor_path = os.path.join(ASSETS_DIR, "skin_detail_micro.png")
    vw, vh, vrgb = load_image_rgb_via_sips(vor_path)

    rgba = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            i = y * size + x
            # Combine forehead + cheek scanned normal deltas (strong real pore & skin-crease relief)
            dnx = (n_ck[i][0] * 0.62 + n_fh[i][0] * 0.38) / 127.5
            dny = (n_ck[i][1] * 0.62 + n_fh[i][1] * 0.38) / 127.5
            # Blend in 35% of Voronoi cellular micro-pores for ultra-crisp sub-millimeter ridges
            vi = ((y % vh) * vw + (x % vw)) * 3
            vnx = (vrgb[vi] / 127.5) - 1.0
            vny = (vrgb[vi + 1] / 127.5) - 1.0
            vcav = vrgb[vi + 2] / 255.0

            nx = clamp(dnx * 2.15 + vnx * 0.36, -0.82, 0.82)
            ny = clamp(dny * 2.15 + vny * 0.36, -0.82, 0.82)
            # Photographed luminance micro-cavity from real cheek/forehead skin
            dluma = (
                (c_ck[i][0] * 0.299 + c_ck[i][1] * 0.587 + c_ck[i][2] * 0.114) * 0.62
                + (c_fh[i][0] * 0.299 + c_fh[i][1] * 0.587 + c_fh[i][2] * 0.114) * 0.38
            ) / 255.0
            # Cavity AO (B channel): darker inside real scanned pores, bright on dermal ridges
            cav = clamp(0.84 + dluma * 1.45 - (abs(dnx) + abs(dny)) * 0.42 + (vcav - 0.82) * 0.45, 0.36, 1.0)
            # Micro-roughness delta (A channel, 128 = neutral): pores rougher, ridges slightly shinier
            rmod = clamp(0.50 - dluma * 0.85 + (abs(dnx) + abs(dny)) * 0.35, 0.18, 0.86)

            o = i * 4
            rgba[o] = int(round(clamp(nx * 0.5 + 0.5, 0.0, 1.0) * 255.0))
            rgba[o + 1] = int(round(clamp(ny * 0.5 + 0.5, 0.0, 1.0) * 255.0))
            rgba[o + 2] = int(round(cav * 255.0))
            rgba[o + 3] = int(round(rmod * 255.0))

    out_path = os.path.join(ASSETS_DIR, "skin_detail_micro.png")
    write_png_rgba(out_path, size, size, rgba)
    print(f"Wrote real-scan {out_path} ({size}x{size}, {os.path.getsize(out_path)} bytes)")
    return c_ck, c_fh, n_ck, n_fh


def enrich_scan_albedo_and_normal(c_ck, c_fh, n_ck, n_fh):
    """Upgrades scan_skin_albedo.png and skin_micro_normal.png to 1024x1024 by transferring
    high-frequency real photographed skin chromatic variation and real scanned directional
    pore normals onto the ICT-FaceKit UV layout (keeping clean youthful East Asian skin tone)."""
    alb_path = os.path.join(ASSETS_DIR, "scan_skin_albedo.png")
    nrm_path = os.path.join(ASSETS_DIR, "skin_micro_normal.png")
    aw, ah, argb = load_image_rgb_via_sips(alb_path)
    nw, nh, nrgb = load_image_rgb_via_sips(nrm_path)

    out_sz = 1024
    tile_sz = 512
    alb_rgba = bytearray(out_sz * out_sz * 4)
    nrm_rgba = bytearray(out_sz * out_sz * 4)

    for y in range(out_sz):
        v = y / float(out_sz - 1)
        sy_a = v * (ah - 1)
        sy_n = v * (nh - 1)
        # Keep teeth/oral strip at bottom (v >= 0.90) & rear-eye pockets (v < 0.07) untouched
        skin_mask_v = smoothstep(0.06, 0.11, v) * (1.0 - smoothstep(0.84, 0.90, v))
        # Tile real-scan micro patches at ~3.5x across face for realistic pore/capillary physical scale
        ty = int(y * 1.75) % tile_sz
        ty2 = int(y * 2.40 + 137) % tile_sz
        for x in range(out_sz):
            u = x / float(out_sz - 1)
            du = abs(u - 0.5)
            sx_a = u * (aw - 1)
            sx_n = u * (nw - 1)

            ar, ag, ab = sample_rgb_bilinear(aw, ah, argb, sx_a, sy_a)
            nr, ng, nb = sample_rgb_bilinear(nw, nh, nrgb, sx_n, sy_n)

            # Exclude lip interior & eye aperture from skin pore chromaticity transfer
            lip_cut = (1.0 - smoothstep(0.040, 0.058, du)) * smoothstep(0.444, 0.452, v) * (1.0 - smoothstep(0.486, 0.496, v))
            eye_u_d = min(abs(u - 0.424), abs(u - 0.576))
            eye_cut = (1.0 - smoothstep(0.026, 0.040, eye_u_d)) * (1.0 - smoothstep(0.012, 0.024, abs(v - 0.296)))
            face_w = skin_mask_v * (1.0 - max(lip_cut, eye_cut))

            tx = int(x * 1.75) % tile_sz
            tx2 = int(x * 2.40 + 211) % tile_sz
            ti1 = ty * tile_sz + tx
            ti2 = ty2 * tile_sz + tx2

            # High-frequency real photographed dermal chromaticity (subtle capillary pink + melanin grain)
            cr = c_ck[ti1][0] * 0.58 + c_fh[ti2][0] * 0.42
            cg = c_ck[ti1][1] * 0.58 + c_fh[ti2][1] * 0.42
            cb = c_ck[ti1][2] * 0.58 + c_fh[ti2][2] * 0.42
            # Stronger natural cheek/nose micro-mottling, gentler on forehead/neck
            zone_gain = 0.55 + 0.35 * (1.0 - smoothstep(0.08, 0.24, du)) * smoothstep(0.18, 0.34, v) * (1.0 - smoothstep(0.50, 0.68, v))
            amp_c = 0.72 * face_w * zone_gain
            ar = clamp(ar + cr * amp_c, 0.0, 255.0)
            ag = clamp(ag + cg * amp_c, 0.0, 255.0)
            ab = clamp(ab + cb * amp_c, 0.0, 255.0)

            # Real scanned tangent-space normal detail blended into 1024px base skin_micro_normal
            nx_base = (nr / 127.5) - 1.0
            ny_base = (ng / 127.5) - 1.0
            nz_base = max(0.15, (nb / 127.5) - 1.0)
            dnx = (n_ck[ti1][0] * 0.58 + n_fh[ti2][0] * 0.42) / 127.5
            dny = (n_ck[ti1][1] * 0.58 + n_fh[ti2][1] * 0.42) / 127.5
            amp_n = 1.05 * face_w * zone_gain
            nx_f = nx_base + dnx * amp_n
            ny_f = ny_base + dny * amp_n
            nz_f = nz_base
            inv_l = 1.0 / math.sqrt(nx_f * nx_f + ny_f * ny_f + nz_f * nz_f)

            o = (y * out_sz + x) * 4
            alb_rgba[o] = int(round(ar))
            alb_rgba[o + 1] = int(round(ag))
            alb_rgba[o + 2] = int(round(ab))
            alb_rgba[o + 3] = 255

            nrm_rgba[o] = int(round(clamp(nx_f * inv_l * 0.5 + 0.5, 0.0, 1.0) * 255.0))
            nrm_rgba[o + 1] = int(round(clamp(ny_f * inv_l * 0.5 + 0.5, 0.0, 1.0) * 255.0))
            nrm_rgba[o + 2] = int(round(clamp(nz_f * inv_l * 0.5 + 0.5, 0.0, 1.0) * 255.0))
            nrm_rgba[o + 3] = 255

    write_png_rgba(alb_path, out_sz, out_sz, alb_rgba)
    write_png_rgba(nrm_path, out_sz, out_sz, nrm_rgba)
    print(f"Wrote 1024px real-scan {alb_path} ({os.path.getsize(alb_path)} bytes)")
    print(f"Wrote 1024px real-scan {nrm_path} ({os.path.getsize(nrm_path)} bytes)")


def main():
    if not os.path.exists(LPS_COL_JPG) or not os.path.exists(LPS_NRM_JPG):
        raise SystemExit("Missing build/detail-models/Map-COL.jpg or Infinite-Level_02_Tangent_SmoothUV.jpg")
    lps_col = load_image_rgb_via_sips(LPS_COL_JPG)
    lps_nrm = load_image_rgb_via_sips(LPS_NRM_JPG)
    c_ck, c_fh, n_ck, n_fh = build_real_scan_skin_detail_micro(lps_col, lps_nrm)
    enrich_scan_albedo_and_normal(c_ck, c_fh, n_ck, n_fh)


if __name__ == "__main__":
    main()
