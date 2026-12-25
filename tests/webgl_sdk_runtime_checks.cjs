"use strict";

const assert = require("node:assert/strict");
const r3d = require("../platform/webgl/renderer3d.js");
const audioMod = require("../platform/webgl/audio.js");
const hostMod = require("../platform/webgl/minigame_host.js");
const wasmMod = require("../platform/webgl/wasm.js");

function makeNx3dPacket({ withMesh = true, meshId = 0, vfmt = 0, opaqueCount = 1, transCount = 1, custom = [0.5] } = {}) {
    const headerBytes = r3d.NX3D_BASE_HEADER_BYTES + custom.length * 4;
    const meshParts = [];
    if (withMesh) {
        const vc = 3;
        const ic = 3;
        const stride = vfmt === 1 ? 20 : 16;
        const mb = new Uint8Array(20 + vc * stride + ic * 2 + 2);
        const mv = new DataView(mb.buffer);
        mv.setUint32(0, meshId, true);
        mv.setUint32(4, vfmt, true);
        mv.setUint32(8, vc, true);
        mv.setUint32(12, ic, true);
        mv.setFloat32(16, 2048.0, true);
        const ioff = 20 + vc * stride;
        mv.setUint16(ioff, 0, true);
        mv.setUint16(ioff + 2, 1, true);
        mv.setUint16(ioff + 4, 2, true);
        meshParts.push(mb);
    }
    const meshBytesTotal = withMesh ? 4 + meshParts.reduce((s, b) => s + b.byteLength, 0) : 0;
    const total = headerBytes + meshBytesTotal + (opaqueCount + transCount) * r3d.NX3D_INSTANCE_BYTES;
    const out = new Uint8Array(total);
    const dv = new DataView(out.buffer);
    dv.setUint32(0, r3d.NX3D_MAGIC, true);
    dv.setUint16(4, 1, true);
    dv.setUint16(6, headerBytes, true);
    dv.setUint32(8, (withMesh ? 1 : 0) | 2 | 4 | 8, true);
    dv.setUint32(12, opaqueCount, true);
    dv.setUint32(16, transCount, true);
    dv.setFloat32(20, 1.0, true);
    dv.setFloat32(40, 1.0, true);
    dv.setFloat32(60, 1.0, true);
    dv.setFloat32(80, 1.0, true);
    dv.setFloat32(96, 3.5, true);
    dv.setFloat32(100, 0.25, true);
    dv.setUint16(136, custom.length, true);
    dv.setFloat32(140, 0.9, true);
    out[132] = 16; out[133] = 24; out[134] = 48; out[135] = 255;
    for (let i = 0; i < custom.length; i += 1) {
        dv.setFloat32(144 + i * 4, custom[i], true);
    }
    let off = headerBytes;
    if (withMesh) {
        dv.setUint32(off, meshParts.length, true);
        off += 4;
        for (const mp of meshParts) {
            out.set(mp, off);
            off += mp.byteLength;
        }
    }
    for (let i = 0; i < opaqueCount + transCount; i += 1) {
        dv.setUint32(off, (meshId & 0xfff) | ((i >= opaqueCount ? 4 : 0) << 12), true);
        dv.setFloat32(off + 32, 1.0, true);
        dv.setFloat32(off + 36, 1.0, true);
        dv.setFloat32(off + 40, 1.0, true);
        dv.setFloat32(off + 28, 1.0, true);
        out[off + 44] = 255; out[off + 45] = 200; out[off + 46] = 100; out[off + 47] = 255;
        off += r3d.NX3D_INSTANCE_BYTES;
    }
    return out;
}

function makeNxh1Pack(archId = 7) {
    const out = new Uint8Array(8 + 12 + 3 * 20 + 3 * 2 + 2);
    const dv = new DataView(out.buffer);
    dv.setUint32(0, r3d.NXH1_MAGIC, true);
    dv.setUint32(4, 1, true);
    dv.setUint32(8, archId, true);
    dv.setUint32(12, 3, true);
    dv.setUint32(16, 3, true);
    dv.setUint16(20 + 60, 0, true);
    dv.setUint16(20 + 62, 1, true);
    dv.setUint16(20 + 64, 2, true);
    return out;
}

function makeMockGl() {
    const stats = { draws: 0, drawsIndexed: 0, buffersCreated: 0, buffersDeleted: 0, programsCreated: 0 };
    const gl = new Proxy({
        VERTEX_SHADER: 1,
        FRAGMENT_SHADER: 2,
        COMPILE_STATUS: 3,
        LINK_STATUS: 4,
        TEXTURE_2D: 5,
        RGBA: 6,
        UNSIGNED_BYTE: 7,
        UNSIGNED_SHORT: 8,
        SHORT: 9,
        FLOAT: 10,
        TRIANGLES: 11,
        ARRAY_BUFFER: 12,
        ELEMENT_ARRAY_BUFFER: 13,
        FRAMEBUFFER: 14,
        RENDERBUFFER: 15,
        TEXTURE0: 100,
        createShader: () => ({}),
        createProgram: () => { stats.programsCreated += 1; return {}; },
        getShaderParameter: () => true,
        getProgramParameter: () => true,
        getUniformLocation: (_p, name) => ({ name }),
        createBuffer: () => { stats.buffersCreated += 1; return {}; },
        deleteBuffer: () => { stats.buffersDeleted += 1; },
        createTexture: () => ({}),
        createFramebuffer: () => ({}),
        createRenderbuffer: () => ({}),
        drawArrays: () => { stats.draws += 1; },
        drawElements: () => { stats.drawsIndexed += 1; },
        isContextLost: () => false,
    }, {
        get(target, prop) {
            return prop in target ? target[prop] : () => {};
        },
    });
    return { gl, stats };
}

function testRenderer3d() {
    const pkt = makeNx3dPacket({ withMesh: true, meshId: 0, vfmt: 1, opaqueCount: 2, transCount: 1, custom: [0.8] });
    const parsed = r3d.parseNx3dFrame(pkt);
    assert.equal(parsed.protocol, "NX3D");
    assert.equal(parsed.version, 1);
    assert.equal(parsed.opaqueCount, 2);
    assert.equal(parsed.transCount, 1);
    assert.equal(parsed.meshes.length, 1);
    assert.equal(parsed.meshes[0].vfmt, 1);
    assert.ok(Math.abs(parsed.customFloats[0] - 0.8) < 1e-4);

    assert.throws(() => r3d.parseNx3dFrame(pkt.subarray(0, 40)), /shorter than base header/);
    const badMagic = pkt.slice(); badMagic[0] = 0x00;
    assert.throws(() => r3d.parseNx3dFrame(badMagic), /invalid magic/);

    const nxh1 = makeNxh1Pack(7);
    const pack = r3d.parseNxh1Pack(nxh1);
    assert.equal(pack.meshCount, 1);
    assert.equal(pack.meshes[0].archId, 7);

    const { gl, stats } = makeMockGl();
    const canvas = { width: 0, height: 0, getContext: () => gl };
    let hookCalls = 0;
    const renderer = new r3d.NexusRenderer3D(canvas, {
        extraUniforms: () => { hookCalls += 1; },
    });
    renderer.resize(360, 779, 2);
    assert.ok(canvas.width > 0 && canvas.height > 0);
    renderer.loadHeroMeshPack(nxh1);
    renderer.setTextureSlot(1, { width: 16, height: 16 });
    renderer.setOverlay({ width: 360, height: 779 });
    renderer.setPerfBudget({ resolutionScale: 0.75, shadowInterval: 2, shadowsEnabled: true });
    assert.equal(renderer.draw(pkt), true);
    assert.ok(stats.draws >= 2, "backdrop + overlay drawn");
    assert.ok(stats.drawsIndexed >= 3, "shadow + opaque + transparent drawn");
    assert.ok(hookCalls >= 2, "extraUniforms invoked for backdrop and object passes");
    assert.ok(renderer._meshSlots[7] && renderer._meshSlots[7].isHero, "hero mesh slot preserved");

    // Re-upload inline mesh for arch 0 — hero slot 7 must remain untouched
    const pkt2 = makeNx3dPacket({ withMesh: true, meshId: 0, vfmt: 0, opaqueCount: 1, transCount: 0 });
    renderer.draw(pkt2);
    assert.ok(renderer._meshSlots[7] && renderer._meshSlots[7].isHero, "hero slot survived inline refresh");

    renderer.handleContextLost();
    assert.equal(renderer.draw(pkt2), false);
    renderer.handleContextRestored();
    assert.equal(renderer.isContextLost(), false);
    renderer.dispose();
}

function testAudioBank() {
    let plays = 0;
    let interruptBegin = null;
    let interruptEnd = null;
    const mockDy = {
        getAudioContext: () => null,
        onAudioInterruptionBegin(fn) { interruptBegin = fn; },
        onAudioInterruptionEnd(fn) { interruptEnd = fn; },
        offAudioInterruptionBegin() {},
        offAudioInterruptionEnd() {},
        createInnerAudioContext() {
            return {
                paused: true,
                volume: 1,
                play() { this.paused = false; plays += 1; return Promise.resolve(); },
                pause() { this.paused = true; },
                stop() { this.paused = true; },
                seek() {},
                onEnded() {},
                destroy() {},
            };
        },
    };
    const bank = audioMod.createAudioBank({
        sfxMap: { 1: "assets/audio/click.mp3" },
        bgmSrc: "assets/audio/bgm.mp3",
        hostApi: mockDy,
    });
    assert.equal(bank.play(1), false, "locked bank ignores playback");
    bank.unlock();
    assert.ok(plays >= 1, "BGM started on unlock");
    assert.equal(bank.play(1), true, "unlocked bank plays SFX");
    interruptBegin();
    assert.equal(bank.play(1), false, "interrupted bank suppresses SFX");
    interruptEnd();
    assert.equal(bank.play(1), true, "resumed bank plays SFX");
    bank.setMuted(true);
    assert.equal(bank.play(1), false, "muted bank suppresses SFX");
    bank.dispose();
}

async function testMinigameHostRecommendBoundary() {
    const fakeWx = {
        createCanvas: () => ({}),
        createPageManager: () => ({
            load: () => Promise.resolve(),
            show: () => Promise.resolve({ isRecommended: true }),
            destroy: () => {},
        }),
    };
    const unconfigured = hostMod.createHostAdapter("wechat", { api: fakeWx, autoUpdate: false });
    assert.equal(unconfigured.RECOMMEND_OPENLINK, "");
    assert.equal(unconfigured.canRecommend(), false, "unconfigured openlink must disable recommend");
    let status = "";
    await unconfigured.showRecommend((res) => { status = res.status; });
    assert.equal(status, "unconfigured");

    const configured = hostMod.createHostAdapter("wechat", {
        api: fakeWx,
        autoUpdate: false,
        recommendOpenlink: "custom-openlink-token",
    });
    assert.equal(configured.canRecommend(), true);
    let okStatus = "";
    await configured.showRecommend((res) => { okStatus = res.status; });
    assert.equal(okStatus, "shown");
}

async function testWasmRaisedStateBudget() {
    assert.equal(wasmMod.MAX_STATE_BYTES, 524288);
    assert.equal(wasmMod.MAX_HOST_BYTES, 131072);

    const BIG_STATE = 256 * 1024;
    const state = new Uint8Array(BIG_STATE);
    const frame = new Uint8Array(0);
    const host = wasmMod.utf8Encode('{"ok":true}');
    const env = new Uint8Array(16 + BIG_STATE + host.byteLength);
    const edv = new DataView(env.buffer);
    edv.setUint32(0, wasmMod.ENVELOPE_MAGIC, true);
    edv.setUint32(4, BIG_STATE, true);
    edv.setUint32(8, frame.byteLength, true);
    edv.setUint32(12, host.byteLength, true);
    env.set(state, 16);
    env.set(host, 16 + BIG_STATE);
    const parsed = wasmMod.parseEnvelope(env);
    assert.equal(parsed.state.byteLength, BIG_STATE);
    assert.throws(() => wasmMod.parseEnvelope(env, { maxStateBytes: 131072 }), /越界/);
}

async function testAdManagerResilience() {
    // 1. DevTools simulator falls back to mock ads unless allowDevToolsLiveAds is explicitly enabled.
    let devRewardCreates = 0;
    let devInterCreates = 0;
    let devBannerCreates = 0;
    let devMockCalls = 0;
    const devWx = {
        createCanvas: () => ({}),
        getDeviceInfo: () => ({ platform: "devtools", system: "macOS" }),
        createRewardedVideoAd: () => {
            devRewardCreates += 1;
            return {
                onClose() {},
                offClose() {},
                onError() {},
                offError() {},
                load: () => Promise.resolve(),
                show: () => Promise.resolve(),
            };
        },
        createInterstitialAd: () => {
            devInterCreates += 1;
            return {
                onError() {},
                offError() {},
                show: () => Promise.resolve(),
            };
        },
        createBannerAd: () => {
            devBannerCreates += 1;
            return {
                onError() {},
                show: () => Promise.resolve(),
                hide() {},
                destroy() {},
            };
        },
    };
    const devHost = hostMod.createHostAdapter("wechat", { api: devWx, autoUpdate: false });
    const devAds = devHost.createAdManager({
        enableAds: true,
        preApprovalMode: "mock",
        rewardAdUnitId: "adunit-r",
        interstitialAdUnitId: "adunit-i",
        bannerAdUnitId: "adunit-b",
        interstitialMinRuns: 1,
        onMockAdRequest: (_slot, done) => {
            devMockCalls += 1;
            done(true);
        },
    });
    let devResult = null;
    assert.equal(devAds.showRewarded("hint", (r) => { devResult = r; }), true);
    assert.equal(devMockCalls, 1, "DevTools routes rewarded ad to mock handler");
    assert.equal(devResult.mode, "mock");
    assert.equal(devAds.maybeShowInterstitial(5, 100000), false, "DevTools skips live interstitial");
    assert.equal(devAds.setBannerVisible(true), false, "DevTools skips live banner");
    assert.equal(devRewardCreates, 0);
    assert.equal(devInterCreates, 0);
    assert.equal(devBannerCreates, 0);

    const optInAds = devHost.createAdManager({
        enableAds: true,
        allowDevToolsLiveAds: true,
        rewardAdUnitId: "adunit-r",
        interstitialAdUnitId: "adunit-i",
        bannerAdUnitId: "adunit-b",
        interstitialMinRuns: 1,
    });
    assert.equal(optInAds.maybeShowInterstitial(5, 100000), true, "allowDevToolsLiveAds opts into live interstitial");
    assert.equal(devInterCreates, 1);
    optInAds.destroy();
    devAds.destroy();

    // 2. Real device: interstitial binds onError, rewarded keeps persistent onError across close,
    //    and an onError settlement before show() rejection skips redundant load().
    let closeCb = null;
    let rewardErrCb = null;
    let rewardErrCount = 0;
    let rewardLoadCount = 0;
    let interErrCb = null;
    let rejectNextShow = false;
    const realWx = {
        createCanvas: () => ({}),
        getDeviceInfo: () => ({ platform: "ios", system: "iOS 18.0" }),
        createRewardedVideoAd: () => ({
            onClose(cb) { closeCb = cb; },
            offClose(cb) { if (closeCb === cb) closeCb = null; },
            onError(cb) { rewardErrCount += 1; rewardErrCb = cb; },
            offError(cb) { if (rewardErrCb === cb) rewardErrCb = null; },
            load: () => { rewardLoadCount += 1; return Promise.resolve(); },
            show: () => rejectNextShow
                ? new Promise((_resolve, reject) => {
                    rewardErrCb({ errMsg: "operateWXDataForAd:fail system apperror" });
                    reject({ errMsg: "show failed after onError" });
                })
                : Promise.resolve(),
        }),
        createInterstitialAd: () => ({
            onError(cb) { interErrCb = cb; },
            offError(cb) { if (interErrCb === cb) interErrCb = null; },
            show: () => Promise.resolve(),
        }),
    };
    const realHost = hostMod.createHostAdapter("wechat", { api: realWx, autoUpdate: false });
    const realAds = realHost.createAdManager({
        enableAds: true,
        rewardAdUnitId: "adunit-real-r",
        interstitialAdUnitId: "adunit-real-i",
        interstitialMinRuns: 1,
    });
    assert.equal(realAds.maybeShowInterstitial(3, 100000), true);
    assert.equal(typeof interErrCb, "function", "interstitial attaches onError handler on creation");
    assert.doesNotThrow(() => interErrCb({ errMsg: "interstitial error" }));

    const outcomes = [];
    realAds.showRewarded("slot1", (r) => outcomes.push(r));
    closeCb({ isEnded: true });
    assert.equal(outcomes[0].status, "rewarded");
    assert.equal(typeof rewardErrCb, "function", "rewarded ad keeps persistent onError after close");
    assert.equal(rewardErrCount, 1, "rewarded ad binds onError once per singleton");
    assert.doesNotThrow(() => rewardErrCb({ errMsg: "idle prefetch error" }));

    rejectNextShow = true;
    realAds.showRewarded("slot2", (r) => outcomes.push(r));
    await Promise.resolve();
    await Promise.resolve();
    assert.equal(outcomes[1].status, "failed");
    assert.equal(rewardLoadCount, 0, "does not trigger redundant load() after onError already settled");
    realAds.destroy();
    assert.equal(rewardErrCb, null, "destroy detaches persistent rewarded onError");
    assert.equal(interErrCb, null, "destroy detaches interstitial onError");
}

async function main() {
    testRenderer3d();
    const r3 = require("../platform/webgl/renderer3d.js");
    const matte = r3.evaluateDefaultMaterialSample({ color: [0.52, 0.24, 0.18], matKind: 0, ndl: 0.85, ndv: 0.9, ndh: 0.98 });
    const gloss = r3.evaluateDefaultMaterialSample({ color: [0.52, 0.24, 0.18], matKind: 2, ndl: 0.85, ndv: 0.9, ndh: 0.98 });
    assert.ok(gloss[0] >= matte[0], "gloss highlight must be >= matte");
    const gold = r3.evaluateDefaultMaterialSample({ color: [0.96, 0.86, 0.56], matKind: 1, ndl: 0.8, ndv: 0.85, ndh: 0.8 });
    assert.ok(gold[0] > gold[1] && gold[1] > gold[2], "gold metal retains R>G>B ordering");
    const em = r3.evaluateDefaultMaterialSample({ color: [0.2, 0.9, 1.0], matKind: 3, param: 1.5 });
    assert.ok(em[2] > gold[2] && em[1] > 0.7, "emissive output dominates specular dielectric");
    testAudioBank();
    await testMinigameHostRecommendBoundary();
    await testWasmRaisedStateBudget();
    await testAdManagerResilience();
    console.log("PASS: webgl_sdk_runtime_checks (renderer3d, audio, host openlink boundary, 512KiB state budget, AdManager resilience)");
}

main().catch((err) => {
    console.error("FAIL:", err);
    process.exit(1);
});
