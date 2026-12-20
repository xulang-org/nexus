#!/usr/bin/env python3
"""Unit and contract verification suite for `tools/minigame_assets.py`."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import minigame_assets as ma  # noqa: E402


def _make_noisy_rgb(w: int, h: int) -> Image.Image:
    im = Image.new("RGB", (w, h))
    px = im.load()
    for y in range(h):
        for x in range(w):
            px[x, y] = ((x * 7 + y * 3) % 256, (x * 11 + y * 5) % 256, (x * 13 + y * 17) % 256)
    return im


def test_backdrop_resize_exif_strip_and_idempotency() -> None:
    with tempfile.TemporaryDirectory() as td:
        proj = Path(td)
        assets = proj / "assets"
        assets.mkdir()
        (proj / "assets_budget.json").write_text(
            json.dumps(
                {
                    "design_size": [540, 960],
                    "rules": [{"glob": "bg_*.jpg", "profile": "backdrop", "max_size": [540, 960], "quality": 80}],
                }
            ),
            encoding="utf-8",
        )
        im = _make_noisy_rgb(810, 1440)
        exif = im.getexif()
        exif[0x010E] = "fake-camera-metadata-payload-" * 80
        im.save(assets / "bg_test.jpg", format="JPEG", quality=95, exif=exif.tobytes())
        orig_sz = (assets / "bg_test.jpg").stat().st_size

        res1 = ma.optimize_project_assets(proj)
        assert res1["changed"] == 1
        assert (assets / "bg_test.jpg").stat().st_size < orig_sz
        with Image.open(assets / "bg_test.jpg") as dec:
            assert dec.size == (540, 960)
            assert not ma.METADATA_KEYS.intersection(dec.info.keys())

        res2 = ma.optimize_project_assets(proj)
        assert res2["changed"] == 0, f"Expected idempotent second run, got {res2}"


def test_ui_alpha_quantize_and_alpha_preserved() -> None:
    with tempfile.TemporaryDirectory() as td:
        proj = Path(td)
        assets = proj / "assets"
        assets.mkdir()
        (proj / "assets_budget.json").write_text(
            json.dumps({"rules": [{"glob": "logo.png", "profile": "ui_alpha", "colors": 128}]}),
            encoding="utf-8",
        )
        im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
        draw = ImageDraw.Draw(im)
        for i in range(60):
            draw.ellipse([i, i, 255 - i, 255 - i], fill=((i * 19) % 255, (i * 37) % 255, (i * 53) % 255, 220))
        im.save(assets / "logo.png", format="PNG")
        orig_sz = (assets / "logo.png").stat().st_size

        res1 = ma.optimize_project_assets(proj)
        assert res1["changed"] == 1
        assert (assets / "logo.png").stat().st_size < orig_sz
        with Image.open(assets / "logo.png") as dec:
            assert dec.size == (256, 256)
            assert dec.mode == "P"
            assert ma._image_has_alpha(dec)

        res2 = ma.optimize_project_assets(proj)
        assert res2["changed"] == 0, f"Expected idempotent ui_alpha second run, got {res2}"


def test_data_tex_pixel_exact_and_exact_size_gate() -> None:
    with tempfile.TemporaryDirectory() as td:
        proj = Path(td)
        assets = proj / "assets"
        assets.mkdir()
        dist = proj / "dist" / "wechat-game"
        (dist / "assets").mkdir(parents=True)
        (proj / "assets_budget.json").write_text(
            json.dumps({"rules": [{"glob": "occ.png", "profile": "data_tex", "exact_size": [64, 64]}]}),
            encoding="utf-8",
        )
        occ = Image.new("L", (64, 64))
        px = occ.load()
        for y in range(64):
            for x in range(64):
                px[x, y] = ((x * 5 + y * 9) & 0xF8)
        occ.save(assets / "occ.png", format="PNG", compress_level=1)
        orig_pixels = occ.tobytes()

        # Verify pixel-exactness when zopfli or lossless runs
        ma.optimize_project_assets(proj)
        with Image.open(assets / "occ.png") as dec:
            assert dec.size == (64, 64) and dec.mode == "L"
            assert dec.tobytes() == orig_pixels

        # Now put wrong dimensions in dist/wechat-game/assets/occ.png and ensure audit errors
        Image.new("L", (32, 32)).save(dist / "assets" / "occ.png", format="PNG")
        failed = False
        try:
            ma.audit_package(dist, proj, platform="wechat-game", strict=False)
        except SystemExit:
            failed = True
        assert failed, "audit_package must fail on exact_size mismatch"


def test_audit_warnings_and_strict_mode() -> None:
    with tempfile.TemporaryDirectory() as td:
        proj = Path(td)
        dist = proj / "dist" / "wechat-game"
        (dist / "assets").mkdir(parents=True)
        (proj / "assets_budget.json").write_text(
            json.dumps({"design_size": [540, 960], "opaque_png_warn_bytes": 2000}),
            encoding="utf-8",
        )
        # 1. Oversized opaque PNG (> 2KB without alpha)
        _make_noisy_rgb(200, 200).save(dist / "assets" / "studio.png", format="PNG")
        # 2. JPEG with EXIF
        im = _make_noisy_rgb(100, 100)
        ex = im.getexif()
        ex[0x010E] = "meta"
        im.save(dist / "assets" / "bg.jpg", format="JPEG", exif=ex.tobytes())

        rep = ma.audit_package(dist, proj, platform="wechat-game", strict=False)
        assert not rep["errors"]
        assert len(rep["warnings"]) >= 2, f"Expected >=2 warnings, got {rep['warnings']}"

        failed = False
        try:
            ma.audit_package(dist, proj, platform="wechat-game", strict=True)
        except SystemExit:
            failed = True
        assert failed, "audit_package(strict=True) must reject warnings"


def test_audio_transcode_and_idempotency() -> None:
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe") and shutil.which("lame")):
        print("SKIP audio transcode test (ffmpeg/ffprobe/lame missing)")
        return
    with tempfile.TemporaryDirectory() as td:
        proj = Path(td)
        assets_aud = proj / "assets" / "audio"
        assets_aud.mkdir(parents=True)
        (proj / "assets_budget.json").write_text(
            json.dumps(
                {
                    "audio_sample_rate": 24000,
                    "audio_loop_bitrate_kbps": 28,
                    "rules": [{"glob": "audio/b*.mp3", "profile": "audio_loop"}],
                }
            ),
            encoding="utf-8",
        )
        clip = assets_aud / "b01.mp3"
        subprocess.run(
            [
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1.2",
                "-ac", "2", "-ar", "48000", "-b:a", "128k", str(clip),
            ],
            check=True,
        )
        orig_sz = clip.stat().st_size

        res1 = ma.optimize_project_assets(proj)
        assert res1["changed"] == 1
        assert clip.stat().st_size < orig_sz
        probe = ma._probe_audio(clip)
        assert probe is not None and probe["channels"] == 1 and probe["sample_rate"] == 24000

        res2 = ma.optimize_project_assets(proj)
        assert res2["changed"] == 0, f"Expected idempotent audio second run, got {res2}"


def test_assets_src_cached_staging() -> None:
    with tempfile.TemporaryDirectory() as td:
        proj = Path(td)
        src_dir = proj / "assets_src"
        src_dir.mkdir()
        cache_dir = proj / "cache"
        dest_assets = proj / "dist" / "assets"
        (proj / "assets_budget.json").write_text(
            json.dumps({"rules": [{"glob": "bg.jpg", "profile": "backdrop", "max_size": [320, 320], "quality": 80}]}),
            encoding="utf-8",
        )
        raw_jpg = src_dir / "bg.jpg"
        _make_noisy_rgb(640, 640).save(raw_jpg, format="JPEG", quality=95)
        raw_bytes = raw_jpg.read_bytes()

        s1 = ma.stage_assets(proj, ["bg.jpg"], dest_assets, cache_dir=cache_dir)
        assert s1["files"] == 1 and s1["cache_hits"] == 0 and s1["optimized"] == 1
        assert raw_jpg.read_bytes() == raw_bytes, "assets_src must remain untouched"
        with Image.open(dest_assets / "bg.jpg") as dec:
            assert dec.size == (320, 320)

        s2 = ma.stage_assets(proj, ["bg.jpg"], dest_assets, cache_dir=cache_dir)
        assert s2["cache_hits"] == 1


def test_audio_pack_stage_and_audit() -> None:
    with tempfile.TemporaryDirectory() as td:
        proj = Path(td)
        aud = proj / "assets" / "audio"
        aud.mkdir(parents=True)
        dist = proj / "dist" / "wechat-game"
        (proj / "assets_budget.json").write_text(
            json.dumps(
                {
                    "audio_packs": [
                        {"out": "audio/sfx.pak", "globs": ["audio/f*.mp3"]},
                        {"out": "audio/beds.pak", "globs": ["audio/b*.mp3"]},
                    ]
                }
            ),
            encoding="utf-8",
        )
        fake_mp3_1 = b"\xff\xf3\x44\x00" + b"\x11" * 100
        fake_mp3_2 = b"ID3\x03\x00\x00\x00\x00\x00\x00\xff\xf3\x44\x00" + b"\x22" * 80
        (aud / "f01.mp3").write_bytes(fake_mp3_1)
        (aud / "b01.mp3").write_bytes(fake_mp3_2)

        stats = ma.stage_assets(proj, ["audio/f01.mp3", "audio/b01.mp3"], dist / "assets")
        assert stats["packs"] == 2 and stats["files"] == 2
        assert not (dist / "assets" / "audio" / "f01.mp3").exists()
        assert (dist / "assets" / "audio" / "sfx.pak").is_file()
        assert (dist / "assets" / "audio" / "beds.pak").is_file()

        p_sfx = ma.parse_audio_pack((dist / "assets" / "audio" / "sfx.pak").read_bytes())
        assert p_sfx == {"f01": fake_mp3_1}
        rep = ma.audit_package(dist, proj, platform="wechat-game", strict=True)
        assert rep["categories"]["audio"]["files"] == 2

        # Corrupt pack must fail audit
        (dist / "assets" / "audio" / "sfx.pak").write_bytes(b"BAD!" + b"\x00" * 16)
        failed = False
        try:
            ma.audit_package(dist, proj, platform="wechat-game", strict=True)
        except SystemExit:
            failed = True
        assert failed, "audit_package must reject corrupt .pak"


def main() -> int:
    tests = [
        test_backdrop_resize_exif_strip_and_idempotency,
        test_ui_alpha_quantize_and_alpha_preserved,
        test_data_tex_pixel_exact_and_exact_size_gate,
        test_audit_warnings_and_strict_mode,
        test_audio_transcode_and_idempotency,
        test_assets_src_cached_staging,
        test_audio_pack_stage_and_audit,
    ]
    for fn in tests:
        fn()
        print(f"PASS: {fn.__name__}")
    print(f"All {len(tests)} minigame_assets checks PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
