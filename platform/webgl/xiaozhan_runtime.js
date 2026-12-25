(function () {
"use strict";

var SOFTWARE_GL_RE = /swiftshader|llvmpipe|software|basic render/i;

function isFiniteNum(v) {
    return typeof v === "number" && Number.isFinite(v);
}

function nowMs() {
    if (typeof performance !== "undefined" && performance && typeof performance.now === "function") {
        return performance.now();
    }
    return Date.now();
}

function detectSoftwareWebGL(gl) {
    if (!gl || typeof gl.getParameter !== "function") return false;
    try {
        var info = "";
        if (typeof gl.RENDERER === "number") {
            info = String(gl.getParameter(gl.RENDERER) || "");
        }
        if (typeof gl.getExtension === "function") {
            var dbg = gl.getExtension("WEBGL_debug_renderer_info");
            if (dbg && dbg.UNMASKED_RENDERER_WEBGL) {
                info += " " + String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) || "");
            }
        }
        return SOFTWARE_GL_RE.test(info);
    } catch (_err) {
        return false;
    }
}

function createTwoFingerTracker(options) {
    var opts = options || {};
    var parallelCos = isFiniteNum(opts.parallelCos) ? opts.parallelCos : 0.55;
    var minDist = isFiniteNum(opts.minDist) ? opts.minDist : 8;
    var deadzoneMilli = isFiniteNum(opts.deadzoneMilli) ? opts.deadzoneMilli : 4;
    var maxStepMilli = isFiniteNum(opts.maxStepMilli) ? opts.maxStepMilli : 350;

    var pinchDist = 0;
    var start0 = null;
    var start1 = null;
    var prev0 = null;
    var prev1 = null;
    var vel0 = 0;
    var vel1 = 0;
    var movedAt0 = 0;
    var movedAt1 = 0;
    var active = false;

    function clientDist(c0, c1) {
        return Math.hypot(c1[0] - c0[0], c1[1] - c0[1]);
    }

    function reset() {
        pinchDist = 0;
        start0 = null;
        start1 = null;
        prev0 = null;
        prev1 = null;
        vel0 = 0;
        vel1 = 0;
        movedAt0 = 0;
        movedAt1 = 0;
        active = false;
    }

    function begin(p0, p1, c0, c1, ts) {
        var t = isFiniteNum(ts) ? ts : nowMs();
        pinchDist = clientDist(c0, c1);
        start0 = [p0[0], p0[1]];
        start1 = [p1[0], p1[1]];
        prev0 = [p0[0], p0[1]];
        prev1 = [p1[0], p1[1]];
        vel0 = 0;
        vel1 = 0;
        movedAt0 = t;
        movedAt1 = t;
        active = true;
    }

    function step(p0, p1, c0, c1, ts) {
        if (!active || !prev0 || !prev1 || !start0 || !start1) {
            begin(p0, p1, c0, c1, ts);
            return { zoomMilli: 0, orbitDx: 0, orbitDy: 0, panOnly: false };
        }
        var t = isFiniteNum(ts) ? ts : nowMs();
        var d = clientDist(c0, c1);
        var dx0 = p0[0] - prev0[0];
        var dy0 = p0[1] - prev0[1];
        var dx1 = p1[0] - prev1[0];
        var dy1 = p1[1] - prev1[1];
        var step0 = Math.hypot(dx0, dy0);
        var step1 = Math.hypot(dx1, dy1);
        var cum0 = Math.hypot(p0[0] - start0[0], p0[1] - start0[1]);
        var cum1 = Math.hypot(p1[0] - start1[0], p1[1] - start1[1]);

        if (step0 > 0.01) {
            vel0 = vel0 * 0.5 + step0;
            movedAt0 = t;
        } else if (t - movedAt0 > 28) {
            vel0 *= 0.4;
        }
        if (step1 > 0.01) {
            vel1 = vel1 * 0.5 + step1;
            movedAt1 = t;
        } else if (t - movedAt1 > 28) {
            vel1 *= 0.4;
        }

        prev0 = [p0[0], p0[1]];
        prev1 = [p1[0], p1[1]];

        // Single-finger-held anchor guard: emit pure orbit with zero accidental zoom.
        var finger0Held = (cum0 <= 10.0 && cum1 >= 4.0 && cum0 < cum1 * 0.30) ||
            (t - movedAt0 > 32 && vel0 < 1.2 && step1 >= 1.5) ||
            (step1 >= 1.8 && step0 < Math.max(1.2, step1 * 0.26));
        var finger1Held = !finger0Held && (
            (cum1 <= 10.0 && cum0 >= 4.0 && cum1 < cum0 * 0.30) ||
            (t - movedAt1 > 32 && vel1 < 1.2 && step0 >= 1.5) ||
            (step0 >= 1.8 && step1 < Math.max(1.2, step0 * 0.26))
        );
        if (finger0Held) {
            pinchDist = d;
            return { zoomMilli: 0, orbitDx: dx1, orbitDy: dy1, panOnly: true };
        }
        if (finger1Held) {
            pinchDist = d;
            return { zoomMilli: 0, orbitDx: dx0, orbitDy: dy0, panOnly: true };
        }

        var orbitDx = (dx0 + dx1) * 0.5;
        var orbitDy = (dy0 + dy1) * 0.5;
        var cosSim = (step0 > 0.2 && step1 > 0.2) ? ((dx0 * dx1 + dy0 * dy1) / (step0 * step1)) : 0.0;
        var zoomMilli = 0;
        var panOnly = false;
        if (cosSim > parallelCos) {
            // Parallel two-finger pan: suppress zoom drift.
            pinchDist = d;
            panOnly = true;
        } else if (pinchDist > minDist && d > minDist) {
            // Spread apart (d > pinchDist) => negative zoomMilli (zoom IN / bigger).
            // Pinch together (d < pinchDist) => positive zoomMilli (zoom OUT / smaller).
            var dm = Math.round(Math.log(pinchDist / d) * 1000);
            if (Math.abs(dm) >= deadzoneMilli) {
                zoomMilli = dm > maxStepMilli ? maxStepMilli : (dm < -maxStepMilli ? -maxStepMilli : dm);
                pinchDist = d;
            }
        } else {
            pinchDist = d;
        }
        return { zoomMilli: zoomMilli, orbitDx: orbitDx, orbitDy: orbitDy, panOnly: panOnly };
    }

    return {
        reset: reset,
        begin: begin,
        step: step,
        isActive: function () { return active; },
    };
}

function createXiaozhanHudGate() {
    var dirty = true;
    var interacting = false;
    var lastUiSig = "";
    var lastDynamicSig = "";
    var hasCommitted = false;

    function markDirty() {
        dirty = true;
    }

    function setInteracting(flag) {
        var next = Boolean(flag);
        if (interacting && !next) {
            // Finger lifted: allow dynamic overlays (e.g. guide rings) to snap once.
            interacting = false;
            return;
        }
        interacting = next;
    }

    function shouldPaint(uiSig, dynamicSig) {
        if (!hasCommitted || dirty) return true;
        var u = uiSig === undefined || uiSig === null ? "" : String(uiSig);
        if (u !== lastUiSig) return true;
        if (interacting) return false;
        var d = dynamicSig === undefined || dynamicSig === null ? "" : String(dynamicSig);
        return d !== lastDynamicSig;
    }

    function commit(uiSig, dynamicSig) {
        dirty = false;
        hasCommitted = true;
        lastUiSig = uiSig === undefined || uiSig === null ? "" : String(uiSig);
        lastDynamicSig = dynamicSig === undefined || dynamicSig === null ? "" : String(dynamicSig);
    }

    function reset() {
        dirty = true;
        interacting = false;
        lastUiSig = "";
        lastDynamicSig = "";
        hasCommitted = false;
    }

    return {
        markDirty: markDirty,
        setInteracting: setInteracting,
        isInteracting: function () { return interacting; },
        isDirty: function () { return dirty; },
        shouldPaint: shouldPaint,
        commit: commit,
        reset: reset,
    };
}

function createXiaozhanScheduler(options) {
    var opts = options || {};
    var dyApi = opts.dyApi || (typeof dy !== "undefined" ? dy : null);
    var rafFn = typeof opts.requestFrame === "function"
        ? opts.requestFrame
        : (typeof requestAnimationFrame === "function" ? function (cb) { return requestAnimationFrame(cb); } : function (cb) { return setTimeout(function () { cb(nowMs()); }, 16); });
    var cafFn = typeof opts.cancelFrame === "function"
        ? opts.cancelFrame
        : (typeof cancelAnimationFrame === "function" ? function (id) { cancelAnimationFrame(id); } : function (id) { clearTimeout(id); });
    var setTimerFn = typeof opts.setTimer === "function" ? opts.setTimer : setTimeout;
    var clearTimerFn = typeof opts.clearTimer === "function" ? opts.clearTimer : clearTimeout;
    var clockFn = typeof opts.now === "function" ? opts.now : nowMs;

    var targetFps = isFiniteNum(opts.targetFps) ? opts.targetFps : 60;
    var softwareYieldMs = isFiniteNum(opts.softwareYieldMs) ? opts.softwareYieldMs : 200;
    var degradeMs = isFiniteNum(opts.degradeMs) ? opts.degradeMs : 24;
    var recoverMs = isFiniteNum(opts.recoverMs) ? opts.recoverMs : 13.5;
    var degradeFrames = isFiniteNum(opts.degradeFrames) ? Math.max(1, opts.degradeFrames | 0) : 20;
    var recoverFrames = isFiniteNum(opts.recoverFrames) ? Math.max(1, opts.recoverFrames | 0) : 60;
    var scaleSteps = Array.isArray(opts.scaleSteps) && opts.scaleSteps.length > 0 ? opts.scaleSteps.slice() : [1.0, 0.85, 0.72];
    var minScaleIntervalMs = isFiniteNum(opts.minScaleChangeIntervalMs) ? opts.minScaleChangeIntervalMs : 1500;

    var isReadyFn = typeof opts.isReady === "function" ? opts.isReady : function () { return true; };
    var isActiveFn = typeof opts.isActive === "function" ? opts.isActive : function () { return false; };
    var isDirtyFn = typeof opts.isDirty === "function" ? opts.isDirty : function () { return false; };
    var onFrameFn = typeof opts.onFrame === "function" ? opts.onFrame : function () {};
    var onScaleChangeFn = typeof opts.onScaleChange === "function" ? opts.onScaleChange : null;

    var softwareGl = Boolean(opts.softwareGl);
    var paused = true;
    var frameId = null;
    var yieldTimer = null;
    var yielding = false;
    var lastFrameAt = 0;
    var sleptSinceLast = true;
    var emaFrameMs = 16.667;
    var emaDrawMs = 0;
    var slowStreak = 0;
    var fastStreak = 0;
    var scaleIndex = 0;
    var lastScaleChangeAt = -1e12;
    var frameCount = 0;

    if (dyApi && typeof dyApi.setPreferredFramesPerSecond === "function") {
        try { dyApi.setPreferredFramesPerSecond(targetFps); } catch (_e0) {}
    }

    function applyBudget(nextIdx, ts) {
        if (nextIdx === scaleIndex) return;
        scaleIndex = nextIdx;
        lastScaleChangeAt = ts;
        slowStreak = 0;
        fastStreak = 0;
        if (onScaleChangeFn) {
            onScaleChangeFn(scaleSteps[scaleIndex], scaleIndex);
        }
    }

    function scheduleNext() {
        if (paused || frameId !== null || yieldTimer !== null) return;
        frameId = rafFn(tick);
    }

    function stop() {
        if (frameId !== null) {
            cafFn(frameId);
            frameId = null;
        }
        if (yieldTimer !== null) {
            clearTimerFn(yieldTimer);
            yieldTimer = null;
        }
        yielding = false;
        sleptSinceLast = true;
        lastFrameAt = 0;
    }

    function setPaused(nextPaused) {
        var flag = Boolean(nextPaused);
        if (paused === flag) return;
        paused = flag;
        if (paused) {
            stop();
        } else {
            sleptSinceLast = true;
            lastFrameAt = 0;
            scheduleNext();
        }
    }

    function setSoftwareGl(flag) {
        softwareGl = Boolean(flag);
        if (softwareGl && scaleIndex !== 0) {
            applyBudget(0, clockFn());
        }
    }

    function wake() {
        if (paused || yielding || frameId !== null) return;
        if (yieldTimer !== null) {
            clearTimerFn(yieldTimer);
            yieldTimer = null;
        }
        scheduleNext();
    }

    function start() {
        setPaused(false);
    }

    function tick(timestamp) {
        frameId = null;
        if (yieldTimer !== null) {
            clearTimerFn(yieldTimer);
            yieldTimer = null;
        }
        yielding = false;
        if (paused) return;

        var ts = isFiniteNum(timestamp) ? timestamp : clockFn();
        var frameDtMs = (!sleptSinceLast && lastFrameAt > 0) ? Math.max(0, ts - lastFrameAt) : 16.667;
        var dtSec = Math.max(0.001, Math.min(0.05, frameDtMs / 1000));
        var wasSlept = sleptSinceLast;
        lastFrameAt = ts;
        sleptSinceLast = false;

        var ready = Boolean(isReadyFn());
        if (ready && !isActiveFn() && !isDirtyFn()) {
            // Static idle: sleep at 0% GPU until wake().
            sleptSinceLast = true;
            lastFrameAt = 0;
            return;
        }

        var drawStart = clockFn();
        onFrameFn(dtSec, ts);
        var drawMs = Math.max(0, clockFn() - drawStart);
        frameCount += 1;

        if (!softwareGl && !wasSlept && ready) {
            var sampleFrame = Math.min(100, frameDtMs);
            emaFrameMs = emaFrameMs * 0.85 + sampleFrame * 0.15;
            emaDrawMs = emaDrawMs * 0.85 + drawMs * 0.15;

            if (ts - lastScaleChangeAt >= minScaleIntervalMs) {
                if (emaFrameMs > degradeMs || emaDrawMs > degradeMs) {
                    slowStreak += 1;
                    fastStreak = 0;
                    if (slowStreak >= degradeFrames && scaleIndex < scaleSteps.length - 1) {
                        applyBudget(scaleIndex + 1, ts);
                    }
                } else if (emaFrameMs < recoverMs && emaDrawMs < recoverMs) {
                    fastStreak += 1;
                    slowStreak = 0;
                    if (fastStreak >= recoverFrames && scaleIndex > 0) {
                        applyBudget(scaleIndex - 1, ts);
                    }
                } else {
                    slowStreak = 0;
                    fastStreak = 0;
                }
            }
        }

        if (ready && !isActiveFn() && !isDirtyFn()) {
            sleptSinceLast = true;
            lastFrameAt = 0;
            return;
        }

        if (softwareGl) {
            // Only software WebGL (e.g. headless SwiftShader selftest) yields so touch drains cleanly.
            yielding = true;
            yieldTimer = setTimerFn(function () {
                yieldTimer = null;
                yielding = false;
                scheduleNext();
            }, softwareYieldMs);
        } else {
            scheduleNext();
        }
    }

    function getMetrics() {
        return {
            softwareGl: softwareGl,
            paused: paused,
            frameCount: frameCount,
            emaFrameMs: emaFrameMs,
            emaDrawMs: emaDrawMs,
            scaleIndex: scaleIndex,
            renderScale: scaleSteps[scaleIndex],
            shadowSkipFrames: scaleIndex,
        };
    }

    return {
        setSoftwareGl: setSoftwareGl,
        setPaused: setPaused,
        start: start,
        stop: stop,
        wake: wake,
        getMetrics: getMetrics,
    };
}

function createXiaozhanInput(options) {
    var opts = options || {};
    var canvas = opts.canvas || null;
    var dyApi = opts.dyApi || (typeof dy !== "undefined" ? dy : null);
    var onEvent = typeof opts.onEvent === "function" ? opts.onEvent : function () {};
    var mode = opts.mode || "auto";
    var touchDedupMs = isFiniteNum(opts.touchDedupMs) ? opts.touchDedupMs : 600;
    var clockFn = typeof opts.now === "function" ? opts.now : nowMs;

    var activeTouches = new Map();
    var lastNativeTouchMs = -1e12;
    var touchBound = false;
    var pointerBound = false;

    function toList(v) {
        return (v && typeof v.length === "number" && v.length > 0) ? v : null;
    }

    function readTouchXY(touch) {
        var cx = isFiniteNum(touch.clientX) ? touch.clientX : (isFiniteNum(touch.pageX) ? touch.pageX : (isFiniteNum(touch.screenX) ? touch.screenX : NaN));
        var cy = isFiniteNum(touch.clientY) ? touch.clientY : (isFiniteNum(touch.pageY) ? touch.pageY : (isFiniteNum(touch.screenY) ? touch.screenY : NaN));
        return [cx, cy];
    }

    function toCanvasUV(clientX, clientY) {
        if (!canvas || typeof canvas.getBoundingClientRect !== "function") return null;
        var rect = canvas.getBoundingClientRect();
        if (!rect || !(rect.width > 0) || !(rect.height > 0)) return null;
        var u = (clientX - rect.left) / rect.width;
        var v = (clientY - rect.top) / rect.height;
        if (!Number.isFinite(u) || !Number.isFinite(v)) return null;
        return { x: u, y: v };
    }

    function emit(type, clientX, clientY, pointerId, timeStamp) {
        if (!Number.isFinite(clientX) || !Number.isFinite(clientY)) return;
        if (type === "down" || type === "move") {
            activeTouches.set(pointerId, { clientX: clientX, clientY: clientY });
        } else {
            activeTouches.delete(pointerId);
        }
        onEvent(type, clientX, clientY, pointerId, timeStamp, activeTouches);
    }

    function handleNativeTouch(type, ev) {
        var ts = (ev && isFiniteNum(ev.timeStamp)) ? ev.timeStamp : clockFn();
        var list = toList(ev && ev.changedTouches);
        var emitted = 0;
        if (!list && (type === "up" || type === "cancel")) {
            if (activeTouches.size > 0) {
                var remaining = toList(ev && ev.touches);
                var keepIds = Object.create(null);
                if (remaining) {
                    for (var r = 0; r < remaining.length; r += 1) {
                        var rt = remaining[r];
                        if (!rt) continue;
                        var remRawId = isFiniteNum(rt.identifier) ? rt.identifier : r;
                        keepIds[String(remRawId + 1)] = true;
                    }
                }
                var trackedIds = Array.from(activeTouches.keys());
                for (var k = 0; k < trackedIds.length; k += 1) {
                    var tid = trackedIds[k];
                    if (keepIds[String(tid)]) continue;
                    var prev = activeTouches.get(tid);
                    emit(type, prev ? prev.clientX : 0, prev ? prev.clientY : 0, tid, ts);
                    emitted += 1;
                }
            }
            if (emitted > 0) lastNativeTouchMs = clockFn();
            return;
        }
        if (!list) return;
        for (var i = 0; i < list.length; i += 1) {
            var t = list[i];
            if (!t) continue;
            var xy = readTouchXY(t);
            if (!Number.isFinite(xy[0]) || !Number.isFinite(xy[1])) continue;
            var rawId = isFiniteNum(t.identifier) ? t.identifier : i;
            var pid = rawId + 1;
            emit(type, xy[0], xy[1], pid, ts);
            emitted += 1;
        }
        if (emitted > 0) lastNativeTouchMs = clockFn();
    }

    function onTouchStart(ev) { handleNativeTouch("down", ev); }
    function onTouchMove(ev) { handleNativeTouch("move", ev); }
    function onTouchEnd(ev) { handleNativeTouch("up", ev); }
    function onTouchCancel(ev) { handleNativeTouch("cancel", ev); }

    function makePointerListener(type) {
        return function (ev) {
            if (!ev) return;
            // Suppress duplicated synthesized pointer events shortly after native dy.onTouch*.
            if (touchBound && (clockFn() - lastNativeTouchMs) < touchDedupMs) return;
            var pid = isFiniteNum(ev.pointerId) ? ev.pointerId : 1;
            var ts = isFiniteNum(ev.timeStamp) ? ev.timeStamp : clockFn();
            emit(type, ev.clientX, ev.clientY, pid, ts);
        };
    }

    var onPointerDown = makePointerListener("down");
    var onPointerMove = makePointerListener("move");
    var onPointerUp = makePointerListener("up");
    var onPointerCancel = makePointerListener("cancel");

    if (mode !== "touch" && canvas && typeof canvas.addEventListener === "function") {
        canvas.addEventListener("pointerdown", onPointerDown);
        canvas.addEventListener("pointermove", onPointerMove);
        canvas.addEventListener("pointerup", onPointerUp);
        canvas.addEventListener("pointercancel", onPointerCancel);
        pointerBound = true;
    }

    if ((mode === "touch" || (mode === "auto" && !pointerBound)) &&
        dyApi && typeof dyApi.onTouchStart === "function" && typeof dyApi.onTouchMove === "function" &&
        typeof dyApi.onTouchEnd === "function" && typeof dyApi.onTouchCancel === "function") {
        dyApi.onTouchStart(onTouchStart);
        dyApi.onTouchMove(onTouchMove);
        dyApi.onTouchEnd(onTouchEnd);
        dyApi.onTouchCancel(onTouchCancel);
        touchBound = true;
    }

    function cancelAll() {
        var ids = Array.from(activeTouches.keys());
        var ts = clockFn();
        for (var i = 0; i < ids.length; i += 1) {
            var id = ids[i];
            var prev = activeTouches.get(id);
            activeTouches.delete(id);
            onEvent("cancel", prev ? prev.clientX : 0, prev ? prev.clientY : 0, id, ts, activeTouches);
        }
    }

    function dispose() {
        if (touchBound && dyApi) {
            if (typeof dyApi.offTouchStart === "function") dyApi.offTouchStart(onTouchStart);
            if (typeof dyApi.offTouchMove === "function") dyApi.offTouchMove(onTouchMove);
            if (typeof dyApi.offTouchEnd === "function") dyApi.offTouchEnd(onTouchEnd);
            if (typeof dyApi.offTouchCancel === "function") dyApi.offTouchCancel(onTouchCancel);
            touchBound = false;
        }
        if (pointerBound && canvas && typeof canvas.removeEventListener === "function") {
            canvas.removeEventListener("pointerdown", onPointerDown);
            canvas.removeEventListener("pointermove", onPointerMove);
            canvas.removeEventListener("pointerup", onPointerUp);
            canvas.removeEventListener("pointercancel", onPointerCancel);
            pointerBound = false;
        }
        activeTouches.clear();
    }

    return {
        toCanvasUV: toCanvasUV,
        cancelAll: cancelAll,
        dispose: dispose,
        isTouchBound: function () { return touchBound; },
        getMode: function () { return touchBound ? "touch" : (pointerBound ? "pointer" : "none"); },
        getActiveCount: function () { return activeTouches.size; },
    };
}

function createXiaozhanCloudArchive(options) {
    var opts = options || {};
    var dyApi = opts.dyApi || (typeof dy !== "undefined" ? dy : null);
    var minIntervalMs = isFiniteNum(opts.minIntervalMs) ? opts.minIntervalMs : 3100;
    var logger = typeof opts.logger === "function" ? opts.logger : function () {};

    var ready = false;
    var dirty = false;
    var saving = false;
    var destroyed = false;
    var lastSaveMs = 0;
    var saveTimer = null;
    var lastSerializeFn = null;

    function load(onLoaded) {
        if (!dyApi || typeof dyApi.loadArchive !== "function") return Promise.resolve(false);
        return dyApi.loadArchive().then(function (res) {
            if (destroyed) return false;
            if (!res || !res.ok) return false;
            ready = true;
            if (res.exist && res.archive && typeof onLoaded === "function") {
                try {
                    var parsed = JSON.parse(res.archive);
                    if (parsed && typeof parsed === "object") onLoaded(parsed);
                } catch (_err) {}
            }
            return true;
        }).catch(function () { return false; });
    }

    function flush() {
        if (destroyed || !ready || !dirty || saving || !lastSerializeFn) return;
        if (!dyApi || typeof dyApi.saveArchive !== "function") return;
        var waitMs = minIntervalMs - (Date.now() - lastSaveMs);
        if (waitMs > 0) {
            if (!saveTimer) {
                saveTimer = setTimeout(function () {
                    saveTimer = null;
                    flush();
                }, waitMs);
            }
            return;
        }
        dirty = false;
        saving = true;
        lastSaveMs = Date.now();
        var payload = "";
        try {
            payload = String(lastSerializeFn());
        } catch (_err) {
            saving = false;
            return;
        }
        dyApi.saveArchive(payload).then(function (res) {
            if (!res || !res.ok) {
                dirty = true;
                if (res) logger("saveArchive failed", res.code, res.logid || "");
            }
        }).catch(function () {
            dirty = true;
        }).finally(function () {
            saving = false;
            if (dirty && !saveTimer && !destroyed) {
                saveTimer = setTimeout(function () {
                    saveTimer = null;
                    flush();
                }, minIntervalMs);
            }
        });
    }

    function scheduleSave(serializeFn) {
        if (typeof serializeFn === "function") lastSerializeFn = serializeFn;
        dirty = true;
        flush();
    }

    function dispose() {
        destroyed = true;
        if (saveTimer) {
            clearTimeout(saveTimer);
            saveTimer = null;
        }
    }

    return {
        load: load,
        scheduleSave: scheduleSave,
        isReady: function () { return ready; },
        dispose: dispose,
    };
}

function createXiaozhanLifecycle(options) {
    var opts = options || {};
    var dyApi = opts.dyApi || (typeof dy !== "undefined" ? dy : null);
    var win = opts.win || (typeof window !== "undefined" ? window : null);
    var onState = typeof opts.onState === "function" ? opts.onState : function () {};
    var onSafeArea = typeof opts.onSafeArea === "function" ? opts.onSafeArea : function () {};
    var onResize = typeof opts.onResize === "function" ? opts.onResize : function () {};
    var onDispose = typeof opts.onDispose === "function" ? opts.onDispose : function () {};
    var onRestore = typeof opts.onRestore === "function" ? opts.onRestore : function () {};

    var feedReadyCb = (typeof opts.feedReady === "function")
        ? opts.feedReady
        : ((dyApi && typeof dyApi.deferFeedReady === "function") ? dyApi.deferFeedReady() : function () {});
    var readySent = false;
    var safeAreaSub = null;

    if (dyApi && typeof dyApi.watchSafeArea === "function") {
        safeAreaSub = dyApi.watchSafeArea(onSafeArea);
    }

    function handleResize() {
        if ((!safeAreaSub || !safeAreaSub.supportsChanges) && dyApi && typeof dyApi.refreshSafeArea === "function") {
            onSafeArea(dyApi.refreshSafeArea());
        }
        onResize();
    }

    function handlePageHide(ev) {
        if (ev && ev.persisted) return;
        dispose();
        onDispose();
    }

    function handlePageShow(ev) {
        if (!ev || !ev.persisted) return;
        onRestore();
    }

    if (dyApi && typeof dyApi.onLifecycleChange === "function") {
        dyApi.onLifecycleChange(onState);
    }
    if (win && typeof win.addEventListener === "function") {
        win.addEventListener("resize", handleResize);
        win.addEventListener("pagehide", handlePageHide);
        win.addEventListener("pageshow", handlePageShow);
    }
    if (dyApi && typeof dyApi.onWindowResize === "function") {
        dyApi.onWindowResize(handleResize);
    }

    function markReady() {
        if (readySent) return;
        readySent = true;
        if (typeof feedReadyCb === "function") feedReadyCb();
    }

    function dispose() {
        if (dyApi && typeof dyApi.offLifecycleChange === "function") {
            dyApi.offLifecycleChange(onState);
        }
        if (safeAreaSub && typeof safeAreaSub.unsubscribe === "function") {
            safeAreaSub.unsubscribe();
            safeAreaSub = null;
        }
        if (win && typeof win.removeEventListener === "function") {
            win.removeEventListener("resize", handleResize);
            win.removeEventListener("pagehide", handlePageHide);
            win.removeEventListener("pageshow", handlePageShow);
        }
        if (dyApi && typeof dyApi.offWindowResize === "function") {
            dyApi.offWindowResize(handleResize);
        }
    }

    return {
        markReady: markReady,
        isReadySent: function () { return readySent; },
        dispose: dispose,
    };
}

var exported = {
    detectSoftwareWebGL: detectSoftwareWebGL,
    createTwoFingerTracker: createTwoFingerTracker,
    createXiaozhanHudGate: createXiaozhanHudGate,
    createXiaozhanScheduler: createXiaozhanScheduler,
    createXiaozhanInput: createXiaozhanInput,
    createXiaozhanCloudArchive: createXiaozhanCloudArchive,
    createXiaozhanLifecycle: createXiaozhanLifecycle,
};

if (typeof globalThis !== "undefined") {
    globalThis.NexusWebGL = Object.assign(globalThis.NexusWebGL || {}, exported);
}
if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
}
})();
