"""Converts the MIT-licensed USC ICT-FaceKit generic_neutral_mesh.obj (M_Face + M_BackHead)
into examples/face_sculpt_3d/assets/scan_head_base.obj aligned 1:1 to Nexus Face Studio
coordinates & unified frontal-cylindrical studio UVs."""

from __future__ import annotations
import math
from pathlib import Path
import shutil

# Exact anatomical alignment from ICT-FaceKit cm coordinates to Nexus Face Studio
# ICT eye center: (±3.094, 3.614, 7.995) -> Nexus (±0.174, 0.072, 0.402)
ICT_SCALE = 0.174 / 3.094
ICT_OY = 0.072 - 3.614 * ICT_SCALE
ICT_OZ = 0.402 - 7.995 * ICT_SCALE


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def smoothstep(e0: float, e1: float, x: float) -> float:
    if abs(e1 - e0) < 1e-9:
        return 1.0 if x >= e1 else 0.0
    t = clamp((x - e0) / (e1 - e0))
    return t * t * (3.0 - 2.0 * t)


def y_to_vf_ict(y: float) -> float:
    # Calibrated 1:1 to ICT-FaceKit anatomical vertical landmarks:
    # crown ~0.74, hairline ~0.465, brow ~0.148, eye 0.072, nose tip -0.126, nostrils -0.158,
    # upper lip -0.282, oral slit -0.316, lower lip -0.354, chin -0.475, neck -0.78
    anchors = [
        (0.740, 0.088),
        (0.465, 0.162),
        (0.148, 0.254),
        (0.110, 0.280),
        (0.072, 0.296),
        (0.036, 0.311),
        (-0.126, 0.372),
        (-0.160, 0.398),
        (-0.282, 0.448),
        (-0.316, 0.4675),
        (-0.354, 0.488),
        (-0.485, 0.615),
        (-0.560, 0.658),
        (-0.780, 0.895),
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


def build_ict_head_obj(ict_obj: Path, out_obj: Path) -> tuple[int, int]:
    raw_verts: list[tuple[float, float, float]] = []
    skin_faces_raw: list[list[int]] = []
    cur_m = ""

    for line in ict_obj.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith("v "):
            sp = line.split()
            x, y, z = float(sp[1]), float(sp[2]), float(sp[3])
            px = x * ICT_SCALE
            py = y * ICT_SCALE + ICT_OY
            pz = z * ICT_SCALE + ICT_OZ
            # Slightly lift upper cranium so hair canopy seats seamlessly on top
            if py > 0.22:
                py = 0.22 + (py - 0.22) * 1.12
            # Subtle graceful lower-jaw refinement preserving real ICT anatomical planes
            if -0.48 < py < -0.10 and pz > -0.15:
                t_jaw = smoothstep(-0.10, -0.44, py) * smoothstep(-0.15, 0.22, pz)
                px *= 1.0 - 0.055 * t_jaw
            # Smooth anatomical neck taper cleanly inside Hanfu collar & pearl choker (zero clipping!)
            if py < -0.44:
                t_nk = smoothstep(-0.44, -0.76, py)
                dx = px
                dz = pz + 0.092
                rad = math.hypot(dx, dz)
                target_r = 0.198
                if rad > target_r and rad > 1e-6:
                    blend_r = rad * (1.0 - t_nk * 0.92) + target_r * (t_nk * 0.92)
                    scale_r = blend_r / rad
                    px = dx * scale_r
                    pz = -0.092 + dz * scale_r
            raw_verts.append((px, py, pz))
        elif line.startswith("usemtl "):
            cur_m = line.split(None, 1)[1].strip()
        elif line.startswith("f ") and cur_m in ("M_Face", "M_BackHead"):
            toks = line.split()[1:]
            vids = [int(t.split("/")[0]) - 1 for t in toks]
            # Drop lower chest/shoulder polygons below the bust collar line
            if all(raw_verts[vi][1] < -0.77 for vi in vids):
                continue
            if len(vids) == 3:
                skin_faces_raw.append(vids)
            elif len(vids) == 4:
                skin_faces_raw.append([vids[0], vids[1], vids[2]])
                skin_faces_raw.append([vids[0], vids[2], vids[3]])
            elif len(vids) > 4:
                for k in range(1, len(vids) - 1):
                    skin_faces_raw.append([vids[0], vids[k], vids[k + 1]])

    # Compact used vertices
    remap: dict[int, int] = {}
    verts: list[tuple[float, float, float]] = []
    tris: list[tuple[int, int, int]] = []
    for f in skin_faces_raw:
        tri = []
        for old_i in f:
            if old_i not in remap:
                remap[old_i] = len(verts)
                verts.append(raw_verts[old_i])
            tri.append(remap[old_i])
        tris.append((tri[0], tri[1], tri[2]))

    # Compute unified Nexus studio UVs
    uvs: list[tuple[float, float]] = []
    for px, py, pz in verts:
        th = math.atan2(px, pz + 0.052)
        vf = clamp(y_to_vf_ict(py), 0.088, 0.915)
        u_cyl = 0.5 + th / (2.0 * math.pi)
        u_front = 0.5 + (px / 0.174) * 0.076
        w_uf = smoothstep(1.15, 0.48, abs(th)) * smoothstep(-0.56, -0.38, py)
        u = clamp(u_cyl * (1.0 - w_uf) + u_front * w_uf, 0.0005, 0.9995)
        uvs.append((u, vf))

    # Compute smooth area-weighted vertex normals
    nrms = [[0.0, 0.0, 0.0] for _ in range(len(verts))]
    for ia, ib, ic in tris:
        pa, pb, pc = verts[ia], verts[ib], verts[ic]
        ex1, ey1, ez1 = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
        ex2, ey2, ez2 = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
        nx = ey1 * ez2 - ez1 * ey2
        ny = ez1 * ex2 - ex1 * ez2
        nz = ex1 * ey2 - ey1 * ex2
        for vi in (ia, ib, ic):
            nrms[vi][0] += nx
            nrms[vi][1] += ny
            nrms[vi][2] += nz

    unit_nrms: list[tuple[float, float, float]] = []
    for nx, ny, nz in nrms:
        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
        unit_nrms.append((nx / ln, ny / ln, nz / ln) if ln > 1e-12 else (0.0, 1.0, 0.0))

    lines = [
        "# Nexus Digital Human Head Base (converted from MIT-licensed USC ICT-FaceKit generic_neutral_mesh.obj)",
        "o ScanHeadBase",
        "s 1",
    ]
    for px, py, pz in verts:
        lines.append(f"v {px:.6f} {py:.6f} {pz:.6f}")
    for u, vf in uvs:
        lines.append(f"vt {u:.6f} {vf:.6f}")
    for nx, ny, nz in unit_nrms:
        lines.append(f"vn {nx:.6f} {ny:.6f} {nz:.6f}")
    for ia, ib, ic in tris:
        lines.append(f"f {ia + 1}/{ia + 1}/{ia + 1} {ib + 1}/{ib + 1}/{ib + 1} {ic + 1}/{ic + 1}/{ic + 1}")

    out_obj.parent.mkdir(parents=True, exist_ok=True)
    out_obj.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(verts), len(tris)


def main() -> int:
    repo = Path(__file__).resolve().parents[1]
    ict_root = repo / "build" / "ict-facekit" / "repo"
    ict_obj = ict_root / "FaceXModel" / "generic_neutral_mesh.obj"
    if not ict_obj.is_file():
        raise FileNotFoundError(f"Missing ICT-FaceKit mesh at {ict_obj}")
    lic_src = ict_root / "LICENSE"
    if lic_src.is_file():
        shutil.copy2(lic_src, repo / "examples/face_sculpt_3d/assets/ICT_FaceKit_LICENSE.txt")
    dest = repo / "examples/face_sculpt_3d/assets/scan_head_base.obj"
    nv, nt = build_ict_head_obj(ict_obj, dest)
    print(f"Wrote {dest.name} from ICT-FaceKit: verts={nv} tris={nt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
