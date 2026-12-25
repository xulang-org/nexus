(function () {
"use strict";
const _canvasModule = typeof require === "function"
    ? require("./canvas")
    : (typeof globalThis !== "undefined" && globalThis.NexusWebGL ? globalThis.NexusWebGL : {});

const MAX_FRAME_BYTES = _canvasModule.MAX_FRAME_BYTES ?? (12 + 20 * 65532);
const MAX_MODEL_BYTES = _canvasModule.MAX_MODEL_BYTES ?? (20 + 24 * 65532 + 256 * 256 * 4);
const CAMERA_BYTES = _canvasModule.CAMERA_BYTES ?? 68;
const ENVELOPE_HEADER_BYTES = 16;
const ENVELOPE_MAGIC = 0x3145584e; // "NXE1"
const DEFAULT_MAX_STATE_BYTES = 524288;
const DEFAULT_MAX_HOST_BYTES = 131072;
const HARD_MAX_STATE_BYTES = 4194304;
const HARD_MAX_HOST_BYTES = 1048576;
const MAX_STATE_BYTES = DEFAULT_MAX_STATE_BYTES;
const MAX_HOST_BYTES = DEFAULT_MAX_HOST_BYTES;
const MAX_SAVE_BYTES = 262144;
const MAX_RAW_CALL_BYTES = 16777216;
const MAX_HOST_JSON_DEPTH = 32;
const MAX_HOST_JSON_NODES = 4096;
const AUX_PACKET_INIT_BYTES = 65536;
const AUX_PACKET_SHRINK_THRESHOLD = 262144;
let _lastActiveSession = null;

function utf8Encode(text) {
    const str = String(text || "");
    const out = [];
    for (let i = 0; i < str.length; i += 1) {
        let code = str.charCodeAt(i);
        if (code < 0x80) {
            out.push(code);
        } else if (code < 0x800) {
            out.push(0xc0 | (code >> 6), 0x80 | (code & 0x3f));
        } else if (code >= 0xd800 && code <= 0xdbff && i + 1 < str.length) {
            const next = str.charCodeAt(i + 1);
            if (next >= 0xdc00 && next <= 0xdfff) {
                code = 0x10000 + ((code - 0xd800) << 10) + (next - 0xdc00);
                i += 1;
                out.push(
                    0xf0 | (code >> 18),
                    0x80 | ((code >> 12) & 0x3f),
                    0x80 | ((code >> 6) & 0x3f),
                    0x80 | (code & 0x3f)
                );
            } else {
                out.push(0xef, 0xbf, 0xbd);
            }
        } else {
            out.push(0xe0 | (code >> 12), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
        }
    }
    return new Uint8Array(out);
}

function utf8Decode(bytes) {
    if (!bytes || bytes.byteLength === 0) return "";
    let out = "";
    let i = 0;
    const len = bytes.byteLength;
    while (i < len) {
        const b0 = bytes[i];
        if (b0 < 0x80) {
            out += String.fromCharCode(b0);
            i += 1;
        } else if (b0 >= 0xc2 && b0 <= 0xdf && i + 1 < len) {
            const b1 = bytes[i + 1];
            if ((b1 & 0xc0) === 0x80) {
                const code = ((b0 & 0x1f) << 6) | (b1 & 0x3f);
                out += String.fromCharCode(code);
                i += 2;
            } else {
                out += "\ufffd";
                i += 1;
            }
        } else if (b0 >= 0xe0 && b0 <= 0xef && i + 2 < len) {
            const b1 = bytes[i + 1];
            const b2 = bytes[i + 2];
            if ((b1 & 0xc0) === 0x80 && (b2 & 0xc0) === 0x80) {
                const code = ((b0 & 0x0f) << 12) | ((b1 & 0x3f) << 6) | (b2 & 0x3f);
                if (code >= 0x800 && (code < 0xd800 || code > 0xdfff)) {
                    out += String.fromCharCode(code);
                    i += 3;
                } else {
                    out += "\ufffd";
                    i += 1;
                }
            } else {
                out += "\ufffd";
                i += 1;
            }
        } else if (b0 >= 0xf0 && b0 <= 0xf4 && i + 3 < len) {
            const b1 = bytes[i + 1];
            const b2 = bytes[i + 2];
            const b3 = bytes[i + 3];
            if ((b1 & 0xc0) === 0x80 && (b2 & 0xc0) === 0x80 && (b3 & 0xc0) === 0x80) {
                let cp = ((b0 & 0x07) << 18) | ((b1 & 0x3f) << 12) |
                    ((b2 & 0x3f) << 6) | (b3 & 0x3f);
                if (cp >= 0x10000 && cp <= 0x10ffff) {
                    cp -= 0x10000;
                    out += String.fromCharCode(0xd800 + (cp >> 10), 0xdc00 + (cp & 0x3ff));
                    i += 4;
                } else {
                    out += "\ufffd";
                    i += 1;
                }
            } else {
                out += "\ufffd";
                i += 1;
            }
        } else {
            out += "\ufffd";
            i += 1;
        }
    }
    return out;
}

function validateHostJson(val) {
    const stack = [{ v: val, depth: 0 }];
    let nodes = 0;
    while (stack.length > 0) {
        const cur = stack.pop();
        nodes += 1;
        if (nodes > MAX_HOST_JSON_NODES) {
            throw new Error("Nexus 宿主指令 JSON 节点数超限");
        }
        if (cur.depth > MAX_HOST_JSON_DEPTH) {
            throw new Error("Nexus 宿主指令 JSON 嵌套深度超限");
        }
        const v = cur.v;
        if (v !== null && typeof v === "object") {
            if (Array.isArray(v)) {
                for (let i = 0; i < v.length; i += 1) {
                    stack.push({ v: v[i], depth: cur.depth + 1 });
                }
            } else {
                const keys = Object.keys(v);
                for (let i = 0; i < keys.length; i += 1) {
                    const k = keys[i];
                    if (k === "__proto__" || k === "constructor" || k === "prototype") {
                        throw new Error("Nexus 宿主指令 JSON 包含禁用键: " + k);
                    }
                    nodes += 1;
                    if (nodes > MAX_HOST_JSON_NODES) {
                        throw new Error("Nexus 宿主指令 JSON 节点数超限");
                    }
                    stack.push({ v: v[k], depth: cur.depth + 1 });
                }
            }
        }
    }
}

function _clampBudget(raw, fallback, hardCap) {
    if (typeof raw !== "number" || !Number.isFinite(raw) || raw <= 0) return fallback;
    const v = Math.floor(raw);
    return v > hardCap ? hardCap : v;
}

function parseEnvelope(packet, limits) {
    const maxState = limits ? _clampBudget(limits.maxStateBytes, DEFAULT_MAX_STATE_BYTES, HARD_MAX_STATE_BYTES) : DEFAULT_MAX_STATE_BYTES;
    const maxFrame = limits ? _clampBudget(limits.maxFrameBytes, MAX_FRAME_BYTES, 16777216) : MAX_FRAME_BYTES;
    const maxHost = limits ? _clampBudget(limits.maxHostBytes, DEFAULT_MAX_HOST_BYTES, HARD_MAX_HOST_BYTES) : DEFAULT_MAX_HOST_BYTES;
    if (!packet || packet.byteLength < ENVELOPE_HEADER_BYTES) {
        throw new Error("Nexus NXE1 封包长度无效");
    }
    const header = new DataView(packet.buffer, packet.byteOffset, ENVELOPE_HEADER_BYTES);
    if (header.getUint32(0, true) !== ENVELOPE_MAGIC) {
        throw new Error("Nexus NXE1 封包魔数无效");
    }
    const stateLen = header.getUint32(4, true);
    const frameLen = header.getUint32(8, true);
    const hostLen = header.getUint32(12, true);
    if (stateLen > maxState || frameLen > maxFrame || hostLen > maxHost ||
        ENVELOPE_HEADER_BYTES + stateLen + frameLen + hostLen !== packet.byteLength) {
        throw new Error("Nexus NXE1 封包段长度越界");
    }
    const stateStart = ENVELOPE_HEADER_BYTES;
    const frameStart = stateStart + stateLen;
    const hostStart = frameStart + frameLen;
    return {
        state: packet.subarray(stateStart, frameStart),
        frame: packet.subarray(frameStart, hostStart),
        host: packet.subarray(hostStart, hostStart + hostLen),
    };
}

// Xu's wasm32-wasi module declares the Preview 1 imports up front. This host
// supplies the packaged GLB on stdin, packet output and no arguments/environment. Other services
// return ENOSYS so programs cannot mistake an unavailable service for success.
const UNSUPPORTED = [
    "clock_time_get", "fd_close", "fd_seek", "fd_filestat_get",
    "fd_readdir", "fd_prestat_get", "fd_prestat_dir_name", "path_create_directory",
    "path_filestat_get", "path_open", "path_readlink", "path_remove_directory",
    "path_rename", "path_symlink", "path_unlink_file", "poll_oneoff", "random_get",
    "sched_yield", "fd_fdstat_get",
];

function fits(buffer, offset, size, align) {
    if (!buffer || !Number.isInteger(offset) || !Number.isInteger(size)) return false;
    if (offset < 0 || size < 0 || offset > 0xffffffff || size > 0xffffffff) return false;
    if (offset > buffer.byteLength - size) return false;
    if (align && align > 1 && (offset & (align - 1)) !== 0) return false;
    return true;
}

function loadGame(instantiate, source, modelBytes) {
    if (modelBytes === undefined) modelBytes = null;
    return Promise.resolve().then(function () {
    let memory = null;
    let cachedBuffer = null;
    let cachedView = null;
    let cachedBytes = null;

    function syncMemory() {
        const buffer = memory && memory.buffer;
        if (!buffer || typeof buffer.byteLength !== "number") {
            throw new Error("Nexus Wasm 线性内存无效");
        }
        if (buffer !== cachedBuffer) {
            let view;
            let bytes;
            try {
                view = new DataView(buffer);
                bytes = new Uint8Array(buffer);
            } catch (_e) {
                throw new Error("Nexus Wasm 线性内存无效");
            }
            cachedBuffer = buffer;
            cachedView = view;
            cachedBytes = bytes;
        }
        return cachedBuffer;
    }

    let input = modelBytes === null ? null : new Uint8Array(modelBytes);
    if (input && (input.byteLength < 1 || input.byteLength > 524288)) {
        throw new Error("Nexus GLB 大小超出范围");
    }
    let inputOffset = 0;
    let packet = new Uint8Array(input ? MAX_MODEL_BYTES : MAX_FRAME_BYTES);
    let length = 0;
    let diagnostic = "";
    let destroyed = false;

    function zeroSizes(count, size) {
        const buffer = syncMemory();
        if (!fits(buffer, count, 4, 4) || !fits(buffer, size, 4, 4)) return 21;
        cachedView.setUint32(count, 0, true);
        cachedView.setUint32(size, 0, true);
        return 0;
    }

    function zeroPtrs(ptrs, buf) {
        const buffer = syncMemory();
        if (!fits(buffer, ptrs, 0, 4) || !fits(buffer, buf, 0, 1)) return 21;
        return 0;
    }

    const wasi = {
        args_get: zeroPtrs,
        environ_get: zeroPtrs,
        args_sizes_get: zeroSizes,
        environ_sizes_get: zeroSizes,
        proc_exit(status) {
            if (status !== 0) throw new Error(diagnostic.trim() || "Xu 退出（" + status + "）");
        },
        fd_read(fd, iovs, count, result) {
            if (fd !== 0 || !input) return 8;
            const buffer = syncMemory();
            if (!fits(buffer, result, 4, 4) || !Number.isInteger(count) || count < 0 || count > 16 ||
                !fits(buffer, iovs, count * 8, 4)) return 21;
            const view = cachedView;
            for (let i = 0; i < count; i += 1) {
                if (!fits(buffer, view.getUint32(iovs + i * 8, true), view.getUint32(iovs + i * 8 + 4, true))) return 21;
            }
            const start = inputOffset;
            for (let i = 0; i < count && inputOffset < input.length; i += 1) {
                const ptr = view.getUint32(iovs + i * 8, true);
                const size = Math.min(view.getUint32(iovs + i * 8 + 4, true), input.length - inputOffset);
                if (size > 0) {
                    cachedBytes.set(input.subarray(inputOffset, inputOffset + size), ptr);
                    inputOffset += size;
                }
            }
            view.setUint32(result, inputOffset - start, true);
            return 0;
        },
        fd_write(fd, iovs, count, result) {
            if (fd !== 1 && fd !== 2) return 8; // EBADF
            const buffer = syncMemory();
            if (!fits(buffer, result, 4, 4) || !Number.isInteger(count) || count < 0 || count > 16 ||
                !fits(buffer, iovs, count * 8, 4)) return 21; // EFAULT
            const view = cachedView;
            let totalWritten = 0;
            for (let i = 0; i < count; i += 1) {
                const ptr = view.getUint32(iovs + i * 8, true);
                const size = view.getUint32(iovs + i * 8 + 4, true);
                if (!fits(buffer, ptr, size)) return 21;
                if (totalWritten > 0xffffffff - size) return 21;
                totalWritten += size;
            }
            if (fd === 1 && (!packet || totalWritten > packet.byteLength - length)) {
                throw new Error("Nexus WebGL 帧超出缓冲区");
            }
            for (let i = 0; i < count; i += 1) {
                const ptr = view.getUint32(iovs + i * 8, true);
                const size = view.getUint32(iovs + i * 8 + 4, true);
                if (fd === 1) {
                    if (size > 0) {
                        packet.set(cachedBytes.subarray(ptr, ptr + size), length);
                        length += size;
                    }
                } else {
                    for (let at = 0; at < size && diagnostic.length < 1024; at += 1) {
                        diagnostic += String.fromCharCode(cachedBytes[ptr + at]);
                    }
                }
            }
            view.setUint32(result, totalWritten, true);
            return 0;
        },
    };
    for (const name of UNSUPPORTED) wasi[name] = () => 52; // ENOSYS

    return Promise.resolve(instantiate(source, { wasi_snapshot_preview1: wasi })).then(function (_instRes) {
    const instance = (_instRes && _instRes.instance) ? _instRes.instance : _instRes;
    const api = instance.exports;
    memory = api.memory;
    syncMemory();
    api._start();

    let model = null;
    if (input) {
        if (typeof api.nexus_load_model !== "function" || api.nexus_load_model(input.length) !== 0 ||
            inputOffset !== input.length || length === 0) {
            throw new Error(diagnostic.trim() || "Xu 无法加载 GLB");
        }
        model = packet.slice(0, length);
        input = null;
        packet = new Uint8Array(CAMERA_BYTES);
        length = 0;
    }

    return {
        model,
        memoryBytes: () => (memory ? memory.buffer.byteLength : 0),
        packetBytes: () => length,
        isDestroyed: () => destroyed,
        reset() {
            if (destroyed) throw new Error("Nexus Wasm 实例已销毁");
            length = 0;
            diagnostic = "";
            return api.nexus_reset();
        },
        advance(state, x, y, delta) {
            if (destroyed) throw new Error("Nexus Wasm 实例已销毁");
            length = 0;
            diagnostic = "";
            const next = api.nexus_frame(state, x, y, delta);
            if (next < 0 || length === 0 || length > packet.byteLength) {
                throw new Error(diagnostic.trim() || "Xu 未生成 WebGL 帧");
            }
            return { state: next, packet: packet.subarray(0, length) };
        },
        destroy() {
            destroyed = true;
            input = null;
            packet = null;
            model = null;
            memory = null;
            cachedBuffer = null;
            cachedView = null;
            cachedBytes = null;
            length = 0;
            diagnostic = "";
        },
    };
    });
    });
}

function _createSessionHarness(options) {
    const opts = options || {};
    let memory = null;
    let cachedBuffer = null;
    let cachedView = null;
    let cachedBytes = null;

    function syncMemory() {
        const buffer = memory && memory.buffer;
        if (!buffer || typeof buffer.byteLength !== "number") {
            throw new Error("Nexus Wasm 线性内存无效");
        }
        if (buffer !== cachedBuffer) {
            let view;
            let bytes;
            try {
                view = new DataView(buffer);
                bytes = new Uint8Array(buffer);
            } catch (_e) {
                throw new Error("Nexus Wasm 线性内存无效");
            }
            cachedBuffer = buffer;
            cachedView = view;
            cachedBytes = bytes;
        }
        return cachedBuffer;
    }

    const maxStateBytes = _clampBudget(opts.maxStateBytes, DEFAULT_MAX_STATE_BYTES, HARD_MAX_STATE_BYTES);
    const maxHostBytes = _clampBudget(opts.maxHostBytes, DEFAULT_MAX_HOST_BYTES, HARD_MAX_HOST_BYTES);
    const maxFrameBytes = _clampBudget(opts.maxFrameBytes, MAX_FRAME_BYTES, 16777216);
    const envelopeLimits = { maxStateBytes: maxStateBytes, maxFrameBytes: maxFrameBytes, maxHostBytes: maxHostBytes };
    const maxOut = opts.maxOutputBytes || (ENVELOPE_HEADER_BYTES + maxStateBytes + maxFrameBytes + maxHostBytes);
    const initStateCap = Math.min(65536, maxStateBytes);
    let packet = new Uint8Array(maxOut);
    let stateBuf = new Uint8Array(initStateCap);
    let stateLen = 0;
    let stdinScratch = new Uint8Array(initStateCap + 16384);
    let auxPacket = new Uint8Array(AUX_PACKET_INIT_BYTES);
    let auxLength = 0;
    let inRawCall = false;
    let inputView = null;
    let inputOffset = 0;
    let length = 0;
    let diagnostic = "";
    let destroyed = false;

    function zeroSizes(count, size) {
        const buffer = syncMemory();
        if (!fits(buffer, count, 4, 4) || !fits(buffer, size, 4, 4)) return 21;
        cachedView.setUint32(count, 0, true);
        cachedView.setUint32(size, 0, true);
        return 0;
    }

    function zeroPtrs(ptrs, buf) {
        const buffer = syncMemory();
        if (!fits(buffer, ptrs, 0, 4) || !fits(buffer, buf, 0, 1)) return 21;
        return 0;
    }

    const wasi = {
        args_get: zeroPtrs,
        environ_get: zeroPtrs,
        args_sizes_get: zeroSizes,
        environ_sizes_get: zeroSizes,
        proc_exit(status) {
            if (status !== 0) throw new Error(diagnostic.trim() || "Xu 退出（" + status + "）");
        },
        fd_read(fd, iovs, count, result) {
            if (fd !== 0 || !inputView) return 8;
            const buffer = syncMemory();
            if (!fits(buffer, result, 4, 4) || !Number.isInteger(count) || count < 0 || count > 16 ||
                !fits(buffer, iovs, count * 8, 4)) return 21;
            const view = cachedView;
            for (let i = 0; i < count; i += 1) {
                if (!fits(buffer, view.getUint32(iovs + i * 8, true), view.getUint32(iovs + i * 8 + 4, true))) return 21;
            }
            const start = inputOffset;
            for (let i = 0; i < count && inputOffset < inputView.length; i += 1) {
                const ptr = view.getUint32(iovs + i * 8, true);
                const size = Math.min(view.getUint32(iovs + i * 8 + 4, true), inputView.length - inputOffset);
                if (size > 0) {
                    cachedBytes.set(inputView.subarray(inputOffset, inputOffset + size), ptr);
                    inputOffset += size;
                }
            }
            view.setUint32(result, inputOffset - start, true);
            return 0;
        },
        fd_write(fd, iovs, count, result) {
            if (fd !== 1 && fd !== 2) return 8;
            const buffer = syncMemory();
            if (!fits(buffer, result, 4, 4) || !Number.isInteger(count) || count < 0 || count > 16 ||
                !fits(buffer, iovs, count * 8, 4)) return 21;
            const view = cachedView;
            let totalWritten = 0;
            for (let i = 0; i < count; i += 1) {
                const ptr = view.getUint32(iovs + i * 8, true);
                const size = view.getUint32(iovs + i * 8 + 4, true);
                if (!fits(buffer, ptr, size)) return 21;
                if (totalWritten > 0xffffffff - size) return 21;
                totalWritten += size;
            }
            if (fd === 1) {
                if (inRawCall) {
                    if (!auxPacket || totalWritten > MAX_RAW_CALL_BYTES - auxLength) {
                        throw new Error("Nexus 会话输出超出缓冲区");
                    }
                    if (totalWritten > auxPacket.byteLength - auxLength) {
                        const neededOut = auxLength + totalWritten;
                        let grownCap = auxPacket.byteLength * 2;
                        if (grownCap < neededOut) grownCap = neededOut;
                        if (grownCap > MAX_RAW_CALL_BYTES) grownCap = MAX_RAW_CALL_BYTES;
                        const grown = new Uint8Array(grownCap);
                        if (auxLength > 0) grown.set(auxPacket.subarray(0, auxLength), 0);
                        auxPacket = grown;
                    }
                } else {
                    if (!packet || totalWritten > packet.byteLength - length) {
                        throw new Error("Nexus 会话输出超出缓冲区");
                    }
                }
            }
            for (let i = 0; i < count; i += 1) {
                const ptr = view.getUint32(iovs + i * 8, true);
                const size = view.getUint32(iovs + i * 8 + 4, true);
                if (fd === 1) {
                    if (inRawCall) {
                        if (size > 0) {
                            auxPacket.set(cachedBytes.subarray(ptr, ptr + size), auxLength);
                            auxLength += size;
                        }
                    } else if (size > 0) {
                        packet.set(cachedBytes.subarray(ptr, ptr + size), length);
                        length += size;
                    }
                } else {
                    for (let at = 0; at < size && diagnostic.length < 1024; at += 1) {
                        diagnostic += String.fromCharCode(cachedBytes[ptr + at]);
                    }
                }
            }
            view.setUint32(result, totalWritten, true);
            return 0;
        },
    };
    for (const name of UNSUPPORTED) wasi[name] = () => 52;

    let api = null;

    function consumeEnvelope(rc) {
        if (rc < 0 || length === 0) {
            throw new Error(diagnostic.trim() || "Xu 会话调用失败（" + rc + "）");
        }
        const env = parseEnvelope(packet.subarray(0, length), envelopeLimits);
        if (env.state.byteLength > stateBuf.byteLength) {
            stateBuf = new Uint8Array(env.state.byteLength);
        }
        stateBuf.set(env.state);
        stateLen = env.state.byteLength;
        const hostText = utf8Decode(env.host);
        let host = null;
        if (hostText.length > 0) {
            try {
                host = JSON.parse(hostText);
            } catch (err) {
                throw new Error("Nexus 宿主指令 JSON 解析失败: " + err.message);
            }
            validateHostJson(host);
        }
        return { frame: env.frame, hostText, host };
    }

    function takeAuxResult(rc) {
        if (auxPacket.byteLength > AUX_PACKET_SHRINK_THRESHOLD) {
            const out = auxPacket.slice(0, auxLength);
            auxPacket = new Uint8Array(AUX_PACKET_INIT_BYTES);
            auxLength = 0;
            return { rc: rc, bytes: out };
        }
        return { rc: rc, bytes: auxPacket.subarray(0, auxLength) };
    }

    const sessionObj = {
        memoryBytes: () => (memory ? memory.buffer.byteLength : 0),
        hasExport: (name) => Boolean(!destroyed && api && typeof api[name] === "function"),
        callWithState(exportName, args) {
            if (destroyed) throw new Error("Nexus Wasm 会话已销毁");
            if (stateLen <= 0) return null;
            const fn = api && api[exportName];
            if (typeof fn !== "function") return null;
            inputView = stateBuf.subarray(0, stateLen);
            inputOffset = 0;
            auxLength = 0;
            diagnostic = "";
            inRawCall = true;
            let rc = -1;
            try {
                const a = args || [];
                if (a.length === 0) rc = fn(stateLen);
                else if (a.length === 1) rc = fn(stateLen, a[0] | 0);
                else if (a.length === 2) rc = fn(stateLen, a[0] | 0, a[1] | 0);
                else if (a.length === 3) rc = fn(stateLen, a[0] | 0, a[1] | 0, a[2] | 0);
                else if (a.length === 4) rc = fn(stateLen, a[0] | 0, a[1] | 0, a[2] | 0, a[3] | 0);
                else if (a.length === 5) rc = fn(stateLen, a[0] | 0, a[1] | 0, a[2] | 0, a[3] | 0, a[4] | 0);
                else if (a.length === 6) rc = fn(stateLen, a[0] | 0, a[1] | 0, a[2] | 0, a[3] | 0, a[4] | 0, a[5] | 0);
                else rc = fn.apply(null, [stateLen].concat(a));
            } finally {
                inRawCall = false;
                inputView = null;
            }
            if (rc < 0) {
                throw new Error(diagnostic.trim() || ("Xu 状态扩展调用失败: " + exportName));
            }
            return takeAuxResult(rc);
        },
        callRaw(exportName, args, stdinBytes) {
            if (destroyed) throw new Error("Nexus Wasm 会话已销毁");
            const fn = api && api[exportName];
            if (typeof fn !== "function") return null;
            if (stdinBytes && stdinBytes.byteLength > 0) {
                inputView = stdinBytes instanceof Uint8Array ? stdinBytes : new Uint8Array(stdinBytes);
            } else {
                inputView = null;
            }
            inputOffset = 0;
            auxLength = 0;
            diagnostic = "";
            inRawCall = true;
            let rc = -1;
            try {
                const a = args || [];
                if (a.length === 0) rc = fn();
                else if (a.length === 1) rc = fn(a[0] | 0);
                else if (a.length === 2) rc = fn(a[0] | 0, a[1] | 0);
                else if (a.length === 3) rc = fn(a[0] | 0, a[1] | 0, a[2] | 0);
                else if (a.length === 4) rc = fn(a[0] | 0, a[1] | 0, a[2] | 0, a[3] | 0);
                else if (a.length === 5) rc = fn(a[0] | 0, a[1] | 0, a[2] | 0, a[3] | 0, a[4] | 0);
                else if (a.length === 6) rc = fn(a[0] | 0, a[1] | 0, a[2] | 0, a[3] | 0, a[4] | 0, a[5] | 0);
                else rc = fn.apply(null, a);
            } finally {
                inRawCall = false;
                inputView = null;
            }
            if (rc < 0) {
                throw new Error(diagnostic.trim() || ("Xu 扩展调用失败: " + exportName));
            }
            return takeAuxResult(rc);
        },
        stateBytes: () => stateLen,
        packetBytes: () => length,
        isDestroyed: () => destroyed,
        init(seed = 1, width = 360, height = 640) {
            if (destroyed) throw new Error("Nexus Wasm 会话已销毁");
            inputView = null;
            inputOffset = 0;
            length = 0;
            diagnostic = "";
            const rc = api.nexus_session_init(seed | 0, width | 0, height | 0);
            return consumeEnvelope(rc);
        },
        step(evKind = 0, p0 = 0, p1 = 0, p2 = 0, deltaUs = 16667) {
            if (destroyed) throw new Error("Nexus Wasm 会话已销毁");
            inputView = stateBuf.subarray(0, stateLen);
            inputOffset = 0;
            length = 0;
            diagnostic = "";
            const rc = api.nexus_session_step(stateLen, evKind | 0, p0 | 0, p1 | 0, p2 | 0, deltaUs | 0);
            return consumeEnvelope(rc);
        },
        loadSave(saveData) {
            if (destroyed) throw new Error("Nexus Wasm 会话已销毁");
            if (typeof api.nexus_session_load !== "function") {
                throw new Error("当前模块未导出 nexus_session_load");
            }
            const saveBytes = typeof saveData === "string" ? utf8Encode(saveData) : new Uint8Array(saveData || 0);
            if (saveBytes.byteLength > MAX_SAVE_BYTES) {
                throw new Error("Nexus 存档数据超出上限");
            }
            const needed = stateLen + saveBytes.byteLength;
            if (needed > stdinScratch.byteLength) {
                stdinScratch = new Uint8Array(needed);
            }
            if (stateLen > 0) stdinScratch.set(stateBuf.subarray(0, stateLen), 0);
            if (saveBytes.byteLength > 0) stdinScratch.set(saveBytes, stateLen);
            inputView = stdinScratch.subarray(0, needed);
            inputOffset = 0;
            length = 0;
            diagnostic = "";
            const rc = api.nexus_session_load(stateLen, saveBytes.byteLength);
            return consumeEnvelope(rc);
        },
        destroy() {
            destroyed = true;
            packet = null;
            stateBuf = null;
            stdinScratch = null;
            auxPacket = null;
            auxLength = 0;
            inputView = null;
            memory = null;
            cachedBuffer = null;
            cachedView = null;
            cachedBytes = null;
            stateLen = 0;
            length = 0;
            diagnostic = "";
            if (_lastActiveSession === sessionObj) _lastActiveSession = null;
        },
    };
    return {
        wasi: wasi,
        bindInstance: function (inst) {
            api = inst.exports;
            memory = api.memory;
            syncMemory();
            api._start();
            _lastActiveSession = sessionObj;
            return sessionObj;
        },
    };
}

const _syncSessionCache = {};
function getOrLoadSyncSession(hintDir) {
    if (_lastActiveSession && !_lastActiveSession.isDestroyed() && !hintDir) {
        return _lastActiveSession;
    }
    const isNode = typeof process !== "undefined" && Boolean(process.versions && process.versions.node);
    if (!isNode || typeof require !== "function" || typeof WebAssembly === "undefined") {
        return _lastActiveSession;
    }
    try {
        const nodeReq = (typeof module !== "undefined" && module && typeof module.require === "function")
            ? module.require.bind(module)
            : require;
        const fs = nodeReq("node:" + "fs");
        const path = nodeReq("node:" + "path");
        const baseDir = hintDir ? String(hintDir) : __dirname;
        const dirs = [
            baseDir,
            path.resolve(baseDir, ".."),
            path.resolve(baseDir, "..", "dist", "web"),
        ];
        let wasmPath = "";
        for (let di = 0; di < dirs.length && !wasmPath; di += 1) {
            const d = dirs[di];
            if (!fs.existsSync(d)) continue;
            const entries = fs.readdirSync(d).sort();
            for (let ei = 0; ei < entries.length; ei += 1) {
                const nm = entries[ei];
                if (/^game(?:\.[0-9a-f]+)?\.wasm(?:\.br)?$/.test(nm)) {
                    wasmPath = path.join(d, nm);
                    break;
                }
            }
        }
        if (!wasmPath) return _lastActiveSession;
        if (_syncSessionCache[wasmPath] && !_syncSessionCache[wasmPath].isDestroyed()) {
            return _syncSessionCache[wasmPath];
        }
        let raw = fs.readFileSync(wasmPath);
        if (wasmPath.slice(-3) === ".br") {
            const zlib = nodeReq("node:" + "zlib");
            raw = zlib.brotliDecompressSync(raw);
        }
        const prevActive = _lastActiveSession;
        const harness = _createSessionHarness({});
        const mod = new WebAssembly.Module(raw);
        const inst = new WebAssembly.Instance(mod, { wasi_snapshot_preview1: harness.wasi });
        const sess = harness.bindInstance(inst);
        if (prevActive && !prevActive.isDestroyed()) {
            _lastActiveSession = prevActive;
        }
        _syncSessionCache[wasmPath] = sess;
        return sess;
    } catch (_err) {
        return _lastActiveSession;
    }
}

function loadSession(instantiate, source, options) {
    const opts = options || {};
    return Promise.resolve().then(function () {
        const harness = _createSessionHarness(opts);
        return Promise.resolve(instantiate(source, { wasi_snapshot_preview1: harness.wasi })).then(function (_instRes) {
            const instance = (_instRes && _instRes.instance) ? _instRes.instance : _instRes;
            return harness.bindInstance(instance);
        });
    });
}

const exported = {
    loadGame: loadGame,
    loadSession: loadSession,
    parseEnvelope: parseEnvelope,
    utf8Encode: utf8Encode,
    utf8Decode: utf8Decode,
    ENVELOPE_HEADER_BYTES: ENVELOPE_HEADER_BYTES,
    ENVELOPE_MAGIC: ENVELOPE_MAGIC,
    MAX_STATE_BYTES: DEFAULT_MAX_STATE_BYTES,
    MAX_HOST_BYTES: DEFAULT_MAX_HOST_BYTES,
    getActiveSession: function () { return _lastActiveSession; },
    getOrLoadSyncSession: getOrLoadSyncSession,
};

if (typeof globalThis !== "undefined") {
    globalThis.NexusWebGL = Object.assign(globalThis.NexusWebGL || {}, exported);
}
if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
}
})();
