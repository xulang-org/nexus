# Nexus Multi-Platform Build & Store Distribution Guide

> Back to Overview: [README.en.md](../README.en.md)

## Native Phone 2D / 3D Examples

`examples/phone_arena` (2D), `examples/phone_3d` (3D), `examples/isometric_2d`, and `examples/hd2d_scene` (2.5D) use the scene tree, fixed-timestep clock, and standard GPU rendering, presenting directly through the `--phone-profile game` native host:
- `integration/viewport` and `integration/application` (`AppHost` / `Viewport` / `fit_letterbox`) unify `safe_area()` screen safe-area layout, foreground/background resume generations, `EVENT_BACK_REQUESTED` pause/exit handling, and dual-platform bundled-asset / private-save path resolution.
- `examples/phone_arena`: lower-left floating joystick + right-side boost (Hold) + pause (Tap) to collect six gems, combining pure-Xu stdlib `#image/png`, `#audio/stream`, and `arena-v1.json` atomic save recovery; touch uses logical window coordinates and scales HUD controls with display density, while rendering scales by pixel resolution.
- `examples/phone_3d`: `AppHost` + `TouchControls` + `TouchPad` (single-finger drag outside buttons orbits the camera; two-finger pinch zooms / desktop scroll wheel), enforces a mobile 3D pixel budget via `Device3D.set_max_render_pixels(921600)` while keeping full-resolution `Overlay2D` + `UiFrame` HUD overlay, textured PBR cubes, and `Back` pause/exit.
- `examples/isometric_2d`: lower-left floating joystick to move, tap ground tiles to tint them, top-right button to pause/resume. Android Back pauses and pressing it again exits. Scene and atlas are bundled in the app package, and character movement reuses desktop tile collision.
- `examples/hd2d_scene`: floating joystick to move, top-left toggle between orthographic and perspective cameras, top-right pause button. Narrow screens preserve horizontal framing. Canvas HUD composites at output resolution; internal 3D resolution is capped at 921,600 pixels, and each shadow map or CSM cascade is capped at 256×256.

```sh
NEXUS_PHONE_SDK=/path/to/xu-0.18.4
export XU_ROOT="$NEXUS_PHONE_SDK" XU_STDLIB_ROOT="$NEXUS_PHONE_SDK/src"
python3 tools/build_phone.py --xu "$NEXUS_PHONE_SDK/bin/xu" \
  --example phone_arena --target ios-arm64 \
  --output build/phone-arena-ios --bundle-id org.example.phonearena
./build/phone-arena-ios/build.sh

python3 tools/build_phone.py --xu "$NEXUS_PHONE_SDK/bin/xu" \
  --example phone_3d --target android-arm64 \
  --output build/phone-3d-android --bundle-id org.example.phone3d
./build/phone-3d-android/build.sh
```

The generated project bundles source code, object files, and assets so subsequent native builds run offline; iOS installation requires matching development signing and provisioning profiles.
Android requires Android SDK/NDK, JDK, and `glslangValidator` or `glslc` on `PATH`. It builds `libmain.so` and runs 16 KiB ELF alignment, `zipalign -P 16`, and `apksigner verify`.
PNG decoding and audio output are provided directly by the pure-Xu stdlib `#image/png` and `#audio/stream` with no extra native bridge libraries. Example build scripts stage shaders, PNGs, and WAVs in the ignored `build` directory under the `phone.resources` manifest, and assets are read via `app_host.resolve_resource` / `app.resource_path()`.

`phone_arena` uses `app_host.resolve_data("arena-v1.json", "build")` / `app.data_path("arena-v1.json")` to store position, the six-gem collection mask, and pause state:
written at most once per second while moving, and flushed immediately on release, gem pickup, pause transitions, and clean exit; writes use a same-directory temp file + `rename` atomic replacement; corrupt small files are preserved as `.rejected-<timestamp>` and reset.

`integration/frame` itself does not depend on Phone, GPU, or `SceneTree`: the host simply passes monotonic time and resume generation; `integration/application.AppHost` wraps window event pumping, resume resets, `safe_area`, and back-button dispatch on top of it.

## WeChat Mini Program WebGL

`examples/miniprogram` is a 2D WebGL 1 example inside a WeChat Mini Program page. Xu compiles to a bundled WASM module that runs collision and gem collection and records textured canvas batches. The WeChat host loads the module via `WXWebAssembly`, uploads atlases and vertices through a native `canvas type="webgl"`, and handles touch, resize, and page show/hide events. Hold or drag to navigate around walls and collect gems.

With the SDK above and Node.js installed, run `make miniprogram-test` from the Nexus root.

Open `build/nexus-miniprogram` in WeChat DevTools. To generate the project only, run `make miniprogram`. To use your own Mini Program AppID, generate the project with `tools/build_miniprogram.py --appid`. The current SDK must support `--wasm-export`, and the Mini Program runtime must provide `WXWebAssembly` and a WebGL Canvas.

## WeChat Mini Game WebGL (`wechat-game`)

For projects shipping under the standalone "Mini Game" category with traffic-master ad monetization, `tools/build_miniprogram.py --platform wechat-game` (and the `examples/wechat_minigame/project` template) outputs a standard WeChat Mini Game project (`game.json`, `game.js`, `compileType: "game"`) running via `wx.createCanvas()` and `WXWebAssembly`. `platform/webgl/canvas.js` provides an optional 2D HUD overlay texture layer, `platform/webgl/wasm.js` implements the `NXE1` persistent session protocol, and `platform/webgl/minigame_host.js` provides a unified `AdManager`, audio/vibration/safe-area adapters, and local storage across WeChat, Douyin, and Web. Run `make wechat-minigame-test` from the Nexus root for full verification.

## Douyin Mini Game WebGL

Douyin Mini Game shares the same 2D Wasm and WebGL 1 renderer as WeChat Mini Program. The Douyin entry obtains a full-screen canvas via `tt.createCanvas()`, handles touch, resize, and foreground/background transitions, and loads the bundled module via `TTWebAssembly`. Hold or drag to steer the character, and tap anywhere on the canvas after collecting all three gems to restart. Base library 3.7.0.0+ provides `TTWebAssembly`. [Douyin Mini Game Dev Guide](https://developer.open-douyin.com/docs/resource/zh-CN/mini-game/develop/guide/dev-guide/bytedance-mini-game) · [TTWebAssembly](https://developer.open-douyin.com/docs/resource/zh-CN/mini-game/guide/minigame/optimization)

With the SDK above and Node.js installed, run `make douyin-test` from the Nexus root.

`make douyin` generates `build/nexus-douyin` only. Import this directory as a "Mini Game" in Douyin DevTools and select your own Mini Game AppID, or write it directly into the config with `tools/build_miniprogram.py --platform douyin --appid <AppID>`. [Import Guide](https://developer.open-douyin.com/docs/resource/zh-CN/mini-game/guide/minigame/develop/)

## Mini Program & Mini Game 3D WebGL Tests

With the SDK above and Node.js installed, run the test from the Nexus root:

```bash
make webgl-3d-test
```

Import `build/nexus-miniprogram-3d` and `build/nexus-douyin-3d` respectively. Drag the canvas to orbit the camera and inspect perspective and occlusion on the textured crate and sphere. "Reset" on the WeChat page restores the initial viewpoint. To generate projects standalone, run `make miniprogram-3d` or `make douyin-3d`. [WebGL Frame Protocol](../integration/rendering/webgl/frame.xu)

Both targets bundle the same `assets/crate.glb` and Wasm binary. The GLB embeds the existing UV test texture at build time. At runtime, Xu decodes the static indexed primitives and PNG, WebGL 1 uploads the mesh and RGBA texture, and rendering uses Reverse-Z depth testing. Orbiting updates only a 68-byte camera packet. This sample covers a single primitive, UV0, an embedded opaque-alpha PNG, and simple directional lighting; the native pipeline has separate PBR material and shadow regressions.

`make webgl-3d-test` compares the GLB, decoded data, and camera packets across both targets and verifies that Wasm linear memory page count remains stable across 300 camera updates. The current GLB is 3,080 bytes, and static mesh data plus RGBA texture total 169,396 bytes. Device process memory and frame time must be measured separately.

Both WeChat DevTools and Douyin DevTools simulators have verified 2D touch, collection, and restart. The textured 3D sample also passed pixel-level texture/depth checks and touch camera orbit checks on both simulators. WeChat additionally verified viewpoint preservation across page hide/show and initial matrix restoration on manual reset.

Real-device preview requires a platform AppID with developer access opened in the mobile WeChat or Douyin client. The measured WeChat preview package size was 629,585 bytes. Real-device results, process memory, and frame times for textured 3D on both platforms remain to be verified.

## Steamworks & SteamPipe Integration

Nexus integrates the Steam ecosystem across four layers while keeping **zero proprietary SDK headers or binaries** in the core engine repository:

- **Data layer (`resources/steam`)**: `SteamAppConfig` (AppID, DepotID, branches, Cloud quota, DLC, achievements, stats, leaderboards) JSON codec, strict cloud save path validation, and SteamPipe generators for `steam_appid.txt`, `depot_build_<id>.vdf`, and `app_build_<id>.vdf`.
- **Platform layer (`native/steam.c` + `platform/steam`)**: `nexus_steam.xulib` resolves `XU_NEXUS_STEAM_LIBRARY` or standard `libsteam_api.dylib` / `libsteam_api.so` / `steam_api64.dll` symbols on demand at runtime via `dlopen`/`LoadLibraryA` and binds the Valve Flat C API.
- **Service layer (`steam`)**: unified `SteamClient` (`init_native` / `init_mock` / `init_auto` with automatic fallback when no library is present) covering achievements and progress, Int/Float stats, Cloud read/write/delete and quota checks, leaderboard sorting, DLC detection, Workshop UGC listings, lobby metadata, and `SteamMockBus` P2P routing.
- **Integration layer (`integration/steam`)**: `SteamRuntimeBridge` (auto-pauses `ScaledClock` when Overlay is active, zeroes `InputMap`, and applies Steam Deck 1.25× HUD scaling), `SteamSaveStore` (`NXSV1|<sha256>|` integrity save envelope), `SteamNetBridge` (wraps `networking` binary packets over Steam P2P), and `mount_workshop_bundle` (HMAC-SHA256 verification for subscribed mods).
- **Toolchain (`cmd/project`)**: `nexus-project steam-validate <steam.json>` and `nexus-project steam-stage <project.json> --steam <steam.json> --output <dir>`.

```sh
make native-steam steam-data-test steam-test steam-native-test
```

## Consoles (Xbox GDK, PlayStation 5/4, Nintendo Switch) & Unified Platform Layer

Nexus provides a unified four-layer interface for **Steam PC, Xbox (Series X|S / Xbox PC GDK), PlayStation (PS5 / PS5 Pro / PS4), and Nintendo Switch (Switch / Switch 2)**, likewise maintaining **zero proprietary console SDKs in the repository**:

- **Console data & certification rules (`resources/console`)**: 12 hardware render/VRAM/safe-area profiles (Series X/S, Xbox PC, PS5/5 Pro, PS4, Switch, Switch 2, PC Steam, TapTap Android/iOS/PC), `XboxAppConfig` (`MicrosoftGame.config`, `layout.xml`), `PlayStationAppConfig` (`sce_sys/param.json`, `package.gp5`, UDS trophy/activity JSON), `SwitchAppConfig` (`.nmeta` XML manifest, handheld/docked dynamic resolution table `switch_resolution`), HD Rumble (40–1280 Hz) / impulse trigger / adaptive trigger validation, and automated XR/TRC/Lotcheck compliance checks.
- **Dynamic native bridge (`native/console.c` + `platform/console`)**: dynamically loads `nexus_console_v1_*` C symbols exported by `XU_NEXUS_XBOX_DRIVER` (Xbox GDK), `XU_NEXUS_PS_DRIVER` (PlayStation SDK), or `XU_NEXUS_SWITCH_DRIVER` (Nintendo SDK) per platform family (including Switch `operation_mode` and `npad_style` queries), seamlessly falling back to an offline simulator when no driver is supplied.
- **Console runtime (`console`)**: Xbox achievements / impulse triggers / Connected Storage / Quick Resume / MPSD sessions; PlayStation trophies (auto-awards Platinum when all trophies unlock) / PS5 Activities / DualSense adaptive triggers and lightbar / Asia region `Circle`/`Cross` confirm-button switching / `sceSaveData` quota management; Nintendo Switch handheld mode (100% safe area + touchscreen + east-side `A` confirm button) and docked mode (90% TV safe area + Pro Controller) dynamic switching, HD Rumble frequency control, AOC (Add-On Content indices), and `save:/` mount quotas.
- **Cross-platform unified facade (`integration/platform_services`)**: `PlatformServices`, `UnifiedRuntimeBridge` (auto-pauses and zeroes keys on Overlay/Constrained/Rest Mode/Home-Sleep/TapTap Moment & anti-addiction events, flushes saves on suspend, pauses on controller disconnect, returns to title on primary account sign-out or switch, enforces `90%` TV safe margins, and tracks live Switch handheld/docked resolution and touchscreen state), and `UnifiedSaveStore` (SHA-256 `NXSV1` tamper-evident saves across **Steam / Xbox / PlayStation / Switch / TapTap**).
- **Console packaging CLI (`cmd/project`)**: `xbox-validate`, `xbox-stage`, `ps-validate`, `ps-stage`, `switch-validate`, `switch-stage`, `taptap-validate`, and `taptap-stage`.

```sh
make native-console console-data-test console-test console-native-test
```

## TapTap (TapSDK v4: Android / iOS / PC) Integration

Nexus provides complete four-layer integration for **TapTap China (CN) and Global** distribution across **Android / iOS / PC**, likewise keeping **zero proprietary TapSDK headers or binaries in the repository**:

- **Configuration, anti-addiction regulations & compliance (`resources/taptap`)**: `TapTapAppConfig` JSON codec and validation, CN NPPA minor top-up single-transaction and monthly cumulative cap checks (blocked under age 8, ages 8–15 capped at 50 RMB single / 200 RMB monthly, ages 16–17 capped at 100 RMB single / 400 RMB monthly), CN real-name anti-addiction / CADPA age rating & ISBN launch audit, plus generators for `taptap_sdk_config.json`, `TapTapAndroidManifest.xml`, `TapTapInfo.plist`, and `taptap_client_id.txt`.
- **Dynamic native bridge (`native/taptap.c` + `platform/taptap`)**: `nexus_taptap.xulib` dynamically loads `nexus_taptap_v1_*` C symbols (34 exported functions) from `XU_NEXUS_TAPTAP_LIBRARY` or `libnexus_taptap_sdk.*` at runtime via `dlopen`/`LoadLibraryA`, seamlessly falling back to a deterministic local simulator when no external library is loaded.
- **TapTap runtime (`taptap`)**: `TapTapClient` provides unified TapTap sign-in/sign-out/account switching, real-name anti-addiction and spending caps, license verification (`TapLicense`) and DLC checks, standard and incremental achievements, CloudSave read/write and quota checks, descending-order leaderboards, TapTap Moments social community & update checks, and local JSON/Cloud state persistence.
- **Distribution CLI (`cmd/project`)**: `nexus-project taptap-validate <taptap.json>` and `nexus-project taptap-stage <project.json> --taptap <taptap.json> --output <dir>`.

```sh
make native-taptap taptap-data-test taptap-test taptap-native-test
```
