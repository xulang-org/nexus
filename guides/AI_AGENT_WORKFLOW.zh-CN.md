# AI-Native 开发、硬表面 Agent-CAD 与数字人工作室闭环指南（MCP / `.xupipe` / 2-Manifold / AgX BVH Path-Trace / 127 骨骼 / 2D 版片 / 发束梳理）

Nexus `0.1.10` 提供完整的 **AI-Native 游戏引擎、硬表面声明式 CAD 路径追踪与数字人视觉闭环工作流**：全部以 100% Clean-Room 纯 Xu 实现，单二进制零外部运行时、零专有第三方资产（无 Unreal MetaHuman / `SAFE-Hair` 授权限制），支持 Claude Code、Codex、Cursor、Antigravity 等 AI 代理高并发执行“一屏 `.xupipe` 声明式硬表面建模与 2-流形拓扑自检 → `.xuscene` 场景实体生成与 AgX 多核 SAH-BVH 路径追踪（含 À-Trous 降噪）→ 四管线材质光照一致性校验 → XuScript 反汇编/断点/观察点调试 → 结构化 CAS 数字人编辑与地标三联画 `camera_key` 校验 → 127 骨骼硬表面道具刚性挂载与多端资产导出”。

## 1. 原生 MCP 服务（`nexus-mcp`）

构建产物为 `build/nexus-mcp`，通过标准 MCP JSON-RPC 2.0（stdin/stdout，支持按行 JSON 与 `Content-Length:` 帧头）直接接入任意 MCP 客户端：

```sh
xu build cmd/nexus_mcp -o build/nexus-mcp
./build/nexus-mcp --self-test
```

### 暴露的工具（22 项）

| 工具名 | 说明 |
| --- | --- |
| `project.info` | 加载 `project.json` 并返回精简的场景与资产 UID 清单 |
| `scene.inspect` | 返回 `.xuscene` 紧凑 JSON 摘要（节点层级、坐标、材质覆盖、可编辑网格与 CSG 2-流形封闭性/亏格/体积摘要） |
| `scene.patch` | 幂等语义级修改（`add_node` / `remove_node` / `rename_node` / `set_visible` / `set_trs_3d` / `set_transform_2d` / `set_material_override` / `set_solid_pipe` / `spawn_solid_pipe`），支持 `dry_run` 与自动 2-流形 `critic.check` |
| `scene.render` | 提取 `.xuscene` 完整 3D 世界层级（`EditableMeshAttachment`、`CsgTreeAttachment`、GLB `Surface`、材质覆盖、环境与灯光、相机），渲染 AgX 多核 SAH-BVH 路径追踪（含 À-Trous 降噪）或快速软 HDR 光栅 PNG |
| `material.write` | 创建或更新指定 `Node3D` 槽位的 PBR `MaterialOverrideAttachment` |
| `material.compare` | 使用内置纯 CPU HDR 管线在 `afternoon_sun` / `backlight` / `dusk` 三套光照下渲染材质球并给出量化调整倍率 |
| `critic.check` | 联合执行 `doctor` + 场景退化变换/PBR 能量守恒/物理掩码/预算阈值 + `.xuscene` 内联网格、CSG 与 `.xupipe` 2-流形封闭拓扑审计 |
| `critic.play` | 基于 `NavMesh3D` 与确定性 `RuntimeWorld` 的无头自动试玩，检测目标不可达、软锁（softlock）、越界、静音与非确定性 |
| `xacp.call` | 调用运行中游戏或编辑器的任意 XACP 操作（含 Argus 自省、`nexus.controls.list/set` 与回放指令） |
| `controls.list` | 列出 `.xuhuman` 全部参数目录（29 身体比例、52 ARKit 表情、56 左右非对称面部雕刻、16 手足接触/姿态、15 写实/二次元风格化与肤色）及 `busy_reason` / `revision` |
| `controls.set` | 带乐观并发 `expected` CAS 校验与 `busy_reason` 忙态保护的原子批量写操作（任一控件冲突或越界时整批原子拒绝） |
| `viewport.capture_triptych` | 纯 CPU HDR 确定性地标取景渲染（默认 `1536×512` 正面 / 3/4 / 左侧面三联画或 `1024×1024` 单视角），支持写实 PBR/SSSS 与二次元赛璐珞双模式，返回 SHA-256 `camera_key` |
| `character.measurements` | 计算全身围度、骨骼链长与手/足末端人体测量指标（mm / cm，支持导出 CSV） |
| `fitting.critic` | 校验前后 `.xuhuman` 状态的 `camera_key` 一致性、三视图轮廓 IoU 退化 `< 0.2` 个百分点（`0.002`）及脚底贴地间隙 `<= 0.5 mm` |
| `character.studio` | `.xuhuman` 统一数字人工作室管理：`init`、`undo`、`drape_pleated_skirt`（6 点百褶裙版片与 XPBD 悬垂）、`groom_hair`（引导发束梳理）与 `export` 多格式导出 |
| `solid.spec` | 返回一屏完整的 `.xupipe` 声明式硬表面 CAD、快速布尔、免 UV 3D 实体程序化材质与 AgX 路径追踪规范 |
| `solid.eval` | 在帧时间 `time_t` 求值 `.xupipe` 脚本或文件，对每个部件执行 2-流形封闭/亏格/体积审计，导出含灯光与相机的 GLB 2.0 / 二进制 STL / OBJ 并渲染 AgX 多核 SAH-BVH 路径追踪 PNG |
| `solid.audit` | 对 `.xupipe`、`.glb`、`.stl` 或 `.obj` 实体执行严格的 2-流形封闭性、共边/共点非流形缺陷、悬浮壳层数、欧拉示性数 $\chi = V - E + F$、亏格 $g$、有向体积与修复建议审计 |
| `character.attach_prop` | 求值并流形审计 `.xupipe` 硬表面道具，将其刚性蒙皮挂载到 `.xuhuman` 127 骨骼角色的任意命名或编号关节（`0..126`，如 `head` 关节 `113`、`hand_r` 等），一键导出统一 127 关节 4 权重蒙皮 GLB 2.0 |
| `xuhead.studio` | 检查/构建/映射（OpenXR 68 ↔ ARKit 52）/渲染/导出 `.xuhead` 参数化解剖头模 |
| `material.parity` | 跨 CPU 软 HDR、CPU SAH-BVH 路径追踪、WebGL `NX3D` v1 与可选硬件 GPU PBR 执行材质与光照一致性门禁 |
| `script.inspect` | 检查编译后 `.xubc` 脚本元数据、反汇编全部 37 条操作码，并可选执行单帧调试 Tick（支持行断点与字段观察点） |

### 内置 Agent Recipes（MCP Resources，共 6 项）

- `nexus://recipes/index` — 工作流总览
- `nexus://recipes/scene-patch` — `scene.patch` 语义操作表（含 `spawn_solid_pipe` / `set_solid_pipe`）
- `nexus://recipes/xuscript-quickstart` — XuScript 生命周期与编译器规则
- `nexus://recipes/pbr-materials` — PBR 物理范围与 `material.compare` 迭代指南
- `nexus://recipes/character-studio` — 127 骨骼数字人、2D 服装打版悬垂与引导发束视觉闭环指南
- `nexus://recipes/solid-pipe` — `.xupipe` 一屏硬表面 Agent-CAD、2-流形审计、AgX SAH-BVH 路径追踪与 127 骨骼道具挂载指南

## 2. 一屏 `.xupipe` 硬表面 Agent-CAD、2-流形拓扑审计与三层加速布尔

- **一屏声明式 `.xupipe` DSL（`resources/modeling/pipe_dsl.xu`）**：支持 `let` 标量表达式、帧时间 `t` 动态求值（`sin/cos/tan/sqrt/deg2rad/pi`）、`up("y"|"z")` 坐标轴切换、`hide` 隐藏复刀部件；内置 8 类精确封闭生成算子（`box`、`cyl`、`cone`、`sphere`、`torus`、`tube`、支持凹多边形耳切剖分的 `extrude`、支持轴向焊接零亏格与偏轴环面的 `revolve`）以及多段圆弧相切倒角 `bevel(selector, width, segs)`、斜接抽壳 `shell(thickness, open_top)`、封闭 Catmull-Clark 细分 `subsurf(levels)`、`mirror`、`array`、`radial`、`move/rot/scale` 与批量多点布尔 `union/cut/intersect(..., at=[...])`。
- **严格 2-流形与有向体积审计器（`modeling/topology_audit.xu`）**：精确检测开放边界边（`boundary_edges`）、`>2` 面共边的非流形边（`non_manifold_edges`）、伞状面环分裂的捏合非流形点（`non_manifold_vertices`）、半边绕序冲突与散度定理负体积内外翻转（`inverted_winding`）、并查集连通壳层数（`shell_count`）、欧拉示性数与亏格，并同步接入 `critic.check`、`scene.inspect` 与 `nexus-project-editor` 实时建模面板。
- **三层自适应布尔与免 UV 3D 实体着色 + AgX 多核路径追踪**：
  - `modeling/csg_fast.xu` 提供 $O(V+F)$ 零节点包围盒不相交快路、基于 van Oosterom–Strackee 三维立体角广义绕数 `generalized_winding_number_3d` 的 AABB 局部面片布尔加速及全局精确 Naylor-BSP 兜底。
  - `resources/modeling/procedural_material.xu` 与 `rendering/three_d/soft_pathtrace*.xu` 内置 12 种工业材质预设、6 种免 UV 3D 实体程序纹理（`checker`、`noise`、`marble`、`wood`、`brick`、`voronoi` + 三平面混合）、Troy Sobotka AgX（`default` / `punchy`）色度去饱和色调映射、多核确定性 8-bin SAH-BVH 路径追踪器（`workers=1` 与 `workers=8` 逐字节位级一致）及反照率解调 G-buffer $5\times 5$ À-Trous 小波降噪器。
  - `formats/gltf/encode_scene_glb.xu` 支持导出嵌入 `KHR_lights_punctual`、`cameras`、`KHR_materials_transmission`/`ior`/`clearcoat` 的多部件 Y-up 场景 GLB 2.0，同时保持运行时 `decode_glb_geometry` 严格契约零放松。

## 3. Clean-Room 127 骨骼数字人、软组织与写实/二次元双渲染

- **127 关节分层骨骼与对数头颈缩放**：受 Apache-2.0 Momentum Human Rig 启发，由 29 项身体比例参数（默认身高 `173.0 cm`）驱动 127 关节骨骼；颈部关节 `5..6` 与头部关节 `113` 采用 `log2(head_scale)` 对数连续缩放，保证任意头身比（`0.75..1.35`）下下颌、牙齿、舌头与眼球零脱节，支持导出标准 4 权重（`JOINTS_0` / `WEIGHTS_0` / `skins` / `inverseBindMatrices`）姿势 GLB 2.0、Neutral Animation Rig GLB 2.0 以及通过 `character.attach_prop` 刚性挂载 `.xupipe` 硬表面道具的组合角色 GLB 2.0。
- **皮下软组织与手足接触解剖**：`physics3d/softbody_tissue.xu` 提供基于 Stable Neo-Hookean 的软组织笼（剪切模量 $\mu = 550 \times 6^{(\text{firmness}-50)/50}$）与直立建模重力预载抵消 `preload = clamp(0.54 - 0.35 * growth / 0.025, 0.12, 0.72)`，结合 `hand_contact` 掌垫压缩/手背肌腱隆起与 `air_toes` 足弓背屈形变。
- **写实 PBR/SSSS 与二次元赛璐珞双填充**：写实模式走双高光皮肤 SSSS + Marschner 双切线（`R` + `TRT`）毛发；二次元模式（`rendering/three_d/soft_hdr_stylized3d.xu`）支持 `azimuth_deg`、`elevation_deg`、`bands`（`2..6` 阶色带）、`softness`、`warmth`、`highlight`、外轮廓深度墨线 `ink` 与内部折痕墨线 `detail_ink`。

## 4. 毫米级 2D 服装打版、百褶裙与引导发束烘焙

- **2D 毫米空间版片与 7 大打版算子**：`resources/modeling/garment_pattern.xu` 严格校验 `1..64` 版片、`3..256` 点/片、面积 $\ge 1.0\text{ mm}^2$、点距 $\ge 0.1\text{ mm}$、零自交与 $\le 1,024$ 条缝线；`pleated_skirt.xu` 与 `garment_drape.xu` 支持 `8..32` 偶折刀褶裙 XPBD 悬垂及排除配色的 $O(N)$ 零物理步烘焙缓存复用。
- **引导发束梳理与小游戏发片烘焙**：`hair_groom_data.xu` 与 `hair_groom.xu` 支持锁组、分缝、保弧长梳理、剪裁与挑染渐变，视口遵循运动态 `<= 498,000` 面 / 静止态 `<= 298,000` 面双阈值减面，并支持一键烘焙 `<= 1,800` 三角面移动端发片网格。

## 5. CLI 快捷命令（`nexus-project` 与 `nexus-project-validate`）

```sh
./build/nexus-project critic project.json --json --strict
./build/nexus-project scene-patch scenes/main.xuscene --ops ops.json --dry-run --json
./build/nexus-project scene-render scenes/main.xuscene --out preview.png --mode pathtrace --tonemap agx --spp 16
./build/nexus-project material-compare --base 0.2,0.18,0.15 --roughness 0.5 --ref-luma 0.65 --json
./build/nexus-project solid spec
./build/nexus-project solid eval sensor.xupipe --glb sensor.glb --stl sensor.stl --png sensor.png
./build/nexus-project solid audit sensor.glb
./build/nexus-project solid bench
./build/nexus-project solid attach-prop hero.xuhuman visor.xupipe --joint head --offset 0,0.04,0.11 --scale 0.5 --out hero_visor.glb
./build/nexus-project-validate xupipe sensor.xupipe
./build/nexus-project-validate xuhuman hero.xuhuman
./build/nexus-project character-studio init hero.xuhuman --name Hero
./build/nexus-project character-studio measurements hero.xuhuman --csv hero_meas.csv
./build/nexus-project character-studio capture-triptych hero.xuhuman --output hero_triptych.png
./build/nexus-project character-studio export hero.xuhuman --output build/hero_bundle
```

## 6. 回归测试目标

```sh
make agent-ai-test XU=/path/to/xu
```
