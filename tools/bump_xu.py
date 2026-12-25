#!/usr/bin/env python3
"""Update pinned Xu SDK version across xu.xun manifests, code constants, tests, and docs."""
from __future__ import annotations

import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?$")


def apply_update(path: Path, updated: str, dry_run: bool, changed: list[str]) -> None:
    original = path.read_text(encoding="utf-8")
    if updated == original:
        return
    rel = path.relative_to(ROOT).as_posix()
    changed.append(rel)
    if not dry_run:
        path.write_text(updated, encoding="utf-8")


def update_doc_xu_versions(text: str, version: str, *, include_inline_code: bool = False) -> str:
    ver_pat = r"[0-9]+(?:\.[0-9]+)*(?:-[A-Za-z0-9.-]+)?"
    updated = re.sub(rf"\*\*Xu `{ver_pat}`\*\*", f"**Xu `{version}`**", text)
    if include_inline_code:
        updated = re.sub(rf"Xu `{ver_pat}`", f"Xu `{version}`", updated)
    updated = re.sub(rf"Xu \*\*{ver_pat}\*\*", f"Xu **{version}**", updated)
    updated = re.sub(rf"\*\*Xu {ver_pat}\*\*", f"**Xu {version}**", updated)
    updated = re.sub(rf"\*\*Xu SDK v{ver_pat}\*\*", f"**Xu SDK v{version}**", updated)
    updated = re.sub(rf"Xu {ver_pat} SDK", f"Xu {version} SDK", updated)
    updated = re.sub(rf"PASS: Xu SDK {ver_pat}", f"PASS: Xu SDK {version}", updated)
    updated = re.sub(rf"^(xu:\s*!ver\s+){ver_pat}$", rf"\g<1>{version}", updated, flags=re.MULTILINE)
    return updated


def bump_xu_version(version: str, dry_run: bool) -> list[str]:
    if not SEMVER_RE.fullmatch(version):
        raise SystemExit(f"Invalid Xu version {version!r}; expected X.Y.Z or X.Y.Z-prerelease")

    changed: list[str] = []

    manifests = sorted(p for p in ROOT.rglob("xu.xun") if "build" not in p.relative_to(ROOT).parts)
    for manifest in manifests:
        text = manifest.read_text(encoding="utf-8")
        updated, count = re.subn(r"^(xu:\s*!ver\s+)[^\s]+$", rf"\g<1>{version}", text, flags=re.MULTILINE)
        if count == 0:
            raise SystemExit(f"Manifest missing `xu: !ver ...`: {manifest.relative_to(ROOT)}")
        apply_update(manifest, updated, dry_run, changed)

    proj_path = ROOT / "resources/project/mod.xu"
    proj_text = proj_path.read_text(encoding="utf-8")
    proj_updated, count = re.subn(
        r'(pub const DEFAULT_XU_VERSION = ")[^"]+(")',
        rf"\g<1>{version}\g<2>",
        proj_text,
    )
    if count == 0:
        raise SystemExit("resources/project/mod.xu missing DEFAULT_XU_VERSION")
    apply_update(proj_path, proj_updated, dry_run, changed)

    iso_path = ROOT / "tests/phone_isometric_checks.py"
    iso_text = iso_path.read_text(encoding="utf-8")
    iso_updated, count = re.subn(
        r"(xu:\s*!ver\s+)[^\s\\'\"]+",
        rf"\g<1>{version}",
        iso_text,
    )
    if count == 0:
        raise SystemExit("tests/phone_isometric_checks.py missing `xu: !ver ...`")
    apply_update(iso_path, iso_updated, dry_run, changed)

    arch_docs = (
        ROOT / "docs/ENGINE_LAYERING.zh-CN.md",
        ROOT / "docs/STDLIB_BOUNDARY.zh-CN.md",
        ROOT / "docs/ENGINE_COMPLETENESS.zh-CN.md",
    )
    for doc_path in arch_docs:
        if not doc_path.is_file():
            continue
        lines = doc_path.read_text(encoding="utf-8").splitlines(keepends=True)
        head = update_doc_xu_versions("".join(lines[:10]), version, include_inline_code=True)
        tail = update_doc_xu_versions("".join(lines[10:]), version, include_inline_code=False)
        apply_update(doc_path, head + tail, dry_run, changed)

    guide_docs = [ROOT / "README.md", ROOT / "README.en.md", *sorted((ROOT / "guides").glob("*.md"))]
    for doc_path in guide_docs:
        if not doc_path.is_file():
            continue
        doc_text = doc_path.read_text(encoding="utf-8")
        apply_update(doc_path, update_doc_xu_versions(doc_text, version), dry_run, changed)

    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Target Xu SDK version (e.g. 0.16.3)")
    parser.add_argument("--dry-run", action="store_true", help="Print files that would change without modifying them")
    args = parser.parse_args()

    changed = bump_xu_version(args.version, args.dry_run)
    prefix = "[dry-run] " if args.dry_run else ""
    if changed:
        for rel in changed:
            print(f"{prefix}updated {rel}")
    else:
        print(f"{prefix}all files already at Xu {args.version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
