const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");
const vm = require("node:vm");

const project = path.join(__dirname, "..", "build", "nexus-wechat-game");
const entry = path.join(project, "game.js");
const source = fs.readFileSync(entry, "utf8");

function host(hasWasm = true) {
    const callbacks = {};
    const scheduled = new Map();
    const toasts = [];
    const errors = [];
    const frames = [];
    const display = { windowWidth: 840, windowHeight: 390, pixelRatio: 2 };
    const canvasListeners = new Map();
    let frameID = 0;
    let newCanvasCount = 0;
    let vertices;
    let solid;
    let wasmMemory = null;
    const gl = new Proxy({
        getShaderParameter: () => true,
        getProgramParameter: () => true,
        getError: () => 0,
        NO_ERROR: 0,
        createShader: () => ({}),
        createProgram: () => ({}),
        createTexture: () => ({}),
        createBuffer: () => ({}),
        bufferData(_, bytes) { vertices = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength); },
        bufferSubData(_, _offset, bytes) { vertices = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength); },
        drawArrays(_, start, count) {
            if (start === 0) {
                solid = count;
                return;
            }
            assert.equal(count, 6);
            frames.push({ solid, x: vertices.getFloat32(start * 20, true),
                y: vertices.getFloat32(start * 20 + 4, true) });
        },
    }, { get: (object, name) => object[name] ?? (() => {}) });
    const canvas = {
        width: 0,
        height: 0,
        addEventListener(name, cb) {
            if (!canvasListeners.has(name)) canvasListeners.set(name, new Set());
            canvasListeners.get(name).add(cb);
        },
        removeEventListener(name, cb) {
            canvasListeners.get(name)?.delete(cb);
        },
        dispatch(name, event = {}) {
            for (const cb of canvasListeners.get(name) || []) cb(event);
        },
    };
    canvas.getContext = (...args) => { assert.deepEqual(args, ["webgl"]); return gl; };
    const wx = {
        createCanvas() { newCanvasCount += 1; return canvas; },
        getWindowInfo: () => display,
        getSystemInfoSync: () => display,
        getFileSystemManager: () => ({
            readFileSync(file) {
                assert.equal(file, "assets/player.png");
                const data = fs.readFileSync(path.join(project, file));
                return data.buffer.slice(data.byteOffset, data.byteOffset + data.byteLength);
            },
        }),
        createImage() {
            const image = {};
            Object.defineProperty(image, "src", {
                set(data) {
                    assert.deepEqual([...new Uint8Array(data, 0, 4)], [137, 80, 78, 71]);
                    queueMicrotask(() => image.onload && image.onload());
                },
            });
            return image;
        },
        showModal({ content }) { errors.push(content); },
        showToast({ title }) { toasts.push(title); },
    };
    for (const event of ["Show", "Hide", "TouchStart", "TouchMove", "TouchEnd", "TouchCancel",
        "DeviceOrientationChange"]) {
        wx["on" + event] = (cb) => { callbacks[event] = cb; };
    }
    const context = {
        require: createRequire(entry), wx, console: { error: () => {} },
        requestAnimationFrame(cb) { scheduled.set(++frameID, cb); return frameID; },
        cancelAnimationFrame(id) { scheduled.delete(id); },
    };
    if (hasWasm) {
        context.WXWebAssembly = {
            async instantiate(file, imports) {
                assert.equal(file, "/game.wasm");
                const result = await WebAssembly.instantiate(fs.readFileSync(path.join(project, "game.wasm")), imports);
                wasmMemory = result.instance.exports.memory;
                return result;
            },
        };
    }
    const ready = vm.runInNewContext(source, context, { filename: entry });
    return { ready, callbacks, canvas, canvasListeners, display, errors, frames, scheduled, toasts,
        memoryBytes: () => wasmMemory ? wasmMemory.buffer.byteLength : 0,
        numCanvases: () => newCanvasCount };
}

function testEnvelopeAndOverlay() {
    const { WebGLCanvas, parseFrame } = require(path.join(project, "runtime", "canvas"));
    const { parseEnvelope, utf8Encode, utf8Decode } = require(path.join(project, "runtime", "wasm"));

    const text = "星棱弹珠大爆破-测试123";
    assert.equal(utf8Decode(utf8Encode(text)), text, "UTF-8 pure JS roundtrip handles CJK");

    const state = new Uint8Array([1, 2, 3, 4]);
    const frame = new Uint8Array(12 + 6 * 20);
    const fv = new DataView(frame.buffer);
    fv.setUint32(0, 0x3147584e, true);
    fv.setUint32(4, 6, true);
    fv.setUint32(8, 0, true);
    const hostBytes = utf8Encode("{\"ok\":true}");
    const envBytes = new Uint8Array(16 + state.length + frame.length + hostBytes.length);
    const ev = new DataView(envBytes.buffer);
    ev.setUint32(0, 0x3145584e, true);
    ev.setUint32(4, state.length, true);
    ev.setUint32(8, frame.length, true);
    ev.setUint32(12, hostBytes.length, true);
    envBytes.set(state, 16);
    envBytes.set(frame, 16 + state.length);
    envBytes.set(hostBytes, 16 + state.length + frame.length);

    const parsed = parseEnvelope(envBytes);
    assert.deepEqual([...parsed.state], [1, 2, 3, 4]);
    assert.equal(parsed.frame.byteLength, frame.byteLength);
    assert.equal(utf8Decode(parsed.host), "{\"ok\":true}");

    let getErrorCalls = 0;
    let texUploads = 0;
    let drawCalls = 0;
    const gl = new Proxy({
        NO_ERROR: 0,
        TEXTURE_2D: 0x0de1,
        getShaderParameter: () => true,
        getProgramParameter: () => true,
        getError: () => { getErrorCalls += 1; return 0; },
        createShader: () => ({}),
        createProgram: () => ({}),
        createTexture: () => ({}),
        createBuffer: () => ({}),
        texImage2D(...args) {
            if (args.length === 6) texUploads += 1;
        },
        drawArrays() { drawCalls += 1; },
    }, { get: (o, k) => o[k] ?? (() => {}) });
    const canvas = { width: 0, height: 0, getContext: () => gl };
    const overlayCanvas = { width: 720, height: 1280 };
    const renderer = new WebGLCanvas(canvas, null, 360, 640, false, { overlay: overlayCanvas });
    renderer.resize({ left: 0, top: 0, width: 360, height: 640 }, 2);
    getErrorCalls = 0;
    for (let i = 0; i < 30; i += 1) {
        if (i === 15) renderer.markOverlayDirty();
        renderer.draw(frame);
    }
    assert.equal(getErrorCalls, 0, "draw with overlay calls gl.getError() zero times");
    assert.equal(texUploads, 2, "overlay texture uploads only initially and after markOverlayDirty()");
    assert.equal(drawCalls, 60, "each frame draws solid batch + fullscreen overlay quad");
    renderer.close();

    // Test backdrop + atlasLinear draw order and zero gl.getError()
    const atlasImg = { width: 1024, height: 1024 };
    const bg1 = { width: 720, height: 1280 };
    const bg2 = { width: 720, height: 1280 };
    const texParams = [];
    const gl2 = new Proxy({
        NO_ERROR: 0,
        TEXTURE_2D: 0x0de1,
        TEXTURE_MIN_FILTER: 0x2801,
        LINEAR_MIPMAP_LINEAR: 0x2703,
        getShaderParameter: () => true,
        getProgramParameter: () => true,
        getError: () => { getErrorCalls += 1; return 0; },
        createShader: () => ({}),
        createProgram: () => ({}),
        createTexture: () => ({}),
        createBuffer: () => ({}),
        texImage2D(...args) {
            if (args.length === 6) texUploads += 1;
        },
        texParameteri(_t, pname, param) { texParams.push([pname, param]); },
        drawArrays() { drawCalls += 1; },
    }, { get: (o, k) => o[k] ?? (() => {}) });
    texUploads = 0;
    drawCalls = 0;
    const renderer2 = new WebGLCanvas({ width: 0, height: 0, getContext: () => gl2 }, atlasImg, 360, 640, false, {
        atlasLinear: true,
        backdrop: bg1,
        overlay: overlayCanvas,
    });
    renderer2.resize({ left: 0, top: 0, width: 360, height: 640 }, 2);
    assert.ok(texParams.some(([p, v]) => p === 0x2801 && v === 0x2703), "atlasLinear uses trilinear mipmap for POT atlas");
    getErrorCalls = 0;
    for (let i = 0; i < 10; i += 1) {
        if (i === 5) renderer2.setBackdrop(bg2);
        renderer2.draw(frame);
    }
    assert.equal(getErrorCalls, 0, "draw with backdrop + overlay calls gl.getError() zero times");
    assert.equal(texUploads, 4, "atlas + bg1 + overlay init + bg2 swap");
    assert.equal(drawCalls, 30, "each frame draws backdrop + solid + overlay");

    // Test NXG2 additive blending frame
    const nxg2 = new Uint8Array(16 + 18 * 20);
    const v2 = new DataView(nxg2.buffer);
    v2.setUint32(0, 0x3247584e, true);
    v2.setUint32(4, 6, true);
    v2.setUint32(8, 6, true);
    v2.setUint32(12, 6, true);
    assert.deepEqual(parseFrame(nxg2), { headerBytes: 16, solid: 6, atlas: 6, additive: 6 });

    const blendCalls = [];
    const drawRanges = [];
    let getErrorV2 = 0;
    const gl3 = new Proxy({
        NO_ERROR: 0,
        TEXTURE_2D: 0x0de1,
        SRC_ALPHA: 0x0302,
        ONE: 1,
        ZERO: 0,
        ONE_MINUS_SRC_ALPHA: 0x0303,
        getShaderParameter: () => true,
        getProgramParameter: () => true,
        getError: () => { getErrorV2 += 1; return 0; },
        createShader: () => ({}),
        createProgram: () => ({}),
        createTexture: () => ({}),
        createBuffer: () => ({}),
        blendFuncSeparate(...args) { blendCalls.push(args); },
        drawArrays(_mode, first, count) { drawRanges.push([first, count]); },
    }, { get: (o, k) => o[k] ?? (() => {}) });
    const renderer3 = new WebGLCanvas({ width: 0, height: 0, getContext: () => gl3 }, atlasImg, 360, 640, false, {
        atlasLinear: true,
        overlay: overlayCanvas,
    });
    renderer3.resize({ left: 0, top: 0, width: 360, height: 640 }, 2);
    blendCalls.length = 0;
    drawRanges.length = 0;
    getErrorV2 = 0;
    renderer3.draw(nxg2);
    assert.equal(getErrorV2, 0, "NXG2 draw calls gl.getError() zero times");
    assert.deepEqual(drawRanges, [[0, 6], [6, 6], [12, 6], [0, 6]]);
    assert.deepEqual(blendCalls, [
        [0x0302, 1, 0, 1],
        [0x0302, 0x0303, 1, 0x0303],
    ]);
    renderer3.close();
    renderer2.close();
}

function testAdManager() {
    const { createHostAdapter } = require(path.join(project, "runtime", "minigame_host"));
    let closeCb = null;
    let audioPaused = 0;
    let audioResumed = 0;
    let interstitialShown = 0;
    const mockWx = {
        getWindowInfo: () => ({ windowWidth: 390, windowHeight: 844, pixelRatio: 2, safeArea: { top: 47, bottom: 810 } }),
        getMenuButtonBoundingClientRect: () => ({ bottom: 82 }),
        createRewardedVideoAd: () => ({
            onClose(cb) { closeCb = cb; },
            offClose(cb) { if (closeCb === cb) closeCb = null; },
            onError() {},
            offError() {},
            load: () => Promise.resolve(),
            show: () => Promise.resolve(),
        }),
        createInterstitialAd: () => ({
            show: () => { interstitialShown += 1; return Promise.resolve(); },
        }),
    };
    const adapter = createHostAdapter("wechat", { api: mockWx });
    const metrics = adapter.getScreenMetrics();
    assert.equal(metrics.safeTop, 88, "safeTop clears WeChat menu capsule");
    assert.equal(metrics.safeBottom, 34);

    const ads = adapter.createAdManager({
        enableAds: true,
        rewardAdUnitId: "adunit-reward",
        interstitialAdUnitId: "adunit-inter",
        interstitialMinRuns: 2,
        interstitialCooldownMs: 90000,
        onPauseAudio: () => { audioPaused += 1; },
        onResumeAudio: () => { audioResumed += 1; },
    });

    const results = [];
    assert.equal(ads.showRewarded("revive", (res) => results.push(res)), true);
    assert.equal(ads.showRewarded("revive", (res) => results.push(res)), false, "rejects concurrent reward ad");
    assert.equal(results[0].status, "busy");

    return Promise.resolve().then(() => {
        closeCb({ isEnded: true });
        assert.equal(results[1].status, "rewarded");
        assert.equal(audioPaused, 1);
        assert.equal(audioResumed, 1);

        ads.showRewarded("perk_all", (res) => results.push(res));
        return Promise.resolve();
    }).then(() => {
        closeCb({ isEnded: false });
        assert.equal(results[2].status, "closed");

        assert.equal(ads.maybeShowInterstitial(1, 100000), false, "skips interstitial before minRuns");
        assert.equal(ads.maybeShowInterstitial(2, 100000), true, "shows interstitial after minRuns");
        assert.equal(ads.maybeShowInterstitial(3, 120000), false, "enforces interstitial cooldown");
        assert.equal(ads.maybeShowInterstitial(4, 200000), true, "allows interstitial after cooldown");
        assert.equal(interstitialShown, 2);

        const preApproval = adapter.createAdManager({ enableAds: false, preApprovalMode: "free_trial" });
        let trialResult = null;
        preApproval.showRewarded("laser", (r) => { trialResult = r; });
        assert.equal(trialResult.status, "rewarded");
        assert.equal(trialResult.mode, "free_trial");
    });
}

async function test() {
    const pkgConfig = JSON.parse(fs.readFileSync(path.join(project, "project.config.json"), "utf8"));
    assert.equal(pkgConfig.compileType, "game");
    assert.ok(fs.existsSync(path.join(project, "game.json")));
    assert.ok(!fs.existsSync(path.join(project, "app.json")));

    const game = host();
    const { callbacks, canvas, canvasListeners, display, frames, scheduled, toasts } = game;
    callbacks.Hide();
    await game.ready;
    assert.equal(game.numCanvases(), 1);
    assert.equal(scheduled.size, 0, "startup respects a hide during Wasm load");
    assert.deepEqual(game.errors, []);
    assert.ok(game.memoryBytes() > 0, "Wasm linear memory initialized");
    callbacks.Show();
    assert.equal(canvas.width, 1680);
    assert.equal(canvas.height, 780);

    let now = 0;
    function run(count = 1) {
        for (let i = 0; i < count; i += 1) {
            assert.equal(scheduled.size, 1);
            const [[id, frame]] = scheduled;
            scheduled.delete(id);
            frame(now += 16.667);
        }
        return frames.at(-1);
    }
    function touch(event, x = 0, y = 0, identifier = 0) {
        const scale = Math.min(display.windowWidth / 360, display.windowHeight / 240);
        const clientX = (display.windowWidth - 360 * scale) / 2 + x * scale;
        const clientY = (display.windowHeight - 240 * scale) / 2 + y * scale;
        const point = event === "TouchMove" ? { pageX: clientX, pageY: clientY } : { clientX, clientY };
        callbacks[event]({ changedTouches: [{ identifier, ...point }] });
    }

    const initial = run();
    assert.deepEqual(initial, { solid: 60, x: 24, y: 108 });
    const steadyMemory = game.memoryBytes();
    touch("TouchStart", 74, 46);
    touch("TouchMove", 304, 43, 1);
    assert.equal(run(60).solid, 54, "another finger cannot move the active touch");
    touch("TouchMove", 74, 190);
    run(15);
    callbacks.Hide();
    assert.equal(scheduled.size, 0);
    const paused = frames.at(-1);
    callbacks.Show();
    now += 30000;
    const resumed = run(5);
    assert.equal(resumed.solid, paused.solid);
    for (const axis of ["x", "y"]) {
        assert.equal(Math.round(resumed[axis] * 8), Math.round(paused[axis] * 8),
            "resume discards suspended time and the old touch");
    }

    display.windowWidth = 390;
    display.windowHeight = 840;
    callbacks.DeviceOrientationChange();
    assert.equal(canvas.width, 780);
    assert.equal(canvas.height, 1680);
    touch("TouchStart", 74, 190);
    run(70);
    touch("TouchMove", 179, 186);
    assert.equal(run(70).solid, 48);
    touch("TouchMove", 190, 52);
    run(70);
    touch("TouchMove", 304, 43);
    assert.equal(run(80).solid, 42);
    assert.equal(toasts.length, 1);

    touch("TouchEnd");
    touch("TouchStart", 30, 110);
    touch("TouchCancel");
    assert.deepEqual(run(), initial, "a new touch after victory restarts the arena");

    assert.ok(canvasListeners.has("webglcontextlost"), "registers webglcontextlost listener");
    assert.ok(canvasListeners.has("webglcontextrestored"), "registers webglcontextrestored listener");
    let prevented = false;
    canvas.dispatch("webglcontextlost", { preventDefault() { prevented = true; } });
    assert.equal(prevented, true, "webglcontextlost calls preventDefault");
    assert.equal(scheduled.size, 0, "webglcontextlost pauses requestAnimationFrame");
    canvas.dispatch("webglcontextrestored", {});
    assert.equal(scheduled.size, 1, "webglcontextrestored resumes requestAnimationFrame");
    run(1);

    assert.equal(game.memoryBytes(), steadyMemory, "Wasm linear memory must not grow across frames");

    const unsupported = host(false);
    await unsupported.ready;
    assert.equal(unsupported.scheduled.size, 0);
    assert.match(unsupported.errors[0], /WXWebAssembly/);

    testEnvelopeAndOverlay();
    await testAdManager();
    console.log("PASS: WeChat Mini Game game.js, NXE1 envelope, overlay texture, AdManager, zero memory growth");
}

test().catch((error) => { console.error(error); process.exitCode = 1; });
