#!/usr/bin/env python3
"""Contract and functional verification suite for `tools/minigame_fortify.py`."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import minigame_fortify as mf  # noqa: E402


def _make_minimal_wasm(local_count: int = 12, include_debug_sections: bool = True) -> bytes:
    """Build a valid minimal Wasm binary exporting `add(i32, i32) -> i32` with `local_count` extra i32 locals."""
    out = bytearray(mf.WASM_MAGIC)

    def add_sec(sec_id: int, payload: bytes) -> None:
        out.append(sec_id)
        out.extend(mf._encode_uleb128(len(payload)))
        out.extend(payload)

    # Type section (1): 1 func type (i32, i32) -> (i32)
    add_sec(1, bytes([1, 0x60, 2, 0x7F, 0x7F, 1, 0x7F]))
    # Function section (3): 1 function using type 0
    add_sec(3, bytes([1, 0]))
    # Export section (7): export "add" -> func 0
    add_sec(7, bytes([1, 3]) + b"add" + bytes([0x00, 0]))
    # Code section (10): 1 body with (local_count x i32), local.get 0, local.get 1, i32.add, end
    local_decl = (
        bytes([1]) + mf._encode_uleb128(local_count) + bytes([0x7F])
        if local_count > 0
        else bytes([0])
    )
    instrs = bytes([0x20, 0x00, 0x20, 0x01, 0x6A, 0x0B])
    body = local_decl + instrs
    code_payload = bytes([1]) + mf._encode_uleb128(len(body)) + body
    add_sec(10, code_payload)

    if include_debug_sections:
        for sec_name in (b"name", b"producers", b".debug_info"):
            cp = mf._encode_uleb128(len(sec_name)) + sec_name + b"debug-payload"
            add_sec(0, cp)

    return bytes(out)


def test_wasm_fortify_and_tamper_detection() -> None:
    raw_wasm = _make_minimal_wasm(local_count=16, include_debug_sections=True)
    secret = "unit-test-secret-2026"
    fortified, meta = mf.fortify_wasm_bytes(
        raw_wasm,
        owner="xulang-org",
        project="demo-game",
        secret=secret,
        platform="wechat",
        appid="wx1122334455667788",
    )
    assert meta["max_locals"] == 16, meta
    assert set(meta["stripped_sections"]) == {"name", "producers", ".debug_info"}, meta

    claim = mf.verify_wasm_watermark(fortified, secret)
    assert claim["org"] == "xulang-org", claim
    assert claim["project"] == "demo-game", claim
    assert claim["platform"] == "wechat", claim
    assert claim["appid"] == "wx1122334455667788", claim

    # Wrong key must fail authentication
    try:
        mf.verify_wasm_watermark(fortified, "wrong-key")
        raise AssertionError("Expected wrong key to fail Wasm watermark verification")
    except ValueError:
        pass

    # Tampering with 1 byte in Wasm code section must invalidate HMAC binding
    tampered = bytearray(fortified)
    idx = tampered.index(b"\x20\x00\x20\x01\x6a")
    tampered[idx + 4] = 0x6B  # mutate i32.add -> i32.sub
    try:
        mf.verify_wasm_watermark(bytes(tampered), secret)
        raise AssertionError("Expected code-section tampering to fail Wasm watermark HMAC")
    except ValueError:
        pass

    # Wasm3 stack overflow guard (> 900 locals must fail)
    overflow_wasm = _make_minimal_wasm(local_count=925, include_debug_sections=False)
    try:
        mf.verify_wasm3_locals(overflow_wasm, limit=900)
        raise AssertionError("Expected > 900 locals to fail Wasm3 stack check")
    except ValueError:
        pass

    # Verify fortified Wasm binary executes cleanly in V8 / Node WebAssembly engine if available
    node_bin = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").is_file() else None)
    if node_bin:
        with tempfile.NamedTemporaryFile(suffix=".wasm", delete=False) as tf:
            tf.write(fortified)
            wasm_path = Path(tf.name)
        try:
            js_check = (
                "const fs = require('node:fs');"
                f"const buf = fs.readFileSync({json.dumps(str(wasm_path))});"
                "WebAssembly.instantiate(buf).then(({instance}) => {"
                "  if (instance.exports.add(19, 23) !== 42) process.exit(2);"
                "}).catch(e => { console.error(e); process.exit(1); });"
            )
            subprocess.run([node_bin, "-e", js_check], check=True)
        finally:
            wasm_path.unlink(missing_ok=True)


def test_runtime_sanitization_and_static_audit() -> None:
    for plat in ("wechat", "douyin", "web"):
        for rt_name in ("canvas.js", "wasm.js", "minigame_host.js", "orbit.js", "xiaozhan_runtime.js", "renderer3d.js", "audio.js"):
            raw = (ROOT / "platform/webgl" / rt_name).read_text(encoding="utf-8")
            sanitized = mf.sanitize_nexus_runtime_js(raw, target_platform=plat, strip_async_wasm=True)
            errs = mf.audit_js_source(sanitized, rt_name, target_platform=plat, require_iife=True)
            assert not errs, f"{plat}/{rt_name} failed audit: {errs}"
            if rt_name == "wasm.js":
                assert "async " not in sanitized and "await " not in sanitized

    # Verify positive detection of TDZ, assign_to_const, cross-platform leaks, and ES2020 operators
    tdz_sample = '(function () {\n"use strict";\nfunction f() { return lateVal + 1; }\nconst lateVal = 10;\nf();\n})();\n'
    tdz_errs = mf.audit_js_source(tdz_sample, "tdz.js", target_platform="wechat")
    assert any("tdz_access" in e and "lateVal" in e for e in tdz_errs), tdz_errs

    # Verify block & arrow-parameter shadowing do NOT trigger false positives
    shadow_ok = (
        '(function () {\n"use strict";\n'
        'const items = [{ id: 1 }, { id: 2 }];\n'
        'const hit = items.find(b => b.id === 2);\n'
        '{ const b = 99; console.log(b); }\n'
        'const b = hit ? hit.id : 0;\n'
        'function inner(b) { b = b + 1; return b; }\n'
        'console.log(b, inner(3));\n'
        '})();\n'
    )
    assert mf.audit_js_source(shadow_ok, "shadow_ok.js", target_platform="wechat") == []

    const_mut = '(function () {\n"use strict";\nconst fixed = 5; fixed = 6;\n})();\n'
    cm_errs = mf.audit_js_source(const_mut, "const_mut.js", target_platform="wechat")
    assert any("assign_to_const" in e and "fixed" in e for e in cm_errs), cm_errs

    leak_wx = '(function () {\n"use strict";\nif (typeof tt.checkShortcut === "function") {}\n})();\n'
    assert any("cross-platform symbol" in e for e in mf.audit_js_source(leak_wx, "leak.js", target_platform="wechat"))

    leak_dy = '(function () {\n"use strict";\nconst w = typeof WXWebAssembly !== "undefined";\n})();\n'
    assert any("cross-platform symbol" in e for e in mf.audit_js_source(leak_dy, "leak.js", target_platform="douyin"))


def test_js_obfuscation_watermark_and_vm_equivalence() -> None:
    sample_js = (
        '(function () {\n'
        '"use strict";\n'
        '// Comment with UTF-8: Nexus示例游戏版权保护\n'
        'const dep = require("./dep_mod");\n'
        'const SECRET_LABEL = "示例工坊补给 · 测试道具";\n'
        'const MULTIPLIER = 7;\n'
        'function computeBonus(baseScore) {\n'
        '    const boosted = baseScore * MULTIPLIER + dep.offset;\n'
        '    return SECRET_LABEL + ":" + boosted;\n'
        '}\n'
        'class HelperBox {\n'
        '    computeBonus(v) { return v + 1; }\n'
        '}\n'
        'const alpha = 11;\n'
        'const beta = 22;\n'
        'const gamma = 33;\n'
        'const exported = {\n'
        '    alpha,\n'
        '    beta,\n'
        '    gamma,\n'
        '    run(x) {\n'
        '        const box = new HelperBox();\n'
        '        return computeBonus(box.computeBonus(x));\n'
        '    },\n'
        '};\n'
        'module.exports = exported;\n'
        '})();\n'
    )
    secret = "js-wm-secret-key"
    obf_js, smap_raw = mf.fortify_js_source(
        sample_js,
        file_name="host/sample.js",
        owner="xulang-org",
        project="demo-game",
        secret=secret,
        level=2,
        embed_watermark=True,
        emit_sourcemap=True,
    )
    # 1. `require("./dep_mod")` and `"use strict"` stay literal; UTF-8 business copy is XOR-encoded
    assert 'require("./dep_mod")' in obf_js, obf_js
    assert '"use strict"' in obf_js, obf_js
    assert "示例工坊补给" not in obf_js, "Expected UTF-8 string literal to be encoded in _$nxs table"
    assert "MULTIPLIER" not in obf_js, "Expected internal const identifier MULTIPLIER to be mangled"
    # Shorthand keys `alpha`, `beta`, `gamma` and class method `computeBonus` must NOT be broken!
    assert "alpha" in obf_js and "beta" in obf_js and "gamma" in obf_js, obf_js

    # 2. Watermark works even on < 2 KB JS files and detects tampering
    wm_claim = mf.verify_js_watermark(obf_js, secret)
    assert wm_claim["org"] == "xulang-org" and wm_claim["file"] == "host/sample.js", wm_claim

    # 3. SourceMap v3 validity
    assert smap_raw is not None
    smap = json.loads(smap_raw)
    assert smap["version"] == 3
    assert smap["file"] == "sample.js"
    assert len(smap["mappings"].split(";")) == len(obf_js.rstrip("\n").split("\n"))

    # 4. Fortified JS passes strict Douyin/WeChat static audit
    assert mf.audit_js_source(obf_js, "host/sample.js", target_platform="douyin", require_iife=True) == []

    # 5. Functional execution equivalence in Node VM
    node_bin = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").is_file() else None)
    if node_bin:
        runner = (
            "const vm = require('node:vm');\n"
            "function evalMod(code) {\n"
            "  const m = { exports: {} };\n"
            "  const ctx = { module: m, exports: m.exports, require: () => ({ offset: 5 }), console };\n"
            "  ctx.globalThis = ctx;\n"
            "  vm.runInNewContext(code, ctx);\n"
            "  return m.exports;\n"
            "}\n"
            f"const orig = evalMod({json.dumps(sample_js)});\n"
            f"const fort = evalMod({json.dumps(obf_js)});\n"
            "if (orig.alpha !== fort.alpha || orig.beta !== fort.beta || orig.gamma !== fort.gamma) process.exit(3);\n"
            "if (orig.run(9) !== fort.run(9)) { console.error(orig.run(9), fort.run(9)); process.exit(4); }\n"
        )
        subprocess.run([node_bin, "-e", runner], check=True)


def test_package_pipeline_wechat_and_douyin() -> None:
    secret = "pkg-pipeline-secret"
    with tempfile.TemporaryDirectory(prefix=".nx-fortify-test-") as tmp:
        root = Path(tmp)

        # Stage WeChat package (1 large >= 20 KB JS + 1 small entry JS + 1 Wasm + secret-leak negative test)
        wx_dir = root / "wechat-pkg"
        wx_dir.mkdir()
        (wx_dir / "game.wasm").write_bytes(_make_minimal_wasm(local_count=8))
        (wx_dir / "game.js").write_text(
            'const { boot } = require("./app_entry");\nboot(wx);\n',
            encoding="utf-8",
        )
        big_body = "\n".join(f"const K_{i} = {i};" for i in range(1300))
        (wx_dir / "app_entry.js").write_text(
            '(function () {\n"use strict";\n'
            + big_body
            + '\nmodule.exports = { boot: function (api) { return K_0 + (api ? 1 : 0); } };\n})();\n',
            encoding="utf-8",
        )

        # Secret file inside package must be blocked immediately
        (wx_dir / "id_rsa.conf").write_text("secret", encoding="utf-8")
        try:
            mf.audit_package_directory(wx_dir, target_platform="wechat")
            raise AssertionError("Expected leaked id_rsa.conf inside package directory to be rejected")
        except ValueError:
            pass
        (wx_dir / "id_rsa.conf").unlink()

        (wx_dir / "runtime").mkdir(parents=True)
        (wx_dir / "runtime/canvas.js").write_text(
            '(function () {\n"use strict";\n'
            + "\n".join(f"const C_{i} = {i};" for i in range(1100))
            + "\nclass WebGLCanvas {}\nmodule.exports = { WebGLCanvas: WebGLCanvas };\n})();\n",
            encoding="utf-8",
        )
        wx_report = mf.fortify_minigame_package(
            wx_dir,
            platform="wechat",
            owner="xulang-org",
            project="demo-wx",
            secret=secret,
            appid="wx0123456789abcdef",
        )
        assert len(wx_report["wasm_files"]) == 1
        assert wx_report["js_fortified_files"] == 0, "WeChat mode must avoid double-obfuscating JS"
        cfg = json.loads((wx_dir / "code.fortify.config.json").read_text(encoding="utf-8"))
        assert "app_entry.js" in cfg["watermark"]["files"] and "runtime/canvas.js" in cfg["watermark"]["files"], cfg
        assert cfg.get("platform_lock", {}).get("name") == "平台锁", cfg
        obf_set = {f for task in cfg["obfuscation"]["tasks"] for f in task["files"]}
        assert set(cfg["platform_lock"]["files"]) == obf_set, cfg
        for wm_file in cfg["watermark"]["files"]:
            assert wm_file in obf_set, f"{wm_file} in watermark.files must also be in obfuscation.tasks to avoid WXAG_OBF_PLUGIN obf_level:0 AST bug"
        assert mf.verify_wasm_watermark((wx_dir / "game.wasm").read_bytes(), secret)["appid"] == "wx0123456789abcdef"

        # Stage Douyin package
        dy_dir = root / "douyin-pkg"
        (dy_dir / "host").mkdir(parents=True)
        (dy_dir / "game.wasm").write_bytes(_make_minimal_wasm(local_count=8))
        (dy_dir / "game.js").write_text(
            'const cfg = require("./host/ad_config");\n'
            'if (typeof tt.checkShortcut === "function") { tt.checkShortcut({}); }\n'
            'if (typeof tt.addShortcut === "function") { tt.addShortcut({}); }\n'
            'if (typeof tt.requestSubscribeMessage === "function") { tt.requestSubscribeMessage({ tmplIds: cfg.ids }); }\n',
            encoding="utf-8",
        )
        (dy_dir / "host/ad_config.js").write_text(
            'const INTERNAL_CFG = { title: "示例3D小游戏", ids: ["MSG_01"] };\nmodule.exports = INTERNAL_CFG;\n',
            encoding="utf-8",
        )
        dy_report = mf.fortify_minigame_package(
            dy_dir,
            platform="douyin",
            owner="xulang-org",
            project="demo-dy",
            secret=secret,
            appid="tt0123456789abcdef01",
        )
        assert dy_report["js_fortified_files"] == 2, dy_report
        dy_game_js = (dy_dir / "game.js").read_text(encoding="utf-8")
        assert "tt.checkShortcut(" in dy_game_js and "tt.addShortcut(" in dy_game_js
        assert mf.verify_js_watermark(dy_game_js, secret)["project"] == "demo-dy"
        assert (dy_dir / "game.js.map").is_file() and (dy_dir / "host/ad_config.js.map").is_file()
        assert mf.verify_wasm_watermark((dy_dir / "game.wasm").read_bytes(), secret)["platform"] == "douyin"


def _make_proteus_wasm(
    *,
    bad_branch_underflow: bool = False,
    bad_stack_end: bool = False,
    include_simd: bool = False,
) -> bytes:
    """Build a synthetic Wasm module exercising mutable globals, call invalidation, branch unwind, and SIMD128."""
    out = bytearray(mf.WASM_MAGIC)

    def add_sec(sec_id: int, payload: bytes) -> None:
        out.append(sec_id)
        out.extend(mf._encode_uleb128(len(payload)))
        out.extend(payload)

    # Type 0: (i32, i32) -> (i32); Type 1: () -> (i32)
    add_sec(1, bytes([2, 0x60, 2, 0x7F, 0x7F, 1, 0x7F, 0x60, 0, 1, 0x7F]))
    # Function section: fn0 uses type 0 ("compute_score"), fn1 uses type 1 (helper)
    add_sec(3, bytes([2, 0, 1]))
    # Global section: 1 mutable i32 global = 0
    add_sec(6, bytes([1, 0x7F, 0x01, 0x41, 0x00, 0x0B]))
    # Export section: compute_score -> func 0, memory
    add_sec(7, bytes([1, 13]) + b"compute_score" + bytes([0x00, 0]))

    # fn0 body:
    # - sets mutable global 0, calls fn1 (invalidates mutable global 0), drops helper result
    # - enters (block (result i32) ...): pushes extra i32(99) + i32.add before `br 0` (unwind=1), or underflows if bad
    # - optionally runs SIMD128 v128.const + i8x16.shuffle + i32x4.add + extract_lane -> drop
    b0 = bytearray([0])  # 0 locals
    b0.extend([0x41, 0x07, 0x24, 0x00])  # i32.const 7; global.set 0
    b0.extend([0x10, 0x01, 0x1A])        # call fn1; drop
    b0.extend([0x02, 0x7F])              # block (result i32)
    if bad_branch_underflow:
        b0.extend([0x0C, 0x00])          # br 0 with empty stack for result i32!
    else:
        b0.extend([0x41, 0x2A])          # i32.const 42 (junk to be unwound by br)
        b0.extend([0x20, 0x00, 0x20, 0x01, 0x6A])  # local.get 0; local.get 1; i32.add
        b0.extend([0x0C, 0x00])          # br 0 (unwinds extra 42)
    b0.append(0x0B)                      # end block -> stack height 1
    if include_simd:
        b0.extend([0xFD, 0x0C])          # v128.const (subop 12)
        b0.extend(b"\x01" * 16)
        b0.extend([0xFD, 0x0C])          # v128.const
        b0.extend(b"\x02" * 16)
        b0.extend([0xFD, 0x0D])          # i8x16.shuffle (subop 13)
        b0.extend(bytes(range(16)))
        b0.extend([0xFD, 0x9B, 0x01])    # i32x4.extract_lane 0 (subop 27? wait 0x1B=27 uleb 1 byte)
        # Note: uleb128(27) == 0x1B (extract_lane_s i32x4)
    if bad_stack_end:
        b0.extend([0x41, 0x01])          # extra value -> stack height mismatch at end
    b0.append(0x0B)                      # end fn0

    if include_simd:
        # Rewrite the extract_lane above with exact uleb128(27)=0x1B, lane=0, drop
        b0 = bytearray([0, 0x41, 0x07, 0x24, 0x00, 0x10, 0x01, 0x1A, 0x02, 0x7F, 0x41, 0x2A, 0x20, 0x00, 0x20, 0x01, 0x6A, 0x0C, 0x00, 0x0B])
        b0.extend([0xFD, 0x0C] + [1] * 16)
        b0.extend([0xFD, 0x0C] + [2] * 16)
        b0.extend([0xFD, 0x0D] + list(range(16)))
        b0.extend([0xFD, 0x1B, 0x00, 0x1A, 0x0B])  # i32x4.extract_lane 0; drop; end

    b1 = bytes([0, 0x23, 0x00, 0x0B])    # fn1: global.get 0; end

    code_sec = bytearray([2])
    for body in (b0, b1):
        code_sec.extend(mf._encode_uleb128(len(body)))
        code_sec.extend(body)
    add_sec(10, bytes(code_sec))

    # Data section (11): passive segment with cold panic + sensitive business anchor
    raw_strs = b"panic: secret state magic mismatch\x00score_bonus_table\x00render_quad\x00"
    seg = bytearray([1])  # 1 segment
    seg.append(1)         # flags=1 passive
    seg.extend(mf._encode_uleb128(len(raw_strs)))
    seg.extend(raw_strs)
    add_sec(11, bytes(seg))

    # Debug custom section to confirm audit + strip
    sec_name = b"name"
    add_sec(0, mf._encode_uleb128(len(sec_name)) + sec_name + b"\x01\x00")
    return bytes(out)


def test_proteus_and_decompile_hardening() -> None:
    good = _make_proteus_wasm(include_simd=True)
    p_report = mf.verify_wasm_proteus_soundness(good)
    assert p_report["status"] == "PASS", p_report
    assert p_report["max_branch_unwind"] >= 1, p_report
    assert p_report["post_call_global_invalidations"] >= 1, p_report
    assert p_report["simd_instructions"] >= 4, p_report

    # Negative 1: branch operand-discard underflow must fail
    try:
        mf.verify_wasm_proteus_soundness(_make_proteus_wasm(bad_branch_underflow=True))
        raise AssertionError("Expected Proteus to reject branch operand-discard underflow")
    except ValueError as exc:
        assert "branch operand-discard underflow" in str(exc), exc

    # Negative 2: end stack height mismatch must fail
    try:
        mf.verify_wasm_proteus_soundness(_make_proteus_wasm(bad_stack_end=True))
        raise AssertionError("Expected Proteus to reject end stack height mismatch")
    except ValueError as exc:
        assert "stack height mismatch" in str(exc), exc

    # Negative 3: stack depth limit overflow must fail
    try:
        mf.verify_wasm_proteus_soundness(good, max_stack_depth=2)
        raise AssertionError("Expected Proteus to reject stack depth above limit")
    except ValueError as exc:
        assert "stack overflow risk" in str(exc), exc

    # Audit before hardening: catches debug section, semantic export, panic anchor, and sensitive anchor
    before = mf.audit_wasm_decompile_surface(good)
    assert before["debug_sections"] == ["name"], before
    assert "compute_score" in before["semantic_exports"], before
    assert before["panic_anchor_count"] >= 1, before
    assert before["sensitive_anchor_count"] >= 1, before
    assert before["exposure_score"] == 36, before

    # Fortify with Proteus + export minification + diagnostic scrubbing
    secret = "proteus-decompile-secret"
    hardened, meta = mf.fortify_wasm_bytes(
        good,
        owner="xulang-org",
        project="demo-project",
        secret=secret,
        platform="wechat",
        minify_exports=True,
        scrub_diagnostics=True,
        extra_scrub_prefixes=(b"score_bonus",),
    )
    emap = meta["export_map"]
    assert isinstance(emap, dict) and "compute_score" in emap, meta
    new_exp = emap["compute_score"]
    assert new_exp != "compute_score" and new_exp.startswith("_x"), meta
    assert meta["scrubbed_diagnostics"]["scrubbed_count"] == 2, meta
    after = meta["decompile_audit"]
    assert after["exposure_score"] == 0, after
    assert mf.verify_wasm_watermark(hardened, secret)["project"] == "demo-project"

    # Rewrite JS glue referencing exports.compute_score and exports["compute_score"], leaving comments untouched
    js_glue = (
        '// keep compute_score in comments: instance.exports.compute_score\n'
        'function runScore(inst) { return inst.exports.compute_score(10, 11) + inst.exports["compute_score"](9, 12); }\n'
    )
    rewritten_js = mf.rewrite_js_wasm_exports(js_glue, emap)
    assert f"inst.exports.{new_exp}(10, 11)" in rewritten_js, rewritten_js
    assert f'inst.exports["{new_exp}"](9, 12)' in rewritten_js, rewritten_js
    assert "// keep compute_score in comments: instance.exports.compute_score" in rewritten_js, rewritten_js

    # Execute fortified .wasm with rewritten JS glue in Node V8
    node_bin = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").is_file() else None)
    if node_bin:
        with tempfile.NamedTemporaryFile(suffix=".wasm", delete=False) as tf:
            tf.write(hardened)
            wpath = Path(tf.name)
        try:
            script = (
                "const fs = require('node:fs');\n"
                f"const buf = fs.readFileSync({json.dumps(str(wpath))});\n"
                + rewritten_js + "\n"
                "WebAssembly.instantiate(buf).then(({instance}) => {\n"
                "  if (runScore(instance) !== 42) process.exit(3);\n"
                "}).catch(e => { console.error(e); process.exit(1); });\n"
            )
            subprocess.run([node_bin, "-e", script], check=True)
        finally:
            wpath.unlink(missing_ok=True)


def main() -> int:
    test_wasm_fortify_and_tamper_detection()
    test_runtime_sanitization_and_static_audit()
    test_js_obfuscation_watermark_and_vm_equivalence()
    test_package_pipeline_wechat_and_douyin()
    test_proteus_and_decompile_hardening()
    print("PASS: Nexus minigame_fortify Wasm/JS watermarking, Proteus soundness, anti-decompile audit, obfuscation & SourceMap v3")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
