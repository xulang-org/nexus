<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/nexus_lockup_horizontal_dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="brand/nexus_lockup_horizontal_light.svg">
    <img alt="Nexus Engine" src="brand/nexus_lockup_horizontal_light.svg" width="420">
  </picture>
</p>

# Nexus Engine

[English](README.en.md) · [简体中文](README.md)

Nexus Engine 是独立的 Xu 游戏引擎库，模块为 `github.com/xulang-org/nexus`，当前版本 `0.1.9`（对齐 **Xu SDK v0.19.0**）。

引擎以组合与显式生命周期为核心架构：2D/3D 渲染与窗口全面建立在 Xu 标准库 `gpu` / `window` 之上；场景树（`SceneTree` + `RuntimeWorld`）、显式帧图（`FrameGraph3D` + `TransientTexturePool3D` + `ModernPipeline3D`）、Meshlet + Reverse-Z Hi-Z + `R32_UINT` Visibility Buffer、Clustered Forward（`16×16×24`，最高 1024 光源）、Split-Sum GGX IBL、L1 SH + DDGI、GTAO / SSR / Karis Bloom / ACES / TAA、模块化软件 HDR/光栅渲染（`soft_hdr_*3d` / `software_*3d`）、GPU Compute 3×4 线性蒙皮与动画状态机、6-DOF 刚体（`MAX_RIGID_BODIES = 1024`）/ XPBD / 关节布娃娃 / 载具物理、分块 NavMesh + RVO 避障、零分配 XuScript VM 与双轨 C99/Xu AOT、`AssetVfs` / `AssetServer` 签名资源包管线、Audio DSP 与 Spatial 2.0、XACP 自动化控制、XUUI 编辑器（`cmd/project_editor`）与多平台导出均由 Nexus 独立提供；全部 56 套 3D 着色器已提供 MSL / GLSL 450 / HLSL SM 6.0 三后端源码与一致性校验（实机 GPU 像素验证当前覆盖 macOS arm64 / Metal，并包含 iOS / Android / 微信小游戏 / 抖音小游戏工程导出）。

当前使用 Xu **0.19.0**（编译器、标准库与原生桥接工具必须来自同一 SDK）。关于手机实机历史基线（Android Sony XQ-BE72 / iOS iPhone 8）与小程序/小游戏详情，请查阅 [多平台构建与商店发行指南](guides/PLATFORMS.zh-CN.md)。

## 构建所需的 Xu SDK

使用 Xu **0.19.0** 工具链（可直接复用本地已安装或自举构建的 SDK）：

```sh
# 1. 若已将同一版本 SDK 安装到 ~/.xu 或设置 env，先激活环境：
source ~/.xu/env.sh
make sdk

# 2. 或直接使用工作区内/旁侧的 Xu 0.19.0 SDK：
NEXUS_XU_SDK="$(pwd)/build/xu-sdk-0.19.0"
export NEXUS_XU_SDK
export XU_ROOT="$NEXUS_XU_SDK" XU_STDLIB_ROOT="$NEXUS_XU_SDK/src" XUPATH="$NEXUS_XU_SDK/src:$NEXUS_XU_SDK/packages" XU="$NEXUS_XU_SDK/bin/xu"
export PATH="$NEXUS_XU_SDK/bin:$PATH"
make sdk
```

`make sdk` 应输出 `PASS: Xu SDK 0.19.0`。最小消费项目清单 `xu.xun` 示例：

```yaml
module: example/my_game
version: !ver 0.1.0
xu: !ver 0.19.0
deps:
  nexus: github.com/xulang-org/nexus@^0.1.9
```

常用专项与回归验证目标（更多测试清单见 [节点场景与验证契约指南](guides/SCENES_AND_PROJECTS.zh-CN.md#核心契约)）：

- `make nexus-v016-upgrades-test`：运行 `tests/nexus_v016_upgrades_checks.xu`（Phases 1–12：多散射 PBR、PCSS、DDGI、FrameGraph3D 瞬态池、WorldPartition、Netcode、Spatial2.0 等全链路验证；设置 `NEXUS_V016_CPU_ONLY=1` 仅运行纯 CPU 门禁）。
- `make tetris-3d-test` / `make face-sculpt-3d-test`：运行 3D 俄罗斯方块与 3D 面部雕刻工作室 GPU/软件/签名 `.app` 回归。
- `make shader-cross-backend-test`：校验全部 56 套 3D 着色器的 MSL / GLSL 450 / HLSL SM 6.0 源码奇偶性、入口点与绑定槽位约定。
- `make modern-sandbox-test`：无窗口/离屏运行 `examples/modern_sandbox` 60 帧全特性沙盒。
- `make check-core test-core`：无窗口/无 GPU/无 SDL 的核心包检查与回归。
- `make layers` / `make release-identity-check`：检查 8 层架构依赖与全仓清单/文档版本一致性。

## 文档导航

为保持主 README 精简清晰，各领域详细示例、命令行参数与技术细则已按主题拆分至 `guides/`：

| 文档 | 内容范围 |
| --- | --- |
| [guides/RENDERING.zh-CN.md](guides/RENDERING.zh-CN.md) | 2D / 2.5D（等距与 HD-2D）/ 3D PBR 材质与贴图、GLB/OBJ/STL 导入、多光源阴影与 CSM、光源剔除、视锥剔除、LOD 滞回及 Xu 标准 GPU/窗口示例 |
| [guides/SCENES_AND_PROJECTS.zh-CN.md](guides/SCENES_AND_PROJECTS.zh-CN.md) | `.xuscene` v1–v10 格式、场景与 GLB 表面恢复、标准游戏项目布局（`nexus-project init/doctor/layout`）、资产索引与编辑、场景服务组合、核心契约及本机验收 |
| [guides/AUDIO_SCRIPT_AND_SYSTEMS.zh-CN.md](guides/AUDIO_SCRIPT_AND_SYSTEMS.zh-CN.md) | 场景音频与脚本附件、WAV/ADPCM/总线 DSP/Spatial Audio 2.0、XuScript VM 与 AOT 热重载、3D 物理与可玩关卡基线、XACP 智能体控制、多手柄与 i18n |
| [guides/PLATFORMS.zh-CN.md](guides/PLATFORMS.zh-CN.md) | iOS / Android Phone 原生 2D·3D 示例、微信小程序与抖音小游戏 2D·3D WebGL 导出、Steamworks、主机平台（Xbox/PS/Switch）与 TapTap v4 集成 |
| [guides/AI_AGENT_WORKFLOW.zh-CN.md](guides/AI_AGENT_WORKFLOW.zh-CN.md) | AI-Native 闭环工作流：`nexus-mcp` 原生 MCP 服务、`scene.patch`、`critic.check`/`critic.play`、纯 CPU HDR `material.compare`、确定性回放指纹、Argus XACP 自省与编辑器 Activity Feed |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 贡献流程与开发约束 |
| [RELEASES.zh-CN.md](RELEASES.zh-CN.md) / [RELEASES.md](RELEASES.md) | 版本发布说明（中英文） |

## 快速开始与常用命令

构建与运行需要 **Xu 0.19.0**、Clang、Python 3，以及 SDL 3.4+ 开发头文件和运行库（macOS 可通过 `brew install sdl3 pkg-config` 安装；详细环境与着色器准备见 [渲染指南](guides/RENDERING.zh-CN.md#gpu-后端)）。

```sh
# 1. 验证工具链（默认使用 PATH 中的 xu，也可用 XU 选择 Xu 0.19.0 SDK）
make sdk

# 2. 跨平台全模式 CI 检查（契约 + 原生桥 + 着色器 + 62 静态检查 + 69 无头测试 + 6 工具构建）
python3 tools/ci_run.py --modes contracts,shaders,check,test --xu "$XU" --jobs 4

# 3. 常用桌面 2D/3D/工程工具检查与示例
make check
make demo
make demo2d
make demo3d
make demo-physics3d
make demo-glb
```

## 功能完整性

完整性按能否制作、编辑、调试、打包并独立运行 2D/3D 游戏验收，各子系统均需可运行样例、隔离构建和失败路径检查（具体示例与验收口径见 [guides/RENDERING.zh-CN.md](guides/RENDERING.zh-CN.md) 与 [guides/SCENES_AND_PROJECTS.zh-CN.md](guides/SCENES_AND_PROJECTS.zh-CN.md)）。

| 领域 | 当前 `0.1.8` 核心能力摘要 |
| --- | --- |
| 场景与世界 | 混合 2D/3D `SceneTree`（SoA 全局变换缓存、代次池、`ConstraintSolver3D`）、`RuntimeWorld`、`ecs` 并行分块与 `EcsCommandBuffer`、Scene v1–v10、`WorldPartitionGrid`、跨世界持久化 |
| 2D / 2.5D / 3D 渲染 | 标准 GPU 批次、TileMap/Y-Sort、2D 光照软阴影与泛光、`ModernPipeline3D`（`FrameGraphBuilder3D` + `TransientTexturePool3D`、Clustered Forward、Meshlet VisBuffer、Split-Sum IBL、DDGI、GTAO/SSR/Bloom/ACES/TAA）、模块化 `soft_hdr_*3d`/`software_*3d`、56/56 跨后端 3D 着色器 |
| 资产与建模 | `AssetVfs`/`AssetServer`（HMAC-SHA256 签名 `BundleMount` + 热重载/LRU 流式）、glTF/OBJ/STL 编解码与 MikkTSpace/QEM、B-Rep 白盒建模与 BSP CSG |
| 物理 / 导航 / 脚本 / 玩法 | `PhysicsWorld2D`、`RigidBody3D`（`MAX_RIGID_BODIES = 1024`/CCD/BVH/SAP）、XPBD 布料软体、6-DOF 关节布娃娃、Pacejka 载具；分块 NavMesh + RVO + 行为树/效用 AI；XuScript VM + 双轨 AOT；`gameplay` 完整组件 |
| 音频 / UI / 网络 / 工具链 | 32 路混音、ADPCM、DSP、Spatial 2.0；`UiControlTree`、`Overlay2D`、i18n；UDP Delta/预测/RPC 限流；36 模块 `cmd/project_editor`、`project_viewport --modern`、`nexus-project` 五端分发与 XACP |

## 结构分层

产品保持单一 `xu.xun` 与统一版本，全仓 492 个 Xu 源文件、109 个包按 [architecture.json](architecture.json) 定义的 8 层严格单向依赖划分（由 `make layers` / [tools/check_layers.py](tools/check_layers.py) 与 20 套隔离构建脚本持续强制检验）。

| 层 | 职责 | 允许依赖 |
| --- | --- | --- |
| 基础（`foundation`） | 数学、四元数/几何相交、颜色、日志/历史、事件总线、空间索引、原子快照 | 仅 Xu 标准库 |
| 平台（`platform`） | 标准 `PresentSession` 呈现会话与 5 个按需动态加载原生 ABI（零专有 SDK 打包） | `foundation` |
| 数据（`data`） | 资源描述、格式编解码（Scene v1–v10/glTF/OBJ/STL/WAV）、脚本 ABI | `foundation` |
| 服务（`service`） | 渲染（`rendering/{two_d,three_d}`）、物理、音频、导航、AI、动画、ECS、玩法、建模、网络、商店服务 | `foundation`、`platform`、`data` |
| 场景（`scene`） | `Node`、`SceneTree` SoA 缓存、`NodePool`、`ConstraintSolver3D`、`PackedScene`、相机 | `foundation`、`data` |
| 整合（`integration`） | `RuntimeWorld`、`AssetVfs`/`AssetServer`、帧会话桥接、脚本宿主、UI 树、`AppHost`、XACP | `foundation`、`platform`、`data`、`service`、`scene` |
| 开发（`development`） | 开发态源码/字节码文件轮询热替换辅助 | `foundation`、`data`、`scene`、`integration` |
| 工具链（`toolchain`） | 唯一允许导入 `#script/{compiler,aot}` 的层（`script/profile`）与 6 款 CLI/Studio 工具 | `foundation`、`data` |

## 与 Xu 标准库的边界

GPU 与窗口标准库细则及跨后端样例见 [guides/RENDERING.zh-CN.md](guides/RENDERING.zh-CN.md#gpu-标准库边界) 与 [guides/SCENES_AND_PROJECTS.zh-CN.md](guides/SCENES_AND_PROJECTS.zh-CN.md#核心契约)。

| 能力 | 归属决策 |
| --- | --- |
| 硬件 GPU、窗口事件、通用 UI 与格式对齐 | Xu 标准库 `gpu`、`gpu/layout`、`window`、`window/events`、`app`、`ui/*` |
| 标量数学、二进制、序列化、密码学、PNG/JPEG 编码 | Xu 标准库 `math`、`encoding/*`、`crypto/*`、`image/{png,jpeg}` |
| XuScript 字节码、零分配标量 VM、协程 Fiber 与双轨 AOT | Xu 标准库 `script/{bytecode,vm,compiler,aot}`（通过 `script/profile` 注册 34 项宿主 ABI） |
| 场景树、帧图/PBR/IBL/DDGI 管线、物理/导航/AI/音频/编辑器 | Nexus 游戏引擎负责 |

## CI 与版本发布

- `python3 tools/ci_run.py --modes all`：跨平台 CI 入口，涵盖架构/边界/跨后端着色器与版本身份契约检查（`contracts`）、3 个原生 `.xulib` 桥接构建（`native`：`nexus_steam` / `nexus_console` / `nexus_taptap`）、各后端着色器生成（`shaders`）、核心入口静态检查（`check`）、无窗口/无 GPU 核心回归测试集（`test`）及 7 个发行 CLI/Studio 工具构建（`build-tools`）。
- `python3 tools/check_release_identity.py`（或 `make release-identity-check`）：校验根 `xu.xun`、全仓 50 份 `xu.xun`、`resources/project/mod.xu`、`README.md`、`guides/` 文档及 `RELEASES*.md` 版本一致性。
- `.github/workflows/ci.yml` 在 `macos-arm64`、`macos-x64`、`linux-x64`、`linux-arm64` 与 `windows-x64` 五平台运行架构契约、原生桥接、着色器生成、静态检查、无窗口/无 GPU 核心回归测试与发行工具构建（GPU 像素验证在 `macos-arm64` Metal 环境及 `gpu-metal-smoke` 任务中运行）；`.github/workflows/release.yml` 采用构建与发布隔离架构，在 Tag（`v*`）或手动触发时分平台构建工具与多平台原生 `.xulib` 归档，汇总校验 `SHA256SUMS` 与 `validation.json` 后发布 GitHub Release（发行记录见 [RELEASES.zh-CN.md](RELEASES.zh-CN.md) 与 [RELEASES.md](RELEASES.md)）。

## 参考文献与致谢

Nexus Engine 的渲染、几何、动画、物理、导航、AI 与音频子系统站在计算机图形学、物理仿真、数值计算与数字信号处理领域众多开创性研究之上。谨向以下论文、技术报告与公开文档的作者及学术社区（SIGGRAPH、EGSR、JCGT、HPG、MIG、GDC、W3C 等）致以诚挚感谢；除下文学术文献外，引擎架构与工程实践亦受益于 Godot 的 [Node / SceneTree](https://docs.godotengine.org/en/stable/tutorials/scripting/scene_tree.html) / [Resource](https://docs.godotengine.org/en/stable/tutorials/scripting/resources.html) 设计与 Google Filament 的 [Physically Based Rendering in Filament](https://google.github.io/filament/main/filament.html) 文档。

### 实时渲染、PBR、全局光照与大气散射

- **GGX 微表面 BRDF**：Bruce Walter, Stephen R. Marschner, Hongsong Li, Kenneth E. Torrance (EGSR 2007), [*Microfacet Models for Refraction through Rough Surfaces*](https://doi.org/10.2312/EGWR/EGSR07/195-206) — 对应 `rendering/three_d/shaders/lighting.inc`、`hdr_clustered.frag`、`mesh_clustered.frag` 与 `visbuffer_shade.comp`。
- **高度相关 Smith 遮蔽阴影函数**：Eric Heitz (JCGT 2014), [*Understanding the Masking-Shadowing Function in Microfacet-Based BRDFs*](https://jcgt.org/published/0003/02/03/) — 对应 `rendering/three_d/shaders/lighting.inc` 与 `ibl_brdf_lut.comp`。
- **Schlick 菲涅尔近似**：Christophe Schlick (CGF 1994), [*An Inexpensive BRDF Model for Physically-Based Rendering*](https://doi.org/10.1111/1467-8659.1330233) — 对应 `rendering/three_d/shaders/lighting.inc` 与 `ssr.comp`。
- **Principled PBR 与清漆（Clearcoat）模型**：Brent Burley (SIGGRAPH 2012 Courses), [*Physically-Based Shading at Disney*](https://blog.selfshadow.com/publications/s2012-shading-course/burley/s2012_pbs_disney_brdf_notes_v3.pdf) — 对应 `rendering/three_d/shaders/hdr_clustered.frag`。
- **Split-Sum IBL 与实时 PBR**：Brian Karis (SIGGRAPH 2013 Courses), [*Real Shading in Unreal Engine 4*](https://blog.selfshadow.com/publications/s2013-shading-course/karis/s2013_pbs_epic_notes_v2.pdf) — 对应 `rendering/three_d/ibl3d.xu`、`ibl_brdf_lut.comp` 与 `ibl_prefilter_env.comp`。
- **微表面多散射能量补偿**：Carmelo J. Fdez-Agüera (JCGT 2019), [*A Multiple-Scattering Microfacet Model for Real-Time Image Based Lighting*](https://jcgt.org/published/0008/01/03/)；并参考 Emmanuel Turquin (2019), [*Practical Multiple Scattering Compensation for Microfacet Models*](https://blog.selfshadow.com/publications/turquin/ms_comp_final.pdf) — 对应 `rendering/three_d/shaders/lighting.inc`、`hdr_clustered.frag`、`mesh_clustered.frag` 与 `visbuffer_shade.comp`。
- **Charlie Sheen 织物微表面 BRDF**：Alejandro Conty Estevez & Christopher Kulla (SIGGRAPH 2017 Courses), [*Production Friendly Microfacet Sheen BRDF*](https://blog.selfshadow.com/publications/s2017-shading-course/imageworks/s2017_pbs_imageworks_sheen.pdf)；并参考 David Neubelt & Matt Pettineo (SIGGRAPH 2013 Courses), [*Crafting a Next-Gen Material Pipeline for The Order: 1886*](https://blog.selfshadow.com/publications/s2013-shading-course/rad/s2013_pbs_rad_notes.pdf) — 对应 `rendering/three_d/shaders/hdr_clustered.frag`。
- **分簇前向着色（Clustered Forward Shading）**：Ola Olsson, Markus Billeter, Ulf Assarsson (HPG 2012), [*Clustered Deferred and Forward Shading*](https://doi.org/10.2312/EGGH/HPG12/087-096) — 对应 `rendering/three_d/shaders/cluster_lights.comp`、`hdr_clustered.frag` 与 `mesh_clustered.frag`。
- **Visibility Buffer 解耦着色**：Christopher A. Burns & Warren A. Hunt (JCGT 2013), [*The Visibility Buffer: A Cache-Friendly Approach to Deferred Shading*](https://jcgt.org/published/0002/02/04/) — 对应 `rendering/three_d/meshlet3d.xu`、`visbuffer_geo.*` 与 `visbuffer_shade.comp`。
- **二维齐次裁剪空间重心坐标**：Marc Olano & Trey Greer (HWWS 1997), [*Triangle Scan Conversion using 2D Homogeneous Coordinates*](https://doi.org/10.1145/253284.253303)（[作者 PDF](https://userpages.cs.umbc.edu/~olano/papers/2dh-tri/2dh-tri.pdf)） — 对应 `rendering/three_d/shaders/visbuffer_shade.comp`。
- **动态漫反射全局光照（DDGI）**：Zander Majercik, Jean-Philippe Guertin, Derek Nowrouzezahrai, Morgan McGuire (JCGT 2019), [*Dynamic Diffuse Global Illumination with Ray-Traced Irradiance Fields*](https://jcgt.org/published/0008/02/01/) — 对应 `rendering/three_d/ddgi3d.xu`、`ddgi_trace.comp`、`ddgi_update.comp` 与 `ddgi_apply.frag`。
- **八面体单位向量编码（Octahedral Encoding）**：Zina H. Cigolle, Sam Donow, Daniel Evangelakos, Michael Mara, Morgan McGuire, Quirin Meyer (JCGT 2014), [*A Survey of Efficient Representations for Independent Unit Vectors*](https://jcgt.org/published/0003/02/01/) — 对应 `rendering/three_d/ddgi3d.xu`、`ddgi_update.comp` 与 `ddgi_apply.frag`。
- **球谐辐照度环境贴图（Spherical Harmonics Irradiance）**：Ravi Ramamoorthi & Pat Hanrahan (SIGGRAPH 2001), [*An Efficient Representation for Irradiance Environment Maps*](https://doi.org/10.1145/383259.383317) — 对应 `rendering/three_d/irradiance3d.xu`。
- **视锥体素体积雾（Volumetric Froxel Fog）**：Bart Wronski (SIGGRAPH 2014 Advances in Real-Time Rendering), [*Volumetric Fog: Unified Compute Shader-Based Solution to Atmospheric Scattering*](https://bartwronski.com/wp-content/uploads/2014/08/bwronski_volumetric_fog_siggraph2014.pdf) — 对应 `rendering/three_d/atmosphere3d.xu`、`froxel_scatter.comp` 与 `froxel_accum.comp`。
- **大气散射天空与相函数**：Tomoyuki Nishita, Takao Sirai, Katsumi Tadamura, Eihachiro Nakamae (SIGGRAPH 1993), [*Display of the Earth Taking into Account Atmospheric Scattering*](https://doi.org/10.1145/166117.166140)；Sébastien Hillaire (EGSR / CGF 2020), [*A Scalable and Production Ready Sky and Atmosphere Rendering Technique*](https://doi.org/10.1111/cgf.14050)；Louis G. Henyey & Jesse L. Greenstein (ApJ 1941), [*Diffuse radiation in the Galaxy*](https://doi.org/10.1086/144246)；William M. Cornette & Joseph G. Shanks (Applied Optics 1992), [*Physically reasonable analytic expression for the single-scattering phase function*](https://doi.org/10.1364/AO.31.003152) — 对应 `rendering/three_d/atmosphere3d.xu`、`atmosphere_apply.frag` 与 `froxel_scatter.comp`。

### 阴影与后处理管线

- **平行分割 / 级联阴影贴图（PSSM / CSM）**：Fan Zhang, Hanqiu Sun, Leilei Xu, Lee Kit Lun (VRCIA 2006), [*Parallel-Split Shadow Maps for Large-Scale Virtual Environments*](https://doi.org/10.1145/1128923.1128975) — 对应 `resources/shadow/cascades.xu` 与 `rendering/three_d/shaders/shadow.inc`。
- **百分比更近接触硬化软阴影（PCSS）**：Randima Fernando (SIGGRAPH 2005 Sketches), [*Percentage-Closer Soft Shadows*](https://doi.org/10.1145/1187112.1187153) — 对应 `rendering/three_d/shaders/shadow.inc`。
- **GTAO 环境光遮蔽与多反弹彩色 AO**：Jorge Jimenez, Xian-Chun Wu, Angelo Pesce, Adrián Jarabo (SIGGRAPH 2016 Courses), [*Practical Real-Time Strategies for Accurate Indirect Occlusion*](https://www.activision.com/cdn/research/Practical_Real_Time_Strategies_for_Accurate_Indirect_Occlusion_NEW%20VERSION_COLOR.pdf) — 对应 `rendering/three_d/shaders/gtao.comp`、`gtao_blur.comp` 与 `post_composite.frag`。
- **13-Tap Bloom 下采样与交错梯度噪声（IGN）**：Jorge Jimenez (SIGGRAPH 2014 Advances in Real-Time Rendering), [*Next Generation Post Processing in Call of Duty: Advanced Warfare*](https://www.iryoku.com/next-generation-post-processing-in-call-of-duty-advanced-warfare/) — 对应 `rendering/three_d/shaders/bloom_down.comp`、`bloom_up.comp`、`gtao.comp`、`ssr.comp` 与 `taa_resolve.comp`。
- **高质量时域抗锯齿（TAA）**：Brian Karis (SIGGRAPH 2014 Advances in Real-Time Rendering), [*High-Quality Temporal Supersampling*](https://de45xmedrsdbp.cloudfront.net/Resources/files/TemporalAA_small-59732822.pdf)（[课程页](https://advances.realtimerendering.com/s2014/)）；Marco Salvi (GDC 2016), [*An Excursion in Temporal Supersampling*](https://developer.download.nvidia.com/gameworks/events/GDC2016/msalvi_temporal_supersampling.pdf) — 对应 `rendering/three_d/shaders/taa_resolve.comp`。
- **Hi-Z 屏幕空间反射（SSR）**：Yasin Uludag (GPU Pro 5, CRC Press, 2014), [*Hi-Z Screen-Space Cone-Traced Reflections*](https://doi.org/10.1201/b16668) — 对应 `rendering/three_d/shaders/ssr.comp` 与 `hiz_*.comp`。
- **色调映射（Reinhard & ACES Filmic）**：Erik Reinhard, Michael Stark, Peter Shirley, James Ferwerda (SIGGRAPH 2002), [*Photographic Tone Reproduction for Digital Images*](https://doi.org/10.1145/566570.566575)；Krzysztof Narkowicz (2016), [*ACES Filmic Tone Mapping Curve*](https://knarkowicz.wordpress.com/2016/01/06/aces-filmic-tone-mapping-curve/) — 对应 `rendering/three_d/shaders/post_composite.frag` 与 `rendering/two_d/shaders/lighting_2d.frag`。

### 几何、网格处理、数学与骨骼动画

- **MikkTSpace 切线空间生成**：Morten S. Mikkelsen (Master's Thesis, University of Copenhagen / DIKU, 2008), *Simulation of Wrinkled Surfaces Revisited*（[官方参考实现 MikkTSpace](https://github.com/mmikk/MikkTSpace)） — 对应 `resources/mesh/mikktspace.xu`。
- **基于二次误差度量的网格简化（QEM）**：Michael Garland & Paul S. Heckbert (SIGGRAPH 1997), [*Surface Simplification Using Quadric Error Metrics*](https://doi.org/10.1145/258734.258849) — 对应 `resources/mesh/qem.xu`。
- **BSP 树多面体布尔运算（CSG）**：Bruce Naylor, John Amanatides, William Thibault (SIGGRAPH 1990), [*Merging BSP Trees Yields Polyhedral Set Operations*](https://doi.org/10.1145/97880.97892) — 对应 `modeling/csg_eval.xu`。
- **水密射线-三角形相交**：Sven Woop, Carsten Benthin, Ingo Wald (JCGT 2013), [*Watertight Ray/Triangle Intersection*](https://jcgt.org/published/0002/01/05/) — 对应 `foundation/math/geometry.xu`。
- **向心 Catmull-Rom 样条参数化**：Cem Yuksel, Scott Schaefer, John Keyser (Computer-Aided Design, 2011), [*Parameterization and Applications of Catmull-Rom Curves*](https://doi.org/10.1016/j.cad.2010.08.008) — 对应 `foundation/math/scalar_curves.xu`。
- **四元数插值、均匀随机旋转与稳健角度计算**：Ken Shoemake (SIGGRAPH 1985), [*Animating Rotation with Quaternion Curves*](https://doi.org/10.1145/325165.325242)；Ken Shoemake (Graphics Gems III, 1992), [*Uniform Random Rotations*](https://doi.org/10.1016/B978-0-08-050755-2.50036-1)；Du Q. Huynh (JMIV 2009), [*Metrics for 3D Rotations: Comparison and Analysis*](https://doi.org/10.1007/s10851-009-0161-2)；William Kahan (UC Berkeley Technical Notes), [*Miscalculating Area and Angles of a Needle-like Triangle*](https://people.eecs.berkeley.edu/~wkahan/Triangle.pdf) — 对应 `foundation/math/quaternion.xu`、`foundation/math/math3d.xu` 与 `rendering/three_d/ddgi3d.xu`。
- **曲线平行输运标架（Parallel Transport Frames）**：Richard L. Bishop (American Mathematical Monthly, 1975), [*There Is More Than One Way to Frame a Curve*](https://doi.org/10.1080/00029890.1975.11993807) — 对应 `vfx/ribbon.xu`。
- **FABRIK 反向运动学**：Andreas Aristidou & Joan Lasenby (Graphical Models, 2011), [*FABRIK: A Fast, Iterative Solver for the Inverse Kinematics Problem*](https://doi.org/10.1016/j.gmod.2011.05.003) — 对应 `animation/skeletal/ik.xu`。
- **双四元数蒙皮（DQS）与惯性动画过渡（Inertialization）**：Ladislav Kavan, Steven Collins, Jiří Žára, Carol O'Sullivan (ACM TOG, 2008), [*Geometric Skinning with Approximate Dual Quaternion Blending*](https://doi.org/10.1145/1409625.1409627)；David Bollo (GDC 2018), [*Inertialization: High-Performance Animation Transitions in 'Gears of War'*](https://www.gdcvault.com/play/1025331/Inertialization-High-Performance-) — 对应 `formats/gltf/skin_pose.xu` 与 `animation/skeletal/state_machine.xu`。

### 物理仿真、载具动力学与空间加速结构

- **扩展位置动力学（XPBD）与刚体/软体仿真**：Miles Macklin, Matthias Müller, Nuttapong Chentanez (MIG 2016), [*XPBD: Position-Based Simulation of Compliant Constrained Dynamics*](https://doi.org/10.1145/2994258.2994272)；Matthias Müller, Miles Macklin, Nuttapong Chentanez, Stefan Jeschke, Tae-Yong Kim (CGF / MIG 2020), [*Detailed Rigid Body Simulation with Extended Position Based Dynamics*](https://doi.org/10.1111/cgf.14105)；Miles Macklin & Matthias Müller (MIG 2021), [*A Constraint-based Formulation of Stable Neo-Hookean Materials*](https://matthias-research.github.io/pages/publications/neohookean.pdf) — 对应 `physics3d/xpbd.xu`、`physics3d/joints.xu` 与 `physics3d/softbody.xu`。
- **SAH 静态 BVH 与动态 AABB 树**：Ingo Wald (IEEE/EG RT 2007), [*On fast Construction of SAH-based Bounding Volume Hierarchies*](https://doi.org/10.1109/RT.2007.4342588)；Erin Catto (GDC 2019), [*Dynamic Bounding Volume Hierarchies*](https://box2d.org/files/ErinCatto_DynamicBVH_Full.pdf) — 对应 `physics3d/bvh.xu` 与 `physics3d/dynamic_bvh.xu`。
- **Pacejka 魔术公式轮胎动力学**：Hans B. Pacejka (Butterworth-Heinemann, 3rd ed., 2012), [*Tire and Vehicle Dynamics*](https://doi.org/10.1016/B978-0-08-097016-5.00001-2) — 对应 `physics3d/vehicle.xu`。

### 导航、AI、噪声与程序化采样

- **互惠速度障碍人群避障（RVO）**：Jur van den Berg, Ming Lin, Dinesh Manocha (ICRA 2008), [*Reciprocal Velocity Obstacles for Real-Time Multi-Agent Navigation*](https://doi.org/10.1109/ROBOT.2008.4543489) — 对应 `navigation/crowd.xu`。
- **漏斗路径拉直算法（Funnel / String-Pulling）**：Der-Tsai Lee & Franco P. Preparata (Networks, 1984), [*Euclidean Shortest Paths in the Presence of Rectilinear Barriers*](https://doi.org/10.1002/net.3230140304)；Mikko Mononen (2010), [*Simple Stupid Funnel Algorithm*](https://digestingduck.blogspot.com/2010/03/simple-stupid-funnel-algorithm.html) — 对应 `navigation/mod.xu` 与 `navigation/tiles.xu`。
- **响应式行为树（Reactive Behavior Trees）**：Michele Colledanchise & Petter Ögren (CRC Press, 2018), [*Behavior Trees in Robotics and AI: An Introduction*](https://doi.org/10.1201/9780429489105)（[arXiv 预印本](https://arxiv.org/abs/1709.00084)） — 对应 `ai/bt/mod.xu`。
- **Perlin 梯度噪声**：Ken Perlin (SIGGRAPH 1985), [*An Image Synthesizer*](https://doi.org/10.1145/325334.325247)；Ken Perlin (SIGGRAPH 2002), [*Improving Noise*](https://doi.org/10.1145/566570.566636) — 对应 `foundation/math/noise.xu`。
- **快速泊松盘采样**：Robert Bridson (SIGGRAPH 2007 Sketches), [*Fast Poisson Disk Sampling in Arbitrary Dimensions*](https://doi.org/10.1145/1278780.1278807) — 对应 `foundation/math/random.xu`。
- **Xoshiro128++ 伪随机数生成器**：David Blackman & Sebastiano Vigna (ACM TOMS, 2021), [*Scrambled Linear Pseudorandom Number Generators*](https://doi.org/10.1145/3460772) — 对应 `foundation/math/random.xu`。

### 音频 DSP 与 3D 空间音频

- **人工混响（Schroeder & Moorer Reverberation）**：Manfred R. Schroeder (JAES 1962, 10(3): 219–223), [*Natural Sounding Artificial Reverberation*](https://www.aes.org/e-lib/browse.cfm?elib=659)；James A. Moorer (Computer Music Journal, 1979), [*About This Reverberation Business*](https://doi.org/10.2307/3680280) — 对应 `audio/mixer/dsp.xu`。
- **双二阶音频均衡滤波器（Audio EQ Biquad Cookbook）**：Robert Bristow-Johnson (W3C Audio Working Group Note), [*Cookbook Formulae for Audio EQ Biquad Filter Coefficients*](https://www.w3.org/TR/audio-eq-cookbook/) — 对应 `audio/mixer/dsp.xu`。
- **球面头模双耳时间差模型（Woodworth ITD）**：Robert S. Woodworth (1938), *Experimental Psychology*（Henry Holt & Co.）；以及球面头模方位角 ITD 理论分析 George F. Kuhn (JASA 1977), [*Model for the interaural time differences in the azimuthal plane*](https://doi.org/10.1121/1.381498) — 对应 `audio/mixer/spatial.xu`。

## 许可证

本项目采用 [Xu Commercial License 1.0](LICENSE) 商业授权协议（个人学习、非商业与评估用途免费；任何商业、企业、生产环境使用及 AI/ML 训练与数据挖掘均需获取书面商业授权，详见 [xulang.org](https://xulang.org)）。
