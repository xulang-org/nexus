"""Generates a seamless, tileable 512x512 anatomical human skin micro-pore & dermal-ridge
detail map (examples/face_sculpt_3d/assets/skin_detail_micro.png):
  R, G: tangent-space micro-normal (fine dermal ridges + circular pore walls)
  B:    pore cavity ambient occlusion (subtle dark micro-pits)
  A:    micro-roughness modulation (slightly glossier ridges, matte pore pits)"""

from __future__ import annotations
import math
from pathlib import Path
import struct
import zlib


def write_png_rgba(path: Path, width: int, height: int, raw_rows: bytearray) -> None:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(raw_rows), level=6)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def hash2i(ix: int, iy: int, seed: int) -> float:
    n = (ix * 374761393 + iy * 668265263 + seed * 1442695041) & 0x7FFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0x7FFFFFFF
    n = (n ^ (n >> 16)) & 0x7FFFFFFF
    return n / 2147483647.0


def tile_vnoise(u: float, v: float, period: int, seed: int) -> float:
    x = u * period
    y = v * period
    ix = int(math.floor(x))
    iy = int(math.floor(y))
    fx = x - ix
    fy = y - iy
    ux = fx * fx * (3.0 - 2.0 * fx)
    uy = fy * fy * (3.0 - 2.0 * fy)
    x0, x1 = ix % period, (ix + 1) % period
    y0, y1 = iy % period, (iy + 1) % period
    v00 = hash2i(x0, y0, seed)
    v10 = hash2i(x1, y0, seed)
    v01 = hash2i(x0, y1, seed)
    v11 = hash2i(x1, y1, seed)
    return (v00 * (1.0 - ux) + v10 * ux) * (1.0 - uy) + (v01 * (1.0 - ux) + v11 * ux) * uy


def build_skin_micro_pore_map(out_path: Path, size: int = 512) -> None:
    # Precompute tileable Voronoi pore centers on a 24x24 grid
    grid = 24
    pts: list[list[tuple[float, float, float]]] = [[(0.0, 0.0, 1.0)] * grid for _ in range(grid)]
    for gy in range(grid):
        for gx in range(grid):
            ox = 0.16 + 0.68 * hash2i(gx, gy, 101)
            oy = 0.16 + 0.68 * hash2i(gx, gy, 211)
            rad = 0.13 + 0.10 * hash2i(gx, gy, 307)
            pts[gy][gx] = (gx + ox, gy + oy, rad)

    # Secondary fine micro-grain Voronoi grid (48x48) for dermal triangulation ridges
    grid2 = 48
    pts2: list[list[tuple[float, float]]] = [[(0.0, 0.0)] * grid2 for _ in range(grid2)]
    for gy in range(grid2):
        for gx in range(grid2):
            pts2[gy][gx] = (gx + 0.15 + 0.70 * hash2i(gx, gy, 419), gy + 0.15 + 0.70 * hash2i(gx, gy, 523))

    h_buf = [0.0] * (size * size)
    cav_buf = [1.0] * (size * size)

    for iy in range(size):
        v = iy / size
        gv = v * grid
        g2v = v * grid2
        cy1 = int(math.floor(gv))
        cy2 = int(math.floor(g2v))
        row_off = iy * size
        for ix in range(size):
            u = ix / size
            gu = u * grid
            g2u = u * grid2
            cx1 = int(math.floor(gu))
            cx2 = int(math.floor(g2u))

            # 1. Circular skin pores (Gaussian pits at Voronoi centers)
            pore_pit = 0.0
            for dy in (-1, 0, 1):
                ny = (cy1 + dy) % grid
                for dx in (-1, 0, 1):
                    nx = (cx1 + dx) % grid
                    px, py, pr = pts[ny][nx]
                    ddx = gu - (px + (cx1 + dx - nx))
                    ddy = gv - (py + (cy1 + dy - ny))
                    d2 = ddx * ddx + ddy * ddy
                    q = d2 / (pr * pr)
                    if q < 6.0:
                        pore_pit = max(pore_pit, math.exp(-1.8 * q))

            # 2. Micro-cell dermal triangulation ridges (F2 - F1 cellular borders)
            d_min1 = 1e9
            d_min2 = 1e9
            for dy in (-1, 0, 1):
                ny = (cy2 + dy) % grid2
                for dx in (-1, 0, 1):
                    nx = (cx2 + dx) % grid2
                    px, py = pts2[ny][nx]
                    ddx = g2u - (px + (cx2 + dx - nx))
                    ddy = g2v - (py + (cy2 + dy - ny))
                    d = math.sqrt(ddx * ddx + ddy * ddy)
                    if d < d_min1:
                        d_min2 = d_min1
                        d_min1 = d
                    elif d < d_min2:
                        d_min2 = d
            ridge_edge = min(1.0, (d_min2 - d_min1) * 2.8)
            micro_cell = 0.55 * ridge_edge + 0.45 * tile_vnoise(u, v, 32, 709)

            h = micro_cell * 0.42 - pore_pit * 0.82
            h_buf[row_off + ix] = h
            cav_buf[row_off + ix] = max(0.45, 1.0 - 0.46 * pore_pit - 0.10 * (1.0 - ridge_edge))

    raw = bytearray()
    for iy in range(size):
        raw.append(0)
        ym = (iy - 1) % size
        yp = (iy + 1) % size
        row_off = iy * size
        for ix in range(size):
            xm = (ix - 1) % size
            xp = (ix + 1) % size
            dx = (h_buf[row_off + xp] - h_buf[row_off + xm]) * 2.1
            dy = (h_buf[yp * size + ix] - h_buf[ym * size + ix]) * 2.1
            inv = 1.0 / math.sqrt(dx * dx + dy * dy + 1.0)
            nx_b = max(0, min(255, int(round((-dx * inv * 0.5 + 0.5) * 255.0))))
            ny_b = max(0, min(255, int(round((-dy * inv * 0.5 + 0.5) * 255.0))))
            cav_b = max(0, min(255, int(round(cav_buf[row_off + ix] * 255.0))))
            # Roughness delta centered at 128: pores slightly rougher (+), ridges slightly smoother (-)
            r_mod = 0.5 + (1.0 - cav_buf[row_off + ix]) * 0.55 - (h_buf[row_off + ix] * 0.22)
            r_b = max(0, min(255, int(round(max(0.0, min(1.0, r_mod)) * 255.0))))
            raw.extend((nx_b, ny_b, cav_b, r_b))

    write_png_rgba(out_path, size, size, raw)
    print(f"Wrote {out_path} ({size}x{size})")


if __name__ == "__main__":
    dest = Path(__file__).resolve().parents[1] / "examples/face_sculpt_3d/assets/skin_detail_micro.png"
    build_skin_micro_pore_map(dest, 512)
