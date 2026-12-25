(function () {
"use strict";
const HEADER_BYTES = 12;
const HEADER_V2_BYTES = 16;
const VERTEX_BYTES = 20;
const MODEL_HEADER_BYTES = 20;
const MODEL_VERTEX_BYTES = 24;
const MAX_VERTICES = 65532;
const MAX_FRAME_BYTES = HEADER_V2_BYTES + VERTEX_BYTES * MAX_VERTICES;
const MAX_MODEL_BYTES = MODEL_HEADER_BYTES + MODEL_VERTEX_BYTES * MAX_VERTICES + 256 * 256 * 4;
const CAMERA_BYTES = 68;
const MAX_PIXELS = 2097152;

const VERTEX_SHADER = `
attribute vec2 position;
attribute vec2 texcoord;
attribute vec4 color;
uniform vec2 design;
varying vec2 uv;
varying vec4 tint;
void main() {
    vec2 clip = position / design * 2.0 - 1.0;
    gl_Position = vec4(clip.x, -clip.y, 0.0, 1.0);
    uv = texcoord;
    tint = color;
}
`;

const FRAGMENT_SHADER = `
precision mediump float;
uniform sampler2D atlas;
varying vec2 uv;
varying vec4 tint;
void main() {
    gl_FragColor = texture2D(atlas, uv) * tint;
}
`;

const MESH_VERTEX_SHADER = `
attribute vec3 position;
attribute vec2 texcoord;
attribute vec4 color;
uniform mat4 camera;
varying vec2 uv;
varying vec4 tint;
void main() {
    gl_Position = camera * vec4(position, 1.0);
    uv = texcoord;
    tint = color;
}
`;

function isPowerOfTwo(value) {
    return value > 0 && (value & (value - 1)) === 0;
}

function checkGl(gl) {
    const error = gl.getError();
    if (error !== gl.NO_ERROR) throw new Error("WebGL 绘制失败（" + error + "）");
}

function shader(gl, type, source) {
    const handle = gl.createShader(type);
    if (!handle) throw new Error("WebGL 无法分配着色器");
    gl.shaderSource(handle, source);
    gl.compileShader(handle);
    if (!gl.getShaderParameter(handle, gl.COMPILE_STATUS)) {
        const log = gl.getShaderInfoLog(handle);
        gl.deleteShader(handle);
        throw new Error("WebGL 着色器编译失败：" + log);
    }
    return handle;
}

function program(gl, mesh) {
    const handle = gl.createProgram();
    if (!handle) throw new Error("WebGL 无法分配管线");
    let vert;
    let frag;
    try {
        vert = shader(gl, gl.VERTEX_SHADER, mesh ? MESH_VERTEX_SHADER : VERTEX_SHADER);
        frag = shader(gl, gl.FRAGMENT_SHADER, FRAGMENT_SHADER);
        gl.attachShader(handle, vert);
        gl.attachShader(handle, frag);
        gl.bindAttribLocation(handle, 0, "position");
        gl.bindAttribLocation(handle, 1, "texcoord");
        gl.bindAttribLocation(handle, 2, "color");
        gl.linkProgram(handle);
        if (!gl.getProgramParameter(handle, gl.LINK_STATUS)) {
            throw new Error("WebGL 管线链接失败：" + gl.getProgramInfoLog(handle));
        }
        checkGl(gl);
        return handle;
    } catch (error) {
        gl.deleteProgram(handle);
        throw error;
    } finally {
        if (vert) gl.deleteShader(vert);
        if (frag) gl.deleteShader(frag);
    }
}

function texture(gl, image, width, height, options = {}) {
    const handle = gl.createTexture();
    if (!handle) throw new Error("WebGL 无法分配纹理");
    try {
        gl.bindTexture(gl.TEXTURE_2D, handle);
        gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
        if (width) {
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, width, height, 0, gl.RGBA, gl.UNSIGNED_BYTE, image);
        } else if (image) {
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
        } else {
            gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, 1, 1, 0, gl.RGBA,
                gl.UNSIGNED_BYTE, new Uint8Array([255, 255, 255, 255]));
        }

        if (options && options.linear) {
            const texWidth = width || (image && image.width) || 0;
            const texHeight = height || (image && image.height) || 0;
            const pot = isPowerOfTwo(texWidth) && isPowerOfTwo(texHeight);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
            if (pot) {
                const wrapS = options.clamp ? gl.CLAMP_TO_EDGE : (options.wrapS || gl.REPEAT);
                const wrapT = options.clamp ? gl.CLAMP_TO_EDGE : (options.wrapT || gl.REPEAT);
                gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, wrapS);
                gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, wrapT);
                gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
                gl.generateMipmap(gl.TEXTURE_2D);
            } else {
                gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
                gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
                gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
            }
        } else {
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.NEAREST);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
        }
        checkGl(gl);
        return handle;
    } catch (error) {
        gl.deleteTexture(handle);
        throw error;
    }
}

function parseFrame(packet) {
    if (!packet || packet.byteLength < HEADER_BYTES || packet.byteLength > MAX_FRAME_BYTES) {
        throw new Error("Nexus WebGL 帧长度无效");
    }
    const header = new DataView(packet.buffer, packet.byteOffset, HEADER_BYTES);
    const magic = header.getUint32(0, true);
    const solid = header.getUint32(4, true);
    const atlas = header.getUint32(8, true);
    if (magic === 0x3147584e) {
        if (solid % 3 !== 0 || atlas % 3 !== 0 || solid + atlas > MAX_VERTICES ||
            HEADER_BYTES + (solid + atlas) * VERTEX_BYTES !== packet.byteLength) {
            throw new Error("Nexus WebGL 帧格式无效");
        }
        return { headerBytes: HEADER_BYTES, solid, atlas, additive: 0 };
    }
    if (magic === 0x3247584e) {
        if (packet.byteLength < HEADER_V2_BYTES) {
            throw new Error("Nexus WebGL 帧长度无效");
        }
        const additive = new DataView(packet.buffer, packet.byteOffset, HEADER_V2_BYTES).getUint32(12, true);
        const totalVerts = solid + atlas + additive;
        if (solid % 3 !== 0 || atlas % 3 !== 0 || additive % 3 !== 0 ||
            totalVerts > MAX_VERTICES ||
            HEADER_V2_BYTES + totalVerts * VERTEX_BYTES !== packet.byteLength) {
            throw new Error("Nexus WebGL 帧格式无效");
        }
        return { headerBytes: HEADER_V2_BYTES, solid, atlas, additive };
    }
    throw new Error("Nexus WebGL 帧格式无效");
}

function parseModel(packet) {
    if (!packet || packet.byteLength < MODEL_HEADER_BYTES || packet.byteLength > MAX_MODEL_BYTES) {
        throw new Error("Nexus WebGL 模型包长度无效");
    }
    const header = new DataView(packet.buffer, packet.byteOffset, MODEL_HEADER_BYTES);
    const solid = header.getUint32(4, true);
    const textured = header.getUint32(8, true);
    const width = header.getUint32(12, true);
    const height = header.getUint32(16, true);
    const pixelsAt = MODEL_HEADER_BYTES + (solid + textured) * MODEL_VERTEX_BYTES;
    if (header.getUint32(0, true) !== 0x314d584e || solid === 0 || textured === 0 ||
        solid % 3 !== 0 || textured % 3 !== 0 || solid + textured > MAX_VERTICES ||
        width < 1 || width > 256 || height < 1 || height > 256 ||
        pixelsAt + width * height * 4 !== packet.byteLength) {
        throw new Error("Nexus WebGL 模型包格式无效");
    }
    return { solid, textured, width, height, pixelsAt };
}

function parseCamera(packet, out = new Float32Array(16)) {
    if (!packet || packet.byteLength !== CAMERA_BYTES) {
        throw new Error("Nexus WebGL 相机帧长度无效");
    }
    const view = new DataView(packet.buffer, packet.byteOffset, CAMERA_BYTES);
    if (view.getUint32(0, true) !== 0x3143584e) {
        throw new Error("Nexus WebGL 相机帧格式无效");
    }
    for (let i = 0; i < 16; i += 1) {
        const value = view.getFloat32(4 + i * 4, true);
        if (!Number.isFinite(value)) throw new Error("Nexus WebGL 相机矩阵无效");
        out[i] = value;
    }
    return out;
}

class WebGLCanvas {
    constructor(canvas, image, width, height, mesh = false, options = {}) {
        const opts = typeof mesh === "object" && mesh !== null ? mesh : (options || {});
        const isMesh = typeof mesh === "object" && mesh !== null ? Boolean(mesh.mesh) : Boolean(mesh);

        this.canvas = canvas;
        this.width = width;
        this.height = height;
        this.mesh = isMesh;
        this.debugGl = Boolean(opts.debugGl);
        this.onContextLost = typeof opts.onContextLost === "function" ? opts.onContextLost : null;
        this.onContextRestored = typeof opts.onContextRestored === "function" ? opts.onContextRestored : null;
        this._clearColor = Array.isArray(opts.clearColor) && opts.clearColor.length === 4
            ? opts.clearColor.slice()
            : [0.04, 0.07, 0.11, 1];

        this._image = isMesh ? null : image;
        this._atlasLinear = Boolean(opts.atlasLinear);
        this._modelPacket = isMesh ? image : null;
        this._backdropSource = (!isMesh && opts.backdrop) ? opts.backdrop : null;
        this._backdropDirty = Boolean(this._backdropSource);
        this._overlaySource = (!isMesh && opts.overlay) ? opts.overlay : null;
        this._overlayDirty = Boolean(this._overlaySource);
        this._contextLost = false;
        this._vbo2d = null;
        this._vbo2dCapacity = 0;
        this._vboFullscreen = null;
        this.backdropTexture = null;
        this.overlayTexture = null;
        this._attribLayout = null;
        this._boundBuffer = null;
        this._boundTexture = null;
        this._lastViewport = null;
        this.camera = new Float32Array(16);

        this.gl = isMesh ? canvas.getContext("webgl", { depth: true }) : canvas.getContext("webgl");
        if (!this.gl) throw new Error("当前 Canvas 无法创建 WebGL 上下文");

        this._onContextLost = (event) => {
            if (event && typeof event.preventDefault === "function") event.preventDefault();
            this._contextLost = true;
            this._clearGlHandles();
            if (this.onContextLost) this.onContextLost(event);
        };
        this._onContextRestored = (event) => {
            this._contextLost = false;
            try {
                this._initGl();
                if (this.onContextRestored) this.onContextRestored(event);
            } catch (error) {
                if (this.onContextRestored) this.onContextRestored(event, error);
            }
        };
        if (typeof canvas.addEventListener === "function") {
            canvas.addEventListener("webglcontextlost", this._onContextLost, false);
            canvas.addEventListener("webglcontextrestored", this._onContextRestored, false);
        }

        try {
            this._initGl();
        } catch (error) {
            this.close();
            throw error;
        }
    }

    _clearGlHandles() {
        this.atlas = null;
        this.white = null;
        this.backdropTexture = null;
        this.overlayTexture = null;
        this.buffer = null;
        this._vbo2d = null;
        this._vbo2dCapacity = 0;
        this._vboFullscreen = null;
        this.program = null;
        this.cameraUniform = null;
        this._attribLayout = null;
        this._boundBuffer = null;
        this._boundTexture = null;
        this._lastViewport = null;
    }

    _initGl() {
        const gl = this.gl;
        this._clearGlHandles();
        this.program = program(gl, this.mesh);
        this.buffer = gl.createBuffer();
        if (!this.buffer) throw new Error("WebGL 无法分配顶点缓冲");
        gl.useProgram(this.program);
        this.white = texture(gl);
        gl.uniform1i(gl.getUniformLocation(this.program, "atlas"), 0);
        if (this.mesh) {
            if (!(gl.getParameter(gl.DEPTH_BITS) > 0)) throw new Error("WebGL 缺少深度缓冲");
            gl.enable(gl.DEPTH_TEST);
            gl.depthFunc(gl.GREATER);
            gl.clearDepth(0);
            this.loadModel(this._modelPacket);
        } else {
            this._vbo2d = this.buffer;
            this._vbo2dCapacity = 0;
            this.atlas = this._image
                ? texture(gl, this._image, undefined, undefined, this._atlasLinear ? { linear: true, clamp: true } : {})
                : null;
            if (this._backdropSource) {
                this.backdropTexture = texture(gl, this._backdropSource, undefined, undefined, { linear: true, clamp: true });
                this._backdropDirty = false;
            }
            if (this._overlaySource) {
                this.overlayTexture = texture(gl, this._overlaySource, undefined, undefined, { linear: true, clamp: true });
                this._overlayDirty = false;
            }
            gl.uniform2f(gl.getUniformLocation(this.program, "design"), this.width, this.height);
            gl.enable(gl.BLEND);
            gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        }
        const cc = this._clearColor;
        gl.clearColor(cc[0], cc[1], cc[2], cc[3]);
        checkGl(gl);
    }

    setClearColor(r, g, b, a = 1) {
        this._clearColor = [r, g, b, a];
        if (this.gl && !this.isContextLost()) {
            this.gl.clearColor(r, g, b, a);
        }
    }

    setBackdrop(source) {
        if (this.mesh) return;
        const next = source || null;
        if (this._backdropSource === next) return;
        this._backdropSource = next;
        this._backdropDirty = Boolean(next);
    }

    setOverlay(source) {
        if (this.mesh) return;
        this._overlaySource = source || null;
        this._overlayDirty = Boolean(this._overlaySource);
    }

    markOverlayDirty() {
        if (this._overlaySource) this._overlayDirty = true;
    }

    _ensureFullscreenQuad(gl) {
        if (!this._vboFullscreen) {
            this._vboFullscreen = gl.createBuffer();
            if (!this._vboFullscreen) throw new Error("WebGL 无法分配全屏顶点缓冲");
            const quad = new Uint8Array(6 * VERTEX_BYTES);
            const view = new DataView(quad.buffer);
            const w = this.width;
            const h = this.height;
            const verts = [
                [0, 0, 0, 0],
                [w, 0, 1, 0],
                [w, h, 1, 1],
                [0, 0, 0, 0],
                [w, h, 1, 1],
                [0, h, 0, 1],
            ];
            for (let i = 0; i < 6; i += 1) {
                const off = i * VERTEX_BYTES;
                view.setFloat32(off, verts[i][0], true);
                view.setFloat32(off + 4, verts[i][1], true);
                view.setFloat32(off + 8, verts[i][2], true);
                view.setFloat32(off + 12, verts[i][3], true);
                quad[off + 16] = 255;
                quad[off + 17] = 255;
                quad[off + 18] = 255;
                quad[off + 19] = 255;
            }
            gl.bindBuffer(gl.ARRAY_BUFFER, this._vboFullscreen);
            this._boundBuffer = this._vboFullscreen;
            this._attribLayout = null;
            gl.bufferData(gl.ARRAY_BUFFER, quad, gl.STATIC_DRAW);
        } else if (this._boundBuffer !== this._vboFullscreen) {
            gl.bindBuffer(gl.ARRAY_BUFFER, this._vboFullscreen);
            this._boundBuffer = this._vboFullscreen;
            this._attribLayout = null;
        }
        this._configure2DAttribs(gl);
    }

    _drawLayerQuad(gl, source, texProp, dirtyProp) {
        if (!source) return;
        this._ensureFullscreenQuad(gl);
        if (!this[texProp]) {
            this[texProp] = texture(gl, source, undefined, undefined, { linear: true, clamp: true });
            this._boundTexture = this[texProp];
            this[dirtyProp] = false;
        } else {
            this._bindTexture(gl, this[texProp]);
            if (this[dirtyProp]) {
                gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
                gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, source);
                this[dirtyProp] = false;
            }
        }
        gl.drawArrays(gl.TRIANGLES, 0, 6);
    }

    _drawBackdrop(gl) {
        this._drawLayerQuad(gl, this._backdropSource, "backdropTexture", "_backdropDirty");
    }

    _drawOverlay(gl) {
        this._drawLayerQuad(gl, this._overlaySource, "overlayTexture", "_overlayDirty");
    }

    isContextLost() {
        return this._contextLost || (this.gl && typeof this.gl.isContextLost === "function" && this.gl.isContextLost() === true);
    }

    loadModel(packet) {
        const { gl } = this;
        const { solid, textured, width, height, pixelsAt } = parseModel(packet);
        this._modelPacket = packet;
        if (this.atlas) gl.deleteTexture(this.atlas);
        this.atlas = texture(gl, packet.subarray(pixelsAt), width, height, { linear: true });
        this._boundTexture = this.atlas;
        this.solid = solid;
        this.textured = textured;
        this.meshBytes = packet.byteLength - MODEL_HEADER_BYTES;
        this.cameraUniform = gl.getUniformLocation(this.program, "camera");
        gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer);
        this._boundBuffer = this.buffer;
        gl.bufferData(gl.ARRAY_BUFFER, packet.subarray(MODEL_HEADER_BYTES, pixelsAt), gl.STATIC_DRAW);
        this._configureMeshAttribs(gl);
        checkGl(gl);
    }

    _configureMeshAttribs(gl) {
        if (this._attribLayout === "3d") return;
        gl.enableVertexAttribArray(0);
        gl.enableVertexAttribArray(1);
        gl.enableVertexAttribArray(2);
        gl.vertexAttribPointer(0, 3, gl.FLOAT, false, MODEL_VERTEX_BYTES, 0);
        gl.vertexAttribPointer(1, 2, gl.FLOAT, false, MODEL_VERTEX_BYTES, 12);
        gl.vertexAttribPointer(2, 4, gl.UNSIGNED_BYTE, true, MODEL_VERTEX_BYTES, 20);
        this._attribLayout = "3d";
    }

    _configure2DAttribs(gl) {
        if (this._attribLayout === "2d") return;
        gl.enableVertexAttribArray(0);
        gl.enableVertexAttribArray(1);
        gl.enableVertexAttribArray(2);
        gl.vertexAttribPointer(0, 2, gl.FLOAT, false, VERTEX_BYTES, 0);
        gl.vertexAttribPointer(1, 2, gl.FLOAT, false, VERTEX_BYTES, 8);
        gl.vertexAttribPointer(2, 4, gl.UNSIGNED_BYTE, true, VERTEX_BYTES, 16);
        this._attribLayout = "2d";
    }

    resize(boundsOrWidth, pixelRatioOrHeight, extraRatio) {
        let left = 0;
        let top = 0;
        let width;
        let height;
        let requestedRatio;

        if (typeof boundsOrWidth === "number") {
            width = boundsOrWidth;
            height = pixelRatioOrHeight;
            requestedRatio = extraRatio ?? 1;
        } else if (boundsOrWidth && typeof boundsOrWidth === "object") {
            left = Number.isFinite(boundsOrWidth.left) ? boundsOrWidth.left : 0;
            top = Number.isFinite(boundsOrWidth.top) ? boundsOrWidth.top : 0;
            width = boundsOrWidth.width;
            height = boundsOrWidth.height;
            requestedRatio = pixelRatioOrHeight;
        } else {
            width = 0;
            height = 0;
            requestedRatio = 1;
        }

        if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) {
            this.viewport = { x: 0, y: 0, w: 0, h: 0 };
            this.input = { left, top, width: 0, height: 0 };
            this._lastViewport = null;
            return false;
        }

        const safeDpr = Number.isFinite(requestedRatio) && requestedRatio > 0 ? requestedRatio : 1;
        const ratio = Math.min(safeDpr, 4096 / Math.max(width, height),
            Math.sqrt(MAX_PIXELS / width / height));
        const pixelWidth = Math.max(1, Math.floor(width * ratio));
        const pixelHeight = Math.max(1, Math.floor(height * ratio));
        if (this.canvas.width !== pixelWidth) this.canvas.width = pixelWidth;
        if (this.canvas.height !== pixelHeight) this.canvas.height = pixelHeight;

        const scale = Math.min(pixelWidth / this.width, pixelHeight / this.height);
        const w = Math.max(1, Math.round(this.width * scale));
        const h = Math.max(1, Math.round(this.height * scale));
        const x = Math.floor((pixelWidth - w) / 2);
        const y = Math.floor((pixelHeight - h) / 2);
        this.viewport = { x, y, w, h };
        this.input = {
            left: left + x * width / pixelWidth,
            top: top + (pixelHeight - y - h) * height / pixelHeight,
            width: w * width / pixelWidth,
            height: h * height / pixelHeight,
        };
        this._lastViewport = null;
        return true;
    }

    point(clientX, clientY, options = {}) {
        const area = this.input;
        if (!area || !(area.width > 0) || !(area.height > 0) ||
            !Number.isFinite(clientX) || !Number.isFinite(clientY)) {
            return [-1, -1];
        }
        const rawX = (clientX - area.left) * this.width / area.width;
        const rawY = (clientY - area.top) * this.height / area.height;
        if (options && options.clamp) {
            const x = Math.max(0, Math.min(this.width - 1, Math.floor(rawX)));
            const y = Math.max(0, Math.min(this.height - 1, Math.floor(rawY)));
            return [x, y];
        }
        if (!(rawX >= 0 && rawX < this.width && rawY >= 0 && rawY < this.height)) return [-1, -1];
        return [Math.floor(rawX), Math.floor(rawY)];
    }

    clampPoint(clientX, clientY) {
        return this.point(clientX, clientY, { clamp: true });
    }

    _syncViewport(gl) {
        const vp = this.viewport;
        if (!vp) return true;
        if (vp.w <= 0 || vp.h <= 0) return false;
        const last = this._lastViewport;
        if (!last || last.x !== vp.x || last.y !== vp.y || last.w !== vp.w || last.h !== vp.h) {
            gl.viewport(vp.x, vp.y, vp.w, vp.h);
            this._lastViewport = { x: vp.x, y: vp.y, w: vp.w, h: vp.h };
        }
        return true;
    }

    _bindTexture(gl, handle) {
        if (this._boundTexture !== handle) {
            gl.bindTexture(gl.TEXTURE_2D, handle);
            this._boundTexture = handle;
        }
    }

    draw(packet) {
        if (this.isContextLost()) return false;
        const gl = this.gl;
        if (!this._syncViewport(gl)) return false;
        if (this.mesh) {
            return this.drawModel(packet);
        }
        const { headerBytes, solid, atlas, additive } = parseFrame(packet);
        if ((atlas || additive) && !this.atlas) throw new Error("Nexus WebGL 帧缺少图集");
        gl.clear(gl.COLOR_BUFFER_BIT);
        if (this._backdropSource) {
            this._drawBackdrop(gl);
        }
        const payload = packet.subarray(headerBytes);
        if (this._boundBuffer !== this._vbo2d) {
            gl.bindBuffer(gl.ARRAY_BUFFER, this._vbo2d);
            this._boundBuffer = this._vbo2d;
            this._attribLayout = null;
        }
        if (payload.byteLength > 0) {
            if (payload.byteLength > this._vbo2dCapacity) {
                this._vbo2dCapacity = payload.byteLength;
                gl.bufferData(gl.ARRAY_BUFFER, payload, gl.STREAM_DRAW);
            } else {
                gl.bufferSubData(gl.ARRAY_BUFFER, 0, payload);
            }
        }
        this._configure2DAttribs(gl);
        if (solid) {
            this._bindTexture(gl, this.white);
            gl.drawArrays(gl.TRIANGLES, 0, solid);
        }
        if (atlas) {
            this._bindTexture(gl, this.atlas);
            gl.drawArrays(gl.TRIANGLES, solid, atlas);
        }
        if (additive) {
            this._bindTexture(gl, this.atlas);
            gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE, gl.ZERO, gl.ONE);
            gl.drawArrays(gl.TRIANGLES, solid + atlas, additive);
            gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        }
        if (this._overlaySource) {
            this._drawOverlay(gl);
        }
        if (this.debugGl) checkGl(gl);
        return true;
    }

    drawModel(packet) {
        if (this.isContextLost()) return false;
        parseCamera(packet, this.camera);
        const gl = this.gl;
        if (!this._syncViewport(gl)) return false;
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        gl.uniformMatrix4fv(this.cameraUniform, false, this.camera);
        this._bindTexture(gl, this.white);
        gl.drawArrays(gl.TRIANGLES, 0, this.solid);
        this._bindTexture(gl, this.atlas);
        gl.drawArrays(gl.TRIANGLES, this.solid, this.textured);
        if (this.debugGl) checkGl(gl);
        return true;
    }

    close() {
        if (this.canvas && typeof this.canvas.removeEventListener === "function") {
            if (this._onContextLost) this.canvas.removeEventListener("webglcontextlost", this._onContextLost, false);
            if (this._onContextRestored) this.canvas.removeEventListener("webglcontextrestored", this._onContextRestored, false);
        }
        const gl = this.gl;
        if (gl && !this._contextLost) {
            if (this.atlas) gl.deleteTexture(this.atlas);
            if (this.white) gl.deleteTexture(this.white);
            if (this.backdropTexture) gl.deleteTexture(this.backdropTexture);
            if (this.overlayTexture) gl.deleteTexture(this.overlayTexture);
            if (this.buffer) gl.deleteBuffer(this.buffer);
            if (this._vboFullscreen) gl.deleteBuffer(this._vboFullscreen);
            if (this.program) gl.deleteProgram(this.program);
        }
        this._clearGlHandles();
        this._image = null;
        this._modelPacket = null;
        this._backdropSource = null;
        this._overlaySource = null;
    }
}


const NX2D_MAGIC = 0x4432584e; // "NX2D"
const NXA1_MAGIC = 0x3141584e; // "NXA1"
const MAX_NX2D_BYTES = 4194304;
const MAX_NXA1_VOICES = 64;

const _NX2D_JOINS = ["miter", "round", "bevel", "miter"];
const _NX2D_CAPS = ["butt", "round", "square", "butt"];
const _NX2D_ALIGNS = ["left", "center", "right", "left"];
const _NX2D_BASES = ["alphabetic", "middle", "top", "bottom"];
const _NXA1_WAVES = ["sine", "triangle", "sawtooth", "square"];
const _NXA1_FILTERS = ["none", "lowpass", "highpass", "bandpass"];

function _nx2dCssColor(r, g, b, a) {
    if (a >= 255) {
        return "rgb(" + r + "," + g + "," + b + ")";
    }
    if (a <= 0) {
        return "rgba(" + r + "," + g + "," + b + ",0)";
    }
    return "rgba(" + r + "," + g + "," + b + "," + (Math.round((a / 255) * 1000) / 1000) + ")";
}

function _nx2dFiniteOr(value, fallback) {
    return Number.isFinite(value) ? value : fallback;
}

function _nx2dUtf8(bytes, start, len) {
    if (!bytes || start < 0 || len <= 0 || start + len > bytes.byteLength) return "";
    let out = "";
    let i = start;
    const end = start + len;
    while (i < end) {
        const b0 = bytes[i];
        if (b0 < 0x80) {
            out += String.fromCharCode(b0);
            i += 1;
        } else if (b0 >= 0xc2 && b0 <= 0xdf && i + 1 < end) {
            const b1 = bytes[i + 1];
            if ((b1 & 0xc0) === 0x80) {
                const code = ((b0 & 0x1f) << 6) | (b1 & 0x3f);
                out += String.fromCharCode(code);
                i += 2;
            } else {
                out += "\ufffd";
                i += 1;
            }
        } else if (b0 >= 0xe0 && b0 <= 0xef && i + 2 < end) {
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
        } else if (b0 >= 0xf0 && b0 <= 0xf4 && i + 3 < end) {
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

function _nx2dRoundRect(ctx, x, y, w, h, r) {
    const rr = Math.max(0, Math.min(r, w * 0.5, h * 0.5));
    ctx.beginPath();
    ctx.moveTo(x + rr, y);
    ctx.arcTo(x + w, y, x + w, y + h, rr);
    ctx.arcTo(x + w, y + h, x, y + h, rr);
    ctx.arcTo(x, y + h, x, y, rr);
    ctx.arcTo(x, y, x + w, y, rr);
    ctx.closePath();
}

function _nx2dTopCap(ctx, x, y, w, h, r) {
    const rr = Math.max(0, Math.min(r, w * 0.5, h));
    ctx.beginPath();
    ctx.moveTo(x, y + h);
    ctx.lineTo(x, y + rr);
    ctx.arcTo(x, y, x + w, y, rr);
    ctx.arcTo(x + w, y, x + w, y + h, rr);
    ctx.lineTo(x + w, y + h);
    ctx.closePath();
}

function _nx2dStar(ctx, cx, cy, outerR, innerR, points) {
    const n = points >= 3 ? points : 5;
    const step = Math.PI / n;
    ctx.beginPath();
    for (let i = 0; i < n * 2; i += 1) {
        const rad = (i & 1) === 0 ? outerR : innerR;
        const ang = -Math.PI * 0.5 + i * step;
        const px = cx + Math.cos(ang) * rad;
        const py = cy + Math.sin(ang) * rad;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
    }
    ctx.closePath();
}

function playNx2dStream(ctx, packet, imageSlots) {
    if (!ctx || !packet || packet.byteLength < 8) return false;
    const view = new DataView(packet.buffer, packet.byteOffset, packet.byteLength);
    if (view.getUint32(0, true) !== NX2D_MAGIC) return false;
    const payloadLen = view.getUint32(4, true);
    if (payloadLen === 0 || payloadLen > MAX_NX2D_BYTES || 8 + payloadLen > packet.byteLength) return false;
    const end = 8 + payloadLen;

    let off = 8;
    while (off < end) {
        const op = packet[off];
        off += 1;
        switch (op) {
        case 0x01:
            ctx.save();
            break;
        case 0x02:
            ctx.restore();
            break;
        case 0x03: {
            if (off + 24 > end) return false;
            if (typeof ctx.setTransform === "function") {
                ctx.setTransform(
                    view.getFloat32(off, true), view.getFloat32(off + 4, true),
                    view.getFloat32(off + 8, true), view.getFloat32(off + 12, true),
                    view.getFloat32(off + 16, true), view.getFloat32(off + 20, true)
                );
            }
            off += 24;
            break;
        }
        case 0x04:
            if (off + 8 > end) return false;
            ctx.translate(view.getFloat32(off, true), view.getFloat32(off + 4, true));
            off += 8;
            break;
        case 0x05:
            if (off + 8 > end) return false;
            ctx.scale(view.getFloat32(off, true), view.getFloat32(off + 4, true));
            off += 8;
            break;
        case 0x06:
            if (off + 4 > end) return false;
            ctx.rotate(view.getFloat32(off, true));
            off += 4;
            break;
        case 0x07:
            if (off + 4 > end) return false;
            ctx.globalAlpha = view.getFloat32(off, true);
            off += 4;
            break;
        case 0x08:
            if (off + 4 > end) return false;
            ctx.globalAlpha = (typeof ctx.globalAlpha === "number" ? ctx.globalAlpha : 1) * view.getFloat32(off, true);
            off += 4;
            break;
        case 0x09:
            if (off + 4 > end) return false;
            ctx.lineWidth = view.getFloat32(off, true);
            off += 4;
            break;
        case 0x0a:
            if (off + 1 > end) return false;
            ctx.lineJoin = _NX2D_JOINS[packet[off] & 3];
            off += 1;
            break;
        case 0x0b:
            if (off + 1 > end) return false;
            ctx.lineCap = _NX2D_CAPS[packet[off] & 3];
            off += 1;
            break;
        case 0x0c: {
            if (off + 1 > end) return false;
            const cnt = packet[off];
            off += 1;
            if (off + cnt * 4 > end) return false;
            const dash = [];
            for (let i = 0; i < cnt; i += 1) {
                dash.push(view.getFloat32(off, true));
                off += 4;
            }
            if (typeof ctx.setLineDash === "function") ctx.setLineDash(dash);
            break;
        }
        case 0x0d: {
            if (off + 16 > end) return false;
            const blur = view.getFloat32(off, true);
            const ox = view.getFloat32(off + 4, true);
            const oy = view.getFloat32(off + 8, true);
            const sr = packet[off + 12], sg = packet[off + 13], sb = packet[off + 14], sa = packet[off + 15];
            ctx.shadowBlur = blur;
            ctx.shadowOffsetX = ox;
            ctx.shadowOffsetY = oy;
            ctx.shadowColor = sa > 0 ? _nx2dCssColor(sr, sg, sb, sa) : "rgba(0,0,0,0)";
            off += 16;
            break;
        }
        case 0x10: {
            if (off + 5 > end) return false;
            const target = packet[off];
            const col = _nx2dCssColor(packet[off + 1], packet[off + 2], packet[off + 3], packet[off + 4]);
            if (target === 0) ctx.fillStyle = col;
            else ctx.strokeStyle = col;
            off += 5;
            break;
        }
        case 0x11: {
            if (off + 18 > end) return false;
            const target = packet[off];
            const x0 = view.getFloat32(off + 1, true), y0 = view.getFloat32(off + 5, true);
            const x1 = view.getFloat32(off + 9, true), y1 = view.getFloat32(off + 13, true);
            const stops = packet[off + 17];
            off += 18;
            if (off + stops * 8 > end) return false;
            const g = ctx.createLinearGradient(x0, y0, x1, y1);
            for (let i = 0; i < stops; i += 1) {
                const pos = view.getFloat32(off, true);
                const col = _nx2dCssColor(packet[off + 4], packet[off + 5], packet[off + 6], packet[off + 7]);
                if (g && typeof g.addColorStop === "function") g.addColorStop(pos, col);
                off += 8;
            }
            if (target === 0) ctx.fillStyle = g;
            else ctx.strokeStyle = g;
            break;
        }
        case 0x12: {
            if (off + 26 > end) return false;
            const target = packet[off];
            const x0 = view.getFloat32(off + 1, true), y0 = view.getFloat32(off + 5, true), r0 = view.getFloat32(off + 9, true);
            const x1 = view.getFloat32(off + 13, true), y1 = view.getFloat32(off + 17, true), r1 = view.getFloat32(off + 21, true);
            const stops = packet[off + 25];
            off += 26;
            if (off + stops * 8 > end) return false;
            const g = ctx.createRadialGradient(x0, y0, r0, x1, y1, r1);
            for (let i = 0; i < stops; i += 1) {
                const pos = view.getFloat32(off, true);
                const col = _nx2dCssColor(packet[off + 4], packet[off + 5], packet[off + 6], packet[off + 7]);
                if (g && typeof g.addColorStop === "function") g.addColorStop(pos, col);
                off += 8;
            }
            if (target === 0) ctx.fillStyle = g;
            else ctx.strokeStyle = g;
            break;
        }
        case 0x20:
            ctx.beginPath();
            break;
        case 0x21:
            ctx.closePath();
            break;
        case 0x22:
            if (off + 8 > end) return false;
            ctx.moveTo(view.getFloat32(off, true), view.getFloat32(off + 4, true));
            off += 8;
            break;
        case 0x23:
            if (off + 8 > end) return false;
            ctx.lineTo(view.getFloat32(off, true), view.getFloat32(off + 4, true));
            off += 8;
            break;
        case 0x24:
            if (off + 16 > end) return false;
            ctx.quadraticCurveTo(
                view.getFloat32(off, true), view.getFloat32(off + 4, true),
                view.getFloat32(off + 8, true), view.getFloat32(off + 12, true)
            );
            off += 16;
            break;
        case 0x25:
            if (off + 24 > end) return false;
            ctx.bezierCurveTo(
                view.getFloat32(off, true), view.getFloat32(off + 4, true),
                view.getFloat32(off + 8, true), view.getFloat32(off + 12, true),
                view.getFloat32(off + 16, true), view.getFloat32(off + 20, true)
            );
            off += 24;
            break;
        case 0x26:
            if (off + 21 > end) return false;
            ctx.arc(
                view.getFloat32(off, true), view.getFloat32(off + 4, true),
                view.getFloat32(off + 8, true), view.getFloat32(off + 12, true),
                view.getFloat32(off + 16, true), packet[off + 20] !== 0
            );
            off += 21;
            break;
        case 0x27:
            if (off + 20 > end) return false;
            ctx.arcTo(
                view.getFloat32(off, true), view.getFloat32(off + 4, true),
                view.getFloat32(off + 8, true), view.getFloat32(off + 12, true),
                view.getFloat32(off + 16, true)
            );
            off += 20;
            break;
        case 0x28:
            if (off + 16 > end) return false;
            ctx.rect(
                view.getFloat32(off, true), view.getFloat32(off + 4, true),
                view.getFloat32(off + 8, true), view.getFloat32(off + 12, true)
            );
            off += 16;
            break;
        case 0x29:
            if (off + 20 > end) return false;
            _nx2dRoundRect(
                ctx,
                view.getFloat32(off, true), view.getFloat32(off + 4, true),
                view.getFloat32(off + 8, true), view.getFloat32(off + 12, true),
                view.getFloat32(off + 16, true)
            );
            off += 20;
            break;
        case 0x2a:
            if (off + 20 > end) return false;
            _nx2dTopCap(
                ctx,
                view.getFloat32(off, true), view.getFloat32(off + 4, true),
                view.getFloat32(off + 8, true), view.getFloat32(off + 12, true),
                view.getFloat32(off + 16, true)
            );
            off += 20;
            break;
        case 0x2b: {
            if (off + 3 > end) return false;
            const flags = packet[off];
            const nPts = view.getUint16(off + 1, true);
            off += 3;
            if (off + nPts * 8 > end) return false;
            if ((flags & 1) !== 0) ctx.beginPath();
            for (let i = 0; i < nPts; i += 1) {
                const px = view.getFloat32(off, true);
                const py = view.getFloat32(off + 4, true);
                if (i === 0) ctx.moveTo(px, py);
                else ctx.lineTo(px, py);
                off += 8;
            }
            if ((flags & 2) !== 0) ctx.closePath();
            if ((flags & 4) !== 0) ctx.fill();
            if ((flags & 8) !== 0) ctx.stroke();
            break;
        }
        case 0x2c:
            if (off + 17 > end) return false;
            _nx2dStar(
                ctx,
                view.getFloat32(off, true), view.getFloat32(off + 4, true),
                view.getFloat32(off + 8, true), view.getFloat32(off + 12, true),
                packet[off + 16]
            );
            off += 17;
            break;
        case 0x30: {
            if (off + 1 > end) return false;
            const rule = packet[off];
            off += 1;
            if (rule === 1) ctx.fill("evenodd");
            else ctx.fill();
            break;
        }
        case 0x31:
            ctx.stroke();
            break;
        case 0x32: {
            if (off + 1 > end) return false;
            const rule = packet[off];
            off += 1;
            if (rule === 1) ctx.clip("evenodd");
            else ctx.clip();
            break;
        }
        case 0x33:
            if (off + 16 > end) return false;
            ctx.fillRect(
                view.getFloat32(off, true), view.getFloat32(off + 4, true),
                view.getFloat32(off + 8, true), view.getFloat32(off + 12, true)
            );
            off += 16;
            break;
        case 0x34:
            if (off + 16 > end) return false;
            ctx.strokeRect(
                view.getFloat32(off, true), view.getFloat32(off + 4, true),
                view.getFloat32(off + 8, true), view.getFloat32(off + 12, true)
            );
            off += 16;
            break;
        case 0x35:
            if (off + 16 > end) return false;
            ctx.clearRect(
                view.getFloat32(off, true), view.getFloat32(off + 4, true),
                view.getFloat32(off + 8, true), view.getFloat32(off + 12, true)
            );
            off += 16;
            break;
        case 0x36:
            if (off + 12 > end) return false;
            ctx.beginPath();
            ctx.arc(view.getFloat32(off, true), view.getFloat32(off + 4, true), view.getFloat32(off + 8, true), 0, Math.PI * 2);
            ctx.fill();
            off += 12;
            break;
        case 0x40: {
            if (off + 2 > end) return false;
            const slen = view.getUint16(off, true);
            off += 2;
            if (off + slen > end) return false;
            ctx.font = _nx2dUtf8(packet, off, slen);
            off += slen;
            break;
        }
        case 0x41:
            if (off + 2 > end) return false;
            ctx.textAlign = _NX2D_ALIGNS[packet[off] & 3];
            ctx.textBaseline = _NX2D_BASES[packet[off + 1] & 3];
            off += 2;
            break;
        case 0x42: {
            if (off + 14 > end) return false;
            const tx = view.getFloat32(off, true), ty = view.getFloat32(off + 4, true), maxW = view.getFloat32(off + 8, true);
            const slen = view.getUint16(off + 12, true);
            off += 14;
            if (off + slen > end) return false;
            const txt = _nx2dUtf8(packet, off, slen);
            off += slen;
            if (maxW > 0) ctx.fillText(txt, tx, ty, maxW);
            else ctx.fillText(txt, tx, ty);
            break;
        }
        case 0x43: {
            if (off + 14 > end) return false;
            const tx = view.getFloat32(off, true), ty = view.getFloat32(off + 4, true), maxW = view.getFloat32(off + 8, true);
            const slen = view.getUint16(off + 12, true);
            off += 14;
            if (off + slen > end) return false;
            const txt = _nx2dUtf8(packet, off, slen);
            off += slen;
            if (maxW > 0) ctx.strokeText(txt, tx, ty, maxW);
            else ctx.strokeText(txt, tx, ty);
            break;
        }
        case 0x50: {
            if (off + 18 > end) return false;
            const slot = packet[off];
            const mode = packet[off + 1];
            const dx = view.getFloat32(off + 2, true), dy = view.getFloat32(off + 6, true);
            const dw = view.getFloat32(off + 10, true), dh = view.getFloat32(off + 14, true);
            off += 18;
            const img = imageSlots && imageSlots[slot];
            if (img && img.width > 0 && img.height > 0 && dw > 0 && dh > 0) {
                if (mode === 2) {
                    const ir = img.width / img.height;
                    const dr = dw / dh;
                    if (ir > dr) {
                        const sw = img.height * dr;
                        ctx.drawImage(img, (img.width - sw) * 0.5, 0, sw, img.height, dx, dy, dw, dh);
                    } else {
                        const sh = img.width / dr;
                        ctx.drawImage(img, 0, (img.height - sh) * 0.5, img.width, sh, dx, dy, dw, dh);
                    }
                } else if (mode === 3) {
                    const scale = Math.min(dw / img.width, dh / img.height);
                    const rw = img.width * scale;
                    const rh = img.height * scale;
                    ctx.drawImage(img, dx + (dw - rw) * 0.5, dy + (dh - rh) * 0.5, rw, rh);
                } else if (mode === 4) {
                    ctx.drawImage(img, 0, 0, img.width, img.height * 0.5, dx, dy, dw, dh);
                } else {
                    ctx.drawImage(img, dx, dy, dw, dh);
                }
            }
            break;
        }
        default:
            return true;
        }
    }
    return true;
}

function _ensureNxa1Noise(audioCtx, holder, kind) {
    if (!audioCtx || typeof audioCtx.createBuffer !== "function") return null;
    const key = kind === 1 ? "_whiteNoise" : "_woodNoise";
    if (holder && holder[key]) return holder[key];
    try {
        const sr = audioCtx.sampleRate || 44100;
        const dur = kind === 1 ? 0.18 : 0.45;
        const len = Math.floor(sr * dur);
        const buf = audioCtx.createBuffer(1, len, sr);
        const data = buf.getChannelData(0);
        if (kind === 1) {
            let prev = 0;
            for (let i = 0; i < len; i += 1) {
                const w = Math.random() * 2 - 1;
                prev = prev * 0.36 + w * 0.64;
                data[i] = prev * Math.exp(-i / (len * 0.34));
            }
        } else {
            let prev = 0;
            for (let i = 0; i < len; i += 1) {
                const w = (Math.random() * 2 - 1) * 0.68;
                prev = prev * 0.66 + w * 0.34;
                data[i] = prev;
            }
        }
        if (holder) holder[key] = buf;
        return buf;
    } catch (_err) {
        return null;
    }
}

function playNxa1Score(audioCtx, noiseHolder, packet, onHaptic) {
    if (!packet || packet.byteLength < 8) return false;
    const view = new DataView(packet.buffer, packet.byteOffset, packet.byteLength);
    if (view.getUint32(0, true) !== NXA1_MAGIC) return false;
    const voiceCount = packet[4];
    const hapticKind = packet[5];
    if (voiceCount > MAX_NXA1_VOICES || 8 + voiceCount * 36 > packet.byteLength) return false;
    if (hapticKind > 0 && typeof onHaptic === "function") {
        try { onHaptic(hapticKind); } catch (_err) {}
    }
    if (voiceCount === 0 || !audioCtx) return hapticKind > 0;
    if (audioCtx.state === "suspended" || audioCtx.state === "interrupted") {
        if (typeof audioCtx.resume === "function") {
            try {
                const resumed = audioCtx.resume();
                if (resumed && typeof resumed.catch === "function") resumed.catch(function () {});
            } catch (_err) {}
        }
        if (typeof GameGlobal === "undefined" && typeof window !== "undefined") {
            return hapticKind > 0;
        }
    }
    if (typeof audioCtx.createOscillator !== "function" || typeof audioCtx.createGain !== "function") return false;

    const baseNow = _nx2dFiniteOr(audioCtx.currentTime, 0);
    let off = 8;
    for (let i = 0; i < voiceCount && off + 36 <= packet.byteLength; i += 1, off += 36) {
        const kind = packet[off];
        const subType = packet[off + 1];
        const filterKind = packet[off + 2];
        const freq0 = Math.max(24, _nx2dFiniteOr(view.getFloat32(off + 4, true), 24));
        const freq1 = Math.max(24, _nx2dFiniteOr(view.getFloat32(off + 8, true), freq0));
        const qVal = Math.max(0.2, _nx2dFiniteOr(view.getFloat32(off + 12, true), 1.0));
        const attack = Math.max(0.001, _nx2dFiniteOr(view.getFloat32(off + 16, true), 0.01));
        const dur = Math.max(attack + 0.004, _nx2dFiniteOr(view.getFloat32(off + 20, true), attack + 0.05));
        const gainPeak = Math.max(0.0005, _nx2dFiniteOr(view.getFloat32(off + 24, true), 0.0005));
        const delay = Math.max(0, _nx2dFiniteOr(view.getFloat32(off + 28, true), 0));
        const t0 = baseNow + delay;

        try {
            if (kind === 1) {
                const osc = audioCtx.createOscillator();
                const gain = audioCtx.createGain();
                osc.type = _NXA1_WAVES[subType & 3];
                osc.frequency.setValueAtTime(freq0, t0);
                if (Math.abs(freq1 - freq0) > 0.5) {
                    osc.frequency.exponentialRampToValueAtTime(freq1, t0 + dur);
                }
                gain.gain.setValueAtTime(0.0001, t0);
                gain.gain.exponentialRampToValueAtTime(gainPeak, t0 + attack);
                gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
                osc.connect(gain);
                gain.connect(audioCtx.destination);
                osc.start(t0);
                osc.stop(t0 + dur + 0.012);
            } else if (kind === 2) {
                const nbuf = _ensureNxa1Noise(audioCtx, noiseHolder, subType);
                if (nbuf && typeof audioCtx.createBufferSource === "function") {
                    const src = audioCtx.createBufferSource();
                    const gain = audioCtx.createGain();
                    src.buffer = nbuf;
                    if (typeof audioCtx.createBiquadFilter === "function") {
                        const flt = audioCtx.createBiquadFilter();
                        flt.type = _NXA1_FILTERS[filterKind & 3] === "none" ? "bandpass" : _NXA1_FILTERS[filterKind & 3];
                        flt.Q.setValueAtTime(qVal, t0);
                        flt.frequency.setValueAtTime(Math.max(40, freq0), t0);
                        if (Math.abs(freq1 - freq0) > 1.0) {
                            flt.frequency.exponentialRampToValueAtTime(Math.max(40, freq1), t0 + dur);
                        }
                        src.connect(flt);
                        flt.connect(gain);
                    } else {
                        src.connect(gain);
                    }
                    gain.gain.setValueAtTime(0.0001, t0);
                    gain.gain.exponentialRampToValueAtTime(gainPeak, t0 + attack);
                    gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
                    gain.connect(audioCtx.destination);
                    src.start(t0);
                    src.stop(t0 + dur + 0.012);
                }
            } else if (kind === 3) {
                const f0 = Math.max(35, freq0);
                const dipR = Math.max(0.2, _nx2dFiniteOr(view.getFloat32(off + 8, true), 0.7));
                const peakR = Math.max(0.5, _nx2dFiniteOr(view.getFloat32(off + 12, true), 1.2));
                const fDip = Math.max(30, f0 * dipR);
                const fPeak = Math.max(45, f0 * peakR);
                const tDip = dur * 0.24;
                const tPeak = dur * 0.64;
                const osc1 = audioCtx.createOscillator();
                const osc2 = audioCtx.createOscillator();
                const g2 = audioCtx.createGain();
                const gain = audioCtx.createGain();
                osc1.type = "sine";
                osc2.type = "triangle";
                osc1.frequency.setValueAtTime(f0, t0);
                osc1.frequency.exponentialRampToValueAtTime(fDip, t0 + tDip);
                osc1.frequency.exponentialRampToValueAtTime(fPeak, t0 + tPeak);
                osc1.frequency.exponentialRampToValueAtTime(f0 * 1.12, t0 + dur);
                osc2.frequency.setValueAtTime(f0 * 1.5, t0);
                osc2.frequency.exponentialRampToValueAtTime(fDip * 1.46, t0 + tDip);
                osc2.frequency.exponentialRampToValueAtTime(fPeak * 1.54, t0 + tPeak);
                osc2.frequency.exponentialRampToValueAtTime(f0 * 1.66, t0 + dur);
                g2.gain.setValueAtTime(0.28, t0);
                gain.gain.setValueAtTime(0.0001, t0);
                gain.gain.exponentialRampToValueAtTime(gainPeak, t0 + 0.009);
                gain.gain.exponentialRampToValueAtTime(Math.max(0.0008, gainPeak * 0.52), t0 + tPeak);
                gain.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
                osc1.connect(gain);
                osc2.connect(g2);
                g2.connect(gain);
                gain.connect(audioCtx.destination);
                osc1.start(t0);
                osc2.start(t0);
                osc1.stop(t0 + dur + 0.012);
                osc2.stop(t0 + dur + 0.012);
            }
        } catch (_err) {}
    }
    return true;
}

const exported = {
    HEADER_BYTES: HEADER_BYTES,
    HEADER_V2_BYTES: HEADER_V2_BYTES,
    VERTEX_BYTES: VERTEX_BYTES,
    MODEL_HEADER_BYTES: MODEL_HEADER_BYTES,
    MODEL_VERTEX_BYTES: MODEL_VERTEX_BYTES,
    MAX_VERTICES: MAX_VERTICES,
    MAX_FRAME_BYTES: MAX_FRAME_BYTES,
    MAX_MODEL_BYTES: MAX_MODEL_BYTES,
    MAX_NX2D_BYTES: MAX_NX2D_BYTES,
    MAX_NXA1_VOICES: MAX_NXA1_VOICES,
    CAMERA_BYTES: CAMERA_BYTES,
    parseFrame: parseFrame,
    parseModel: parseModel,
    parseCamera: parseCamera,
    WebGLCanvas: WebGLCanvas,
    playNx2dStream: playNx2dStream,
    playNxa1Score: playNxa1Score,
};

if (typeof globalThis !== "undefined") {
    globalThis.NexusWebGL = Object.assign(globalThis.NexusWebGL || {}, exported);
}
if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
}
})();
