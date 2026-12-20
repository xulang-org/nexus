(function () {
"use strict";

const RECOMMEND_OPENLINK = "TWFRCqV5WeM2AkMXhKwJ03MhfPOieJfAsvXKUbWvQFQtLyyA5etMPabBehga950uzfZcH3Vi3QeEh41xRGEVFw";

function detectPlatform(explicit) {
    if (explicit) return explicit;
    if (typeof wx !== "undefined" && wx && typeof wx.createCanvas === "function") return "wechat";
    if (typeof tt !== "undefined" && tt && typeof tt.createCanvas === "function") return "douyin";
    return "web";
}

function getPlatformApi(platform) {
    if (platform === "wechat" && typeof wx !== "undefined") return wx;
    if (platform === "douyin" && typeof tt !== "undefined") return tt;
    return null;
}

class AdManager {
    constructor(platform, options = {}) {
        this.platform = detectPlatform(platform);
        this.api = options.api || getPlatformApi(this.platform);
        this.enableAds = Boolean(options.enableAds);
        this.preApprovalMode = options.preApprovalMode || (this.platform === "web" ? "mock" : "free_trial");
        this.rewardAdUnitId = options.rewardAdUnitId || "";
        this.interstitialAdUnitId = options.interstitialAdUnitId || "";
        this.bannerAdUnitId = options.bannerAdUnitId || "";
        this.interstitialCooldownMs = Number.isFinite(options.interstitialCooldownMs) ? options.interstitialCooldownMs : 90000;
        this.interstitialMinRuns = Number.isFinite(options.interstitialMinRuns) ? options.interstitialMinRuns : 2;
        this.lastInterstitialMs = Number.isFinite(options.initialInterstitialMs) ? options.initialInterstitialMs : -1e12;
        this.onPauseAudio = typeof options.onPauseAudio === "function" ? options.onPauseAudio : null;
        this.onResumeAudio = typeof options.onResumeAudio === "function" ? options.onResumeAudio : null;
        this.onMockAdRequest = typeof options.onMockAdRequest === "function" ? options.onMockAdRequest : null;
        this._busy = false;
        this._rewardAd = null;
        this._rewardHandler = null;
        this._rewardErrHandler = null;
        this._interstitialAd = null;
        this._bannerAd = null;
        this._bannerVisible = false;
    }

    isBusy() {
        return this._busy;
    }

    _pauseAudio() {
        if (this.onPauseAudio) {
            try { this.onPauseAudio(); } catch (_) {}
        }
    }

    _resumeAudio() {
        if (this.onResumeAudio) {
            try { this.onResumeAudio(); } catch (_) {}
        }
    }

    _clearRewardListeners() {
        if (!this._rewardAd) return;
        if (this._rewardHandler && typeof this._rewardAd.offClose === "function") {
            this._rewardAd.offClose(this._rewardHandler);
        }
        if (this._rewardErrHandler && typeof this._rewardAd.offError === "function") {
            this._rewardAd.offError(this._rewardErrHandler);
        }
        this._rewardHandler = null;
        this._rewardErrHandler = null;
    }

    showRewarded(placement, callback) {
        const done = typeof callback === "function" ? callback : () => {};
        if (this._busy) {
            done({ status: "busy", placement });
            return false;
        }
        const api = this.api;
        if (this.enableAds && this.rewardAdUnitId && api && typeof api.createRewardedVideoAd === "function") {
            this._busy = true;
            this._pauseAudio();
            if (!this._rewardAd) {
                this._rewardAd = api.createRewardedVideoAd({ adUnitId: this.rewardAdUnitId });
            }
            this._clearRewardListeners();
            let settled = false;
            const finish = (result) => {
                if (settled) return;
                settled = true;
                this._busy = false;
                this._clearRewardListeners();
                this._resumeAudio();
                done(result);
            };
            this._rewardHandler = (res) => {
                const rewarded = Boolean(res && res.isEnded);
                finish({ status: rewarded ? "rewarded" : "closed", placement, mode: "live" });
            };
            this._rewardErrHandler = (err) => {
                finish({
                    status: "failed",
                    placement,
                    mode: "live",
                    reason: (err && (err.errMsg || err.message)) || "ad_error",
                });
            };
            if (typeof this._rewardAd.onClose === "function") this._rewardAd.onClose(this._rewardHandler);
            if (typeof this._rewardAd.onError === "function") this._rewardAd.onError(this._rewardErrHandler);
            try {
                Promise.resolve(this._rewardAd.show())
                    .catch(() => Promise.resolve(this._rewardAd.load()).then(() => this._rewardAd.show()))
                    .catch((err) => {
                        finish({
                            status: "failed",
                            placement,
                            mode: "live",
                            reason: (err && (err.errMsg || err.message)) || "ad_show_failed",
                        });
                    });
            } catch (err) {
                finish({
                    status: "failed",
                    placement,
                    mode: "live",
                    reason: (err && (err.errMsg || err.message)) || "ad_show_failed",
                });
            }
            return true;
        }

        if (this.preApprovalMode === "mock" && this.onMockAdRequest) {
            this._busy = true;
            this._pauseAudio();
            let settled = false;
            this.onMockAdRequest(placement, (completed) => {
                if (settled) return;
                settled = true;
                this._busy = false;
                this._resumeAudio();
                done({ status: completed ? "rewarded" : "closed", placement, mode: "mock" });
            });
            return true;
        }
        if (this.preApprovalMode === "free_trial") {
            done({ status: "rewarded", placement, mode: "free_trial" });
            return true;
        }
        done({ status: "failed", placement, reason: "ads_disabled" });
        return false;
    }

    maybeShowInterstitial(runCount, nowMs = Date.now()) {
        if (!this.enableAds || !this.interstitialAdUnitId) return false;
        if (this._busy) return false;
        if (runCount < this.interstitialMinRuns) return false;
        if (nowMs - this.lastInterstitialMs < this.interstitialCooldownMs) return false;
        const api = this.api;
        if (!api || typeof api.createInterstitialAd !== "function") return false;
        this.lastInterstitialMs = nowMs;
        if (!this._interstitialAd) {
            this._interstitialAd = api.createInterstitialAd({ adUnitId: this.interstitialAdUnitId });
        }
        try {
            Promise.resolve(this._interstitialAd.show()).catch(() => {});
        } catch (_) {}
        return true;
    }

    setBannerVisible(visible, layout = {}) {
        const want = Boolean(visible) && this.enableAds && Boolean(this.bannerAdUnitId);
        const api = this.api;
        if (!api || typeof api.createBannerAd !== "function") {
            this._bannerVisible = false;
            return false;
        }
        if (!want) {
            if (this._bannerAd && this._bannerVisible && typeof this._bannerAd.hide === "function") {
                this._bannerAd.hide();
            }
            this._bannerVisible = false;
            return false;
        }
        if (!this._bannerAd) {
            const width = layout.width || 300;
            const left = Number.isFinite(layout.left) ? layout.left : 0;
            const top = Number.isFinite(layout.top) ? layout.top : 0;
            this._bannerAd = api.createBannerAd({
                adUnitId: this.bannerAdUnitId,
                style: { left, top, width },
            });
            if (typeof this._bannerAd.onError === "function") {
                this._bannerAd.onError(() => {});
            }
        }
        if (typeof this._bannerAd.show === "function") {
            try { Promise.resolve(this._bannerAd.show()).catch(() => {}); } catch (_) {}
        }
        this._bannerVisible = true;
        return true;
    }

    destroy() {
        this._clearRewardListeners();
        if (this._bannerAd && typeof this._bannerAd.destroy === "function") {
            this._bannerAd.destroy();
        }
        this._rewardAd = null;
        this._interstitialAd = null;
        this._bannerAd = null;
        this._bannerVisible = false;
        this._busy = false;
    }
}

function parseLaunchInfoFromOptions(raw) {
    const info = raw && typeof raw === "object" ? raw : {};
    const query = (info.query && typeof info.query === "object") ? Object.assign({}, info.query) : {};
    const scene = info.scene !== undefined ? info.scene : 0;
    const launchFrom = String(info.launch_from || info.launchFrom || "");
    const location = String(info.location || "");
    const isSidebar = location === "sidebar_card" ||
        launchFrom === "homepage" ||
        String(scene) === "021036" ||
        Number(scene) === 21036;
    return { query, scene, launchFrom, location, isSidebar };
}

function getDeviceProfile(api) {
    let platform = "";
    let system = "";
    let brand = "";
    let model = "";
    if (api && typeof api.getDeviceInfo === "function") {
        try {
            const dev = api.getDeviceInfo();
            if (dev && typeof dev === "object") {
                platform = String(dev.platform || "").trim();
                system = String(dev.system || "").trim();
                brand = String(dev.brand || "").trim();
                model = String(dev.model || "").trim();
            }
        } catch (_e0) {}
    }
    if (!platform && api && typeof api.getSystemInfoSync === "function") {
        try {
            const sys = api.getSystemInfoSync();
            if (sys && typeof sys === "object") {
                platform = String(sys.platform || "").trim();
                system = String(sys.system || "").trim();
                brand = String(sys.brand || "").trim();
                model = String(sys.model || "").trim();
            }
        } catch (_e1) {}
    }
    const lowPlat = platform.toLowerCase();
    const isHarmonyPC = lowPlat === "ohos_pc";
    const isHarmonyOS = lowPlat === "ohos" || isHarmonyPC || /^HarmonyOS/i.test(system);
    const isDevTools = lowPlat === "devtools";
    return {
        platform: lowPlat,
        system: system,
        brand: brand,
        model: model,
        isHarmonyOS: isHarmonyOS,
        isHarmonyPC: isHarmonyPC,
        isDevTools: isDevTools,
    };
}

function swallowPromise(ret) {
    if (ret && typeof ret.catch === "function") {
        ret.catch(function () {});
    }
}

function createHostAdapter(platformName, options = {}) {
    const platform = detectPlatform(platformName);
    const api = options.api || getPlatformApi(platform);
    const deviceProfile = getDeviceProfile(api);
    const memoryStorage = new Map();
    const events = [];
    const maxEvents = options.maxLoggedEvents || 64;

    function getScreenMetrics() {
        let width = 360;
        let height = 640;
        let pixelRatio = 2;
        let safeTop = 0;
        let safeBottom = 0;
        let capsuleBottom = 0;

        if (api) {
            const info = typeof api.getWindowInfo === "function"
                ? api.getWindowInfo()
                : (typeof api.getSystemInfoSync === "function" ? api.getSystemInfoSync() : {});
            width = info.windowWidth || info.screenWidth || width;
            height = info.windowHeight || info.screenHeight || height;
            pixelRatio = info.pixelRatio || pixelRatio;
            if (info.safeArea && Number.isFinite(info.safeArea.top)) {
                safeTop = Math.max(0, info.safeArea.top);
            } else if (Number.isFinite(info.statusBarHeight)) {
                safeTop = Math.max(0, info.statusBarHeight);
            }
            if (info.safeArea && Number.isFinite(info.safeArea.bottom)) {
                const refH = (Number.isFinite(info.screenHeight) && info.safeArea.bottom > height)
                    ? info.screenHeight
                    : height;
                safeBottom = Math.min(80, Math.max(0, refH - info.safeArea.bottom));
            }
            if (typeof api.getMenuButtonBoundingClientRect === "function") {
                try {
                    const rect = api.getMenuButtonBoundingClientRect();
                    if (rect && Number.isFinite(rect.bottom)) capsuleBottom = rect.bottom;
                } catch (_) {}
            }
        } else if (typeof window !== "undefined") {
            width = window.innerWidth || width;
            height = window.innerHeight || height;
            pixelRatio = window.devicePixelRatio || pixelRatio;
        }
        return {
            width,
            height,
            pixelRatio,
            safeTop: Math.max(safeTop, capsuleBottom > 0 ? capsuleBottom + 6 : 0),
            safeBottom,
            capsuleBottom,
        };
    }

    function readStorage(key) {
        try {
            if (api && typeof api.getStorageSync === "function") {
                const v = api.getStorageSync(key);
                return typeof v === "string" ? v : (v ? String(v) : "");
            }
            if (typeof localStorage !== "undefined" && localStorage) {
                return localStorage.getItem(key) || "";
            }
        } catch (_) {}
        return memoryStorage.get(key) || "";
    }

    function writeStorage(key, value) {
        const text = String(value || "");
        memoryStorage.set(key, text);
        try {
            if (api && typeof api.setStorageSync === "function") {
                api.setStorageSync(key, text);
                return true;
            }
            if (typeof localStorage !== "undefined" && localStorage) {
                localStorage.setItem(key, text);
                return true;
            }
        } catch (_) {}
        return false;
    }

    function vibrate(level = 1) {
        if (!level || !api || typeof api.vibrateShort !== "function" || deviceProfile.isHarmonyPC) return;
        try {
            swallowPromise(api.vibrateShort({
                type: level > 1 ? "medium" : "light",
                fail: function () {},
            }));
        } catch (_) {}
    }

    function reportEvent(name, data = {}) {
        if (!name) return;
        if (events.length >= maxEvents) events.shift();
        events.push({ name, data });
        if (api && typeof api.reportEvent === "function") {
            try { api.reportEvent(name, data); } catch (_) {}
        }
    }

    function getLaunchInfo(overrideShowRes = null) {
        if (overrideShowRes && typeof overrideShowRes === "object") {
            return parseLaunchInfoFromOptions(overrideShowRes);
        }
        if (api && typeof api.getLaunchOptionsSync === "function") {
            try {
                return parseLaunchInfoFromOptions(api.getLaunchOptionsSync());
            } catch (_) {}
        }
        if (typeof window !== "undefined" && window.location && typeof URLSearchParams !== "undefined") {
            try {
                const sp = new URLSearchParams(window.location.search || "");
                const query = {};
                sp.forEach((v, k) => { query[k] = v; });
                return { query, scene: 0, launchFrom: "", location: "", isSidebar: query.sidebar === "1" };
            } catch (_) {}
        }
        return { query: {}, scene: 0, launchFrom: "", location: "", isSidebar: false };
    }

    function checkSidebarAvailable(callback) {
        const done = typeof callback === "function" ? callback : () => {};
        if (platform === "douyin" && api && typeof api.checkScene === "function") {
            try {
                api.checkScene({
                    scene: "sidebar",
                    success: (res) => done(Boolean(res && res.isExist !== false)),
                    fail: () => done(false),
                });
                return;
            } catch (_) {
                done(false);
                return;
            }
        }
        // WeChat / Web: daily patrol supply is directly claimable on revisit
        done(platform !== "douyin");
    }

    function navigateToSidebar(callback) {
        const done = typeof callback === "function" ? callback : () => {};
        if (platform === "douyin" && api && typeof api.navigateToScene === "function") {
            try {
                api.navigateToScene({
                    scene: "sidebar",
                    success: () => done(true),
                    fail: () => done(false),
                });
                return;
            } catch (_) {}
        }
        done(false);
    }

    function setupShare(config = {}) {
        if (!api) return;
        if (typeof api.showShareMenu === "function") {
            try {
                swallowPromise(api.showShareMenu({
                    withShareTicket: true,
                    menus: ["shareAppMessage", "shareTimeline"],
                    fail: function () {},
                }));
            } catch (_) {}
        }
        const resolvePayload = () => {
            const dyn = typeof config.getPayload === "function" ? (config.getPayload() || {}) : {};
            return {
                title: dyn.title || config.title || "《外星入侵》外星母舰压境，启动主炮一炮清屏！",
                imageUrl: dyn.imageUrl || config.imageUrl || "",
                query: dyn.query || config.query || "from=menu",
            };
        };
        if (typeof api.onShareAppMessage === "function") {
            api.onShareAppMessage(resolvePayload);
        }
        if (typeof api.onShareTimeline === "function") {
            api.onShareTimeline(resolvePayload);
        }
    }

    function shareApp(options = {}, onResult) {
        const done = typeof onResult === "function" ? onResult : () => {};
        let settled = false;
        const finish = (res) => {
            if (settled) return;
            settled = true;
            done(res);
        };
        const title = options.title || "《外星入侵》外星母舰压境，启动主炮一炮清屏！";
        const imageUrl = options.imageUrl || "";
        const query = options.query || "";

        if (platform === "douyin" && api && typeof api.shareAppMessage === "function") {
            try {
                api.shareAppMessage({
                    channel: options.channel || "",
                    title,
                    imageUrl,
                    query,
                    success: () => finish({ status: "shared" }),
                    fail: () => finish({ status: "cancelled" }),
                });
            } catch (_) {
                finish({ status: "cancelled" });
            }
            return;
        }

        if (platform === "wechat" && api && typeof api.shareAppMessage === "function") {
            const startedAt = Date.now();
            if (options.instantMock) {
                try { api.shareAppMessage({ title, imageUrl, query }); } catch (_) {}
                finish({ status: "shared" });
                return;
            }
            if (typeof api.onShow === "function") {
                const onReturn = () => {
                    if (typeof api.offShow === "function") {
                        try { api.offShow(onReturn); } catch (_) {}
                    }
                    const elapsed = Date.now() - startedAt;
                    finish({ status: elapsed >= 1200 ? "shared" : "cancelled" });
                };
                try { api.onShow(onReturn); } catch (_) {}
                try {
                    api.shareAppMessage({
                        title,
                        imageUrl,
                        query,
                        success: () => {
                            if (typeof api.offShow === "function") {
                                try { api.offShow(onReturn); } catch (_) {}
                            }
                            finish({ status: "shared" });
                        },
                        fail: () => {
                            if (typeof api.offShow === "function") {
                                try { api.offShow(onReturn); } catch (_) {}
                            }
                            finish({ status: "cancelled" });
                        },
                    });
                } catch (_) {
                    if (typeof api.offShow === "function") {
                        try { api.offShow(onReturn); } catch (_) {}
                    }
                    finish({ status: "cancelled" });
                }
            } else {
                try { api.shareAppMessage({ title, imageUrl, query }); } catch (_) {}
                finish({ status: "shared" });
            }
            return;
        }

        if (typeof options.onMockShareRequest === "function") {
            options.onMockShareRequest(Object.assign({}, options, { title, imageUrl, query }), (ok) => {
                finish({ status: ok ? "shared" : "cancelled" });
            });
            return;
        }
        finish({ status: "shared" });
    }

    function showToast(title) {
        if (!title) return;
        if (api && typeof api.showToast === "function") {
            try {
                swallowPromise(api.showToast({
                    title: String(title),
                    icon: "none",
                    duration: 1800,
                    fail: function () {},
                }));
            } catch (_) {}
        }
    }

    function createAdManager(adOptions = {}) {
        return new AdManager(platform, Object.assign({ api: api }, adOptions));
    }

    const createPageManagerFn = typeof options.createPageManager === "function"
        ? options.createPageManager
        : (api && typeof api.createPageManager === "function" ? function () { return api.createPageManager(); } : null);
    let recommendPm = null;
    let recommendLoadPromise = null;
    let recommendLoaded = false;
    let recommendShowing = false;
    let recommendActiveCallback = null;
    const recommendHooks = {
        onPauseAudio: typeof options.onPauseAudio === "function" ? options.onPauseAudio : null,
        onResumeAudio: typeof options.onResumeAudio === "function" ? options.onResumeAudio : null,
        onStateChange: typeof options.onRecommendStateChange === "function" ? options.onRecommendStateChange : null,
    };

    function canRecommend() {
        return Boolean(createPageManagerFn);
    }

    function isRecommendShowing() {
        return recommendShowing;
    }

    function setRecommendHooks(hooks) {
        const h = hooks && typeof hooks === "object" ? hooks : {};
        if (typeof h.onPauseAudio === "function") recommendHooks.onPauseAudio = h.onPauseAudio;
        if (typeof h.onResumeAudio === "function") recommendHooks.onResumeAudio = h.onResumeAudio;
        if (typeof h.onStateChange === "function") recommendHooks.onStateChange = h.onStateChange;
    }

    function ensureRecommendPageManager() {
        if (!createPageManagerFn) return null;
        if (recommendPm) return recommendPm;
        let pm = null;
        try {
            pm = createPageManagerFn();
        } catch (_e) {
            return null;
        }
        if (!pm || typeof pm.show !== "function") return null;
        if (typeof pm.on === "function") {
            pm.on("ready", function () {
                reportEvent("recommend_ready", {});
            });
            pm.on("show", function () {
                if (!recommendShowing) {
                    recommendShowing = true;
                    if (recommendHooks.onPauseAudio) {
                        try { recommendHooks.onPauseAudio(); } catch (_e) {}
                    }
                }
                reportEvent("recommend_show", {});
            });
            pm.on("destroy", function (res) {
                const wasShowing = recommendShowing;
                recommendShowing = false;
                if (wasShowing && recommendHooks.onResumeAudio) {
                    try { recommendHooks.onResumeAudio(); } catch (_e) {}
                }
                const hasFlag = Boolean(res && typeof res.isRecommended === "boolean");
                const isRec = hasFlag ? Boolean(res.isRecommended) : false;
                if (hasFlag && recommendHooks.onStateChange) {
                    try { recommendHooks.onStateChange(isRec); } catch (_e) {}
                }
                reportEvent("recommend_destroy", { recommended: isRec ? 1 : (hasFlag ? 0 : -1) });
                const cb = recommendActiveCallback;
                recommendActiveCallback = null;
                if (cb) {
                    cb({ status: "closed", isRecommended: isRec, hasRecommendedFlag: hasFlag });
                }
            });
            pm.on("error", function (err) {
                const wasShowing = recommendShowing;
                recommendShowing = false;
                if (wasShowing && recommendHooks.onResumeAudio) {
                    try { recommendHooks.onResumeAudio(); } catch (_e) {}
                }
                const errCode = (err && typeof err.errCode === "number") ? err.errCode : -1;
                const errMsg = String((err && (err.errMsg || err.message)) || "recommend_error");
                reportEvent("recommend_error", { code: errCode });
                const cb = recommendActiveCallback;
                recommendActiveCallback = null;
                if (cb) {
                    cb({ status: "error", errCode: errCode, errMsg: errMsg, isRecommended: false, hasRecommendedFlag: false });
                }
            });
        }
        recommendPm = pm;
        return pm;
    }

    function preloadRecommend(customOpenlink) {
        if (!createPageManagerFn) return Promise.resolve(false);
        if (recommendLoadPromise) return recommendLoadPromise;
        const pm = ensureRecommendPageManager();
        if (!pm) return Promise.resolve(false);
        const link = customOpenlink || options.recommendOpenlink || RECOMMEND_OPENLINK;
        if (typeof pm.load !== "function") {
            recommendLoaded = true;
            recommendLoadPromise = Promise.resolve(true);
            return recommendLoadPromise;
        }
        try {
            recommendLoadPromise = Promise.resolve(pm.load({ openlink: link })).then(
                function () { recommendLoaded = true; return true; },
                function () { recommendLoaded = false; recommendLoadPromise = null; return false; }
            );
        } catch (_e) {
            recommendLoaded = false;
            recommendLoadPromise = null;
            return Promise.resolve(false);
        }
        return recommendLoadPromise;
    }

    function showRecommend(callback, customOpenlink) {
        const done = typeof callback === "function" ? callback : function () {};
        if (!createPageManagerFn) {
            done({ status: "unsupported", isRecommended: false, hasRecommendedFlag: false });
            return Promise.resolve(false);
        }
        if (recommendShowing) {
            done({ status: "busy", isRecommended: false, hasRecommendedFlag: false });
            return Promise.resolve(false);
        }
        const link = customOpenlink || options.recommendOpenlink || RECOMMEND_OPENLINK;
        const pm = ensureRecommendPageManager();
        if (!pm) {
            done({ status: "unsupported", isRecommended: false, hasRecommendedFlag: false });
            return Promise.resolve(false);
        }
        const hasLifecycleEvents = typeof pm.on === "function";
        if (hasLifecycleEvents) {
            recommendActiveCallback = done;
        }
        function invokeShow() {
            try {
                return Promise.resolve(pm.show({ openlink: link })).then(
                    function (showRes) {
                        if (!hasLifecycleEvents) {
                            const hasFlag = Boolean(showRes && typeof showRes.isRecommended === "boolean");
                            const isRec = hasFlag ? Boolean(showRes.isRecommended) : false;
                            if (hasFlag && recommendHooks.onStateChange) {
                                try { recommendHooks.onStateChange(isRec); } catch (_e) {}
                            }
                            reportEvent("recommend_legacy_show", {});
                            done({ status: "shown", isRecommended: isRec, hasRecommendedFlag: hasFlag });
                        }
                        return true;
                    },
                    function (err) {
                        const wasShowing = recommendShowing;
                        recommendShowing = false;
                        if (wasShowing && recommendHooks.onResumeAudio) {
                            try { recommendHooks.onResumeAudio(); } catch (_e) {}
                        }
                        const cb = hasLifecycleEvents ? recommendActiveCallback : done;
                        recommendActiveCallback = null;
                        const errCode = (err && typeof err.errCode === "number") ? err.errCode : -1;
                        const errMsg = String((err && (err.errMsg || err.message)) || "recommend_show_failed");
                        if (cb) {
                            cb({ status: "error", errCode: errCode, errMsg: errMsg, isRecommended: false, hasRecommendedFlag: false });
                        }
                        return false;
                    }
                );
            } catch (err) {
                recommendShowing = false;
                const cb = hasLifecycleEvents ? recommendActiveCallback : done;
                recommendActiveCallback = null;
                if (cb) {
                    cb({
                        status: "error",
                        errCode: -1,
                        errMsg: String((err && err.message) || err || "recommend_show_failed"),
                        isRecommended: false,
                        hasRecommendedFlag: false,
                    });
                }
                return Promise.resolve(false);
            }
        }
        if (recommendLoaded) {
            return invokeShow();
        }
        const readyPromise = recommendLoadPromise ? recommendLoadPromise : preloadRecommend(link);
        return readyPromise.then(invokeShow);
    }

    function destroyRecommend() {
        if (recommendPm && typeof recommendPm.destroy === "function") {
            try { recommendPm.destroy(); } catch (_e) {}
        }
        recommendPm = null;
        recommendLoadPromise = null;
        recommendLoaded = false;
        recommendShowing = false;
        recommendActiveCallback = null;
    }

    return {
        platform: platform,
        api: api,
        deviceProfile: deviceProfile,
        isHarmonyOS: deviceProfile.isHarmonyOS,
        isHarmonyPC: deviceProfile.isHarmonyPC,
        isDevTools: deviceProfile.isDevTools,
        RECOMMEND_OPENLINK: RECOMMEND_OPENLINK,
        getDeviceProfile: function () { return getDeviceProfile(api); },
        getScreenMetrics: getScreenMetrics,
        readStorage: readStorage,
        writeStorage: writeStorage,
        vibrate: vibrate,
        reportEvent: reportEvent,
        getLaunchInfo: getLaunchInfo,
        checkSidebarAvailable: checkSidebarAvailable,
        navigateToSidebar: navigateToSidebar,
        setupShare: setupShare,
        shareApp: shareApp,
        showToast: showToast,
        createAdManager: createAdManager,
        canRecommend: canRecommend,
        isRecommendShowing: isRecommendShowing,
        setRecommendHooks: setRecommendHooks,
        preloadRecommend: preloadRecommend,
        showRecommend: showRecommend,
        destroyRecommend: destroyRecommend,
        getLoggedEvents: function () { return events.slice(); },
    };
}

const exported = {
    RECOMMEND_OPENLINK: RECOMMEND_OPENLINK,
    AdManager: AdManager,
    createHostAdapter: createHostAdapter,
    detectPlatform: detectPlatform,
    getDeviceProfile: getDeviceProfile,
    parseLaunchInfoFromOptions: parseLaunchInfoFromOptions,
};

if (typeof globalThis !== "undefined") {
    globalThis.NexusWebGL = Object.assign(globalThis.NexusWebGL || {}, exported);
}
if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
}
})();
