<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/nexus_lockup_horizontal_dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="brand/nexus_lockup_horizontal_light.svg">
    <img alt="Nexus Engine" src="brand/nexus_lockup_horizontal_light.svg" width="420">
  </picture>
</p>

# Nexus Engine

[English](README.en.md) · [简体中文](README.md)

Nexus Engine 是独立的 Xu 游戏引擎库，模块为 `github.com/xulang-org/nexus`，当前版本 `0.1.10`（对齐 **Xu SDK v0.20.27**）。

引擎以组合与显式生命周期为核心架构：2D/3D 渲染与窗口全面建立在 Xu 标准库 `gpu` / `window` 之上；场景树（`SceneTree` + `RuntimeWorld`）、显式帧图（`FrameGraph3D` + `TransientTexturePool3D` + `ModernPipeline3D`）、Meshlet + Reverse-Z Hi-Z + `R32_UINT` Visibility Buffer、Clustered Forward（`16×16×24`，最高 1024 光源）、Split-Sum GGX IBL、L1 SH + DDGI、GTAO / SSR / Karis Bloom / ACES / TAA、模块化软件 HDR/光栅渲染（`soft_hdr_*3d` / `software_*3d`）、GPU Compute 3×4 线性蒙皮与动画状态机、6-DOF 刚体（`MAX_RIGID_BODIES = 1024`）/ XPBD / 关节布娃娃 / 载具物理、分块 NavMesh + RVO 避障、零分配 XuScript VM 与双轨 C99/Xu AOT、`AssetVfs` / `AssetServer` 签名资源包管线、Audio DSP 与 Spatial 2.0、XACP 自动化控制、XUUI 编辑器（`cmd/project_editor`）与多平台导出均由 Nexus 独立提供；全部 56 套 3D 着色器已提供 MSL / GLSL 450 / HLSL SM 6.0 三后端源码与一致性校验（实机 GPU 像素验证当前覆盖 macOS arm64 / Metal，并包含 iOS / Android / 微信小游戏 / 抖音小游戏工程导出）。

当前使用 Xu **0.20.27**（编译器、标准库与原生桥接工具必须来自同一 SDK）。关于手机实机历史基线（Android Sony XQ-BE72 / iOS iPhone 8）与小程序/小游戏详情，请查阅 [多平台构建与商店发行指南](guides/PLATFORMS.zh-CN.md)。

## 构建所需的 Xu SDK

使用 Xu **0.20.27** 工具链（可直接复用本地已安装或自举构建的 SDK）：

```sh
# 1. 若已将同一版本 SDK 安装到 ~/.xu 或设置 env，先激活环境：
source ~/.xu/env.sh
make sdk

# 2. 或直接使用工作区内/旁侧的 Xu 0.20.27 SDK：
NEXUS_XU_SDK="$(pwd)/build/xu-sdk-0.19.0"
export NEXUS_XU_SDK
export XU_ROOT="$NEXUS_XU_SDK" XU_STDLIB_ROOT="$NEXUS_XU_SDK/src" XUPATH="$NEXUS_XU_SDK/src:$NEXUS_XU_SDK/packages" XU="$NEXUS_XU_SDK/bin/xu"
export PATH="$NEXUS_XU_SDK/bin:$PATH"
make sdk
```

`make sdk` 应输出 `PASS: Xu SDK 0.20.27`。最小消费项目清单 `xu.xun` 示例：

```yaml
module: example/my_game
version: !ver 0.1.0
xu: !ver 0.20.27
deps:
  nexus: github.com/xulang-org/nexus@^0.1.10
```

常用专项与回归验证目标（更多测试清单见 [节点场景与验证契约指南](guides/SCENES_AND_PROJECTS.zh-CN.md#核心契约)）：

- `make nexus-v016-upgrades-test`：运行 `tests/nexus_v016_upgrades_checks.xu`（Phases 1–12：多散射 PBR、PCSS、DDGI、FrameGraph3D 瞬态池、WorldPartition、Netcode、Spatial2.0 等全链路验证；设置 `NEXUS_V016_CPU_ONLY=1` 仅运行纯 CPU 门禁）。
- `make tetris-3d-test` / `make face-sculpt-3d-test`：运行 3D 俄罗斯方块与 3D 面部雕刻工作室 GPU/软件/签名 `.app` 回归。
- `make shader-cross-backend-test`：校验全部 56 套 3D 着色器的 MSL / GLSL 450 / HLSL SM 6.0 源码奇偶性、入口点与绑定槽位约定。
- `make render-parity-test`：运行四管线材质与光照一致性门禁（CPU 软 HDR、SAH-BVH 路径追踪、WebGL `NX3D` v1、可选硬件 GPU PBR）；纯 Xu KTX2/DDS（BCn/ETC2/ASTC）流式纹理、XuScript 调试器与 22 项 MCP 工具详见 `guides/AI_AGENT_WORKFLOW.zh-CN.md`。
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

构建与运行需要 **Xu 0.20.27**、Clang、Python 3，以及 SDL 3.4+ 开发头文件和运行库（macOS 可通过 `brew install sdl3 pkg-config` 安装；详细环境与着色器准备见 [渲染指南](guides/RENDERING.zh-CN.md#gpu-后端)）。

```sh
# 1. 验证工具链（默认使用 PATH 中的 xu，也可用 XU 选择 Xu 0.20.27 SDK）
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

> **纯 Xu GPU 与着色器栈说明**：Nexus Engine 的 GPU 渲染与 56 套 3D 着色器管线完全基于纯 Xu 与标准库 `gpu` / `window` 构建，直接面向原生后端着色器语言（MSL / GLSL 450 / HLSL SM 6.0 / WebGL 2.0），**不依赖 Rust `wgpu` 或 `naga`**。桌面交互窗口可选动态链接系统 SDL 3.4+ 仅用于操作系统表面与输入呈现；无头核心检查与软件渲染路径（`make check-core test-core`）零 SDL、零 GPU 运行时依赖。

## CI 与版本发布

- `python3 tools/ci_run.py --modes all`：跨平台 CI 入口，涵盖架构/边界/跨后端着色器与版本身份契约检查（`contracts`）、3 个原生 `.xulib` 桥接构建（`native`：`nexus_steam` / `nexus_console` / `nexus_taptap`）、各后端着色器生成（`shaders`）、核心入口静态检查（`check`）、无窗口/无 GPU 核心回归测试集（`test`）及 7 个发行 CLI/Studio 工具构建（`build-tools`）。
- `python3 tools/check_release_identity.py`（或 `make release-identity-check`）：校验根 `xu.xun`、全仓 50 份 `xu.xun`、`resources/project/mod.xu`、`README.md`、`guides/` 文档及 `RELEASES*.md` 版本一致性。
- `.github/workflows/ci.yml` 在 `macos-arm64`、`macos-x64`、`linux-x64`、`linux-arm64` 与 `windows-x64` 五平台运行架构契约、原生桥接、着色器生成、静态检查、无窗口/无 GPU 核心回归测试与发行工具构建（GPU 像素验证在 `macos-arm64` Metal 环境及 `gpu-metal-smoke` 任务中运行）；`.github/workflows/release.yml` 采用构建与发布隔离架构，在 Tag（`v*`）或手动触发时分平台构建工具与多平台原生 `.xulib` 归档，汇总校验 `SHA256SUMS` 与 `validation.json` 后发布 GitHub Release（发行记录见 [RELEASES.zh-CN.md](RELEASES.zh-CN.md) 与 [RELEASES.md](RELEASES.md)）。

## 参考文献与致谢

Nexus Engine 的渲染、几何、动画、物理、导航、AI 与音频子系统站在计算机图形学、物理仿真、数值计算与数字信号处理领域众多开创性研究之上。完整论文、技术报告与开放规范致谢清单见 [REFERENCES.md](REFERENCES.md)（每次正式发布前强制核对并更新）。

## 许可证

本项目采用 [Xu Commercial License 1.0](LICENSE) 商业授权协议（个人学习、非商业与评估用途免费；任何商业、企业、生产环境使用及 AI/ML 训练与数据挖掘均需获取书面商业授权，详见 [xulang.org](https://xulang.org)）。
