#!/usr/bin/env python3
"""Unified WebGL/Wasm app builder for Douyin Xiaozhan, WeChat Mini Game, Douyin Mini Game, and Web."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Iterable

ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import minigame_fortify as mf  # noqa: E402
import webgl_sdk  # noqa: E402

DEFAULT_BUDGETS = {
    "wechat-game": 4_000_000,
    "douyin-game": 4_000_000,
    "xiaozhan": 50 * 1024 * 1024,
    "web": 20 * 1024 * 1024,
}
DEFAULT_FORBIDDEN_EXTS = frozenset({".xu", ".py", ".wav", ".ogg", ".woff2", ".md"})
DEFAULT_EXPORTS = ("nexus_session_init", "nexus_session_step", "nexus_session_load")
IDE_PRESERVE_NAMES = frozenset({".douyin-interact-bridge-cli", "project.private.config.json", ".DS_Store"})


def find_xu_sdk(explicit_xu: Path | None = None, workspace_root: Path | None = None) -> tuple[Path, Path]:
    if explicit_xu:
        xu_bin = explicit_xu.resolve()
        return xu_bin, xu_bin.parent.parent
    env_xu = os.environ.get("XU")
    if env_xu and Path(env_xu).is_file():
        xu_bin = Path(env_xu).resolve()
        return xu_bin, xu_bin.parent.parent
    candidates: list[Path] = []
    if workspace_root:
        candidates.append(workspace_root / "xu" / "bin" / "xu")
    candidates.append(ROOT.parent / "xu" / "bin" / "xu")
    for cand in candidates:
        if cand.is_file():
            return cand.resolve(), cand.resolve().parent.parent
    found = shutil.which("xu")
    if found:
        xu_bin = Path(found).resolve()
        return xu_bin, xu_bin.parent.parent
    raise SystemExit("Xu compiler not found; set XU or pass --xu /path/to/xu/bin/xu")


def find_xiaozhan_cli() -> str:
    found = shutil.which("douyin-interact-bridge-cli")
    if found:
        return found
    fallback = Path.home() / ".local" / "bin" / "douyin-interact-bridge-cli"
    if fallback.is_file():
        return str(fallback)
    raise SystemExit("douyin-interact-bridge-cli not found in PATH or ~/.local/bin")


def compile_wasm(
    project_root: Path,
    entry_xu: Path,
    out_wasm: Path,
    *,
    exports: Iterable[str] = DEFAULT_EXPORTS,
    xu_bin: Path | None = None,
    workspace_root: Path | None = None,
    opt_size: str = "z",
    strip: bool = True,
    max_locals_limit: int = 900,
) -> int:
    resolved_xu, sdk_root = find_xu_sdk(xu_bin, workspace_root)
    env = os.environ.copy()
    env["XU"] = str(resolved_xu)
    env["XU_ROOT"] = str(sdk_root)
    env["XU_STDLIB_ROOT"] = str(sdk_root / "src")
    xp_parts = [str(sdk_root / "packages"), str(sdk_root / "src")]
    if workspace_root:
        xp_parts.append(str(workspace_root))
    else:
        xp_parts.append(str(ROOT.parent))
    env["XUPATH"] = ":".join(xp_parts)
    env["PATH"] = f"{resolved_xu.parent}:{env.get('PATH', '')}"

    cmd = [str(resolved_xu), "build", str(entry_xu), "--target", "wasm32-wasi"]
    if strip:
        cmd.append("--strip")
    if opt_size:
        cmd.append(f"--opt-size={opt_size}")
    for sym in exports:
        cmd.extend(["--wasm-export", sym])
    out_wasm.parent.mkdir(parents=True, exist_ok=True)
    cmd.extend(["-o", str(out_wasm)])
    subprocess.run(cmd, cwd=str(project_root), env=env, check=True)

    wasm_bytes = out_wasm.read_bytes()
    max_locals = mf.verify_wasm3_locals(wasm_bytes, limit=max_locals_limit)
    return max_locals


def copy_xiaozhan_scaffold(dest: Path, app_name: str) -> None:
    cli = find_xiaozhan_cli()
    with tempfile.TemporaryDirectory(prefix="nexus-dy-tpl-") as td:
        tpl_dir = Path(td) / "tpl"
        subprocess.run(
            [cli, "template", str(tpl_dir), "--name", app_name, "--json"],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        for rel in ("douyin-interact-bridge-sdk.js", "safe-layout.js", "pointer-coordinates.js"):
            src = tpl_dir / rel
            if src.is_file():
                shutil.copy2(src, dest / rel)
        dy_dir = tpl_dir / ".dy"
        if dy_dir.is_dir():
            shutil.copytree(dy_dir, dest / ".dy", dirs_exist_ok=True)


def _clear_dir_preserving(dist_dir: Path, preserve: frozenset[str] = IDE_PRESERVE_NAMES) -> None:
    if not dist_dir.exists():
        dist_dir.mkdir(parents=True, exist_ok=True)
        return
    for item in list(dist_dir.iterdir()):
        if item.name in preserve:
            continue
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()


def build_webgl_app(config: dict) -> dict:
    """Build a Xu+Nexus WebGL/Wasm app into `dist_dir` with SDK emission, Wasm3 audit, and budget gate."""
    project_root = Path(config["project_root"]).resolve()
    target = str(config.get("target", "xiaozhan"))
    if target not in DEFAULT_BUDGETS:
        raise ValueError(f"Unsupported target: {target}")
    app_name = str(config.get("name", project_root.name))
    entry_xu = (project_root / config.get("entry", "main.xu")).resolve()
    host_dir = (project_root / config.get("host_dir", "host")).resolve()
    dist_dir = Path(config.get("dist_dir", project_root / "dist" / target)).resolve()
    exports = tuple(config.get("wasm_exports", DEFAULT_EXPORTS))
    sdk_modules = tuple(
        config.get(
            "sdk_modules",
            webgl_sdk.DEFAULT_XIAOZHAN_MODULES if target == "xiaozhan" else ("canvas", "wasm", "orbit", "minigame_host", "audio"),
        )
    )
    sdk_subdir = str(config.get("sdk_subdir", "engine" if target == "xiaozhan" else "runtime"))
    sdk_format = str(config.get("sdk_format", "esm" if target == "xiaozhan" else "cjs"))
    budget_bytes = int(config.get("budget_bytes", DEFAULT_BUDGETS[target]))
    max_locals_limit = int(config.get("wasm3_max_locals", 900))
    forbidden_exts = frozenset(config.get("forbidden_exts", DEFAULT_FORBIDDEN_EXTS))
    workspace_root = Path(config["workspace_root"]).resolve() if config.get("workspace_root") else None
    xu_bin = Path(config["xu"]).resolve() if config.get("xu") else None

    _clear_dir_preserving(dist_dir)
    if host_dir.is_dir():
        shutil.copytree(host_dir, dist_dir, dirs_exist_ok=True)

    if target == "xiaozhan" and config.get("copy_xiaozhan_scaffold", True):
        copy_xiaozhan_scaffold(dist_dir, app_name)

    sdk_out = dist_dir / sdk_subdir
    sdk_files = webgl_sdk.export_sdk(
        sdk_out,
        fmt=sdk_format,
        modules=sdk_modules,
        platform=target,
        sanitize=bool(config.get("sanitize_sdk", True)),
        emit_index=bool(config.get("emit_sdk_index", False)),
        include_deps=bool(config.get("include_sdk_deps", False)),
        esm_filename_overrides=config.get("sdk_filename_overrides"),
    )

    for asset_entry in config.get("assets", []):
        src = project_root / asset_entry["src"]
        dst = dist_dir / asset_entry["dst"]
        if not src.exists():
            if asset_entry.get("optional", False):
                continue
            raise FileNotFoundError(f"Missing required asset: {src}")
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
            glob_pat = asset_entry.get("glob")
            if glob_pat:
                for f in sorted(src.glob(glob_pat)):
                    if f.is_file():
                        shutil.copy2(f, dst / f.name)
            else:
                shutil.copytree(src, dst, dirs_exist_ok=True)
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

    out_wasm = dist_dir / str(config.get("wasm_name", "game.wasm"))
    max_locals = compile_wasm(
        project_root,
        entry_xu,
        out_wasm,
        exports=exports,
        xu_bin=xu_bin,
        workspace_root=workspace_root,
        opt_size=str(config.get("opt_size", "z")),
        strip=bool(config.get("strip", True)),
        max_locals_limit=max_locals_limit,
    )

    if config.get("fortify", False):
        mf.fortify_minigame_package(
            dist_dir,
            platform="wechat" if target == "wechat-game" else ("douyin" if target == "douyin-game" else "web"),
            owner=str(config.get("fortify_owner", "xulang-org")),
            project=str(config.get("fortify_project", project_root.name)),
            secret=str(config.get("fortify_secret", "nexus-default-watermark-key")),
            appid=str(config.get("appid", "")),
        )

    bad_files = [
        p
        for p in dist_dir.rglob("*")
        if ".douyin-interact-bridge-cli" not in p.parts
        and p.is_file()
        and p.suffix.lower() in forbidden_exts
    ]
    if bad_files:
        raise SystemExit(f"Forbidden files found in {dist_dir}: {bad_files}")

    total_bytes = sum(
        p.stat().st_size
        for p in dist_dir.rglob("*")
        if ".douyin-interact-bridge-cli" not in p.parts and p.is_file()
    )
    if total_bytes > budget_bytes:
        raise SystemExit(f"Package budget exceeded for {dist_dir}: {total_bytes} > {budget_bytes} bytes")

    wasm_bytes = out_wasm.stat().st_size
    summary = {
        "dist_dir": str(dist_dir),
        "target": target,
        "total_bytes": total_bytes,
        "wasm_bytes": wasm_bytes,
        "max_locals": max_locals,
        "sdk_files": [str(p.relative_to(dist_dir)) for p in sdk_files],
    }
    print(
        f"Staged {dist_dir} ({total_bytes / 1024:.1f} KB total, "
        f"game.wasm {wasm_bytes / 1024:.1f} KB, max_locals={max_locals}/{max_locals_limit})"
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True, help="Path to nexus.webgl.json manifest")
    parser.add_argument("--target", choices=tuple(DEFAULT_BUDGETS.keys()))
    parser.add_argument("--xu", type=Path)
    args = parser.parse_args()

    manifest_path = args.manifest.resolve()
    cfg = json.loads(manifest_path.read_text(encoding="utf-8"))
    cfg.setdefault("project_root", str(manifest_path.parent))
    if args.target:
        cfg["target"] = args.target
    if args.xu:
        cfg["xu"] = str(args.xu.resolve())
    build_webgl_app(cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
