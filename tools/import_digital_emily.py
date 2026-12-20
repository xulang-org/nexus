"""Local-only look-dev importer for Digital Emily 2 (The Wikihuman Project, non-commercial).
Place Emily_2_1_OBJ.zip and Emily_2_1_Textures.zip (downloaded from https://vgl.ict.usc.edu/Data/DigitalEmily2/)
into build/digital-emily/, then run:
    python3 tools/import_digital_emily.py

NEVER commit Digital Emily 2 assets to git; all outputs stay under build/digital-emily/ unless --preview-swap is passed."""

from __future__ import annotations
import argparse
import math
from pathlib import Path
import zipfile


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--emily-dir", default="build/digital-emily", help="Directory containing Emily_2_1_OBJ.zip / Textures")
    args = ap.parse_args()

    root = Path(args.emily_dir)
    if not root.is_dir():
        print(f"Directory not found: {root}. Create it and place Emily_2_1_OBJ.zip & Emily_2_1_Textures.zip inside.")
        return 1

    for zname in ("Emily_2_1_OBJ.zip", "Emily_2_1_Textures.zip"):
        zp = root / zname
        if zp.is_file():
            out_sub = root / zp.stem
            if not out_sub.exists():
                print(f"Extracting {zp} -> {out_sub} ...")
                with zipfile.ZipFile(zp, "r") as zf:
                    zf.extractall(out_sub)

    objs = sorted(root.rglob("*.obj"))
    if not objs:
        print(f"No .obj found in {root}. Download Emily_2_1_OBJ.zip from https://vgl.ict.usc.edu/Data/DigitalEmily2/")
        return 1

    src_obj = max(objs, key=lambda p: p.stat().st_size)
    verts = []
    for line in src_obj.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith("v "):
            sp = line.split()
            verts.append((float(sp[1]), float(sp[2]), float(sp[3])))
    xs = [p[0] for p in verts]
    ys = [p[1] for p in verts]
    zs = [p[2] for p in verts]
    print(f"Found Digital Emily OBJ: {src_obj} (verts={len(verts)})")
    print(f"  Bounds: x=[{min(xs):.3f},{max(xs):.3f}] y=[{min(ys):.3f},{max(ys):.3f}] z=[{min(zs):.3f},{max(zs):.3f}]")
    texs = sorted(list(root.rglob("*.png")) + list(root.rglob("*.jpg")) + list(root.rglob("*.tif")) + list(root.rglob("*.exr")))
    print(f"  Found {len(texs)} texture maps under {root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
