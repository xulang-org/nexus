#!/usr/bin/env python3
"""Packages build/nexus-face-sculpt-3d + compiled shaders into a validly signed macOS .app bundle."""

from pathlib import Path
import shutil
import stat
import subprocess
import sys

INFO_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>zh_CN</string>
    <key>CFBundleDisplayName</key>
    <string>Nexus 3D Face Studio</string>
    <key>CFBundleExecutable</key>
    <string>nexus-face-sculpt-3d</string>
    <key>CFBundleIdentifier</key>
    <string>org.xulang.nexus.facestudio</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>NexusFaceStudio</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>2.1.0</string>
    <key>CFBundleVersion</key>
    <string>210</string>
    <key>LSMinimumSystemVersion</key>
    <string>12.0</string>
    <key>NSHighResolutionCapable</key>
    <false/>
    <key>NSPrincipalClass</key>
    <string>NSApplication</string>
    <key>NSAppleEventsUsageDescription</key>
    <string>Nexus 3D Face Studio 使用系统文件选择器上传照片或导出 3D 模型。</string>
</dict>
</plist>
"""


def main() -> int:
    if sys.platform != "darwin":
        return 0
    repo_root = Path(__file__).resolve().parent.parent
    bin_src = repo_root / "build" / "nexus-face-sculpt-3d"
    mesh_shd = repo_root / "build" / "mesh-shaders"
    canvas_shd = repo_root / "build" / "canvas-shaders"
    if not bin_src.is_file():
        raise SystemExit(f"missing binary: {bin_src}")

    app_dir = repo_root / "build" / "NexusFaceStudio.app"
    contents = app_dir / "Contents"
    macos_dir = contents / "MacOS"
    res_dir = contents / "Resources"

    if app_dir.exists():
        shutil.rmtree(app_dir)
    macos_dir.mkdir(parents=True, exist_ok=True)
    res_dir.mkdir(parents=True, exist_ok=True)

    (contents / "Info.plist").write_text(INFO_PLIST, encoding="utf-8")
    bin_dst = macos_dir / "nexus-face-sculpt-3d"
    shutil.copy2(bin_src, bin_dst)
    bin_dst.chmod(bin_dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    if mesh_shd.is_dir():
        shutil.copytree(mesh_shd, res_dir / "mesh-shaders")
    if canvas_shd.is_dir():
        shutil.copytree(canvas_shd, res_dir / "canvas-shaders")
    studio_assets = repo_root / "examples" / "face_sculpt_3d" / "assets"
    if studio_assets.is_dir():
        shutil.copytree(studio_assets, res_dir / "assets")

    subprocess.run(["xattr", "-cr", str(app_dir)], check=False)
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app_dir)], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
