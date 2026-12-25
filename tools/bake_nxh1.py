#!/usr/bin/env python3
"""Reusable offline NXH1 quantized hero mesh baker & inspector (pure Python 3 stdlib).

NXH1 wire layout (little-endian):
  Header: b"NXH1" (4B) + mesh_count (u32)
  Each mesh:
    arch_id (u32) + vc (u32) + ic (u32)
    vc * 20B: pos(3*i16 / 2048.0), nrm(3*i16 / 32767.0), uv(2*u16 / 65535.0), rgba8(4*u8)
    ic * 2B (u16) [+ 2B zero pad if ic is odd]
"""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import struct

NXH1_MAGIC = b"NXH1"
POS_SCALE = 2048.0
NRM_SCALE = 32767.0
UV_SCALE = 65535.0


def rgba_tuple(hex_col: int) -> tuple[int, int, int, int]:
    return (
        (hex_col >> 24) & 255,
        (hex_col >> 16) & 255,
        (hex_col >> 8) & 255,
        hex_col & 255,
    )


def _clamp_i16(val: float, scale: float) -> int:
    q = int(round(val * scale))
    if q < -32767:
        return -32767
    if q > 32767:
        return 32767
    return q


def _clamp_u16(val: float) -> int:
    clamped = 0.0 if val < 0.0 else (1.0 if val > 1.0 else val)
    return int(round(clamped * UV_SCALE))


class Nxh1MeshBuilder:
    def __init__(self) -> None:
        self.pos: list[tuple[float, float, float]] = []
        self.nrm: list[tuple[float, float, float]] = []
        self.uv: list[tuple[float, float]] = []
        self.col: list[tuple[int, int, int, int]] = []
        self.idx: list[int] = []

    def add_vert(
        self,
        p: tuple[float, float, float],
        n: tuple[float, float, float],
        col_hex: int = 0xFFFFFFFF,
        uv: tuple[float, float] = (0.0, 0.0),
    ) -> int:
        nx, ny, nz = float(n[0]), float(n[1]), float(n[2])
        nl = math.sqrt(nx * nx + ny * ny + nz * nz)
        if nl < 1e-6:
            nx, ny, nz = 0.0, 1.0, 0.0
        else:
            nx, ny, nz = nx / nl, ny / nl, nz / nl
        vi = len(self.pos)
        self.pos.append((float(p[0]), float(p[1]), float(p[2])))
        self.nrm.append((nx, ny, nz))
        self.uv.append((float(uv[0]), float(uv[1])))
        self.col.append(rgba_tuple(col_hex))
        return vi

    def add_tri(self, a: int, b: int, c: int) -> None:
        self.idx.extend((a, b, c))

    def add_quad(self, a, b, c, d, n, col_hex: int = 0xFFFFFFFF, uvs=None) -> None:
        if uvs is None:
            uvs = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
        i0 = self.add_vert(a, n, col_hex, uvs[0])
        i1 = self.add_vert(b, n, col_hex, uvs[1])
        i2 = self.add_vert(c, n, col_hex, uvs[2])
        i3 = self.add_vert(d, n, col_hex, uvs[3])
        self.add_tri(i0, i1, i2)
        self.add_tri(i0, i2, i3)

    def add_box(self, cx: float, cy: float, cz: float, sx: float, sy: float, sz: float, col_hex: int = 0xFFFFFFFF) -> None:
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        p000 = (cx - hx, cy - hy, cz - hz)
        p100 = (cx + hx, cy - hy, cz - hz)
        p110 = (cx + hx, cy + hy, cz - hz)
        p010 = (cx - hx, cy + hy, cz - hz)
        p001 = (cx - hx, cy - hy, cz + hz)
        p101 = (cx + hx, cy - hy, cz + hz)
        p111 = (cx + hx, cy + hy, cz + hz)
        p011 = (cx - hx, cy + hy, cz + hz)
        self.add_quad(p001, p101, p111, p011, (0, 0, 1), col_hex)
        self.add_quad(p100, p000, p010, p110, (0, 0, -1), col_hex)
        self.add_quad(p101, p100, p110, p111, (1, 0, 0), col_hex)
        self.add_quad(p000, p001, p011, p010, (-1, 0, 0), col_hex)
        self.add_quad(p011, p111, p110, p010, (0, 1, 0), col_hex)
        self.add_quad(p000, p100, p101, p001, (0, -1, 0), col_hex)

    def add_chamfered_box(
        self,
        cx: float,
        cy: float,
        cz: float,
        sx: float,
        sy: float,
        sz: float,
        bevel: float,
        col_hex: int = 0xFFFFFFFF,
    ) -> None:
        hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
        bv = max(0.001, min(bevel, hx * 0.42, hy * 0.42, hz * 0.42))
        ix, iy, iz = hx - bv, hy - bv, hz - bv
        self.add_quad((cx - ix, cy - iy, cz + hz), (cx + ix, cy - iy, cz + hz), (cx + ix, cy + iy, cz + hz), (cx - ix, cy + iy, cz + hz), (0, 0, 1), col_hex)
        self.add_quad((cx + ix, cy - iy, cz - hz), (cx - ix, cy - iy, cz - hz), (cx - ix, cy + iy, cz - hz), (cx + ix, cy + iy, cz - hz), (0, 0, -1), col_hex)
        self.add_quad((cx + hx, cy - iy, cz + iz), (cx + hx, cy - iy, cz - iz), (cx + hx, cy + iy, cz - iz), (cx + hx, cy + iy, cz + iz), (1, 0, 0), col_hex)
        self.add_quad((cx - hx, cy - iy, cz - iz), (cx - hx, cy - iy, cz + iz), (cx - hx, cy + iy, cz + iz), (cx - hx, cy + iy, cz - iz), (-1, 0, 0), col_hex)
        self.add_quad((cx - ix, cy + hy, cz + iz), (cx + ix, cy + hy, cz + iz), (cx + ix, cy + hy, cz - iz), (cx - ix, cy + hy, cz - iz), (0, 1, 0), col_hex)
        self.add_quad((cx - ix, cy - hy, cz - iz), (cx + ix, cy - hy, cz - iz), (cx + ix, cy - hy, cz + iz), (cx - ix, cy - hy, cz + iz), (0, -1, 0), col_hex)

        s2 = 0.7071067811865476
        self.add_quad((cx - ix, cy + iy, cz + hz), (cx + ix, cy + iy, cz + hz), (cx + ix, cy + hy, cz + iz), (cx - ix, cy + hy, cz + iz), (0, s2, s2), col_hex)
        self.add_quad((cx + ix, cy + iy, cz - hz), (cx - ix, cy + iy, cz - hz), (cx - ix, cy + hy, cz - iz), (cx + ix, cy + hy, cz - iz), (0, s2, -s2), col_hex)
        self.add_quad((cx + hx, cy + iy, cz + iz), (cx + hx, cy + iy, cz - iz), (cx + ix, cy + hy, cz - iz), (cx + ix, cy + hy, cz + iz), (s2, s2, 0), col_hex)
        self.add_quad((cx - hx, cy + iy, cz - iz), (cx - hx, cy + iy, cz + iz), (cx - ix, cy + hy, cz + iz), (cx - ix, cy + hy, cz - iz), (-s2, s2, 0), col_hex)

        self.add_quad((cx - ix, cy - hy, cz + iz), (cx + ix, cy - hy, cz + iz), (cx + ix, cy - iy, cz + hz), (cx - ix, cy - iy, cz + hz), (0, -s2, s2), col_hex)
        self.add_quad((cx + ix, cy - hy, cz - iz), (cx - ix, cy - hy, cz - iz), (cx - ix, cy - iy, cz - hz), (cx + ix, cy - iy, cz - hz), (0, -s2, -s2), col_hex)
        self.add_quad((cx + ix, cy - hy, cz + iz), (cx + ix, cy - hy, cz - iz), (cx + hx, cy - iy, cz - iz), (cx + hx, cy - iy, cz + iz), (s2, -s2, 0), col_hex)
        self.add_quad((cx - hx, cy - iy, cz + iz), (cx - hx, cy - iy, cz - iz), (cx - ix, cy - hy, cz - iz), (cx - ix, cy - hy, cz + iz), (-s2, -s2, 0), col_hex)

        self.add_quad((cx + ix, cy - iy, cz + hz), (cx + hx, cy - iy, cz + iz), (cx + hx, cy + iy, cz + iz), (cx + ix, cy + iy, cz + hz), (s2, 0, s2), col_hex)
        self.add_quad((cx - hx, cy - iy, cz + iz), (cx - ix, cy - iy, cz + hz), (cx - ix, cy + iy, cz + hz), (cx - hx, cy + iy, cz + iz), (-s2, 0, s2), col_hex)
        self.add_quad((cx + hx, cy - iy, cz - iz), (cx + ix, cy - iy, cz - hz), (cx + ix, cy + iy, cz - hz), (cx + hx, cy + iy, cz - iz), (s2, 0, -s2), col_hex)
        self.add_quad((cx - ix, cy - iy, cz - hz), (cx - hx, cy - iy, cz - iz), (cx - hx, cy + iy, cz - iz), (cx - ix, cy + iy, cz - hz), (-s2, 0, -s2), col_hex)

        s3 = 0.5773502691896258
        for sx_s in (-1.0, 1.0):
            for sy_s in (-1.0, 1.0):
                for sz_s in (-1.0, 1.0):
                    pa = (cx + sx_s * ix, cy + sy_s * iy, cz + sz_s * hz)
                    pb = (cx + sx_s * hx, cy + sy_s * iy, cz + sz_s * iz)
                    pc = (cx + sx_s * ix, cy + sy_s * hy, cz + sz_s * iz)
                    n = (sx_s * s3, sy_s * s3, sz_s * s3)
                    e1 = (pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2])
                    e2 = (pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2])
                    tn = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
                    i0 = self.add_vert(pa, n, col_hex)
                    i1 = self.add_vert(pb, n, col_hex)
                    i2 = self.add_vert(pc, n, col_hex)
                    if tn[0] * n[0] + tn[1] * n[1] + tn[2] * n[2] >= 0.0:
                        self.add_tri(i0, i1, i2)
                    else:
                        self.add_tri(i0, i2, i1)

    def add_sphere(self, cx: float, cy: float, cz: float, radius: float, segments: int = 12, rings: int = 8, col_hex: int = 0xFFFFFFFF) -> None:
        base = len(self.pos)
        for r in range(rings + 1):
            lat = (r / rings) * math.pi
            sl, cl = math.sin(lat), math.cos(lat)
            for s in range(segments + 1):
                lon = (s / segments) * 2.0 * math.pi
                n = (sl * math.cos(lon), cl, sl * math.sin(lon))
                p = (cx + n[0] * radius, cy + n[1] * radius, cz + n[2] * radius)
                self.add_vert(p, n, col_hex, (s / segments, r / rings))
        stride = segments + 1
        for r in range(rings):
            for s in range(segments):
                a = base + r * stride + s
                b = a + stride
                if r > 0:
                    self.add_tri(a, a + 1, b)
                if r < rings - 1:
                    self.add_tri(a + 1, b + 1, b)

    def add_cylinder(self, cx: float, cy: float, cz: float, r_top: float, r_bot: float, height: float, segments: int = 12, col_hex: int = 0xFFFFFFFF) -> None:
        hy = height * 0.5
        base = len(self.pos)
        slope = r_bot - r_top
        nlen = math.sqrt(height * height + slope * slope) or 1.0
        nr, ny = height / nlen, slope / nlen
        for i in range(segments + 1):
            ang = (i / segments) * 2.0 * math.pi
            ca, sa = math.cos(ang), math.sin(ang)
            n = (nr * ca, ny, nr * sa)
            self.add_vert((cx + r_bot * ca, cy - hy, cz + r_bot * sa), n, col_hex, (i / segments, 1.0))
            self.add_vert((cx + r_top * ca, cy + hy, cz + r_top * sa), n, col_hex, (i / segments, 0.0))
        for i in range(segments):
            a = base + i * 2
            self.add_tri(a, a + 1, a + 2)
            self.add_tri(a + 1, a + 3, a + 2)

    def compute_smooth_normals(self) -> None:
        nv = len(self.pos)
        acc = [[0.0, 0.0, 0.0] for _ in range(nv)]
        for k in range(0, len(self.idx), 3):
            ia, ib, ic = self.idx[k], self.idx[k + 1], self.idx[k + 2]
            pa, pb, pc = self.pos[ia], self.pos[ib], self.pos[ic]
            e1 = (pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2])
            e2 = (pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2])
            fn = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
            for vi in (ia, ib, ic):
                acc[vi][0] += fn[0]
                acc[vi][1] += fn[1]
                acc[vi][2] += fn[2]
        for vi in range(nv):
            ax, ay, az = acc[vi]
            ln = math.sqrt(ax * ax + ay * ay + az * az)
            self.nrm[vi] = (ax / ln, ay / ln, az / ln) if ln > 1e-8 else (0.0, 1.0, 0.0)


def load_obj_as_builder(obj_path: Path, color_hex: int = 0xFFFFFFFF, scale: float = 1.0) -> Nxh1MeshBuilder:
    positions: list[tuple[float, float, float]] = []
    uvs: list[tuple[float, float]] = []
    normals: list[tuple[float, float, float]] = []
    mb = Nxh1MeshBuilder()
    vert_map: dict[tuple[int, int, int], int] = {}

    def resolve_idx(tok: str, length: int) -> int:
        if not tok:
            return -1
        i = int(tok)
        return i - 1 if i > 0 else length + i

    for raw in obj_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        tag = parts[0]
        if tag == "v" and len(parts) >= 4:
            positions.append((float(parts[1]) * scale, float(parts[2]) * scale, float(parts[3]) * scale))
        elif tag == "vt" and len(parts) >= 3:
            uvs.append((float(parts[1]), float(parts[2])))
        elif tag == "vn" and len(parts) >= 4:
            normals.append((float(parts[1]), float(parts[2]), float(parts[3])))
        elif tag == "f" and len(parts) >= 4:
            face_verts: list[int] = []
            for spec in parts[1:]:
                segs = spec.split("/")
                pi = resolve_idx(segs[0], len(positions))
                ti = resolve_idx(segs[1], len(uvs)) if len(segs) > 1 and segs[1] else -1
                ni = resolve_idx(segs[2], len(normals)) if len(segs) > 2 and segs[2] else -1
                key = (pi, ti, ni)
                vi = vert_map.get(key)
                if vi is None:
                    p = positions[pi]
                    uv = uvs[ti] if 0 <= ti < len(uvs) else (0.0, 0.0)
                    n = normals[ni] if 0 <= ni < len(normals) else (0.0, 1.0, 0.0)
                    vi = mb.add_vert(p, n, color_hex, uv)
                    vert_map[key] = vi
                face_verts.append(vi)
            for fi in range(1, len(face_verts) - 1):
                mb.add_tri(face_verts[0], face_verts[fi], face_verts[fi + 1])

    if not normals and mb.pos:
        mb.compute_smooth_normals()
    return mb


def pack_nxh1(entries: dict[int, Nxh1MeshBuilder]) -> bytes:
    items = sorted(entries.items(), key=lambda kv: kv[0])
    out = bytearray(NXH1_MAGIC)
    out.extend(struct.pack("<I", len(items)))
    for arch_id, mb in items:
        vc = len(mb.pos)
        ic = len(mb.idx)
        if vc > 65535 or ic % 3 != 0:
            raise ValueError(f"NXH1 arch {arch_id}: invalid vertex/index counts (vc={vc}, ic={ic})")
        out.extend(struct.pack("<III", arch_id, vc, ic))
        for i in range(vc):
            px, py, pz = mb.pos[i]
            nx, ny, nz = mb.nrm[i]
            u, v = mb.uv[i]
            r, g, b, a = mb.col[i]
            out.extend(
                struct.pack(
                    "<hhhhhhHHBBBB",
                    _clamp_i16(px, POS_SCALE),
                    _clamp_i16(py, POS_SCALE),
                    _clamp_i16(pz, POS_SCALE),
                    _clamp_i16(nx, NRM_SCALE),
                    _clamp_i16(ny, NRM_SCALE),
                    _clamp_i16(nz, NRM_SCALE),
                    _clamp_u16(u),
                    _clamp_u16(v),
                    r,
                    g,
                    b,
                    a,
                )
            )
        for idx in mb.idx:
            if idx < 0 or idx >= vc:
                raise ValueError(f"NXH1 arch {arch_id}: index {idx} out of range [0, {vc})")
            out.extend(struct.pack("<H", idx))
        if (ic & 1) != 0:
            out.extend(b"\x00\x00")
    return bytes(out)


def unpack_nxh1(blob: bytes) -> list[dict]:
    if len(blob) < 8 or blob[:4] != NXH1_MAGIC:
        raise ValueError("Invalid NXH1 magic or header")
    (mesh_count,) = struct.unpack_from("<I", blob, 4)
    off = 8
    result: list[dict] = []
    for _ in range(mesh_count):
        if off + 12 > len(blob):
            raise ValueError("Truncated NXH1 mesh header")
        arch_id, vc, ic = struct.unpack_from("<III", blob, off)
        off += 12
        vlen = vc * 20
        ilen = ic * 2
        pad = 2 if (ic & 1) else 0
        if off + vlen + ilen + pad > len(blob):
            raise ValueError(f"Truncated NXH1 payload for arch {arch_id}")
        off += vlen + ilen + pad
        result.append({"arch_id": arch_id, "vc": vc, "ic": ic})
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--obj", action="append", default=[], help="Spec '<arch_id>=<path.obj>'")
    parser.add_argument("--out", type=Path, help="Output NXH1 binary path")
    parser.add_argument("--verify", type=Path, help="Inspect and verify an existing NXH1 file")
    args = parser.parse_args()

    if args.verify:
        meshes = unpack_nxh1(args.verify.read_bytes())
        print(f"OK: {args.verify} ({len(meshes)} meshes)")
        for m in meshes:
            print(f"  arch={m['arch_id']:3d} vc={m['vc']:5d} ic={m['ic']:5d}")
        return 0

    if not args.obj or not args.out:
        parser.error("provide --obj <id>=<file> and --out <file>, or --verify <file>")

    entries: dict[int, Nxh1MeshBuilder] = {}
    for spec in args.obj:
        id_str, path_str = spec.split("=", 1)
        entries[int(id_str)] = load_obj_as_builder(Path(path_str))
    blob = pack_nxh1(entries)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(blob)
    print(f"Wrote {args.out} ({len(entries)} meshes, {len(blob)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
