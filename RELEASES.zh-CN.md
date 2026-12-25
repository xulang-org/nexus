# Nexus Engine 发布说明

## v0.1.10

将全仓 53 份清单与发布门禁统一对齐 **Xu SDK v0.20.27**，新增统一 WebGL `NX3D` v1 管线与双格式 SDK、四管线材质与光照一致性门禁、纯 Xu KTX2/DDS 压缩纹理编解码与 VFS 异步流式加载、编辑器 `PrefabInstance` 多覆写可视差异/还原与 ASM/时间轴曲线画布，以及 XuScript 调试器与 Argus XACP/MCP 自省。

### 核心亮点

- **Xu SDK v0.20.27 对齐**：同步更新全仓 53 份 `xu.xun` 清单、`resources/project/mod.xu`、`tests/phone_isometric_checks.py` 与发布文档至 **Xu `0.20.27`**。
- **统一 WebGL `NX3D` v1 管线、双格式 SDK 与小站运行时**：新增统一 `NX3D` v1 3D WebGL 管线、IIFE + ESM 双格式 WebGL SDK、抖音小站运行时、`.xuhead` 参数化头模工作室（`xuhead.studio`）与通用 `NX2D` 启动画面。
- **插件发现、Horizon WebView 宿主与功耗遥测**：新增项目插件自动发现（`nexus-project addons`）、Horizon WebView 表面宿主与功耗遥测能力。
- **四管线材质与光照一致性门禁**：新增 `integration/agent/render_parity.xu`、`tests/render_parity_checks.xu`、`make render-parity-test`、CLI `nexus-project render-parity` 与 MCP `material.parity`，跨 CPU 软 HDR、CPU SAH-BVH 路径追踪、WebGL `NX3D` v1 与可选硬件 GPU PBR 验证一致性。
- **纯 Xu KTX2/DDS 压缩纹理与 VFS 异步流式加载**：新增 `resources/image/compressed.xu`、`formats/ktx2/{mod,dds}.xu` 与 `rendering/three_d/texture_compressed3d.xu`，支持 BC1/BC3/BC5/BC7、ETC2 RGB8/EAC RGBA8 与 ASTC 4×4 LDR 编解码、硬件 BCn 零转码直传、透明 RGBA8 解码回退及 `AssetVfs` / `StreamingManager3D` 异步流式上传。
- **编辑器生产力增强（`cmd/project_editor`）**：新增 `PrefabInstance` 多覆写 upsert/还原与可视 Diff 面板（`[Δ]` 差异与 `[!]` 缺失目标告警），新增 `animation/timeline/serialize.xu`（`nexus.timeline` JSON）与 `STAGE_MODE_ANIM` 骨骼状态机 / 时间轴曲线与事件拖拽画布。
- **XuScript 调试器与 Argus XACP/MCP 自省**：新增 `script/host/debug.xu`（37 条操作码反汇编、行/函数/宿主调用断点、字段观察点、陷阱 `line:col` 与周边反汇编捕获及协程/槽位检查）、XACP 操作 `nexus.script.inspect` / `nexus.script.breakpoint`、`integration/inspect` 采集器与命令执行器、CLI `nexus-project script-inspect` 与 MCP `script.inspect`（共 22 项 MCP 工具）。

## v0.1.9

新增受 Talos Engine 启发的 AI-Native 开发闭环（覆盖 `input`、`integration/world`、`xacp`、`integration/inspect`、`integration/agent`、`cmd/nexus_mcp`、`cmd/project` 与 `cmd/project_editor`），新增确定性 CPU SAH-BVH 路径追踪器及程序化 CAD/CSG/角色/服装/毛发工作室与 glTF 导出，加固 WebAssembly 宿主-客户边界，并对齐 **Xu SDK v0.20.5**。

### 核心亮点

- **确定性仿真、状态指纹与 `InputTape` v2**：`input/replay.xu` 新增 `TAPE_VERSION_V2` 元数据与检查点（兼容 v1）；`integration/world` 新增确定性 PRNG、`step_fixed()`、规范 SHA-256 `state_fingerprint()` 与 `DeterministicReplaySession` 逐步校验回放。
- **Argus 深度子系统自省与无头并行 XACP**：新增 `integration/inspect` 解耦采集器、7 个新 XACP 操作（物理/动画/ECS/帧 Profile/确定性状态查询及回放加载与步进），以及支持 `--xacp-port 0` 动态端口的 `xacp.parse_headless_cli()`。
- **AI Agent 核心库（`integration/agent`）**：新增语义级 `scene.patch`（支持 `dry_run` 差异预览与附件索引重映射）、统一 `critic.check`（Doctor + 退化变换 + PBR 能量守恒 + 物理掩码 + 预算检查）、基于 `NavMesh3D` 的确定性无头 `critic.play`（目标不可达/软锁/越界/静音/非确定性检测）与纯 CPU 三光照 HDR `material.compare`。
- **原生 MCP 服务（`cmd/nexus_mcp`）与 CLI 子命令**：新增零外部依赖 stdio JSON-RPC 2.0 `nexus-mcp`（8 项工具 + 4 份 Recipe 资源），并在 `nexus-project` 新增 `critic`、`scene-patch`、`material-compare`。
- **编辑器 Activity Feed 与一键回滚（`cmd/project_editor`）**：新增上限 64 条的 `ActivityFeed` 变更审计流与语义级 `.xuscene` Diff，并通过 XACP 节点 `900025`（`activity:revert_last`）支持幂等一键回滚。
- **CPU SAH-BVH 路径追踪器、À-Trous 降噪与 AgX 色调映射**：新增 `rendering/three_d/soft_pathtrace3d.xu`、`soft_pathtrace_bvh3d.xu`、`soft_pathtrace_denoise3d.xu` 与 `soft_hdr_stylized3d.xu`，支持 G-buffer 边缘感知 À-Trous 小波降噪与 Troy Sobotka / Blender 4.0 AgX 显示变换。
- **程序化 CAD/CSG、角色/服装/毛发工作室与 glTF 导出**：新增 `modeling/cad_ops.xu`、`cad_modifiers.xu`、`csg_fast.xu`、`character_anatomy.xu`、`character_skeleton.xu`、`garment_drape.xu`、`hair_groom.xu`、`topology_audit.xu`、`physics3d/softbody_tissue.xu` 与 `formats/gltf/encode_scene_glb.xu` / `encode_skinned_glb.xu`。
- **WebAssembly 宿主-客户边界加固（`platform/webgl/wasm.js`）**：强制 4 字节 WASI 指针校验、`0xffffffff` 越界与 `written` 溢出保护、严格 RFC 3629 UTF-8 解码、迭代式宿主 JSON 深度/节点/禁用键校验，以及大输出后的 `auxPacket` 缩容，并补充 `tests/wasm_boundary_checks.cjs` 测试。

## v0.1.8

对齐 **Xu SDK v0.19.0**，完成不依赖 SDL3 原生绑定的纯 Xu 平台/音频/GPU 迁移，新增 `XUPERCP1` 多模态感知桥接与 `nx2d` 矢量/音频/合规 UI 管线，加固小游戏抗反编译保护与鸿蒙宿主支持，并完成全仓 62 项静态检查目标与 69 套无头回归测试的 NLL 借用检查对齐。

### 核心亮点

- **Xu SDK v0.19.0 对齐与 NLL 借用加固**：全仓 49 份 `xu.xun` 清单与构建发布工具链升级至 **Xu SDK v0.19.0**；修复 3D 渲染、GLB 网格、ECS、地形 LOD、网络传输、Gameplay、Steam、Console 与平台服务集成中的借用别名问题，通过全部 62 项检查目标与 69 套无头测试。
- **纯 Xu 原生平台、音频与 GPU 后端迁移**：彻底移除 SDL3 原生绑定依赖，全面迁入 Xu 标准库纯 Xu `window` / `audio` / `gpu` 后端并保持严格无头隔离边界。
- **`ai` 多模态感知与 `nx2d` 2D 管线**：新增 `ai` 服务层（面向 Nexus 场景与世界模型的零拷贝 `XUPERCP1` 感知桥接）与 `integration/rendering/nx2d`（纯 Xu `NX2D` 矢量流、`NXA1` 音轨、启动页与适龄提示 UI）。
- **小游戏、微信鸿蒙化与 `minigame_fortify` 加固**：支持微信 3.7.0+ HarmonyOS（`ohos`/`ohos_pc`）与纯 Xu Wasm 流式桥接，补充分享/启动参数/侧边栏复访接口，落地纯 Promise 链 `loadGame`/`loadSession` 转译适配及 `harness.wasi` 保护校验。

## v0.1.7

对齐 **Xu SDK v0.18.4** 并完成 XuScript 标准库收敛、显式 `FrameGraph3D` 瞬态池接入 `ModernPipeline3D`、软件 HDR/光栅管线模块化与多核性能波次（P115–P247）、3D 刚体容量扩容（1024）以及全仓 CI 与文档工程化升级。

### 核心亮点

- **Xu SDK v0.18.4 对齐与 XuScript 标准库收敛**：全仓 49 份 `xu.xun` 清单与工具链升级至 **Xu SDK v0.18.4**；将领域无关的 XuScript 字节码、标量 VM、协程 Fiber、双轨 AOT 与编译器收敛至 Xu 标准库 `#script/{bytecode,vm,compiler,aot}`，引擎侧保留 `script/{abi,host,development,profile}` 严格隔离。
- **显式帧图编译与瞬态池集成（`ModernPipeline3D`）**：将 `FrameGraphBuilder3D` 帧图编译与 `TransientTexturePool3D` 物理瞬态纹理池正式接入 `ModernPipeline3D` 与 `ModernFrameSession3D`。
- **软件 HDR/光栅模块化与多核性能波次（P115–P247）**：落地 8 核分块软 HDR 光栅、双边 SSSS/ACES 后处理与 `face_sculpt_3d` 性能优化波次，将单体 `soft_hdr3d.xu` / `software3d.xu` 拆分为 11 个同包职责模块（`soft_hdr_*3d.xu` 8 模块 + `software_*3d.xu` 3 模块），配套边界安全测试与 GPU 帧稳定性像素校验。
- **3D 物理扩容、全子系统性能优化与 CI/文档工程化**：将 `MAX_RIGID_BODIES` 由 `256` 提升至 `1024`（新增 300 刚体步进回归）；优化数学、网格/GLB/OBJ/STL 编解码、物理、建模、场景与编辑器热路径；全量 62 静态检查目标、69 无头回归测试及 `nexus_v016_upgrades_checks` 接入 CI；将 `README.md` 拆分为 `guides/*.zh-CN.md` 并纳入发布身份门禁，同步上线并更新 `nexus.xulang.org` 主页。

## v0.1.6

GPU 驱动 VisBuffer 与水密连续 LOD 层次结构、降噪级联阴影与硬件深度阴影、Bent-Normal GI/AO、开放世界管线升级、SSSS 软 HDR 角色着色与 `face_sculpt_3d` 写实解剖/微毛孔升级，并对齐 **Xu SDK v0.18.2**。

### 核心亮点

- **GPU 驱动 VisBuffer 与水密连续 LOD（`MeshletVisRenderer3D`）**：新增连续 LOD 层次水密 GPU DAG 裁剪、单编码器两阶段 Hi-Z + 间接遮挡剔除压紧（disocclusion compaction），以及 8×8 Tile 分类间接 VisBuffer 着色。
- **降噪级联阴影、硬件深度阴影与 Bent-Normal GI/AO**：新增 4 级联 `Texture2DArray` `LayeredCsm3D` 与零颜色附件 `HardwareDepthShadow3D`（16 抽样 Vogel PCSS、屏幕空间光线步进接触阴影与 SVGF 时空方差引导降噪），以及基于仅深度轮廓安全的 RGBA16F GTAO 世界空间 Bent Normals（L1 球谐/DDGI 引导、多反弹漫反射 AO 与球冠镜面锥遮蔽）。
- **开放世界管线与核心子系统升级**：新增声明式 `FrameGraphBuilder3D` 显存别名复用、纯 Xu BC1/BC5 Mip 编码、`Texture2DArray`、16× 各向异性与硬件比较采样、mmap PNG、`simd_f32` SoA 数学、ECS/SceneTree/音频标准库升级、地形 Z+Normal 预通道与多生物群系数组地形、单次绘制实例化贴花、纯 GPU 重置 + 8 级 Hi-Z 植被剔除、4 级联 CSM + 3D 时域 Froxel 体积丁达尔光束，以及全量 56/56 跨后端 3D 着色器（MSL / GLSL 450 / HLSL SM 6.0）。
- **SSSS 皮肤次表面散射与 `face_sculpt_3d` 全面升级**：新增屏幕空间次表面散射（`ssss_blur.comp`）、软 HDR 皮肤/眼睛/毛发着色、掠射角细节滤波，以及 MIT ICT-FaceKit 解剖基础、真实扫描毛孔/反照率迁移、发际线碎发、眼部微结构与汉服织锦细节。
- **Xu SDK v0.18.2 对齐**：同步对齐全部 49 个 `xu.xun` 清单、工程模板（`resources/project/mod.xu`）、脚本/编译器词法迁移及 SDK 检查门禁至 **Xu SDK v0.18.2**。

## v0.1.5

只读类型化 `const` 查找表优化、新增 `tetris_3d` 与 `face_sculpt_3d` 3D 示例及 2D/3D 渲染更新，并对齐 **Xu SDK v0.16.7**。

### 核心亮点

- **类型化只读 `const` 查找表优化**：将 ADPCM、诊断日志、软件 Bloom、3D 贴花几何、2D 阴影与项目编辑器查找表提升为文件顶部类型化 `const` 数组（`formats/wav/adpcm.xu`、`foundation/diagnostics/log.xu`、`rendering/`、`resources/lighting2d/`、`cmd/project_editor/`）。
- **新增 3D 示例与渲染完善**：新增 `examples/tetris_3d` 与 `examples/face_sculpt_3d` 示例及测试套件（`tests/tetris_3d_checks.xu`、`tests/face_sculpt_3d_checks.xu`），同步升级 `overlay.xu`、`present.xu` 渲染路径及 `tools/check_sdk.py` SDK 版本兼容检查（对齐 **Xu SDK v0.16.7**）。

## v0.1.4

架构模块化阶段 2–10、物理/渲染/运行时/音频/编辑器性能优化波次 P11–P12，以及 XACP v0.2.0-dev 协议与线编码对齐版本，对齐 **Xu SDK v0.14.4**。

### 核心亮点

- **架构模块化拆分（`Phases 2–10`）**：统一世界主循环、脚本运行时与资产/VFS 管线；完成 `project_editor`、`project_viewport`、`project_doctor`、`physics3d` 窄相与接触求解、`rendering/three_d` DDGI/BVH/Meshlet/后处理管线、音频混音器、骨骼混合空间及 `steam`/`console` 服务拆分。
- **物理、导航与运行时零分配优化（`Waves P11–P12`）**：引入刚体求解器临时缓冲池、扁平热启动缓存、`DynamicBvh3D` 查询、空间网格宽相与印记哈希接触，以及同步 VM 纤程池化、子树 `flush_free`、32 槽 LRU 导航缓存与 ECS 纪元裁剪。
- **3D 帧图、2D 画布与混音器热路径优化（`Waves P11–P12`）**：新增单次提交帧图光源分桶、上传去重、分片 Meshlet 背面剔除、姿态/粒子/间接绘制通道、脏区间同步、拆分 Meshlet 着色，以及 `canvas2d` 与混音器零分配暂存链。
- **编辑器增量草稿与 XACP v0.2.0-dev 对齐**：实现编辑器增量草稿与冗余场景解码消除、父节点选择器缓存、原地管线尺寸调整与快速场景增量 IPC 同步，并对齐 XACP 协议安全与 XUN v0.2.0-dev 线编码。

## v0.1.3

架构重构阶段 0–1、1080p–4K GPU 性能重构、核心物理/渲染/AI 论文级算法升级、全子系统 P0/P1 修复与 CPU 热点优化，以及 WebGL 宿主增强版本，完整通过五大桌面平台 CI 实测并对齐 **Xu SDK v0.14.4**。

### 核心亮点

- **渲染与着色器架构重构（`Phase 1`, `PR #27`）**：新增 `rendering/three_d/shaders_common` 统一 3D 着色器公共片段（`pbr.inc`/`shadow.inc`/`clustered.inc`/`math.inc`）、单次提交 `FrameGraph3D`、GPU 采样器缓存复用与 2D `CanvasRenderer` 延迟合批提交。
- **1080p–4K GPU 性能与 WebGL 宿主增强（`Wave 3 Batch 9`, `PR #11`, `PR #23`）**：落实 1080p–4K 256 MiB RT 显存预算隔离、半分辨率 GTAO/SSR 与可分离双边模糊、消除 `fence.wait` 管线停顿、Workgroup 并行 DDGI 探针更新与 VisBuffer 剔除，并修复 WebGL 3D 轨道相机/纹理过滤及复用 2D VBO。
- **核心算法与论文级特性升级（`PR #13`, `PR #17`, `PR #18`）**：引入带边界与 UV 接缝保护的 QEM 网格 LOD 简化、SAH BVH 加速、水密射线-三角形求交、多次散射 GGX PBR 能量补偿、Neo-Hookean 弹性软体、DQS 双四元数蒙皮（接入骨骼布娃娃）、自适应 DDGI、带阴影体积雾与反应式行为树。
- **全子系统可靠性与 CPU 热点优化（`Waves 1–3`, `PR #12`–`#15`, `#19`–`#25`）**：集中修复并优化 XPBD 物理/关节/载具/2D 平台、3D 导航（`SSFA`/`RVO2`/分块传送门）、多人联机同步（增量基线/Ack/过期/AOI/预测平滑）、音频混音/DSP/ADPCM、Archetype ECS、glTF 与骨骼动画、原生 C 桥接（`console`/`steam`/`taptap`）以及编辑器下拉样式统一（`PR #10`）。
- **架构契约门禁与五平台 CI 对齐（`Phase 0`, `PR #16`, `PR #26`）**：建立全仓顶层 `const` 声明顺序门禁、20 项最小依赖隔离闭包校验（`tools/check_isolation_deps.py`）与统一 CI 清单（`tools/manifest.py`），五大桌面平台（`macos-arm64`、`macos-x64`、`linux-x64`、`linux-arm64`、`windows-x64`）全量编译/测试与 6 个发行工具验证全部通过。

## v0.1.2

统一三维项目编辑器、实时 3D 光影/大气/后处理特效管线、XACP 自动化控制与 `>>>` 错误处理语法迁移版本，完整对齐 **Xu SDK v0.14.4**。

### 核心亮点

- **统一项目编辑器（`nexus-project-editor`）**：合并并下线旧版 `cmd/nexus_studio`，将内嵌 Metal 3D 视口、四分/双栏视图、2D 舞台、TileMap 编辑、交互式 3D 白盒建模/CSG 布尔、多选批量编辑以及大纲逐行显示/隐藏拖拽涂抹（含实时回滚与合并撤销）整合进 `nexus-project-editor`。
- **实时 3D 光照、阴影与后处理特效全链路**：在 `hdr_clustered` 着色器补全级联/聚光/方向阴影采样与金属/清漆环境反射；在编辑器与预览中全面启用 `ModernPipeline3D`、512px 阴影（含 64 MiB 显存超限安全回退）、Rayleigh/Mie 天空大气与体积雾、排序透明材质、HDR Bloom/GTAO/SSR/ACES 与 3D GPU 粒子，并在大纲新增光源/环境/粒子一键预设及 3D 视口辅助标记。
- **PBR 材质预设与预览同步**：内置 10 种常用 PBR 材质预设与参数编辑，独立预览与编辑器材质覆盖渲染完全同步。
- **XACP 自动化驱动与截图验证**：为 `nexus-project-editor` 与 `nexus-project-preview` 接入 `xacp`（`ui.tree` / `ui.act` / `ui.input` / `ui.screenshot`）。
- **深度工程体检与 `>>>` 语法升级**：增强 `nexus-project doctor`（支持 `--fix`/`--dry-run`/`--toolchain`），全仓迁移至 `>>>` 语法并固定 **Xu SDK v0.14.4**。
- **跨平台发行工具**：覆盖五大桌面平台（`macos-arm64`、`macos-x64`、`linux-x64`、`linux-arm64`、`windows-x64`）提供 `nexus-project`、`nexus-project-validate`、`nexus-project-viewport`、`xu-nexus-script`、`nexus-project-editor`、`nexus-tilemap-editor`。

## v0.1.1

Nexus Engine（`github.com/xulang-org/nexus`）首个公开正式发行版，完整对齐 **Xu SDK v0.14.2**。

### 核心亮点

- **分层架构契约**：通过 `architecture.json` 与 `tools/check_layers.py` 严格隔离纯 CPU 基础层（`foundation/math`、`color`、`diagnostics`、`events`、`spatial`）、资源模型与格式编解码（`resources/*`、`formats/*`）、确定性运行期子系统（`scene`、`ecs`、`physics2d`、`physics3d`、`navigation`、`ai/bt`、`audio/mixer`、`networking`、`animation`、`input`、`timing`、`modeling`）与 `integration/*` 组合层。
- **2D / 3D 渲染管线**：提供分簇前向光照、Split-Sum 环境光 IBL、Meshlet Visibility Buffer（`ModernPipeline3D`）、HDR Bloom/GTAO/SSR/TAA/ACES 后处理、2D 动态光影与软阴影、GPU 线性蒙皮，以及覆盖 45 个 3D 着色器与 7 个 2D 着色器的 MSL / GLSL 450 / HLSL SM 6.0 三端源码一致校验。
- **开发者核心系统（第 1–4 轮）**：
  - 确定性 `Xoshiro128++` 随机数与二维泊松盘采样、松散二维四叉树 `Quadtree2D`、支持事务合并/回滚的通用 Undo/Redo `CommandHistory`、延迟批处理 `EcsCommandBuffer` 与 `EntityTemplate`。
  - 多瓦片动态 NavMesh 与跨块寻路、Utility AI 效用仲裁器、分帧预算 DAG 任务队列与分区流式调度、分层输入上下文与输入回放。
  - 带 SHA-256 损坏自动降级恢复的多槽位存档目录、支持轮询/随机/无重复洗牌与声道抢占的 `AudioCueBank`、极点安全解析二阶弹簧与 `MotionSequence`。
  - 方向权威校验字节码 `RpcRegistry` + 令牌桶 `PeerRateLimiter` + `PeerHeartbeatTracker`、`ConstraintSolver3D` 三维节点约束求解器与 `NodePool` 对象池。
- **工具链与跨平台原生桥接**：
  - 为五大桌面平台（`macos-arm64`、`macos-x64`、`linux-x64`、`linux-arm64`、`windows-x64`）提供 7 个工具二进制：`nexus-project`、`nexus-project-validate`、`nexus-project-viewport`、`nexus-studio`、`xu-nexus-script`、`nexus-project-editor`、`nexus-tilemap-editor`。
  - 提供全平台打包工具包以及包含多平台切片合并的 `nexus-v0.1.1-native-all.tar.gz`（覆盖 `nexus_audio`、`nexus_image`、`nexus_steam`、`nexus_console`、`nexus_taptap` 五个原生 `.xulib`）。
