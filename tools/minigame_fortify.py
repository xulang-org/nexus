#!/usr/bin/env python3
"""Nexus Engine unified mini-game & WebGL code protection pipeline.

Provides three coordinated protection layers across WeChat Mini Game, Douyin Mini Game, and Web:
1. Wasm Binary Hardening & Cryptographic Authorship Watermark (`nx.wm` custom section + Wasm3 stack audit)
2. Cross-Platform JS Sanitization, Isolation & Static `codeFortify` Gate (ES2017 lowering, TDZ / const-assign / secret-leak audit, IIFE wrapping)
3. Dual-Mode JS Protection:
   - `nexus` mode (Douyin / Web / standalone): zero-dependency scope-safe identifier mangling, string literal table encoding (skipping `require(...)` and `"use strict"`), cryptographic steganographic JS watermark (works even on < 20 KB files), and SourceMap v3 generation.
   - `wechat` mode: avoids double-obfuscation per WeChat's official guidance, embeds the Wasm binary watermark, validates all JS against WeChat `codeFortify` static rules, emits size-verified `code.fortify.config.json` (>= 20 KB watermark targets), and optionally drives `minigame-code-fortify-cli` into an isolated output directory.
"""
from __future__ import annotations

import argparse
import base64
import bisect
from dataclasses import dataclass
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import time
from typing import Iterable, Sequence

WASM_MAGIC = b"\x00asm\x01\x00\x00\x00"
NX_WASM_SECTION_NAME = "nx.wm"
NX_WASM_WM_MAGIC = b"NXWM\x01"
NX_JS_WM_MAGIC = b"NXJW\x01"
DEFAULT_WASM3_MAX_LOCALS = 900
DEFAULT_WASM3_MAX_STACK_DEPTH = 512
WECHAT_WATERMARK_MIN_BYTES = 20 * 1024

DEFAULT_PRESERVED_WASM_EXPORTS = frozenset({
    "memory",
    "_start",
    "__wasm_call_ctors",
    "_initialize",
    "malloc",
    "free",
})

WASM_DIAG_SCRUB_PREFIXES = (
    b"panic: ",
    b"assertion failed",
    b"runtime error:",
    b"index out of bounds",
)

WASM_PANIC_ANCHOR_KEYWORDS = (
    "panic:",
    "invalid ",
    "out of bounds",
    "truncated ",
    "short ",
    "mismatch",
    "assert",
    ".xu:",
    "unexpected ",
    "exceeds ",
)

WASM_SENSITIVE_KEYWORDS = (
    "score",
    "coin",
    "reward",
    "ad_",
    "share_",
    "magic",
    "secret",
    "token",
    "cheat",
    "verify",
    "state",
    "level",
    "price",
    "pay",
)

FORBIDDEN_SECRET_FILENAMES = frozenset({
    "id_rsa",
    "id_rsa.conf",
    "id_rsa.pem",
    "fortify_rsa",
    "fortify_rsa.pem",
    "private_key.pem",
})

PRIVATE_KEY_HEADER_RE = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")

JS_KEYWORDS_AND_GLOBALS = frozenset({
    # Keywords & literals
    "async", "await", "break", "case", "catch", "class", "const", "continue",
    "debugger", "default", "delete", "do", "else", "enum", "export", "extends", "false",
    "finally", "for", "from", "function", "get", "if", "implements", "import", "in",
    "instanceof", "interface", "let", "new", "null", "of", "package", "private",
    "protected", "public", "return", "set", "static", "super", "switch", "this", "throw",
    "true", "try", "typeof", "undefined", "var", "void", "while", "with", "yield",
    # Standard JS & browser / mini-program / mini-game globals
    "App", "Array", "ArrayBuffer", "Audio", "AudioContext", "Boolean", "Component",
    "DataView", "Date", "Error", "Float32Array", "Float64Array", "Function", "Image",
    "ImageData", "Infinity", "Int16Array", "Int32Array", "Int8Array", "JSON", "Map",
    "Math", "NaN", "Number", "Object", "Page", "Path2D", "Promise", "Proxy",
    "RangeError", "ReferenceError", "Reflect", "RegExp", "Set", "String", "Symbol",
    "SyntaxError", "TextDecoder", "TextEncoder", "TypeError", "URL", "URLSearchParams",
    "Uint16Array", "Uint32Array", "Uint8Array", "Uint8ClampedArray", "WeakMap",
    "WeakSet", "WebAssembly", "webkitAudioContext", "arguments",
    "cancelAnimationFrame", "clearInterval", "clearTimeout", "console", "decodeURI",
    "decodeURIComponent", "document", "encodeURI", "encodeURIComponent", "eval",
    "exports", "fetch", "getApp", "getCurrentPages", "global", "globalThis",
    "isFinite", "isNaN", "localStorage", "location", "module", "navigator",
    "parseFloat", "parseInt", "performance", "process", "queueMicrotask",
    "requestAnimationFrame", "require", "requirePlugin", "self", "setImmediate",
    "setInterval", "setTimeout", "tt", "TTWebAssembly", "window", "wx",
    "WXWebAssembly",
})


# ---------------------------------------------------------------------------
# Cryptographic Stream Helper (Pure Stdlib SHA-256 CTR + HMAC-SHA256)
# ---------------------------------------------------------------------------

def _derive_keys(secret: str) -> tuple[bytes, bytes, bytes]:
    seed = hashlib.sha256(("nexus-fortify-v1:" + secret).encode("utf-8")).digest()
    enc_key = hashlib.sha256(b"enc:" + seed).digest()
    mac_key = hashlib.sha256(b"mac:" + seed).digest()
    key_id = hashlib.sha256(b"kid:" + seed).digest()[:4]
    return enc_key, mac_key, key_id


def _sha256_ctr_xor(data: bytes, enc_key: bytes, nonce: bytes) -> bytes:
    out = bytearray(len(data))
    counter = 0
    off = 0
    while off < len(data):
        block = hashlib.sha256(enc_key + nonce + struct.pack("<I", counter)).digest()
        take = min(len(block), len(data) - off)
        for i in range(take):
            out[off + i] = data[off + i] ^ block[i]
        off += take
        counter += 1
    return bytes(out)


def _seal_claim(magic: bytes, claim: dict[str, object], secret: str, bind_digest: bytes = b"") -> bytes:
    enc_key, mac_key, key_id = _derive_keys(secret)
    plaintext = json.dumps(claim, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    nonce = hashlib.sha256(enc_key + plaintext + bind_digest).digest()[:12]
    ciphertext = _sha256_ctr_xor(plaintext, enc_key, nonce)
    header = magic + key_id + nonce + struct.pack("<I", len(ciphertext))
    tag = hmac.new(mac_key, header + bind_digest + ciphertext, hashlib.sha256).digest()[:16]
    return header + tag + ciphertext


def _open_claim(magic: bytes, blob: bytes, secret: str, bind_digest: bytes = b"") -> dict[str, object]:
    min_len = len(magic) + 4 + 12 + 4 + 16
    if len(blob) < min_len or blob[:len(magic)] != magic:
        raise ValueError("Watermark header magic mismatch")
    enc_key, mac_key, expected_kid = _derive_keys(secret)
    pos = len(magic)
    kid = blob[pos:pos + 4]
    pos += 4
    if not hmac.compare_digest(kid, expected_kid):
        raise ValueError("Watermark secret key ID mismatch")
    nonce = blob[pos:pos + 12]
    pos += 12
    (ct_len,) = struct.unpack("<I", blob[pos:pos + 4])
    pos += 4
    header = blob[:pos]
    tag = blob[pos:pos + 16]
    pos += 16
    ciphertext = blob[pos:pos + ct_len]
    if len(ciphertext) != ct_len:
        raise ValueError("Watermark ciphertext truncated")
    expected_tag = hmac.new(mac_key, header + bind_digest + ciphertext, hashlib.sha256).digest()[:16]
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Watermark HMAC integrity check failed (tampered binary or wrong key)")
    plaintext = _sha256_ctr_xor(ciphertext, enc_key, nonce)
    return json.loads(plaintext.decode("utf-8"))


# ---------------------------------------------------------------------------
# Layer 1: Wasm Binary Hardening, Stack Audit & Cryptographic Watermark
# ---------------------------------------------------------------------------

def _read_uleb128(data: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        b = data[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if (b & 0x80) == 0:
            return result, pos
        shift += 7


def _encode_uleb128(val: int) -> bytes:
    if val < 0:
        raise ValueError("ULEB128 requires non-negative integer")
    out = bytearray()
    while True:
        byte = val & 0x7F
        val >>= 7
        if val:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _read_sleb128(data: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    size = len(data)
    while True:
        if pos >= size:
            raise ValueError("Truncated SLEB128 integer")
        b = data[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        shift += 7
        if (b & 0x80) == 0:
            if (b & 0x40) != 0:
                result |= -(1 << shift)
            return result, pos


def _skip_limits(data: bytes, pos: int) -> int:
    flags = data[pos]
    pos += 1
    _, pos = _read_uleb128(data, pos)
    if flags & 0x01:
        _, pos = _read_uleb128(data, pos)
    return pos


def _skip_init_expr(data: bytes, pos: int) -> int:
    n = len(data)
    while pos < n:
        op = data[pos]
        pos += 1
        if op == 0x0B:
            return pos
        if op in (0x41, 0x42):
            _, pos = _read_sleb128(data, pos)
        elif op == 0x43:
            pos += 4
        elif op == 0x44:
            pos += 8
        elif op in (0x23, 0xD2):
            _, pos = _read_uleb128(data, pos)
        elif op == 0xD0:
            pos += 1
        elif op == 0xFD:
            sub, pos = _read_uleb128(data, pos)
            if sub == 12:
                pos += 16
        else:
            raise ValueError(f"Unsupported opcode 0x{op:02x} in Wasm init expr")
    raise ValueError("Unterminated Wasm init expr")


@dataclass
class _ProteusFrame:
    kind: str  # "func", "block", "loop", "if", "else"
    start_height: int
    param_arity: int
    result_arity: int
    label_arity: int
    polymorphic: bool = False


_SIMD_UNARY_SUBOPS = frozenset({
    *range(15, 21),     # splat
    77,                 # v128.not
    83,                 # v128.any_true
    94, 95,             # f32x4.demote_f64x2_zero, f64x2.promote_low_f32x4
    96, 97, 98, 99, 100, 103, 104, 105, 106,  # i8x16 unary + i16x8 extend
    124, 125, 126, 127,  # extadd_pairwise
    128, 129, 131, 132, 135, 136, 137, 138,  # i16x8 unary + i32x4 extend
    160, 161, 163, 164, 167, 168, 169, 170,  # i32x4 unary + i64x2 extend
    192, 193, 195, 196,  # i64x2 abs/neg/all_true/bitmask
    224, 225, 226, 227,  # f32x4 ceil/floor/trunc/nearest
    236, 237, 238, 239,  # f64x2 ceil/floor/trunc/nearest
    248, 249, 250, 251, 252, 253, 254, 255,  # f32x4/f64x2 abs/neg/sqrt & convert
})


def _parse_wasm_data_segments(payload: bytes) -> list[tuple[int, int, int, int]]:
    """Return list of `(hdr_start, bytes_start, bytes_len, hdr_end)` offsets within section 11 payload."""
    seg_cnt, p = _read_uleb128(payload, 0)
    segs: list[tuple[int, int, int, int]] = []
    for _ in range(seg_cnt):
        hdr_start = p
        flags, p = _read_uleb128(payload, p)
        if flags == 0:
            p = _skip_init_expr(payload, p)
        elif flags == 1:
            pass
        elif flags == 2:
            _, p = _read_uleb128(payload, p)
            p = _skip_init_expr(payload, p)
        else:
            raise ValueError(f"Unsupported Wasm data segment flags={flags}")
        blen, p = _read_uleb128(payload, p)
        bstart = p
        bend = p + blen
        if bend > len(payload):
            raise ValueError("Truncated Wasm data segment")
        segs.append((hdr_start, bstart, blen, bend))
        p = bend
    return segs


def verify_wasm_proteus_soundness(
    wasm_bytes: bytes,
    *,
    max_locals_limit: int = DEFAULT_WASM3_MAX_LOCALS,
    max_stack_depth: int = DEFAULT_WASM3_MAX_STACK_DEPTH,
) -> dict[str, object]:
    """Proteus-inspired Wasm CFG/stack-height/branch-unwind & post-call global soundness audit."""
    types: list[tuple[int, int]] = []
    import_func_types: list[int] = []
    defined_func_types: list[int] = []
    globals_mut: list[bool] = []
    code_payload: bytes | None = None

    for sec_id, payload, _ in _iter_wasm_sections(wasm_bytes):
        if sec_id == 1:
            cnt, p = _read_uleb128(payload, 0)
            for _ in range(cnt):
                form = payload[p]
                p += 1
                if form != 0x60:
                    raise ValueError(f"Unsupported Wasm type form 0x{form:02x}")
                pcnt, p = _read_uleb128(payload, p)
                p += pcnt
                rcnt, p = _read_uleb128(payload, p)
                p += rcnt
                types.append((pcnt, rcnt))
        elif sec_id == 2:
            cnt, p = _read_uleb128(payload, 0)
            for _ in range(cnt):
                mlen, p = _read_uleb128(payload, p)
                p += mlen
                nlen, p = _read_uleb128(payload, p)
                p += nlen
                kind = payload[p]
                p += 1
                if kind == 0:
                    tidx, p = _read_uleb128(payload, p)
                    import_func_types.append(tidx)
                elif kind == 1:
                    p += 1
                    p = _skip_limits(payload, p)
                elif kind == 2:
                    p = _skip_limits(payload, p)
                elif kind == 3:
                    p += 1
                    mut = payload[p]
                    p += 1
                    globals_mut.append(mut != 0)
                else:
                    raise ValueError(f"Unsupported Wasm import kind {kind}")
        elif sec_id == 3:
            cnt, p = _read_uleb128(payload, 0)
            for _ in range(cnt):
                tidx, p = _read_uleb128(payload, p)
                defined_func_types.append(tidx)
        elif sec_id == 6:
            cnt, p = _read_uleb128(payload, 0)
            for _ in range(cnt):
                p += 1
                mut = payload[p]
                p += 1
                globals_mut.append(mut != 0)
                p = _skip_init_expr(payload, p)
        elif sec_id == 10:
            code_payload = payload

    all_func_types = import_func_types + defined_func_types
    max_locals = 0
    overall_max_stack = 0
    max_branch_unwind = 0
    post_call_global_invalidations = 0
    simd_count = 0
    indirect_call_count = 0
    loop_count = 0

    def pop_push(frames: list[_ProteusFrame], height: int, pops: int, pushes: int, ctx: str) -> int:
        if not frames[-1].polymorphic and height < frames[-1].start_height + pops:
            raise ValueError(f"Proteus soundness violation: operand stack underflow at {ctx}")
        new_h = max(frames[-1].start_height, height - pops) + pushes
        return new_h

    def check_branch(frames: list[_ProteusFrame], height: int, depth: int, ctx: str) -> int:
        if depth < 0 or depth >= len(frames):
            raise ValueError(f"Proteus soundness violation: invalid branch label depth {depth} at {ctx}")
        tgt = frames[-1 - depth]
        req = tgt.start_height + tgt.label_arity
        if not frames[-1].polymorphic and height < req:
            raise ValueError(
                f"Proteus soundness violation: branch operand-discard underflow at {ctx} "
                f"(height={height}, required={req})"
            )
        if frames[-1].polymorphic:
            return 0
        return height - req

    if code_payload is not None:
        fn_count, cp = _read_uleb128(code_payload, 0)
        for fi in range(fn_count):
            body_len, cp = _read_uleb128(code_payload, cp)
            body_end = cp + body_len
            decl_cnt, p = _read_uleb128(code_payload, cp)
            total_locals = 0
            for _ in range(decl_cnt):
                cnt, p = _read_uleb128(code_payload, p)
                total_locals += cnt
                p += 1
            if total_locals > max_locals:
                max_locals = total_locals
            if total_locals > max_locals_limit:
                raise ValueError(
                    f"Wasm function uses {total_locals} locals (> {max_locals_limit}), risking iOS WeChat Wasm3 stack overflow"
                )

            tidx = defined_func_types[fi] if fi < len(defined_func_types) else -1
            _, fn_res = types[tidx] if 0 <= tidx < len(types) else (0, 0)
            frames = [_ProteusFrame("func", 0, 0, fn_res, fn_res, False)]
            height = 0
            global_known: dict[int, bool] = {}

            while p < body_end:
                op = code_payload[p]
                p += 1
                if op == 0x00:  # unreachable
                    frames[-1].polymorphic = True
                elif op == 0x01:  # nop
                    pass
                elif op in (0x02, 0x03, 0x04):  # block, loop, if
                    bt, p_next = _read_sleb128(code_payload, p)
                    # Note: 0x40 == -64, valtypes 0x7B..0x7F == -5..-1, >=0 is type index
                    first_b = code_payload[p]
                    p = p_next
                    if first_b == 0x40:
                        bp, br = 0, 0
                    elif first_b in (0x7F, 0x7E, 0x7D, 0x7C, 0x7B, 0x70, 0x6F) and p_next == p and bt < 0:
                        bp, br = 0, 1
                    elif 0 <= bt < len(types):
                        bp, br = types[bt]
                    else:
                        raise ValueError(f"Proteus soundness violation: invalid blocktype {bt} in fn#{fi}")
                    if op == 0x04:
                        height = pop_push(frames, height, 1, 0, f"fn#{fi}:if_cond")
                    if not frames[-1].polymorphic and height < frames[-1].start_height + bp:
                        raise ValueError(f"Proteus soundness violation: block param underflow in fn#{fi}")
                    start_h = max(frames[-1].start_height, height - bp)
                    kind = "block" if op == 0x02 else ("loop" if op == 0x03 else "if")
                    if op == 0x03:
                        loop_count += 1
                    lbl_arity = bp if op == 0x03 else br
                    frames.append(_ProteusFrame(kind, start_h, bp, br, lbl_arity, False))
                    height = start_h + bp
                elif op == 0x05:  # else
                    if not frames or frames[-1].kind != "if":
                        raise ValueError(f"Proteus soundness violation: unexpected else in fn#{fi}")
                    top = frames[-1]
                    if not top.polymorphic and height != top.start_height + top.result_arity:
                        raise ValueError(
                            f"Proteus soundness violation: if/then stack height mismatch in fn#{fi} "
                            f"(height={height}, expected={top.start_height + top.result_arity})"
                        )
                    top.kind = "else"
                    top.polymorphic = False
                    height = top.start_height + top.param_arity
                elif op == 0x0B:  # end
                    if not frames:
                        raise ValueError(f"Proteus soundness violation: extra end opcode in fn#{fi}")
                    top = frames.pop()
                    if top.kind == "if" and top.param_arity != top.result_arity:
                        raise ValueError(f"Proteus soundness violation: single-arm if arity mismatch in fn#{fi}")
                    if not top.polymorphic and height != top.start_height + top.result_arity:
                        raise ValueError(
                            f"Proteus soundness violation: stack height mismatch at end in fn#{fi} "
                            f"(height={height}, expected={top.start_height + top.result_arity})"
                        )
                    height = top.start_height + top.result_arity
                    if not frames:
                        if p != body_end:
                            raise ValueError(f"Proteus soundness violation: trailing bytes after function end in fn#{fi}")
                        break
                elif op == 0x0C:  # br
                    lbl, p = _read_uleb128(code_payload, p)
                    unwind = check_branch(frames, height, lbl, f"fn#{fi}:br")
                    if unwind > max_branch_unwind:
                        max_branch_unwind = unwind
                    frames[-1].polymorphic = True
                elif op == 0x0D:  # br_if
                    lbl, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 1, 0, f"fn#{fi}:br_if")
                    unwind = check_branch(frames, height, lbl, f"fn#{fi}:br_if")
                    if unwind > max_branch_unwind:
                        max_branch_unwind = unwind
                elif op == 0x0E:  # br_table
                    cnt, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 1, 0, f"fn#{fi}:br_table")
                    for _ in range(cnt + 1):
                        lbl, p = _read_uleb128(code_payload, p)
                        unwind = check_branch(frames, height, lbl, f"fn#{fi}:br_table")
                        if unwind > max_branch_unwind:
                            max_branch_unwind = unwind
                    frames[-1].polymorphic = True
                elif op == 0x0F:  # return
                    unwind = check_branch(frames, height, len(frames) - 1, f"fn#{fi}:return")
                    if unwind > max_branch_unwind:
                        max_branch_unwind = unwind
                    frames[-1].polymorphic = True
                elif op == 0x10:  # call
                    fidx, p = _read_uleb128(code_payload, p)
                    ctidx = all_func_types[fidx] if 0 <= fidx < len(all_func_types) else -1
                    cp_cnt, cr_cnt = types[ctidx] if 0 <= ctidx < len(types) else (0, 0)
                    height = pop_push(frames, height, cp_cnt, cr_cnt, f"fn#{fi}:call#{fidx}")
                    if global_known:
                        post_call_global_invalidations += len(global_known)
                        global_known.clear()
                elif op == 0x11:  # call_indirect
                    ty_idx, p = _read_uleb128(code_payload, p)
                    _, p = _read_uleb128(code_payload, p)
                    indirect_call_count += 1
                    cp_cnt, cr_cnt = types[ty_idx] if 0 <= ty_idx < len(types) else (0, 0)
                    height = pop_push(frames, height, cp_cnt + 1, cr_cnt, f"fn#{fi}:call_indirect#{ty_idx}")
                    if global_known:
                        post_call_global_invalidations += len(global_known)
                        global_known.clear()
                elif op == 0x1A:  # drop
                    height = pop_push(frames, height, 1, 0, f"fn#{fi}:drop")
                elif op in (0x1B, 0x1C):  # select / select t*
                    if op == 0x1C:
                        vcnt, p = _read_uleb128(code_payload, p)
                        p += vcnt
                    height = pop_push(frames, height, 3, 1, f"fn#{fi}:select")
                elif op == 0x20:  # local.get
                    _, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 0, 1, f"fn#{fi}:local.get")
                elif op == 0x21:  # local.set
                    _, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 1, 0, f"fn#{fi}:local.set")
                elif op == 0x22:  # local.tee
                    _, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 1, 1, f"fn#{fi}:local.tee")
                elif op == 0x23:  # global.get
                    _, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 0, 1, f"fn#{fi}:global.get")
                elif op == 0x24:  # global.set
                    gidx, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 1, 0, f"fn#{fi}:global.set")
                    if 0 <= gidx < len(globals_mut) and globals_mut[gidx]:
                        global_known[gidx] = True
                elif op == 0x25:  # table.get
                    _, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 1, 1, f"fn#{fi}:table.get")
                elif op == 0x26:  # table.set
                    _, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 2, 0, f"fn#{fi}:table.set")
                elif 0x28 <= op <= 0x35:  # loads
                    _, p = _read_uleb128(code_payload, p)
                    _, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 1, 1, f"fn#{fi}:load")
                elif 0x36 <= op <= 0x3E:  # stores
                    _, p = _read_uleb128(code_payload, p)
                    _, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 2, 0, f"fn#{fi}:store")
                elif op == 0x3F:  # memory.size
                    p += 1
                    height = pop_push(frames, height, 0, 1, f"fn#{fi}:memory.size")
                elif op == 0x40:  # memory.grow
                    p += 1
                    height = pop_push(frames, height, 1, 1, f"fn#{fi}:memory.grow")
                elif op in (0x41, 0x42):  # i32.const, i64.const
                    _, p = _read_sleb128(code_payload, p)
                    height = pop_push(frames, height, 0, 1, f"fn#{fi}:const")
                elif op == 0x43:
                    p += 4
                    height = pop_push(frames, height, 0, 1, f"fn#{fi}:f32.const")
                elif op == 0x44:
                    p += 8
                    height = pop_push(frames, height, 0, 1, f"fn#{fi}:f64.const")
                elif op in (0x45, 0x50) or (0x67 <= op <= 0x69) or (0x79 <= op <= 0x7B) or (0x8B <= op <= 0x91) or (0x99 <= op <= 0x9F) or (0xA7 <= op <= 0xC4):
                    height = pop_push(frames, height, 1, 1, f"fn#{fi}:unop")
                elif (0x46 <= op <= 0x4F) or (0x51 <= op <= 0x66) or (0x6A <= op <= 0x78) or (0x7C <= op <= 0x8A) or (0x92 <= op <= 0x98) or (0xA0 <= op <= 0xA6):
                    height = pop_push(frames, height, 2, 1, f"fn#{fi}:binop")
                elif op == 0xD0:  # ref.null
                    p += 1
                    height = pop_push(frames, height, 0, 1, f"fn#{fi}:ref.null")
                elif op == 0xD1:  # ref.is_null
                    height = pop_push(frames, height, 1, 1, f"fn#{fi}:ref.is_null")
                elif op == 0xD2:  # ref.func
                    _, p = _read_uleb128(code_payload, p)
                    height = pop_push(frames, height, 0, 1, f"fn#{fi}:ref.func")
                elif op == 0xFC:  # misc prefix
                    sub, p = _read_uleb128(code_payload, p)
                    if sub <= 7:
                        height = pop_push(frames, height, 1, 1, f"fn#{fi}:fc#{sub}")
                    elif sub in (8, 12):
                        _, p = _read_uleb128(code_payload, p)
                        _, p = _read_uleb128(code_payload, p)
                        height = pop_push(frames, height, 3, 0, f"fn#{fi}:fc#{sub}")
                    elif sub in (9, 13):
                        _, p = _read_uleb128(code_payload, p)
                    elif sub in (10, 14):
                        _, p = _read_uleb128(code_payload, p)
                        _, p = _read_uleb128(code_payload, p)
                        height = pop_push(frames, height, 3, 0, f"fn#{fi}:fc#{sub}")
                    elif sub in (11, 17):
                        _, p = _read_uleb128(code_payload, p)
                        height = pop_push(frames, height, 3, 0, f"fn#{fi}:fc#{sub}")
                    elif sub == 15:
                        _, p = _read_uleb128(code_payload, p)
                        height = pop_push(frames, height, 2, 1, f"fn#{fi}:table.grow")
                    elif sub == 16:
                        _, p = _read_uleb128(code_payload, p)
                        height = pop_push(frames, height, 0, 1, f"fn#{fi}:table.size")
                    else:
                        raise ValueError(f"Unsupported 0xFC subop {sub} in fn#{fi}")
                elif op == 0xFD:  # SIMD128 prefix
                    simd_count += 1
                    sub, p = _read_uleb128(code_payload, p)
                    if (0 <= sub <= 10) or sub in (92, 93):
                        _, p = _read_uleb128(code_payload, p)
                        _, p = _read_uleb128(code_payload, p)
                        height = pop_push(frames, height, 1, 1, f"fn#{fi}:vload")
                    elif sub == 11:
                        _, p = _read_uleb128(code_payload, p)
                        _, p = _read_uleb128(code_payload, p)
                        height = pop_push(frames, height, 2, 0, f"fn#{fi}:vstore")
                    elif sub == 12:
                        p += 16
                        height = pop_push(frames, height, 0, 1, f"fn#{fi}:v128.const")
                    elif sub == 13:
                        p += 16
                        height = pop_push(frames, height, 2, 1, f"fn#{fi}:i8x16.shuffle")
                    elif 21 <= sub <= 34:
                        p += 1
                        if sub in (23, 26, 28, 30, 32, 34):
                            height = pop_push(frames, height, 2, 1, f"fn#{fi}:replace_lane")
                        else:
                            height = pop_push(frames, height, 1, 1, f"fn#{fi}:extract_lane")
                    elif 84 <= sub <= 91:
                        _, p = _read_uleb128(code_payload, p)
                        _, p = _read_uleb128(code_payload, p)
                        p += 1
                        if sub <= 87:
                            height = pop_push(frames, height, 2, 1, f"fn#{fi}:vload_lane")
                        else:
                            height = pop_push(frames, height, 2, 0, f"fn#{fi}:vstore_lane")
                    elif sub == 82:
                        height = pop_push(frames, height, 3, 1, f"fn#{fi}:v128.bitselect")
                    elif sub in _SIMD_UNARY_SUBOPS:
                        height = pop_push(frames, height, 1, 1, f"fn#{fi}:simd_unop")
                    else:
                        height = pop_push(frames, height, 2, 1, f"fn#{fi}:simd_binop")
                else:
                    raise ValueError(f"Unsupported Wasm opcode 0x{op:02x} in fn#{fi}")

                if height > overall_max_stack:
                    overall_max_stack = height
                if height > max_stack_depth:
                    raise ValueError(
                        f"Proteus Wasm3 stack overflow risk in fn#{fi}: stack_depth={height} > {max_stack_depth}"
                    )

            if frames:
                raise ValueError(f"Proteus soundness violation: unclosed control frames in fn#{fi}")
            cp = body_end

    return {
        "functions": len(defined_func_types),
        "imports": len(import_func_types),
        "max_locals": max_locals,
        "max_stack_depth": overall_max_stack,
        "max_branch_unwind": max_branch_unwind,
        "post_call_global_invalidations": post_call_global_invalidations,
        "mutable_globals": sum(1 for m in globals_mut if m),
        "loops": loop_count,
        "indirect_calls": indirect_call_count,
        "simd_instructions": simd_count,
        "status": "PASS",
    }


def _decode_wasm_exports(payload: bytes) -> list[tuple[str, int, int]]:
    cnt, p = _read_uleb128(payload, 0)
    out: list[tuple[str, int, int]] = []
    for _ in range(cnt):
        nlen, p = _read_uleb128(payload, p)
        name = payload[p:p + nlen].decode("utf-8", errors="replace")
        p += nlen
        kind = payload[p]
        p += 1
        idx, p = _read_uleb128(payload, p)
        out.append((name, kind, idx))
    return out


def audit_wasm_decompile_surface(
    wasm_bytes: bytes,
    *,
    sensitive_patterns: Sequence[str] = (),
) -> dict[str, object]:
    """Audit Wasm exposure under a Ghidra+LLM decompilation threat model (arXiv:2612.26703)."""
    debug_sections: list[str] = []
    preserved_exports: list[str] = []
    semantic_exports: list[str] = []
    data_payload: bytes | None = None

    for sec_id, payload, custom_name in _iter_wasm_sections(wasm_bytes):
        if sec_id == 0 and custom_name and custom_name != NX_WASM_SECTION_NAME:
            if custom_name in ("name", "producers", "sourceMappingURL") or custom_name.startswith(".debug"):
                debug_sections.append(custom_name)
        elif sec_id == 7:
            for name, _kind, _idx in _decode_wasm_exports(payload):
                if name in DEFAULT_PRESERVED_WASM_EXPORTS or len(name) <= 3 or re.fullmatch(r"_x(?:\d+_)?[0-9a-f]{4,}", name):
                    preserved_exports.append(name)
                else:
                    semantic_exports.append(name)
        elif sec_id == 11:
            data_payload = payload

    ascii_strings: list[str] = []
    data_bytes = 0
    if data_payload is not None:
        for _hs, bstart, blen, _be in _parse_wasm_data_segments(data_payload):
            data_bytes += blen
            seg = data_payload[bstart:bstart + blen]
            for m in re.finditer(rb"[ -~]{6,}", seg):
                ascii_strings.append(m.group().decode("ascii", errors="replace"))

    panic_anchors: list[str] = []
    sensitive_anchors: list[str] = []
    sens_keys = tuple(k.lower() for k in WASM_SENSITIVE_KEYWORDS) + tuple(p.lower() for p in sensitive_patterns if p)
    for s in ascii_strings:
        low = s.lower()
        if any(pk in low for pk in WASM_PANIC_ANCHOR_KEYWORDS):
            panic_anchors.append(s)
        if any(sk in low for sk in sens_keys):
            sensitive_anchors.append(s)

    plaintext_bytes = sum(len(s) for s in ascii_strings)
    score = (
        (25 if debug_sections else 0)
        + min(25, len(semantic_exports) * 5)
        + min(25, len(panic_anchors) * 2)
        + min(25, len(sensitive_anchors) * 2)
    )
    recs: list[str] = []
    if debug_sections:
        recs.append("Strip custom debug/name sections via fortify_wasm_bytes(strip_debug_sections=True)")
    if semantic_exports:
        recs.append("Minify custom semantic export names cleanly with minify_wasm_exports + rewrite_js_wasm_exports")
    if panic_anchors or sensitive_anchors:
        recs.append("Trim/scrub cold diagnostic strings (--strip / --scrub-wasm-diagnostics) to deny Ghidra+LLM semantic anchors")

    return {
        "binary_bytes": len(wasm_bytes),
        "debug_sections": debug_sections,
        "preserved_exports": preserved_exports,
        "semantic_exports": semantic_exports,
        "data_section_bytes": data_bytes,
        "plaintext_string_count": len(ascii_strings),
        "plaintext_bytes": plaintext_bytes,
        "plaintext_bytes_ratio": round(plaintext_bytes / data_bytes, 4) if data_bytes else 0.0,
        "panic_anchor_count": len(panic_anchors),
        "panic_anchor_samples": panic_anchors[:10],
        "sensitive_anchor_count": len(sensitive_anchors),
        "sensitive_anchor_samples": sensitive_anchors[:10],
        "exposure_score": min(100, score),
        "recommendations": recs,
    }


def minify_wasm_exports(
    wasm_bytes: bytes,
    *,
    secret: str,
    preserve_exports: Sequence[str] = tuple(sorted(DEFAULT_PRESERVED_WASM_EXPORTS)),
) -> tuple[bytes, dict[str, str]]:
    """Deterministically rename non-preserved Wasm exports to opaque short identifiers."""
    preserve = set(preserve_exports)
    used: set[str] = set(preserve)
    export_map: dict[str, str] = {}
    out = bytearray(WASM_MAGIC)

    for sec_id, payload, _cname in _iter_wasm_sections(wasm_bytes):
        if sec_id == 7:
            entries = _decode_wasm_exports(payload)
            new_sec = bytearray(_encode_uleb128(len(entries)))
            for idx_num, (name, kind, idx) in enumerate(entries):
                if name in preserve:
                    new_name = name
                elif name in export_map:
                    new_name = export_map[name]
                else:
                    digest = hmac.new(secret.encode("utf-8"), name.encode("utf-8"), hashlib.sha256).hexdigest()
                    cand = f"_x{digest[:4]}"
                    salt = 0
                    while cand in used:
                        salt += 1
                        cand = f"_x{idx_num}_{digest[:3]}{salt}"
                    used.add(cand)
                    export_map[name] = cand
                    new_name = cand
                nb = new_name.encode("utf-8")
                new_sec.extend(_encode_uleb128(len(nb)))
                new_sec.extend(nb)
                new_sec.append(kind)
                new_sec.extend(_encode_uleb128(idx))
            payload = bytes(new_sec)
        out.append(sec_id)
        out.extend(_encode_uleb128(len(payload)))
        out.extend(payload)
    return bytes(out), export_map


def rewrite_js_wasm_exports(js_source: str, export_map: dict[str, str]) -> str:
    """Safely rewrite `exports.<name>` and `exports["<name>"]` references in JS glue via tokenize_js."""
    if not export_map:
        return js_source
    names_pattern = "|".join(re.escape(k) for k in sorted(export_map.keys(), key=len, reverse=True))
    dot_re = re.compile(rf"(exports\s*\.\s*)({names_pattern})(?![A-Za-z0-9_$])")
    bracket_re = re.compile(r"exports\s*\[\s*$")

    tokens = tokenize_js(js_source)
    out: list[str] = []
    for idx, tok in enumerate(tokens):
        if tok.kind == "code":
            out.append(dot_re.sub(lambda m: m.group(1) + export_map[m.group(2)], tok.text))
        elif tok.kind == "string" and idx > 0 and tokens[idx - 1].kind == "code":
            prev_text = out[-1] if out else tokens[idx - 1].text
            if bracket_re.search(prev_text):
                raw_inner = _unescape_simple_js_string(tok.text)
                if raw_inner is not None and raw_inner in export_map:
                    quote = tok.text[0]
                    out.append(f"{quote}{export_map[raw_inner]}{quote}")
                    continue
            out.append(tok.text)
        else:
            out.append(tok.text)
    return "".join(out)


def scrub_wasm_diagnostic_strings(
    wasm_bytes: bytes,
    *,
    extra_prefixes: Sequence[bytes | str] = (),
) -> tuple[bytes, dict[str, object]]:
    """Redact cold diagnostic ASCII strings in data segments in-place (preserving exact lengths & offsets)."""
    prefixes: list[bytes] = list(WASM_DIAG_SCRUB_PREFIXES)
    for ep in extra_prefixes:
        b = ep.encode("utf-8") if isinstance(ep, str) else bytes(ep)
        if b:
            prefixes.append(b)
    prefixes_sorted = tuple(sorted(set(prefixes), key=len, reverse=True))

    scrubbed_count = 0
    scrubbed_bytes = 0
    out = bytearray(WASM_MAGIC)
    for sec_id, payload, _cname in _iter_wasm_sections(wasm_bytes):
        if sec_id == 11:
            buf = bytearray(payload)
            for _hs, bstart, blen, bend in _parse_wasm_data_segments(payload):
                seg = bytes(buf[bstart:bend])
                for m in re.finditer(rb"[ -~]{6,}", seg):
                    run = m.group()
                    matched_idx = -1
                    for px in prefixes_sorted:
                        idx_hit = run.find(px)
                        if idx_hit >= 0 and (matched_idx < 0 or idx_hit < matched_idx):
                            matched_idx = idx_hit
                    if matched_idx >= 0:
                        abs_s = bstart + m.start() + matched_idx
                        abs_e = bstart + m.end()
                        rlen = abs_e - abs_s
                        buf[abs_s:abs_e] = b"E" + (b"\x00" * (rlen - 1))
                        scrubbed_count += 1
                        scrubbed_bytes += rlen
            payload = bytes(buf)
        out.append(sec_id)
        out.extend(_encode_uleb128(len(payload)))
        out.extend(payload)
    return bytes(out), {"scrubbed_count": scrubbed_count, "scrubbed_bytes": scrubbed_bytes}


def _iter_wasm_sections(data: bytes) -> Iterable[tuple[int, bytes, str | None]]:
    if data[:8] != WASM_MAGIC:
        raise ValueError("Invalid WebAssembly binary header")
    pos = 8
    n = len(data)
    while pos < n:
        sec_id = data[pos]
        pos += 1
        sec_len, pos = _read_uleb128(data, pos)
        sec_end = pos + sec_len
        if sec_end > n:
            raise ValueError("Truncated WebAssembly section")
        payload = data[pos:sec_end]
        custom_name: str | None = None
        if sec_id == 0 and payload:
            name_len, np = _read_uleb128(payload, 0)
            custom_name = payload[np:np + name_len].decode("utf-8", errors="replace")
        yield sec_id, payload, custom_name
        pos = sec_end


def verify_wasm3_locals(wasm_bytes: bytes, limit: int = DEFAULT_WASM3_MAX_LOCALS) -> int:
    """Audit maximum local variable count across all Wasm functions for iOS Wasm3 stack safety."""
    max_locals = 0
    for sec_id, payload, _ in _iter_wasm_sections(wasm_bytes):
        if sec_id == 10:
            fn_count, p = _read_uleb128(payload, 0)
            for _ in range(fn_count):
                body_len, p = _read_uleb128(payload, p)
                body_end = p + body_len
                decl_cnt, p = _read_uleb128(payload, p)
                total_locals = 0
                for _ in range(decl_cnt):
                    cnt, p = _read_uleb128(payload, p)
                    total_locals += cnt
                    p += 1
                if total_locals > max_locals:
                    max_locals = total_locals
                p = body_end
    if max_locals > limit:
        raise ValueError(
            f"Wasm function uses {max_locals} locals (> {limit}), risking iOS WeChat Wasm3 stack overflow"
        )
    return max_locals


def fortify_wasm_bytes(
    wasm_bytes: bytes,
    *,
    owner: str,
    project: str,
    secret: str,
    platform: str = "all",
    appid: str = "",
    strip_debug_sections: bool = True,
    max_locals_limit: int = DEFAULT_WASM3_MAX_LOCALS,
    verify_soundness: bool = True,
    max_stack_depth: int = DEFAULT_WASM3_MAX_STACK_DEPTH,
    minify_exports: bool = False,
    preserve_exports: Sequence[str] = tuple(sorted(DEFAULT_PRESERVED_WASM_EXPORTS)),
    scrub_diagnostics: bool = False,
    extra_scrub_prefixes: Sequence[bytes | str] = (),
) -> tuple[bytes, dict[str, object]]:
    """Verify Proteus/Wasm3 soundness, optionally scrub diagnostics & minify exports, strip debug sections, and embed `nx.wm`."""
    work_bytes = wasm_bytes
    scrub_meta: dict[str, object] = {"scrubbed_count": 0, "scrubbed_bytes": 0}
    if scrub_diagnostics:
        work_bytes, scrub_meta = scrub_wasm_diagnostic_strings(work_bytes, extra_prefixes=extra_scrub_prefixes)
    export_map: dict[str, str] = {}
    if minify_exports:
        work_bytes, export_map = minify_wasm_exports(
            work_bytes,
            secret=secret,
            preserve_exports=preserve_exports,
        )

    proteus_meta: dict[str, object] | None = None
    if verify_soundness:
        proteus_meta = verify_wasm_proteus_soundness(
            work_bytes,
            max_locals_limit=max_locals_limit,
            max_stack_depth=max_stack_depth,
        )
        max_locals = int(proteus_meta["max_locals"])
    else:
        max_locals = verify_wasm3_locals(work_bytes, limit=max_locals_limit)

    kept_sections: list[tuple[int, bytes]] = []
    stripped_names: list[str] = []
    core_hasher = hashlib.sha256()

    for sec_id, payload, custom_name in _iter_wasm_sections(work_bytes):
        if sec_id == 0:
            if custom_name == NX_WASM_SECTION_NAME:
                continue
            if strip_debug_sections and (
                custom_name in ("name", "producers", "sourceMappingURL")
                or (custom_name and custom_name.startswith(".debug"))
            ):
                stripped_names.append(custom_name or "")
                continue
        else:
            core_hasher.update(bytes([sec_id]))
            core_hasher.update(_encode_uleb128(len(payload)))
            core_hasher.update(payload)
        kept_sections.append((sec_id, payload))

    core_digest = core_hasher.digest()
    claim: dict[str, object] = {
        "v": 1,
        "org": owner,
        "project": project,
        "platform": platform,
        "appid": appid,
        "code_sha256": core_digest.hex()[:32],
        "ts": int(time.time()),
    }
    sealed = _seal_claim(NX_WASM_WM_MAGIC, claim, secret, bind_digest=core_digest)
    name_bytes = NX_WASM_SECTION_NAME.encode("utf-8")
    wm_payload = _encode_uleb128(len(name_bytes)) + name_bytes + sealed

    out = bytearray(WASM_MAGIC)
    for sec_id, payload in kept_sections:
        out.append(sec_id)
        out.extend(_encode_uleb128(len(payload)))
        out.extend(payload)
    out.append(0)
    out.extend(_encode_uleb128(len(wm_payload)))
    out.extend(wm_payload)

    fortified_bytes = bytes(out)
    decompile_audit = audit_wasm_decompile_surface(fortified_bytes)
    meta: dict[str, object] = {
        "max_locals": max_locals,
        "stripped_sections": stripped_names,
        "orig_bytes": len(wasm_bytes),
        "fortified_bytes": len(fortified_bytes),
        "code_sha256_prefix": claim["code_sha256"],
        "proteus": proteus_meta,
        "export_map": export_map,
        "scrubbed_diagnostics": scrub_meta,
        "decompile_audit": decompile_audit,
    }
    return fortified_bytes, meta


def verify_wasm_watermark(wasm_bytes: bytes, secret: str) -> dict[str, object]:
    """Extract and cryptographically verify the `nx.wm` authorship watermark bound to Wasm code sections."""
    core_hasher = hashlib.sha256()
    wm_blob: bytes | None = None
    for sec_id, payload, custom_name in _iter_wasm_sections(wasm_bytes):
        if sec_id == 0:
            if custom_name == NX_WASM_SECTION_NAME:
                name_len, np = _read_uleb128(payload, 0)
                wm_blob = payload[np + name_len:]
        else:
            core_hasher.update(bytes([sec_id]))
            core_hasher.update(_encode_uleb128(len(payload)))
            core_hasher.update(payload)
    if wm_blob is None:
        raise ValueError("No Nexus Wasm watermark (nx.wm) found in binary")
    return _open_claim(NX_WASM_WM_MAGIC, wm_blob, secret, bind_digest=core_hasher.digest())


# ---------------------------------------------------------------------------
# Layer 2: JS Lexer, ES2017 Lowering, Platform Isolation & `codeFortify` Audit
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class JsToken:
    kind: str  # "code", "string", "template", "line_comment", "block_comment", "regex"
    text: str
    line: int
    col: int


_REGEX_PREV_KEYWORDS = frozenset({
    "return", "throw", "case", "in", "of", "typeof", "instanceof", "void", "delete", "new", "yield", "await",
})
_REGEX_PREV_PUNCT = frozenset("({[=:;,!?&|+-*~^%<>")


def tokenize_js(source: str) -> list[JsToken]:
    """Lexical tokenizer separating JS code from strings, template literals, comments, and regex literals."""
    tokens: list[JsToken] = []
    n = len(source)
    i = 0
    line = 1
    col = 1
    code_start = 0
    code_line = 1
    code_col = 1
    last_sig_char = ""
    last_word = ""

    def flush_code(end_idx: int) -> None:
        if end_idx > code_start:
            tokens.append(JsToken("code", source[code_start:end_idx], code_line, code_col))

    def advance(ch: str) -> None:
        nonlocal line, col
        if ch == "\n":
            line += 1
            col = 1
        else:
            col += 1

    def can_start_regex() -> bool:
        if not last_sig_char:
            return True
        if last_sig_char in _REGEX_PREV_PUNCT:
            return True
        if last_word in _REGEX_PREV_KEYWORDS:
            return True
        return False

    while i < n:
        c = source[i]
        c2 = source[i + 1] if i + 1 < n else ""

        if c == "/" and c2 == "/":
            flush_code(i)
            t_line, t_col, start = line, col, i
            while i < n and source[i] != "\n":
                advance(source[i])
                i += 1
            tokens.append(JsToken("line_comment", source[start:i], t_line, t_col))
            code_start, code_line, code_col = i, line, col
            continue

        if c == "/" and c2 == "*":
            flush_code(i)
            t_line, t_col, start = line, col, i
            advance(source[i]); advance(source[i + 1]); i += 2
            while i < n and not (source[i] == "*" and i + 1 < n and source[i + 1] == "/"):
                advance(source[i]); i += 1
            if i < n:
                advance(source[i]); advance(source[i + 1]); i += 2
            tokens.append(JsToken("block_comment", source[start:i], t_line, t_col))
            code_start, code_line, code_col = i, line, col
            continue

        if c in ('"', "'"):
            flush_code(i)
            q = c
            t_line, t_col, start = line, col, i
            advance(c); i += 1
            while i < n:
                ch = source[i]
                if ch == "\\":
                    advance(ch); i += 1
                    if i < n:
                        advance(source[i]); i += 1
                    continue
                advance(ch); i += 1
                if ch == q:
                    break
            tokens.append(JsToken("string", source[start:i], t_line, t_col))
            last_sig_char = q
            last_word = ""
            code_start, code_line, code_col = i, line, col
            continue

        if c == "`":
            flush_code(i)
            t_line, t_col, start = line, col, i
            advance(c); i += 1
            brace_depth = 0
            while i < n:
                ch = source[i]
                if ch == "\\":
                    advance(ch); i += 1
                    if i < n:
                        advance(source[i]); i += 1
                    continue
                if ch == "$" and i + 1 < n and source[i + 1] == "{" and brace_depth == 0:
                    brace_depth = 1
                    advance(ch); advance("{"); i += 2
                    continue
                if brace_depth > 0:
                    if ch in ('"', "'"):
                        sq = ch
                        advance(ch); i += 1
                        while i < n:
                            sch = source[i]
                            if sch == "\\":
                                advance(sch); i += 1
                                if i < n:
                                    advance(source[i]); i += 1
                                continue
                            advance(sch); i += 1
                            if sch == sq:
                                break
                        continue
                    if ch == "{":
                        brace_depth += 1
                    elif ch == "}":
                        brace_depth -= 1
                    advance(ch); i += 1
                    continue
                advance(ch); i += 1
                if ch == "`":
                    break
            tokens.append(JsToken("template", source[start:i], t_line, t_col))
            last_sig_char = "`"
            last_word = ""
            code_start, code_line, code_col = i, line, col
            continue

        if c == "/" and c2 not in ("/", "*") and can_start_regex():
            flush_code(i)
            t_line, t_col, start = line, col, i
            advance(c); i += 1
            in_class = False
            while i < n:
                ch = source[i]
                if ch == "\\":
                    advance(ch); i += 1
                    if i < n:
                        advance(source[i]); i += 1
                    continue
                if ch == "[":
                    in_class = True
                elif ch == "]":
                    in_class = False
                elif ch == "/" and not in_class:
                    advance(ch); i += 1
                    while i < n and source[i].isalpha():
                        advance(source[i]); i += 1
                    break
                elif ch == "\n":
                    break
                advance(ch); i += 1
            tokens.append(JsToken("regex", source[start:i], t_line, t_col))
            last_sig_char = "/"
            last_word = ""
            code_start, code_line, code_col = i, line, col
            continue

        if c.isalpha() or c in ("_", "$"):
            w_start = i
            while i < n and (source[i].isalnum() or source[i] in ("_", "$")):
                advance(source[i]); i += 1
            last_word = source[w_start:i]
            last_sig_char = last_word[-1]
            continue

        if not c.isspace():
            last_sig_char = c
            last_word = ""
        advance(c)
        i += 1

    flush_code(n)
    return tokens


def strip_non_code_preserving_layout(source: str) -> str:
    """Blank strings, template literals, regexes, and comments while preserving exact line & column offsets."""
    parts: list[str] = []
    for tok in tokenize_js(source):
        if tok.kind == "code":
            parts.append(tok.text)
        else:
            parts.append("".join("\n" if ch == "\n" else " " for ch in tok.text))
    return "".join(parts)


def _rewrite_async_wasm_fn(js_text: str, fn_header_old: str, fn_header_new: str, next_anchor: str, *, wasi_expr: str = "wasi") -> str:
    start = js_text.find(fn_header_old)
    if start < 0:
        return js_text
    end = js_text.find(next_anchor, start)
    if end < 0:
        return js_text
    block = js_text[start:end]
    await_line = f"    const {{ instance }} = await instantiate(source, {{ wasi_snapshot_preview1: {wasi_expr} }});\n"
    if await_line not in block:
        return js_text
    block = block.replace(fn_header_old, fn_header_new, 1)
    head, tail = block.split(await_line, 1)
    rbrace = tail.rfind("}\n")
    if rbrace < 0:
        return js_text
    body = tail[:rbrace]
    rest = tail[rbrace:]
    rewritten = (
        head
        + f"    return Promise.resolve(instantiate(source, {{ wasi_snapshot_preview1: {wasi_expr} }})).then(function (_instRes) {{\n"
        + "    const instance = _instRes.instance || _instRes;\n"
        + body
        + "    });\n"
        + rest
    )
    return js_text[:start] + rewritten + js_text[end:]


def sanitize_nexus_runtime_js(js_text: str, target_platform: str = "web", *, strip_async_wasm: bool = False) -> str:
    """Lower ES2020 operators in Nexus WebGL runtime files to ES2017 and isolate platform branches."""
    replacements = [
        (
            "const MAX_FRAME_BYTES = _canvasModule.MAX_FRAME_BYTES ?? (12 + 20 * 65532);",
            "const MAX_FRAME_BYTES = (_canvasModule.MAX_FRAME_BYTES !== undefined && _canvasModule.MAX_FRAME_BYTES !== null) ? _canvasModule.MAX_FRAME_BYTES : (12 + 20 * 65532);",
        ),
        (
            "const MAX_MODEL_BYTES = _canvasModule.MAX_MODEL_BYTES ?? (20 + 24 * 65532 + 256 * 256 * 4);",
            "const MAX_MODEL_BYTES = (_canvasModule.MAX_MODEL_BYTES !== undefined && _canvasModule.MAX_MODEL_BYTES !== null) ? _canvasModule.MAX_MODEL_BYTES : (20 + 24 * 65532 + 256 * 256 * 4);",
        ),
        (
            "const CAMERA_BYTES = _canvasModule.CAMERA_BYTES ?? 68;",
            "const CAMERA_BYTES = (_canvasModule.CAMERA_BYTES !== undefined && _canvasModule.CAMERA_BYTES !== null) ? _canvasModule.CAMERA_BYTES : 68;",
        ),
        (
            "requestedRatio = extraRatio ?? 1;",
            "requestedRatio = (extraRatio !== undefined && extraRatio !== null) ? extraRatio : 1;",
        ),
        (
            '        if (platform === "douyin" && api && typeof api.checkScene === "function") {',
            '        if (api && typeof api.checkScene === "function") {',
        ),
        (
            '        // WeChat / Web: daily patrol supply is directly claimable on revisit\n        done(platform !== "douyin");',
            '        done(!api || typeof api.checkScene !== "function");',
        ),
        (
            '        if (platform === "douyin" && api && typeof api.navigateToScene === "function") {',
            '        if (api && typeof api.navigateToScene === "function") {',
        ),
        (
            "const pointerId = options.pointerId ?? 0;",
            "const pointerId = (options.pointerId !== undefined && options.pointerId !== null) ? options.pointerId : 0;",
        ),
        (
            "const id = event.pointerId ?? 0;",
            "const id = (event.pointerId !== undefined && event.pointerId !== null) ? event.pointerId : 0;",
        ),
    ]
    out = js_text
    for old, new in replacements:
        out = out.replace(old, new)

    # Also lower any remaining simple pure `a.b ?? expr` inside code tokens (leaving strings/comments untouched)
    if "??" in out:
        simple_nc_rx = re.compile(r"\b([A-Za-z_$][A-Za-z0-9_$.]*)\s*\?\?\s*([^;\n,)]+)")
        lowered_parts: list[str] = []
        for tok in tokenize_js(out):
            if tok.kind == "code" and "??" in tok.text:
                lowered_parts.append(
                    simple_nc_rx.sub(
                        lambda m: f"(({m.group(1)} !== undefined && {m.group(1)} !== null) ? {m.group(1)} : ({m.group(2).strip()}))",
                        tok.text,
                    )
                )
            else:
                lowered_parts.append(tok.text)
        out = "".join(lowered_parts)

    if target_platform == "wechat":
        out = out.replace('    if (typeof tt !== "undefined" && tt && typeof tt.createCanvas === "function") return "douyin";\n', "")
        out = out.replace('    if (platform === "douyin" && typeof tt !== "undefined") return tt;\n', "")
        out = re.sub(
            r'\n        if \(platform === "douyin" && api && typeof api\.shareAppMessage === "function"\) \{\n'
            r'.*?\n            return;\n        \}\n',
            "\n",
            out,
            flags=re.DOTALL,
        )
    elif target_platform == "douyin":
        out = out.replace('    if (typeof wx !== "undefined" && wx && typeof wx.createCanvas === "function") return "wechat";\n', "")
        out = out.replace('    if (platform === "wechat" && typeof wx !== "undefined") return wx;\n', "")
        out = re.sub(
            r'\n        if \(platform === "wechat" && api && typeof api\.shareAppMessage === "function"\) \{\n'
            r'.*?\n            return;\n        \}\n',
            "\n",
            out,
            flags=re.DOTALL,
        )
    if strip_async_wasm:
        out = _rewrite_async_wasm_fn(
            out,
            "async function loadGame(instantiate, source, modelBytes = null) {",
            "function loadGame(instantiate, source, modelBytes) {\n    if (modelBytes === undefined) modelBytes = null;",
            "async function loadSession(",
        )
        out = _rewrite_async_wasm_fn(
            out,
            "async function loadSession(instantiate, source, options = {}) {",
            "function loadSession(instantiate, source, options) {\n    options = options || {};",
            "const exported = {",
            wasi_expr="harness.wasi",
        )
    return out


def ensure_iife_wrapped(js_text: str) -> str:
    """Wrap top-level JS in `(function () { "use strict"; ... })();` if not already wrapped."""
    code_only = "".join(t.text for t in tokenize_js(js_text) if t.kind == "code").strip()
    if code_only.startswith("(function"):
        return js_text
    return '(function () {\n"use strict";\n' + js_text.rstrip() + "\n})();\n"


_IDENT_ONLY_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")


def _extract_binding_names(pattern: str) -> list[str]:
    """Extract bound variable names from a simple identifier, `{ a, b: c = 1 }`, or `[a, b = 2]` pattern."""
    s = pattern.strip()
    if not s:
        return []
    if s.startswith("{") and s.endswith("}"):
        names: list[str] = []
        for part in s[1:-1].split(","):
            kv = part.split(":")
            nm = kv[-1].split("=")[0].strip().lstrip(".")
            if _IDENT_ONLY_RE.fullmatch(nm):
                names.append(nm)
        return names
    if s.startswith("[") and s.endswith("]"):
        names = []
        for part in s[1:-1].split(","):
            nm = part.split("=")[0].strip().lstrip(".")
            if _IDENT_ONLY_RE.fullmatch(nm):
                names.append(nm)
        return names
    nm = s.lstrip(".")
    return [nm] if _IDENT_ONLY_RE.fullmatch(nm) else []


def _extract_param_names_before_brace(clean: str, brace_off: int) -> set[str]:
    """Extract parameter names belonging to a `function(...) {`, `(...) => {`, `ident => {`, `catch(e) {`, or method."""
    window_start = max(0, brace_off - 240)
    prefix = clean[window_start:brace_off].rstrip()
    if not prefix:
        return set()

    # Case 1: `ident =>`
    m_single_arrow = re.search(r"([A-Za-z_$][A-Za-z0-9_$]*)\s*=>$", prefix)
    if m_single_arrow:
        return {m_single_arrow.group(1)}

    is_arrow = False
    if prefix.endswith("=>"):
        is_arrow = True
        prefix = prefix[:-2].rstrip()

    if not prefix.endswith(")"):
        return set()

    # Walk backward to matching `(`
    depth = 0
    open_idx = -1
    for i in range(len(prefix) - 1, -1, -1):
        ch = prefix[i]
        if ch == ")":
            depth += 1
        elif ch == "(":
            depth -= 1
            if depth == 0:
                open_idx = i
                break
    if open_idx < 0:
        return set()

    before_paren = prefix[:open_idx].rstrip()
    if not is_arrow:
        # Exclude control-flow headers whose `(...)` are conditions, not parameter lists
        m_kw = re.search(r"([A-Za-z_$][A-Za-z0-9_$]*)$", before_paren)
        kw = m_kw.group(1) if m_kw else ""
        if kw in ("if", "for", "while", "switch", "with") or not kw:
            return set()

    param_src = prefix[open_idx + 1:len(prefix) - 1]
    params: set[str] = set()
    # Split top-level parameter items by `,`
    p_depth = 0
    seg_start = 0
    for idx, ch in enumerate(param_src):
        if ch in "([{":
            p_depth += 1
        elif ch in ")]}":
            p_depth -= 1
        elif ch == "," and p_depth == 0:
            lhs = param_src[seg_start:idx].split("=", 1)[0]
            params.update(_extract_binding_names(lhs))
            seg_start = idx + 1
    lhs = param_src[seg_start:].split("=", 1)[0]
    params.update(_extract_binding_names(lhs))
    return params


def _parse_decl_bindings(clean: str, kw_end: int) -> tuple[list[tuple[str, int, int]], int]:
    """Parse one `const`/`let` declaration clause starting after `const ` into `(name, decl_off, after_eq_off)`."""
    n = len(clean)
    depth = 0
    i = kw_end
    stmt_end = n
    while i < n:
        ch = clean[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            if depth == 0:
                stmt_end = i
                break
            depth -= 1
        elif depth == 0 and ch == ";":
            stmt_end = i
            break
        elif depth == 0 and ch == "\n":
            prev_non_ws = clean[kw_end:i].rstrip()
            if prev_non_ws and not prev_non_ws.endswith((",", "=", "(", "[", "{")):
                stmt_end = i
                break
        i += 1

    # Split `[kw_end : stmt_end]` by top-level commas for `const a = 1, b = 2;`
    segments: list[tuple[int, int]] = []
    depth = 0
    seg_s = kw_end
    for pos in range(kw_end, stmt_end):
        ch = clean[pos]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            segments.append((seg_s, pos))
            seg_s = pos + 1
    segments.append((seg_s, stmt_end))

    bindings: list[tuple[str, int, int]] = []
    for s_off, e_off in segments:
        p = s_off
        while p < e_off and clean[p].isspace():
            p += 1
        if p >= e_off:
            continue
        if clean[p] in "{[":
            open_ch = clean[p]
            close_ch = "}" if open_ch == "{" else "]"
            d = 0
            q = p
            while q < e_off:
                if clean[q] == open_ch:
                    d += 1
                elif clean[q] == close_ch:
                    d -= 1
                    if d == 0:
                        q += 1
                        break
                q += 1
            names = _extract_binding_names(clean[p:q])
            after_lhs = q
        else:
            m_id = _IDENT_ONLY_RE.match(clean, p, e_off)
            if not m_id:
                continue
            names = [m_id.group(0)]
            after_lhs = m_id.end()

        m_eq = re.match(r"\s*=(?!=)", clean[after_lhs:e_off])
        after_eq = after_lhs + m_eq.end() if m_eq else after_lhs
        for nm in names:
            bindings.append((nm, p, after_eq))

    return bindings, stmt_end


def audit_js_source(
    source: str,
    label: str = "<js>",
    *,
    target_platform: str = "web",
    require_iife: bool = True,
) -> list[str]:
    """Static compliance gate covering Babylon-6 ES2017, platform symbol isolation, and WeChat `codeFortify` rules."""
    errors: list[str] = []
    if PRIVATE_KEY_HEADER_RE.search(source):
        errors.append(f"{label}: contains embedded PEM PRIVATE KEY")

    if target_platform == "wechat":
        rx_leak = re.compile(r"douyin|TTWebAssembly|(?<![A-Za-z0-9_$])tt\.|抖音", re.IGNORECASE)
    elif target_platform == "douyin":
        rx_leak = re.compile(r"wechat|WXWebAssembly|(?<![A-Za-z0-9_$])wx\.|微信", re.IGNORECASE)
    else:
        rx_leak = None

    if rx_leak is not None:
        for lineno, line in enumerate(source.splitlines(), 1):
            m = rx_leak.search(line)
            if m:
                errors.append(f"{label}:{lineno}: cross-platform symbol [{m.group(0)}] leaked into {target_platform}")

    clean = strip_non_code_preserving_layout(source)
    clean_lines = clean.split("\n")

    if require_iife and not clean.strip().startswith("(function"):
        errors.append(f"{label}: top-level code is not wrapped in (function(){{...}})() for global symbol obfuscation")

    es2017_and_fortify_checks = (
        ("nullish coalescing (??)", re.compile(r"\?\?")),
        ("optional chaining (?.)", re.compile(r"\?\.(?!\d)")),
        ("logical assignment (||=/&&=/??=)", re.compile(r"(\|\|=|&&=|\?\?=)")),
        ("optional catch binding", re.compile(r"\bcatch\s*\{")),
        ("eval()", re.compile(r"\beval\s*\(")),
        ("with()", re.compile(r"\bwith\s*\(")),
        ("function/class reflection", re.compile(r"\.toString\s*\(|getOwnPropertyDescriptor\s*\(")),
    )
    for lineno, cl in enumerate(clean_lines, 1):
        for rule_name, rx in es2017_and_fortify_checks:
            if rx.search(cl):
                errors.append(f"{label}:{lineno}: forbidden syntax [{rule_name}]")

    # Character-offset lexical block-scoped TDZ (`tdz_access`) & `const` reassignment (`assign_to_const`) audit
    nl_offsets = [idx for idx, ch in enumerate(clean) if ch == "\n"]

    def line_at(off: int) -> int:
        return bisect.bisect_right(nl_offsets, off) + 1

    # Pre-scan `for (const/let ...)` headers so loop bindings attach to the loop body scope
    for_spans: list[tuple[int, int]] = []
    for_brace_decls: dict[int, list[tuple[str, str, int, int]]] = {}
    for fm in re.finditer(r"\bfor\s*\(", clean):
        p_open = fm.end() - 1
        depth = 0
        p_close = -1
        for k in range(p_open, len(clean)):
            if clean[k] == "(":
                depth += 1
            elif clean[k] == ")":
                depth -= 1
                if depth == 0:
                    p_close = k
                    break
        if p_close < 0:
            continue
        hdr = clean[p_open + 1:p_close]
        m_kw = re.match(r"\s*(const|let)\b\s*", hdr)
        if not m_kw:
            continue
        for_spans.append((p_open + 1, p_close))
        kind = m_kw.group(1)
        clause = hdr[m_kw.end():].split(";", 1)[0]
        lhs = clause.split("=", 1)[0]
        # Look for `{` starting the loop body
        rest_m = re.match(r"\s*\{", clean[p_close + 1:])
        if rest_m:
            b_off = p_close + 1 + rest_m.end() - 1
            bucket = for_brace_decls.setdefault(b_off, [])
            for nm in _extract_binding_names(lhs):
                bucket.append((kind, nm, p_open + 1, p_close + 1))

    def _in_for_span(off: int) -> bool:
        for s_off, e_off in for_spans:
            if s_off <= off < e_off:
                return True
        return False

    events: list[tuple[int, int, object]] = []
    for idx, ch in enumerate(clean):
        if ch == "{":
            events.append((idx, 0, None))
        elif ch == "}":
            events.append((idx, 2, None))

    kw_rx = re.compile(r"(?<![.\w$])(const|let)\s+")
    skip_until = 0
    for km in kw_rx.finditer(clean):
        if km.start() < skip_until or _in_for_span(km.start()):
            continue
        kind = km.group(1)
        bindings, stmt_end = _parse_decl_bindings(clean, km.end())
        skip_until = max(skip_until, stmt_end)
        for nm, decl_off, after_eq in bindings:
            events.append((decl_off, 1, (kind, nm, decl_off, after_eq)))

    events.sort(key=lambda item: (item[0], item[1]))

    root_scope: dict[str, object] = {
        "open": 0,
        "close": len(clean),
        "params": set(),
        "decls": [],
        "children": [],
    }
    scope_stack = [root_scope]
    all_scopes = [root_scope]

    for off, ev_kind, payload in events:
        if ev_kind == 0:
            child: dict[str, object] = {
                "open": off,
                "close": len(clean),
                "params": _extract_param_names_before_brace(clean, off),
                "decls": list(for_brace_decls.get(off, ())),
                "children": [],
            }
            scope_stack[-1]["children"].append(child)  # type: ignore[ union-attr ]
            scope_stack.append(child)
            all_scopes.append(child)
        elif ev_kind == 2:
            if len(scope_stack) > 1:
                popped = scope_stack.pop()
                popped["close"] = off + 1
        else:
            scope_stack[-1]["decls"].append(payload)  # type: ignore[ union-attr ]

    # Pre-detect braceless single-expression arrows `(a, b) => expr` or `a => expr` for parameter shadowing
    braceless_arrows: list[tuple[int, int, set[str]]] = []
    for am in re.finditer(r"(?:\(([^()\n]*)\)|([A-Za-z_$][A-Za-z0-9_$]*))\s*=>\s*(?!\{)", clean):
        p_names: set[str] = set()
        if am.group(2):
            p_names.add(am.group(2))
        elif am.group(1):
            for part in am.group(1).split(","):
                p_names.update(_extract_binding_names(part.split("=", 1)[0]))
        if not p_names:
            continue
        # Advance to end of arrow expression (top-level `,`, `;`, `)`, or `\n`)
        d = 0
        end_pos = len(clean)
        for k in range(am.end(), len(clean)):
            ch = clean[k]
            if ch in "([{":
                d += 1
            elif ch in ")]}":
                if d == 0:
                    end_pos = k
                    break
                d -= 1
            elif d == 0 and ch in ";,\n":
                end_pos = k
                break
        braceless_arrows.append((am.start(), end_pos, p_names))

    def _collect_shadow_spans(sc: dict[str, object], name: str, spans: list[tuple[int, int]]) -> None:
        for ch_sc in sc["children"]:  # type: ignore[ index ]
            ch_decls = ch_sc["decls"]
            ch_params = ch_sc["params"]
            if name in ch_params or any(nm == name for _, nm, _, _ in ch_decls):
                spans.append((int(ch_sc["open"]), int(ch_sc["close"])))
            else:
                _collect_shadow_spans(ch_sc, name, spans)

    prop_key_rx = re.compile(r"\b[A-Za-z_$][A-Za-z0-9_$]*\s*:")

    for sc in all_scopes:
        sc_open = int(sc["open"])  # type: ignore[ arg-type ]
        sc_close = int(sc["close"])  # type: ignore[ arg-type ]
        decls = sc["decls"]  # type: ignore[ assignment ]
        if not decls:
            continue
        base_slice = clean[sc_open:sc_close]

        for kind, nm, decl_off, after_eq in decls:  # type: ignore[ misc ]
            decl_ln = line_at(decl_off)
            shadow_spans: list[tuple[int, int]] = []
            _collect_shadow_spans(sc, nm, shadow_spans)
            for a_s, a_e, a_params in braceless_arrows:
                if sc_open <= a_s and a_e <= sc_close and nm in a_params:
                    shadow_spans.append((a_s, a_e))

            if shadow_spans:
                buf = list(base_slice)
                for s_abs, e_abs in shadow_spans:
                    rs = max(0, s_abs - sc_open)
                    re_ = min(len(buf), e_abs - sc_open)
                    for idx in range(rs, re_):
                        if buf[idx] != "\n":
                            buf[idx] = " "
                masked = "".join(buf)
            else:
                masked = base_slice

            # 1. TDZ (`tdz_access`): check `[sc_open : decl_off]`
            rel_decl = max(0, decl_off - sc_open)
            if rel_decl > 0:
                tdz_region = prop_key_rx.sub(lambda m: " " * (len(m.group(0)) - 1) + ":", masked[:rel_decl])
                use_rx = re.compile(rf"(?<![.\w$]){re.escape(nm)}(?![\w$])")
                for um in use_rx.finditer(tdz_region):
                    ln = line_at(sc_open + um.start())
                    errors.append(f"{label}:{ln}: tdz_access on `{kind} {nm}` (declared later at line {decl_ln})")
                    break

            # 2. Constant mutation (`assign_to_const`): check `[after_eq : sc_close]`
            if kind == "const":
                rel_after = max(0, after_eq - sc_open)
                post_region = masked[rel_after:]
                assign_rx = re.compile(
                    rf"(?<![.\w$]){re.escape(nm)}\s*(?:=(?!=)|\+=|-=|\*=|/=|%=|\|=|&=|\^=|<<=|>>=|>>>=|\+\+|--)"
                )
                inc_prefix_rx = re.compile(rf"(?:\+\+|--)\s*{re.escape(nm)}(?![\w$])")
                m_asgn = assign_rx.search(post_region) or inc_prefix_rx.search(post_region)
                if m_asgn:
                    ln = line_at(sc_open + rel_after + m_asgn.start())
                    errors.append(f"{label}:{ln}: assign_to_const on `const {nm}` (declared at line {decl_ln})")

    return errors


def audit_package_directory(dest: Path, *, target_platform: str = "web", require_iife: bool = True) -> None:
    """Audit an entire staged mini-game directory for secrets, `code.fortify.config.json` validity, and JS rules."""
    for item in sorted(dest.rglob("*")):
        if item.is_file() and item.name in FORBIDDEN_SECRET_FILENAMES:
            raise ValueError(f"Private key file [{item.name}] must NEVER reside inside package directory {dest}")

    cfg_file = dest / "code.fortify.config.json"
    if cfg_file.is_file():
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
        obf_files: set[str] = set()
        for task in cfg.get("obfuscation", {}).get("tasks", []):
            if task.get("level") not in (1, 2, 3):
                raise ValueError(f"Invalid code.fortify.config.json obfuscation level: {task.get('level')}")
            for rel in task.get("files", []):
                p = dest / rel
                if not p.is_file() or p.suffix != ".js":
                    raise ValueError(f"code.fortify.config.json obfuscation target missing or non-JS: {rel}")
                obf_files.add(rel)
        for rel in cfg.get("platform_lock", {}).get("files", []):
            p = dest / rel
            if not p.is_file() or p.suffix != ".js":
                raise ValueError(f"code.fortify.config.json platform_lock target missing or non-JS: {rel}")
            if obf_files and rel not in obf_files:
                raise ValueError(f"code.fortify.config.json platform_lock target {rel} must also be in obfuscation.tasks")
        for rel in cfg.get("watermark", {}).get("files", []):
            p = dest / rel
            if not p.is_file() or p.suffix != ".js":
                raise ValueError(f"code.fortify.config.json watermark target missing or non-JS: {rel}")
            if p.stat().st_size < WECHAT_WATERMARK_MIN_BYTES:
                raise ValueError(
                    f"code.fortify.config.json watermark target {rel} is {p.stat().st_size} B (< 20 KB); "
                    "WeChat ignores watermarks on < 20 KB JS files"
                )

    all_errors: list[str] = []
    for js_file in sorted(dest.rglob("*.js")):
        rel_label = js_file.relative_to(dest).as_posix()
        src = js_file.read_text(encoding="utf-8")
        all_errors.extend(
            audit_js_source(
                src,
                rel_label,
                target_platform=target_platform,
                require_iife=require_iife if target_platform in ("wechat", "douyin") else False,
            )
        )
    if all_errors:
        raise ValueError("Nexus fortify static check failed:\n  " + "\n  ".join(all_errors[:25]))


# ---------------------------------------------------------------------------
# Layer 3A: Nexus Native JS Obfuscator + Steganographic Watermark + SourceMap v3
# ---------------------------------------------------------------------------

_VLQ_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def _encode_vlq(value: int) -> str:
    vlq = ((-value) << 1) | 1 if value < 0 else (value << 1)
    out: list[str] = []
    while True:
        digit = vlq & 0x1F
        vlq >>= 5
        if vlq > 0:
            digit |= 0x20
        out.append(_VLQ_CHARS[digit])
        if vlq == 0:
            break
    return "".join(out)


def build_line_sourcemap_v3(file_name: str, source_name: str, orig_source: str, line_mapping: Sequence[int]) -> str:
    """Generate a valid SourceMap v3 mapping each 1-indexed output line to its 1-indexed original source line."""
    prev_orig_line = 0
    groups: list[str] = []
    for orig_ln_1based in line_mapping:
        target = max(0, orig_ln_1based - 1)
        delta_line = target - prev_orig_line
        prev_orig_line = target
        groups.append(_encode_vlq(0) + _encode_vlq(0) + _encode_vlq(delta_line) + _encode_vlq(0))
    payload = {
        "version": 3,
        "file": file_name,
        "sources": [source_name],
        "sourcesContent": [orig_source],
        "names": [],
        "mappings": ";".join(groups),
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def _mangle_name_gen(seed_bytes: bytes) -> Iterable[str]:
    alphabet_head = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
    alphabet_tail = alphabet_head + "0123456789"
    perm = list(alphabet_head)
    for idx in range(len(perm) - 1, 0, -1):
        j = seed_bytes[idx % len(seed_bytes)] % (idx + 1)
        perm[idx], perm[j] = perm[j], perm[idx]
    head = "".join(perm)
    n = 0
    while True:
        x = n
        n += 1
        name = head[x % len(head)]
        x //= len(head)
        while x > 0:
            name += alphabet_tail[(x - 1) % len(alphabet_tail)]
            x = (x - 1) // len(alphabet_tail)
        name = "_$" + name
        if name not in JS_KEYWORDS_AND_GLOBALS:
            yield name


def _collect_safe_mangle_identifiers(tokens: Sequence[JsToken]) -> set[str]:
    """Conservatively collect IIFE-internal function/const/let identifiers safe to rename file-wide.

    An identifier is safe to rename across all `code` tokens in the file ONLY IF:
    1. It is declared via `function NAME(`, `const NAME =`, or `let NAME =` inside the IIFE;
    2. It NEVER appears as a property name (`obj.NAME`, `{ NAME: ... }`, or shorthand `{ a, NAME, b }`);
    3. It NEVER appears as a class or object method shorthand (`NAME(...) {` without `function`);
    4. It NEVER appears inside a template literal `${...}` interpolation;
    5. It is not in `JS_KEYWORDS_AND_GLOBALS` and does not start with `__`.
    """
    code_all = "".join(t.text for t in tokens if t.kind == "code")
    candidates: set[str] = set()
    for m in re.finditer(r"\bfunction\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\(", code_all):
        candidates.add(m.group(1))
    for m in re.finditer(r"\b(?:const|let)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=", code_all):
        candidates.add(m.group(1))

    unsafe: set[str] = set()
    # 1. Member access `.NAME`
    for m in re.finditer(r"\.\s*([A-Za-z_$][A-Za-z0-9_$]*)", code_all):
        unsafe.add(m.group(1))
    # 2. Object property key `NAME:`
    for m in re.finditer(r"\b([A-Za-z_$][A-Za-z0-9_$]*)\s*:", code_all):
        unsafe.add(m.group(1))
    # 3. Object shorthand `{ a, b, c }` or destructuring `{ a, b = 1 } =`: lookahead avoids consuming `,`
    for m in re.finditer(r"[{,]\s*([A-Za-z_$][A-Za-z0-9_$]*)(?=\s*[,}=])", code_all):
        unsafe.add(m.group(1))
    # 4. Class / object method shorthand `foo(...) {`, `async foo(...) {`, `get foo() {`, `static foo() {`
    for m in re.finditer(r"(?:\b([A-Za-z_$][A-Za-z0-9_$]*)\s+)?\b([A-Za-z_$][A-Za-z0-9_$]*)\s*\([^;{}]*\)\s*\{", code_all):
        if m.group(1) != "function":
            unsafe.add(m.group(2))
    # 5. Template literal interpolations `${...}`
    for t in tokens:
        if t.kind == "template" and "${" in t.text:
            for m in re.finditer(r"[A-Za-z_$][A-Za-z0-9_$]*", t.text):
                unsafe.add(m.group(0))

    safe: set[str] = set()
    for nm in candidates:
        if nm in JS_KEYWORDS_AND_GLOBALS or nm in unsafe or nm.startswith("__") or len(nm) <= 2:
            continue
        safe.add(nm)
    return safe


def _unescape_simple_js_string(lit: str) -> str | None:
    """Decode a double- or single-quoted JS string literal if it uses standard JSON-compatible escapes."""
    if len(lit) < 2 or lit[0] not in ('"', "'") or lit[-1] != lit[0]:
        return None
    if lit[0] == '"':
        try:
            return json.loads(lit)
        except Exception:
            return None
    inner = lit[1:-1]
    if "\\" not in inner and '"' not in inner and "\n" not in inner:
        return inner
    return None


def _encode_js_watermark_snippet(claim: dict[str, object], secret: str) -> str:
    sealed = _seal_claim(NX_JS_WM_MAGIC, claim, secret)
    pad_len = (4 - (len(sealed) % 4)) % 4
    padded = sealed + (b"\x00" * pad_len)
    words = [len(sealed)]
    for off in range(0, len(padded), 4):
        (w,) = struct.unpack("<I", padded[off:off + 4])
        words.append(w)
    arr = ",".join(hex(w) for w in words)
    return f"const _$nxw=[{arr}];if(_$nxw[0]<0)globalThis._$nxw=_$nxw;"


def verify_js_watermark(js_source: str, secret: str) -> dict[str, object]:
    """Recover and cryptographically verify a Nexus steganographic JS watermark from fortified JS code."""
    m = re.search(r"_[$]nxw=\[([0-9a-fxA-FX,\s]+)\]", js_source)
    if not m:
        raise ValueError("No Nexus JS watermark found in source")
    nums = [int(tok.strip(), 0) for tok in m.group(1).split(",") if tok.strip()]
    if not nums:
        raise ValueError("Empty Nexus JS watermark payload")
    byte_len = nums[0]
    raw = bytearray()
    for w in nums[1:]:
        raw.extend(struct.pack("<I", w & 0xFFFFFFFF))
    blob = bytes(raw[:byte_len])
    return _open_claim(NX_JS_WM_MAGIC, blob, secret)


def fortify_js_source(
    source: str,
    *,
    file_name: str,
    owner: str,
    project: str,
    secret: str,
    level: int = 1,
    embed_watermark: bool = True,
    encode_strings: bool = False,
    emit_sourcemap: bool = True,
) -> tuple[str, str | None]:
    """Fortify a single JS file using Nexus's scope-safe obfuscator, optional string table, and watermark.

    - `level=1`: strips comments, compacts blank lines, renames safe IIFE-internal identifiers, embeds watermark.
    - `level=2`: adds UTF-8 XOR string-table encoding for non-module string literals (`O(1)` startup decode, zero per-frame allocation).
    """
    wrapped = ensure_iife_wrapped(source)
    tokens = tokenize_js(wrapped)
    seed = hashlib.sha256(f"{project}:{file_name}:{secret}".encode("utf-8")).digest()

    rename_map: dict[str, str] = {}
    if level >= 1:
        safe_ids = sorted(_collect_safe_mangle_identifiers(tokens))
        gen = iter(_mangle_name_gen(seed))
        for ident in safe_ids:
            rename_map[ident] = next(gen)

    str_table: list[str] = []
    str_index: dict[str, int] = {}
    use_str_pool = (level >= 2) or encode_strings

    ident_rx = re.compile(r"(?<![.\w$])([A-Za-z_$][A-Za-z0-9_$]*)(?![\w$])")
    out_chunks: list[str] = []

    for idx, tok in enumerate(tokens):
        if tok.kind in ("line_comment", "block_comment"):
            nl_count = tok.text.count("\n")
            if nl_count:
                out_chunks.append("\n" * nl_count)
            continue

        if tok.kind == "code":
            if rename_map:
                def _sub_ident(m: re.Match[str]) -> str:
                    w = m.group(1)
                    return rename_map.get(w, w)
                out_chunks.append(ident_rx.sub(_sub_ident, tok.text))
            else:
                out_chunks.append(tok.text)
            continue

        if tok.kind == "string" and use_str_pool:
            val = _unescape_simple_js_string(tok.text)
            prev_code = ""
            for j in range(idx - 1, -1, -1):
                if tokens[j].kind == "code":
                    prev_code = tokens[j].text.rstrip()
                    break
            next_code = ""
            for j in range(idx + 1, len(tokens)):
                if tokens[j].kind == "code":
                    next_code = tokens[j].text.lstrip()
                    break
            is_directive = (val == "use strict")
            is_require_arg = bool(re.search(r"\brequire\s*\($", prev_code))
            is_obj_key = next_code.startswith(":")
            if (
                val is not None
                and len(val) >= 3
                and not is_directive
                and not is_require_arg
                and not is_obj_key
            ):
                s_idx = str_index.get(val)
                if s_idx is None:
                    s_idx = len(str_table)
                    str_index[val] = s_idx
                    str_table.append(val)
                out_chunks.append(f"_$nxs[{s_idx}]")
                continue

        out_chunks.append(tok.text)

    body = "".join(out_chunks)

    # Inject startup preamble (watermark + optional O(1) XOR UTF-8 string pool) right after `"use strict";`
    preamble_parts: list[str] = []
    if embed_watermark:
        claim = {
            "v": 1,
            "org": owner,
            "project": project,
            "file": file_name,
            "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest()[:24],
            "ts": int(time.time()),
        }
        preamble_parts.append(_encode_js_watermark_snippet(claim, secret))

    if str_table:
        xor_key = (seed[0] | 0x41) & 0x7F
        joined = "\x00".join(str_table).encode("utf-8")
        xored = bytes(b ^ xor_key for b in joined)
        b64 = base64.b64encode(xored).decode("ascii")
        decoder_js = (
            f'const _$nxs=(function(_s,_k){{'
            'const _A="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";'
            'const _B=[];for(let _i=0;_i<_s.length;){'
            'const _a=_A.indexOf(_s.charAt(_i++)),_b=_A.indexOf(_s.charAt(_i++)),_c=_A.indexOf(_s.charAt(_i++)),_d=_A.indexOf(_s.charAt(_i++));'
            'const _n=(_a<<18)|(_b<<12)|((_c<0?0:_c)<<6)|(_d<0?0:_d);'
            '_B.push(((_n>>16)&255)^_k);if(_c>=0)_B.push(((_n>>8)&255)^_k);if(_d>=0)_B.push((_n&255)^_k);}'
            'let _u="",_j=0;while(_j<_B.length){const _0=_B[_j++];'
            'if(_0<128){_u+=String.fromCharCode(_0);}'
            'else if(_0<224){_u+=String.fromCharCode(((_0&31)<<6)|(_B[_j++]&63));}'
            'else if(_0<240){const _1=_B[_j++],_2=_B[_j++];_u+=String.fromCharCode(((_0&15)<<12)|((_1&63)<<6)|(_2&63));}'
            'else{const _1=_B[_j++],_2=_B[_j++],_3=_B[_j++];const _p=(((_0&7)<<18)|((_1&63)<<12)|((_2&63)<<6)|(_3&63))-0x10000;'
            '_u+=String.fromCharCode(0xD800+(_p>>10),0xDC00+(_p&1023));}}'
            f'return _u.split("\\x00");}})("{b64}",{xor_key});'
        )
        preamble_parts.append(decoder_js)

    if preamble_parts:
        preamble = "".join(preamble_parts)
        strict_m = re.search(r'(["\']use strict["\']\s*;)', body)
        if strict_m:
            insert_at = strict_m.end()
            body = body[:insert_at] + preamble + body[insert_at:]
        else:
            open_m = re.search(r"\(function\s*\([^)]*\)\s*\{", body)
            if open_m:
                insert_at = open_m.end()
                body = body[:insert_at] + preamble + body[insert_at:]

    raw_lines = body.split("\n")
    out_lines: list[str] = []
    line_map: list[int] = []
    orig_code_only = "".join(t.text for t in tokenize_js(source) if t.kind == "code").strip()
    wrap_offset = 0 if orig_code_only.startswith("(function") else 2

    for idx, ln_text in enumerate(raw_lines, 1):
        stripped = ln_text.strip()
        if not stripped:
            continue
        out_lines.append(stripped)
        orig_ln = max(1, idx - wrap_offset)
        line_map.append(orig_ln)

    map_name = Path(file_name).name + ".map"
    if emit_sourcemap:
        out_lines.append(f"//# sourceMappingURL={map_name}")
        line_map.append(line_map[-1] if line_map else 1)

    final_js = "\n".join(out_lines) + "\n"
    smap = (
        build_line_sourcemap_v3(Path(file_name).name, Path(file_name).name, source, line_map)
        if emit_sourcemap
        else None
    )
    return final_js, smap


# ---------------------------------------------------------------------------
# Layer 3B: WeChat `code.fortify.config.json` & Optional Official CLI Driver
# ---------------------------------------------------------------------------

DEFAULT_HOT_RENDER_EXCLUDES = (
    "host/renderer3d.js",
    "host/hud_renderer.js",
    "host/exhibit.js",
    "host/exhibit_carving.js",
    "host/exhibit_eggs.js",
    "host/exhibit_fx.js",
    "host/exhibit_scenes.js",
    "host/patisserie_exhibit.js",
)


def generate_wechat_fortify_config(
    dest: Path,
    *,
    hot_render_excludes: Sequence[str] = DEFAULT_HOT_RENDER_EXCLUDES,
    level2_candidates: Sequence[str] = ("game.js", "host/ad_config.js"),
    level1_candidates: Sequence[str] = (
        "app_entry.js",
        "host/audio_synth.js",
        "runtime/canvas.js",
        "runtime/minigame_host.js",
        "runtime/wasm.js",
    ),
    extra_watermark_candidates: Sequence[str] = (),
) -> dict[str, object]:
    """Generate a validated `code.fortify.config.json` in `dest` tailored to actual `.js` file sizes.

    Note: Tencent's `WXAG_OBF_PLUGIN` has an AST bug when a file is placed in `watermark.files` WITHOUT
    also appearing in `obfuscation.tasks` (`obf_level: 0, watermark_level: 1` renames `class Foo` inside
    an IIFE without expanding `{ Foo }` shorthand properties). Every watermarked file MUST therefore also
    participate in at least `level: 1` obfuscation (where Babel expands all ES6 shorthands cleanly).
    """
    exclude_set = set(hot_render_excludes)
    watermark_files: list[str] = []
    for rel in [*level1_candidates, *extra_watermark_candidates, *level2_candidates]:
        if rel in exclude_set or rel in watermark_files:
            continue
        p = dest / rel
        if p.is_file() and p.suffix == ".js" and p.stat().st_size >= WECHAT_WATERMARK_MIN_BYTES:
            watermark_files.append(rel)

    if not watermark_files:
        for p in sorted(dest.rglob("*.js")):
            rel = p.relative_to(dest).as_posix()
            if rel not in exclude_set and p.stat().st_size >= WECHAT_WATERMARK_MIN_BYTES:
                watermark_files.append(rel)

    lvl2 = [r for r in level2_candidates if (dest / r).is_file()]
    lvl1 = [r for r in level1_candidates if (dest / r).is_file() and r not in lvl2]
    if not lvl1 and not lvl2:
        for p in sorted(dest.rglob("*.js")):
            rel = p.relative_to(dest).as_posix()
            if rel not in exclude_set:
                lvl1.append(rel)
    for wf in watermark_files:
        if wf not in lvl2 and wf not in lvl1:
            lvl1.append(wf)

    tasks: list[dict[str, object]] = []
    if lvl2:
        tasks.append({"level": 2, "files": lvl2})
    if lvl1:
        tasks.append({"level": 1, "files": lvl1})

    lock_files = [*lvl2, *lvl1]
    config: dict[str, object] = {
        "platform_lock": {
            "name": "平台锁",
            "files": lock_files,
        },
        "watermark": {
            "name": "水印保护",
            "files": watermark_files,
        },
        "obfuscation": {
            "name": "代码混淆",
            "tasks": tasks,
        },
    }
    (dest / "code.fortify.config.json").write_text(
        json.dumps(config, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return config


def fortify_minigame_package(
    dest: Path,
    *,
    platform: str,
    owner: str = "xulang-org",
    project: str = "nexus-minigame",
    secret: str = "nexus-default-watermark-key",
    appid: str = "",
    hot_render_excludes: Sequence[str] = DEFAULT_HOT_RENDER_EXCLUDES,
    emit_sourcemaps: bool = True,
    max_locals_limit: int = DEFAULT_WASM3_MAX_LOCALS,
    minify_wasm_exports: bool = False,
    scrub_wasm_diagnostics: bool = False,
) -> dict[str, object]:
    """Run the complete Nexus protection pipeline on a staged mini-game/Web directory.

    - Always hardens & watermarks every `*.wasm` binary in `dest` (and audits Proteus + Wasm3 `max_locals`).
    - Wraps top-level JS files in IIFEs on `wechat`/`douyin` and runs the full static compliance gate.
    - On `wechat`: emits `code.fortify.config.json` without double-obfuscating JS so WeChat's official `codeFortify`
      plugin or `minigame-code-fortify-cli` runs cleanly with zero bloat or TDZ errors.
    - On `douyin` / `web` / `nexus`: runs Nexus's native JS obfuscator + cryptographic JS watermark (+ SourceMap v3)
      on non-hot-path JS modules (and embeds watermarks on all configured modules).
    """
    wasm_reports: list[dict[str, object]] = []
    combined_export_map: dict[str, str] = {}
    for wasm_path in sorted(dest.rglob("*.wasm")):
        fortified_wasm, meta = fortify_wasm_bytes(
            wasm_path.read_bytes(),
            owner=owner,
            project=project,
            secret=secret,
            platform=platform,
            appid=appid,
            max_locals_limit=max_locals_limit,
            minify_exports=minify_wasm_exports,
            scrub_diagnostics=scrub_wasm_diagnostics,
        )
        wasm_path.write_bytes(fortified_wasm)
        emap = meta.get("export_map")
        if isinstance(emap, dict):
            for k, v in emap.items():
                combined_export_map[str(k)] = str(v)
        meta["file"] = wasm_path.relative_to(dest).as_posix()
        wasm_reports.append(meta)

    if combined_export_map:
        for js_path in sorted(dest.rglob("*.js")):
            src = js_path.read_text(encoding="utf-8")
            rewritten = rewrite_js_wasm_exports(src, combined_export_map)
            if rewritten != src:
                js_path.write_text(rewritten, encoding="utf-8")

    if platform in ("wechat", "douyin"):
        for js_path in sorted(dest.rglob("*.js")):
            src = js_path.read_text(encoding="utf-8")
            wrapped = ensure_iife_wrapped(src)
            if wrapped != src:
                js_path.write_text(wrapped, encoding="utf-8")

    # Audit clean source BEFORE obfuscation or WeChat config emission
    audit_package_directory(dest, target_platform=platform, require_iife=platform in ("wechat", "douyin"))

    js_fortified_count = 0
    if platform == "wechat":
        generate_wechat_fortify_config(dest, hot_render_excludes=hot_render_excludes)
        audit_package_directory(dest, target_platform="wechat", require_iife=True)
    elif platform in ("douyin", "web", "nexus"):
        exclude_set = set(hot_render_excludes)
        for js_path in sorted(dest.rglob("*.js")):
            rel = js_path.relative_to(dest).as_posix()
            if rel in exclude_set:
                continue
            # Keep Douyin `game.js` literal `tt.checkShortcut` / `tt.addShortcut` / `tt.requestSubscribeMessage`
            # intact at level 1 (no string-pool substitution) so Douyin's upload scanner detects all APIs.
            lvl = 1 if (platform == "douyin" and rel == "game.js") else (2 if rel in ("host/ad_config.js",) else 1)
            orig = js_path.read_text(encoding="utf-8")
            obf_js, smap = fortify_js_source(
                orig,
                file_name=rel,
                owner=owner,
                project=project,
                secret=secret,
                level=lvl,
                embed_watermark=True,
                emit_sourcemap=emit_sourcemaps,
            )
            js_path.write_text(obf_js, encoding="utf-8")
            if smap is not None:
                js_path.with_name(js_path.name + ".map").write_text(smap, encoding="utf-8")
            js_fortified_count += 1
        audit_package_directory(dest, target_platform=platform, require_iife=(platform == "douyin"))

    return {
        "platform": platform,
        "wasm_files": wasm_reports,
        "js_fortified_files": js_fortified_count,
    }


def run_wechat_official_cli(
    work_dir: Path,
    output_dir: Path,
    *,
    outer_root: Path,
    node_bin: str | None = None,
) -> None:
    """Invoke WeChat's official `minigame-code-fortify-cli` safely from `outer_root` into `output_dir`."""
    work_dir = work_dir.resolve()
    output_dir = output_dir.resolve()
    outer_root = outer_root.resolve()
    if work_dir == output_dir:
        raise ValueError("output_dir must differ from work_dir so unfortified build artifacts are not overwritten")
    for sname in FORBIDDEN_SECRET_FILENAMES:
        if (work_dir / sname).exists():
            raise ValueError(f"Security violation: secret file {sname} found inside mini-game work_dir {work_dir}")
    secret_conf = outer_root / "id_rsa.conf"
    if not secret_conf.is_file():
        raise FileNotFoundError(f"Missing WeChat RSA config {secret_conf} in outer directory")

    node = node_bin or shutil.which("node") or "/opt/homebrew/bin/node"
    if output_dir.exists():
        shutil.rmtree(output_dir)
    shutil.copytree(work_dir, output_dir)
    runner = (
        'const { protect } = require("minigame-code-fortify-cli");\n'
        f'protect({json.dumps(str(work_dir))}, {json.dumps(str(output_dir))}).catch(e => {{ console.error(e); process.exit(1); }});\n'
    )
    subprocess.run([node, "-e", runner], cwd=str(outer_root), check=True)


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pkg = sub.add_parser("fortify", help="Fortify a staged mini-game or Web directory")
    p_pkg.add_argument("directory", type=Path)
    p_pkg.add_argument("--platform", choices=("wechat", "douyin", "web", "nexus"), required=True)
    p_pkg.add_argument("--owner", default=os.environ.get("NEXUS_FORTIFY_OWNER", "xulang-org"))
    p_pkg.add_argument("--project", default="nexus-minigame")
    p_pkg.add_argument("--appid", default="")
    p_pkg.add_argument("--secret", default=os.environ.get("NEXUS_FORTIFY_SECRET", "nexus-default-watermark-key"))
    p_pkg.add_argument("--no-sourcemap", action="store_true")
    p_pkg.add_argument("--minify-wasm-exports", action="store_true", help="Minify custom Wasm export names and rewrite JS glue")
    p_pkg.add_argument("--scrub-wasm-diagnostics", action="store_true", help="Scrub cold panic/runtime ASCII diagnostics in Wasm data sections")
    p_pkg.add_argument("--run-wechat-cli", action="store_true", help="Also run official minigame-code-fortify-cli")
    p_pkg.add_argument("--wechat-cli-output", type=Path, help="Output dir for official WeChat CLI fortification")
    p_pkg.add_argument("--outer-root", type=Path, help="Outer dir containing id_rsa.conf for WeChat CLI")

    p_aud = sub.add_parser("audit", help="Run static ES2017, platform-isolation, and codeFortify checks")
    p_aud.add_argument("directory", type=Path)
    p_aud.add_argument("--platform", choices=("wechat", "douyin", "web"), default="wechat")

    p_ta = sub.add_parser("threat-audit", help="Run Proteus soundness & Ghidra+LLM decompile exposure audit on a .wasm binary")
    p_ta.add_argument("wasm_file", type=Path)
    p_ta.add_argument("--strict-proteus", action="store_true", help="Fail non-zero if Proteus stack/CFG/Wasm3 soundness audit fails")
    p_ta.add_argument("--max-exposure", type=int, default=100, help="Fail non-zero if exposure_score exceeds threshold (0-100)")
    p_ta.add_argument("--sensitive-pattern", action="append", default=[], help="Extra sensitive substring pattern to flag in data segments")

    p_vw = sub.add_parser("verify-wasm", help="Extract and verify authorship watermark from a .wasm file")
    p_vw.add_argument("wasm_file", type=Path)
    p_vw.add_argument("--secret", default=os.environ.get("NEXUS_FORTIFY_SECRET", "nexus-default-watermark-key"))

    p_vj = sub.add_parser("verify-js", help="Extract and verify authorship watermark from a fortified .js file")
    p_vj.add_argument("js_file", type=Path)
    p_vj.add_argument("--secret", default=os.environ.get("NEXUS_FORTIFY_SECRET", "nexus-default-watermark-key"))

    args = parser.parse_args(argv)
    if args.cmd == "fortify":
        report = fortify_minigame_package(
            args.directory.resolve(),
            platform=args.platform,
            owner=args.owner,
            project=args.project,
            secret=args.secret,
            appid=args.appid,
            emit_sourcemaps=not args.no_sourcemap,
            minify_wasm_exports=args.minify_wasm_exports,
            scrub_wasm_diagnostics=args.scrub_wasm_diagnostics,
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if args.run_wechat_cli and args.platform == "wechat":
            out_dir = args.wechat_cli_output or args.directory.resolve().with_name(args.directory.name + "-fortified")
            outer = args.outer_root or args.directory.resolve().parents[1]
            run_wechat_official_cli(args.directory.resolve(), out_dir, outer_root=outer)
            print(f"Official WeChat CLI fortified output: {out_dir}")
        return 0

    if args.cmd == "audit":
        audit_package_directory(args.directory.resolve(), target_platform=args.platform)
        print(f"PASS: static audit clean for {args.directory} (platform={args.platform})")
        return 0

    if args.cmd == "threat-audit":
        raw = args.wasm_file.read_bytes()
        proteus = verify_wasm_proteus_soundness(raw) if args.strict_proteus else None
        surface = audit_wasm_decompile_surface(raw, sensitive_patterns=args.sensitive_pattern)
        report_obj = {"file": str(args.wasm_file), "proteus": proteus, "decompile_audit": surface}
        print(json.dumps(report_obj, ensure_ascii=False, indent=2))
        if int(surface["exposure_score"]) > args.max_exposure:
            return 2
        return 0

    if args.cmd == "verify-wasm":
        claim = verify_wasm_watermark(args.wasm_file.read_bytes(), args.secret)
        print(json.dumps(claim, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "verify-js":
        claim = verify_js_watermark(args.js_file.read_text(encoding="utf-8"), args.secret)
        print(json.dumps(claim, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
