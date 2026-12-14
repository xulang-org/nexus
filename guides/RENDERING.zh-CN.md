# Nexus 2D / 2.5D / 3D 渲染与 GPU 标准库指南

> 返回总览：[README.md](../README.md)

## GPU 后端

2D 必须通过标准库成功创建 Window、Device、Surface、着色器、管线和离屏颜色目标；3D 通过标准库创建设备、着色器、管线与颜色/深度目标。
没有软件渲染回退。默认自动选择，也可明确指定后端；指定不可用后端时抛错。

| 后端 | 预期系统 | 当前验收 |
| --- | --- | --- |
| Metal | macOS / iOS | macOS arm64 与 iPhone 8 (iOS 16.7.16) Metal 2D/3D、HUD 叠加、像素回读和资源回收通过 |
| Vulkan | Android / Linux / Windows | Sony XQ-BE72 (Android 13) Vulkan 2D/3D + HUD 实机呈现与事件/Back 暂停通过；Linux/Windows 路径已接入 |
| D3D12 | Windows | SDL GPU 路径已接入；尚未在对应系统运行验收 |

后端来自 [SDL GPU](https://wiki.libsdl.org/SDL3/CategoryGPU)。设备选择方式见
[SDL_CreateGPUDevice](https://wiki.libsdl.org/SDL3/SDL_CreateGPUDevice)。
当前渲染功能包括彩色三角形、带仿射变换的四边形、RGBA GPU 纹理、纹理图集区域、
PNG 文件上传、最近邻/线性采样、透明混合、GPU 裁剪、有序批次提交、垂直同步和显式像素回读 / PNG 截图。
2D 顶点变换在 Xu 侧完成；光栅化、纹理采样和混合在 GPU 执行。
3D 顶点由 GPU 着色器应用 MVP，使用持久顶点/索引缓冲、RGBA8 颜色目标和 D32 Reverse-Z 深度测试。
2D/3D 均由离线工具按指定后端准备 MSL（Metal）、SPIR-V（Vulkan）或 DXIL（D3D12）。
源码位于 `rendering/two_d/shaders` 和 `rendering/three_d/shaders`；目标工具链与真实 GPU 运行须分别验收。
## 2.5D 示例

```sh
make demo-isometric-2d
make demo-hd2d
make 25d-core-test 25d-gpu-test
```

- 等距瓦片示例用 WASD 移动，左键给指针下的地面格着色，Esc 退出。角色碰到柱子的菱形地面轮廓时会沿边滑动。瓦片按地面锚点参与 Y 排序，抬高瓦片只改变绘制位置。前景柱按深度遮挡角色，背景随相机视差滚动。
- HD-2D 示例用 WASD 移动，C 切换正交和透视相机，Esc 退出。`Sprite3D` 支持固定平面、绕 Y 轴和随相机三种朝向，以及图集帧、翻转、光照和透明裁切。方向光的级联阴影按精灵的裁切轮廓投到 3D 场景。

两个示例均支持 `--scene`、`--save`、`--frames` 和 `--capture`。保存位置须在图集所在目录或其上级，使资源路径仍在该位置之下。下例复制场景和资源后保存，再用新进程加载存档。

```sh
make hd2d-scene
mkdir -p build/hd2d-assets
cp examples/hd2d_scene/assets/* build/hd2d-assets/
./build/hd2d-scene --scene build/hd2d-assets/world.xuscene --frames 12 --save build/hd2d-assets/saved.xuscene
./build/hd2d-scene --scene build/hd2d-assets/saved.xuscene --camera CameraPersp --frames 1 --capture build/hd2d.png
```

场景 v8 的 `tilemaps_2d[].solid_tiles` 列出每层可阻挡角色的图集编号。`physics2d.new_tilemap_collider_2d` 根据瓦片层及其世界变换创建静态碰撞数据。移动传入世界坐标、世界位移和沿网格两轴以单元格为单位的角色半尺寸。碰撞最多检查 4,096 个候选实心格，起点已重叠时返回错误。地图内容、碰撞标记或瓦片层变换更改后，重新创建碰撞数据。等距示例使用一个静态碰撞层，留空的单元格可通行。

核心回归检查三种布局的拾取、深度、视差与碰撞，包括大步长防穿透和沿边滑动。GPU 回归另外覆盖跨图集遮挡、相机切换、动画与阴影，并对比等距示例存档前后的移动路径。2.5D 的 GPU 回归已在 macOS Metal 运行。

### 瓦片绘制

```sh
make demo-tilemap-editor
make isometric-2d
./build/isometric-2d --scene build/isometric-edit/world.xuscene
```

独立的 Xu 桌面瓦片编辑器打开已有 `.xuscene`。左侧选层，右侧选图集瓦片，左键或拖动绘制。Erase 橡皮擦清除单元格。滚轮缩放，右键拖动平移，F 居中适配。每次笔划可用 Cmd/Ctrl+Z 撤销，按住 Shift 重做，Cmd/Ctrl+S 保存。示例入口编辑 `build/isometric-edit` 下的副本。

编辑器逐层显示瓦片，保存时保留碰撞编号、高度、色调和其它场景附件。`make tilemap-editor-test` 在原生窗口中验证笔刷、橡皮擦、撤销重做和保存重载，再用等距运行时加载编辑结果。两张截图位于 `build/tilemap-editor-check/`。

### Phone 等距场景

```sh
python3 tools/build_phone.py --example isometric_2d --target android-arm64 \
  --sdl-source /path/to/SDL-3.4.14 --output build/isometric-phone \
  --bundle-id org.xulang.nexus.isometric
./build/isometric-phone/build.sh
```

加上 `--scene build/isometric-edit/world.xuscene` 可打包编辑后的场景。构建器校对 PNG 图集哈希，并保留 `.xuscene` 中的相对图集路径。改用 `--target ios-arm64` 生成 iOS 工程。`make phone-isometric-test` 从独立目录读取打包结构并验证竖屏控件、瓦片碰撞和存档。桌面可通过 `./build/isometric-2d --touch` 检查竖屏布局。

应用退出时保存角色位置、镜头位置和暂停状态。Android 重建 Activity 后从同一场景的私有存档继续。场景更换或存档位置与实心瓦片重叠时，使用场景的初始状态。

### 等距两图项目

`examples/isometric_2d/project.json` 注册两张地图和共用图集。先把项目复制到可写目录，再从项目清单打开要改的场景。

```sh
make tilemap-editor isometric-2d project-validator
mkdir -p build/isometric-campaign/assets
cp -n examples/isometric_2d/project.json build/isometric-campaign/
cp -n examples/isometric_2d/assets/* build/isometric-campaign/assets/
./build/nexus-tilemap-editor --project build/isometric-campaign/project.json world.xuscene
```

第一张地图的青色菱形是出口。点击 **Move Exit**，再点击地图上的落点。移动出口和画瓦片共用撤销与重做历史。保存后重新发布，并从发布结果运行。

```sh
make project-cli project-validator
./build/nexus-project build build/isometric-campaign/project.json --output build/isometric-published --validator build/nexus-project-validate
./build/isometric-2d --campaign --scene "$(./build/nexus-project scene world.xuscene --output build/isometric-published)" \
  --data build/isometric-campaign-save.json
```

角色走到 `Exit_grove` 节点附近会进入同一项目中的 `grove.xuscene`，以目标地图的角色和镜头初始位置开始。其他出口使用根节点下的 `Exit_<目标场景名去掉扩展名>` 型 Node2D。新地图出帧后原子写入关卡、角色和镜头存档。移动期间定期保存，松手或暂停时提交当次进度。`make isometric-campaign-test` 验证编辑出口、发布、过图，以及结束进程后恢复第二张地图。

用同一份项目清单导出 Android。改用 `--target ios-arm64` 和独立输出目录可生成 iOS 工程。

```sh
python3 tools/build_phone.py --example isometric_2d --project build/isometric-campaign/project.json \
  --target android-arm64 --sdl-source /path/to/SDL-3.4.14 --output build/isometric-campaign-android \
  --bundle-id org.xulang.nexus.isometric.campaign
./build/isometric-campaign-android/build.sh
```

`--entry` 可选择项目中的入口场景，默认 `world.xuscene`。导出校验出口目的地并将多个关卡的共用图集打包一次。

### Phone HD-2D 场景

```sh
python3 tools/build_phone.py --example hd2d_scene --target android-arm64 \
  --sdl-source /path/to/SDL-3.4.14 --output build/hd2d-phone \
  --bundle-id org.xulang.nexus.hd2d
./build/hd2d-phone/build.sh
```

改用 `--target ios-arm64` 可生成 iOS 工程。`--scene` 可指定包含 `sprites_3d` 和可选 `lights` 的场景。移动版使用原来的图集、裁切和光照数据，并在呈现时应用分辨率上限。运行 `make phone-hd2d-test` 可复测打包资源加载、两指操作、分辨率上限和透明裁切阴影。桌面运行 `./build/hd2d-scene --touch` 可预览 Phone 布局。

应用退出时写入私有存档。Android 因应用语言等配置变更重建 Activity 时，会从存档恢复角色位置、朝向、镜头和暂停状态。打包独立场景时可使用不同的 `--bundle-id`，让各自的存档保存在独立沙盒。
## 2D 分层接口

2D 服务使用 `rendering/two_d.Renderer2D` / `Texture2D`，CPU 批次使用 `resources/canvas.Batch2D`。 `clear()` 只清空逻辑顶点数并复用已分配容量；后续录制覆盖有效前缀，读取与绘制都受逻辑顶点数限制。
场景画布/精灵位于 `integration/rendering/two_d`，只录制 CPU 数据，可无 GPU 或原生归档运行。
PNG 先解码为 `resources/image` 数据，再显式上传；窗口与 GPU 服务不读取资源文件。

```xu
ren #"github.com/xulang-org/nexus/rendering/two_d"
canvas #"github.com/xulang-org/nexus/resources/canvas"
shaders #"github.com/xulang-org/nexus/assets/shaders/two_d"
images #"github.com/xulang-org/nexus/assets/image"
image_render #"github.com/xulang-org/nexus/integration/image_render/two_d"
#gpu
colors #"github.com/xulang-org/nexus/foundation/color"
fm #"github.com/xulang-org/nexus/foundation/math"

image := images.load_png("examples/arena/assets/player.png") >>>
program := shaders.load_canvas("build/canvas-shaders") >>>
$renderer := ren.open_2d("My 2D Game", 960, 640, gpu.AUTO, &program) >>>
$texture := image_render.upload_image_2d(&renderer, &image, false) >>>
$batch := canvas.new_batch()
white := colors.rgba8(255, 255, 255, 255) >>>
batch.quad_region(fm.rect2(64.0, 64.0, 64.0, 64.0), fm.identity(), white,
    fm.rect2(0.0, 0.0, 0.25, 1.0)) >>>
renderer.begin(colors.rgba8(12, 20, 34, 255) >>>) >>>
renderer.submit_texture(&batch, &texture) >>>
renderer.present() >>>
texture.close() >>>
renderer.close() >>>
```

同一 CPU 图片可上传到不同设备，每次上传同步复制数据并返回独立 GPU 资源。
PNG 的有界读取、尺寸检查和 CPU 解码先于上传，失败不留下部分 GPU 纹理；`decode_png(&raw)` 可复用内存快照。
SDL codec 到 RGBA8 的转换不附加材质色彩空间/伽马策略，不提供 ICC 色彩管理契约。
图片字段公开可编辑，上传适配器会重新校验尺寸、像素数量和值范围；它不是带 UID/缓存/异步驻留的完整资源管理器。

[`examples/two_d/main.xu`](../examples/two_d/main.xu) 展示平台事件、输入、PNG 图片、图集动画、场景画布/精灵和独立渲染服务的组合。
方向键移动，Space 暂停，Esc 退出；窗口缩放使用相机适配与裁剪。运行 `make demo2d`，或：

```sh
./build/two-d --backend metal --frames 120 --capture build/two-d.png
```

着色器由调用方显式提供；`open_2d` 不读文件或调用编译器。示例默认读取 `build/canvas-shaders`，可用 `--shaders DIR` 指定目录：

```sh
make canvas-shaders
python3 tools/canvas_shaders.py --backend metal --out-dir build/canvas-shaders
./build/two-d --shaders build/canvas-shaders --frames 120
```

Vulkan 产物需 glslangValidator，D3D12 产物需 DXC。实际设备验收目前仅 Metal。
每帧由应用调用一次标准 `window.pump()`，再按窗口调用 `renderer.poll()`；返回标准 `window/events.Event`，
动作使用 `integration/input.apply_window_input`，物理键直接使用标准 HID 常量。`renderer.window()` 返回标准窗口借用，可查询/缩放窗口或配置文本、指针输入。

服务维护可采样、可读回的 RGBA8 离屏目标，绘制后通过标准 Surface 呈现。
输出最多每边 16384、合计 16M 像素；每用户纹理最多每边 4096、4M 像素，每设备最多 1024 张用户纹理、64 MiB 逻辑纹理预算（不计内部目标与白纹理）。
每帧顶点最多 393216。几何在 CPU 保留 f64，提交时使用标准 `encoding/binary` 编码为 FLOAT2/UNORM8X4/FLOAT2。
读回在同一绘制版本内缓存，后续绘制使缓存失效；`capture` 使用已有标准 `image/png.encode_rgba_bytes` 对读回字节编码，跳过 image.RGBA 图像对象构造，不依赖 CPU 解码桥接。
缩放在下一次 `begin` 更新目标；最小化时保留最后正尺寸离屏目标，Surface 无图像属于正常跳帧。
关闭渲染器回收其设备、所有子资源和窗口，其他渲染器继续可用。
## 3D 绘制接口

```xu
shaders #"github.com/xulang-org/nexus/assets/shaders/three_d"
meshes #"github.com/xulang-org/nexus/resources/mesh"
fm #"github.com/xulang-org/nexus/foundation/math"
colors #"github.com/xulang-org/nexus/foundation/color"
#gpu
ren #"github.com/xulang-org/nexus/rendering/three_d"
nexus #"github.com/xulang-org/nexus/scene"

program := shaders.load_mesh("build/mesh-shaders") >>>
$device := ren.open_3d("My 3D Game", 960, 640, gpu.AUTO, &program) >>>
$data := meshes.new_mesh_data_3d()
red := colors.rgba8(255, 80, 64, 255) >>>
data.vertex(fm.vec3(-1.0, -1.0, 0.0), red) >>>
data.vertex(fm.vec3(1.0, -1.0, 0.0), red) >>>
data.vertex(fm.vec3(0.0, 1.0, 0.0), red) >>>
data.triangle(0, 1, 2) >>>
$mesh := device.upload(&data) >>>
camera := nexus.new_camera_3d()
view := camera.view_projection(1.5) >>>
device.begin(colors.rgba8(12, 20, 34, 255) >>>) >>>
device.draw(&mesh, view) >>>
device.present() >>>
mesh.close() >>>
device.close() >>>
```

`Vec3` / `Vec4` / `Mat4` 使用 f64；提交时明确转换为 IEEE binary32，列向量矩阵顺序为
`projection * view * model`。3D 世界使用右手系、+Y 向上、相机朝 -Z；角度为弧度。
透视投影深度范围为 0...1，近面为 1，远面为 0；深度清零并以 GREATER 比较。
着色器遵循 SDL 的统一裁剪空间，不额外翻转 Vulkan Y。
相机和投影约定独立放在 `camera3d.xu`，向量/矩阵代数位于独立的 `foundation/math` 包。

`Device3D` 独占窗口和交换链；当前不支持在同一窗口混用 `Renderer` 的 2D 通道。
`begin → draw → present` 定义一帧；首次 `read_pixel` / `capture` 会结束绘制并等待 GPU 回读，
此后同帧可继续回读和截图，随后 `present`，不能追加绘制。截图来自 GPU 颜色目标。
窗口尺寸变化时下一帧重建颜色/深度目标；最小化时由应用暂停绘制。
设备关闭会释放其全部网格，子资源随后关闭安全；陈旧或跨设备网格不可绘制。

上面的 `draw` / `demo3d` 保留无光照顶点色路径，双面绘制、单采样、SDR；带法线的材质路径见下文。
每网格最多 262,144 顶点 / 1,048,575 索引；设备网格预算 64 MiB，全局最多 512 网格、8 个 3D 设备。
每帧最多 16,384 次绘制；3D 目标单边最多 4,096、总计最多 4,194,304 像素。
提交标量须有限且绝对值不超过 1e9；浮点转 binary32 使用就近偶数舍入，并将零规范化为正零。

### 3D 场景与资源绑定

`new_scene_tree` 保持 2D 根节点；`new_scene_tree_3d` 创建 3D 根节点。
公共节点只管理身份、层级、可见性与生命周期，2D/3D 变换各有可回收的组件池。
`add_child`、`add_child_3d`、`add_group` 分别创建 2D、3D 和无变换的普通分组。
`node_info` 读取公共信息；`node` / `node_3d` 读取对应维度的快照，维度不符会报错。

已有 `device` 与 `mesh` 时，场景层的关键调用如下；完整主循环见
[`examples/three_d/main.xu`](../examples/three_d/main.xu)。

```xu
fm #"github.com/xulang-org/nexus/foundation/math"
colors #"github.com/xulang-org/nexus/foundation/color"
scene_render #"github.com/xulang-org/nexus/integration/rendering/three_d"
nexus #"github.com/xulang-org/nexus/scene"

$tree := nexus.new_scene_tree_3d("World", 64) >>>
root := tree.root()
pivot := tree.add_child_3d(root, "Pivot") >>>
object := tree.add_child_3d(pivot, "Object") >>>
tree.set_transform_3d(pivot, fm.rotation_y(0.5)) >>>
camera_node := tree.add_child_3d(root, "Camera") >>>
tree.set_position_3d(camera_node, fm.vec3(0.0, 0.0, 5.0)) >>>
camera := nexus.new_camera_node_3d(&tree, camera_node) >>>
$scene := scene_render.new_scene_3d(&device) >>>
scene.attach_mesh(&tree, object, &mesh) >>>
view := camera.view_projection(&tree, 1.5) >>>
device.begin(colors.rgba8(12, 20, 34, 255) >>>) >>>
draws := scene.draw($&device, &tree, view) >>>
device.present() >>>
```

普通分组传递同一维度的祖先变换；遇到另一维度的节点时，变换继承从该边界重新开始。
例如 3D 节点下的 2D 节点使用自身的 2D 空间；可见性、暂停和删除仍沿完整公共层级传播。
2D/3D 同树不意味着已支持同窗口合成，当前两个 GPU 绘制通道仍使用独立窗口。

`set_transform_3d` 只接受有限仿射矩阵；投影矩阵属于相机。`Mat4.affine_inverse` 支持非均匀/负缩放与剪切，
归一化行列式绝对值 ≤ 1e-12、非仿射矩阵或结果溢出会报错。
`reparent(..., true)` 可在 2D/3D 节点换父节点时保留世界变换，失败前不修改层级。
普通分组没有本地变换，不能使用 `keep_global=true`；需要保留其后代世界姿态时使用对应维度的空间节点。

`CameraNode3D` 将投影参数绑定到一个现存 Node3D，其视矩阵为节点完整世界仿射矩阵的逆；
父级缩放也会影响观察。奇异、已删除或排队删除的相机节点会报错。
暂停控制游戏更新，场景仍绘制；示例中相机支架设为 `PROCESS_ALWAYS`，暂停后仍可环绕观察。

`Scene3D` 在场景先序中绘制绑定的可见网格，返回实例数和三角形数。
绑定为非拥有引用，须始终配合同一棵树使用；绑定保存完整节点 ID，GPU 句柄也包含复用代次，过期句柄会被拒绝。
`attach_mesh` 为同节点替换绑定，`detach_mesh` 不关闭网格；隐藏或排队删除的节点不产生绘制。
场景绘制自动执行保守视锥剔除；返回的 `instances/triangles` 只计已提交网格，`culled_instances/culled_triangles` 计本次被视锥排除的可见绑定，不包含隐藏或待删除节点。
节点槽复用不会自动继承旧绑定；`prune(tree)` 清除已删除/排队删除节点的引用，返回移除数。
每场景最多保留 65,536 个绑定；关闭一个仍由可见节点引用的网格后继续绘制会明确报错。
当前对象 ID 仍限定于所属树，尚未实现跨世界或磁盘持久化身份。

`PackedScene` 已可复制并实例化混合的 2D、3D 和普通分组节点，其局部变换与实例状态相互独立；
节点文件的保存与重载见下文。
它仍是内存快照；相机投影附件、网格绑定、脚本和 GPU 资源由调用方单独配置。
## 3D 直接光材质

```sh
make demo-materials
```

[`examples/materials`](../examples/materials/main.xu) 使用同一份球体网格绘制 15 个场景实例。
三行金属度为 0 / 0.5 / 1，每行从左到右粗糙度由 0.1 增至 1；光照方向随时间变化。
方向键环绕相机，Space 暂停光照变化，Esc 退出。所有高光和明暗均在 GPU 中按法线计算。

`MeshData3D.vertex_lit(position, color, normal)` 接受非零有限法线并归一化，颜色要求不透明。
`vertex` 仍构造无光照顶点；只有所有顶点均有有效法线的网格才能绑定材质。
`sphere_mesh_3d` 生成朝外 CCW 绕序、带法线和接缝 UV 的索引球体，细分上限为 128 segments / 64 rings，并省略极点退化三角形。
GLB 几何上传器 `upload` 会保留 NORMAL / TEXCOORD_0，缺少 NORMAL 的 primitive 继续使用无光照路径；
材质入口 `upload_model` 要求每个 primitive 已有 NORMAL，法线贴图还要求显式切线。

```xu
light_data #"github.com/xulang-org/nexus/resources/lighting"
fm #"github.com/xulang-org/nexus/foundation/math"
ren #"github.com/xulang-org/nexus/rendering/three_d"

material := ren.material_3d(fm.vec3(0.5, 0.15, 0.05), 0.0, 0.4, fm.vec3(0.0, 0.0, 0.0)) >>>
source := light_data.directional(fm.vec3(0.5, 1.0, 1.0), fm.vec3(4.0, 4.0, 4.0)) >>>
lighting := light_data.environment(fm.vec3(0.03, 0.03, 0.03), camera_position, 1.0, [source]) >>>
scene.set_material(&tree, object, material) >>>
device.begin(background) >>>
scene.draw_lit($&device, &tree, view_projection, &lighting) >>>
device.present() >>>
```

材质的 base 为线性 RGB 0...1、metallic 为 0...1、roughness 为 0.045...1、emission 为线性 RGB 0...16。
光照方向是世界空间中的表面指向光源向量；radiance 为线性 RGB 0...64、diffuse ambient 为 0...1、exposure 为 0.01...16。
不是从 8 位 sRGB 自动解码的颜色接口；调用者须按线性颜色提供参数。
算法使用 GGX 分布、Smith 相关可见性、Schlick Fresnel 与漫反射，公式背景见 [Filament 技术说明](https://google.github.io/filament/main/filament.html)。
法线用模型矩阵的逆转置变换，非均匀/负缩放与剪切沿用世界仿射矩阵；奇异矩阵拒绝绘制。
直接光、简单漫反射环境项与自发光先在线性空间组合，再做曝光、Reinhard 色调映射和 sRGB 编码写入 RGBA8。
当前是不透明直接光路径，支持方向光/点光/聚光及单双面策略；已有方向光、聚光灯与点光源阴影，没有 IBL/环境反射、透明排序或 HDR 中间目标。

`Device3D.draw_material` 支持单网格绘制；`Scene3D.set_material` 按节点保存材质值，网格仍为非拥有绑定。
`draw_lit` 绘制有材质节点并允许同时绘制无光照网格；有材质绑定的场景调用无光照 `draw` 会明确报错。
`clear_material` 恢复无光照路径，`detach_mesh` / `prune` 同时清理材质。
替换已有材质节点的网格时，法线与纹理 UV 要求均参与只读预检；GLB 批量绑定在失败前不会部分写入场景。
关闭网格或设备后的 generation 检查仍生效。

MSL、GLSL、HLSL 使用同一份 `lighting.inc` 算法，平台绑定按 [SDL GPU shader 规则](https://wiki.libsdl.org/SDL3/SDL_CreateGPUShader) 编写。
材质验证、网格、法线归一化、场景和矩阵打包在 Xu 中；GPU 着色代码尚未使用 Xu 编译目标。
本次仅 Metal 真机运行通过，GLSL/DXIL 工具链与对应 GPU 仍待验收。
## 3D 基础颜色纹理

```sh
make demo-textures3d
# 有界运行与截图：
./build/textures3d --frames 120 --capture build/textures3d.png
```

[`examples/textures3d`](../examples/textures3d/main.xu) 从原创 PNG 加载 CPU 图片，向独立 3D 设备上传并绘制三个旋转球体。
从左到右比较 sRGB 最近邻、sRGB 线性过滤、线性数据过滤；同一张颜色图片按线性数据解释会明显变亮。
方向键环绕相机，Space 暂停旋转，Esc 退出。最后一项展示显式颜色空间选择的差别，普通颜色 PNG 应使用 sRGB。

```xu
images #"github.com/xulang-org/nexus/assets/image"
image_render #"github.com/xulang-org/nexus/integration/image_render/three_d"

image := images.load_png("base-color.png") >>>
// 参数依次为：sRGB、线性过滤、重复寻址；这里使用 sRGB + linear + repeat。
$texture := image_render.upload_image_3d(&device, &image, true, true, true) >>>
textured := material.with_base_texture(&texture) >>>
scene.set_material(&tree, object, textured) >>>
// texture 保持存活直到使用该材质的绘制结束；without_base_texture() 返回移除贴图的材质副本。
```

`Texture3D` 是 **3D 设备上的二维采样图像**，并非体积纹理；它拥有独立 GPU 图像和采样器。
底层 `Device3D.texture_rgba(width, height, &pixels, srgb, linear, repeat)` 接受内存 RGBA8；
图片加载仍由 assets/image 负责，integration/image_render 上传，rendering 不引入文件或场景依赖。
上传同步复制 CPU 数据，可立即修改或释放输入数组；GPU 上传与随后绘制按设备命令顺序执行。

`vertex_lit_uv(position, color, normal, uv)` 提供带法线/UV 的顶点；`vertex_uv` 只提供 UV，仍用于无光照绘制。
UV (0,0) 对应图片首行左端，(1,1) 对应末行右端；允许有限的 ±1,000,000 坐标以支持 repeat。
原 `vertex` / `vertex_lit` 明确标记为无 UV，贴图材质要求每个顶点都有法线和 UV，缺失时拒绝绑定或绘制。
CPU 顶点为 `resources/mesh.Vertex3D`：f64 向量/UV、RGBA8 和属性存在标志。`Device3D.upload` 校验并通过标准 `encoding/binary` 编码为 position3、color4、normal3、UV2、tangent4，共 16 个 float / 64 字节；索引为 uint32。没有 nexus 的顶点 word-span ABI。

| 项目 | 当前约定 |
| --- | --- |
| 颜色空间 | `srgb=true` 使用 GPU sRGB 图像格式，RGB 在过滤前解码；false 使用 UNORM 线性数据。无需修改 CPU 像素 |
| 基础颜色 | 在线性空间将采样 RGB × 材质 base × 顶点 RGB 后参与现有光照、曝光和输出编码；原有参数/顶点 RGB 仍为线性 |
| 过滤/寻址 | 便捷接口提供最近邻/双线性、U/V 同步寻址、一级 mip；显式采样描述支持独立 min/mag、U/V 与 mip 层级过滤，见下节 |
| Alpha | 当前仍为不透明材质，忽略图片 alpha；不提供裁剪/透明混合模式 |
| 预算 | 单边 ≤4096、每张基础层 ≤4,194,304 像素；每设备全部 RGBA8 mip 层 texel 数据总计 ≤64 MiB，与网格/渲染目标分开；全局 ≤512 张活动 3D 纹理 |
| 生命周期 | 材质保存非拥有的 owner/generation 引用；close、析构或设备关闭后失效；复用槽位不会使旧材质采到新图片 |
| 上传时机 | active frame 外；成功绑定材质或提交绘制时检查 owner、generation、法线与 UV；失败不替换已有场景绑定 |

每次绘制均显式绑定图像/采样器；无贴图材质与无光照路径使用设备私有白色图像，避免同帧状态残留。
设备关闭统一释放子资源，显式 close 幂等；资源失效由使用者处理，不会自动延长 GPU 资源寿命。
PNG 解码不建立 ICC 色彩管理契约，sRGB/线性由调用方显式指定。
当前 Metal 上传使用紧密行距，其他后端采用 256 字节对齐；这是对 [SDL 3.4.14 Metal 上传实现](https://github.com/libsdl-org/SDL/blob/release-3.4.14/src/gpu/metal/SDL_gpu_metal.m#L1669) 的适配。

Metal 像素验收覆盖已知 sRGB/线性结果、过滤前解码、2×2 四角/7×3 非对齐行距、U/V 重复与边缘钳制、
GLB UV 上传、缺失/混合 UV、同帧材质切换、过期与跨设备引用，以及 64 MiB / 512 张限额释放恢复。
GLSL/HLSL 绑定与源码同步更新，但 Vulkan/D3D12 尚无本轮构建和真机验收；glTF MikkTSpace 切线生成、各向异性/LOD bias、自定义 mip 链、压缩纹理、完整 glTF 材质兼容与纹理热替换仍待实施。

### Mipmap 与独立采样配置

```sh
make demo-mipmaps3d
# 自动移动相机，执行 120 帧并截图：
./build/mipmaps3d --frames 120 --capture build/mipmaps3d.png
```

[`examples/mipmaps3d`](../examples/mipmaps3d/main.xu) 用同一张 Xu 生成的棋盘图片和网格绘制三条延伸到远处的地面。
从左到右为无 mip、最近层级、三线性过滤；近处保留棋盘，远处 mip 过滤抑制明显的走样和相机移动时的闪烁。
Up/Down 调整相机距离，Space 暂停自动移动，Esc 退出。示例采用相同 sRGB 数据、双线性 texel 过滤和环境亮度，比较的是 mip 策略。
各向异性过滤尚未实现，倾斜表面仍可能过度模糊。

```xu
sampling := ren.TextureSampling3D{
    min_linear: true, mag_linear: true,
    repeat_u: true, repeat_v: false,
    mip_filter: ren.MIP_LINEAR,
}
$texture := image_render.upload_image_3d_sampled(&device, &image, true, sampling) >>>
// 也可使用 device.texture_rgba_sampled(width, height, &pixels, srgb, sampling)。
levels := texture.mip_levels() >>>
texel_bytes := texture.storage_bytes() >>>
```

`TextureSampling3D` 只描述上传时的采样策略，不是单独的 GPU 资源所有者；纹理继续拥有图像和采样器。
min_linear / mag_linear 分别控制缩小和放大的 texel 过滤，repeat_u / repeat_v 分别控制两轴寻址。
`MIP_NONE` 只分配基础层；`MIP_NEAREST` 生成完整 mip 链并选最近层级；`MIP_LINEAR` 在相邻层级间线性插值。
`min_linear=true` 与 `MIP_LINEAR` 组合为三线性缩小过滤；层级间过滤与层内 texel 过滤是独立选项。
默认零值为单层、最近邻、两轴 clamp-to-edge；无效 mip_filter 拒绝上传。便捷 `texture_rgba` / `upload_image_3d` 的行为保持单层。

mip 链由 GPU 在上传基础层后生成，命令在 copy/render pass 之外提交，遵守 [SDL mipmap 接口约定](https://wiki.libsdl.org/SDL3/SDL_GenerateMipmapsForGPUTexture)。
层级逐轴向下取整减半并至少为 1，直到 1×1，最多 13 层；支持非 2 的幂尺寸和 1×N / N×1。
sRGB 图像在生成/过滤时按颜色空间处理；Metal 已用黑白 texel 的已知线性平均值回读验证。
奇数尺寸的边缘重采样权重由 GPU 后端决定，不提供严格的面积平均契约。

64 MiB 限额按所有已分配层的 `4 × width × height` 逐层相加计算，不能仅按基础层或粗略 4/3 估算。
例如 128×128 单层为 65,536 字节，8 层为 87,380 字节；1×4096 的 13 层为 32,764 字节。
`storage_bytes()` 返回此预算值，不包含驱动对齐/图像元数据、私有白色图像或渲染目标，不等于 GPU 实际驻留内存；
`mip_levels()` 返回实际分配层数，两者均验证 owner/generation，关闭后查询报错。关闭纹理恢复完整链预算。
没有 CPU mip 回退；设备不支持所需图像格式/用途、创建或提交失败均明确报错。

Metal 验收含层级 0.25 / 0.75 的最近层级与插值对照、sRGB mip 平均、独立 min/mag 和 U/V、NPOT/1D/1×1、
三张 2048×2048 完整链恰好剩余一个 texel 的预算边界，以及释放后重新分配。
单层纹理也保留独立 min/mag；sampler 的 LOD 上限不被固定为零，避免 Metal 在缩小时错误选用放大过滤器。
本轮不改变着色器 ABI，Vulkan/D3D12 仍待对应系统构建与真机验收。

### ORM 与自发光贴图

```sh
make demo-material-maps
./build/material-maps --frames 120 --capture build/material-maps.png
./build/material-maps --frames 120 --lights off --capture build/material-maps-dark.png
```

[`examples/material_maps`](../examples/material_maps/main.xu) 使用 Xu 生成的面板颜色、ORM 数据与灯条图像，
四个球体共享同一网格，按左上/右上/左下/右下分别展示基础颜色、基础颜色+ORM、自发光贴图、三槽组合。
方向键环绕相机，Space 切换外部光照，Esc 退出；关灯时下面两个球体仍显示灯条。
这里自发光只贡献自身表面的颜色，尚不照亮其他物体；没有 bloom、GI 或环境反射。

```xu
// CPU 图片和加载入口保持原有分层；ORM 用 srgb=false 上传。
$orm_texture := image_render.upload_image_3d_sampled(&device, &orm_image, false, sampling) >>>
$emission_texture := image_render.upload_image_3d_sampled(&device, &emission_image, true, sampling) >>>
color_material := material.with_base_texture(&base_texture) >>>
orm_material := color_material.with_orm_texture(&orm_texture, 1.0) >>>
mapped := orm_material.with_emission_texture(&emission_texture) >>>
scene.set_material(&tree, object, mapped) >>>
```

贴图计算在 GPU 线性空间内进行，数据通道约定参考 [glTF 材质规范](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#materials)。
当前三个槽均使用同一套 UV；各纹理保留独立颜色空间、过滤、mip 和寻址配置。

| 槽位 | 约定与计算 |
| --- | --- |
| 基础颜色 | `with_base_texture`；采样 RGB × 线性 base × 顶点 RGB，保留原有行为 |
| ORM | `with_orm_texture(texture, strength)`；R=环境遮蔽、G=粗糙度、B=金属度；必须为线性图像，sRGB 图像会被拒绝 |
| 粗糙度/金属度 | `max(0.045, material.roughness × G)` 与 `material.metallic × B`；贴图乘以原有材质参数 |
| 遮蔽 | 有限 strength 0...1；`1 + strength × (R - 1)` 只调制现有漫反射环境项，不影响方向光或自发光。strength=0 不会关闭 G/B 的作用 |
| 自发光 | `with_emission_texture`；采样 RGB × 线性 emission，不乘 base/顶点颜色；emission=0 时不发光 |
| 颜色空间 | 基础颜色/自发光通常按 sRGB 上传，也允许显式线性图像；ORM 只接受线性。`texture.is_srgb() >>>` 可查询实际资源格式，关闭后报错 |
| Alpha | 三个槽均忽略图片 alpha，输出仍不透明；没有新增透明/裁剪模式 |

`has_base_texture` / `has_orm_texture` / `has_emission_texture` 与 `has_textures` 查询绑定。
`without_*_texture()` 返回保留其他槽和材质参数的副本；移除自发光贴图后恢复常量 emission，移除 ORM 后恢复常量金属度/粗糙度；环境遮蔽仍可由独立 AO 槽提供。
这些方法不分配/持有 GPU 纹理；所有已绑定纹理须保持存活，三个槽均检查 owner/generation。
任一贴图都要求每个顶点具有法线和 UV，ORM/自发光可单独使用，不要求绑定基础颜色贴图。
`set_material` 和替换网格先完成只读预检；单次 draw 在编码 GPU 命令前验证所有贴图，失效、跨设备或错误格式均报错。

每次绘制显式绑定五个材质图像/采样器（包含法线和独立 AO 槽）以及第六个阴影槽，空槽使用设备私有白色图像；材质槽切换和无光照路径也遵守此约定。
片段 slot 0 是 64 字节材质参数：基础颜色/金属度、自发光/粗糙度、五槽掩码、遮蔽/法线强度、单双面和朝向。slot 1 是 1056 字节环境与光源参数，包含 ambient、相机/曝光及 16 个 64 字节光源描述；slot 2 是 416 字节通用阴影参数。
三种 shader 方言共用 `lighting.inc` 的通道/因子/遮蔽计算与 BRDF，资源有效性与 GPU 绑定由标准 `gpu` 校验，材质与颜色空间政策留在 Xu 渲染服务。
材质语义留在渲染服务；没有修改 Xu 标准库。

Metal 像素验收覆盖八种槽组合、G/B 因子与常量材质对照、粗糙度下限、遮蔽强度/直接光/自发光隔离、
自发光 sRGB/线性结果、忽略 alpha、三槽同帧切换、ORM/自发光 mip 采样、缺失/混合 UV，以及跨设备/关闭/复用后的拒绝。
独立 AO 与受限 GLB 材质导入见下文；程序网格切线生成已实现，glTF MikkTSpace 切线生成、其他 UV 集/变换、完整 glTF 兼容、IBL 仍待实施。
MSL 已在 Metal 实机运行；GLSL/HLSL 源码与绑定已同步，Vulkan/D3D12 的对应构建与真机验收仍待完成。

### 切线空间法线贴图

```sh
make demo-normal-maps
./build/normal-maps --frames 120 --capture build/normal-maps.png
```

[`examples/normal_maps`](../examples/normal_maps/main.xu) 使用相同球体几何与原创程序图片。
左上为原有光照，右上为法线强度 0.5，左下为强度 1.5；右下组合基础颜色/ORM/自发光/法线四槽并应用 X 轴负缩放。
明暗在 GPU 中随法线和观察方向计算，轮廓仍为原有球体；方向键环绕，Space 切换外部光照，Esc 退出。

```xu
// 切线 XYZ 为沿纹理 U 的方向，W 为手性 ±1；法线和切线在构建时归一化。
data.vertex_tangent(position, color, normal, uv, fm.vec4(tx, ty, tz, 1.0)) >>>
$normal_texture := image_render.upload_image_3d_sampled(&device, &normal_image, false, sampling) >>>
mapped := material.with_normal_texture(&normal_texture, 1.0) >>>
scene.set_material(&tree, object, mapped) >>>
```

`vertex_tangent` 要求不透明顶点色、有限非零法线/切线 XYZ、二者垂直、W 精确为 -1 或 +1；UV 预算沿用既有约定。
三角形三个切线顶点的 W 必须相同，混合手性会在写入索引前拒绝；UV 接缝与手性边界由作者拆分顶点。
原有 `vertex` / `vertex_lit` / `vertex_lit_uv` 保留，带 UV 不代表已有切线。
`sphere_mesh_3d` 生成与球体 UV 一致的解析切线，包括接缝和极点副本。

CPU 构建统一从 `meshes #"github.com/xulang-org/nexus/resources/mesh"` 导入，包含 `MeshData3D`、
`Vertex3D`、`new_mesh_data_3d` 和 `sphere_mesh_3d`。渲染包只拥有上传后的 `Mesh3D` 设备资源。
公开顶点和索引可编辑；`validate()` 检查数量/索引、有限坐标、单位法线/切线、UV/颜色和手性，上传前也会重新校验。

程序网格可显式调用 `mesh.generate_tangents() >>>`，无需手填切线：

```xu
meshes #"github.com/xulang-org/nexus/resources/mesh"

$source := meshes.new_mesh_data_3d()
// vertex_lit_uv(...) 填充每个顶点的 position / normal / UV，再添加 triangle(...)。
added_vertices := source.generate_tangents() >>>
$uploaded := device.upload(&source) >>>
```

算法按三角形 UV 梯度和顶点夹角加权，正交化到已有法线；按原顶点索引累积，不焊接独立 UV/法线接缝。
共享索引跨越相反手性时自动拆点并重建索引，返回新增顶点数；CPU 顶点上限 262144、索引上限 1048575。
退化几何/UV（归一化面积或条件量不大于 1e-12）、缺少法线/UV、无引用顶点、切线抵消、无效索引或拆点超预算均失败，保留完整原网格。
计算在 Xu 中使用 f64，上传时才编码 binary32；不创建 GPU 或调用原生几何算法。
这是程序网格的角度加权算法；glTF 缺失切线的默认算法建议为 [MikkTSpace](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#meshes-overview)。
当前 GLB 材质导入继续要求作者提供 TANGENT，避免改变已烘焙法线贴图的基底。

```sh
make mesh-core-test        # 仅复制数学和网格数据包，无渲染/平台/场景/原生归档
make demo-generated-tangents
./build/generated-tangents --frames 120 --capture build/generated-tangents.png
```

`examples/generated_tangents` 使用带解析法线的曲面网格；左侧显示几何法线，右侧使用自动切线和程序法线贴图。
GPU 回读以独立烘焙法线为参考，覆盖 X/Y 法线、0/1/2 强度、两种手性、自动拆点、镜像/非均匀/剪切变换及 1e±7 比例。

`with_normal_texture(texture, scale)` 要求线性图像及有限 scale 0...8；sRGB 输入拒绝绑定。
法线 RGB 解码为 `2×RGB-1`，+X 沿切线、+Y 沿带手性的副切线、+Z 沿几何法线，alpha 忽略。
scale 乘解码后的 X/Y，再归一化；scale=0 直接使用几何法线。零长度的过滤结果也回退到几何法线。
法线贴图由既有采样器/mip 系统过滤，照明前重新归一化；当前不做法线方差/高光抗锯齿补偿。
`has_normal_texture` 查询，`without_normal_texture()` 返回保留其他槽和参数的副本；前三槽的设置/移除同样保留法线槽和强度。

GPU 顶点阶段用模型矩阵变换切线和本地副切线参考，用逆转置变换法线；片段阶段重新正交化/归一化切线基。
副切线参考保留模型镜像与输入 W 的方向信息，因此非均匀/负缩放、旋转和剪切不依赖不稳定的直接浮点行列式求符号。
这些计算共用 `lighting.inc`，标准 GPU 后端只处理通用资源与命令；顶点编码、网格生成和材质规则均在 Xu。

法线槽为第四个图像/采样器，独立保留过滤、mip 和寻址配置；包含 AO 的所有五槽共享 TEXCOORD_0。
网格每个顶点都必须有法线、UV 和切线，即使 scale=0 也验证完整基底。
场景设置材质/换网格先只读预检，单次 draw 也检查线性格式、owner/generation 和完整切线；关闭/复用/跨设备引用均拒绝。
引擎 Shader 使用五个材质图像槽和一个阴影图像槽、192 字节矩阵 uniform、64 字节材质 uniform、1056 字节环境/光源 uniform 与 416 字节阴影 uniform；空槽绑定内部白纹理。材质引用不拥有纹理，标准 GPU 的类型化引用在场景预检和每次实际绑定时验证，关闭后不能继续使用；已录制命令保留资源直到完成。

受限 GLB 几何导入已支持显式 TANGENT：非 normalized float32 VEC4、数量匹配、单位 XYZ、垂直法线、W=±1，三角形手性一致。
本 profile 要求 TANGENT 同时具有 NORMAL 和 TEXCOORD_0；上传适配器完整保留切线与手性。
无切线的 GLB 不会自动生成；手动绑定或自动导入法线贴图都要求作者提供切线。
完整 glTF 材质/image/texture 导入、MikkTSpace 自动生成、其他 UV 集/变换、GPU 蒙皮、视差/位移、IBL 仍待实施。

Metal 像素验收把世界位置/期望法线独立烘焙到参考网格，对照 X/Y 扰动、scale 0/1/2、W ±1、
旋转/非均匀缩放/镜像/剪切和 1e±7 缩放；还覆盖全部 16 种槽组合、法线 mip、
GLB 正/镜像切线上传与整批绑定预检、混合/缺失基底、无效强度/格式、关闭/复用/跨设备引用。
Vulkan/D3D12 源码与绑定同步更新，仍需对应平台构建和真机验收。
## 多格式静态模型加载

| 输入 | 当前支持 | 明确限制 |
| --- | --- | --- |
| GLB 2.0 | 几何、节点层级、多个图元、不透明 PBR/PNG、受限 TRS 动画和 CPU 蒙皮 | 详细范围见下节；非完整动画系统，无外部 `.gltf` JSON |
| Wavefront OBJ | 位置、独立 UV/法线索引、负索引、三角形、凸平面四边形、UV 接缝 | 仅几何；不读取 MTL，不支持任意多边形、自由曲面、顶点颜色或隐式平滑法线生成 |
| ASCII STL | 单个 solid 的三角形 | 严格 facet/loop/vertex 语法；不支持多个 solid 或厂商颜色 |
| 二进制 STL | 80 字节不透明头、计数、50 字节三角形记录 | 文件长度必须完全匹配；属性字段必须为零，拒绝颜色扩展 |
| FBX、PLY、DAE、Blend、独立 glTF JSON | 尚未实现 | 加载入口明确拒绝扩展名；拒绝测试不代表格式已经支持 |

`formats/obj.decode(&raw)` 和 `formats/stl.decode(&raw)` 返回 `resources/mesh.MeshData3D`，不读文件，也不依赖场景、渲染、平台或原生模块。
`assets/mesh.load(path)` 以大小写无关的 `.obj` / `.stl` 扩展名分派，先检查扩展名，再通过单一文件描述符读取最多 16 MiB 的快照。
GLB 继续使用 `assets/gltf` 的层级/材质接口，没有压成单一网格而丢失语义。

```xu
mesh_files #"github.com/xulang-org/nexus/assets/mesh"

data := mesh_files.load("assets/model.obj") >>>
mesh := device.upload(&data) >>>
scene.attach_mesh(&tree, node, &mesh) >>>
// 调用方持有 mesh 的生命周期；场景仅保存弱引用。
```

OBJ 每个面角展开为独立顶点，保留 UV/法线接缝；`v/vt/vn`、`v//vn`、`v/vt` 和纯位置索引均可用，同一面必须使用一致属性集合。
索引只引用已经声明的元素。显式法线归一化，缺失时按面绕序生成平法线；平滑组必须有显式法线。`o/g` 标签合并到同一网格，不保留层级。
可选顶点齐次权重只接受 1，第三个 UV 分量只接受 0；非平面/凹/交叉四边形、退化或近共线面以及未知语句明确报错。
`mtllib/usemtl`、`call/csh` 不会被忽略或执行，不读取旁文件。

STL 先用计数与精确长度识别二进制布局；即使二进制头以 `solid` 开头也能正确加载。两种 STL 都检查输入法线有限性，并按顶点绕序重建平法线。
导入保持坐标、绕序和单位，不隐式转换坐标轴、焊接顶点、修复拓扑或生成切线；每个网格沿用最多 262,144 顶点、1,048,575 索引及位置 ±1e9 的资源预算。
文本另限制每行 64 KiB、最多 1,048,576 行，拒绝无效 UTF-8/NUL；所有解析失败均不返回部分网格。

```sh
make demo-models
./build/model-formats --model path/to/model.obj --frames 120 --capture build/model.png
./build/model-formats --model path/to/model.stl --backend metal
./build/model-formats --model path/to/model.glb
make mesh-format-core-test model-format-gpu-test
```

示例在 CPU 导入成功后才创建设备，以无光照白色几何检查形状和绕序；自动居中/适配相机只修改预览根节点，不改写导入数据。GLB 材质检查继续使用 `demo-glb-materials`。
窗口缩放更新投影比例，Esc 退出，`--shaders DIR` 指定离线着色器目录。

验收覆盖原创三角形、立方体和非对称四面体，各自导出 GLB/OBJ/ASCII STL/二进制 STL/`solid` 头二进制 STL。
三个优化级别在没有场景、GPU 和原生源码的隔离目录检查逐索引位置/单位法线、UV 接缝及错误输入；Metal 的 15 次 800×600 截图按模型逐像素一致。
43 个损坏文件、5 种不支持的扩展名和缺失文件均在创建设备前报错。独立 Trimesh 5.2.1 读取相同 15 个文件核对三角形数、边界和面积；它另外导出的 320 三角形模型也通过 Xu 四格式加载及真实 GPU PNG 一致性检查。
独立校验器仅安装在忽略的测试虚拟环境，不是产品依赖；Vulkan/D3D12 尚无本项真机证据。

OBJ 语义依据 [Wavefront 原始附录](https://raw.githubusercontent.com/mokiat/java-data-front/master/documents/OBJ%20Specification.txt)，STL 布局参考 [Apache Commons Geometry 实现](https://svn.apache.org/repos/infra/websites/production/commons/content/proper/commons-geometry/commons-geometry-io-euclidean/xref/org/apache/commons/geometry/io/euclidean/threed/stl/StlConstants.html)。上述范围是当前实现的子集。
格式语义和网格预算留在 nexus；UTF-8、文本数值、二进制浮点和文件基础能力复用 Xu 标准库，本项无需修改 Xu 编译器或标准库。
## GLB 静态几何导入

`formats/gltf` 负责纯 CPU 字节解码和格式数据描述；`assets/gltf` 负责读取文件和实例化场景，直接使用格式包的数据类型，`integration/gltf_render` 负责上传与绑定。格式包不依赖 SceneTree 或 GPU。
解析复用标准 `encoding/json`、`encoding/binary`、`os` 与 `crypto/sha256`。
IEEE 位转换复用标准 `math.float32_from_bits`，GLB/WAV 自行检查有限值及领域范围；脚本字面量复用 `math.float64_from_bits`，保留 VM 标量约束。原 `internal/float32` 与 `internal/float64` 已删除，四元数运算仍在引擎数学层。

```xu
assets #"github.com/xulang-org/nexus/assets/gltf"
glb #"github.com/xulang-org/nexus/integration/gltf_render"

asset := assets.load_glb_geometry("model.glb") >>>
root := tree.root()
instance := assets.instantiate(&asset, $&tree, root, "Model") >>>
$model := glb.upload_unlit(&device, &asset) >>>
model.bind($&scene, &tree, &instance) >>>
// 此后通过 scene.draw 绘制；model 保持存活直到这些绑定停止使用。
```

完整示例见 [`examples/glb_preview/main.xu`](../examples/glb_preview/main.xu)。
默认加载本仓库原创模型 `tower.glb`：2 个网格、3 个图元、8 个源节点，所选场景生成 11 个网格绑定 / 62 个三角形。
该模型通过本机 Khronos glTF Validator 2.0.0-dev.3.10 验证，0 错误、0 警告。
验证器只用于本机验收，运行/构建引擎不依赖 Node 或 npm。

`glb.upload_unlit` / `GlbUnlit3D` 提供无光照几何预览入口，`glb_preview` 示例仍采用无光照顶点色。
格式解析现已保留受限材质、image、texture、sampler 和 primitive 的材质索引；
`glb.upload_model` / `GlbModel3D` 将这些描述转为拥有网格/纹理的 PBR 模型，再用 `draw_lit` 绘制，详见下一节。
完整格式依据 [Khronos glTF 2.0 规范](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html)，当前实现限制如下：

| 项目 | 当前支持范围 |
| --- | --- |
| 容器 | GLB 2.0、glTF asset 2.0；第一个 JSON 块、第二个内嵌 BIN 块，未知尾部块按长度跳过 |
| 缓冲 | 单个内嵌 buffer；校验块长度、BIN 填充、bufferView/accessor 范围、stride、角色和对齐 |
| 图元 | TRIANGLES；可有多个网格/图元；索引为 u8/u16/u32 或省略索引；禁止 primitive restart 值 |
| 位置 | float32 VEC3，必须提供 min/max，以相对/绝对 1e-6 容差核对实际值 |
| 法线 | 可选 float32 VEC3，须为单位向量；可查询、上传，手工绑定材质时参与光照 |
| 切线 | 可选 TANGENT：float32 VEC4，单位 XYZ 和 W=±1；要求法线/UV，正交化为引擎基底；平行退化方向拒绝，不自动生成 MikkTSpace |
| UV | 可选 TEXCOORD_0：float32 或 normalized u8/u16 VEC2；保留并上传，可手动绑定基础颜色纹理 |
| 颜色 | 可选 COLOR_0：float32 或 normalized u8/u16 VEC3/VEC4，量化为 RGBA8；颜色范围 0...1，alpha 必须为 1；省略时为白色 |
| 节点 | TRS 或列主序矩阵；矩阵不可与 TRS 混用，须可分解为 TRS；四元数须近似单位长度 |
| 场景 | 验证全部节点构成无环、单父节点森林；导入默认场景，未声明默认场景时选择第 0 个 |
| 名称 | 原名称通过 `node_name` 保留；实例采用 `Node_N` / `Primitive_N` 名称，避免源名称中的路径字符和同级重名 |
| 动画/蒙皮 | TRS 关键帧、LINEAR/STEP/CUBICSPLINE、最短弧四元数插值、JOINTS_0/WEIGHTS_0 与逆绑定矩阵；使用下文显式姿态入口 |
| 明确拒绝 | 外部 buffer / 独立 .gltf、sparse / 无 bufferView accessor、morph、导入相机、超出下文范围的扩展和其他未支持属性 |

`decode_glb_geometry(&raw)` 可从已有字节字符串解码；`load_glb_geometry(path)` 有界读取，错误时不返回部分资产。
普通 `extras` 元数据不被解释为格式语义。当前不是完整 glTF 验证器，超出上述范围的文件会报错。

每文件最多 16 MiB、JSON 块 512 KiB、BIN 块 8 MiB / JSON 节点 32,768；最多 256 个网格、
1,024 个图元、1,024 个源节点、4,096 个 bufferView / accessor、64 个场景，节点深度最多 64。
解码后累计最多 262,144 顶点 / 1,048,575 索引；共享 accessor 跨图元展开时也计入累计预算。
位置和局部变换的绝对值上限为 1e9；非有限浮点数被拒绝。
实例化（含容器和图元子节点）最多 4,096 个节点，先在临时树构建，再复用 PackedScene 的原子容量/命名校验。
这些是数据规模上限，标准库当前以整数数组表示缓冲字节，CPU 峰值内存会高于文件体积。

`GlbInstance.source_node(i)` 返回源节点在当前树中的 ID，未被所选场景包含时返回 0。
每个网格图元拥有一个独立子节点，`primitive_node` / `primitive_index` 用来关联源图元。
`GlbUnlit3D` 拥有每个源图元的 GPU 网格，多实例共享资源；`bind` 会检查原文件 SHA-256、节点和设备，
先完整预检再写入场景绑定。整批上传失败会释放已上传的临时网格，模型析构/显式关闭会释放其全部网格。
GPU 上传同时受全局 512 活动网格和每设备 64 MiB 预算限制；也可用 `glb.upload_primitive` 单独上传一个图元。
当前预览采用双面、不透明顶点色绘制，材质导入入口另行表达 glTF 默认材质与面剔除；尚无线性 HDR 目标或完整色彩管理。
## GLB 不透明 PBR 材质导入

```xu
// asset / tree / instance 的创建与几何示例相同。
$model := glb.upload_model(&device, &asset) >>>
model.bind($&scene, &tree, &instance) >>>
// 每帧使用 scene.draw_lit；model 拥有网格和图片，须保持存活。
```

运行 `make demo-glb-materials`，或参见 [`examples/glb_materials/main.xu`](../examples/glb_materials/main.xu)。
原创 `panels.glb` 含八个材质面板、五张内嵌 PNG，覆盖常量、基础颜色、金属度/粗糙度、独立 AO、法线、自发光、五槽组合与双面背部光照。
该资产由本机 Khronos glTF Validator 验证为 0 错误、0 警告；Metal 示例完成 120 帧，上传五个 GPU 图片变体、九个材质值（含默认值），绘制八个绑定 / 16 个三角形。

| 项目 | 当前支持范围 |
| --- | --- |
| PBR | 核心 metallic-roughness；base RGBA、metallic、roughness、emissive RGB；不透明 OPAQUE，忽略 alpha，粗糙度下限 0.045 |
| 纹理 | base/emissive 使用 sRGB，MR/normal/occlusion 使用线性格式；统一 TEXCOORD_0；normal scale 0...8，AO strength 0...1 |
| MR / AO | MR 的 G/B 乘材质粗糙度/金属度；仅有 MR 时不使用其 R；独立 occlusion 的 R 仅遮蔽 diffuse ambient |
| 图片 | bufferView 内嵌或资产目录内的相对 PNG / baseline JPEG；拒绝网络、父路径、百分号编码和图片路径中的符号链接；无 progressive JPEG/CMYK/压缩纹理 |
| 采样器 | 六种核心 minFilter、两种 magFilter；repeat / clamp；缺省采用线性过滤、三线性 mip 与 repeat；不支持 MIRRORED_REPEAT |
| 双面 | 缺省单面，背面剔除；doubleSided=true 绘制两面并翻转背面着色法线，兼容模型/相机镜像 |
| 几何 | 材质入口要求每个图元已有 NORMAL；任意贴图还要求 UV；normal 贴图要求显式 TANGENT，不自动生成法线或 MikkTSpace |
| 限制 | 不支持 MASK/BLEND、其他 UV 集/非恒等纹理变换和材质扩展；接受 KHR_texture_transform 的恒等 UV0 变换。蒙皮/动画使用 upload_animated；这仍是受限 profile |

`Material3D.with_occlusion_texture(texture, strength)` 绑定独立线性 AO 图，覆盖 ORM.R，不叠乘两份 AO；
`without_occlusion_texture()` 移除后恢复既有 ORM.R 行为，`has_occlusion_texture()` 查询。设置/移除其他槽会保留 AO 和表面策略。
`material_3d` 默认单面并剔除逻辑背面；`with_double_sided(true)` 绘制双面并翻转背面法线。GLB 导入使用格式中的策略。
所有贴图均为非拥有代次引用，不延长纹理寿命；`GlbModel3D` 则拥有其上传的全部网格和纹理，关闭或析构后旧绑定失效。

每文件最多 32 张 image、64 个 texture、64 个 sampler、128 个 material；复制的编码图片累计最多 8 MiB，即使多个 image 引用同一 view 也逐项计入。
一次模型上传最多解码 8,388,608 个像素，每次只保留一张 CPU 图片；单图仍受 4,194,304 像素 / 单边 4,096 限制。
GPU 图片去重键为源 image 索引、解析后的完整采样状态和颜色空间；相同图片的线性/sRGB 用途分别上传，各 mip 仍计入每设备 64 MiB 预算。
上传当前处理资产的全部图元和全部声明材质所引用的图片，不局限于选中的场景；没有跨模型全局缓存。
`material_count()` 包括索引 0 的隐式默认材质，其余为源材质；`texture_count()` 是实际 GPU 变体数。

解析与描述在 `formats/gltf`，内存 PNG 解码复用 `assets/image.decode_png_bytes`，上传策略在 `integration/gltf_render`，渲染服务不导入格式包。
上传失败释放临时网格/图片；绑定先验证全部候选表面、源哈希、节点和容量，再统一写入，旧材质失效也可由有效候选替换。
`Scene3D.attach_surface` 可同时替换网格与材质，避免将旧材质的要求错误地用于检查新网格。
本轮没有修改 Xu 标准库；通用 `Mat4.determinant_sign` 位于基础数学包，表面策略和格式语义保留在引擎。
Vulkan/D3D12 的源码与绑定已同步，尚未完成对应平台构建和实机验收。
## 真实人物、动物、植物与 glTF 动画

已从 Kenney 官方下载并固定三份 CC0 素材包，原始压缩包、模型及许可保留在忽略的 `build/external-models`，不作为引擎源码依赖或提交到仓库。

| 类别 | 模型 / 官方素材包 | 三角形 | 动画 / skin |
| --- | --- | --- | --- |
| 人物 | character-male-a / [Mini Characters](https://kenney.nl/assets/mini-characters) | 771 | 32 / 2 |
| 人物 | character-female-a / Mini Characters | 924 | 32 / 2 |
| 动物 | animal-cat / [Cube Pets](https://kenney.nl/assets/cube-pets) | 684 | 8 / 0 |
| 动物 | animal-fox / Cube Pets | 568 | 8 / 0 |
| 植物 | tree_oak / [Nature Kit](https://kenney.nl/assets/nature-kit) | 196 | 0 / 0 |
| 植物 | flower_redA / Nature Kit | 76 | 0 / 0 |

人物和动物直接加载原始 GLB 与随包 PNG，没有先转换为静态几何。Khronos Validator 验证四份原始模型为 0 错误；人物各有两项非根 skinned mesh 提醒。
两份植物源 GLB 含 `SCENE_NON_ROOT_NODE` 错误，仍被引擎明确拒绝。测试另生成 `.scene-root-fixed.glb`：只把已有的恒等父节点作为场景根，BIN/几何/材质不变；修正版各为 0 错误/0 警告。`sources.json` 记录原文件/修正版及压缩包 SHA-256，避免把修复后的文件当作未经修改的源文件。

```sh
# 显式联网下载；若远端素材包内容改变，固定 SHA-256 校验失败。
make external-model-fixtures
make external-model-test

# 使用当前选择的 Xu 开发 SDK 构建后，查看真实蒙皮人物。
./build/model-formats --model build/external-models/original/mini-characters/character-male-a.glb --view pbr --animation walk --loop true
./build/model-formats --model build/external-models/original/cube-pets/animal-fox.glb --view pbr --animation walk --time 0.25 --frames 1 --capture build/fox.png
```

`formats/gltf` 只保存/校验动画与蒙皮数据，并提供无场景/设备依赖的 `animation_count/name/duration`、`sample_pose(clip, time)`、`world_pose(locals)`、`skin_palette(node, worlds)` 和 `skin_matrix(primitive, vertex, palette)`。
采样从作者原始 TRS 开始，clip=-1 为原始姿态；时间按每条轨道钳制，循环由播放器显式处理。旋转使用最短弧 slerp，三次样条按 glTF Hermite 切线与时间间隔采样，旋转结果归一化；矩阵节点不能作为 TRS 动画目标。
最多 128 片段、每片段 4,096 通道/采样器，累计 262,144 个输出键；输入时间有限、非负、严格递增，输出数量/形状和旋转单位长度均检查。单 skin 最多 256 关节、每资产最多 128 skin；联合检查节点、逆绑定矩阵、四个索引/权重及权重总和。

```xu
$player := glb.upload_animated(&device, &asset) >>>
// 每帧 begin 之前显式采样。instance 为 assets/gltf.instantiate 的结果。
player.sample(&device, $&scene, $&tree, &asset, &instance, clip_index, seconds) >>>
device.begin(background) >>>
scene.draw_lit($&device, &tree, view_projection, &lighting) >>>
device.present() >>>
```

`GlbAnimated3D` 为各实例持有独立姿态网格，先准备全部 CPU 姿态和 GPU 网格，再校验节点/绑定并发布；坏片段、失效/待删除节点和上传失败保留上一轮已接受的姿态。CPU 线性混合蒙皮使用 `inverse(meshWorld) * jointWorld * inverseBind`，同时变换位置、法线与切线，更新后的包围盒参与现有视锥/光源筛选。
当前逐姿态上传替换的拥有型网格，由标准 GPU 保留已录制资源并回收旧所有者；这是功能正确性的基础实现，尚未实现 GPU 蒙皮或动态缓冲优化。静态上传入口拒绝带 skin 的资产，避免直接绘制未蒙皮顶点。

外部 PNG 的路径和读取留在 `assets/gltf`，格式包只声明 URI/解析调用方提供的字节；累计编码图片仍不超过 8 MiB。解析后的 `content_hash` 同时覆盖 GLB 与外部 PNG，贴图改变会改变实例/模型指纹。
现有固定哈希的 `.xuscene` 表面恢复仍只支持内嵌图片的静态资产，不会隐式恢复外部图片、动画状态或蒙皮播放器。
`KHR_texture_transform` 目前仅接受默认/恒等 UV0 变换；允许已知但未使用的扩展声明，不代表实现了对应材质扩展。

验收包含 98 张真实 Metal PBR 截图、80 个动画片段、四组各 600 帧连续运行及可见的 walk 姿态变化。
独立 Python 数值实现核对 326 个姿态、2,847 个蒙皮/世界坐标点及全部节点矩阵；解析/采样在缺少场景、资产、渲染及原生源码的目录以 `--no-opt` / `--release` 通过。
另覆盖 LINEAR/STEP/三次样条/四元数反号解析解、27 项非法动画/skin/URI、独立场景实例和待删除节点整批失败、缺失/伪 PNG/文件与目录符号链接。完整引擎回归继续验证原有 OBJ/STL、PBR、场景、音频和脚本热更新。
动画/模型语义留在 nexus；标准库仍只提供基础数学、数值/字节、文件、PNG、窗口和 GPU 能力，本项没有修改 Xu。
## 细节模型与画质预览

之前的 Kenney 人物只有 771 / 924 个三角形，方块轮廓和大色块属于低面数美术风格。提高抗锯齿不会补出这些模型没有的鼻翼、皮肤、叶脉或毛发。
新增 Lee Perry-Smith / Infinite Realities 扫描人头作为细节对照：17,684 个三角形，原始 1K JPEG 颜色和法线图；来源于 [three.js 官方示例](https://threejs.org/examples/webgl_materials_normalmap.html)，按其随包 [CC-BY-3.0 许可](https://github.com/mrdoob/three.js/blob/dev/examples/models/gltf/LeePerrySmith/LeePerrySmith_License.txt) 保留署名。
测试固定上游提交和每文件 SHA-256，原文件留存于忽略的 `build/detail-models`。

原示例在 GLB 之外设置 Phong 材质。测试导入步骤明确生成派生资产：展开原三角形、归一化法线、按原 TextureLoader 约定翻转 V、用离线 mikktspace 1.1.1 生成 glTF 切线，再绑定原 JPEG 到 metallic=0、roughness=0.6 的 PBR 材质。
这是有记录的材质适配，不是未经修改的源 GLB，也不表示引擎已支持皮肤次表面散射或运行时自动 MikkTSpace 生成。派生资产保留 17,684 三角形，因切线接缝展开为 53,052 顶点，Khronos Validator 对外部/内嵌 JPEG 两版均为 0 错误/0 警告。

```sh
make detail-model-fixtures  # 显式下载并校验；npm 工具仅装入忽略的 build 目录
make detail-model-test
./build/model-formats --model build/detail-models/head-prepared.glb --view pbr --studio true --distance 3.2 --fov 40 --yaw 0.15 --pitch 0 --render-scale 2
```

`Device3D.set_render_scale(1|2)` 在帧外设置，缺省为 1。模式 2 在长宽各两倍的颜色/深度目标上执行原有网格与 PBR 绘制，再在 GPU 用线性采样合成到原输出尺寸；窗口呈现和 `capture/read_pixel` 都使用合成结果。
分辨率/模式切换先分配全部新目标，再整体替换；失败保留上一组目标。用户纹理的 512 张 / 64 MiB 预算扣除对应模式的内部目标，不把内部超采样图算作用户纹理。
高分辨率目标仍受 4096 单边 / 4M 像素上限约束。模式 2 增加四倍源片元和颜色/深度存储，尚无 MSAA/TAA/FXAA 或动态分辨率；当前合成位于 RGBA8 显示编码阶段，没有 HDR/线性色彩目标。

预览新增 `--studio true` 的三方向光布置，以及距离、FOV、yaw/pitch 控制，便于近看材质。`--shadows true --ground true` 增加方向光阴影和地面；需要 GLB/PBR，地面按初始包围盒底部固定放置，直立接触预览使用 `--pitch 0`。三灯布置不表示已实现 IBL 或全局光照。
GPU 验收把 64×48 的模式 2 与独立 128×96 渲染的四像素平均核对，最大误差不超过一个 8 位码值；验证边缘部分覆盖、输出尺寸、透明度、缩放/模式恢复及非法帧内调用。

`assets/image.decode_jpeg` / `decode_jpeg_bytes` 在调用 Xu 标准 `image/jpeg` 前检查字节、SOF0、尺寸和调用方像素预算；只支持当前标准库的 8-bit gray / YCbCr baseline 范围。PNG 继续走现有 SDL CPU codec，没有新增原生模块或重复 JPEG 解码器。
RGB 4:4:4、4:2:0、灰度和奇数尺寸结果与独立 libjpeg/Pillow 比较，另验证截断/错误头/超限/progressive/CMYK 拒绝。标准 4:2:0 色度重建与 libjpeg 有差异，本机 19×11 校验的平均误差 3.426、最大 12；不宣称逐像素相同。
扫描模型的外部与内嵌 JPEG 版本产生完全一致的 Metal PNG，关闭法线图的控制组产生不同画面；预览保持 800×600 输出，颜色/法线图与超采样均由实际引擎路径执行。
测试夹具/像素对照需要本机 Pillow，产品构建不依赖 Pillow；离线 MikkTSpace 工具不进入运行时。本项没有修改 Xu 编译器或标准库。
## 3D 多光源与场景绑定

`resources/lighting` 定义纯 CPU 的 `Light3D` 和 `Environment3D`，材质、场景与 GPU 不互相拥有；`rendering/three_d.draw_material` / `Scene3D.draw_lit` 接收 `&Environment3D`。

```xu
lights #"github.com/xulang-org/nexus/resources/lighting"
light_scene #"github.com/xulang-org/nexus/integration/lighting"

$world := light_scene.new_scene_lights_3d()
source := lights.point(fm.vec3(0.0, 0.0, 0.0), fm.vec3(12.0, 2.0, 1.0), 8.0) >>>
world.attach(&tree, light_node, source) >>>
// 修改 Node3D 的变换/可见性后重新收集；不创建 GPU 资源。
sources := world.gather(&tree) >>>
environment := lights.environment(fm.vec3(0.02, 0.02, 0.02), camera_position, 1.0, sources) >>>
scene.draw_lit($&device, &tree, view_projection, &environment) >>>
```

- `directional(toward_light, radiance)`：方向为表面指向光源，归一化后使用。
- `point(position, radiance, radius)`：反平方强度乘平滑半径截止 `(1-(distance/radius)^4)^2`；半径边界及以外不贡献，近场在 0.01 世界单位处钳制，重合点没有定义的入射方向，贡献为零。
- `spot(position, forward, radiance, radius, inner_half_angle, outer_half_angle)`：方向从光源射向锥体，半角为弧度，`0 <= inner < outer < pi/2`；cosine 间距至少 1e-6，内外锥之间使用 cosine 域平滑过渡。

线性 RGB 强度每通道 0...64，半径 0.001...1e6 世界单位，位置和相机坐标 ±1e9，曝光 0.01...16，环境光每通道 0...1。环境与场景收集最多 256 个候选源；按每个网格的包围盒筛选后，可能影响该网格的源最多 16 个，超额在 GPU 编码前报错，不自动截断。直接光在线性空间相加，环境光和自发光各加入一次，最后统一曝光、Reinhard 和 sRGB 编码；AO 只作用于环境项。

`SceneLights3D` 每个 Node3D 绑定一个光源，可原子替换；按场景先序收集。位置继承仿射变换，方向使用线性部分并归一化；非均匀缩放/剪切不改变世界半径和锥角。隐藏/待删除/已释放节点不发光，暂停处理仍保持照明。全代次节点 ID 避免旧绑定指向复用槽；`prune` 回收退休绑定。绑定集合必须搭配原来的 SceneTree，当前不处理跨世界引用。

```sh
make demo-lighting
./build/lighting --frames 120 --capture build/lighting.png
./build/lighting --mode point --frames 120 --capture build/lighting-point.png
./build/lighting --mode spot --frames 120 --capture build/lighting-spot.png
make lighting-core-test lighting-gpu-test lighting-demo-test
```

D/P/S 分别切换方向光/点光/聚光，方向键环绕，Space 暂停光源运动，Esc 退出；`--mode all|directional|point|spot|none` 可做有界对照，`--shaders DIR` 指定离线着色器目录。示例使用同一份网格绘制 15 个材质球与光源标记。

方向/点/聚光已支持场景文件保存和恢复；光源空间索引/分簇和 IBL 尚待实现。MSL/GLSL/HLSL 共用同一 BRDF 与衰减方程；真实 GPU 像素验收当前仅 macOS arm64 Metal。
## 方向光、聚光灯与点光源阴影

`resources/shadow.ShadowDescription3D` 保存纯 CPU 光源描述与投影；`rendering/three_d.ShadowMap3D` 拥有双缓冲 GPU 目标；`integration/rendering/three_d.Scene3D.shadow_casters` 组合可见节点、当前 LOD、世界变换和弱网格引用。资源层只依赖数学和纯光源数据，不导入 GPU、场景或文件。

```xu
// 方向光：固定世界覆盖体，朝向光源的方向与环境中相应灯一致。
description := shadow.directional(center, toward_light, 4.0, 16.0, 1024) >>>
// 聚光灯使用 shadow.spot(source, 0.1, 1024)。
// 点光源使用 shadow.point(source, 0.1, 512)。source 是对应 Light3D。
program := shaders.load_shadow("build/mesh-shaders") >>>
$shadow_map := device.shadow_map(description, &program) >>>
// 每帧先应用动画/LOD，在主帧 begin 前更新全部投影。
casters := scene.shadow_casters(&tree) >>>
submitted_triangles := shadow_map.render(&device, &casters, description) >>>
device.begin(255) >>>
scene.draw_lit_shadowed($&device, &tree, view_projection, &environment, &shadow_map, 0) >>>
device.present() >>>
```

`directional(center,toward_light,half_extent,depth,resolution)` 使用 texel 对齐的正交 Reverse-Z 覆盖体；`spot(source,near,resolution)` 从聚光灯的位置、发射方向、影响半径和外锥余弦生成透视投影。
`point(source,near,resolution)` 从点光源生成世界轴对齐的六个 90° 透视投影，顺序为 +X、−X、+Y、−Y、+Z、−Z。`face_count()` 为普通单面 1、级联 2–4 或点光六面 6，`view_projection(face)` 显式验证索引。六面/90° 覆盖的基础概念参见 [立方体映射](https://learn.microsoft.com/en-us/windows/win32/direct3d9/cubic-environment-mapping)。这里使用普通二维图集，并非标准 GPU 已提供立方体纹理。

聚光灯和点光源的 near 至少 0.0001，远近间距至少为 near 的 0.000001 倍，远平面取光源影响半径；实际照明仍受球形范围和聚光灯圆形锥体限制。聚光灯外锥余弦至少 0.001，极宽锥明确拒绝。点光源六个近裁面在源点周围形成小立方体空区；位于近裁面内或投影体外的接收点按不遮挡处理，应用应选择合适 near。

方向光/聚光灯分辨率为 128...1024、点光源每面为 128...512，均为 2 次幂。图创建后分辨率与面数不变，同面数的描述可刷新。`with_bias(constant,slope)` 设置非负归一化深度偏置（各不超过 0.05）：方向光默认 0.0003 / 0.001，聚光灯/点光源为 0.00002 / 0.00005。透视深度精度与偏置效果随 near/far、距离变化，过大偏置会使阴影脱离表面。[偏置与投影范围参考](https://learn.microsoft.com/en-us/windows/win32/dxtecharts/common-techniques-to-improve-shadow-depth-maps)

每次绘制最多对一个光源使用阴影，索引是环境中的原始源序号；每网格筛选后保留同一身份，重复灯不会一起变暗。阴影只衰减该源的直接光，环境和自发光不变。绑定及实际绘制验证源类型，方向光验证方向，聚光灯验证位置/方向/半径/外锥，点光源验证位置/半径。移动后应生成新描述并刷新；仅改颜色、强度或聚光灯内锥可复用图。

阴影 pass 查询标准 `gpu` 的 R32_FLOAT 可采样颜色目标能力，配合 D32_FLOAT Reverse-Z 深度测试。方向光/聚光灯使用共享 NDC 接收面导数补偿和 3×3 PCF。点光源用现有 `RenderPass.viewport/scissor` 把六面写入 3×2 图集；每个 PCF tap 跨越面边缘时重新投影到正确相邻面，量化到该面的实际 texel 中心，并用射线/接收几何平面交点计算参考深度，避免平滑法线、跨面导数或相邻图集块导致错误遮挡。
点光源的 3×3 帐篷权重随采样位置连续变化，减少等权采样在纹素边界的亮度跳变。MSL/GLSL/HLSL 共用 `shadow.inc`，最近邻/显式 LOD 0 采样，不依赖 comparison sampler、立方体纹理或新的原生桥接。

收集可见、未排队删除的绑定，不按主相机视锥剔除遮挡物。当前全部不透明三角形执行双面投射，无独立投射/接收开关、alpha cutout 或透明阴影。CPU 蒙皮后更新阴影，不是 GPU 蒙皮。所有网格、所有面和矩阵在录制前完整预检，空列表也验证投影能否编码到 GPU；主帧期间禁止刷新。点光源一次提交六面，成功后才整体公布新图，失败保留旧六面。

每张逻辑图持有四张物理纹理（两组颜色/深度）：方向光/聚光灯 1024² 共 16 MiB；点光源每面 512 时图集为 1536×1024，共 24 MiB。全部计入共享 512 张 / 64 MiB 用户纹理预算，不计驱动在途分配。`render` 返回各投影累计提交三角形数，不是可见数或 GPU 性能；目前逐投影提交全部遮挡网格，由 GPU 裁剪，尚无逐投影 CPU 筛选或自动更新调度。
`binding` 是短期弱引用，刷新后重新获取，不能跨多次更新缓存；场景入口自动获取，关闭所有者后拒绝使用。

```sh
make shadow-core-test shadow-gpu-test gpu-failure-test
./build/model-formats --model build/detail-models/head-prepared.glb --view pbr --studio true --distance 3.5 --fov 40 --yaw 0.4 --pitch 0 --render-scale 2 --ground true --shadow-light point --shadows true --frames 1 --capture build/point-shadows/head-on.png
```

`--shadow-light directional|spot|point` 选择主灯类型，`--shadows true|false` 独立开关阴影以保持同灯光对照。地面固定在初始包围盒底部，直立接触使用 `--pitch 0`。
纯策略以 `--no-opt` / `--release` 隔离运行；Metal 覆盖三类光、关闭/跨设备、源身份、帧恢复、预算和故障保留。点光源用 26 个真实遮挡盒覆盖六面、12 条边和 8 个角；独立 Python 相机射线/房间平面/AABB 参考逐项核对 28,672 个像素、3,672 次跨面采样和移动源，最大误差 1 个码值，没有跳过纹素边界样本。轻微相机抖动两帧最大差 1 个码值；跨面斜面自投影与无阴影 PNG 完全一致。
扫描人头已完成开关对照；人物和猫的 walk 各运行 120 帧，树模型也通过点光源阴影。树仍使用有记录的 scene-root 修正版，原始错误文件不静默修复。三类投影的提交/深度分配故障均保留旧 PNG 并恢复。

### 方向光级联（CSM）

`shadow.cascade_camera(view,projection)` 接受仿射世界到相机矩阵与居中的有限 Reverse-Z 投影，支持透视和正交镜头。`integration/rendering/three_d.cascade_scene_camera` 从 Node3D 当前镜头及父级世界变换取得两种投影。显式透视相机可继续使用 `cascade_camera` 或 `cascade_node_camera`。偏轴和抖动投影仍待支持。

```xu
shadow_camera := scene_render.cascade_scene_camera(&tree, camera_node, aspect) >>>
$settings := shadow.default_cascades()
settings.count=4
settings.distance=50.0
description := shadow.cascaded(directional_light,shadow_camera,settings) >>>
$shadow_map := device.shadow_map(description,&program) >>>
// 相机、镜头或光源方向变化后，重新构造 description 并在主帧外 render。
```

| CascadeSettings3D | 默认 | 范围与单位 |
| --- | --- | --- |
| count | 4 | 2、3、4；创建图后不改变 |
| resolution | 512 | 每级 128...1024 的 2 次幂；创建图后不改变 |
| distance | 100 | 相机空间阴影距离，截取到相机 far，必须大于 near |
| split_lambda | 0.6 | 0...1，控制透视镜头的均匀与对数分段比例；正交镜头始终等距分段 |
| blend_fraction | 0.1 | 0...0.3，各级尾段的交界混合比例及最后一级淡出比例；0 关闭混合 |
| caster_padding | 20 | 世界单位，沿光轴对拟合球两侧增加的遮挡物深度余量 |
| stabilization_step | 0.0625 | 世界单位，拟合球半径量化步长，按项目尺度选择 |
| raster_bias_texels | 1/256 | 0...0.5，接收面的几何斜率偏置，以每级局部纹素为单位 |

各段用透视视锥或正交盒拟合覆盖球，量化尺寸并将光平面中心对齐到纹素网格。预留三个纹素覆盖中心取整与过滤范围。下一级提前覆盖前一级混合带。片元按线性相机深度选级，在重叠带以 smoothstep 混合两图，最远端平滑淡出到受光状态。只计算首级投影导数，再按各级尺度换算，避免在空间选择分支中求导。
CSM 默认深度/角度偏置为 0.0003 / 0.001，可通过 `with_bias` 调整；按首级深度换算其它级，使基础深度/法线角度偏置的世界距离一致。几何斜率纹素偏置额外处理栅格精度与平滑作者法线。偏置过大会损失接触细节，可按模型尺度调整。

图集为两列：2 级一行，3/4 级两行。512/级的四纹理双缓冲分别占 8 MiB 或 16 MiB；1024/级、3/4 级占满 64 MiB 共享纹理预算，存在其它用户纹理时会明确拒绝。所有投影和接收端参数均在录制前验证；一次提交后整体发布。缓存的旧图只适用于其拟合相机，场景入口和直接材质绘制都拒绝不同 view-projection，避免相机移动后静默使用旧分段。

`caster_padding` 不会自动扫描整个世界来拟合遮挡物；超出深度余量的远处遮挡物可能被裁掉。仍逐级提交当前遮挡列表，由 GPU 裁剪。相机/灯光变化时由应用显式重拟合/更新，没有更新调度器或多灯共享分配器。[CSM 分段、稳定性与交界混合参考](https://learn.microsoft.com/en-us/windows/win32/dxtecharts/cascaded-shadow-maps)

```sh
./build/model-formats --model build/detail-models/head-prepared.glb --view pbr --studio true --pitch 0 --ground true --render-scale 2 --shadows true --cascades 4 --shadow-distance 15 --camera-motion true --frames 120 --capture build/cascaded-shadows/head-on.png
make scene-camera-gpu-test
./build/scene-camera-gpu/scene-file --camera Ortho --frames 1 --capture build/scene-camera-gpu/ortho-preview.png
```

模型预览的 `--cascades 0|2|3|4`（默认 0）只允许方向光。`--shadow-distance` 为 0.1...100，默认 15。`--camera-motion true` 绕目标移动相机并逐帧重拟合。场景示例默认读取场景中的镜头和阴影配置，传入 `--cascades 2|3|4` 会改用可见方向光预览，`--cascades 0` 会关闭预览阴影。保存时保留场景里的配置。

纯 CPU 隔离检查覆盖旋转和缩放后的相机、全部重叠角点与纹素稳定。独立参考以相机射线、斜面交点、解析包围球、遮挡矩形和帐篷 PCF 核对 110,592 个像素，其中正交画面 49,152 个。全部样本包含 10,944 个混合带像素和 2,784 个远端淡出像素，最大误差为 1 个 8 位码值。测试几何先验证边界远离硬件覆盖的亚像素平局，随后核对所有输出像素。
Metal 另覆盖斜面自阴影、错误相机与不可编码参数保留旧图、父级相机适配、64 MiB 预算恢复及级联分配/提交故障；扫描人头开关对照、人物/猫/树分别用 4/2/3 级完成移动相机运行。

当前仍缺多灯共享图集与分配器、自动更新调度、透明阴影和 IBL。场景阴影回归已在 macOS arm64 Metal 上执行，Vulkan 和 D3D12 的设备验收仍待完成。Nexus 的 `ShadowDescription3D` 和 `ShadowMap3D` 管理六面投影、图集和过滤，设备、纹理、viewport、scissor、采样与提交复用 Xu 标准库。
## 光源场景保存与恢复

`xu.scene` 版本 1 至 8 均要求 `lights` 数组，无光源时使用 `[]`。
每项 `node` 为文件中的 Node3D 索引，同一节点只能有一个源；参数均为节点局部空间，世界坐标在每次收集时计算。

| type | 其余必需字段 |
| --- | --- |
| `directional` | `node`、`radiance: [r,g,b]`、`direction: [x,y,z]`（表面指向光源） |
| `point` | `node`、`radiance`、`position: [x,y,z]`、`radius` |
| `spot` | `node`、`radiance`、`position`、`radius`、`direction`（光源射向锥体）、`inner_cosine`、`outer_cosine` |

版本 4 起的方向光可带 `cascades`，包含前节列出的 `CascadeSettings3D` 八个字段。[场景文件示例](../examples/scene_file/assets/world.xuscene)

版本 5 起的点光和聚光可带 `shadow`。四个字段都必填。将 `shadow` 从光源移除即可关闭该源的阴影。

| `shadow` 字段 | 范围与单位 |
| --- | --- |
| `near` | 光源空间裁剪近面，至少 0.0001 世界单位，且与光源 `radius` 的差至少为 `near × 0.000001` |
| `resolution` | 每面像素边长，点光使用 128、256 或 512，聚光另支持 1024 |
| `constant_bias` | Reverse-Z 深度偏置，0…0.05 |
| `slope_bias` | 按接收面法线角度计算的偏置，0…0.05 |

`shadow.cascade_profile(settings)` 与 `shadow.punctual_profile(source, settings)` 创建可随光源保存的 CPU 配置。隐藏光源仍保留配置。`SceneLights3D.gather_with_shadows` 将第一个已配置阴影的可见光源及其候选索引写入 `ShadowSelection3D`。方向光按当前镜头拟合级联，点光与聚光由 `selection.punctual.description(source)` 根据收集后的世界空间光源构建投影。每次绘制使用一张阴影图，换用不同投影类型或分辨率时重新创建图。场景只保存配置，GPU 预算在创建阴影图时校验。

`make scene-camera-gpu-test` 生成 `build/scene-camera-gpu/point-authored.xuscene` 与 `spot-authored.xuscene`。例如，在 Nexus 根目录运行下面的命令可查看聚光阴影并另存场景。

```sh
./build/scene-camera-gpu/scene-file --scene build/scene-camera-gpu/spot-authored.xuscene \
  --camera Ortho --frames 1 --capture build/scene-camera-gpu/spot.png \
  --save build/scene-camera-gpu/spot-saved.xuscene
```

Metal 回归对比点光和聚光场景保存前与新进程加载后的整张图像，两组分别逐像素一致。仅提高保存的 `constant_bias`，红通道至少增加 8 个码值的像素在点光场景有 134,708 个，在聚光场景有 131,534 个。`make scene-lighting-test` 另覆盖版本 4 和 5 的无 GPU 跨进程保存与读取，以及 89 个无效光源文件。

文件存聚光锥的 cosine 值，避免反复 acos/cos 转换；`spot(...)` 继续接收弧度半角，`spot_cosines(...)` 接收上述数值并执行相同校验。位置、强度、半径和 cosine 使用最短可往返 f64 十进制；方向在解码时归一化。未知/缺失/重复字段、非法类型、节点重复、非有限值、零方向和过窄锥域均报错。
每个文件最多 256 个光源，包含隐藏节点上的源；运行时环境最多 256 个可见候选源，每个网格筛选后最多 16 源。文件保存不受当前隐藏状态影响，候选或单网格筛选结果超额时明确报错。

```xu
light_files #"github.com/xulang-org/nexus/integration/scene_lighting"
files #"github.com/xulang-org/nexus/integration/scene"

// 显式捕获节点和当前局部光源，不推断其它服务附件。
document := light_files.capture_nodes(&world, &tree, light_root) >>>
files.save("lights.xuscene", &document) >>>

restored := files.load("lights.xuscene") >>>
parent := target.root()
root := light_files.instantiate(&restored, $&target_lights, $&target, parent, "Lights") >>>
```

`instantiate` 在目标树变更前检查光源容量，并复用 PackedScene 的名称/节点容量预检；`bind(document, world, tree, root)` 用于已建立的混合服务场景，按完整拓扑匹配后整批预检。任何预期绑定错误均不发布部分替换；文件未声明的既有绑定保持不变，移除时显式 `detach`。
普通节点实例化和各服务的完整加载入口会拒绝无法恢复的附件。混合场景显式组合 `to_packed_nodes` 或音频树、`prepare_surfaces`、`prepare_scripts` 和光源 `bind`；没有跨服务的隐式初始化。

`capture(document, world, tree, root)` 在拓扑匹配时捕获当前节点/可见性、光源增删和局部参数，同时保留其它附件与来源信息。其它服务的 `capture/save` 保留声明的光源参数；若运行时改过光源，最后用光源 `capture` 合并，再调用 `files.save_rebased`。脚本更新后以 `scripts.capture` 的已接受版本作为输入，避免覆盖新的字节码哈希。保存不包含动画播放相位或 VM 执行状态。

```sh
./build/lighting --mode spot --frames 120 --capture build/saved-lights.png --save-scene build/lights.xuscene
./build/lighting --scene build/lights.xuscene --frames 1 --capture build/restored-lights.png
make scene-lighting-test scene-lighting-services-test lighting-demo-test
```

灯光示例默认从 `examples/lighting/assets/lights.xuscene` 读取四个源；自定义文件沿用示例中的命名节点。`--scene` 加载后保持保存的姿态/可见性，Space 可恢复运动，显式 `--mode` 可覆盖类型开关。
自动验收在独立进程保存和加载，验证恢复前后的 Metal PNG 一致。仅修改存档里的阴影距离时，阴影画面随之改变。纯 CPU 验收在无原生归档、SDL、GPU、音频和脚本服务的隔离目录以 `--no-opt` / `--release` 运行。组合验收覆盖同一场景的 PBR 绘制、PCM、脚本信号，以及保存光源编辑和已接受脚本版本时保留其它附件。
## 每网格光源剔除与计数

`resources/lighting.Environment3D` 和 `SceneLights3D.gather` 接受最多 256 个候选源。所有材质绘制入口自动按当前网格的世界包围盒筛选，Shader 仍接收最多 16 源的 1056 字节环境块。方向光始终保留；点光检查球形影响范围与 AABB；聚光另用外锥的保守支撑平面和 AABB 包围球排除无交集的源。边界、不确定的浮点情形保留，筛选后超过 16 个可能影响源时报错，不按强度或距离截取。

`MeshData3D.bounds()` 返回包含全部 CPU 顶点（含未索引顶点）的闭 AABB。上传的 `Mesh3D` / `MeshRef3D.local_bounds()` 对应实际 binary32 顶点；`world_bounds(world)` 对应 Shader 使用的 binary32 模型系数，包含乘加/插值余量，避免反射、剪切、非均匀缩放和浮点消减造成漏光。包围盒适用于当前静态或刚性变换网格；未来顶点变形须同步更新边界。
大坐标、较大包围盒或锥体边界会保留更多候选，可能触发预算限制。这里没有按摄像机视锥、表面朝向或遮挡推断光源不可见。

```xu
// 纯 CPU 查询：不依赖 Mesh3D、SceneTree、GPU 或窗口。
selected := environment.for_bounds(world_box) >>>
assert(selected.source_count() <= lights.MAX_LIGHTS)

// 绘制后读取当前/最后一帧的 CPU 录制计数。
stats := device.lighting_stats() >>>
println("candidates=" + str(stats.candidates) + " selected=" + str(stats.selected))
```

`LightingStats3D.draws/candidates/selected/culled` 累计成功录制的材质绘制及其候选、选中、排除数量。成功 `begin` 清零；失败的绘制不增加计数；无材质绘制不计入。环境 uniform 每次绘制仍固定为 1056 字节，空槽补零；减少的是有效光源记录及 Shader 光源循环次数。计数不是传输字节数、实际片元数量、GPU 时间或性能提升比例。

```sh
./build/lighting --extra-lights 252 --frames 120 --capture build/lighting-many.png --save-scene build/lighting-many.xuscene
./build/lighting --scene build/lighting-many.xuscene --frames 1
make light-culling-core-test light-culling-gpu-test lighting-demo-test
```

示例在原四灯外加入最多 252 个远处点光，结束时输出最后一帧的提交计数；额外光源也进入场景保存。自动检查以同一帧对照原四灯 PNG，像素完全一致，18 次材质绘制的 4,608 个候选筛选后最多保留 72 条可能影响光源的记录。另验证全场景 17 个灯向两个网格分别分配 9/8 源、超额失败恢复、关闭资源验证、浮点边界，以及 512 个由独立 Python 点在锥内判据生成的必留包围盒。纯 CPU 检查在 `--no-opt` / `--release` 隔离运行。
当前算法逐网格扫描候选，CPU 工作量为 O(材质绘制数 × 候选数)；尚无空间索引、clustered/tiled light list 或整体帧时间基准。
## 场景网格视锥剔除

`Scene3D.draw` 与 `draw_lit` 在 GPU 提交前，用已上传顶点的局部包围盒检查 Shader 实际收到的 binary32 MVP。先计算 `view_projection * world`，再量化该乘积；不以分别量化后的矩阵乘积代替。直接调用 `Device3D.draw` / `draw_material` 仍显式提交，可用于自定义可见性策略和 GPU 对照。

裁剪体为 `-w <= x,y <= w`、`0 <= z <= w`，对应 Metal/Vulkan/D3D12 的深度范围；引擎相机继续使用 reverse-Z。逐个检查六个平面的包围盒最大支撑值，只有整个包围盒明确位于任一平面外才剔除。计算不做透视除法或平面归一化，支持近远面、相机背后、跨越 w=0 及包含相机的包围盒。
触碰边界、乘加消减、binary32 舍入或计算溢出引起的不确定情况会保留。基础数学 `Aabb3.intersects_clip(matrix, relative_error, absolute_error)` 可独立于场景/设备使用；渲染层负责选择浮点容差与 GPU 量化策略。

```xu
device.begin(background) >>>
report := scene.draw_lit($&device, &tree, view_projection, &environment) >>>
println("submitted=" + str(report.instances) + " culled=" + str(report.culled_instances))
device.present() >>>
```

离屏网格仍校验弱资源、材质贴图及原有变换/标量约束；关闭/跨设备资源、奇异法线变换或超出 ±1e9 的 GPU 标量不会被剔除隐藏。全场景无提交时仍要求有效且未 readback 封闭的活动帧。隐藏/排队删除节点沿用原有跳过规则。
视锥排除发生在逐网格光源筛选之前，离屏网格不消耗绘制预算、材质/光源提交计数或单网格 16 灯预算。整个环境的 256 候选预算与数据校验仍执行。

```sh
./build/lighting --extra-lights 252 --distant-meshes 128 --frames 120 --capture build/lighting-distant.png
make frustum-core-test frustum-gpu-test lighting-demo-test
```

灯光示例结束时输出最后一帧的已提交/剔除网格数。默认相机下，新增的 128 个远处共享网格全部被排除，保留 18 次材质提交；PNG 与无额外网格版本逐字节一致。独立 Metal 验收还验证单个可见网格加 128 个离屏绑定时提交从 129 次降为 1 次，无材质/材质两条路径均与原始直接绘制得到完全一致的 PNG。
检查覆盖六个面、near/far reverse-Z、接触边界、反射/剪切/旋转后的部分相交、MVP 量化边界、错误恢复，以及无场景/资源/GPU 源码的 `--no-opt` / `--release` 数学隔离与 512 个独立 Python 可见点样本。
这是逐网格的保守裁剪检查，尚无层次 BVH、遮挡/Hi-Z 或 GPU 间接绘制；计数不代表实际着色片元或帧率提升。
## 距离 LOD 与滞回

`resources/lod.distance_lod(thresholds, hysteresis)` 定义 1～8 级策略：阈值数量为级别数减一，必须严格递增、有限且在 `(0, 1e9]` 世界单位内；滞回比例为 `[0, 0.5)`。级别 0 为最高精度。
首次选择按名义阈值决定级别，恰好位于阈值时选择较粗一级。后续远离至 `threshold*(1+h)` 才变粗，靠近至严格小于 `threshold*(1-h)` 才变细。一次相机移动可跨多级；滞回抑制边界抖动，不做几何混合或渐隐。

```xu
lod_data #"github.com/xulang-org/nexus/resources/lod"

policy := lod_data.distance_lod([12.0, 22.0], 0.1) >>>
scene.attach_lods(&tree, node, [high.reference(), medium.reference(), low.reference()], &policy) >>>
// 每次相机/节点变换更新后、绘制前显式选择。
selection := scene.select_lods(&tree, camera_position) >>>
device.begin(background) >>>
report := scene.draw_lit($&device, &tree, view_projection, &environment) >>>
device.present() >>>
```

距离为相机位置到 Node3D 世界原点的欧氏距离，包含祖先平移；网格尺寸或节点缩放不会自动改变阈值。策略不解析投影矩阵，也不使用光照眼点隐式切换。多相机若需独立滞回历史，使用独立 Scene3D 绑定集合，GPU 网格所有者可共享。

`attach_lods` 接收弱引用，所有级别继续由调用方持有 Mesh3D；级别数须匹配策略，三角形数只能不变或减少。各级使用同一节点局部坐标系和材质，调用方负责几何质量和对齐。安装、材质替换先校验每一级的设备、生命期及必需属性；低级缺 UV/切线时不会静默丢掉贴图。任一级已关闭，后续选择和绘制会报错。

多级组首次安装后 `lod_level(node)` 为 -1，需先调用 `select_lods`；单级组预选 0，普通网格也返回 0。`select_lods` 预检全部节点可见的 LOD 组后整批发布，后面节点失败时前面的选择不变。隐藏/待删除组不参与选择，保持既有状态直到恢复或 prune。
`LodSelection3D.nodes/changed/levels` 统计本次选择的节点、级别变化及固定 8 项级别分布；此时尚未视锥剔除。实际绘制使用所选级别自己的包围盒进行视锥和光源筛选。

`SceneDraw3D.lod_instances` 为实际提交且级别大于 0 的实例数；`lod_triangles_saved` 为这些提交相对各自级别 0 少的三角形数。被视锥剔除的对象不重复计入节省量，`culled_triangles` 使用所选级别数量。普通网格/完整表面替换会清除 LOD 组；detach/prune 不关闭 GPU 所有者，节点代次沿用已有隔离规则。

```sh
make demo-lod
./build/lod --mode lod --distance 6 --frames 120 --capture build/lod-near.png
./build/lod --mode lod --distance 18 --frames 120 --capture build/lod-middle.png
./build/lod --mode lod --distance 36 --frames 120 --capture build/lod-far.png
./build/lod --mode high --distance 36 --frames 120 --capture build/lod-fixed-high.png
make lod-core-test lod-gpu-test lod-demo-test
```

示例 Up/Down 移动相机，Esc 退出，`--shaders DIR` / `--backend auto|metal|vulkan|d3d12` 指定产物和后端。15 个实例共享三份球体网格：每份 2208/224/48 三角形；近/中/远实际提交 33,120/3,360/720 个，固定高精度对照为 33,120 个，绘制次数仍为 15。退出时输出级别分布与实际提交/节省数量，未据此推断帧率收益。

纯策略在无向量/场景/GPU 源码的临时目录以 `--no-opt` / `--release` 通过，包含一万次边界抖动与多级跳转；Metal 验证 4/2/1 三角形真实网格切换，与直接绘制相应网格的整张 PNG 一致，并检查全级材质/资源验证、批量回滚、独立节点、重绑、代次复用和所有权。

### 在场景中声明距离 LOD

在 `.xuscene` v6 的 `surfaces` 条目中，`resource` 和 `primitive` 指定最高精度几何与各级使用的材质。`lod.levels` 按由近到远顺序列出 1～7 个较粗级别，每级可引用同一 GLB 或另一个经过 SHA-256 验证的 GLB。示例条目使用两个已声明的资源。

```json
{
  "node": 1,
  "resource": "11001100110011001100110011001100",
  "primitive": 0,
  "lod": {
    "hysteresis": 0.125,
    "levels": [{"distance": 12.5, "resource": "22002200220022002200220022002200", "primitive": 0}]
  }
}
```

加载器先核对所有模型来源及图元索引，再校验每级三角形数量和基础材质所需的顶点属性。整批预检成功后才发布各节点的绑定。保存时保留声明的几何来源、阈值与滞回。加载后首次调用 `scene.select_lods` 时根据当前相机距离选择级别，之后在同一实例中应用滞回。

```sh
make scene-lod-gpu-test
./build/scene-lod-preview --scene build/scene-asset-fixtures/lod-far.xuscene \
  --frames 1 --capture build/scene-lod-far.png
```

Metal 回归验证近景与远景各自保存后由新进程重开，整张画面逐像素一致，实际提交从两个三角形降到一个。屏幕误差 LOD、自动简化、级间渐变和 GLB 自带 LOD 声明的导入仍待实现。
## GPU 标准库边界

`#gpu/layout` 已在 Xu `0.12.3-dev.2` 实现。它计算格式块、mip 层级、字节范围、row pitch 与 level offset，
不把某个后端的 256/512 字节对齐规则或本引擎的 64 MiB/4096 上限写成标准库默认政策。
2D 复用标准 GPU 的格式与传输校验；3D 上传将其 mip 数量/逻辑字节数与真实设备创建结果核对，不一致则回收新纹理并报错。

本轮 Xu `0.12.6` 的可选 `#gpu` 已实现无窗口设备、Buffer、异步上传/GPU 复制/下载、Fence/Readback 与逻辑资源统计。
`&[]u8` 输入在返回前复制到后端 staging；读回只在完成后写入 exact-size `$&[]u8`，关闭设备统一回收子资源。
传输采用四字节对齐，所有 owner/borrow 留在应用主线程；无窗口仍可能需要平台视频驱动。
导入时用同一 SDK 的 `xu-native` 按 `native.xun` 编译源码后端，设备打开时才加载 SDL；无需应用 native 声明或 SDL 开发头文件。
`make gpu-transfer-smoke` 只编译独立标准库示例，不构建 nexus 的原生归档或 shader，验证 4,096 字节上传/复制/fence/读回；纯 `gpu/layout` 仍不触发 C 编译。

Texture/Sampler/Shader/Pipeline、CommandEncoder 与离屏 render pass 已在标准 GPU 层实现；缓冲区 ComputePipeline/Pass、读写绑定、uniform 与 dispatch 已补齐，计算采样器/纹理、间接 dispatch 继续实施；标准 `window` 与 SDR Surface/Frame 已实现。
开发 SDK 阶段的 GPU/浮点批次与缓冲区计算六平台验收均已通过，包括计算 API 编译、源码后端导入与缺库诊断、字节 span 和 O0/O2/O3 的 912 组浮点检查。真实 GPU 设备仍仅验证 macOS arm64 Metal。
nexus 的 GPU 原生模块、3D C 桥接、shader C 头生成和旧事件协议均已删除。2D/3D 均使用标准 GPU/window；PBR、相机和资源预算留在引擎。
场景、相机、PBR/灯光/阴影策略、批处理、资源导入与应用预算继续属于引擎；窗口和事件也不归 GPU 设备核心所有。
`gpu/layout` 只描述内存布局，不表示某格式、渲染/存储用途或某个 GPU 后端已通过设备支持查询。

License: MIT。
## 独立标准 GPU 离屏示例

```sh
make gpu-offscreen-smoke
```

`examples/gpu_offscreen` 只依赖标准库：创建采样纹理、Shader、图形管线和命令编码器，
通过标准 `encoding/binary.put_f32` 在运行时打包三维顶点、4×4 矩阵与 tint uniform。四帧分别验证矩阵裁剪和 RGB 分量，每帧读回 7×5 像素逐字节检查；最后一帧提前关闭 CPU 资源仍能完成绘制。
独立工作目录验收不包含游戏源码、游戏原生归档或窗口。示例含 MSL、GLSL 和 HLSL 源码；
macOS 直接使用 MSL，Linux 需 glslangValidator，Windows 需 DXC 预编译 Shader。
`tools/gpu_offscreen_shaders.py --backend ... --out-dir ...` 可显式准备对应后端的产物。
真实绘制目前只验收 macOS arm64 Metal，其余后端源码和 API 存在不代表真机通过。

2D/3D 已实际迁移标准 GPU/window，窗口共同使用 `window.pump/poll`；场景、PBR、相机和渲染预算继续留在引擎层。
## 独立标准 GPU 计算示例

```sh
make gpu-compute-smoke
```

`examples/gpu_compute` 只导入标准库；上传 1,027 个 uint32 值，先计算 `3x+7`，在新的计算 Pass 中计算 `5x+11`，
下载后与 CPU 的 uint32 参考逐项对照，包含溢出回绕和不完整的末尾工作组。输入、临时缓冲和管线提前关闭后，
已记录命令仍可完成；fence/readback 关闭后资源归零。该示例也在没有 nexus 源码/原生归档的临时目录通过，包含空格路径。

读缓冲与写目标分开绑定；需要前次结果时结束当前 Pass，不能依赖同一 Pass 内多个 dispatch 的顺序。
通用计算机制位于 Xu `gpu`，粒子、物理、剔除等应用规则留在引擎。
提供 MSL、GLSL 和 HLSL 源码，`tools/gpu_compute_shaders.py` 按宿主准备产物；Vulkan 需 glslangValidator，D3D12 需 DXC。
本轮只有 macOS arm64 Metal 真机通过，其余 Shader 的目标工具链与真机运行仍待验收。
## 浮点存储与标准库分工

Xu `math.float64_bits/from_bits` 保留 binary64 位模式；`float32_bits/from_bits` 提供 binary32 转换，
`encoding/binary` 提供 `[]u8` 的大小端整数/浮点读写、舍入到最近偶数、负零与 NaN 规则和失败不部分写入。
这些能力不依赖 GPU、UI 或 C 工具。引擎的 GLB、WAV、脚本字面量和渲染标量已复用标准转换。
渲染器仍负责有限值、±1e9 上限和正零规范化；格式/VM 各自保留领域约束。
分层检查为 53 个包，无临时浮点解码包或兼容门面。
## 独立标准窗口与 GPU 呈现示例

```sh
make gpu-surface-smoke
./build/gpu-surface --frames 240 --backend auto --shaders build/gpu-surface-shaders
```

`examples/gpu_surface` 只导入标准库：`window` 拥有窗口和生命周期循环，`gpu.Device` 通过类型化借用创建 Surface。
每帧以实际获取的像素尺寸设置 scissor，绘制左红右蓝窗口；无图像时正常跳帧。一次只允许一帧未提交；
帧提交返回 Fence，示例释放 Fence 所有者而不逐帧等待设备空闲。Surface 关闭时才等待在途工作，再释放窗口绑定。
最小化可能仍返回有效图像，不能把窗口标志当成获取结果。

关闭已获取但未提交的 Frame 会结束活动 Pass、清黑并提交，可能显示黑帧；不能调用离屏命令的取消路径。
错误时同样完成清理并保留首个失败。交换链图像不暴露为普通 Texture，不可采样或读回。
`window.pump` 复制自身键鼠/文本事件到有界队列，应用用 `poll` 消费；溢出显式发出输入重置事件；
外部窗口、用户事件和全局退出事件留给各自消费者。游戏动作、场景和材质仍留在引擎。

新标准库共用私有 `internal/sdl` 后端；显式运行库路径统一为 `XU_SDL_LIBRARY`，不保留未发布的 GPU 专属旧变量。
nexus 不再有 GPU 原生模块；标准 GPU/window 和独立 CPU PNG codec 使用 `XU_SDL_LIBRARY`。隔离验收不提供 nexus 原生归档。
2D/3D 已统一到标准按窗口队列；独立构建检查共同泵送与窗口身份、缩放和关闭隔离。
MSL、GLSL、HLSL 源码与独立 shader 准备工具均已提供；本机真实呈现/视觉验证仅覆盖 macOS arm64 Metal，
其它平台 SDK 的编译/安装验收不代表 Vulkan/D3D12 GPU 已执行。
## 标准窗口输入与引擎动作示例

```sh
NEXUS_XU_SDK=/path/to/xu-dev
XU_ROOT="$NEXUS_XU_SDK" XU_STDLIB_ROOT="$NEXUS_XU_SDK/src" XUPATH="$NEXUS_XU_SDK/src" XU="$NEXUS_XU_SDK/bin/xu" make window-input-smoke
./build/window-input --frames 600
```

`examples/window_input` 使用标准窗口、事件、GPU Surface，只复用 nexus 的 CPU 动作映射和输入整合，
不构建引擎原生归档、场景或 Shader。W/Space 按住为绿色，松开为蓝色；Escape 请求退出；
文本与 IME 组合打印到终端。自动 smoke 验证真实 Metal 清屏、呈现和资源归零，不把未实际输入按键的运行当成交互验收。

标准 `window/events` 是纯 Xu 数据，包含窗口身份、物理 USB HID 键、逻辑键、便携修饰键、
小数坐标/相对量/滚轮、独立 UTF-8 文本和以 Unicode 码点计数的 IME 选区。`window` 提供按窗口的
`pump/poll`、按键/鼠标快照、文本启停/输入区域、相对指针与抓取请求；平台不支持时直接报告失败。

每窗口最多 256 个事件、每份文本 64 KiB、排队文本合计 256 KiB。超额、分配失败、非法输入会清空待消费历史与按下状态，
发出带原因的 INPUT_RESET；消费该事件前丢弃后续自有输入，其他窗口互不影响。关闭请求始终锁存；焦点丢失/重置后，
没有新按下的重复键不能恢复按住状态。返回文本在后续事件推进、队列复用和窗口关闭后仍然有效。

`integration/input.apply_window_input` 只把物理按键送入 nexus 的动作映射；重置、失焦、关闭释放所有动作，
忽略重复按下/未知键和文本/指针事件；松键不因重复标志而丢弃。纯动作验收在没有 C 编译器、SDL、场景或引擎原生源码的临时目录以 `--no-opt` / `--release` 通过。
标准窗口/GPU 示例在只复制上述 CPU 包的临时目录通过。2D/3D 均使用标准事件与动作适配，旧全局事件循环已移除。

输入链路已通过真实 SDL 队列的注入事件与公开 Xu ABI 验证，包括中文/emoji 复制、IME 选区、小数鼠标/滚轮、
溢出/内存失败、外部事件保留和重复键恢复；这与真实 OS 键入不同。macOS 已观察到焦点通知、鼠标点击、物理按键和英文文本；中文/emoji/IME 的 OS 交互仍待补验收，
其它系统真实输入、剪贴板、触摸、手柄和自绘 IME 候选尚未完成。

macOS 端到端 OS 交互已补验：W/Space 触发引擎动作并提交绿色 GPU 帧，松开恢复蓝色，Escape 退出且资源归零。中文/emoji 与原生 IME 组合仍只有注入检查，未据此宣称真实 OS 组合通过。

3D 运行时与 2D 共用标准窗口事件，`Device3D.window()` 返回借用；Shader 由 `open_3d` 的显式参数提供。所有 3D 示例支持 `--shaders DIR`，默认 `build/mesh-shaders`。
网格每设备最多 512 个 / 64 MiB，纹理每设备最多 512 张 / 64 MiB（完整 mip 链）；内部颜色、深度和白纹理另计。目标最多每边 4096、合计 4M 像素，每帧最多 16384 次 draw。上传须在帧外完成，readback 会封闭本帧绘制。
标准 `DeviceRef/BufferRef/TextureRef/SamplerRef` 不延长所有者生命周期，不暴露原生整数或指针；关闭/跨设备检查在预检和实际绑定时均执行。

本机 Metal 失败注入可运行 `make gpu-failure-test`：验证已消费的命令提交失败及缩放时深度目标分配失败，保留首个错误并恢复下一帧。必要时用 `XU_TEST_SYSROOT` 为该测试的 Clang 指定兼容 macOS SDK。
