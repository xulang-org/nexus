# Nexus 多平台构建与商店发行指南

> 返回总览：[README.md](../README.md)

## Phone 原生 2D / 3D 示例

`examples/phone_arena`（2D）、`examples/phone_3d`（3D）、`examples/isometric_2d` 和 `examples/hd2d_scene`（2.5D）使用场景树、固定时钟与标准 GPU 渲染，经 `--phone-profile game` 原生宿主直出画面：
- `integration/viewport` 与 `integration/application`（`AppHost` / `Viewport` / `fit_letterbox`）统一处理 `safe_area()` 屏幕安全区布局、前后台恢复代次、`EVENT_BACK_REQUESTED` 暂停/退出与双端资源/私有存档路径解析。
- `examples/phone_arena`：左下半屏浮动摇杆 + 右侧加速（Hold）+ 暂停（Tap）收集六枚宝石，结合纯 Xu 标准库 `#image/png`、`#audio/stream` 与 `arena-v1.json` 原子存档恢复；触摸使用逻辑窗口坐标并按屏幕尺度缩放 HUD 控件，渲染按像素分辨率缩放。
- `examples/phone_3d`：`AppHost` + `TouchControls` + `TouchPad`（未命中按钮区域由单指拖动控制轨道旋转，双指支持捏合缩放/桌面滚轮），通过 `Device3D.set_max_render_pixels(921600)` 控制移动端 3D 渲染像素预算并保留全分辨率 `Overlay2D` + `UiFrame` HUD 叠加、贴图 PBR 立方体与 `Back` 暂停/退出。
- `examples/isometric_2d`：左下角浮动摇杆移动，轻触地面格着色，右上角按钮暂停或继续。Android 返回键暂停，再按一次退出。场景和图集由应用包提供，角色移动沿用桌面的瓦片碰撞。
- `examples/hd2d_scene`：浮动摇杆移动，左上角切换正交与透视镜头，右上角暂停。窄屏保留横向取景。画布 HUD 以输出分辨率合成，3D 内部分辨率最多 921,600 像素，单张阴影或单级级联最多 256×256。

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

生成工程携带源码、对象和资源，之后原生构建可离线执行；iOS 安装需要匹配的开发签名与 provisioning。
Android 准备 Android SDK/NDK、JDK，以及 PATH 中的 `glslangValidator` 或 `glslc`。生成 `libmain.so`，执行 16 KiB ELF 对齐、`zipalign -P 16` 和 `apksigner verify`。
PNG 解码与音频输出直接由纯 Xu 标准库 `#image/png` 与 `#audio/stream` 提供，无需额外原生桥接库。示例构建脚本在忽略的 `build` 目录准备 shader、PNG 与 WAV 清单 `phone.resources`，资源通过 `app_host.resolve_resource` / `app.resource_path()` 读取。

`phone_arena` 使用 `app_host.resolve_data("arena-v1.json", "build")` / `app.data_path("arena-v1.json")` 保存位置、六个宝石收集mask和暂停状态：
移动时最多每秒写一次，松手、收集、暂停变化和正常退出会立即写入；同目录临时文件 + rename 原子替换；损坏小文件保留为 `.rejected-<timestamp>` 并重置。

`integration/frame` 本身不依赖 Phone、GPU 或 SceneTree：宿主传入单调时间和恢复代数即可使用；`integration/application.AppHost` 在此基础上收口窗口事件流、恢复复位、`safe_area` 与返回键调度。
## 微信小程序 WebGL

`examples/miniprogram` 是微信小程序页面中的 2D WebGL 1 示例。Xu 编译成随包 WASM，运行碰撞与宝石收集并录制带纹理的画布批次。微信宿主通过 `WXWebAssembly` 加载模块，通过原生 `canvas type="webgl"` 上传图集和顶点，处理触摸、尺寸变化及页面前后台。按住或拖动可以绕过墙壁收集宝石。

使用上文的 SDK 和 Node.js，在 Nexus 根目录运行 `make miniprogram-test`。

用微信开发者工具打开 `build/nexus-miniprogram`。仅生成工程可运行 `make miniprogram`。需要使用自己的小程序 AppID 时，用 `tools/build_miniprogram.py --appid` 生成对应工程。当前 SDK 需要支持 `--wasm-export`，小程序需要提供 `WXWebAssembly` 和 WebGL Canvas。

## 微信小游戏 WebGL（`wechat-game`）

对于需要独立以「小游戏」类目上架与接入流量主广告的项目，`tools/build_miniprogram.py --platform wechat-game`（及 `examples/wechat_minigame/project` 模板）输出标准微信小游戏工程（`game.json`、`game.js`、`compileType: "game"`），通过 `wx.createCanvas()` 与 `WXWebAssembly` 运行；同时 `platform/webgl/canvas.js` 支持可选 2D HUD 叠加纹理层，`platform/webgl/wasm.js` 提供 `NXE1` 持久化会话协议，`platform/webgl/minigame_host.js` 提供覆盖微信 / 抖音 / Web 的统一 `AdManager`、音频/震动/安全区与本地存档适配器。在 Nexus 根目录运行 `make wechat-minigame-test` 进行完整验证。
## 抖音小游戏 WebGL

抖音小游戏与微信小程序共用同一份 2D Wasm 和 WebGL 1 渲染器。抖音入口通过 `tt.createCanvas()` 获取全屏画布，处理触摸、尺寸与前后台，并用 `TTWebAssembly` 加载随包模块。按住或拖动控制角色，集齐三颗宝石后点画布内任意位置可以重开。基础库从 3.7.0.0 提供 `TTWebAssembly`。 [抖音小游戏开发指南](https://developer.open-douyin.com/docs/resource/zh-CN/mini-game/develop/guide/dev-guide/bytedance-mini-game) · [TTWebAssembly](https://developer.open-douyin.com/docs/resource/zh-CN/mini-game/guide/minigame/optimization)

使用上文的 SDK 和 Node.js，在 Nexus 根目录运行 `make douyin-test`。

`make douyin` 仅生成 `build/nexus-douyin`。在抖音开发者工具中按「小游戏」导入此目录并选择自己的小游戏 AppID，也可用 `tools/build_miniprogram.py --platform douyin --appid <AppID>` 写入工程配置。 [导入指南](https://developer.open-douyin.com/docs/resource/zh-CN/mini-game/guide/minigame/develop/)

## 抖音小站高性能运行时（`xiaozhan_runtime.js`）

`platform/webgl/xiaozhan_runtime.js` 提供面向抖音小站（`dy` 容器）的 ES2017 零依赖运行时底座（兼容 `minigame_fortify_checks.py` 静态审计）：

- `detectSoftwareWebGL(gl)`：仅识别 SwiftShader / llvmpipe 等软件渲染器，避免真机硬件 GPU 误触发降频锁死。
- `createTwoFingerTracker()`：校准的双指捏合缩放（张开放大 / 捏合缩小）+ `cosSim > 0.55` 平行平移防误触 + 单指锚点保护。
- `createXiaozhanScheduler()`：硬件 GPU 直驱原生 `requestAnimationFrame` 并主动设置 `dy.setPreferredFramesPerSecond(60)` 与 `dy.platform.setTouchThrottle(0)`；静态空闲 0% GPU 休眠；按实测帧耗时平滑调整分辨率倍率（`1.0 → 0.85 → 0.72`）与阴影更新间隔（软件渲染器仍按固定间隔让出主线程）。
- `createXiaozhanHudGate()`：交互拖拽/缩放期间抑制动态引导元素的离屏 2D 纹理重传，仅在离散 UI 状态变化或松手后提交上传。
- `createXiaozhanInput()`：直连 `dy.onTouchStart/Move/End/Cancel` 与桌面鼠标 `pointer*` 兜底，内置触点去重且不读取 `canvasX/canvasY`。
- `createXiaozhanCloudArchive()` / `createXiaozhanLifecycle()`：封装 `dy.loadArchive/saveArchive`（先读后写 + 3.1s 合并防限频）以及 `deferFeedReady` / `onLifecycleChange` / `watchSafeArea` 生命周期。

运行 `make douyin-xiaozhan-test` 执行全部回归测试。

## 统一 WebGL 3D 管线（`NX3D` v1 / `NXH1`）、双格式 SDK 与统一构建器

Nexus 为微信/抖音小游戏、抖音小站与 Web 提供官方统一 WebGL 1 3D 栈，消除各游戏自造 `renderer3d.js`、手写字节偏移 `codec.xu` 与跨项目拷贝运行时脚本：

- **轻量纯 Xu 3D 核心**：
  - `resources/camera/gl_camera.xu`：标准 OpenGL `[-1, 1]` NDC 透视（含竖屏光轴偏移 `shift_ndc_y`）、`mat4_look_at`、轨道/FPS 相机、射线反投影与世界坐标投影。
  - `resources/mesh/builder3d.xu`：变换拼接、26 面圆角倒角盒、车削旋转体、圆环与平滑法线重算。
- **游标编解码器与 `NX3D` v1 帧协议（`integration/rendering/webgl/`）**：
  - `state_codec.xu`：`BinWriter` / `BinReader`（带版本头与越界保护，零字符串拷贝）及 `O(n)` 转义安全的 `HostJsonWriter`。
  - `scene3d_wire.xu`：统一可扩展的 `NX3D` v1 帧编码器（144 B 基头 + 最多 32 个 `custom_f32`、16 B/20 B 量化网格、56 B 实例、自动不透明按网格排序与半透明从远到近排序）。
  - `NXE1` 默认状态/宿主预算升级为 `MAX_STATE_BYTES = 524288`（512 KiB）、`MAX_HOST_BYTES = 131072`（128 KiB），`wasm.js` 支持按需配置（硬上限 4 MiB / 1 MiB）。
- **官方 JS 运行时模块（`platform/webgl/`，严格 ES2017 IIFE+CJS）**：
  - `renderer3d.js`：`NexusRenderer3D`（内置 `NX3D` v1 与兼容 `NXS3` 88/104/132 B 解码、`NXH1` 高模包保护槽位、阴影 FBO、多材质 PBR/金属/塑料/发光/玻璃/阴影着色、自定义 `backdropFS`/`objectFS`/`extraUniforms` 钩子、单 Quad 2D HUD 叠加层与上下文丢失恢复）。
  - `audio.js`：`WebGLAudioBank` / `createAudioBank`（统一 `dy`/`wx`/`tt`/Web AudioContext 解码缓冲与 `createInnerAudioContext`/`HTMLAudioElement` 池、首击解锁、中断恢复与 BGM 循环）。
- **工具链（`tools/`）**：
  - `webgl_sdk.py`：零正则干净导出 CJS（含 `minigame_fortify` 清洗）与原生 ESM（含 `index.js` barrel）。
  - `gen_state_codec.py`：由声明式 JSON Schema 生成基于 `BinWriter`/`BinReader` 的 `codec.xu`。
  - `bake_nxh1.py`：纯 Python 离线 `NXH1` 量化高模烘焙与校验工具（含 Wavefront OBJ 加载）。
  - `build_webgl_app.py`：统一构建器，封装 `wasm32-wasi` 编译、Wasm3 `max_locals <= 900` 门禁、SDK 导出、小站官方脚手架拷贝、禁用后缀检查与包体预算校验。

运行 `make webgl-3d-pipeline-test webgl-sdk-test` 验证全部新增模块与工具。
## 小程序与小游戏 3D WebGL 测试

使用上文的 SDK，安装 Node.js，在 Nexus 根目录运行测试。

```bash
make webgl-3d-test
```

分别导入 `build/nexus-miniprogram-3d` 和 `build/nexus-douyin-3d`。拖动画布旋转相机，观察贴图箱子和球体的透视与遮挡。微信页面的「复位」恢复初始视角。单独生成工程可运行 `make miniprogram-3d` 或 `make douyin-3d`。 [WebGL 帧协议](../integration/rendering/webgl/frame.xu)

两端打包相同的 `assets/crate.glb` 和 Wasm。GLB 生成时内嵌现有的 UV 测试图。运行时由 Xu 解码静态索引图元和 PNG，WebGL 1 上传网格和 RGBA 纹理，并使用 Reverse-Z 深度测试。旋转视角时只更新 68 字节相机包。该示例覆盖单个图元、UV0、内嵌不透明底色 PNG 和简单方向光，原生管线另有 PBR 材质与阴影回归。

`make webgl-3d-test` 对比两端的 GLB、解码数据和相机包，检查 300 次相机更新后 Wasm 线性内存的页数保持稳定。当前 GLB 为 3,080 字节，静态网格数据与 RGBA 纹理合计 169,396 字节。设备的进程内存和帧时间需另外测量。

微信和抖音开发者工具的模拟器已验证 2D 触控、收集与重开。带贴图的 3D 示例也在两端模拟器通过贴图与深度的像素对照，以及触控改变视角的检查。微信另验证了页面隐藏后返回仍保留视角，及手动复位恢复初始矩阵。

真机预览使用有开发权限的平台 AppID，在手机微信或抖音客户端中打开。本次微信预览包为 629,585 字节。两端带贴图 3D 的真机结果、进程内存和帧时间仍待验收。
## Steamworks 与 SteamPipe 集成

Nexus 按四层边界接入 Steam 生态，保持引擎核心仓库**零专有 SDK 头文件或二进制**：

- **数据层 (`resources/steam`)**：`SteamAppConfig`（AppID、DepotID、分支、Cloud 配额、DLC、成就、统计、排行榜）JSON 编解码、严格云存档路径校验，以及 SteamPipe `steam_appid.txt`、`depot_build_<id>.vdf` 与 `app_build_<id>.vdf` 生成器。
- **平台层 (`native/steam.c` + `platform/steam`)**：`nexus_steam.xulib` 通过 `dlopen`/`LoadLibraryA` 在运行时按需查找 `XU_NEXUS_STEAM_LIBRARY` 或标准 `libsteam_api.dylib` / `libsteam_api.so` / `steam_api64.dll` 符号并绑定 Valve Flat C API。
- **服务层 (`steam`)**：提供统一 `SteamClient`（`init_native` / `init_mock` / `init_auto` 无库自动回退），覆盖成就与进度、Int/Float 统计、Cloud 读写删与配额校验、排行榜排序、DLC 检测、Workshop UGC 列表、大厅元数据与 `SteamMockBus` P2P 路由。
- **集成层 (`integration/steam`)**：`SteamRuntimeBridge`（Overlay 激活自动暂停 `ScaledClock`、清零 `InputMap` 与 Steam Deck 1.25× HUD 缩放）、`SteamSaveStore`（`NXSV1|<sha256>|` 完整性存档信封）、`SteamNetBridge`（封装 `networking` 二进制包走 Steam P2P）与 `mount_workshop_bundle`（HMAC-SHA256 校验订阅模组）。
- **工具链 (`cmd/project`)**：新增 `nexus-project steam-validate <steam.json>` 与 `nexus-project steam-stage <project.json> --steam <steam.json> --output <dir>`。

```sh
make native-steam steam-data-test steam-test steam-native-test
```
## 主机平台（Xbox GDK、PlayStation 5/4、Nintendo Switch）与统一平台层

Nexus 为 **Steam PC、Xbox（Series X|S / Xbox PC GDK）、PlayStation（PS5 / PS5 Pro / PS4）与 Nintendo Switch（Switch / Switch 2）**提供统一四层接口，同样坚持**仓库零专有主机 SDK**：

- **主机数据与认证规则 (`resources/console`)**：12 档硬件渲染/显存/安全区预算（Series X/S、Xbox PC、PS5/5 Pro、PS4、Switch、Switch 2、PC Steam、TapTap Android/iOS/PC），`XboxAppConfig`（`MicrosoftGame.config`、`layout.xml`）、`PlayStationAppConfig`（`sce_sys/param.json`、`package.gp5`、UDS 奖杯/活动 JSON）、`SwitchAppConfig`（`.nmeta` XML 声明、掌机/底座动态分辨率表 `switch_resolution`）、HD Rumble（40–1280 Hz）/脉冲扳机/自适应扳机校验，以及 XR/TRC/Lotcheck 自动合规检查。
- **动态原生桥 (`native/console.c` + `platform/console`)**：按平台族分别动态加载 `XU_NEXUS_XBOX_DRIVER`（Xbox GDK）、`XU_NEXUS_PS_DRIVER`（PlayStation SDK）或 `XU_NEXUS_SWITCH_DRIVER`（Nintendo SDK）导出的 `nexus_console_v1_*` C 符号（含 Switch `operation_mode` 与 `npad_style` 查询），未提供驱动时无缝切换至离线模拟器。
- **主机运行时 (`console`)**：Xbox 成就/脉冲扳机/Connected Storage/Quick Resume/MPSD 会话；PlayStation 奖杯（全解锁自动颁发白金奖杯）/PS5 Activities/DualSense 自适应扳机与灯条/亚区 `Circle`/`Cross` 确认键切换/`sceSaveData` 配额管理；Nintendo Switch 掌机（100% 安全区 + 触屏 + `A` 东侧确认键）与底座（90% 电视安全区 + Pro 手柄）动态切换、HD Rumble 频率控制、AOC（追加内容索引）与 `save:/` 挂载配额。
- **跨平台统一门面 (`integration/platform_services`)**：`PlatformServices`、`UnifiedRuntimeBridge`（Overlay/Constrained/Rest Mode/Home-Sleep/TapTap Moment & 防沉迷自动暂停并清零按键、挂起冲刷存档、断连暂停、主账号登出或切换账号回标题、`90%` 电视安全边距、Switch 掌机/底座实时分辨率与触屏状态切换）与 `UnifiedSaveStore`（跨五端 **Steam / Xbox / PlayStation / Switch / TapTap** SHA-256 `NXSV1` 防篡改存档）。
- **主机打包 CLI (`cmd/project`)**：新增 `xbox-validate`、`xbox-stage`、`ps-validate`、`ps-stage`、`switch-validate`、`switch-stage`、`taptap-validate`、`taptap-stage`。

```sh
make native-console console-data-test console-test console-native-test
```
## TapTap（TapSDK v4：Android / iOS / PC）集成

Nexus 为 **TapTap 中国区（CN）与国际区（Global）**的 **Android / iOS / PC** 发行提供完整四层接入，同样坚持**仓库零专有 TapSDK 头文件或二进制**：

- **配置、防沉迷法规与审核 (`resources/taptap`)**：`TapTapAppConfig` JSON 编解码与校验、CN 国家新闻出版署未成年人充值单笔与月累计限额检查（8 岁以下禁止、8–15 岁单笔 ¥50/月 ¥200、16–17 岁单笔 ¥100/月 ¥400）、CN 实名防沉迷/CADPA 适龄提示与版号上线审计，以及 `taptap_sdk_config.json` / `TapTapAndroidManifest.xml` / `TapTapInfo.plist` / `taptap_client_id.txt` 生成器。
- **动态原生桥 (`native/taptap.c` + `platform/taptap`)**：`nexus_taptap.xulib` 通过 `dlopen`/`LoadLibraryA` 运行时按需加载 `XU_NEXUS_TAPTAP_LIBRARY` 或 `libnexus_taptap_sdk.*` 导出的 `nexus_taptap_v1_*` C 符号（34 个导出函数），未加载外部库时无缝回退本地确定性模拟器。
- **TapTap 运行时 (`taptap`)**：`TapTapClient` 统一提供 TapTap 登录/登出/切换账号、实名防沉迷与消费限额、正版校验（TapLicense）与 DLC 检查、普通与增量成就、CloudSave 存档与配额校验、排行榜降序排名、TapTap Moments 动态社区与更新检查，并支持本地 JSON/Cloud 状态持久化。
- **分发 CLI (`cmd/project`)**：新增 `nexus-project taptap-validate <taptap.json>` 与 `nexus-project taptap-stage <project.json> --taptap <taptap.json> --output <dir>`。

```sh
make native-taptap taptap-data-test taptap-test taptap-native-test
```
