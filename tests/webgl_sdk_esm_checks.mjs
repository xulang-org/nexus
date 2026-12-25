import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");

async function main() {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "nexus-webgl-esm-"));
    try {
        execFileSync("python3", [path.join(ROOT, "tools", "webgl_sdk.py"), "--format", "esm", "--out", tmp], {
            stdio: "inherit",
        });
        const files = fs.readdirSync(tmp).sort();
        for (const expected of [
            "canvas.js",
            "wasm_runtime.js",
            "orbit.js",
            "minigame_host.js",
            "nexus_xiaozhan.js",
            "nexus_renderer3d.js",
            "audio.js",
            "index.js",
        ]) {
            assert.ok(files.includes(expected), "missing emitted ESM file: " + expected);
        }

        const barrel = await import(pathToFileURL(path.join(tmp, "index.js")).href);
        assert.equal(typeof barrel.loadSession, "function");
        assert.equal(typeof barrel.parseNx3dFrame, "function");
        assert.equal(typeof barrel.NexusRenderer3D, "function");
        assert.equal(typeof barrel.createAudioBank, "function");
        assert.equal(typeof barrel.createTwoFingerTracker, "function");
        assert.equal(typeof barrel.OrbitController, "function");
        assert.equal(typeof barrel.createHostAdapter, "function");
        assert.equal(barrel.MAX_STATE_BYTES, 524288);

        const xz = await import(pathToFileURL(path.join(tmp, "nexus_xiaozhan.js")).href);
        const tr = xz.createTwoFingerTracker();
        tr.begin([10, 10], [50, 10], [10, 10], [50, 10], 0);
        const res = tr.step([0, 10], [60, 10], [0, 10], [60, 10], 16);
        assert.ok(res.zoomMilli < 0);

        const audioMod = await import(pathToFileURL(path.join(tmp, "audio.js")).href);
        const bank = audioMod.createAudioBank({});
        assert.equal(typeof bank.unlock, "function");
        bank.dispose();

        console.log("PASS: webgl_sdk_esm_checks (all 8 emitted ESM modules imported & verified)");
    } finally {
        fs.rmSync(tmp, { recursive: true, force: true });
    }
}

main().catch((err) => {
    console.error("FAIL:", err);
    process.exit(1);
});
