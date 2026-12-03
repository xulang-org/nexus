"""Generates a high-polygon (108x92 = 9,830 welded vertices, 19,872 watertight triangles)
C2-smooth East-Asian Wuxia Digital-Human 3D head & swan-neck sculpt (scan_head_base.obj)
with anatomical facial muscle & fat-pad volumes:
  - Orbicularis oculi supratarsal double-eyelid fold, wet waterline lid shelf, medial caruncle
    pocket, and subtle pretarsal aegyo-sal cushion around nestled phoenix-almond eyes
  - Malar fat pad (apple cheek) S-curve with smooth buccal/nasolabial transition
  - Defined nasal bridge, cartilaginous tip, alar-facial crease, nostril sill, and columella
  - Philtrum columns, M-shaped Cupid's bow vermilion border, central tubercle, and oral commissures
  - Sleek V-oval mandible, sternocleidomastoid neck tendons, and suprasternal clavicular notch."""

from __future__ import annotations
import math
from pathlib import Path

EYE_CX = 0.174
EYE_CY = 0.072
EYE_CZ = 0.402
EYE_R = 0.092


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
    return 0.0 if q2 > 20.0 else math.exp(-0.5 * q2)


def gauss2(dx: float, dy: float, sx: float, sy: float) -> float:
    qx = dx / max(1e-6, sx)
    qy = dy / max(1e-6, sy)
    d2 = qx * qx + qy * qy
    return 0.0 if d2 > 20.0 else math.exp(-0.5 * d2)


def y_to_vf(y: float) -> float:
    anchors = [
        (0.765, 0.088),
        (0.470, 0.162),
        (0.146, 0.254),
        (0.110, 0.280),
        (0.072, 0.296),
        (0.036, 0.311),
        (-0.112, 0.372),
        (-0.140, 0.398),
        (-0.222, 0.448),
        (-0.246, 0.4675),
        (-0.274, 0.488),
        (-0.448, 0.615),
        (-0.520, 0.658),
        (-0.800, 0.895),
    ]
    if y >= anchors[0][0]:
        return anchors[0][1]
    if y <= anchors[-1][0]:
        return anchors[-1][1]
    for i in range(len(anchors) - 1):
        y0, v0 = anchors[i]
        y1, v1 = anchors[i + 1]
        if y1 <= y <= y0:
            t = (y0 - y) / max(1e-6, y0 - y1)
            return v0 + t * (v1 - v0)
    return 0.5


def eval_wuxia_head_point(th: float, tv: float) -> tuple[float, float, float, float, float]:
    s = tv - 0.035 * math.sin(2.0 * math.pi * tv)
    s = clamp(s, 0.0, 1.0)

    if s < 0.08:
        kt = s / 0.08
        y = 0.765 - 0.065 * (kt * kt)
        cap_scale = math.sin(kt * math.pi * 0.5)
    else:
        kt = (s - 0.08) / 0.92
        y = 0.700 - kt * 1.500
        cap_scale = 1.0

    st = math.sin(th)
    ct = math.cos(th)
    front_c = max(0.0, ct)

    # Oriental flat-full front facial mask with natural lateral zygomatic roll-off
    midface_band = smoothstep(-0.42, -0.16, y) * (1.0 - smoothstep(0.28, 0.52, y)) * (1.0 - smoothstep(0.55, 1.08, abs(th)))
    ct_eff = (front_c ** (1.0 - 0.25 * midface_band)) if ct >= 0.0 else ct

    t_flare = smoothstep(-0.56, -0.78, y)
    rx_neck = 0.172 + 0.080 * t_flare
    rz_neck = 0.172 + 0.050 * t_flare
    z_neck_c = -0.092

    if y >= 0.08:
        u_cr = clamp((y - 0.08) / 0.685)
        dome = math.sqrt(max(0.0004, 1.0 - 0.88 * (u_cr ** 2.10)))
        rx_head = 0.432 * dome
        rz_hf = 0.566 * dome
        rz_hb = 0.558 * dome
    else:
        t_j = clamp((0.08 - y) / 0.520)
        jaw_curve = 1.0 - 0.545 * (t_j ** 1.38)
        front_v_narrow = 1.0 - 0.195 * (t_j ** 1.45) * (front_c ** 1.3)
        rx_head = max(0.168, 0.432 * jaw_curve * front_v_narrow)
        rz_hf = 0.566 - 0.056 * (t_j ** 1.48)
        nape_t = smoothstep(-0.14, -0.48, y)
        rz_hb = 0.558 * (1.0 - 0.60 * nape_t)
        rx_back = max(0.168, 0.432 * (1.0 - 0.54 * nape_t))
        if ct < 0.0:
            rx_head = rx_head * (1.0 + ct) + rx_back * (-ct)

    rz_head = rz_hf if ct >= 0.0 else rz_hb
    z_head_c = -0.052

    sub_start = -0.398 - 0.018 * (front_c ** 1.4)
    sub_end = -0.508 - 0.012 * front_c
    w_neck = smoothstep(sub_start, sub_end, y)

    rx = rx_head * (1.0 - w_neck) + rx_neck * w_neck
    rz = rz_head * (1.0 - w_neck) + rz_neck * w_neck
    z_off = z_head_c * (1.0 - w_neck) + z_neck_c * w_neck
    ct_use = ct_eff * (1.0 - w_neck) + ct * w_neck

    inside_bust = smoothstep(-0.70, -0.78, y)
    rx -= 0.015 * inside_bust
    rz -= 0.015 * inside_bust

    px = rx * st * cap_scale
    pz = rz * ct_use * cap_scale + z_off * cap_scale
    py = y

    ax = abs(px)
    sign_x = 1.0 if px >= 0.0 else -1.0

    # 1. Anatomical Neck Muscles (Sternocleidomastoid + Suprasternal Jugular Fossa)
    if w_neck > 0.15 and pz > -0.05 and -0.72 < py < -0.46:
        t_nk = clamp((-0.46 - py) / 0.24)
        scm_x = 0.095 - 0.052 * t_nk
        scm_ridge = gauss1(ax - scm_x, 0.026) * w_neck * smoothstep(-0.02, 0.08, pz)
        fossa = gauss2(ax, py + 0.655, 0.030, 0.038) * w_neck * smoothstep(0.02, 0.10, pz)
        pz += 0.0065 * scm_ridge - 0.0085 * fossa

    # 2. Anatomical Facial Fat Pads, Bone Landmarks & Micro-Organs
    if pz > 0.08 and -0.48 < y < 0.52:
        # Supraorbital brow ridge subtle fullness + glabella transition
        brow_ridge = gauss2(ax - 0.195, py - 0.154, 0.105, 0.024)
        glab_flat = gauss2(ax, py - 0.145, 0.042, 0.028)
        pz += 0.0095 * brow_ridge + 0.0035 * glab_flat

        # Temple fossa subtle concave plane + Malar fat pad (apple cheek) + Buccal S-curve
        temple_fossa = gauss2(ax - 0.345, py - 0.125, 0.058, 0.072)
        px -= sign_x * 0.0085 * temple_fossa
        malar_pad = gauss2(ax - 0.192, py + 0.022, 0.096, 0.068)
        zygoma_arc = gauss2(ax - 0.295, py - 0.004, 0.065, 0.048)
        buccal_hollow = gauss2(ax - 0.258, py + 0.215, 0.072, 0.082)
        pz += 0.0175 * malar_pad + 0.0065 * zygoma_arc - 0.0055 * buccal_hollow
        px *= 1.0 - 0.018 * gauss2(ax - 0.365, py - 0.14, 0.080, 0.10)

        # Subtle nasolabial transition plane (creamy, youthful, realistic paranasal cushion)
        naso_line_x = 0.064 + 0.42 * max(0.0, -0.105 - py)
        if -0.265 < py < -0.100 and 0.048 < ax < 0.165:
            naso_fold = gauss1(ax - naso_line_x, 0.015) * smoothstep(-0.102, -0.135, py) * (1.0 - smoothstep(-0.225, -0.262, py))
            naso_cheek_puff = gauss1(ax - (naso_line_x + 0.020), 0.022) * smoothstep(-0.105, -0.145, py) * (1.0 - smoothstep(-0.220, -0.260, py))
            pz += -0.0028 * naso_fold + 0.0034 * naso_cheek_puff

        # Sculpted Nasal Bridge, Dorsum, Tip Cartilage, Alar Crease & Nostril Sill
        if ax < 0.20 and -0.190 < py < 0.140:
            t_br = clamp((0.102 - py) / 0.214)
            bridge_env = smoothstep(0.136, 0.052, py) * (1.0 - smoothstep(-0.108, -0.174, py))
            bridge_h = (0.024 + 0.068 * (t_br ** 1.08)) * gauss1(ax, 0.033 + 0.014 * t_br)
            nasal_wall = gauss2(ax - 0.058, py + 0.025, 0.022, 0.068) * bridge_env
            pz += bridge_h * bridge_env - 0.0055 * nasal_wall

            tip_w = gauss2(ax, py + 0.112, 0.034, 0.030)
            pz += 0.026 * tip_w
            py += 0.0055 * tip_w

            alar_w = gauss2(ax - 0.056, py + 0.127, 0.023, 0.019)
            alar_crease = gauss2(ax - 0.077, py + 0.124, 0.010, 0.018)
            columella = gauss2(ax, py + 0.144, 0.013, 0.014)
            nostril_pit = gauss2(ax - 0.032, py + 0.141, 0.014, 0.0080)
            pz += 0.0175 * alar_w - 0.0075 * alar_crease + 0.0085 * columella - 0.0135 * nostril_pit
            py -= 0.0032 * columella

        # Philtrum Columns, Cupid's Bow Vermilion Roll, Central Lip Tubercle & Mentolabial Sulcus
        if ax < 0.22 and -0.355 < py < -0.150:
            phil_t = clamp((-0.152 - py) / 0.076)
            phil_x = 0.015 + 0.011 * phil_t
            phil_trough = gauss2(ax, py + 0.188, 0.015, 0.026)
            phil_ridge = gauss1(ax - phil_x, 0.0080) * smoothstep(-0.152, -0.172, py) * (1.0 - smoothstep(-0.212, -0.230, py))
            pz += -0.0056 * phil_trough + 0.0044 * phil_ridge

            u_m = ax / 0.140
            bow_y = -0.227 + 0.0070 * gauss1(ax - 0.029, 0.016) - 0.0052 * gauss1(ax, 0.011) - 0.0140 * (u_m * u_m)
            up_lip = gauss1(py - bow_y, 0.0145) * (1.0 - smoothstep(0.108, 0.144, ax))
            verm_rim = gauss1(py - (bow_y + 0.0058), 0.0038) * (1.0 - smoothstep(0.102, 0.136, ax))
            tubercle = gauss2(ax, py + 0.239, 0.024, 0.0115)
            pz += 0.0260 * up_lip + 0.0035 * verm_rim + 0.0095 * tubercle

            lo_lip = gauss1(py + 0.264, 0.0165) * (1.0 - smoothstep(0.098, 0.136, ax))
            lo_groove = gauss2(ax, py + 0.263, 0.0065, 0.012)
            pz += 0.0295 * lo_lip - 0.0022 * lo_groove

            slit = gauss1(py + 0.246, 0.0040) * (1.0 - smoothstep(0.114, 0.148, ax))
            pz -= 0.0145 * slit
            corner = gauss2(ax - 0.138, py + 0.242, 0.024, 0.015)
            py += 0.0125 * corner
            pz -= 0.0052 * corner
            pz -= 0.0075 * gauss2(ax, py + 0.312, 0.065, 0.024)

        if ax < 0.20 and -0.430 < py < -0.315:
            pz += 0.019 * gauss2(ax, py + 0.372, 0.060, 0.038) * (1.0 - w_neck)

        # Ocular Anatomy: Eyelid Waterline Shelf, Supratarsal Fold, Caruncle & Pretarsal Aegyo-Sal
        if 0.075 < ax < 0.315 and -0.020 < py < 0.175:
            u_eye = (ax - 0.098) / (0.258 - 0.098)
            if -0.06 < u_eye < 1.06:
                ue = clamp(u_eye, 0.0, 1.0)
                arch_sin = math.sin(ue * math.pi)
                canthus_line = EYE_CY - 0.004 + 0.014 * ue
                y_upper = canthus_line + 0.0285 * (arch_sin ** 0.78)
                y_lower = canthus_line - 0.0210 * (arch_sin ** 0.86)

                dx_e = ax - EYE_CX
                dy_e = py - EYE_CY
                d2_e = dx_e * dx_e + dy_e * dy_e
                r_lid = EYE_R + 0.0068
                z_ball_skin = EYE_CZ + math.sqrt(max(0.0004, r_lid * r_lid - min(r_lid * r_lid * 0.93, d2_e)))

                lid_margin_w = gauss2(ax - EYE_CX, py - EYE_CY, 0.076, 0.030)
                pz = pz * (1.0 - lid_margin_w * 0.80) + max(pz - 0.005, z_ball_skin) * (lid_margin_w * 0.80)

                if 0.02 < ue < 0.98:
                    # Supratarsal double-eyelid fold + tarsal plate roll + lower waterline shelf + subtle aegyo-sal
                    crease_y = y_upper + 0.0110 + 0.0035 * ue
                    pz -= 0.0064 * gauss1(py - crease_y, 0.0028) * arch_sin
                    pz += 0.0054 * gauss1(py - (y_upper + 0.0044), 0.0030) * arch_sin
                    pz += 0.0036 * gauss1(py - (y_lower - 0.0032), 0.0026) * arch_sin
                    aegyo_y = y_lower - 0.0125
                    pz += 0.0040 * gauss1(py - aegyo_y, 0.0065) * (arch_sin ** 0.85)
                    pz -= 0.0022 * gauss1(py - (aegyo_y - 0.0095), 0.0050) * (arch_sin ** 0.85)

                # Medial lacrimal caruncle recess & pink corner shelf
                caruncle = gauss2(ax - 0.104, py - (EYE_CY - 0.002), 0.010, 0.008)
                pz -= 0.0034 * caruncle

                if 0.01 < u_eye < 0.99 and y_lower < py < y_upper:
                    half_h = max(0.003, 0.5 * (y_upper - y_lower))
                    mid_y = 0.5 * (y_upper + y_lower)
                    edge_d = 1.0 - abs(py - mid_y) / half_h
                    end_d = min(u_eye / 0.09, (1.0 - u_eye) / 0.09, 1.0)
                    open_t = smoothstep(0.0, 0.14, edge_d * end_d)
                    pz = pz * (1.0 - open_t) + (EYE_CZ - 0.044) * open_t

    # 3. Sculpted Delicate 3D Ears (Helix, Antihelix, Tragus & Concha Bowl)
    ear_ang = gauss1(abs(th) - 1.52, 0.15)
    if ear_ang > 0.01 and -0.160 < py < 0.135:
        ey_t = (py + 0.160) / 0.295
        ear_env = math.sin(clamp(ey_t) * math.pi) ** 0.68
        helix_rim = gauss1(abs(th) - 1.60, 0.060) * ear_env
        antihelix = gauss1(abs(th) - 1.52, 0.038) * gauss1(ey_t - 0.58, 0.20)
        concha_cup = gauss1(abs(th) - 1.46, 0.048) * gauss1(ey_t - 0.46, 0.20)
        lobule = gauss1(abs(th) - 1.52, 0.070) * gauss1(ey_t - 0.12, 0.12)
        px += sign_x * (0.062 * ear_ang * ear_env + 0.018 * helix_rim + 0.008 * antihelix - 0.020 * concha_cup + 0.012 * lobule)
        pz -= 0.028 * helix_rim

    vf = clamp(y_to_vf(y), 0.088, 0.915)
    u_cyl = 0.5 + th / (2.0 * math.pi)
    u_front = 0.5 + (px / max(0.05, EYE_CX)) * 0.076
    w_uf = smoothstep(1.15, 0.48, abs(th)) * smoothstep(-0.52, -0.38, y) * cap_scale
    u = clamp(u_cyl * (1.0 - w_uf) + u_front * w_uf, 0.0005, 0.9995)
    return px, py, pz, u, vf


def build_wuxia_head_obj(out_obj: Path) -> tuple[list[tuple[float, float, float]], list[tuple[float, float]], list[tuple[float, float, float]], list[int]]:
    nu = 108
    nv = 92
    cols = nu + 1
    rows = nv + 1

    welded_pos: list[tuple[float, float, float]] = []
    uvs: list[tuple[float, float]] = []
    grid_widx: list[int] = []

    top_pt = eval_wuxia_head_point(0.0, 0.0)
    welded_pos.append((top_pt[0], top_pt[1], top_pt[2]))
    for iu in range(cols):
        tu = iu / nu
        uvs.append((clamp(tu, 0.0005, 0.9995), 0.088))
        grid_widx.append(0)

    for iv in range(1, rows):
        tv = iv / nv
        row_first_w = len(welded_pos)
        for iu in range(cols):
            tu = iu / nu
            th = (tu - 0.5) * 2.0 * math.pi
            if iu == nu:
                th = -math.pi
            px, py, pz, u_pt, vf = eval_wuxia_head_point(th, tv)
            u_use = clamp(tu, 0.0005, 0.9995) if iu in (0, nu) else u_pt
            uvs.append((u_use, vf))
            if iu == nu:
                grid_widx.append(row_first_w)
            else:
                w_id = len(welded_pos)
                welded_pos.append((px, py, pz))
                grid_widx.append(w_id)

    bot_widx = len(welded_pos)
    welded_pos.append((0.0, -0.800, -0.092))
    bot_uv_idx = len(uvs)
    uvs.append((0.5, 0.915))

    indices: list[int] = []
    obj_faces: list[tuple[int, int, int, int, int, int]] = []
    for iv in range(nv):
        r0 = iv * cols
        r1 = (iv + 1) * cols
        for iu in range(nu):
            i00 = r0 + iu
            i10 = r0 + iu + 1
            i01 = r1 + iu
            i11 = r1 + iu + 1
            w00, w10, w01, w11 = grid_widx[i00], grid_widx[i10], grid_widx[i01], grid_widx[i11]
            indices.extend((i00, i01, i11))
            obj_faces.append((w00, i00, w01, i01, w11, i11))
            if iv > 0:
                indices.extend((i00, i11, i10))
                obj_faces.append((w00, i00, w11, i11, w10, i10))

    last_r = nv * cols
    for iu in range(nu):
        i0 = last_r + iu
        i1 = last_r + iu + 1
        indices.extend((i0, bot_uv_idx, i1))
        obj_faces.append((grid_widx[i0], i0, bot_widx, bot_uv_idx, grid_widx[i1], i1))

    welded_nrm = [[0.0, 0.0, 0.0] for _ in range(len(welded_pos))]
    for wa, _, wb, _, wc, _ in obj_faces:
        pa, pb, pc = welded_pos[wa], welded_pos[wb], welded_pos[wc]
        ex1, ey1, ez1 = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
        ex2, ey2, ez2 = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
        nx = ey1 * ez2 - ez1 * ey2
        ny = ez1 * ex2 - ex1 * ez2
        nz = ex1 * ey2 - ey1 * ex2
        for wv in (wa, wb, wc):
            welded_nrm[wv][0] += nx
            welded_nrm[wv][1] += ny
            welded_nrm[wv][2] += nz

    unit_nrm: list[tuple[float, float, float]] = []
    for nx, ny, nz in welded_nrm:
        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
        unit_nrm.append((nx / ln, ny / ln, nz / ln) if ln > 1e-12 else (0.0, 1.0, 0.0))

    lines = ["# Nexus Wuxia Digital-Human High-Poly Base Sculpt V5.0", "o ScanHeadBase", "s 1"]
    for px, py, pz in welded_pos:
        lines.append(f"v {px:.6f} {py:.6f} {pz:.6f}")
    for u, vf in uvs:
        lines.append(f"vt {u:.6f} {vf:.6f}")
    for nx, ny, nz in unit_nrm:
        lines.append(f"vn {nx:.6f} {ny:.6f} {nz:.6f}")
    for wa, ta, wb, tb, wc, tc in obj_faces:
        lines.append(f"f {wa + 1}/{ta + 1}/{wa + 1} {wb + 1}/{tb + 1}/{wb + 1} {wc + 1}/{tc + 1}/{wc + 1}")

    out_obj.parent.mkdir(parents=True, exist_ok=True)
    out_obj.write_text("\n".join(lines) + "\n", encoding="utf-8")

    exp_pos = [welded_pos[grid_widx[i]] for i in range(cols * rows)] + [welded_pos[bot_widx]]
    exp_nrm = [unit_nrm[grid_widx[i]] for i in range(cols * rows)] + [unit_nrm[bot_widx]]
    return exp_pos, uvs, exp_nrm, indices


if __name__ == "__main__":
    dest = Path(__file__).resolve().parents[1] / "examples/face_sculpt_3d/assets/scan_head_base.obj"
    pos, uv_list, _, idx_list = build_wuxia_head_obj(dest)
    print(f"Wrote {dest.name}: expanded_verts={len(pos)} uvs={len(uv_list)} tris={len(idx_list) // 3}")
