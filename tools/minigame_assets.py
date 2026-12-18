#!/usr/bin/env python3
"""Shared asset optimization, cached staging, and package budget audit for Xu mini-games."""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
from typing import Iterable
import zlib

PIPELINE_VERSION = "2"
PACK_MAGIC = b"XAP1"
CACHE_DIR = Path.home() / ".cache" / "xulang-minigame-assets"
IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
AUDIO_EXTS = frozenset({".mp3", ".wav", ".ogg", ".m4a"})
METADATA_KEYS = frozenset({"exif", "photoshop", "icc_profile", "xmp"})

DEFAULT_BUDGET: dict[str, object] = {
    "design_size": [540, 960],
    "wechat_limit_bytes": 4_000_000,
    "warn_free_below_bytes": 500_000,
    "jpg_quality": 80,
    "ui_png_colors": 128,
    "audio_sample_rate": 24000,
    "audio_loop_bitrate_kbps": 28,
    "audio_sfx_bitrate_kbps": 32,
    "audio_max_bitrate_kbps": 64,
    "opaque_png_warn_bytes": 51_200,
    "zopfli_iters": 12,
    "rules": [],
}


def load_budget(project_root: Path | None) -> dict[str, object]:
    """Load `<project_root>/assets_budget.json` merged onto defaults."""
    cfg = dict(DEFAULT_BUDGET)
    cfg["rules"] = []
    if project_root is not None:
        manifest = project_root / "assets_budget.json"
        if manifest.is_file():
            loaded = json.loads(manifest.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cfg.update(loaded)
    return cfg


def match_rule(rel_posix: str, budget: dict[str, object]) -> dict[str, object]:
    """Return the first matching asset rule or an inferred default rule."""
    for rule in budget.get("rules", []):
        if isinstance(rule, dict) and fnmatch.fnmatch(rel_posix, str(rule.get("glob", ""))):
            return dict(rule)
    low = rel_posix.lower()
    if low.endswith(".mp3") or low.startswith("audio/"):
        return {"profile": "audio_sfx"}
    if low.endswith((".jpg", ".jpeg")):
        return {"profile": "backdrop"}
    if low.endswith(".png"):
        return {"profile": "ui_lossless"}
    return {"profile": "passthrough"}


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(data, zlib.crc32(tag)) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _recompress_png_zopfli(raw_png: bytes, iters: int = 12) -> bytes:
    zopfli = shutil.which("zopfli")
    if not zopfli or not raw_png.startswith(b"\x89PNG\r\n\x1a\n"):
        return raw_png
    pos = 8
    idats = bytearray()
    pre: list[tuple[bytes, bytes]] = []
    post: list[tuple[bytes, bytes]] = []
    while pos + 8 <= len(raw_png):
        ln = struct.unpack(">I", raw_png[pos : pos + 4])[0]
        tag = raw_png[pos + 4 : pos + 8]
        dat = raw_png[pos + 8 : pos + 8 + ln]
        pos += 12 + ln
        if tag == b"IDAT":
            idats.extend(dat)
        elif tag == b"IEND":
            post.append((tag, dat))
        else:
            pre.append((tag, dat))
    if not idats:
        return raw_png
    with tempfile.TemporaryDirectory(prefix="ma-zopfli-") as td:
        raw_path = Path(td) / "idat.raw"
        raw_path.write_bytes(zlib.decompress(bytes(idats)))
        zidat = subprocess.check_output([zopfli, "-c", "--zlib", f"--i{iters}", str(raw_path)])
    if len(zidat) >= len(idats):
        return raw_png
    return (
        b"\x89PNG\r\n\x1a\n"
        + b"".join(_png_chunk(t, d) for t, d in pre)
        + _png_chunk(b"IDAT", zidat)
        + b"".join(_png_chunk(t, d) for t, d in post)
    )


def _probe_audio(path: Path) -> dict[str, object] | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        raw = subprocess.check_output(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=codec_name,sample_rate,channels,bit_rate,duration",
                "-of",
                "json",
                str(path),
            ],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        info = json.loads(raw)
        streams = info.get("streams") or []
        if not streams:
            return None
        st = streams[0]
        return {
            "codec": str(st.get("codec_name", "")),
            "sample_rate": int(st.get("sample_rate") or 0),
            "channels": int(st.get("channels") or 0),
            "bit_rate": int(st.get("bit_rate") or 0),
            "duration": float(st.get("duration") or 0.0),
        }
    except Exception:
        return None


def _image_has_alpha(im: object) -> bool:
    mode = getattr(im, "mode", "")
    info = getattr(im, "info", {})
    if mode not in ("RGBA", "LA", "PA") and "transparency" not in info:
        return False
    rgba = im.convert("RGBA")
    mn, _ = rgba.getchannel("A").getextrema()
    return mn < 255


def _optimize_jpg_profile(
    src_path: Path,
    orig_bytes: bytes,
    mode: str,
    quality: int,
    max_size: tuple[int, int] | None,
    subsampling: int | None,
    force: bool,
) -> tuple[bytes | None, str]:
    from PIL import Image

    with Image.open(src_path) as im:
        has_meta = bool(METADATA_KEYS.intersection(im.info.keys()))
        needs_resize = bool(max_size and (im.size[0] > max_size[0] or im.size[1] > max_size[1]))
        needs_mode = mode == "L" and im.mode != "L"
        if not force and not has_meta and not needs_resize and not needs_mode and im.format == "JPEG":
            return None, "already compliant"

        out = im.convert(mode)
        if needs_resize and max_size is not None:
            out.thumbnail(max_size, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        save_kw: dict[str, object] = {"format": "JPEG", "quality": quality, "optimize": True}
        if subsampling is not None and mode == "RGB":
            save_kw["subsampling"] = subsampling
        out.save(buf, **save_kw)
        data = buf.getvalue()

    with Image.open(io.BytesIO(data)) as dec:
        dec.load()
        if max_size and (dec.size[0] > max_size[0] or dec.size[1] > max_size[1]):
            raise RuntimeError(f"Resized image exceeded max_size {max_size}: {dec.size}")

    if not force and not has_meta and not needs_resize and not needs_mode and len(data) >= len(orig_bytes):
        return None, "not smaller"
    if len(data) >= len(orig_bytes) and not has_meta and not needs_resize:
        return None, "not smaller"
    return data, f"{len(orig_bytes):,} -> {len(data):,} B"


def _optimize_png_profile(
    src_path: Path,
    orig_bytes: bytes,
    profile: str,
    rule: dict[str, object],
    budget: dict[str, object],
    force: bool,
) -> tuple[bytes | None, str]:
    from PIL import Image

    iters = int(rule.get("zopfli_iters", budget.get("zopfli_iters", 12)))
    use_zopfli = bool(rule.get("zopfli", profile != "data_tex"))
    with Image.open(src_path) as im:
        im.load()
        orig_size = im.size
        orig_rgba = im.convert("RGBA")
        alpha_used = _image_has_alpha(im)

        if profile == "ui_alpha":
            colors = int(rule.get("colors", budget.get("ui_png_colors", 128)))
            used_colors = im.getcolors(maxcolors=colors + 1) if im.mode == "P" else None
            already_quantized = im.mode == "P" and used_colors is not None and len(used_colors) <= colors
            if not force and already_quantized:
                return None, "already compliant"
            target = orig_rgba if alpha_used else im.convert("RGB")
            qim = target.quantize(
                colors=colors,
                method=Image.Quantize.FASTOCTREE,
                dither=Image.Dither.NONE,
            )
            buf = io.BytesIO()
            qim.save(buf, format="PNG", optimize=True, compress_level=9)
            cand = buf.getvalue()
        else:
            # `ui_lossless` and `data_tex`: never lossy-quantize or resize.
            if not use_zopfli:
                return None, "lossless kept"
            cand = orig_bytes

        if use_zopfli:
            cand = _recompress_png_zopfli(cand, iters=iters)

        with Image.open(io.BytesIO(cand)) as dec:
            dec.load()
            if dec.size != orig_size:
                raise RuntimeError(f"PNG dimension changed: {orig_size} -> {dec.size}")
            if profile != "ui_alpha" and dec.convert("RGBA").tobytes() != orig_rgba.tobytes():
                raise RuntimeError("Lossless PNG optimization changed pixel values")
            if alpha_used and not _image_has_alpha(dec):
                raise RuntimeError("PNG optimization dropped alpha channel")

    if len(cand) >= len(orig_bytes):
        return None, "not smaller"
    return cand, f"{len(orig_bytes):,} -> {len(cand):,} B"


def _optimize_audio_profile(
    src_path: Path,
    orig_bytes: bytes,
    profile: str,
    rule: dict[str, object],
    budget: dict[str, object],
    force: bool,
) -> tuple[bytes | None, str]:
    ffmpeg = shutil.which("ffmpeg")
    lame = shutil.which("lame")
    if not ffmpeg or not lame:
        return None, "ffmpeg/lame unavailable"

    default_kbps = budget["audio_loop_bitrate_kbps"] if profile == "audio_loop" else budget["audio_sfx_bitrate_kbps"]
    kbps = int(rule.get("bitrate_kbps", default_kbps))
    sr = int(rule.get("sample_rate", budget.get("audio_sample_rate", 24000)))
    probe = _probe_audio(src_path)
    if probe and not force:
        dur = max(float(probe["duration"]), 0.05)
        max_expected_bytes = 360 + dur * kbps * 1000.0 * 1.45 / 8.0
        if (
            probe["codec"] == "mp3"
            and probe["channels"] == 1
            and probe["sample_rate"] == sr
            and len(orig_bytes) <= max_expected_bytes
        ):
            return None, "already compliant"

    sr_khz = f"{sr / 1000.0:g}"
    with tempfile.TemporaryDirectory(prefix="ma-audio-") as td:
        out_path = Path(td) / "out.mp3"
        pcm = subprocess.check_output(
            [ffmpeg, "-v", "error", "-i", str(src_path), "-ac", "1", "-ar", "48000", "-f", "s16le", "-"]
        )
        subprocess.run(
            [
                lame,
                "--silent",
                "-r",
                "-s",
                "48",
                "--bitwidth",
                "16",
                "--signed",
                "--little-endian",
                "-m",
                "m",
                "--noreplaygain",
                "--resample",
                sr_khz,
                "-T",
                "--abr",
                str(kbps),
                "-q",
                "2",
                "-",
                str(out_path),
            ],
            input=pcm,
            check=True,
        )
        new_probe = _probe_audio(out_path)
        if not new_probe or new_probe["codec"] != "mp3" or new_probe["channels"] != 1 or new_probe["duration"] <= 0.0:
            raise RuntimeError(f"Encoded audio failed ffprobe verification: {src_path}")
        data = out_path.read_bytes()

    if len(data) >= len(orig_bytes):
        return None, "not smaller"
    return data, f"{len(orig_bytes):,} -> {len(data):,} B"


def optimize_asset_bytes(
    src_path: Path,
    rel_posix: str,
    rule: dict[str, object],
    budget: dict[str, object],
    *,
    force: bool = False,
) -> tuple[bytes | None, str]:
    """Return `(optimized_bytes, reason)` for a single asset, or `(None, reason)` if skipped."""
    profile = str(rule.get("profile", "passthrough"))
    orig_bytes = src_path.read_bytes()

    if profile == "passthrough":
        return None, "passthrough"
    if profile == "backdrop":
        ds = rule.get("max_size", budget.get("design_size", [540, 960]))
        max_sz = (int(ds[0]), int(ds[1])) if isinstance(ds, (list, tuple)) and len(ds) == 2 else None
        q = int(rule.get("quality", budget.get("jpg_quality", 80)))
        return _optimize_jpg_profile(src_path, orig_bytes, "RGB", q, max_sz, None, force)
    if profile == "env_jpg":
        q = int(rule.get("quality", 88))
        sub = rule.get("subsampling", 0)
        return _optimize_jpg_profile(src_path, orig_bytes, "RGB", q, None, int(sub) if sub is not None else None, force)
    if profile == "mask_gray":
        q = int(rule.get("quality", 75))
        return _optimize_jpg_profile(src_path, orig_bytes, "L", q, None, None, force)
    if profile in ("ui_alpha", "ui_lossless", "data_tex"):
        return _optimize_png_profile(src_path, orig_bytes, profile, rule, budget, force)
    if profile in ("audio_loop", "audio_sfx"):
        return _optimize_audio_profile(src_path, orig_bytes, profile, rule, budget, force)
    raise ValueError(f"Unknown asset profile {profile!r} for {rel_posix}")


def _cache_key(src_bytes: bytes, rel_posix: str, rule: dict[str, object], budget: dict[str, object]) -> str:
    payload = {
        "v": PIPELINE_VERSION,
        "sha256": hashlib.sha256(src_bytes).hexdigest(),
        "rel": rel_posix,
        "rule": rule,
        "defaults": {k: budget[k] for k in sorted(DEFAULT_BUDGET) if k != "rules"},
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_audio_pack(entries: list[tuple[str, bytes]]) -> bytes:
    """Pack named audio blobs into an `XAP1` binary archive (header + contiguous payloads)."""
    sorted_entries = sorted(entries, key=lambda item: item[0])
    encoded_keys = [k.encode("utf-8") for k, _ in sorted_entries]
    header_size = 8 + sum(2 + len(ek) + 8 for ek in encoded_keys)
    header = bytearray(struct.pack("<4sI", PACK_MAGIC, len(sorted_entries)))
    payloads = bytearray()
    offset = header_size
    for ek, (_, raw) in zip(encoded_keys, sorted_entries):
        header.extend(struct.pack("<H", len(ek)))
        header.extend(ek)
        header.extend(struct.pack("<II", offset, len(raw)))
        payloads.extend(raw)
        offset += len(raw)
    return bytes(header) + bytes(payloads)


def parse_audio_pack(data: bytes) -> dict[str, bytes]:
    """Parse and validate an `XAP1` binary audio pack."""
    if len(data) < 8 or data[:4] != PACK_MAGIC:
        raise ValueError("Invalid XAP1 audio pack magic")
    count = struct.unpack_from("<I", data, 4)[0]
    pos = 8
    out: dict[str, bytes] = {}
    for _ in range(count):
        if pos + 2 > len(data):
            raise ValueError("Truncated XAP1 key length")
        klen = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        if pos + klen + 8 > len(data):
            raise ValueError("Truncated XAP1 entry header")
        key = data[pos : pos + klen].decode("utf-8")
        pos += klen
        off, ln = struct.unpack_from("<II", data, pos)
        pos += 8
        if off < pos or off + ln > len(data):
            raise ValueError(f"Out-of-bounds XAP1 payload for {key!r}")
        out[key] = data[off : off + ln]
    return out


def stage_assets(
    project_root: Path,
    asset_names: Iterable[str],
    dest_assets_dir: Path,
    *,
    optimize: bool = False,
    cache_dir: Path = CACHE_DIR,
) -> dict[str, int]:
    """Stage required assets into `dest_assets_dir`, packing `audio_packs` and caching `assets_src/`."""
    budget = load_budget(project_root)
    src_dir = project_root / "assets"
    raw_dir = project_root / "assets_src"
    dest_assets_dir.mkdir(parents=True, exist_ok=True)
    pack_specs = [
        p for p in budget.get("audio_packs", [])
        if isinstance(p, dict) and p.get("out") and isinstance(p.get("globs"), list)
    ]
    pack_entries: dict[str, list[tuple[str, bytes]]] = {str(p["out"]): [] for p in pack_specs}

    stats = {"files": 0, "bytes": 0, "cache_hits": 0, "optimized": 0, "packs": 0}
    for name in asset_names:
        rel_posix = Path(name).as_posix()
        raw_cand = raw_dir / name if raw_dir.is_dir() else None
        asset_cand = src_dir / name
        if raw_cand is not None and raw_cand.is_file():
            source_path = raw_cand
            use_opt = True
        elif asset_cand.is_file():
            source_path = asset_cand
            use_opt = optimize
        else:
            raise SystemExit(f"Missing required asset: {asset_cand}")

        if not use_opt:
            data = source_path.read_bytes()
        else:
            rule = match_rule(rel_posix, budget)
            src_bytes = source_path.read_bytes()
            key = _cache_key(src_bytes, rel_posix, rule, budget)
            cached = cache_dir / f"{key}.bin"
            if cached.is_file():
                data = cached.read_bytes()
                stats["cache_hits"] += 1
            else:
                new_bytes, _ = optimize_asset_bytes(source_path, rel_posix, rule, budget, force=False)
                data = new_bytes if new_bytes is not None else src_bytes
                if new_bytes is not None:
                    stats["optimized"] += 1
                _atomic_write(cached, data)

        matched_pack = None
        for p in pack_specs:
            if any(fnmatch.fnmatch(rel_posix, str(g)) for g in p["globs"]):
                matched_pack = str(p["out"])
                break
        if matched_pack is not None:
            pack_entries[matched_pack].append((Path(rel_posix).stem, data))
        else:
            _atomic_write(dest_assets_dir / name, data)
            stats["files"] += 1
            stats["bytes"] += len(data)

    for pack_out, entries in pack_entries.items():
        if not entries:
            continue
        blob = build_audio_pack(entries)
        _atomic_write(dest_assets_dir / pack_out, blob)
        stats["files"] += 1
        stats["packs"] += 1
        stats["bytes"] += len(blob)
    return stats


def optimize_project_assets(
    project_root: Path,
    *,
    force: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    """Optimize assets in `<project_root>/assets` (or from `assets_src/` if present)."""
    budget = load_budget(project_root)
    raw_dir = project_root / "assets_src"
    out_dir = project_root / "assets"
    scan_dir = raw_dir if raw_dir.is_dir() else out_dir
    if not scan_dir.is_dir():
        raise SystemExit(f"Assets directory not found: {scan_dir}")

    changed = 0
    before_total = 0
    after_total = 0
    details: list[dict[str, object]] = []

    for src_path in sorted(p for p in scan_dir.rglob("*") if p.is_file()):
        rel = src_path.relative_to(scan_dir)
        rel_posix = rel.as_posix()
        dst_path = out_dir / rel
        if scan_dir == raw_dir:
            orig_bytes = dst_path.read_bytes() if dst_path.is_file() else src_path.read_bytes()
        else:
            orig_bytes = src_path.read_bytes()

        before_total += len(orig_bytes)
        rule = match_rule(rel_posix, budget)
        new_bytes, reason = optimize_asset_bytes(src_path, rel_posix, rule, budget, force=force)
        if scan_dir == raw_dir and new_bytes is None and not dst_path.is_file():
            new_bytes = src_path.read_bytes()
            reason = "copied from assets_src"

        if new_bytes is not None and new_bytes != orig_bytes:
            changed += 1
            after_total += len(new_bytes)
            details.append({"file": rel_posix, "before": len(orig_bytes), "after": len(new_bytes), "reason": reason})
            if not dry_run:
                _atomic_write(dst_path, new_bytes)
        else:
            after_total += len(orig_bytes)

    return {
        "changed": changed,
        "before_total": before_total,
        "after_total": after_total,
        "saved": before_total - after_total,
        "details": details,
    }


def audit_package(
    dest_dir: Path,
    project_root: Path | None = None,
    *,
    platform: str = "wechat-game",
    strict: bool = False,
) -> dict[str, object]:
    """Audit staged bundle sizes and asset hygiene rules in `dest_dir`."""
    from PIL import Image

    budget = load_budget(project_root)
    cats: dict[str, list[int]] = {}
    errors: list[str] = []
    warnings: list[str] = []

    for f in sorted(dest_dir.rglob("*")):
        if not f.is_file():
            continue
        rel_pkg = f.relative_to(dest_dir).as_posix()
        if rel_pkg.endswith(".wasm"):
            cat = "wasm"
        elif rel_pkg.startswith("assets/audio/") or Path(rel_pkg).suffix.lower() in AUDIO_EXTS:
            cat = "audio"
        elif rel_pkg.startswith("assets/") and rel_pkg.lower().endswith(".png"):
            cat = "png"
        elif rel_pkg.startswith("assets/") and Path(rel_pkg).suffix.lower() in (".jpg", ".jpeg"):
            cat = "jpg"
        elif rel_pkg.startswith("assets/"):
            cat = "assets_other"
        elif rel_pkg.endswith(".js"):
            cat = "js"
        else:
            cat = "other"
        entry = cats.setdefault(cat, [0, 0])
        entry[0] += 1
        entry[1] += f.stat().st_size

        if not rel_pkg.startswith("assets/"):
            continue
        rel_asset = rel_pkg[len("assets/") :]
        rule = match_rule(rel_asset, budget)
        profile = str(rule.get("profile", "passthrough"))
        ext = f.suffix.lower()

        if ext in IMAGE_EXTS:
            try:
                with Image.open(f) as im:
                    im.load()
                    exact = rule.get("exact_size")
                    if isinstance(exact, (list, tuple)) and len(exact) == 2:
                        exp = (int(exact[0]), int(exact[1]))
                        if im.size != exp:
                            errors.append(f"{rel_asset}: expected exact_size {exp[0]}x{exp[1]}, got {im.size[0]}x{im.size[1]}")
                    if profile == "backdrop":
                        ds = rule.get("max_size", budget.get("design_size", [540, 960]))
                        if isinstance(ds, (list, tuple)) and len(ds) == 2:
                            mx = (int(ds[0]), int(ds[1]))
                            if im.size[0] > mx[0] or im.size[1] > mx[1]:
                                warnings.append(f"{rel_asset}: backdrop {im.size[0]}x{im.size[1]} exceeds max_size {mx[0]}x{mx[1]}")
                    meta = sorted(METADATA_KEYS.intersection(im.info.keys()))
                    if meta:
                        warnings.append(f"{rel_asset}: carries strip-able metadata ({', '.join(meta)})")
                    opaque_limit = int(budget.get("opaque_png_warn_bytes", 51_200))
                    if ext == ".png" and profile != "data_tex" and f.stat().st_size > opaque_limit and not _image_has_alpha(im):
                        warnings.append(f"{rel_asset}: opaque PNG ({f.stat().st_size:,} B) without transparency could be JPEG")
            except Exception as exc:
                errors.append(f"{rel_asset}: invalid image ({exc})")

        elif ext in AUDIO_EXTS:
            probe = _probe_audio(f)
            if probe is None:
                if shutil.which("ffprobe"):
                    errors.append(f"{rel_asset}: unreadable/corrupt audio")
            else:
                if probe["duration"] <= 0.0:
                    errors.append(f"{rel_asset}: zero-duration audio")
                if int(probe["channels"]) > 1:
                    warnings.append(f"{rel_asset}: {probe['channels']}-channel audio (mono recommended)")
                max_bps = int(budget.get("audio_max_bitrate_kbps", 64)) * 1000
                if float(probe["duration"]) >= 0.5 and int(probe["bit_rate"]) > max_bps:
                    warnings.append(f"{rel_asset}: high audio bitrate ({int(probe['bit_rate']) // 1000} kbps > {max_bps // 1000} kbps)")

        elif ext in (".pak", ".bin"):
            try:
                packed = parse_audio_pack(f.read_bytes())
                if not packed:
                    errors.append(f"{rel_asset}: empty XAP1 audio pack")
                for key, raw in packed.items():
                    valid_mp3 = (
                        len(raw) >= 4
                        and ((raw[0] == 0xFF and (raw[1] & 0xE0) == 0xE0) or raw[:3] == b"ID3")
                    )
                    if not valid_mp3:
                        errors.append(f"{rel_asset}({key}): entry is not valid MP3/ID3 frame data")
            except Exception as exc:
                errors.append(f"{rel_asset}: invalid audio pack ({exc})")

    total = sum(v[1] for v in cats.values())
    wechat_limit = int(budget.get("wechat_limit_bytes", 4_000_000))
    warn_free = int(budget.get("warn_free_below_bytes", 500_000))
    if platform == "wechat-game":
        if total > wechat_limit:
            errors.append(f"wechat-game total {total:,} B exceeds limit {wechat_limit:,} B")
        elif (wechat_limit - total) < warn_free:
            warnings.append(f"wechat-game free headroom low ({wechat_limit - total:,} B < {warn_free:,} B)")

    report = {
        "platform": platform,
        "dest": str(dest_dir),
        "total": total,
        "wechat_limit": wechat_limit,
        "categories": {k: {"files": v[0], "bytes": v[1]} for k, v in sorted(cats.items(), key=lambda kv: -kv[1][1])},
        "warnings": warnings,
        "errors": errors,
    }
    if errors or (strict and warnings):
        print_audit_report(report)
        raise SystemExit(1)
    return report


def print_audit_report(report: dict[str, object]) -> None:
    """Print a compact category & hygiene report for a staged package."""
    total = int(report["total"])
    limit = int(report["wechat_limit"])
    plat = str(report["platform"])
    headroom = f" | free {limit - total:,} / {limit:,} B" if plat == "wechat-game" else ""
    parts = [f"{k}={v['bytes']:,}B({v['files']})" for k, v in dict(report["categories"]).items()]
    print(f"[assets-audit:{plat}] total={total:,} B ({total / 1024:.1f} KB{headroom}) | " + ", ".join(parts))
    for w in report.get("warnings", []):
        print(f"  WARN: {w}")
    for e in report.get("errors", []):
        print(f"  ERROR: {e}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_opt = sub.add_parser("optimize", help="Optimize project assets using assets_budget.json")
    p_opt.add_argument("project", type=Path)
    p_opt.add_argument("--force", action="store_true")
    p_opt.add_argument("--dry-run", action="store_true")

    p_aud = sub.add_parser("audit", help="Audit staged dist/<platform> package sizes and hygiene")
    p_aud.add_argument("project", type=Path)
    p_aud.add_argument("--dist", default="wechat-game")
    p_aud.add_argument("--strict", action="store_true")

    args = parser.parse_args(argv)
    proj = args.project.resolve()
    if args.cmd == "optimize":
        res = optimize_project_assets(proj, force=args.force, dry_run=args.dry_run)
        print(
            f"[assets-opt] {proj.name}: changed={res['changed']}, "
            f"{res['before_total']:,} -> {res['after_total']:,} B (saved {res['saved']:,} B)"
        )
        for d in res["details"]:
            print(f"  {d['file']}: {d['before']:,} -> {d['after']:,} B ({d['reason']})")
        return 0

    dest = proj / "dist" / args.dist
    if not dest.is_dir():
        raise SystemExit(f"Dist directory not found: {dest}")
    report = audit_package(dest, proj, platform=args.dist, strict=args.strict)
    print_audit_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
