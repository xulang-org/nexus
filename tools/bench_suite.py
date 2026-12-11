#!/usr/bin/env python3
"""Automated headless millisecond benchmark & regression suite for Nexus Engine."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def run_timed(cmd: list[str], cwd: Path = ROOT) -> tuple[float, str]:
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if proc.returncode != 0:
        raise RuntimeError(f"Benchmark failed ({proc.returncode}): {' '.join(cmd)}\n{proc.stdout}")
    return elapsed_ms, proc.stdout.strip()


def median_ms(cmd: list[str], runs: int) -> float:
    samples = [run_timed(cmd)[0] for _ in range(max(1, runs))]
    samples.sort()
    return samples[len(samples) // 2]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Nexus headless performance benchmark suite.")
    parser.add_argument("--runs", type=int, default=1, help="Number of timed runs per target (median reported)")
    parser.add_argument("--quick", action="store_true", help="Skip full 8-group face-sculpt-3d-checks wrapper")
    parser.add_argument("--json", type=Path, default=None, help="Optional path to write JSON benchmark report")
    args = parser.parse_args()

    face_bin = str(ROOT / "build/nexus-face-sculpt-3d")
    tmp_dir = ROOT / "build/_bench_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    # Warm AMFI code-signature cache once before timed measurements.
    run_timed([face_bin, "--hidden", "--frames", "1"])

    suites: list[tuple[str, list[str]]] = [
        ("glb-obj-roundtrip-checks", [str(ROOT / "build/glb-obj-roundtrip-checks")]),
        ("project-import-checks", [str(ROOT / "build/project-import-checks")]),
        ("tetris-3d-checks", [str(ROOT / "build/tetris-3d-checks")]),
        ("G0-self-test", [face_bin, "--self-test", "--export-dir", str(tmp_dir / "g0")]),
        ("G1-classic-8f", [face_bin, "--hidden", "--preset", "classic", "--closeup", "--frames", "8", "--capture", str(tmp_dir / "g1.png")]),
        ("G2-classic-24f", [face_bin, "--hidden", "--preset", "classic", "--closeup", "--frames", "24", "--capture", str(tmp_dir / "g2.png")]),
        ("G3-export-all-4f", [face_bin, "--hidden", "--preset", "classic", "--closeup", "--export-dir", str(tmp_dir / "g3"), "--export-all", "--frames", "4"]),
        ("G4-autoplay-32f", [face_bin, "--hidden", "--autoplay", "--frames", "32"]),
        ("G5-soft-eyes-8f", [face_bin, "--hidden", "--backend", "software", "--preset", "youthful", "--part", "3", "--frames", "8", "--capture", str(tmp_dir / "g5.png")]),
        ("G6-photo-dna-8f", [face_bin, "--hidden", "--backend", "software", "--export-dir", str(tmp_dir / "g6"), "--photo", "sample", "--save-dna", str(tmp_dir / "g6/dna.json"), "--export", str(tmp_dir / "g6/face.glb"), "--frames", "8", "--capture", str(tmp_dir / "g6.png")]),
    ]
    if not args.quick:
        suites.append(("face-sculpt-3d-checks", [str(ROOT / "build/face-sculpt-3d-checks")]))

    results: dict[str, float] = {}
    try:
        for name, cmd in suites:
            ms = round(median_ms(cmd, args.runs), 2)
            results[name] = ms
            print(f"{name:26s}: {ms:8.2f} ms", flush=True)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"results_ms": results}, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
