"use strict";
// Deterministic seeded property-based fuzzer for Nexus Wasm & Canvas host boundaries.
// Reference checklist: Wasmtime 2026 host-boundary CVEs (alignment boundaries,
// variable-length slice OOB / multi-iov atomicity, and header field caps).
//
// Override seed with NEXUS_FUZZ_SEED (default: 0x20260737).

const assert = require("node:assert/strict");
const wasmHost = require("../platform/webgl/wasm.js");
const canvasHost = require("../platform/webgl/canvas.js");

const SEED = Number(process.env.NEXUS_FUZZ_SEED || "0x20260737") >>> 0;

function mkRng(seed) {
    let x = seed >>> 0;
    return function nextU32() {
        x ^= x << 13;
        x >>>= 0;
        x ^= x >>> 17;
        x >>>= 0;
        x ^= x << 5;
        x >>>= 0;
        return x >>> 0;
    };
}

function makeUnalignedView(bytes, shift) {
    const backing = new Uint8Array(bytes.byteLength + shift + 16);
    backing.fill(0xde);
    backing.set(bytes, shift);
    return backing.subarray(shift, shift + bytes.byteLength);
}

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

function makeMockCtx() {
    const noop = () => {};
    return new Proxy(
        {
            globalAlpha: 1,
            lineWidth: 1,
            lineJoin: "miter",
            lineCap: "butt",
            fillStyle: "",
            strokeStyle: "",
            font: "",
            textAlign: "left",
            textBaseline: "alphabetic",
            shadowBlur: 0,
            shadowOffsetX: 0,
            shadowOffsetY: 0,
            shadowColor: "",
            createLinearGradient: () => ({ addColorStop: noop }),
            createRadialGradient: () => ({ addColorStop: noop }),
        },
        {
            get(target, prop) {
                return prop in target ? target[prop] : noop;
            },
            set(target, prop, val) {
                target[prop] = val;
                return true;
            },
        }
    );
}

function makeNx2d(payloadBytes) {
    const out = new Uint8Array(8 + payloadBytes.length);
    const dv = new DataView(out.buffer);
    dv.setUint32(0, 0x4432584e, true);
    dv.setUint32(4, payloadBytes.length, true);
    out.set(payloadBytes, 8);
    return out;
}

function makeNxa1(voiceCount, haptic, extraBytes) {
    const len = 8 + extraBytes.length;
    const out = new Uint8Array(len);
    const dv = new DataView(out.buffer);
    dv.setUint32(0, 0x3141584e, true);
    out[4] = voiceCount & 0xff;
    out[5] = haptic & 0xff;
    out.set(extraBytes, 8);
    return out;
}

async function runFuzz() {
    const rng = mkRng(SEED);
    let totalCases = 0;

    // 1. WASI alignment, OOB, special float/u32/negative pointers on BOTH loadGame & loadSession.
    {
        for (const mode of ["game", "session"]) {
            const mem = new WebAssembly.Memory({ initial: 2 });
            const memLen = () => mem.buffer.byteLength;
            let wasi = null;
            let handle = null;
            if (mode === "game") {
                handle = await wasmHost.loadGame(
                    (_src, imports) => {
                        wasi = imports.wasi_snapshot_preview1;
                        return {
                            exports: {
                                memory: mem,
                                _start() {},
                                nexus_load_model() {
                                    const dv = new DataView(mem.buffer);
                                    dv.setUint32(16, 64, true);
                                    dv.setUint32(20, 4, true);
                                    wasi.fd_read(0, 16, 1, 4);
                                    wasi.fd_write(1, 16, 1, 4);
                                    return 0;
                                },
                                nexus_frame() {
                                    const dv = new DataView(mem.buffer);
                                    dv.setUint32(16, 64, true);
                                    dv.setUint32(20, 12, true);
                                    wasi.fd_write(1, 16, 1, 4);
                                    return 0;
                                },
                            },
                        };
                    },
                    null,
                    new Uint8Array([1, 2, 3, 4])
                );
            } else {
                handle = await wasmHost.loadSession((_src, imports) => {
                    wasi = imports.wasi_snapshot_preview1;
                    return {
                        exports: {
                            memory: mem,
                            _start() {},
                            nexus_session_load() { return 0; },
                            atomic_write_probe() {
                                const dv = new DataView(mem.buffer);
                                const b = new Uint8Array(mem.buffer);
                                b[256] = 0xaa;
                                b[257] = 0xbb;
                                b[258] = 0xcc;
                                b[259] = 0xdd;
                                // iov[0]: valid 4 bytes; iov[1]: invalid OOB -> MUST return 21 & write 0 bytes!
                                dv.setUint32(32, 256, true);
                                dv.setUint32(36, 4, true);
                                dv.setUint32(40, memLen() - 2, true);
                                dv.setUint32(44, 8, true);
                                const rc = wasi.fd_write(1, 32, 2, 8);
                                assert.equal(rc, 21, "atomic multi-iov fd_write must fail with EFAULT");
                                return 0;
                            },
                            grow_and_write_probe() {
                                mem.grow(1);
                                const dv = new DataView(mem.buffer);
                                const b = new Uint8Array(mem.buffer);
                                const off = mem.buffer.byteLength - 4;
                                b[off] = 0x11;
                                b[off + 1] = 0x22;
                                b[off + 2] = 0x33;
                                b[off + 3] = 0x44;
                                dv.setUint32(32, off, true);
                                dv.setUint32(36, 4, true);
                                const rc = wasi.fd_write(1, 32, 1, 8);
                                assert.equal(rc, 0, "post-grow fd_write must succeed after syncMemory");
                                return 4;
                            },
                        },
                    };
                }, null);
            }

            const badPtrs = [
                -4, -1, 1, 2, 3, 5, 6, 7,
                memLen() - 3, memLen() - 2, memLen() - 1, memLen(), memLen() + 4,
                0x7fffffff, 0x80000000, 0xffffffff, 0x100000000, NaN, Infinity, 4.5,
            ];
            for (const p of badPtrs) {
                assert.equal(wasi.args_sizes_get(p, 8), 21, mode + " args_sizes_get ptr=" + p);
                assert.equal(wasi.args_sizes_get(8, p), 21, mode + " args_sizes_get sz=" + p);
                assert.equal(wasi.environ_sizes_get(p, 8), 21, mode + " environ_sizes_get ptr=" + p);
                if (p !== memLen()) {
                    assert.equal(wasi.args_get(p, 0), 21, mode + " args_get ptr=" + p);
                    assert.equal(wasi.environ_get(p, 0), 21, mode + " environ_get ptr=" + p);
                }
                assert.equal(wasi.fd_write(1, p, 1, 8), 21, mode + " fd_write iovs=" + p);
                assert.equal(wasi.fd_write(1, 16, 1, p), 21, mode + " fd_write result=" + p);
                totalCases += p !== memLen() ? 7 : 5;
            }
            // Valid args_get / environ_get accept aligned heap/zero pointers.
            assert.equal(wasi.args_get(0, 0), 0);
            assert.equal(wasi.args_get(16, 32), 0);
            assert.equal(wasi.environ_get(0, 0), 0);
            assert.equal(wasi.environ_get(16, 32), 0);
            totalCases += 4;

            // Fuzz 400 random pointer/count combinations.
            const badCounts = [-3, -1, 17, 18, 100, 0x20000000, 0x7fffffff, 1.5, NaN];
            for (let i = 0; i < 400; i += 1) {
                const p = (rng() % (memLen() + 128)) - 64;
                const s = (rng() % (memLen() + 128)) - 64;
                const c = i < badCounts.length ? badCounts[i] : ((rng() % 30) - 5);
                const rcW = wasi.fd_write(1, p, c, s);
                if (rcW === 0) {
                    assert.ok(Number.isInteger(c) && c >= 0 && c <= 16);
                    assert.ok(Number.isInteger(p) && (p & 3) === 0 && p >= 0 && p <= memLen() - c * 8);
                    assert.ok(Number.isInteger(s) && (s & 3) === 0 && s >= 0 && s <= memLen() - 4);
                } else {
                    assert.equal(rcW, 21);
                }
                totalCases += 1;
            }

            if (mode === "session") {
                // Atomic multi-iov failure leaves auxPacket empty (length 0).
                const atomicRes = handle.callRaw("atomic_write_probe", []);
                assert.equal(atomicRes.bytes.byteLength, 0, "failed multi-iov fd_write must not leave partial bytes");

                // memory.grow(1) mid-session rebinds cached DataView/Uint8Array cleanly.
                const growRes = handle.callRaw("grow_and_write_probe", []);
                assert.deepEqual([...growRes.bytes], [0x11, 0x22, 0x33, 0x44]);

                // Oversized loadSave rejected cleanly.
                await assert.rejects(
                    async () => handle.loadSave(new Uint8Array(262145)),
                    /Nexus 存档数据超出上限/
                );
                totalCases += 3;
            }
            handle.destroy();
        }
    }

    // 2. Unaligned Uint8Array subarray byteOffset fuzzing across binary packet parsers.
    {
        const env = makeEnvelope(new Uint8Array([1, 2, 3, 4]), new Uint8Array([5, 6]), wasmHost.utf8Encode('{"ok":1}'));
        const nxg1 = new Uint8Array(12);
        new DataView(nxg1.buffer).setUint32(0, 0x3147584e, true);
        const nxg2 = new Uint8Array(16);
        new DataView(nxg2.buffer).setUint32(0, 0x3247584e, true);
        const nxc1 = new Uint8Array(68);
        new DataView(nxc1.buffer).setUint32(0, 0x3143584e, true);
        const nxm1 = new Uint8Array(20 + 6 * 24 + 4);
        {
            const dv = new DataView(nxm1.buffer);
            dv.setUint32(0, 0x314d584e, true);
            dv.setUint32(4, 3, true);
            dv.setUint32(8, 3, true);
            dv.setUint32(12, 1, true);
            dv.setUint32(16, 1, true);
        }
        const nx2d = makeNx2d([0x01, 0x20, 0x21, 0x02]);
        const nxa1 = makeNxa1(0, 1, []);
        for (const shift of [1, 2, 3, 5, 7]) {
            const pe = wasmHost.parseEnvelope(makeUnalignedView(env, shift));
            assert.equal(pe.state.byteLength, 4);
            assert.deepEqual(canvasHost.parseFrame(makeUnalignedView(nxg1, shift)), { headerBytes: 12, solid: 0, atlas: 0, additive: 0 });
            assert.deepEqual(canvasHost.parseFrame(makeUnalignedView(nxg2, shift)), { headerBytes: 16, solid: 0, atlas: 0, additive: 0 });
            assert.equal(canvasHost.parseCamera(makeUnalignedView(nxc1, shift)).length, 16);
            assert.equal(canvasHost.parseModel(makeUnalignedView(nxm1, shift)).solid, 3);
            assert.equal(canvasHost.playNx2dStream(makeMockCtx(), makeUnalignedView(nx2d, shift)), true);
            assert.equal(canvasHost.playNxa1Score(null, null, makeUnalignedView(nxa1, shift)), true);
            totalCases += 7;
        }
    }

    // 3. NX2D variable-length opcode truncation & canary isolation fuzzing.
    {
        const ctx = makeMockCtx();
        const varLenPayloads = [
            [0x0c, 0xff, 0, 0, 0, 0], // dash cnt=255
            [0x11, 0, ...new Array(16).fill(0), 0xff], // linear gradient stops=255
            [0x12, 0, ...new Array(24).fill(0), 0xff], // radial gradient stops=255
            [0x2b, 0x01, 0xff, 0xff, 0, 0, 0, 0], // polyline nPts=65535
            [0x40, 0xff, 0xff, 0x41, 0x42], // font slen=65535
            [0x42, ...new Array(12).fill(0), 0xff, 0xff, 0x41], // fillText slen=65535
            [0x43, ...new Array(12).fill(0), 0xff, 0xff, 0x41], // strokeText slen=65535
            [0x03, 0, 0, 0, 0], // truncated setTransform
            [0x25, 1, 2, 3], // truncated bezierCurveTo
            [0x50, 0, 2, 0, 0], // truncated drawImage
        ];
        for (const p of varLenPayloads) {
            const pkt = makeNx2d(p);
            const padded = makeUnalignedView(pkt, 3);
            assert.equal(canvasHost.playNx2dStream(ctx, padded), false, "expected false for malformed NX2D op=0x" + p[0].toString(16));
            // Truncate at every prefix length.
            for (let cut = 0; cut < pkt.length; cut += 1) {
                const sub = makeUnalignedView(pkt.subarray(0, cut), 1);
                assert.equal(canvasHost.playNx2dStream(ctx, sub), false);
                totalCases += 1;
            }
        }
        // Oversized payloadLen header (> MAX_NX2D_BYTES) and trailing mismatch.
        const hugeHdr = new Uint8Array(12);
        new DataView(hugeHdr.buffer).setUint32(0, 0x4432584e, true);
        new DataView(hugeHdr.buffer).setUint32(4, canvasHost.MAX_NX2D_BYTES + 1, true);
        assert.equal(canvasHost.playNx2dStream(ctx, hugeHdr), false);
        const zeroHdr = new Uint8Array(8);
        new DataView(zeroHdr.buffer).setUint32(0, 0x4432584e, true);
        new DataView(zeroHdr.buffer).setUint32(4, 0, true);
        assert.equal(canvasHost.playNx2dStream(ctx, zeroHdr), false);
        totalCases += 2;

        // 500 random NX2D byte streams must never throw.
        for (let i = 0; i < 500; i += 1) {
            const len = 1 + (rng() % 64);
            const raw = new Uint8Array(len);
            for (let j = 0; j < len; j += 1) raw[j] = rng() & 0xff;
            const pkt = makeUnalignedView(makeNx2d(raw), 1 + (i % 7));
            const out = canvasHost.playNx2dStream(ctx, pkt);
            assert.equal(typeof out, "boolean");
            totalCases += 1;
        }
    }

    // 4. NXA1 header field caps & NaN/Inf sanitization.
    {
        assert.equal(canvasHost.playNxa1Score(null, null, makeNxa1(canvasHost.MAX_NXA1_VOICES + 1, 0, [])), false);
        assert.equal(canvasHost.playNxa1Score(null, null, makeNxa1(2, 0, new Array(36).fill(0))), false);
        const nanVoice = new Uint8Array(36);
        nanVoice[0] = 1; // VOICE_OSC
        const ndv = new DataView(nanVoice.buffer);
        ndv.setFloat32(4, NaN, true);
        ndv.setFloat32(8, Infinity, true);
        ndv.setFloat32(12, -Infinity, true);
        ndv.setFloat32(16, NaN, true);
        ndv.setFloat32(20, NaN, true);
        ndv.setFloat32(24, NaN, true);
        ndv.setFloat32(28, NaN, true);
        const seen = [];
        const mockParam = () => ({
            setValueAtTime: (v, t) => seen.push([v, t]),
            exponentialRampToValueAtTime: (v, t) => seen.push([v, t]),
        });
        const mockAudioCtx = {
            currentTime: NaN,
            state: "running",
            destination: {},
            createOscillator: () => ({ type: "", frequency: mockParam(), connect() {}, start() {}, stop() {} }),
            createGain: () => ({ gain: mockParam(), connect() {} }),
        };
        assert.equal(canvasHost.playNxa1Score(mockAudioCtx, {}, makeNxa1(1, 0, nanVoice)), true);
        assert.ok(seen.length > 0);
        for (const [v, t] of seen) {
            assert.ok(Number.isFinite(v) && Number.isFinite(t), "NaN/Inf leaked into WebAudio param: " + v + "," + t);
        }
        totalCases += 3;
    }

    // 5. parseFrame v1 vertex cap & parseEnvelope/parseModel/parseCamera fuzzing.
    {
        const overV1 = new Uint8Array(12);
        const dv = new DataView(overV1.buffer);
        dv.setUint32(0, 0x3147584e, true);
        dv.setUint32(4, 65532, true);
        dv.setUint32(8, 3, true); // exceeds MAX_VERTICES (65532)
        assert.throws(() => canvasHost.parseFrame(overV1), /Nexus WebGL 帧/);

        for (let i = 0; i < 400; i += 1) {
            const len = rng() % 40;
            const buf = new Uint8Array(len);
            for (let j = 0; j < len; j += 1) buf[j] = rng() & 0xff;
            for (const fn of [wasmHost.parseEnvelope, canvasHost.parseFrame, canvasHost.parseModel, canvasHost.parseCamera]) {
                try {
                    fn(buf);
                } catch (err) {
                    assert.ok(err instanceof Error);
                }
            }
            totalCases += 4;
        }
    }

    // 6. UTF-8 decoding fuzzing (500 random byte buffers + strict RFC 3629 classes).
    {
        const badUtf8 = [
            new Uint8Array([0xc0, 0xaf]),
            new Uint8Array([0xc1, 0xbf]),
            new Uint8Array([0xe0, 0x80, 0xaf]),
            new Uint8Array([0xed, 0xa0, 0x80]),
            new Uint8Array([0xed, 0xbf, 0xbf]),
            new Uint8Array([0xf0, 0x80, 0x80, 0xaf]),
            new Uint8Array([0xf4, 0x90, 0x80, 0x80]),
            new Uint8Array([0xff, 0xfe, 0xfd]),
        ];
        for (const seq of badUtf8) {
            assert.ok(wasmHost.utf8Decode(seq).includes("\ufffd"));
            const pkt = makeNx2d([0x40, seq.length, 0, ...seq]);
            const captured = [];
            const ctx = makeMockCtx();
            Object.defineProperty(ctx, "font", { set: (v) => captured.push(v), get: () => "" });
            assert.equal(canvasHost.playNx2dStream(ctx, pkt), true);
            assert.ok(captured[0] && captured[0].includes("\ufffd"), "NX2D strict UTF-8 failed for " + [...seq]);
            totalCases += 2;
        }
        for (let i = 0; i < 500; i += 1) {
            const len = rng() % 32;
            const seq = new Uint8Array(len);
            for (let j = 0; j < len; j += 1) seq[j] = rng() & 0xff;
            const s = wasmHost.utf8Decode(seq);
            assert.equal(typeof s, "string");
            totalCases += 1;
        }
    }

    console.log("PASS: wasm_host_boundary_fuzz (" + totalCases + " cases, seed=0x" + SEED.toString(16) + ")");
}

runFuzz().catch((err) => {
    console.error("FAIL:", err);
    process.exit(1);
});
