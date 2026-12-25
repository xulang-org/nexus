"use strict";

const assert = require("node:assert/strict");
const xz = require("../platform/webgl/xiaozhan_runtime.js");
const { OrbitController } = require("../platform/webgl/orbit.js");

async function testDetectSoftwareWebGL() {
    const makeGl = (renderer, unmasked) => ({
        RENDERER: 0x1f01,
        getParameter(p) {
            if (p === 0x1f01) return renderer;
            if (p === 0x9246) return unmasked;
            return "";
        },
        getExtension(name) {
            if (name === "WEBGL_debug_renderer_info" && unmasked) {
                return { UNMASKED_RENDERER_WEBGL: 0x9246 };
            }
            return null;
        },
    });
    assert.equal(xz.detectSoftwareWebGL(makeGl("WebKit WebGL", "ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device))")), true);
    assert.equal(xz.detectSoftwareWebGL(makeGl("llvmpipe (LLVM 15)", "")), true);
    assert.equal(xz.detectSoftwareWebGL(makeGl("Microsoft Basic Render Driver", "")), true);
    assert.equal(xz.detectSoftwareWebGL(makeGl("Apple GPU", "Apple A17 Pro GPU")), false);
    assert.equal(xz.detectSoftwareWebGL(makeGl("Adreno (TM) 740", "Qualcomm Adreno 740")), false);
    assert.equal(xz.detectSoftwareWebGL(makeGl("Mali-G715", "ARM Mali-G715")), false);
    assert.equal(xz.detectSoftwareWebGL(null), false);
}

function testTwoFingerTracker() {
    const tr = xz.createTwoFingerTracker();
    // Spread apart (放大手势): distance grows 100 -> 200 => negative zoomMilli (zoom IN)
    tr.begin([100, 300], [200, 300], [100, 300], [200, 300], 0);
    const spread = tr.step([50, 300], [250, 300], [50, 300], [250, 300], 16);
    assert.ok(spread.zoomMilli < -200, "spread apart must produce negative zoomMilli (zoom IN), got " + spread.zoomMilli);
    assert.equal(spread.panOnly, false);

    // Pinch together (缩小手势): distance shrinks 200 -> 100 => positive zoomMilli (zoom OUT)
    const pinch = tr.step([100, 300], [200, 300], [100, 300], [200, 300], 32);
    assert.ok(pinch.zoomMilli > 200, "pinch together must produce positive zoomMilli (zoom OUT), got " + pinch.zoomMilli);

    // Parallel two-finger pan: both move (+20, +10) => cosSim === 1.0 => zoomMilli === 0
    tr.begin([100, 300], [200, 320], [100, 300], [200, 320], 100);
    const pan = tr.step([120, 310], [220, 330], [120, 310], [220, 330], 116);
    assert.equal(pan.zoomMilli, 0, "parallel pan must suppress zoom");
    assert.equal(pan.panOnly, true);
    assert.equal(pan.orbitDx, 20);
    assert.equal(pan.orbitDy, 10);

    // Single-finger-held anchor guard: finger 0 still, finger 1 moves (+15, 0) => pure orbit
    tr.begin([100, 300], [200, 300], [100, 300], [200, 300], 200);
    const held = tr.step([100, 300], [215, 300], [100, 300], [215, 300], 216);
    assert.equal(held.zoomMilli, 0, "held anchor finger must not trigger zoom");
    assert.equal(held.panOnly, true);
    assert.equal(held.orbitDx, 15);
}

function testOrbitParallelGuard() {
    const oc = new OrbitController({ distance: 8 });
    oc.onPointerDown(100, 200, { pointerId: 1 });
    oc.onPointerDown(200, 200, { pointerId: 2 });
    const d0 = oc.distance;
    oc.onPointerMove(120, 210, { pointerId: 1 });
    oc.onPointerMove(220, 210, { pointerId: 2 });
    assert.equal(oc.distance, d0, "OrbitController parallel pan should not zoom");
    // Now spread apart on opposite sides
    oc.onPointerMove(60, 210, { pointerId: 1 });
    oc.onPointerMove(280, 210, { pointerId: 2 });
    assert.ok(oc.distance < d0, "OrbitController spread should zoom in");
}

function testHudGate() {
    const gate = xz.createXiaozhanHudGate();
    assert.equal(gate.shouldPaint("ui1", "10,20"), true, "initial frame must paint");
    gate.commit("ui1", "10,20");
    assert.equal(gate.shouldPaint("ui1", "10,20"), false, "unchanged frame must skip");
    assert.equal(gate.shouldPaint("ui1", "11,20"), true, "settled dynamic move updates once");
    gate.commit("ui1", "11,20");

    // During active drag/pinch: dynamic guide ring changes MUST NOT trigger HUD uploads
    gate.setInteracting(true);
    assert.equal(gate.shouldPaint("ui1", "50,60"), false, "drag must suppress dynamic HUD repaint");
    assert.equal(gate.shouldPaint("ui1", "80,90"), false, "drag must keep suppressing dynamic HUD repaint");
    // Discrete UI change still paints immediately during drag
    assert.equal(gate.shouldPaint("ui2", "80,90"), true, "discrete UI change must paint even during drag");
    gate.commit("ui2", "80,90");
    // Lifting finger snaps dynamic signature once
    gate.setInteracting(false);
    assert.equal(gate.shouldPaint("ui2", "99,99"), true, "lifting finger must snap dynamic guide");
    gate.commit("ui2", "99,99");
    assert.equal(gate.shouldPaint("ui2", "99,99"), false);
}

function testScheduler() {
    let fpsSet = 0;
    let active = true;
    let dirty = true;
    let clock = 0;
    let rafId = 0;
    const rafQueue = new Map();
    const timerQueue = [];
    const budgetEvents = [];
    let drawCost = 5;

    const dyMock = {
        setPreferredFramesPerSecond(fps) { fpsSet = fps; },
    };

    const sched = xz.createXiaozhanScheduler({
        dyApi: dyMock,
        softwareGl: false,
        targetFps: 60,
        softwareYieldMs: 200,
        degradeMs: 24,
        recoverMs: 13.5,
        degradeFrames: 5,
        recoverFrames: 5,
        minScaleChangeIntervalMs: 100,
        now: () => clock,
        requestFrame(cb) { const id = ++rafId; rafQueue.set(id, cb); return id; },
        cancelFrame(id) { rafQueue.delete(id); },
        setTimer(cb, ms) { const t = { cb, ms, cleared: false }; timerQueue.push(t); return t; },
        clearTimer(t) { if (t) t.cleared = true; },
        isReady: () => true,
        isActive: () => active,
        isDirty: () => dirty,
        onFrame() { clock += drawCost; },
        onScaleChange(scale, skip) { budgetEvents.push({ scale, skip }); },
    });

    assert.equal(fpsSet, 60);

    const stepRaf = (dt) => {
        assert.equal(rafQueue.size, 1, "expected 1 queued rAF");
        const [[id, cb]] = rafQueue;
        rafQueue.delete(id);
        clock += dt;
        cb(clock);
    };

    sched.start();
    // Single 60ms spike MUST NOT lock hardware GPU into setTimeout(200)!
    stepRaf(60);
    assert.equal(timerQueue.length, 0, "hardware GPU must never yield via setTimeout on a spike");
    assert.equal(rafQueue.size, 1, "hardware GPU stays on native rAF");

    // Idle sleep at 0% GPU
    active = false;
    dirty = false;
    stepRaf(16);
    assert.equal(rafQueue.size, 0, "idle frame must sleep at 0% GPU");
    assert.equal(timerQueue.length, 0);

    // Wake immediately schedules rAF
    active = true;
    sched.wake();
    assert.equal(rafQueue.size, 1);

    // Sustained slow frames trigger adaptive downscale 1.0 -> 0.85 -> 0.72
    drawCost = 30;
    for (let i = 0; i < 12; i += 1) stepRaf(16);
    assert.ok(budgetEvents.length >= 1, "sustained slow frames should downscale");
    assert.equal(budgetEvents[0].scale, 0.85);
    assert.equal(budgetEvents[0].skip, 1);

    // Sustained fast frames recover back to 1.0 (handles 1 or 2 downscale steps)
    drawCost = 4;
    clock += 200;
    for (let i = 0; i < 50; i += 1) stepRaf(8);
    assert.equal(sched.getMetrics().renderScale, 1.0, "sustained fast frames should recover to 1.0");

    // Software WebGL yields cleanly via setTimeout(200)
    sched.setSoftwareGl(true);
    stepRaf(16);
    assert.equal(timerQueue.length, 1);
    assert.equal(timerQueue[0].ms, 200);
    assert.equal(rafQueue.size, 0);
    sched.stop();
}

function testInputDedupAndMultiTouch() {
    // Test 1: mode "auto" with canvas.addEventListener + dyApi.onTouch* MUST prefer pointer mode
    // and never register competing dy.onTouch* listeners that could suppress pointer events.
    const touchHandlers = {};
    const ptrHandlers = {};
    let touchHookCalls = 0;
    const events = [];
    let clock = 1000;
    const dyApi = {
        onTouchStart(fn) { touchHookCalls += 1; touchHandlers.start = fn; },
        onTouchMove(fn) { touchHookCalls += 1; touchHandlers.move = fn; },
        onTouchEnd(fn) { touchHookCalls += 1; touchHandlers.end = fn; },
        onTouchCancel(fn) { touchHookCalls += 1; touchHandlers.cancel = fn; },
        offTouchStart() {}, offTouchMove() {}, offTouchEnd() {}, offTouchCancel() {},
    };
    const canvas = {
        addEventListener(k, fn) { ptrHandlers[k] = fn; },
        removeEventListener() {},
        getBoundingClientRect: () => ({ left: 10, top: 20, width: 390, height: 760 }),
    };

    const ptrInp = xz.createXiaozhanInput({
        canvas,
        dyApi,
        now: () => clock,
        onEvent(type, cx, cy, id) { events.push({ type, cx, cy, id }); },
    });
    assert.equal(ptrInp.isTouchBound(), false, "auto mode with canvas addEventListener must not bind dy.onTouch*");
    assert.equal(ptrInp.getMode(), "pointer");
    assert.equal(touchHookCalls, 0, "dy.onTouch* must not be registered in pointer mode");

    ptrHandlers.pointerdown({ pointerId: 1, clientX: 100, clientY: 200, timeStamp: clock });
    ptrHandlers.pointermove({ pointerId: 1, clientX: 140, clientY: 220, timeStamp: clock + 16 });
    ptrHandlers.pointerup({ pointerId: 1, clientX: 140, clientY: 220, timeStamp: clock + 32 });
    assert.equal(events.length, 3);
    assert.equal(events[0].type, "down");
    assert.equal(events[1].type, "move");
    assert.equal(events[2].type, "up");
    assert.equal(ptrInp.getActiveCount(), 0);
    const uv = ptrInp.toCanvasUV(205, 400);
    assert.ok(Math.abs(uv.x - 0.5) < 1e-6 && Math.abs(uv.y - 0.5) < 1e-6);
    ptrInp.dispose();

    // Test 2: touch mode (or native minigame without canvas.addEventListener) accepts array-like TouchList
    // and handles ByteDance-style touchend with empty changedTouches.
    const touchEvents = [];
    const touchHandlers2 = {};
    const dyApi2 = {
        onTouchStart(fn) { touchHandlers2.start = fn; },
        onTouchMove(fn) { touchHandlers2.move = fn; },
        onTouchEnd(fn) { touchHandlers2.end = fn; },
        onTouchCancel(fn) { touchHandlers2.cancel = fn; },
        offTouchStart() {}, offTouchMove() {}, offTouchEnd() {}, offTouchCancel() {},
    };
    const touchInp = xz.createXiaozhanInput({
        canvas: { getBoundingClientRect: () => ({ left: 10, top: 20, width: 390, height: 760 }) },
        dyApi: dyApi2,
        now: () => clock,
        onEvent(type, cx, cy, id) { touchEvents.push({ type, cx, cy, id }); },
    });
    assert.equal(touchInp.isTouchBound(), true);
    assert.equal(touchInp.getMode(), "touch");

    // Array-like TouchList (not an Array)
    const touchList1 = { 0: { identifier: 0, screenX: 100, screenY: 200 }, length: 1 };
    touchHandlers2.start({ timeStamp: clock, changedTouches: touchList1, touches: touchList1 });
    assert.equal(touchEvents.length, 1);
    assert.equal(touchEvents[0].type, "down");
    assert.equal(touchEvents[0].id, 1);
    assert.equal(touchInp.getActiveCount(), 1);

    // ByteDance empty changedTouches + empty touches on touchend => lifts finger 0
    touchHandlers2.end({ timeStamp: clock + 10, changedTouches: [], touches: [] });
    assert.equal(touchEvents.length, 2);
    assert.equal(touchEvents[1].type, "up");
    assert.equal(touchEvents[1].id, 1);
    assert.equal(touchInp.getActiveCount(), 0);

    // Multi-finger touchend with empty changedTouches lifts only disappeared finger
    touchHandlers2.start({
        timeStamp: clock + 20,
        changedTouches: [{ identifier: 0, screenX: 100, screenY: 200 }, { identifier: 1, pageX: 220, pageY: 200 }],
    });
    assert.equal(touchInp.getActiveCount(), 2);
    touchHandlers2.end({
        timeStamp: clock + 30,
        changedTouches: [],
        touches: [{ identifier: 1, pageX: 220, pageY: 200 }],
    });
    assert.equal(touchInp.getActiveCount(), 1);
    assert.equal(touchEvents[touchEvents.length - 1].type, "up");
    assert.equal(touchEvents[touchEvents.length - 1].id, 1);
    touchHandlers2.cancel({ timeStamp: clock + 40, changedTouches: [], touches: [] });
    assert.equal(touchInp.getActiveCount(), 0);
    touchInp.dispose();
}

async function testCloudArchive() {
    let savedCount = 0;
    let loadCalls = 0;
    const dyApi = {
        loadArchive() {
            loadCalls += 1;
            return Promise.resolve({ ok: true, code: 0, exist: true, archive: JSON.stringify({ edition: 3, partColors: 7 }) });
        },
        saveArchive() {
            savedCount += 1;
            return Promise.resolve({ ok: true, code: 0, updateTime: Date.now() });
        },
    };
    const arc = xz.createXiaozhanCloudArchive({ dyApi, minIntervalMs: 3100 });
    // Before load completes, save is blocked
    arc.scheduleSave(() => JSON.stringify({ edition: 1 }));
    assert.equal(savedCount, 0, "must not save before load succeeds");

    let loaded = null;
    await arc.load((data) => { loaded = data; });
    assert.equal(loadCalls, 1);
    assert.deepEqual(loaded, { edition: 3, partColors: 7 });

    arc.scheduleSave(() => JSON.stringify({ edition: 5 }));
    await Promise.resolve();
    assert.equal(savedCount, 1);

    // Second save within 3100ms is coalesced
    arc.scheduleSave(() => JSON.stringify({ edition: 4 }));
    assert.equal(savedCount, 1);
    arc.dispose();
}

(async () => {
    await testDetectSoftwareWebGL();
    testTwoFingerTracker();
    testOrbitParallelGuard();
    testHudGate();
    testScheduler();
    testInputDedupAndMultiTouch();
    await testCloudArchive();
    console.log("PASS: Nexus Douyin Xiaozhan runtime (softwareGL, pinch/orbit, HUD gate, adaptive rAF scheduler, input dedup, cloud archive)");
})().catch((err) => {
    console.error(err);
    process.exitCode = 1;
});
