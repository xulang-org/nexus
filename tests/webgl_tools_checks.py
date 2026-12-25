#!/usr/bin/env python3
"""Tests for nexus/tools/gen_state_codec.py and nexus/tools/bake_nxh1.py."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import bake_nxh1  # noqa: E402
import gen_state_codec  # noqa: E402


def find_xu() -> str:
    env_xu = os.environ.get("XU")
    if env_xu and Path(env_xu).is_file():
        return env_xu
    local = ROOT.parent / "xu" / "bin" / "xu"
    if local.is_file():
        return str(local)
    found = shutil.which("xu")
    if found:
        return found
    raise SystemExit("Xu compiler not found")


def test_gen_state_codec() -> None:
    xu = find_xu()
    sdk_root = Path(xu).resolve().parent.parent
    env = os.environ.copy()
    env["XU_ROOT"] = str(sdk_root)
    env["XU_STDLIB_ROOT"] = str(sdk_root / "src")
    env["XUPATH"] = ":".join([str(sdk_root / "packages"), str(sdk_root / "src"), str(ROOT.parent)])
    env["PATH"] = f"{sdk_root / 'bin'}:{env.get('PATH', '')}"

    schema = {
        "package": "main",
        "state_struct": "DemoState",
        "init_fn": "new_demo_state()",
        "magic": "DM01",
        "version": 1,
        "fields": [
            {"name": "active", "type": "bool"},
            {"name": "night", "type": "bool"},
            {"name": "score", "type": "i32"},
            {"name": "yaw", "type": "f32"},
            {"name": "pos", "type": "vec3"},
            {"name": "rot", "type": "quat"},
            {"name": "tag", "type": "str"},
            {"name": "items", "type": "[]i32", "max_len": 16},
        ],
    }

    with tempfile.TemporaryDirectory(prefix="nexus-codec-gen-") as td:
        tdir = Path(td)
        (tdir / "xu.xun").write_text(
            "module: example/codec_test\n"
            "version: !ver 0.1.0\n"
            "xu: !ver 0.20.5\n"
            "require:\n"
            f'  "github.com/xulang-org/nexus": file:{ROOT}\n',
            encoding="utf-8",
        )
        (tdir / "schema.json").write_text(json.dumps(schema), encoding="utf-8")
        codec_code = gen_state_codec.generate_codec_xu(schema)
        codec_code = codec_code.replace('@"main"', "@main")
        (tdir / "codec.xu").write_text(codec_code, encoding="utf-8")
        (tdir / "main.xu").write_text(
            '@main\n\n'
            'fm #"github.com/xulang-org/nexus/foundation/math"\n'
            '#errors\n'
            'struct DemoState {\n'
            '    active bool\n'
            '    night bool\n'
            '    score int\n'
            '    yaw f64\n'
            '    pos fm.Vec3\n'
            '    rot fm.Quaternion\n'
            '    tag string\n'
            '    items []int\n'
            '}\n'
            'fn new_demo_state() DemoState {\n'
            '    << DemoState{active: false, night: false, score: 0, yaw: 0.0, pos: fm.vec3(0.0, 0.0, 0.0), rot: fm.quat_identity(), tag: "", items: []int{}}\n'
            '}\n'
            'fn run_demo() int {\n'
            '    st := DemoState{active: true, night: true, score: 777, yaw: 1.5, pos: fm.vec3(1.0, 2.0, 3.0), rot: fm.quat_identity(), tag: "eggy", items: [4, 5, 6]}\n'
            '    raw := encode_state(&st) >>>\n'
            '    got := decode_state(&raw) >>>\n'
            '    if !got.active || !got.night || got.score != 777 || got.tag != "eggy" || got.items.len != 3 || got.items[2] != 6 {\n'
            '        >> errors.new("roundtrip mismatch")\n'
            '    }\n'
            '    println("OK codec roundtrip")\n'
            '    << 0\n'
            '}\n'
            'fn main() int {\n'
            '    run_demo() >>> (err) {\n'
            '        eprintln(err.msg())\n'
            '        << 1\n'
            '    }\n'
            '    << 0\n'
            '}\n',
            encoding="utf-8",
        )
        subprocess.run([xu, "run", str(tdir)], cwd=str(tdir), env=env, check=True)


def test_bake_nxh1() -> None:
    mb_box = bake_nxh1.Nxh1MeshBuilder()
    mb_box.add_chamfered_box(0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 0.08, 0xFF8844FF)
    mb_sph = bake_nxh1.Nxh1MeshBuilder()
    mb_sph.add_sphere(0.0, 0.0, 0.0, 0.5, 10, 6, 0x44AAFFFF)

    with tempfile.TemporaryDirectory(prefix="nexus-nxh1-") as td:
        tdir = Path(td)
        obj_path = tdir / "tri.obj"
        obj_path.write_text(
            "v 0 0 0\nv 1 0 0\nv 0 1 0\nv 1 1 0\n"
            "vt 0 0\nvt 1 0\nvt 0 1\nvt 1 1\n"
            "f 1/1 2/2 4/4 3/3\n",
            encoding="utf-8",
        )
        mb_obj = bake_nxh1.load_obj_as_builder(obj_path)
        blob = bake_nxh1.pack_nxh1({1: mb_box, 2: mb_sph, 3: mb_obj})
        unpacked = bake_nxh1.unpack_nxh1(blob)
        assert len(unpacked) == 3, unpacked
        assert unpacked[0]["arch_id"] == 1 and unpacked[0]["ic"] == 44 * 3
        assert unpacked[2]["arch_id"] == 3 and unpacked[2]["ic"] == 6

        bin_path = tdir / "hero.bin"
        bin_path.write_bytes(blob)
        js = (
            "const fs = require('node:fs');"
            f"const r3d = require({json.dumps(str(ROOT / 'platform/webgl/renderer3d.js'))});"
            f"const pack = r3d.parseNxh1Pack(fs.readFileSync({json.dumps(str(bin_path))}));"
            "if (pack.meshCount !== 3 || pack.meshes[0].archId !== 1 || pack.meshes[2].ic !== 6) process.exit(2);"
        )
        subprocess.run(["node", "-e", js], check=True)


def main() -> int:
    test_gen_state_codec()
    test_bake_nxh1()
    print("PASS: webgl_tools_checks (gen_state_codec + bake_nxh1 Python/JS parity)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
