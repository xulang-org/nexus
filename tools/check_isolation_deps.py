#!/usr/bin/env python3
"""Verify that every tests/*_isolation.py copies the full transitive local dependency closure."""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
IMPORT_RE = re.compile(r'^\s*(?:\w+\s+)?#"github\.com/xulang-org/nexus/([^"\n]+)"', re.MULTILINE)


def collect_string_literals(py_text: str) -> set[str]:
    literals: set[str] = set()
    tree = ast.parse(py_text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            literals.add(node.value)
    return literals


def build_actual_pkg_deps(policy_pkgs: dict[str, dict]) -> dict[str, set[str]]:
    deps: dict[str, set[str]] = {pkg: set() for pkg in policy_pkgs}
    for pkg in policy_pkgs:
        pkg_dir = ROOT / pkg
        if not pkg_dir.is_dir():
            continue
        for xu_path in pkg_dir.glob('*.xu'):
            src = re.sub(r'^\s*//[^\n]*$', '', xu_path.read_text(encoding='utf-8'), flags=re.MULTILINE)
            for m in IMPORT_RE.finditer(src):
                target = m.group(1)
                if target in policy_pkgs:
                    deps[pkg].add(target)
    return deps


def transitive_closure(root_pkgs: set[str], actual_deps: dict[str, set[str]]) -> set[str]:
    closure: set[str] = set()
    stack = list(root_pkgs)
    while stack:
        pkg = stack.pop()
        if pkg in closure:
            continue
        closure.add(pkg)
        for dep in actual_deps.get(pkg, ()):
            if dep not in closure:
                stack.append(dep)
    return closure


def main() -> int:
    policy = json.loads((ROOT / 'architecture.json').read_text(encoding='utf-8'))
    policy_pkgs: dict[str, dict] = policy['packages']
    actual_deps = build_actual_pkg_deps(policy_pkgs)

    scripts = sorted((ROOT / 'tests').glob('*_isolation.py'))
    if not scripts:
        print('No tests/*_isolation.py scripts found', file=sys.stderr)
        return 1

    errors: list[str] = []
    for script in scripts:
        py_text = script.read_text(encoding='utf-8')
        literals = collect_string_literals(py_text)

        copied_pkgs: set[str] = set()
        copied_dirs: set[str] = set()
        for lit in literals:
            norm = lit.strip('/')
            if not norm:
                continue
            if norm.endswith('.xu'):
                parent = Path(norm).parent.as_posix()
                if parent in policy_pkgs:
                    copied_pkgs.add(parent)
                continue
            if norm in policy_pkgs:
                copied_pkgs.add(norm)
            copied_dirs.add(norm)
            prefix = norm + '/'
            for pkg in policy_pkgs:
                if pkg.startswith(prefix):
                    copied_pkgs.add(pkg)

        xu_files: list[Path] = []
        for lit in literals:
            if not lit.endswith('.xu'):
                continue
            cand = ROOT / lit
            if cand.is_file():
                xu_files.append(cand)
                continue
            if not lit.startswith(('tests/', 'examples/')):
                cand2 = ROOT / 'tests' / lit
                if cand2.is_file():
                    xu_files.append(cand2)
                for d in copied_dirs:
                    cand3 = ROOT / d / lit
                    if cand3.is_file():
                        xu_files.append(cand3)

        if not xu_files:
            errors.append(f'{script.relative_to(ROOT)}: no .xu test/example sources detected')
            continue

        direct_imports: set[str] = set()
        for xf in xu_files:
            src = re.sub(r'^\s*//[^\n]*$', '', xf.read_text(encoding='utf-8'), flags=re.MULTILINE)
            for m in IMPORT_RE.finditer(src):
                direct_imports.add(m.group(1))

        required = transitive_closure(direct_imports, actual_deps)
        missing = sorted(required - copied_pkgs)
        if missing:
            errors.append(f'{script.relative_to(ROOT)}: missing copied packages: {", ".join(missing)}')

    if errors:
        for err in errors:
            print(f'ERROR: {err}', file=sys.stderr)
        return 1

    print(f'PASS: isolation dependency closures verified ({len(scripts)} scripts)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
