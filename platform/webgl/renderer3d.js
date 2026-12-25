(function () {
"use strict";

var NX3D_MAGIC = 0x4433584e; // "NX3D" LE
var NXS3_MAGIC = 0x3353584e; // "NXS3" LE
var NXH1_MAGIC = 0x3148584e; // "NXH1" LE
var NX3D_VERSION = 1;
var NX3D_BASE_HEADER_BYTES = 144;
var NX3D_INSTANCE_BYTES = 56;
var NX3D_MAX_CUSTOM_FLOATS = 32;
var NX3D_MAX_MESH_ID = 4095;
var NX3D_MAX_INSTANCES = 16384;
var NX3D_FLAG_MESHES = 1;
var NX3D_FLAG_POINT_LIGHT = 2;
var NX3D_FLAG_SHADOWS = 4;
var NX3D_FLAG_CLEAR_COLOR = 8;
var DEFAULT_MAX_PIXELS = 1296000;

function toUint8View(input) {
    if (!input) return null;
    if (input instanceof Uint8Array) return input;
    if (ArrayBuffer.isView(input)) {
        return new Uint8Array(input.buffer, input.byteOffset, input.byteLength);
    }
    if (typeof ArrayBuffer !== "undefined" && input instanceof ArrayBuffer) {
        return new Uint8Array(input);
    }
    if (typeof input.byteLength === "number" && typeof input.slice === "function") {
        try { return new Uint8Array(input); } catch (_e) { return null; }
    }
    return null;
}

function readMat4(view, off) {
    var out = new Float32Array(16);
    for (var i = 0; i < 16; i += 1) {
        out[i] = view.getFloat32(off + i * 4, true);
    }
    return out;
}

function parseNx3dFrame(input) {
    var bytes = toUint8View(input);
    if (!bytes || bytes.byteLength < NX3D_BASE_HEADER_BYTES) {
        throw new Error("Nexus NX3D: frame shorter than base header");
    }
    var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    if (view.getUint32(0, true) !== NX3D_MAGIC) {
        throw new Error("Nexus NX3D: invalid magic header");
    }
    var version = view.getUint16(4, true);
    if (version !== NX3D_VERSION) {
        throw new Error("Nexus NX3D: unsupported protocol version " + version);
    }
    var headerBytes = view.getUint16(6, true);
    var flags = view.getUint32(8, true);
    var opaqueCount = view.getUint32(12, true);
    var transCount = view.getUint32(16, true);
    var customCount = view.getUint16(136, true);
    if (customCount > NX3D_MAX_CUSTOM_FLOATS) {
        throw new Error("Nexus NX3D: custom float count exceeds budget");
    }
    if (headerBytes < NX3D_BASE_HEADER_BYTES + customCount * 4 || headerBytes > bytes.byteLength) {
        throw new Error("Nexus NX3D: invalid header size");
    }
    if (opaqueCount > NX3D_MAX_INSTANCES || transCount > NX3D_MAX_INSTANCES ||
        opaqueCount + transCount > NX3D_MAX_INSTANCES) {
        throw new Error("Nexus NX3D: instance count exceeds budget");
    }

    var viewProj = readMat4(view, 20);
    var eye = [view.getFloat32(84, true), view.getFloat32(88, true), view.getFloat32(92, true)];
    var sceneTime = view.getFloat32(96, true);
    var fxPulse = view.getFloat32(100, true);
    var lightPos = [view.getFloat32(104, true), view.getFloat32(108, true), view.getFloat32(112, true)];
    var lightCol = [
        view.getFloat32(116, true),
        view.getFloat32(120, true),
        view.getFloat32(124, true),
        view.getFloat32(128, true),
    ];
    var clearRgba = [
        bytes[132] / 255,
        bytes[133] / 255,
        bytes[134] / 255,
        bytes[135] / 255,
    ];
    var ambientIntensity = view.getFloat32(140, true);
    var customFloats = new Float32Array(customCount);
    for (var ci = 0; ci < customCount; ci += 1) {
        customFloats[ci] = view.getFloat32(144 + ci * 4, true);
    }

    var off = headerBytes;
    var meshes = [];
    if ((flags & NX3D_FLAG_MESHES) !== 0) {
        if (off + 4 > bytes.byteLength) throw new Error("Nexus NX3D: truncated mesh count");
        var meshCount = view.getUint32(off, true);
        off += 4;
        if (meshCount > NX3D_MAX_MESH_ID + 1) throw new Error("Nexus NX3D: mesh count exceeds budget");
        for (var mi = 0; mi < meshCount; mi += 1) {
            if (off + 20 > bytes.byteLength) throw new Error("Nexus NX3D: truncated mesh header");
            var meshId = view.getUint32(off, true);
            var vfmt = view.getUint32(off + 4, true);
            var vc = view.getUint32(off + 8, true);
            var ic = view.getUint32(off + 12, true);
            var posScale = view.getFloat32(off + 16, true);
            off += 20;
            if (meshId > NX3D_MAX_MESH_ID) throw new Error("Nexus NX3D: meshId out of range");
            if (vfmt !== 0 && vfmt !== 1) throw new Error("Nexus NX3D: unsupported vertex format " + vfmt);
            if (!Number.isFinite(posScale) || posScale <= 0) posScale = 2048.0;
            var stride = vfmt === 1 ? 20 : 16;
            var vBytesLen = vc * stride;
            var iBytesLen = ic * 2;
            var padLen = (ic & 1) !== 0 ? 2 : 0;
            if (off > bytes.byteLength - vBytesLen) throw new Error("Nexus NX3D: truncated vertex buffer");
            var vertexBytes = bytes.subarray(off, off + vBytesLen);
            off += vBytesLen;
            if (off > bytes.byteLength - (iBytesLen + padLen)) throw new Error("Nexus NX3D: truncated index buffer");
            var indexBytes = bytes.subarray(off, off + iBytesLen);
            off += iBytesLen + padLen;
            meshes.push({
                archId: meshId,
                vfmt: vfmt,
                vc: vc,
                ic: ic,
                posScale: posScale,
                vertexBytes: vertexBytes,
                indexBytes: indexBytes,
            });
        }
    }

    var instBytesTotal = (opaqueCount + transCount) * NX3D_INSTANCE_BYTES;
    if (off + instBytesTotal > bytes.byteLength) {
        throw new Error("Nexus NX3D: truncated instance payload");
    }
    var opaqueOffset = off;
    var transOffset = opaqueOffset + opaqueCount * NX3D_INSTANCE_BYTES;

    return {
        protocol: "NX3D",
        version: version,
        flags: flags,
        opaqueCount: opaqueCount,
        transCount: transCount,
        viewProj: viewProj,
        eye: eye,
        sceneTime: sceneTime,
        fxPulse: fxPulse,
        lightPos: lightPos,
        lightCol: lightCol,
        clearRgba: clearRgba,
        ambientIntensity: ambientIntensity,
        customFloats: customFloats,
        meshes: meshes,
        opaqueOffset: opaqueOffset,
        transOffset: transOffset,
        instanceBytes: NX3D_INSTANCE_BYTES,
        bytes: bytes,
        view: view,
    };
}

function parseNxs3Frame(input, headerBytesOverride) {
    var bytes = toUint8View(input);
    var headerBytes = headerBytesOverride || 104;
    if (!bytes || bytes.byteLength < headerBytes) {
        throw new Error("Nexus NXS3: frame shorter than header (" + headerBytes + ")");
    }
    var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    if (view.getUint32(0, true) !== NXS3_MAGIC) {
        throw new Error("Nexus NXS3: invalid magic header");
    }
    var flags = view.getUint32(4, true);
    var opaqueCount = view.getUint32(8, true);
    var transCount = view.getUint32(12, true);
    var viewProj = readMat4(view, 16);
    var eye = [view.getFloat32(80, true), view.getFloat32(84, true), view.getFloat32(88, true)];
    var night = headerBytes >= 104 ? view.getFloat32(92, true) : 0.0;
    var sceneTime = headerBytes >= 104 ? view.getFloat32(96, true) : 0.0;
    var fxPulse = headerBytes >= 104 ? view.getFloat32(100, true) : 0.0;
    var lightPos = headerBytes >= 132
        ? [view.getFloat32(104, true), view.getFloat32(108, true), view.getFloat32(112, true)]
        : [0, 2, 0];
    var lightCol = headerBytes >= 132
        ? [view.getFloat32(116, true), view.getFloat32(120, true), view.getFloat32(124, true), view.getFloat32(128, true)]
        : [1, 1, 1, 0];

    var off = headerBytes;
    var meshes = [];
    if ((flags & 1) !== 0) {
        if (off + 4 > bytes.byteLength) throw new Error("Nexus NXS3: truncated mesh count");
        var meshCount = view.getUint32(off, true);
        off += 4;
        for (var mi = 0; mi < meshCount; mi += 1) {
            if (off + 8 > bytes.byteLength) throw new Error("Nexus NXS3: truncated mesh header");
            var vc = view.getUint32(off, true);
            var ic = view.getUint32(off + 4, true);
            off += 8;
            var vBytesLen = vc * 16;
            var iBytesLen = ic * 2;
            var padLen = (ic & 1) !== 0 ? 2 : 0;
            if (off > bytes.byteLength - vBytesLen) throw new Error("Nexus NXS3: truncated vertex buffer");
            var vertexBytes = bytes.subarray(off, off + vBytesLen);
            off += vBytesLen;
            if (off > bytes.byteLength - (iBytesLen + padLen)) throw new Error("Nexus NXS3: truncated index buffer");
            var indexBytes = bytes.subarray(off, off + iBytesLen);
            off += iBytesLen + padLen;
            meshes.push({
                archId: mi,
                vfmt: 0,
                vc: vc,
                ic: ic,
                posScale: 2048.0,
                vertexBytes: vertexBytes,
                indexBytes: indexBytes,
            });
        }
    }

    var instBytesTotal = (opaqueCount + transCount) * NX3D_INSTANCE_BYTES;
    if (off + instBytesTotal > bytes.byteLength) {
        throw new Error("Nexus NXS3: truncated instance payload");
    }
    var customFloats = new Float32Array(1);
    customFloats[0] = night;

    return {
        protocol: "NXS3",
        version: 0,
        flags: flags,
        opaqueCount: opaqueCount,
        transCount: transCount,
        viewProj: viewProj,
        eye: eye,
        sceneTime: sceneTime,
        fxPulse: fxPulse,
        lightPos: lightPos,
        lightCol: lightCol,
        clearRgba: [0.06, 0.08, 0.12, 1.0],
        ambientIntensity: 1.0,
        customFloats: customFloats,
        meshes: meshes,
        opaqueOffset: off,
        transOffset: off + opaqueCount * NX3D_INSTANCE_BYTES,
        instanceBytes: NX3D_INSTANCE_BYTES,
        bytes: bytes,
        view: view,
    };
}

function parseNxh1Pack(input) {
    var bytes = toUint8View(input);
    if (!bytes || bytes.byteLength < 8) {
        throw new Error("Nexus NXH1: pack shorter than header");
    }
    var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    if (view.getUint32(0, true) !== NXH1_MAGIC) {
        throw new Error("Nexus NXH1: invalid magic header");
    }
    var meshCount = view.getUint32(4, true);
    var off = 8;
    var meshes = [];
    for (var i = 0; i < meshCount; i += 1) {
        if (off + 12 > bytes.byteLength) throw new Error("Nexus NXH1: truncated mesh header");
        var archId = view.getUint32(off, true);
        var vc = view.getUint32(off + 4, true);
        var ic = view.getUint32(off + 8, true);
        off += 12;
        var vBytesLen = vc * 20;
        var iBytesLen = ic * 2;
        var padLen = (ic & 1) !== 0 ? 2 : 0;
        if (off > bytes.byteLength - vBytesLen) throw new Error("Nexus NXH1: truncated vertex buffer");
        var vertexBytes = bytes.subarray(off, off + vBytesLen);
        off += vBytesLen;
        if (off > bytes.byteLength - (iBytesLen + padLen)) throw new Error("Nexus NXH1: truncated index buffer");
        var indexBytes = bytes.subarray(off, off + iBytesLen);
        off += iBytesLen + padLen;
        meshes.push({
            archId: archId,
            vfmt: 1,
            vc: vc,
            ic: ic,
            posScale: 2048.0,
            vertexBytes: vertexBytes,
            indexBytes: indexBytes,
        });
    }
    return { meshCount: meshCount, meshes: meshes };
}

function _norm3(v) {
    var len = Math.hypot(v[0], v[1], v[2]);
    if (len < 1e-6) return [0.4209, 0.7296, 0.5391];
    return [v[0] / len, v[1] / len, v[2] / len];
}

function _cross3(a, b) {
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
}

function _buildKeySpaceGlsl(dirArr, centerArr, extArr) {
    var d = _norm3(dirArr || [0.4209, 0.7296, 0.5391]);
    var ref = Math.abs(d[1]) > 0.98 ? [1, 0, 0] : [0, 1, 0];
    var r = _norm3(_cross3(ref, d));
    var c = centerArr || [0.0, 0.55, 0.0];
    var e = extArr || [2.45, 2.45, 2.45];
    if (typeof e === "number") e = [e, e, e];
    return (
        "const vec3 LIGHT_L1 = vec3(" + d[0].toFixed(5) + "," + d[1].toFixed(5) + "," + d[2].toFixed(5) + ");\n" +
        "vec3 keyClip(vec3 p) {\n" +
        "    vec3 d = p - vec3(" + c[0].toFixed(4) + "," + c[1].toFixed(4) + "," + c[2].toFixed(4) + ");\n" +
        "    vec3 right = vec3(" + r[0].toFixed(5) + "," + r[1].toFixed(5) + "," + r[2].toFixed(5) + ");\n" +
        "    vec3 up = cross(LIGHT_L1, right);\n" +
        "    return vec3(dot(d, right) / " + e[0].toFixed(4) + ", dot(d, up) / " + e[1].toFixed(4) + ", -dot(d, LIGHT_L1) / " + e[2].toFixed(4) + ");\n" +
        "}\n"
    );
}

var DEFAULT_SHADOW_FS = [
    "precision mediump float;",
    "void main() {",
    "    float z = gl_FragCoord.z * 255.0;",
    "    gl_FragColor = vec4(floor(z) / 255.0, fract(z), 0.0, 1.0);",
    "}",
].join("\n");

var DEFAULT_BG_VS = [
    "attribute vec2 a_pos;",
    "varying vec2 v_uv;",
    "void main() {",
    "    v_uv = a_pos * 0.5 + 0.5;",
    "    gl_Position = vec4(a_pos, 0.0, 1.0);",
    "}",
].join("\n");

var DEFAULT_BG_FS = [
    "precision mediump float;",
    "uniform float u_time;",
    "uniform float u_pulse;",
    "uniform vec4 u_clearColor;",
    "varying vec2 v_uv;",
    "void main() {",
    "    float y = clamp(v_uv.y, 0.0, 1.0);",
    "    vec3 baseCol = u_clearColor.rgb;",
    "    vec3 topCol = baseCol * 0.72;",
    "    vec3 midCol = mix(baseCol, vec3(0.28, 0.34, 0.46), 0.35);",
    "    vec3 col = mix(baseCol, midCol, smoothstep(0.1, 0.6, y));",
    "    col = mix(col, topCol, smoothstep(0.6, 1.0, y));",
    "    float vig = 1.0 - smoothstep(0.35, 0.95, length(v_uv - vec2(0.5))) * 0.25;",
    "    col *= vig;",
    "    col += vec3(0.22, 0.36, 0.52) * u_pulse * 0.12;",
    "    gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);",
    "}",
].join("\n");

var DEFAULT_OBJ_VS = [
    "attribute vec3 a_pos;",
    "attribute vec3 a_nrm;",
    "attribute vec4 a_col;",
    "attribute vec2 a_uv;",
    "uniform mat4 u_vp;",
    "uniform vec3 u_instPos;",
    "uniform vec4 u_instRot;",
    "uniform vec3 u_instScale;",
    "uniform vec4 u_instColor;",
    "uniform float u_posScaleInv;",
    "varying vec3 v_worldPos;",
    "varying vec3 v_localPos;",
    "varying vec3 v_localNormal;",
    "varying vec3 v_nrm;",
    "varying vec4 v_col;",
    "varying vec2 v_uv;",
    "vec3 quatRotate(vec4 q, vec3 v) {",
    "    vec3 t = 2.0 * cross(q.xyz, v);",
    "    return v + q.w * t + cross(q.xyz, t);",
    "}",
    "void main() {",
    "    vec3 lp = a_pos * u_posScaleInv;",
    "    vec3 scaled = lp * u_instScale;",
    "    vec3 rotated = quatRotate(u_instRot, scaled);",
    "    vec3 worldPos = rotated + u_instPos;",
    "    vec3 invScale = 1.0 / max(abs(u_instScale), vec3(0.001));",
    "    vec3 wn = normalize(quatRotate(u_instRot, a_nrm * invScale));",
    "    v_worldPos = worldPos;",
    "    v_localPos = lp;",
    "    v_localNormal = normalize(a_nrm);",
    "    v_nrm = wn;",
    "    v_col = a_col * u_instColor;",
    "    v_uv = a_uv;",
    "    gl_Position = u_vp * vec4(worldPos, 1.0);",
    "}",
].join("\n");

var DEFAULT_OBJ_FS_BODY = [
    "precision mediump float;",
    "uniform sampler2D u_shadow;",
    "uniform float u_shadowTexel;",
    "uniform float u_shadowsEnabled;",
    "uniform vec3 u_eye;",
    "uniform float u_time;",
    "uniform float u_ambient;",
    "uniform float u_matKind;",
    "uniform float u_param;",
    "uniform vec3 u_flashPos;",
    "uniform vec4 u_flashCol;",
    "varying vec3 v_worldPos;",
    "varying vec3 v_localPos;",
    "varying vec3 v_localNormal;",
    "varying vec3 v_nrm;",
    "varying vec4 v_col;",
    "varying vec2 v_uv;",
    "float sampleShadow(vec3 worldPos) {",
    "    if (u_shadowsEnabled < 0.5) return 1.0;",
    "    vec3 sc = keyClip(worldPos) * 0.5 + 0.5;",
    "    if (sc.x < 0.02 || sc.x > 0.98 || sc.y < 0.02 || sc.y > 0.98 || sc.z > 0.99) return 1.0;",
    "    float ref = sc.z - 0.006;",
    "    float lit = 0.0;",
    "    for (int ix = -1; ix <= 1; ix++) {",
    "        for (int iy = -1; iy <= 1; iy++) {",
    "            vec2 s = texture2D(u_shadow, sc.xy + vec2(float(ix), float(iy)) * u_shadowTexel).rg;",
    "            float d = s.r + s.g / 255.0;",
    "            lit += (ref <= d ? 1.0 : 0.35);",
    "        }",
    "    }",
    "    return lit / 9.0;",
    "}",
    "vec3 acesFilm(vec3 x) {",
    "    return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0);",
    "}",
    "void main() {",
    "    if (u_matKind > 4.5 && u_matKind < 5.5) {",
    "        float d = length(v_localPos.xz);",
    "        float a = (1.0 - smoothstep(0.18, 0.50, d)) * v_col.a;",
    "        gl_FragColor = vec4(v_col.rgb, a);",
    "        return;",
    "    }",
    "    if (u_matKind > 2.5 && u_matKind < 3.5) {",
    "        vec3 em = v_col.rgb * (1.15 + max(0.0, u_param) * 0.6);",
    "        gl_FragColor = vec4(acesFilm(em), v_col.a);",
    "        return;",
    "    }",
    "    vec3 N = normalize(v_nrm);",
    "    vec3 V = normalize(u_eye - v_worldPos);",
    "    vec3 L = normalize(LIGHT_L1);",
    "    vec3 H = normalize(L + V);",
    "    float ndl = max(dot(N, L), 0.0);",
    "    float ndv = max(dot(N, V), 0.0);",
    "    float ndh = max(dot(N, H), 0.0);",
    "    float sh = sampleShadow(v_worldPos);",
    "    vec3 albedo = pow(max(v_col.rgb, vec3(0.001)), vec3(2.2));",
    "    float rough = u_matKind > 0.5 && u_matKind < 1.5 ? 0.24 : (u_matKind > 1.5 && u_matKind < 2.5 ? 0.30 : 0.62);",
    "    float shininess = mix(128.0, 16.0, rough);",
    "    float specScale = u_matKind > 0.5 && u_matKind < 1.5 ? 1.15 : (u_matKind > 1.5 && u_matKind < 2.5 ? 0.62 : 0.16);",
    "    vec3 specCol = mix(vec3(0.04), albedo, u_matKind > 0.5 && u_matKind < 1.5 ? 0.85 : 0.0);",
    "    vec3 lit = albedo * (0.28 * u_ambient + 0.85 * ndl * sh);",
    "    lit += specCol * pow(ndh, shininess) * specScale * sh * ndl;",
    "    if (u_flashCol.w > 0.001) {",
    "        vec3 toF = u_flashPos - v_worldPos;",
    "        float fd = length(toF);",
    "        float att = u_flashCol.w / (1.0 + fd * fd * 0.18);",
    "        lit += albedo * max(dot(N, toF / max(fd, 0.001)), 0.0) * u_flashCol.rgb * att;",
    "    }",
    "    float rim = pow(1.0 - ndv, 3.0);",
    "    lit += albedo * rim * 0.24;",
    "    float alpha = v_col.a;",
    "    if (u_matKind > 3.5 && u_matKind < 4.5) {",
    "        alpha = clamp(v_col.a + rim * 0.45, 0.08, 0.92);",
    "        lit += vec3(0.65, 0.78, 1.0) * pow(ndh, 64.0) * 0.65;",
    "    }",
    "    gl_FragColor = vec4(pow(acesFilm(lit), vec3(1.0 / 2.2)), alpha);",
    "}",
].join("\n");

var OVERLAY_VS = [
    "attribute vec2 a_pos;",
    "varying vec2 v_uv;",
    "void main() {",
    "    v_uv = vec2(a_pos.x * 0.5 + 0.5, 0.5 - a_pos.y * 0.5);",
    "    gl_Position = vec4(a_pos, 0.0, 1.0);",
    "}",
].join("\n");

var OVERLAY_FS = [
    "precision mediump float;",
    "uniform sampler2D u_tex;",
    "varying vec2 v_uv;",
    "void main() {",
    "    gl_FragColor = texture2D(u_tex, v_uv);",
    "}",
].join("\n");

function _compileShader(gl, type, src) {
    var sh = gl.createShader(type);
    if (!sh) throw new Error("NexusRenderer3D: unable to allocate shader");
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
        var info = gl.getShaderInfoLog(sh) || "compile error";
        gl.deleteShader(sh);
        throw new Error("NexusRenderer3D shader compile failed: " + info);
    }
    return sh;
}

function _linkProgram(gl, vsSrc, fsSrc, attribs) {
    var prog = gl.createProgram();
    if (!prog) throw new Error("NexusRenderer3D: unable to allocate program");
    var vs = null;
    var fs = null;
    try {
        vs = _compileShader(gl, gl.VERTEX_SHADER, vsSrc);
        fs = _compileShader(gl, gl.FRAGMENT_SHADER, fsSrc);
        gl.attachShader(prog, vs);
        gl.attachShader(prog, fs);
        if (attribs) {
            for (var i = 0; i < attribs.length; i += 1) {
                gl.bindAttribLocation(prog, attribs[i][0], attribs[i][1]);
            }
        }
        gl.linkProgram(prog);
        if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
            throw new Error("NexusRenderer3D program link failed: " + (gl.getProgramInfoLog(prog) || ""));
        }
        return prog;
    } catch (err) {
        gl.deleteProgram(prog);
        throw err;
    } finally {
        if (vs) gl.deleteShader(vs);
        if (fs) gl.deleteShader(fs);
    }
}

function _getUniforms(gl, prog, names) {
    var map = {};
    for (var i = 0; i < names.length; i += 1) {
        map[names[i]] = gl.getUniformLocation(prog, names[i]);
    }
    return map;
}

function _applyTextureParams(gl, opts) {
    var wrap = (opts && opts.repeat) ? gl.REPEAT : gl.CLAMP_TO_EDGE;
    var filter = (opts && opts.nearest) ? gl.NEAREST : gl.LINEAR;
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrap);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, wrap);
}

function NexusRenderer3D(canvas, options) {
    this.canvas = canvas;
    this.opts = options || {};
    this.shadowSize = this.opts.shadowSize || 512;
    this.shadowsEnabled = this.opts.shadowsEnabled !== false;
    this.maxPixels = this.opts.maxPixels || DEFAULT_MAX_PIXELS;
    this.legacyNxs3HeaderBytes = this.opts.legacyNxs3HeaderBytes || 104;
    this.resolutionScale = 1.0;
    this.shadowInterval = 1;
    this._frameIdx = 0;
    this._contextLost = false;
    this._extraState = null;
    this._meshSlots = Object.create(null);
    this._texSlots = Object.create(null);
    this._overlaySource = null;
    this._overlayDirty = false;
    this._overlayTex = null;
    this._quadVbo = null;
    this._shadowFbo = null;
    this._shadowTex = null;
    this._shadowDepth = null;
    this._lastW = 0;
    this._lastH = 0;
    this._lastDpr = 1;
    this._lastViewProj = null;

    var ctxOpts = this.opts.contextAttributes || { alpha: false, antialias: true, depth: true, stencil: false };
    var gl = null;
    try {
        gl = canvas.getContext("webgl", ctxOpts) || canvas.getContext("experimental-webgl", ctxOpts);
    } catch (_e) {
        gl = null;
    }
    if (!gl) {
        throw new Error("NexusRenderer3D: WebGL 1 context unavailable");
    }
    this.gl = gl;
    this._initGl();
}

NexusRenderer3D.prototype._initGl = function () {
    var gl = this.gl;
    var keySpace = _buildKeySpaceGlsl(this.opts.keyLightDir, this.opts.keyLightCenter, this.opts.keyLightExtent);

    var shadowVs = [
        "attribute vec3 a_pos;",
        "uniform vec3 u_instPos;",
        "uniform vec4 u_instRot;",
        "uniform vec3 u_instScale;",
        "uniform float u_posScaleInv;",
        keySpace,
        "vec3 quatRotate(vec4 q, vec3 v) {",
        "    vec3 t = 2.0 * cross(q.xyz, v);",
        "    return v + q.w * t + cross(q.xyz, t);",
        "}",
        "void main() {",
        "    vec3 lp = a_pos * u_posScaleInv;",
        "    vec3 wp = quatRotate(u_instRot, lp * u_instScale) + u_instPos;",
        "    gl_Position = vec4(keyClip(wp), 1.0);",
        "}",
    ].join("\n");

    this._shadowProg = _linkProgram(gl, shadowVs, DEFAULT_SHADOW_FS, [[0, "a_pos"]]);
    this._shadowU = _getUniforms(gl, this._shadowProg, ["u_instPos", "u_instRot", "u_instScale", "u_posScaleInv"]);

    var bgFs = this.opts.backdropFS || DEFAULT_BG_FS;
    var bgVs = this.opts.backdropVS || DEFAULT_BG_VS;
    this._bgProg = _linkProgram(gl, bgVs, bgFs, [[0, "a_pos"]]);
    this._bgU = _getUniforms(gl, this._bgProg, ["u_time", "u_pulse", "u_clearColor", "u_night"]);

    var rawObjFs = this.opts.objectFS || DEFAULT_OBJ_FS_BODY;
    var objFs = rawObjFs.indexOf("keyClip(") >= 0 ? rawObjFs : rawObjFs.replace(/precision\s+\w+\s+float\s*;/, function (m) {
        return m + "\n" + keySpace;
    });
    if (objFs === rawObjFs && rawObjFs.indexOf("keyClip(") < 0) {
        objFs = keySpace + "\n" + rawObjFs;
    }
    var objVs = this.opts.objectVS || DEFAULT_OBJ_VS;
    this._objProg = _linkProgram(gl, objVs, objFs, [
        [0, "a_pos"], [1, "a_nrm"], [2, "a_col"], [3, "a_uv"],
    ]);
    this._objU = _getUniforms(gl, this._objProg, [
        "u_vp", "u_instPos", "u_instRot", "u_instScale", "u_instColor", "u_posScaleInv",
        "u_shadow", "u_shadowTexel", "u_shadowsEnabled", "u_eye", "u_time", "u_pulse",
        "u_ambient", "u_matKind", "u_param", "u_flashPos", "u_flashCol", "u_night",
        "u_clearColor",
    ]);

    this._ovProg = _linkProgram(gl, OVERLAY_VS, OVERLAY_FS, [[0, "a_pos"]]);
    this._ovU = _getUniforms(gl, this._ovProg, ["u_tex"]);

    // Fullscreen triangle-strip / 2-tri quad
    this._quadVbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this._quadVbo);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, -1, 1, 1, -1, 1]), gl.STATIC_DRAW);

    // Shadow FBO
    var sz = this.shadowSize;
    this._shadowTex = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, this._shadowTex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, sz, sz, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);

    this._shadowDepth = gl.createRenderbuffer();
    gl.bindRenderbuffer(gl.RENDERBUFFER, this._shadowDepth);
    gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, sz, sz);

    this._shadowFbo = gl.createFramebuffer();
    gl.bindFramebuffer(gl.FRAMEBUFFER, this._shadowFbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, this._shadowTex, 0);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, this._shadowDepth);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);

    // Re-upload cached texture slots if context was restored
    var unitKeys = Object.keys(this._texSlots);
    for (var i = 0; i < unitKeys.length; i += 1) {
        var entry = this._texSlots[unitKeys[i]];
        entry.tex = null;
        entry.dirty = true;
    }
    this._overlayTex = null;
    if (this._overlaySource) this._overlayDirty = true;
};

NexusRenderer3D.prototype.setExtraState = function (obj) {
    this._extraState = obj || null;
};

NexusRenderer3D.prototype.setTextureSlot = function (unitIndex, source, opts) {
    if (!Number.isInteger(unitIndex) || unitIndex < 1 || unitIndex > 7) {
        throw new Error("NexusRenderer3D: texture unit must be in 1..7");
    }
    var prev = this._texSlots[unitIndex];
    if (!source) {
        if (prev && prev.tex && this.gl) {
            try { this.gl.deleteTexture(prev.tex); } catch (_e) {}
        }
        delete this._texSlots[unitIndex];
        return;
    }
    this._texSlots[unitIndex] = {
        unit: unitIndex,
        source: source,
        opts: opts || {},
        tex: prev ? prev.tex : null,
        dirty: true,
    };
};

NexusRenderer3D.prototype.setOverlay = function (source) {
    this._overlaySource = source || null;
    this._overlayDirty = Boolean(source);
};

NexusRenderer3D.prototype.markOverlayDirty = function () {
    this._overlayDirty = true;
};

NexusRenderer3D.prototype.uploadOverlay = function () {
    var gl = this.gl;
    if (!this._overlaySource || !gl || this._contextLost) return;
    if (!this._overlayTex) {
        this._overlayTex = gl.createTexture();
    }
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this._overlayTex);
    gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, this._overlaySource);
    _applyTextureParams(gl, { linear: true, clamp: true });
    this._overlayDirty = false;
};

NexusRenderer3D.prototype.setPerfBudget = function (budget) {
    if (!budget || typeof budget !== "object") return;
    if (typeof budget.resolutionScale === "number" && Number.isFinite(budget.resolutionScale)) {
        this.resolutionScale = Math.max(0.5, Math.min(1.0, budget.resolutionScale));
        if (this._lastW > 0 && this._lastH > 0) {
            this.resize(this._lastW, this._lastH, this._lastDpr);
        }
    }
    if (typeof budget.shadowInterval === "number" && Number.isFinite(budget.shadowInterval)) {
        this.shadowInterval = Math.max(1, Math.min(8, Math.round(budget.shadowInterval)));
    }
    if (typeof budget.shadowsEnabled === "boolean") {
        this.shadowsEnabled = budget.shadowsEnabled;
    }
};

NexusRenderer3D.prototype.resize = function (width, height, dpr) {
    if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) {
        return false;
    }
    this._lastW = width;
    this._lastH = height;
    this._lastDpr = Number.isFinite(dpr) && dpr > 0 ? dpr : 1;
    var scaledDpr = this._lastDpr * this.resolutionScale;
    var maxRatio = Math.min(scaledDpr, 4096 / Math.max(width, height), Math.sqrt(this.maxPixels / (width * height)));
    var pw = Math.max(1, Math.floor(width * maxRatio));
    var ph = Math.max(1, Math.floor(height * maxRatio));
    if (this.canvas.width !== pw) this.canvas.width = pw;
    if (this.canvas.height !== ph) this.canvas.height = ph;
    return true;
};

NexusRenderer3D.prototype._disposeMeshSlot = function (slot) {
    if (!slot || !this.gl) return;
    try { if (slot.vbo) this.gl.deleteBuffer(slot.vbo); } catch (_e) {}
    try { if (slot.ibo) this.gl.deleteBuffer(slot.ibo); } catch (_e) {}
};

NexusRenderer3D.prototype._disposeMeshes = function (keepHero) {
    var keys = Object.keys(this._meshSlots);
    for (var i = 0; i < keys.length; i += 1) {
        var slot = this._meshSlots[keys[i]];
        if (keepHero && slot && slot.isHero) continue;
        this._disposeMeshSlot(slot);
        delete this._meshSlots[keys[i]];
    }
};

NexusRenderer3D.prototype._uploadMeshEntry = function (entry, isHero) {
    var gl = this.gl;
    var prev = this._meshSlots[entry.archId];
    if (prev && prev.isHero && !isHero) {
        return; // Preserve hero mesh packs across inline NX3D mesh refreshes
    }
    if (prev) this._disposeMeshSlot(prev);
    var vbo = gl.createBuffer();
    var ibo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
    gl.bufferData(gl.ARRAY_BUFFER, entry.vertexBytes, gl.STATIC_DRAW);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ibo);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, entry.indexBytes, gl.STATIC_DRAW);
    this._meshSlots[entry.archId] = {
        archId: entry.archId,
        vbo: vbo,
        ibo: ibo,
        ic: entry.ic,
        vfmt: entry.vfmt,
        stride: entry.vfmt === 1 ? 20 : 16,
        posScaleInv: 1.0 / (entry.posScale || 2048.0),
        isHero: Boolean(isHero),
    };
};

NexusRenderer3D.prototype.loadHeroMeshPack = function (buffer) {
    var pack = parseNxh1Pack(buffer);
    for (var i = 0; i < pack.meshes.length; i += 1) {
        this._uploadMeshEntry(pack.meshes[i], true);
    }
    return pack.meshCount;
};

NexusRenderer3D.prototype._syncTextureSlots = function (gl) {
    var keys = Object.keys(this._texSlots);
    for (var i = 0; i < keys.length; i += 1) {
        var entry = this._texSlots[keys[i]];
        gl.activeTexture(gl.TEXTURE0 + entry.unit);
        if (!entry.tex) {
            entry.tex = gl.createTexture();
            entry.dirty = true;
        }
        gl.bindTexture(gl.TEXTURE_2D, entry.tex);
        if (entry.dirty && entry.source) {
            gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, Boolean(entry.opts.premultiplyAlpha));
            gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, Boolean(entry.opts.flipY));
            if (entry.opts.width && entry.opts.height) {
                gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, entry.opts.width, entry.opts.height, 0, gl.RGBA, gl.UNSIGNED_BYTE, entry.source);
            } else {
                gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, entry.source);
            }
            _applyTextureParams(gl, entry.opts);
            entry.dirty = false;
        }
    }
};

NexusRenderer3D.prototype._bindMeshAttribs = function (gl, slot, withAll) {
    gl.bindBuffer(gl.ARRAY_BUFFER, slot.vbo);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, slot.ibo);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.SHORT, false, slot.stride, 0);
    if (withAll) {
        gl.enableVertexAttribArray(1);
        gl.vertexAttribPointer(1, 3, gl.SHORT, true, slot.stride, 6);
        if (slot.vfmt === 1) {
            gl.enableVertexAttribArray(3);
            gl.vertexAttribPointer(3, 2, gl.UNSIGNED_SHORT, true, slot.stride, 12);
            gl.enableVertexAttribArray(2);
            gl.vertexAttribPointer(2, 4, gl.UNSIGNED_BYTE, true, slot.stride, 16);
        } else {
            gl.disableVertexAttribArray(3);
            if (typeof gl.vertexAttrib2f === "function") gl.vertexAttrib2f(3, 0.0, 0.0);
            gl.enableVertexAttribArray(2);
            gl.vertexAttribPointer(2, 4, gl.UNSIGNED_BYTE, true, slot.stride, 12);
        }
    } else {
        gl.disableVertexAttribArray(1);
        gl.disableVertexAttribArray(2);
        gl.disableVertexAttribArray(3);
    }
};

NexusRenderer3D.prototype._decodeInstMeta = function (meta, isNx3d) {
    if (isNx3d) {
        return {
            archId: meta & 0xfff,
            matKind: (meta >>> 12) & 0xff,
            extraFlags: (meta >>> 20) & 0xfff,
        };
    }
    return {
        archId: meta & 0xff,
        matKind: (meta >>> 8) & 0xff,
        extraFlags: (meta >>> 16) & 0xffff,
    };
};

NexusRenderer3D.prototype._drawInstanceSlice = function (gl, frame, startOff, count, shadowPass) {
    var view = frame.view;
    var isNx3d = frame.protocol === "NX3D";
    var u = shadowPass ? this._shadowU : this._objU;
    var boundArch = -1;
    var off = startOff;
    var bytes = frame.bytes;

    for (var i = 0; i < count; i += 1) {
        var meta = view.getUint32(off, true);
        var info = this._decodeInstMeta(meta, isNx3d);
        if (shadowPass && (info.matKind === 4 || info.matKind === 5 || info.matKind === 3)) {
            off += NX3D_INSTANCE_BYTES;
            continue;
        }
        var slot = this._meshSlots[info.archId];
        if (!slot) {
            off += NX3D_INSTANCE_BYTES;
            continue;
        }
        if (boundArch !== info.archId) {
            this._bindMeshAttribs(gl, slot, !shadowPass);
            if (u.u_posScaleInv) gl.uniform1f(u.u_posScaleInv, slot.posScaleInv);
            boundArch = info.archId;
        }
        gl.uniform3f(u.u_instPos, view.getFloat32(off + 4, true), view.getFloat32(off + 8, true), view.getFloat32(off + 12, true));
        gl.uniform4f(u.u_instRot, view.getFloat32(off + 16, true), view.getFloat32(off + 20, true), view.getFloat32(off + 24, true), view.getFloat32(off + 28, true));
        gl.uniform3f(u.u_instScale, view.getFloat32(off + 32, true), view.getFloat32(off + 36, true), view.getFloat32(off + 40, true));
        if (!shadowPass) {
            var r = bytes[off + 44] / 255.0;
            var g = bytes[off + 45] / 255.0;
            var b = bytes[off + 46] / 255.0;
            var a = bytes[off + 47] / 255.0;
            var param = view.getFloat32(off + 52, true);
            if (u.u_instColor) gl.uniform4f(u.u_instColor, r, g, b, a);
            if (u.u_matKind) gl.uniform1f(u.u_matKind, info.matKind);
            if (u.u_param) gl.uniform1f(u.u_param, param);
        }
        gl.drawElements(gl.TRIANGLES, slot.ic, gl.UNSIGNED_SHORT, 0);
        off += NX3D_INSTANCE_BYTES;
    }
};

NexusRenderer3D.prototype.draw = function (input) {
    if (this._contextLost) return false;
    var bytes = toUint8View(input);
    if (!bytes || bytes.byteLength < 16) {
        throw new Error("NexusRenderer3D: invalid frame buffer");
    }
    var view0 = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    var magic = view0.getUint32(0, true);
    var frame;
    if (magic === NX3D_MAGIC) {
        frame = parseNx3dFrame(bytes);
    } else if (magic === NXS3_MAGIC) {
        frame = parseNxs3Frame(bytes, this.legacyNxs3HeaderBytes);
    } else {
        throw new Error("NexusRenderer3D: unknown frame magic " + String(magic));
    }

    var gl = this.gl;
    if (frame.meshes.length > 0) {
        this._disposeMeshes(true);
        for (var mi = 0; mi < frame.meshes.length; mi += 1) {
            this._uploadMeshEntry(frame.meshes[mi], false);
        }
    }

    this._frameIdx += 1;
    var nightVal = frame.customFloats.length > 0 ? frame.customFloats[0] : 0.0;
    var runShadows = this.shadowsEnabled && (frame.flags & NX3D_FLAG_SHADOWS) !== 0 &&
        (this._frameIdx % this.shadowInterval === 0 || this._frameIdx === 1);

    // 1. Shadow pass
    if (runShadows && this._shadowFbo) {
        gl.bindFramebuffer(gl.FRAMEBUFFER, this._shadowFbo);
        gl.viewport(0, 0, this.shadowSize, this.shadowSize);
        gl.colorMask(true, true, true, true);
        gl.depthMask(true);
        gl.clearColor(1.0, 1.0, 1.0, 1.0);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        gl.enable(gl.DEPTH_TEST);
        gl.disable(gl.BLEND);
        gl.useProgram(this._shadowProg);
        this._drawInstanceSlice(gl, frame, frame.opaqueOffset, frame.opaqueCount, true);
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    }

    // 2. Main viewport & backdrop
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    gl.clearColor(frame.clearRgba[0], frame.clearRgba[1], frame.clearRgba[2], frame.clearRgba[3]);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

    gl.disable(gl.DEPTH_TEST);
    gl.depthMask(false);
    gl.disable(gl.BLEND);
    gl.useProgram(this._bgProg);
    if (this._bgU.u_time) gl.uniform1f(this._bgU.u_time, frame.sceneTime);
    if (this._bgU.u_pulse) gl.uniform1f(this._bgU.u_pulse, frame.fxPulse);
    if (this._bgU.u_night) gl.uniform1f(this._bgU.u_night, nightVal);
    if (this._bgU.u_clearColor) gl.uniform4f(this._bgU.u_clearColor, frame.clearRgba[0], frame.clearRgba[1], frame.clearRgba[2], frame.clearRgba[3]);
    if (typeof this.opts.extraUniforms === "function") {
        this.opts.extraUniforms(gl, this._bgProg, frame, this._extraState, "backdrop");
    }
    gl.bindBuffer(gl.ARRAY_BUFFER, this._quadVbo);
    gl.disableVertexAttribArray(1);
    gl.disableVertexAttribArray(2);
    gl.disableVertexAttribArray(3);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 8, 0);
    gl.drawArrays(gl.TRIANGLES, 0, 6);

    // 3. Opaque & transparent 3D passes
    gl.enable(gl.DEPTH_TEST);
    gl.depthMask(true);
    gl.useProgram(this._objProg);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this._shadowTex);
    this._syncTextureSlots(gl);
    if (this._objU.u_shadow) gl.uniform1i(this._objU.u_shadow, 0);
    if (this._objU.u_shadowTexel) gl.uniform1f(this._objU.u_shadowTexel, 1.0 / this.shadowSize);
    if (this._objU.u_shadowsEnabled) gl.uniform1f(this._objU.u_shadowsEnabled, this.shadowsEnabled ? 1.0 : 0.0);
    if (this._objU.u_vp) gl.uniformMatrix4fv(this._objU.u_vp, false, frame.viewProj);
    if (this._objU.u_eye) gl.uniform3f(this._objU.u_eye, frame.eye[0], frame.eye[1], frame.eye[2]);
    if (this._objU.u_time) gl.uniform1f(this._objU.u_time, frame.sceneTime);
    if (this._objU.u_pulse) gl.uniform1f(this._objU.u_pulse, frame.fxPulse);
    if (this._objU.u_ambient) gl.uniform1f(this._objU.u_ambient, frame.ambientIntensity);
    if (this._objU.u_night) gl.uniform1f(this._objU.u_night, nightVal);
    if (this._objU.u_clearColor) gl.uniform4f(this._objU.u_clearColor, frame.clearRgba[0], frame.clearRgba[1], frame.clearRgba[2], frame.clearRgba[3]);
    if (this._objU.u_flashPos) gl.uniform3f(this._objU.u_flashPos, frame.lightPos[0], frame.lightPos[1], frame.lightPos[2]);
    if (this._objU.u_flashCol) gl.uniform4f(this._objU.u_flashCol, frame.lightCol[0], frame.lightCol[1], frame.lightCol[2], frame.lightCol[3]);
    if (typeof this.opts.extraUniforms === "function") {
        this.opts.extraUniforms(gl, this._objProg, frame, this._extraState, "object");
    }

    this._drawInstanceSlice(gl, frame, frame.opaqueOffset, frame.opaqueCount, false);

    if (frame.transCount > 0) {
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
        gl.depthMask(false);
        this._drawInstanceSlice(gl, frame, frame.transOffset, frame.transCount, false);
        gl.depthMask(true);
        gl.disable(gl.BLEND);
    }

    // 4. Optional 2D HUD overlay quad
    if (this._overlaySource) {
        if (this._overlayDirty || !this._overlayTex) {
            this.uploadOverlay();
        }
        gl.disable(gl.DEPTH_TEST);
        gl.depthMask(false);
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
        gl.useProgram(this._ovProg);
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, this._overlayTex);
        if (this._ovU.u_tex) gl.uniform1i(this._ovU.u_tex, 0);
        gl.bindBuffer(gl.ARRAY_BUFFER, this._quadVbo);
        gl.disableVertexAttribArray(1);
        gl.disableVertexAttribArray(2);
        gl.disableVertexAttribArray(3);
        gl.enableVertexAttribArray(0);
        gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 8, 0);
        gl.drawArrays(gl.TRIANGLES, 0, 6);
        gl.disable(gl.BLEND);
        gl.depthMask(true);
    }
    this._lastViewProj = frame.viewProj;
    return true;
};

NexusRenderer3D.prototype.isContextLost = function () {
    return this._contextLost || (this.gl && typeof this.gl.isContextLost === "function" && this.gl.isContextLost() === true);
};

NexusRenderer3D.prototype.handleContextLost = function () {
    this._contextLost = true;
};

NexusRenderer3D.prototype.handleContextRestored = function () {
    this._contextLost = false;
    this._meshSlots = Object.create(null);
    this._initGl();
};

NexusRenderer3D.prototype.dispose = function () {
    var gl = this.gl;
    if (!gl) return;
    this._disposeMeshes(false);
    var tKeys = Object.keys(this._texSlots);
    for (var i = 0; i < tKeys.length; i += 1) {
        var entry = this._texSlots[tKeys[i]];
        if (entry && entry.tex) {
            try { gl.deleteTexture(entry.tex); } catch (_e) {}
            entry.tex = null;
        }
    }
    try { if (this._overlayTex) gl.deleteTexture(this._overlayTex); } catch (_e) {}
    try { if (this._shadowTex) gl.deleteTexture(this._shadowTex); } catch (_e) {}
    try { if (this._shadowDepth) gl.deleteRenderbuffer(this._shadowDepth); } catch (_e) {}
    try { if (this._shadowFbo) gl.deleteFramebuffer(this._shadowFbo); } catch (_e) {}
    try { if (this._quadVbo) gl.deleteBuffer(this._quadVbo); } catch (_e) {}
    try { if (this._shadowProg) gl.deleteProgram(this._shadowProg); } catch (_e) {}
    try { if (this._bgProg) gl.deleteProgram(this._bgProg); } catch (_e) {}
    try { if (this._objProg) gl.deleteProgram(this._objProg); } catch (_e) {}
    try { if (this._ovProg) gl.deleteProgram(this._ovProg); } catch (_e) {}
    this._overlayTex = null;
    this._shadowTex = null;
    this._shadowDepth = null;
    this._shadowFbo = null;
    this._quadVbo = null;
    this.gl = null;
};

NexusRenderer3D.prototype.close = NexusRenderer3D.prototype.dispose;

// Pure ES2017 CPU reference mirroring DEFAULT_OBJ_FS_BODY for cross-pipeline material parity checks.
function evaluateDefaultMaterialSample(params) {
    var p = params || {};
    var col = p.color || [0.5, 0.5, 0.5];
    var matKind = typeof p.matKind === "number" ? p.matKind : 0;
    var param = typeof p.param === "number" ? p.param : 0.0;
    var ambient = typeof p.ambient === "number" ? p.ambient : 1.0;
    var ndl = typeof p.ndl === "number" ? Math.max(0.0, p.ndl) : 0.7;
    var ndv = typeof p.ndv === "number" ? Math.max(0.0, p.ndv) : 0.8;
    var ndh = typeof p.ndh === "number" ? Math.max(0.0, p.ndh) : 0.75;
    function aces(x) {
        var v = Math.max(0.0, x);
        return Math.min(1.0, Math.max(0.0, (v * (2.51 * v + 0.03)) / (v * (2.43 * v + 0.59) + 0.14)));
    }
    if (matKind > 2.5 && matKind < 3.5) {
        var gain = 1.15 + Math.max(0.0, param) * 0.6;
        return [aces(col[0] * gain), aces(col[1] * gain), aces(col[2] * gain)];
    }
    var albedo = [
        Math.pow(Math.max(col[0], 0.001), 2.2),
        Math.pow(Math.max(col[1], 0.001), 2.2),
        Math.pow(Math.max(col[2], 0.001), 2.2),
    ];
    var isMetal = matKind > 0.5 && matKind < 1.5;
    var isPlastic = matKind > 1.5 && matKind < 2.5;
    var rough = isMetal ? 0.24 : (isPlastic ? 0.30 : 0.62);
    var shininess = 128.0 + (16.0 - 128.0) * rough;
    var specScale = isMetal ? 1.15 : (isPlastic ? 0.62 : 0.16);
    var specMix = isMetal ? 0.85 : 0.0;
    var spec = Math.pow(ndh, shininess) * specScale * ndl;
    var rim = Math.pow(1.0 - ndv, 3.0);
    var out = [0, 0, 0];
    for (var i = 0; i < 3; i += 1) {
        var specCol = 0.04 + (albedo[i] - 0.04) * specMix;
        var lit = albedo[i] * (0.28 * ambient + 0.85 * ndl + rim * 0.24) + specCol * spec;
        out[i] = Math.pow(aces(lit), 1.0 / 2.2);
    }
    return out;
}

var exported = {
    NX3D_MAGIC: NX3D_MAGIC,
    NXS3_MAGIC: NXS3_MAGIC,
    NXH1_MAGIC: NXH1_MAGIC,
    NX3D_VERSION: NX3D_VERSION,
    NX3D_BASE_HEADER_BYTES: NX3D_BASE_HEADER_BYTES,
    NX3D_INSTANCE_BYTES: NX3D_INSTANCE_BYTES,
    NX3D_MAX_CUSTOM_FLOATS: NX3D_MAX_CUSTOM_FLOATS,
    parseNx3dFrame: parseNx3dFrame,
    parseNxs3Frame: parseNxs3Frame,
    parseNxh1Pack: parseNxh1Pack,
    evaluateDefaultMaterialSample: evaluateDefaultMaterialSample,
    NexusRenderer3D: NexusRenderer3D,
};

if (typeof globalThis !== "undefined") {
    globalThis.NexusWebGL = Object.assign(globalThis.NexusWebGL || {}, exported);
}
if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
}
})();
