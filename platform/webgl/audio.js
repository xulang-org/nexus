(function () {
"use strict";

function detectHostAudioApi(explicit) {
    if (explicit) return explicit;
    if (typeof dy !== "undefined" && dy) return dy;
    if (typeof wx !== "undefined" && wx) return wx;
    if (typeof tt !== "undefined" && tt) return tt;
    return null;
}

function acquireAudioContext(api) {
    if (api && typeof api.getAudioContext === "function") {
        try {
            var ctx = api.getAudioContext();
            if (ctx) return { ctx: ctx, isHostManaged: true };
        } catch (_e) {}
    }
    var Ctor = typeof AudioContext === "function"
        ? AudioContext
        : (typeof webkitAudioContext === "function" ? webkitAudioContext : null);
    if (Ctor) {
        try {
            return { ctx: new Ctor(), isHostManaged: false };
        } catch (_e2) {}
    }
    return { ctx: null, isHostManaged: false };
}

function WebGLAudioBank(options) {
    var opts = options || {};
    this.sfxMap = opts.sfxMap || {};
    this.bgmSrc = opts.bgmSrc || "";
    this.bgmVolume = typeof opts.bgmVolume === "number" && Number.isFinite(opts.bgmVolume) ? opts.bgmVolume : 0.28;
    this.sfxVolume = typeof opts.sfxVolume === "number" && Number.isFinite(opts.sfxVolume) ? opts.sfxVolume : 0.72;
    this.api = detectHostAudioApi(opts.hostApi);
    this.decodeWithWebAudio = opts.decodeWithWebAudio !== false;
    this.preloadOnUnlock = opts.preloadOnUnlock !== false;

    this.unlocked = false;
    this.paused = false;
    this.muted = false;
    this._interrupted = false;
    this._ctx = null;
    this._isHostCtx = false;
    this._buffers = Object.create(null);
    this._loading = Object.create(null);
    this._pool = Object.create(null);
    this._bgm = null;
    this._interruptBound = false;

    var self = this;
    this._onInterruptBegin = function () {
        self._interrupted = true;
        self.pauseBgm();
    };
    this._onInterruptEnd = function () {
        self._interrupted = false;
        if (self.unlocked && !self.paused && !self.muted) {
            self.playBgm();
        }
    };
}

WebGLAudioBank.prototype.getContext = function () {
    return this._ctx;
};

WebGLAudioBank.prototype._bindInterruptions = function () {
    if (this._interruptBound || !this.api) return;
    try {
        if (typeof this.api.onAudioInterruptionBegin === "function") {
            this.api.onAudioInterruptionBegin(this._onInterruptBegin);
        }
        if (typeof this.api.onAudioInterruptionEnd === "function") {
            this.api.onAudioInterruptionEnd(this._onInterruptEnd);
        }
        this._interruptBound = true;
    } catch (_e) {}
};

WebGLAudioBank.prototype._ensureBgm = function () {
    if (this._bgm || !this.unlocked || !this.bgmSrc) return this._bgm;
    var self = this;
    var player = null;
    if (this.api && typeof this.api.createInnerAudioContext === "function") {
        try {
            player = this.api.createInnerAudioContext();
            player.autoplay = false;
            player.loop = true;
            player.volume = this.bgmVolume;
            player.src = this.bgmSrc;
            try { player.obeyMuteSwitch = false; } catch (_e0) {}
            if (typeof player.onEnded === "function") {
                player.onEnded(function () {
                    if (self.unlocked && !self.paused && !self.muted && !self._interrupted) {
                        try {
                            if (typeof player.seek === "function") player.seek(0);
                            player.play();
                        } catch (_e1) {}
                    }
                });
            }
        } catch (_e2) {
            player = null;
        }
    }
    if (!player && typeof Audio === "function") {
        try {
            player = new Audio(this.bgmSrc);
            player.preload = "auto";
            player.loop = true;
            player.volume = this.bgmVolume;
        } catch (_e3) {
            player = null;
        }
    }
    this._bgm = player;
    return player;
};

WebGLAudioBank.prototype.playBgm = function () {
    if (!this.unlocked || this.paused || this.muted || this._interrupted || !this.bgmSrc) return;
    var bgm = this._ensureBgm();
    if (!bgm) return;
    try {
        var p = bgm.play();
        if (p && typeof p.catch === "function") p.catch(function () {});
    } catch (_e) {}
};

WebGLAudioBank.prototype.pauseBgm = function () {
    if (!this._bgm) return;
    try {
        if (typeof this._bgm.pause === "function") this._bgm.pause();
    } catch (_e) {}
};

WebGLAudioBank.prototype.unlock = function () {
    if (this.unlocked) {
        if (this._ctx && !this._isHostCtx && typeof this._ctx.resume === "function" &&
            (this._ctx.state === "suspended" || this._ctx.state === "interrupted")) {
            try {
                var r = this._ctx.resume();
                if (r && typeof r.catch === "function") r.catch(function () {});
            } catch (_e) {}
        }
        if (!this.paused && !this.muted && !this._interrupted && this._bgm && this._bgm.paused) {
            this.playBgm();
        }
        return;
    }
    this.unlocked = true;
    this._bindInterruptions();
    if (this.decodeWithWebAudio) {
        var acq = acquireAudioContext(this.api);
        this._ctx = acq.ctx;
        this._isHostCtx = acq.isHostManaged;
        if (this._ctx && !this._isHostCtx && typeof this._ctx.resume === "function" &&
            (this._ctx.state === "suspended" || this._ctx.state === "interrupted")) {
            try {
                var res = this._ctx.resume();
                if (res && typeof res.catch === "function") res.catch(function () {});
            } catch (_e2) {}
        }
        if (this.preloadOnUnlock && this._ctx && typeof this._ctx.decodeAudioData === "function" &&
            typeof fetch === "function") {
            var keys = Object.keys(this.sfxMap);
            for (var i = 0; i < keys.length; i += 1) {
                this._preload(keys[i]);
            }
        }
    }
    if (this.bgmSrc && !this.paused && !this.muted && !this._interrupted) {
        this.playBgm();
    }
};

WebGLAudioBank.prototype._preload = function (id) {
    var src = this.sfxMap[id];
    if (!src || this._buffers[id] || this._loading[id] || !this._ctx) return;
    this._loading[id] = true;
    var self = this;
    fetch(src)
        .then(function (resp) { return resp && resp.ok ? resp.arrayBuffer() : null; })
        .then(function (buf) {
            if (!buf || !self._ctx) return null;
            return self._ctx.decodeAudioData(buf);
        })
        .then(function (decoded) {
            if (decoded) self._buffers[id] = decoded;
        })
        .catch(function () {})
        .finally(function () { self._loading[id] = false; });
};

WebGLAudioBank.prototype.setPaused = function (flag) {
    var next = Boolean(flag);
    if (this.paused === next) return;
    this.paused = next;
    if (next) {
        this.pauseBgm();
    } else if (this.unlocked && !this.muted && !this._interrupted) {
        this.playBgm();
    }
};

WebGLAudioBank.prototype.setMuted = function (flag) {
    var next = Boolean(flag);
    if (this.muted === next) return;
    this.muted = next;
    if (next) {
        this.pauseBgm();
    } else if (this.unlocked && !this.paused && !this._interrupted) {
        this.playBgm();
    }
};

WebGLAudioBank.prototype.playBatch = function (ids) {
    if (!this.unlocked || this.paused || this.muted || this._interrupted || !Array.isArray(ids)) return;
    for (var i = 0; i < ids.length; i += 1) {
        this.play(ids[i] | 0);
    }
};

WebGLAudioBank.prototype.play = function (id, playOpts) {
    if (!this.unlocked || this.paused || this.muted || this._interrupted) return false;
    var src = this.sfxMap[id];
    if (!src) return false;
    var vol = (playOpts && typeof playOpts.volume === "number" && Number.isFinite(playOpts.volume))
        ? Math.max(0, Math.min(1, playOpts.volume))
        : this.sfxVolume;
    var rate = (playOpts && typeof playOpts.playbackRate === "number" && Number.isFinite(playOpts.playbackRate))
        ? Math.max(0.25, Math.min(4, playOpts.playbackRate))
        : 1.0;

    if (this._ctx && this._buffers[id]) {
        try {
            var source = this._ctx.createBufferSource();
            source.buffer = this._buffers[id];
            if (source.playbackRate && rate !== 1.0) {
                source.playbackRate.value = rate;
            }
            var gain = typeof this._ctx.createGain === "function" ? this._ctx.createGain() : null;
            if (gain) {
                gain.gain.value = vol;
                source.connect(gain);
                gain.connect(this._ctx.destination);
            } else {
                source.connect(this._ctx.destination);
            }
            source.start(0);
            return true;
        } catch (_e) {}
    }

    var player = this._pool[id];
    if (!player) {
        if (this.api && typeof this.api.createInnerAudioContext === "function") {
            try {
                player = this.api.createInnerAudioContext();
                player.autoplay = false;
                player.loop = false;
                player.src = src;
                try { player.obeyMuteSwitch = false; } catch (_e0) {}
                this._pool[id] = player;
            } catch (_e1) {
                player = null;
            }
        }
        if (!player && typeof Audio === "function") {
            try {
                player = new Audio(src);
                player.preload = "auto";
                this._pool[id] = player;
            } catch (_e2) {
                player = null;
            }
        }
    }
    if (!player) return false;
    try { player.volume = vol; } catch (_e3) {}
    try {
        if (typeof player.stop === "function") player.stop();
        else if (typeof player.pause === "function") player.pause();
        if (typeof player.seek === "function") player.seek(0);
    } catch (_e4) {}
    try {
        var p = player.play();
        if (p && typeof p.catch === "function") p.catch(function () {});
        return true;
    } catch (_e5) {
        return false;
    }
};

WebGLAudioBank.prototype.dispose = function () {
    if (this._interruptBound && this.api) {
        try {
            if (typeof this.api.offAudioInterruptionBegin === "function") {
                this.api.offAudioInterruptionBegin(this._onInterruptBegin);
            }
            if (typeof this.api.offAudioInterruptionEnd === "function") {
                this.api.offAudioInterruptionEnd(this._onInterruptEnd);
            }
        } catch (_e0) {}
        this._interruptBound = false;
    }
    if (this._bgm) {
        try {
            if (typeof this._bgm.stop === "function") this._bgm.stop();
            else if (typeof this._bgm.pause === "function") this._bgm.pause();
            if (typeof this._bgm.destroy === "function") this._bgm.destroy();
        } catch (_e1) {}
        this._bgm = null;
    }
    var keys = Object.keys(this._pool);
    for (var i = 0; i < keys.length; i += 1) {
        var pl = this._pool[keys[i]];
        try { if (pl && typeof pl.destroy === "function") pl.destroy(); } catch (_e2) {}
    }
    this._pool = Object.create(null);
    this._buffers = Object.create(null);
    this._loading = Object.create(null);
    this._ctx = null;
};

function createAudioBank(options) {
    return new WebGLAudioBank(options);
}

var exported = {
    WebGLAudioBank: WebGLAudioBank,
    createAudioBank: createAudioBank,
};

if (typeof globalThis !== "undefined") {
    globalThis.NexusWebGL = Object.assign(globalThis.NexusWebGL || {}, exported);
}
if (typeof module !== "undefined" && module.exports) {
    module.exports = exported;
}
})();
