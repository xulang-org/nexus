# Nexus 节点场景、工程脚手架与验证契约指南

> 返回总览：[README.md](../README.md)

## 节点场景文件

`integration/scene` 将节点场景保存为 `.xuscene`，加载后可转换为既有 `PackedScene`，供多次实例化复用。
保存范围包括普通分组、Node2D/Node3D 的层级、名称、局部变换、可见性、处理模式和相机参数。
读取支持版本 1 至 8。保存时按声明的功能写出所需的最低版本。该版本规定的附件数组即使未使用也写为 `[]`。
树的暂停和执行状态由应用管理。表面、音频、脚本、光源、3D 精灵和瓦片附件由各服务整合包管理。

| 最低版本 | 增加的场景字段 |
| --- | --- |
| 1 | 节点和基本附件 |
| 2 | Node3D 透视镜头 |
| 3 | Node3D 正交镜头和 Node2D 相机 |
| 4 | 方向光的 `lights[].cascades` |
| 5 | 点光和聚光的 `lights[].shadow`，见[光源场景保存与恢复](RENDERING.zh-CN.md#光源场景保存与恢复) |
| 6 | GLB 表面的 `surfaces[].lod`，见[在场景中声明距离 LOD](RENDERING.zh-CN.md#在场景中声明距离-lod) |
| 7 | `sprites_3d`、`tilemaps_2d` 及其 `image_rgba` PNG 资源，见 [2.5D 示例](RENDERING.zh-CN.md#25d-示例) |
| 8 | `tilemaps_2d[].solid_tiles` 保存每层的碰撞瓦片编号。该层没有碰撞瓦片时填 `[]` |

```xu
files #"github.com/xulang-org/nexus/integration/scene"
camera_data #"github.com/xulang-org/nexus/resources/camera"

lens := camera_data.perspective(0.94, 0.2, 96.0) >>>
tree.set_camera_3d(camera_node, lens) >>>
document := files.capture_nodes(&tree, subtree_root) >>>
files.save("world.xuscene", &document) >>>
loaded := files.load("world.xuscene") >>>
packed := files.to_packed(&loaded) >>>
parent := tree.root()
instance := packed.instantiate($&tree, parent, "Loaded") >>>
// 只实例化一次时，也可 files.instantiate(&loaded, $&tree, parent, "Loaded")。
```

[`examples/scene_file/main.xu`](../examples/scene_file/main.xu) 从文件恢复混合节点，显式绑定材质，保留隐藏节点，并通过 `tree.camera_view_projection_3d` 根据节点镜头选择透视或正交投影。普通 Node3D 沿用默认透视镜头。`scene.new_camera_node_2d` 以节点的世界位置和 X 轴方向生成相机，缩放由镜头的 `zoom` 控制。父节点移动后重新读取即可更新视角。
保存后退出，再由新进程加载的运行方式：

```sh
make demo-scene-file
./build/scene-file --frames 1 --save build/saved-world.xuscene
./build/scene-file --scene build/saved-world.xuscene --frames 120 --capture build/scene-file.png
```

运行 `make scene-camera-gpu-test` 可复测同一场景的正交与 2D 画面。该目标用 `scene-file --camera Ortho` 和 `two-d --camera-scene` 渲染原始文件及新进程加载后的存档，并比较 PNG。

| 契约 | 行为 |
| --- | --- |
| 文件 | UTF-8 JSON，`format: "xu.scene"`、整数 `version` 1 至 8、`nodes`、`resources`、`surfaces`、`audio_buses`、`audio_emitters`、`scripts`、`script_connections`、`lights`。版本 7 起另含 `sprites_3d`、`tilemaps_2d`。未知版本、字段或类型报错 |
| 节点 | 单根、先序数组；根 parent=-1，其他 parent 为数组索引且在当前祖先链内；同级名称唯一 |
| 名称 | 1...255 UTF-8 字节；拒绝控制字符、`/`、`.`、`..`；JSON 标准转义保留引号、反斜杠与 Unicode |
| 变换 | Node2D 的 `[a,b,c,d,tx,ty]`；Node3D 列主序 16 个数，末行 `[0,0,0,1]`；分组无 transform |
| 镜头 | Node3D 透视镜头自版本 2 支持，字段为弧度制 `vertical_fov`、`near`、`far`。版本 3 的 Node3D 正交镜头使用 `projection: "orthographic"`、`vertical_size`、`near`、`far`。版本 3 的 Node2D 相机使用 `design_width`、`design_height`、`zoom`。镜头随 PackedScene 独立复制，3D 投影沿用有限 Reverse-Z |
| 数值 | 有限 f64，使用 SDK 最短可往返十进制，避免普通字符串转换损失精度；支持剪切/负缩放，不强制 TRS 分解 |
| 模式 | inherit / pausable / always / when_paused / disabled；可见性和模式均保存局部值，加载后再沿目标树继承 |
| 规模 | 读取和保存均检查文件 4 MiB、JSON 节点 131,072 的上限。场景最多 4,096 个节点，深度最多 256 层，包含根节点 |
| 实例化 | 先在私有树验证，再复用 PackedScene 的目标名称/容量预检；失败不改变目标树或 ready 通知 |
| 身份 | 每次实例化分配目标树 ID；父索引只属于文件，不是资源 UID 或跨保存稳定的节点身份；根名由实例化参数指定 |
| 文件发布 | 编码完成后写同目录独占临时文件、关闭并 rename；失败保留旧文件并清理临时文件；没有 fsync 持久性或多文件事务承诺 |

`capture_nodes` 保留子树根的局部变换，移除其外部父关系；排队删除或失效的节点拒绝捕获。
各实例拥有独立节点存储；删除、复用与处理通知沿用 SceneTree 契约，没有序列化瞬时执行状态。
纯资源/格式包已在没有 SceneTree、SDL 和原生归档的隔离目录编译执行；场景适配不初始化 SDL/GPU。
场景节点与脚本恢复均已在不提供原生归档、渲染/音频/编译前端源码的临时目录中构建并跨进程运行。音频恢复只链接音频设备归档，不需要 GPU 归档。

所有场景语义留在引擎；JSON、UTF-8 校验、精确浮点格式化与文件操作复用 Xu 标准库。编译器修复单独维护，不把场景语义移入 SDK。
94 项异常文件检查、4,096 节点/256 层边界、失败绑定/文件替换和跨进程重载均有回归。相机保存再恢复后，Metal 示例的正交与 2D 画面逐像素一致。
GLB 来源和表面附件见下节；静态 GLB 项目级 UID 索引和增量重导入见项目工具章节。其他资源类型的项目索引、实例覆盖和运行时热替换仍待实施。
## 场景资源与 GLB 表面恢复

`.xuscene` 的 `resources` 和 `surfaces` 描述固定来源与表面绑定，可在新进程中自动恢复 GLB 网格、材质和五槽贴图。
版本 6 起，`surfaces` 可通过 `lod` 声明各个较粗级别的 GLB 图元和切换阈值。`resources` 在各版本采用相同的字段和校验。

```xu
loader #"github.com/xulang-org/nexus/integration/scene_render"

$models := loader.load(&device, "world.xuscene") >>>
parent := tree.root()
instance := models.instantiate($&scene, $&tree, parent, "World") >>>
// 读取活动相机的世界位置，在 scene.draw_lit 前调用 scene.select_lods。
// models 必须在这些弱引用绘制期间存活。
models.save("saved.xuscene", &tree, instance) >>>
```

资源声明示例（省略节点数组）：

```json
{
  "resources": [{
    "uid": "11001100110011001100110011001100",
    "type": "glb_model",
    "path": "panels.glb",
    "sha256": "9158d7d2f16fc8e869c7eb643de7f533d25525e336015b08b2f55dc7ba1d7200"
  }],
  "surfaces": [{"node": 1, "resource": "11001100110011001100110011001100", "primitive": 0}]
}
```

`sha256` 必须与引用文件完全一致。完整可运行文件见
[`examples/scene_assets/assets/world.xuscene`](../examples/scene_assets/assets/world.xuscene)。
其十个节点声明八个表面和一个来源模型，保存后由新进程重开，Metal 完成 120 帧 / 每帧八实例、16 三角形。

```sh
make demo-scene-assets
# 在可写构建目录准备场景及来源文件，再保存并用新进程打开。
mkdir -p build/scene-assets
cp examples/scene_assets/assets/world.xuscene examples/scene_assets/assets/panels.glb build/scene-assets/
./build/scene-assets-demo --scene build/scene-assets/world.xuscene --frames 1 --save build/scene-assets/saved.xuscene
./build/scene-assets-demo --scene build/scene-assets/saved.xuscene --frames 120 --capture build/scene-assets.png
```

| 契约 | 当前行为 |
| --- | --- |
| 身份/版本 | 非零 32 字符小写十六进制资源 ID 表示身份，64 字符 SHA-256 表示来源版本；`integration/scene.new_resource_id()` 复用标准加密随机源生成 128 位 ID |
| 定位 | 路径相对场景文件所在目录，1...1,024 UTF-8 字节，使用 `/`；拒绝绝对路径、盘符、反斜杠、空段和 `.` / `..` 段 |
| 资源 | 表面使用 `glb_model`；文档内 ID/路径唯一。项目清单可为多个场景的同一 GLB 维护一个稳定 UID |
| 表面 | 每个 Node3D 最多一个表面，声明基础资源 ID、源图元序号与可选 LOD；按固定来源版本的展平图元读取，使用场景节点的变换 |
| 准备 | 有界读取每份来源，先校验完整字节 SHA-256，再解析/上传；同一次准备中，哈希相同的来源共享一个拥有型 GLB 模型，每条路径仍单独读取校验 |
| 预算 | 1...32 个资源、1...4,096 个表面；每个 GLB 最多 16 MiB、全部来源读取累计 32 MiB；已有单模型 PNG 解码与 GPU 网格/图片预算继续生效 |
| 发布 | 上传全部成功并校验实际图元范围后，离树预检全部 GPU 表面，再实例化目标节点和绑定；容量、名称、跨设备或关闭资源失败不留下部分目标节点 |
| 重绑 | `models.bind` 对已有实例先校验完整节点数量/名字/类型/父关系和所有候选资源，再批量写入；运行时可修改局部变换/可见性/处理模式 |
| 拥有 | SceneModels3D 拥有去重后的源模型，源模型拥有网格/图片，场景保存弱引用；关闭或析构后旧绑定失效，`close` 可重复调用 |
| 保存 | `models.capture` 保存当前节点值并保留声明的资源 ID、路径、哈希、图元与 LOD 配置；`models.save` 根据目标目录调整相对路径，再复用原子文件替换；来源必须位于目标目录内 |

需要分步组装时，`loader.prepare(&device, document, base_directory)` 接收已验证文档并准备资源；
`resource.with_attachments` 一次提供来源、表面、音频、脚本、路由和光源描述，空的类别显式传空数组。`files.to_packed` / `files.instantiate` 会拒绝含附件文档，
显式 `files.to_packed_nodes` 可只建节点，调用方随后须用 `models.bind` 恢复表面。`capture_nodes` 的范围仍明确为节点。

保存不会复制、打包或改写 GLB，也不推断运行时临时材质替换/附件增删；捕获依赖原声明的拓扑，重命名/增删/换父节点需重建声明。
图元序号属于被哈希固定的来源版本。项目构建检查序号范围、LOD 三角形数和基础材质所需的顶点数据。调整源 GLB 图元的顺序后，需要核对场景绑定。
GLB 表面、音频、脚本和 2D/3D 相机可保存到场景文件，实例覆盖待实现。GLB 自身沿用 PNG/OPAQUE/UV0/显式法线切线的受限范围。

纯数据与编解码包保持无文件/SceneTree/GPU 依赖，隔离构建包含完整附件描述；新增运行整合包只组合既有服务，没有修改原生渲染器或 Xu 标准库。
回归包含 69 项资源、路径、绑定和 LOD 格式异常、4,096 个普通表面往返及密集 LOD 文档的写入预算检查。GPU 检查覆盖 SHA 失配、损坏 PNG、无效法线、实际图元越界与来源预算失败时的资源回滚，
以及跨设备、关闭模型、后部节点失效时不覆盖前部旧材质、保存调整路径与失败保留旧文件的检查。
本轮实机仍为 macOS arm64 / Metal，Vulkan/D3D12 待各自平台验收。
## 用户游戏项目结构（Standard Game Project Layout）

使用 Nexus 开发独立游戏推荐采用官方标准工程布局，通过 `nexus-project init`、`doctor` 与 `layout` 一键创建、体检并衔接多平台发布：

```text
<my_game>/
├── xu.xun                  # Xu 模块清单（require github.com/xulang-org/nexus）
├── project.json            # nexus.project v1 主清单（可选 meta / paths / platforms + assets / scenes）
├── .gitignore              # 忽略 build/、.nexus/、*.xubc
├── src/                    # 游戏源码（main.xu 入口与 src/game/ 模块）
├── scenes/                 # .xuscene 场景（create_scene 自动落入此目录）
├── prefabs/                # 可复用 .xuscene Prefab 模板
├── assets/                 # models/、textures/、audio/、animations/、shaders/
├── scripts/                # XuScript (.xus) 与 .schema.json
├── locales/                # strings.json（nexus.i18n v1 多语言目录）
├── config/                 # input_bindings.json、perf_budgets.json、platform_mapping.json
├── platforms/              # steam.json、xbox.json、playstation.json、switch.json、taptap.json、mobile/、miniprogram/
├── tests/                  # 游戏测试与性能预算回归
└── build/ & .nexus/        # [Git 忽略] 构建产物、generations/ 与编辑器缓存
```

```sh
make project-cli project-validator
./build/nexus-project layout
./build/nexus-project init ./my_game --name "Star Odyssey" --id com.studio.starodyssey --template 3d --locale zh-CN --platforms all --nexus-path "$(pwd)"
# 支持传目录或 project.json；可选 --fix（--dry-run 预览）、--toolchain、--category <name>、--json、--strict
./build/nexus-project doctor ./my_game --toolchain
./build/nexus-project doctor ./my_game --fix --dry-run
(cd ./my_game && xu check src/main.xu && xu build src/main.xu -o build/game && ./build/game --smoke)
./build/nexus-project steam-stage ./my_game/project.json --output ./my_game/build/stage-steam
```

仅包含 `format`、`version`、`assets`、`scenes` 4 个字段的最小工程清单（如本仓库 `examples/*`）保持 100% 向后兼容。完整结构定义见 [resources/project/mod.xu](../resources/project/mod.xu)（或运行 `./build/nexus-project layout` 查看），自动化验收入口 `make project-scaffold-test`。
## 项目资源索引与场景编辑

`project.json` 使用 `format: "nexus.project"`、`version: 1`、`assets` 与 `scenes`。资产表把固定的 128 位 UID 映射到项目内 GLB 或 PNG 路径。场景表把输出文件名映射到项目内的 `.xuscene` 源文件。网格表面、瓦片和 Sprite3D 图集可通过 UID 引用资产。多个场景可以复用同一 UID。

```sh
make project-cli project-validator project-preview
./build/nexus-project build examples/scene_assets/project.json --output build/project-gallery --validator build/nexus-project-validate
./build/nexus-project-preview --scene "$(./build/nexus-project scene gallery.xuscene --output build/project-gallery)"
```

`register <project.json> <source-relative.glb>` 分配 ID。移动源文件后，用 `relocate <project.json> <uid> <new-relative.glb>` 更新位置。后续运行 `build` 时，改名不改变场景引用；素材修改只重新验证该内容及依赖它的场景。变更依据为 SHA-256，换用验证器时重新验证缓存。导入复用 Xu 场景解码、GLB PBR 校验和图片解码，范围为带内嵌图片的静态 GLB。

构建生成只读的场景和资源版本，并通过 `current.json` 一次切换发布入口。GLB 或任一依赖场景校验失败时，上一版入口和产物可继续使用。输出目录需支持同一文件系统的硬链接。运行时继续使用原有 `.xuscene` 与来源哈希契约。

```sh
make demo-project-editor
make demo-course-editor
```

桌面编辑器（`cmd/project_editor`）与项目构建器（`cmd/project`）均使用纯 Xu 实现（原生 XUUI 桌面界面），无需 Python/Tk 运行时。示例命令编辑 `build/` 内的可写副本。工作区、吸附设置和原生 3D 视口使用 XUUI Light（Paper）浅色令牌。拖动分隔条可调整场景树、俯视图与检查器的宽度。

- 左侧从 **Scene Tree** 选节点，在 **Assets** 选择 GLB 后点击 **Place GLB**，再在俯视图中放置。按 Esc 结束放置。
- 中间在 **Top View** 用滚轮围绕指针缩放，右键拖动平移，点击 **Fit** 或聚焦画布后按 `F` 框入节点。用 **3D View** 打开透视视口。
- 右侧在 **Inspector** 编辑名称、可见性和本地位置，再点击 **Apply Changes**。名称使用 XUUI 描边式 Field，标签嵌在边框上，长度和校验提示在框下，点击 × 可清空当前输入。顶部提供撤销、重做、**Save Scene** 与 **Preview**。可用 `Cmd+S` 或 `Ctrl+S` 保存当前场景，底栏标记保存状态。

关卡从 `Solids` 子树读取轴对齐盒，从可选的 `Ramps` 子树读取朝 −Z 升高的楔形斜坡。`Spawn` 与 `Finish` 分别指定出生位置与终点。

CPU 与真实 GPU 回归用两个场景共享一个 GLB，同时保留第三个独立场景。覆盖 UID 改名、选择性重建、损坏素材、图元越界和 LOD 材质不兼容时的回滚。用 `make project-test project-gpu-test project-editor-test` 验证资源、渲染和编辑器三条路径。

### 原生 3D 编辑视口

在 **Top View** 标题栏点击 **3D View**。独立的原生 GPU 窗口使用当前场景草稿，包括还未保存的编辑。场景以静态 GLB 的 PBR 材质和固定编辑照明渲染。

| 操作 | 行为 |
| --- | --- |
| 左键点击 | 拾取视线上的最近可见网格三角形，遵循相机裁剪、单/双面材质和当前 LOD |
| Shift + 左键 | 添加或移除一个网格。所选节点的位置以深色标记显示，本地轴模式用朱红色标出最后选中的节点 |
| `1`，拖动箭头 | 沿当前坐标系的 X、Y 或 Z 轴平移 |
| `2`，拖动圆环 | 绕对应轴旋转。近乎侧对相机的圆环会隐藏，可转动视角后操作 |
| `3`，拖动方柄 | 沿对应轴缩放。拖动中心方块可在三个轴上等比缩放 |
| `Q` | 切换世界轴与本地轴。多选时以最后选中的节点为本地轴参考 |
| `S` | 切换吸附。默认平移步长为 0.25 个世界单位，旋转为 15°，缩放为相对倍率的 10% |
| 右键拖动、中键拖动、滚轮 | 环绕旋转、平移、缩放观察距离 |
| `F`、`Home` | 聚焦当前选区、框入全部可见网格 |
| Enter、Esc | 应用变换并返回编辑器、取消。拖动中按 Esc 或窗口失焦会恢复本次拖动前的整组选区 |

多选围绕所选有效节点原点的平均位置变换。父子节点同时选中时，子节点随父节点一起变换。本地轴从参考节点的世界矩阵正交化，剥离尺度和剪切并保留镜像方向。拖动期间锁定轴方向，结果写回每个节点的本地仿射矩阵。

在 **Top View** 标题栏点击 **Snap Settings**，分别填写平移步长（0.0001–1,000,000 个世界单位）、旋转步长（0.01–180°）和缩放步长（0.01–100%）。描边式 Field 在框内显示单位，在框下分别显示校验提示，并保留待修正的输入。点击 **Apply** 后，步长记录在 `--output` 目录的 `editor-snap.json`。下次打开 3D 视口会沿用这些步长，重启编辑器后也会恢复。独立启动 `nexus-project-viewport` 时也可指定 `--snap-move`、`--snap-rotate` 和 `--snap-scale`。每次打开视口后按 `S` 开启吸附，状态栏显示当前工具的步长。

世界轴平移把共同枢轴在拖动轴上的坐标对齐到网格，本地轴平移从拖动起点按所设步长对齐。单击手柄保持位置。旋转和缩放从拖动开始时的状态计量。缩放倍率限制在 `[0.01, 100]` 内，吸附开启时取此范围内最接近的倍率步进。例如，40% 的步长允许缩到 0.2 倍或放到 1.4 倍。

应用会将节点变换合并回同一份草稿，整次视口会话可统一撤销或重做。若草稿同时在主编辑器被修改，会拒绝旧的视口结果。点击 **Save Scene** 写入场景源文件，之后可用 **Preview** 构建并运行发布版本。

`make project-picking-test` 核对遮挡顺序、镜像与非均匀缩放、继承可见性、裁剪范围，以及包围盒内但三角形外的空白区域。`make project-editor-test` 验证步长输入校验和持久化，并在 Metal 上核对多选、父子变换继承、默认与自定义步长、镜像及剪切下的本地轴吸附、撤销重做、发布和过期结果拒绝。另保留平移斜坡并自动通关的回归。
## 场景与服务组合示例

消费项目的 `xu.xun`：

```yaml
module: example/my_game
version: !ver 0.1.0
xu: !ver 0.20.28
require:
  "github.com/xulang-org/nexus": file:/path/to/nexus
```

需要 GPU 或音频设备时先在引擎目录运行 `make native`；纯场景和脚本不需要原生归档。

```xu
scene #"github.com/xulang-org/nexus/scene"
fm #"github.com/xulang-org/nexus/foundation/math"
controls #"github.com/xulang-org/nexus/input"
timing #"github.com/xulang-org/nexus/timing"
physics #"github.com/xulang-org/nexus/physics2d"

$tree := scene.new_scene_tree("World", 128) >>>
player := tree.add_child(tree.root(), "Player") >>>
tree.set_position(player, fm.vec2(64.0, 64.0)) >>>
$clock := timing.new_clock(60, 8) >>>
$input := controls.new_input_map()
// 主循环读取平台事件，通过 integration/input 更新 input，
// 用 clock.advance 安排固定步进，physics.move_and_slide 计算位移，
// 再把结果写入 tree；integration/rendering 读取树并提交到 rendering。
```



完整主循环、设备初始化、退出路径和多帧运行见
[`examples/arena/main.xu`](../examples/arena/main.xu)。可用
[`examples/headless/main.xu`](../examples/headless/main.xu) 单独运行模拟。
## 核心契约

| 概念 | 本库接口与约定 |
| --- | --- |
| 场景树 | `SceneTree` 独占节点存储；节点 ID 仅对原树有效，释放复用后旧 ID 失效 |
| 节点路径 | `find_node` 支持相对路径、绝对路径、`.`、`..`；同级节点名称唯一 |
| 变换 | `Transform2D` / `Mat4` 分池存储；2D +Y 向下，3D +Y 向上，角度为弧度 |
| 相机 | `Camera2D` 保持设计宽高比；提供位置、旋转、缩放、视口及屏幕/世界坐标互转 |
| 图集动画 | `AtlasAnimation` 定义行列、帧范围、帧率和循环；`SpriteAnimator` 管理暂停、跳帧与单次完成通知 |
| 生命周期 | `take_ready()` 返回一次性的子节点先于父节点通知；由应用分派 Xu 行为 |
| 更新 | `process_order()` 按场景先序给出可更新节点，遵循继承与暂停模式 |
| 删除 | `queue_free` 标记整个子树，立即停用；帧末 `flush_free` 释放并返回子先父后的旧 ID |
| 场景资源 | `pack_scene` / `PackedScene.instantiate` 复制混合节点；`integration/scene` 保存/加载版本化文档，`integration/scene_render` 恢复声明的 GLB 表面；实例节点状态独立 |
| 输入 | 一个动作可绑定多键；自动重复不制造新按下边沿；失焦调用 `release_all` |
| 时钟 | `Clock.advance` 返回固定步数、插值权重及丢弃时间；限制补帧，避免无限追赶 |
| 碰撞 | 静态轴对齐矩形的连续扫掠与滑动；初始穿透明确报错，不提供刚体求解 |
| 纹理 | `Texture2D` 是独占 GPU 资源，RGBA8 输入同步复制；renderer 关闭会释放其纹理 |

### 相机和 PNG 动画

```xu
nexus #"github.com/xulang-org/nexus/scene"
sprite_anim #"github.com/xulang-org/nexus/animation/sprite"
images #"github.com/xulang-org/nexus/assets/image"
image_render #"github.com/xulang-org/nexus/integration/image_render/two_d"

camera := nexus.new_camera_2d(960.0, 640.0) >>>
view := camera.view_transform(f64(width), f64(height)) >>>
viewport := camera.viewport(f64(width), f64(height)) >>>
image := images.load_png("assets/player.png") >>>
$atlas := image_render.upload_image_2d(&renderer, &image, false) >>>
clip := sprite_anim.new_atlas_animation(4, 1, 0, 4, 8.0, true) >>>
$animator := sprite_anim.new_sprite_animator(clip) >>>
```

在固定更新中调用 `animator.advance(delta_seconds)`，绘制前将 `animator.region()` 赋给
`Sprite2D.region`。`renderer.begin()` 后使用 `renderer.clip_rect(viewport)` 限制世界绘制，
随后用 `view` 录制场景。需要在黑边区域绘制其他内容时调用 `renderer.reset_clip()`。
每次 `begin()` 自动重置裁剪；传入的小数裁剪边界向外取整到完整像素。

`camera.position` 是视口中心对应的世界位置，`zoom` 越大物体越大，角度使用弧度。
`screen_to_world` 和 `world_to_screen` 的屏幕单位与输出尺寸一致。
黑边中的点也会映射到世界坐标；拾取前用 `viewport.contains(point)` 排除它们。

图集帧号为从零开始的绝对行优先索引。动画暂停不累计时间；`play()` 在完成后从头播放，
`seek_frame()` 重设帧内时间但保持播放/暂停状态。非循环片段的最后一帧显示一个完整帧间隔，
随后 `advance().finished` 只触发一次；`is_finished()` 保留完成状态。
单次 `advance` 的时间范围为 0...3600 秒，跳过大量帧通过算术处理，不逐帧循环。

核心对象由调用方在同一线程更新。GPU 对象的创建、事件、绘制、关闭和析构必须在应用主线程。
2D/3D 窗口共用标准事件入口：每轮调用一次 `window.pump()`，再按窗口 `poll()`。`InputMap.begin_frame()` 在事件处理前调用；
边沿以渲染帧为单位，跨多个物理步的一次性动作须由游戏消费一次。

`PackedScene` 是内存节点资源，复制节点类型、局部变换、公共属性和相机镜头。文档的来源与表面声明由 `integration/scene_render` 独立管理，GPU 句柄与脚本执行状态留在运行实例中。
`Canvas2D` 按场景先序录制颜色节点；纹理精灵用 `Sprite2D.record` 录入共享纹理批次。
批次按提交顺序绘制，跨纹理的透明对象需要调用者按需要拆分批次。
回读和截图须在 `submit` 之后、`present` 之前调用，会使 GPU 与 CPU 同步。

容量：每树最多 65,536 节点，单个场景资源最多 4,096 节点；最多 128 个动作 / 512 个键；
每帧最多 393,216 顶点。纹理单边最多 4,096、单纹理最多 4,194,304 像素，
每 renderer 的用户 RGBA 纹理总预算 64 MiB；2D 每设备最多 1,024 张，3D 每设备最多 512 张（计入完整 mip 链）。
CPU 图片与输入字节在当前 SDK 中使用整数数组，CPU 内存不等于压缩文件大小，也不计入这个 GPU 预算。
PNG 输入文件最多 32 MiB，先检查签名和 IHDR 尺寸，再从不可变字节副本解码；
文件、尺寸、解码或 GPU 上传失败都会抛错。解码表面和文件副本不会在返回后保留。
## 本机验收

按 Xu 项目约定，`tests/` 与生成物保留本机且被 Git 忽略。
本机可运行 `make test`（变换、节点、场景实例、输入、时钟、连续碰撞、相机和动画）和
`make xacp-test`（XACP 协议独立集成测试）与
`make gpu-smoke`（2D GPU 绘制、PNG、图集、透明采样、裁剪，以及 3D 上传、GPU MVP、深度顺序、
逐帧深度清空、近面/背后裁剪、回读、帧状态和生命周期）。`make test` 同时运行 3D 数学和网格验证，以及未初始化视频/GPU 的 PNG 解码检查。
2D/3D 服务分别在不提供 nexus 原生归档、场景、脚本和适配源码的临时目录中编译并完成 Metal 像素回读；
设备和纹理经 12 次窗口自动释放、1,080 张纹理的拥有数组释放检查，验证自动析构释放资源。
音频另覆盖无 SDL 的 WAV/混音/流式隔离构建、48 MB 稀疏文件首尾读取、100 次缓冲回绕与随机定位、欠载/EOF/错误恢复、淡化/交叉淡化、定位不改变共享输出队列、
设备独立构建、16 个坏 WAV、播放代次、总线/循环/重采样、节点空间参数，
以及音频/GPU 同进程关闭任意一个子系统后另一个继续工作。`make audio-test` 可单独运行音频检查。
另覆盖 3D/混合层级、保持世界变换换父节点、组件池复用、混合 PackedScene、相机支架、
场景隐藏/删除、过期资源句柄拒绝和网格引用所有权。GLB 验收覆盖不同索引/颜色/UV 编码、场景与变换、
64 个几何异常与 33 个材质 profile 异常拒绝、共享 GPU 实例、源哈希匹配、整批绑定预检，以及强制容量失败后的上传回滚。
材质 GPU 检查还覆盖五槽已知像素、MR 不误用 R、独立 AO、颜色空间/采样器去重、单/双面与模型/相机镜像，
以及 PNG 损坏、累计解码/GPU 预算和中途网格耗尽后的资源恢复；批量绑定失败保留旧表面，替换可修复旧的陈旧材质。
节点文件另覆盖 70 项异常输入、f64 极值/次正规数/负零、先序/深度/同级命名、4,096 节点实例化、
独立实例/ready/代次、目标树不变、旧文件保留与临时文件清理、无 SDL 初始化的跨进程保存重载。
纯格式、节点场景适配和脚本恢复的隔离构建均无需原生归档；音频场景只链接音频设备归档。
资源场景另覆盖 54 项异常声明、4,096 表面、ID 生成、来源/表面共享、固定哈希、32 MiB 累计来源预算、
全部模型回收、跨设备/关闭拒绝、原子批量绑定与保留元数据的保存/重开。
单独运行 3D GPU 检查可使用 `make gpu3d-smoke`。
脚本验收包括 59 个错误源码/元数据不覆盖有效产物、非法字节码及非当前格式拒绝、零值对象拒绝、
100 轮状态保留重载、字段/信号改名/重排/增删、失败回调无部分状态或事件提交、
事件/连接容量、4,096 条投递边界、函数范围与寄存器隔离、脚本处理函数及 attachment generation，
以及 100 轮有界反馈派发、暂停和节点删除。
`make script-live-smoke` 在真实 GPU 进程运行中修改源码：语法错误保持旧行为、修复后切换速度、
发送端速度 180→360、接收端倍率 30→60 与处理函数改名均能保留状态和连接，
并拒绝/恢复损坏产物，完成 300 帧 / 300 次发送回调 / 300 次接收回调 / 300 条信号投递。
这些目标需要本机测试目录；源码消费者可以运行上面的 `make check` / `make smoke`。
使用普通 Xu 程序执行回归；纯 Xu 与设备链接分别验收，使用同一个修复版 SDK。

Linux / Windows 尚未完成构建、窗口输入与真实 GPU 运行验证；本版不声明这两个系统验收通过。
