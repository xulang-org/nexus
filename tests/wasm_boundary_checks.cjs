"use strict";
const assert = require("node:assert/strict");
const vm = require("node:vm");
const wasmHost = require("../platform/webgl/wasm.js");

function makeEnvelope(stateBytes, frameBytes, hostBytes) {
    const out = new Uint8Array(16 + stateBytes.byteLength + frameBytes.byteLength + hostBytes.byteLength);
    const dv = new DataView(out.buffer);
    dv.setUint32(0, wasmHost.ENVELOPE_MAGIC, true);
    dv.setUint32(4, stateBytes.byteLength, true);
    dv.setUint32(8, frameBytes.byteLength, true);
    dv.setUint32(12, hostBytes.byteLength, true);
    let off = 16;
    out.set(stateBytes, off);
    off += stateBytes.byteLength;
    out.set(frameBytes, off);
    off += frameBytes.byteLength;
    out.set(hostBytes, off);
    return out;
}

async function runTests() {
    // 1. Unaligned pointers -> 21 (EFAULT)
    {
        const mem = new WebAssembly.Memory({ initial: 2 });
        const dv = new DataView(mem.buffer);
        let wasi = null;
        await wasmHost.loadGame((_src, imports) => {
            wasi = imports.wasi_snapshot_preview1;
            return {
                exports: {
                    memory: mem,
                    _start() {},
                    nexus_load_model(n) {
                        assert.equal(wasi.fd_read(0, 1, 1, 16), 21, "unaligned fd_read iovs");
                        assert.equal(wasi.fd_read(0, 8, 1, 17), 21, "unaligned fd_read result");
                        dv.setUint32(16, 64, true);
                        dv.setUint32(20, n, true);
                        wasi.fd_read(0, 16, 1, 4);
                        wasi.fd_write(1, 16, 1, 4);
                        return 0;
                    },
                },
            };
        }, null, new Uint8Array([1, 2, 3, 4]));

        assert.equal(wasi.args_sizes_get(1, 8), 21, "unaligned args_sizes_get count");
        assert.equal(wasi.args_sizes_get(8, 2), 21, "unaligned args_sizes_get size");
        assert.equal(wasi.fd_write(1, 3, 1, 16), 21, "unaligned fd_write iovs");
        assert.equal(wasi.fd_write(1, 8, 1, 18), 21, "unaligned fd_write result");
    }

    // 2. OOB, negative, 0xFFFFFFFF, count > 16, and fd_write written overflow -> 21
    {
        const mem = new WebAssembly.Memory({ initial: 1 });
        const dv = new DataView(mem.buffer);
        let wasi = null;
        await wasmHost.loadGame((_src, imports) => {
            wasi = imports.wasi_snapshot_preview1;
            return {
                exports: {
                    memory: mem,
                    _start() {},
                    nexus_load_model(n) {
                        assert.equal(wasi.fd_read(0, 8, 17, 4), 21, "fd_read count > 16");
                        assert.equal(wasi.fd_read(0, 8, -1, 4), 21, "fd_read count < 0");
                        dv.setUint32(16, 64, true);
                        dv.setUint32(20, n, true);
                        wasi.fd_read(0, 16, 1, 4);
                        wasi.fd_write(1, 16, 1, 4);
                        return 0;
                    },
                },
            };
        }, null, new Uint8Array([10, 20, 30, 40]));

        const size = mem.buffer.byteLength;
        assert.equal(wasi.args_sizes_get(-4, 8), 21, "negative ptr");
        assert.equal(wasi.args_sizes_get(size, 8), 21, "OOB ptr");
        assert.equal(wasi.args_sizes_get(0xffffffff, 8), 21, "0xFFFFFFFF ptr");
        assert.equal(wasi.fd_write(1, 8, 17, 4), 21, "fd_write count > 16");
        assert.equal(wasi.fd_write(1, 8, 1.5, 4), 21, "fd_write non-integer count");

        // fd_write iov overflowing size
        dv.setUint32(16, 100, true);
        dv.setUint32(20, 0xffffffff, true);
        assert.equal(wasi.fd_write(1, 16, 1, 4), 21, "fd_write iov size 0xFFFFFFFF");

        // fd_write written uint32 overflow check with 2 valid iovs (cannot exceed 65536 on 1-page mem;
        // verify written overflow guard directly with mock large ArrayBuffer)
        const fakeLarge = {
            memory: { buffer: new ArrayBuffer(128) },
            _start() {},
        };
        let sessWasi = null;
        await wasmHost.loadSession((_src, imports) => {
            sessWasi = imports.wasi_snapshot_preview1;
            return { exports: fakeLarge };
        }, null);
        const sdv = new DataView(fakeLarge.memory.buffer);
        // iov[0]: valid 4 bytes, iov[1]: ptr=0, size=0xFFFFFFFF -> returns 21
        sdv.setUint32(16, 64, true);
        sdv.setUint32(20, 4, true);
        sdv.setUint32(24, 68, true);
        sdv.setUint32(28, 0xffffffff, true);
        assert.equal(sessWasi.fd_write(1, 16, 2, 4), 21, "session fd_write overflow");
    }

    // 3. Malformed UTF-8 decodes to U+FFFD; valid ASCII + CJK + emoji round-trips cleanly
    {
        const badCases = [
            new Uint8Array([0xc0, 0xaf]),             // overlong '/'
            new Uint8Array([0xed, 0xa0, 0x80]),       // UTF-16 high surrogate
            new Uint8Array([0xe2, 0x82]),             // truncated 3-byte
            new Uint8Array([0xc2, 0x41]),             // bad continuation
            new Uint8Array([0xf4, 0x90, 0x80, 0x80]), // > U+10FFFF
        ];
        for (const seq of badCases) {
            const dec = wasmHost.utf8Decode(seq);
            assert.ok(dec.includes("\ufffd"), "malformed UTF-8 should emit U+FFFD: " + [...seq]);
        }
        const sample = "Hello 世界 🚀!";
        const enc = wasmHost.utf8Encode(sample);
        assert.equal(wasmHost.utf8Decode(enc), sample, "valid UTF-8 roundtrip");
    }

    // 4. Malicious host JSON in NXE1 envelope throws; valid JSON succeeds
    {
        const mem = new WebAssembly.Memory({ initial: 4 });
        const bytes = new Uint8Array(mem.buffer);
        const dv = new DataView(mem.buffer);
        let wasi = null;

        function writeEnvToStdout(envBytes) {
            bytes.set(envBytes, 1024);
            dv.setUint32(16, 1024, true);
            dv.setUint32(20, envBytes.byteLength, true);
            const rc = wasi.fd_write(1, 16, 1, 4);
            assert.equal(rc, 0);
        }

        let currentHostJson = "{}";
        const sess = await wasmHost.loadSession((_src, imports) => {
            wasi = imports.wasi_snapshot_preview1;
            return {
                exports: {
                    memory: mem,
                    _start() {},
                    nexus_session_init() {
                        const env = makeEnvelope(
                            new Uint8Array([1, 2, 3, 4]),
                            new Uint8Array([]),
                            wasmHost.utf8Encode(currentHostJson)
                        );
                        writeEnvToStdout(env);
                        return 0;
                    },
                },
            };
        }, null);

        currentHostJson = '{"ok":true,"msg":"hi"}';
        const okRes = sess.init();
        assert.deepEqual(okRes.host, { ok: true, msg: "hi" });

        // Depth > 32
        currentHostJson = "[".repeat(34) + "1" + "]".repeat(34);
        assert.throws(() => sess.init(), /嵌套深度超限/);

        // > 4096 nodes
        currentHostJson = "[" + "0,".repeat(4100) + "0]";
        assert.throws(() => sess.init(), /节点数超限/);

        // Prototype pollution key
        currentHostJson = '{"__proto__":{"polluted":true}}';
        assert.throws(() => sess.init(), /禁用键: __proto__/);

        // constructor / prototype keys
        currentHostJson = '{"constructor":{}}';
        assert.throws(() => sess.init(), /禁用键: constructor/);
        currentHostJson = '{"prototype":{}}';
        assert.throws(() => sess.init(), /禁用键: prototype/);
    }

    // 5. callRaw > 256 KiB returns full intact copy and shrinks internal auxPacket
    {
        const mem = new WebAssembly.Memory({ initial: 8 }); // 512 KiB
        const bytes = new Uint8Array(mem.buffer);
        const dv = new DataView(mem.buffer);
        const BIG = 300 * 1024;
        for (let i = 0; i < BIG; i += 1) bytes[4096 + i] = (i * 31) & 0xff;
        let wasi = null;

        const sess = await wasmHost.loadSession((_src, imports) => {
            wasi = imports.wasi_snapshot_preview1;
            return {
                exports: {
                    memory: mem,
                    _start() {},
                    big_call() {
                        dv.setUint32(16, 4096, true);
                        dv.setUint32(20, BIG, true);
                        const rc = wasi.fd_write(1, 16, 1, 4);
                        assert.equal(rc, 0);
                        return BIG;
                    },
                    small_call() {
                        bytes[256] = 0x5a;
                        bytes[257] = 0xa5;
                        dv.setUint32(16, 256, true);
                        dv.setUint32(20, 2, true);
                        const rc = wasi.fd_write(1, 16, 1, 4);
                        assert.equal(rc, 0);
                        return 2;
                    },
                },
            };
        }, null);

        const bigRes = sess.callRaw("big_call", []);
        assert.equal(bigRes.rc, BIG);
        assert.equal(bigRes.bytes.byteLength, BIG);
        assert.equal(bigRes.bytes[0], 0);
        assert.equal(bigRes.bytes[12345], (12345 * 31) & 0xff);
        assert.equal(bigRes.bytes[BIG - 1], ((BIG - 1) * 31) & 0xff);

        // Subsequent small call must NOT overwrite bigRes.bytes (proves copy + shrink to 64 KiB buffer!)
        const smallRes = sess.callRaw("small_call", []);
        assert.equal(smallRes.rc, 2);
        assert.deepEqual([...smallRes.bytes], [0x5a, 0xa5]);
        assert.equal(bigRes.bytes[0], 0, "returned >256 KiB copy remains intact after shrink");
        assert.equal(bigRes.bytes[1], 31, "returned >256 KiB copy byte[1] remains intact");
        assert.equal(smallRes.bytes.buffer.byteLength, 65536, "auxPacket shrunk back to 64 KiB");
    }

    // 6. Cross-realm ArrayBuffer is accepted; invalid memories still reject
    {
        const crossBuf = vm.runInNewContext("new ArrayBuffer(65536)");
        assert.equal(crossBuf instanceof ArrayBuffer, false, "test buffer must be from another realm");

        const gameInst = await wasmHost.loadGame(() => ({
            exports: {
                memory: { buffer: crossBuf },
                _start() {},
            },
        }), null);
        assert.equal(gameInst.memoryBytes(), 65536);

        const sessInst = await wasmHost.loadSession(() => ({
            exports: {
                memory: { buffer: crossBuf },
                _start() {},
            },
        }), null);
        assert.equal(sessInst.memoryBytes(), 65536);

        for (const badMem of [null, { buffer: null }, { buffer: { byteLength: 64 } }]) {
            await assert.rejects(
                () => wasmHost.loadGame(() => ({ exports: { memory: badMem, _start() {} } }), null),
                /Nexus Wasm 线性内存无效/
            );
            await assert.rejects(
                () => wasmHost.loadSession(() => ({ exports: { memory: badMem, _start() {} } }), null),
                /Nexus Wasm 线性内存无效/
            );
        }
    }

    console.log("PASS: wasm_boundary_checks (6/6)");
}

runTests().catch((err) => {
    console.error("FAIL:", err);
    process.exit(1);
});
