# Nexus 音频、XuScript 脚本、物理、XACP 与核心子系统指南

> 返回总览：[README.md](../README.md)

## 场景音频附件与音画组合

`audio_buses` / `audio_emitters` 描述启动音频状态，使用 `wav_clip` 来源。
恢复的是作者定义的初始音频设置：重开时，自动播放的声源从头开始；文件不记录播放游标、淡化进度或声卡队列。
音频、表面和脚本使用同一格式；编码器始终写全所有顶层数组。

```xu
worlds #"github.com/xulang-org/nexus/integration/scene_audio"
audio #"github.com/xulang-org/nexus/audio"

$world := worlds.load("audio.xuscene", 48000) >>>
$output := audio.open_output(world.sample_rate()) >>>
world.pump(&output, 2048, 512) >>>
output.pause(false) >>>
// 游戏循环持续调用 world.pump；编辑 world.tree 中的节点位姿/处理模式。
world.save("saved.xuscene") >>>
// 退出时先 pause/clear/close 外部 output，再关闭 world。
```

`AudioScene` 拥有节点树、私有 Mixer、解码后的 PCM 库及固定声源到 voice 的映射；加载候选不创建设备或操作输出队列。
外部 `audio.Output` 由应用管理。每个 AudioScene 是一个独立声音世界；跨世界混合到同一输出的全局服务尚未整合。

| 内容 | 音频契约 |
| --- | --- |
| WAV 来源 | 沿用非零 128 位资源 ID、相对路径和完整来源 SHA-256；只接收受限静态 WAV，先校验同一快照的哈希再解码 |
| 共享/预算 | 同一准备中的相同文件哈希共享一个 PCM clip；GLB/WAV 来源合计最多 32 项，每源 WAV 32 MiB、WAV 来源累计 64 MiB；解码库累计 8,388,608 个样本，沿用原有 PCM/WAV 格式限制 |
| 总线 | 1...16 个，第一项必须为 Master / parent=-1；其他父项先于子项，名称唯一；保存 volume 0...4、muted 与 paused |
| 声源 | 1...32 个，每节点最多一个；声明 node/resource/bus/volume/pan/looping/autoplay/spatial/listener/max_distance；voice ID 由运行时分配 |
| 普通声源 | spatial=none，可绑定任意节点；pan -1...1、listener=-1、max_distance=0 |
| 空间声源 | spatial=2d/3d，源和监听者维度须匹配；显式监听节点、距离 0...1e9（不含 0），pan=0；沿用平方线性距离衰减和监听者世界 X 轴声像 |
| 同步 | render/pump 前先计算全部活动声源参数，再更新 Mixer；节点暂停/处理模式冻结游标，源或监听者删除停止对应播放，隐藏本身不静音 |
| 控制 | play(index) 重播或启动声源，stop / is_playing / position_frames；set_bus_volume / mute_bus / pause_bus 控制当前声音世界，量化沿用 Mixer 的 0.001 |
| 捕获 | 保存当前节点值并保留作者定义的来源、表面、总线和声源声明；运行时临时播放/总线控制不改写初始声明；拓扑改变需重建声明 |
| 失败/关闭 | 加载失败只丢弃私有候选；sync 的空间计算失败不部分停止其他声音；输出失败保留未提交游标；close 清理未提交的声音和 PCM 库，外部队列仍归输出所有者管理 |

完整文件见 [`examples/scene_audio/assets/world.xuscene`](../examples/scene_audio/assets/world.xuscene)，运行 `make demo-scene-audio`。
该示例经 CoreAudio 保存后退出，再由新进程读取并播放；可用 `--scene`、`--seconds`、`--save` 指定输入和保存位置。
保存调整相对路径的规则与 GLB 场景相同；没有复制资产或多文件事务。

同时含音频和表面的文件需要显式组合两类服务，避免漏掉另一类附件：

```xu
$world := worlds.load_audio("av.xuscene", 48000) >>>
document := world.capture() >>>
$models := loader.prepare_surfaces(&device, document, world.base_directory()) >>>
models.bind($&scene, &world.tree, world.root()) >>>
// GPU 资源也准备成功后再开启输出；使用同一 world.tree 绘制和同步声音。
```

这里 loader 是 `integration/scene_render`。普通 `worlds.load` 会拒绝表面，普通 GPU `loader.load/prepare` 会拒绝音频，
只有显式 `load_audio/prepare_audio` 与 `prepare_surfaces` 才允许局部恢复，元数据始终保留两类附件。
`models.save` 与 `world.save` 均复用统一的元数据保留/路径调整，渲染器保存不会剥离 WAV/总线/声源声明。
[`examples/scene_av/main.xu`](../examples/scene_av/main.xu) 演示十一节点、八表面和一个声源在新进程恢复，Metal 120 帧与 CoreAudio 同时工作。

```sh
make demo-scene-av
# make smoke 还会在 build 中复制原创来源，分别保存音频/音画场景后用新进程重开。
```

新增 60 项格式异常、精确 PCM/总线/静音/暂停/循环/手动启动/重播、32 voices / 16 buses、二维/三维监听变换和删除、
源读取/PCM 库预算失败隔离、无 SDL 运行库的跨进程重开，以及关闭/采样率错误输出不推进游标的检查。
纯编解码无需 native/SceneTree；音频运行适配只链接音频归档，离线混音不加载 SDL，构建不需要 GPU 源码或归档。
本轮没有修改 Xu 标准库或原生传输桥接；随机、哈希、UTF-8、JSON 和路径继续复用现有公开能力。
流式音乐的场景恢复、压缩解码、DSP/遮挡/Doppler/HRTF、全局音频服务和实例覆盖仍待实现。
## 场景脚本附件、稳定信号与热重载

`scripts` / `script_connections` 描述脚本挂载和稳定路由，来源类型为 `xu_bytecode`。
节点、表面、音频和脚本可从同一场景文档恢复。脚本构建工具保留模板里的镜头。
脚本仍是已有 `xu-scalar-v1` 子集：物理更新和标量信号处理函数、有限 f64 状态；尚无完整对象绑定、协程或通用函数调用。

```xu
scripting #"github.com/xulang-org/nexus/integration/scene_script"

$scripts := scripting.load("scripts.xuscene") >>>
parent := tree.root()
instance := scripts.instantiate($&tree, parent, "Level") >>>
movement := scripts.physics_process(&tree, 0, delta, axis) >>>
report := scripts.dispatch(&tree, 64) >>>
// movement 由应用显式用于更新节点；VM 内部没有持有可变引擎对象。
scripts.save("saved.xuscene", &tree) >>>
```

每个脚本附件声明节点索引、资源 ID 和初始字段覆盖；字段使用 schema 稳定 ID。
每条连接声明源/目标节点索引及 signal/handler 的稳定 ID，名称改变不影响连接。
来源仍受相对路径、资源身份和完整文件 SHA-256 约束；每份字节码最多 128 KiB、最多 32 份声明，共计最多 4 MiB。
当前最多 32 脚本、每脚本 32 初始字段、32 连接；字段值有限且绝对值不超过 1e9，实际字段和信号 ID 在挂载时对字节码校验。

`ScriptScene` 准备编码数据并拥有一个私有 SceneScripts 管理器；每个实例独立执行、保存各自 VM 状态。
`instantiate` 先在临时树完整验证挂载、覆盖字段及路由，再创建目标节点；坏字段/处理函数、容量或命名失败不会留下部分目标场景或 ready 通知。
也可对已恢复的节点调用 `bind`，此时只在全部准备成功后提交新管理器；同一个 ScriptScene 只绑定一次，多个实例分别准备。
`state` / `calls` / `epoch` / `connection_count` 用于检查运行结果，`close` 可重复调用。

热重载是显式的本地候选激活，运行时不引入编译器：

```xu
changed := scripts.reload_from(&tree, resource_uid, "updates/mover.xubc") >>>
```

候选先通过字节码、模块/类身份和场景契约检查，再复制管理器槽位（含字段值、退役 ID 历史和待发信号），
对使用同一资源的全部附件准备新版本，最后一次提交槽位数组。后一个实例失败不会发布前一个候选，已有投递队列和连接 ID 保持。
相同模块指纹不提高 epoch；不同资源 ID 即使原内容相同也可独立更新。缓存只保留当前接受的修订，不按重载次数无限增长。
初始字段覆盖和已声明路由引用的稳定 ID 必须继续存在；改名允许，删除这些被引用的 ID 须先重建场景声明。
底层 VM 仍支持删除未被场景引用的字段/信号/处理函数及其退役约束。

保存记录当前节点值、作者定义的初始覆盖/路由和已经接受的字节码路径/哈希，重开创建新 VM，不保存执行计数、活跃字段或待发信号。
保存前重新校验已接受的字节码文件；文件损坏或丢失时保留旧场景。
含脚本的组合场景应使用 `scripts.save`，普通音频/渲染实例的 save 会明确拒绝，避免用旧元数据覆盖热重载后的脚本修订。

[`examples/scene_scripts`](../examples/scene_scripts/main.xu) 的离线构建与运行：

```sh
make demo-scene-scripts
# 构建工具也可单独运行；模板和源码不在运行时编译。
python3 tools/build_script_scene.py --project examples/scene_scripts/project.json --output build/scene-scripts/world.xuscene
./build/scene-scripts-demo --scene build/scene-scripts/world.xuscene --frames 120 --save build/scene-scripts/saved.xuscene
```

工具从 `.xuscene.in` 和源码/schema 构建完整资源代次，之后原子发布场景文件；后续脚本编译失败不改写旧场景或旧引用的资产。构建工具负责资源编译/发布，场景语义仍由 Xu 格式和运行适配验证。
字节码与生成场景只在 build 中，仓库保留源码、schema、模板及原创资源。这里没有多文件 fsync、生成资源回收或生产签名分发协议。

组合恢复使用显式入口：`worlds.load_audio` 准备节点/音频，`loader.prepare_surfaces` 准备表面，
`scripting.prepare_scripts(document, base_directory)` 准备脚本；各服务绑定到同一树，并在全部成功后打开输出。
普通单服务加载器及节点转换会拒绝忽略脚本附件。完整示例恢复十二个文档节点、八个表面、一个声源、两个脚本及一条信号路由。

新增 63 项格式异常、32 脚本/32 路由、初始覆盖、缺失实际 ID、计数/队列/退役历史保留、多实例后部失败、别名独立更新、失败回调和保存版本校验等回归。
隔离进程在没有编译前端/GPU/音频源码、SDL 运行库或任何原生归档时保存并重开。
Metal/CoreAudio 示例在第 60 帧接纳已准备候选，保持计数与路由，完成 120 次更新/信号，再保存接受版本并用新进程重开。
本轮标准库与原生桥接不变。全局 UID 索引、节点稳定身份、完整脚本类型/对象 API/生命周期/协程、镜头附件和实例覆盖仍待实现。
## 音频

`make demo-audio` 构建并运行独立音频示例，无窗口或 GPU。默认加载本仓库原创的单声道 `chime.wav`，
持续循环五秒，并在左右声道间切换声像；可指定 `--file path/to/clip.wav --seconds 10`。
只构建音频可用 `make native-audio`，不要求 GPU 归档、着色器编译器或窗口资源。

```xu
audio #"github.com/xulang-org/nexus/audio"
mix #"github.com/xulang-org/nexus/audio/mixer"
assets #"github.com/xulang-org/nexus/assets/audio"

clip := assets.load_wav("examples/audio/assets/chime.wav") >>>
$mixer := mix.new_mixer(48000, 32) >>>
music := mixer.add_bus(0, "Music", 0.5) >>>
clip_id := mixer.add_clip(clip) >>>
voice := mixer.play(clip_id, music, 0.35, 0.0, true) >>>
$output := audio.open_output(48000) >>>
audio.pump(&output, $&mixer, 2048, 512) >>>
output.pause(false) >>>
// 游戏循环每隔数毫秒调用 pump；输出速度由音频设备消费决定。
// mixer.set_volume / set_pan / pause_voice / stop 控制这次播放。
```

示意代码需要持续补队列才能播放；完整循环和退出清理见 [`examples/audio/main.xu`](../examples/audio/main.xu)。
设备默认暂停，显式 `pause(false)` 后消费队列；`close` 和析构关闭其音频流与设备。所有设备调用在拥有者主线程执行。
音频运行库覆盖路径为 `XU_NEXUS_SDL_AUDIO_LIBRARY`，与 GPU 的覆盖路径独立。
设备或运行库不可用时明确报错，不自动退回 dummy；测试可显式设置 `SDL_AUDIO_DRIVER=dummy`。
本机真实验收为 macOS arm64 / SDL 3.4.14 / CoreAudio；dummy 检查仅用于确定性的队列/失败测试。
Linux/Windows 音频配方已提供，尚未在对应设备验收。

| 部分 | 当前契约 |
| --- | --- |
| 数据/加载 | 不可变、交错 PCM16；单声道/立体声，8,000...192,000 Hz；最大 8,388,608 个样本 |
| WAV | RIFF/WAVE 小端，单 fmt/data，可跳过有界未知块；整数 PCM8/16/24/32、有限且在 -1...1 的 float32；加载时归一化为 PCM16 |
| WAV 限制 | 静态加载最多 32 MiB，流式最多 2 GiB；最多 256 块；检查区间、块填充、样本对齐、速率与长度；拒绝 RF64/RIFX、扩展/压缩格式、多声道、重复 fmt/data 和不支持位宽 |
| 混音 | 1...32 个播放槽、最多 64 个静态片段，总样本预算 8,388,608；输出立体声 PCM16，线性插值重采样，合成后饱和裁剪 |
| 总线 | Master 为 0；最多 16 个总线，父总线须已存在，禁止形成环；音量逐级相乘，mute 静音但推进游标，pause 冻结游标 |
| 控制 | 音量 0...4，声像 -1...1，目标精度 0.001；左右线性 balance，中央保留双声道增益；逐样本线性淡化/交叉淡化、循环、停止、暂停与独立播放状态 |
| 身份 | 播放 ID 带槽位 generation；结束/停止槽可复用，旧 ID 不会控制新的播放；片段由混音器持有 |
| 输出 | 每块最多 4,096 帧，输入队列最多 24,000 帧；pump 每次最多提交四块，采样率须匹配 |

`Mixer.prepare` 在状态副本上生成 `MixBlock`；提交成功后才 `commit` 推进播放游标。
块携带 PCM bank 和完整控制/游标状态的指纹，控制改变、PCM 追加/EOF/定位、旧块重复提交、不同状态或不同音频内容的块都会被拒绝。
`audio.pump` 负责这一步骤；设备失败不推进未提交块的游标，此前已成功提交的块保留。
`Mixer.render` 提供无设备的离线混音。片段数据和预算属于 CPU，与 GPU 纹理或网格预算无关。
SDL 只同步复制 PCM 数据并消费队列，不持有 Xu 借用，不从实时音频线程调用 Xu/VM，也不在该线程解码文件。
`queued_frames` 是 SDL 输入队列中的帧数，不是扬声器延迟或已听到的进度。
预混合数据会使音量/停止/暂停等源控制有队列延迟；设备 `pause` / `clear` 与源暂停分开管理。

节点播放通过 `integration/audio.SceneAudio.play` 建立，循环中先 `sync(tree, mixer)`，再 pump。
场景暂停/PROCESS_ALWAYS 控制尚未混合的播放时间；排队删除、释放、节点/播放槽复用会清理绑定，隐藏节点不自动静音。
绑定必须配合同一棵树和同一个混音器使用。替换先创建新播放，容量不足时拒绝并保留旧播放。

2D/3D 源可在混音前显式调用 `SceneAudio.spatial_2d` / `spatial_3d`，传入声源节点、监听者节点、最大距离和基础音量。
位置和监听者右轴使用完整世界变换；距离增益为 `max(0, 1 - distance / maximum)^2`，方向投影转换为左右声像。
纯参数函数在 `audio/mixer`，不依赖场景。当前是距离衰减与立体声 balance，没有 HRTF、遮挡、Doppler 或环绕声编码。
压缩音乐、异步文件/解码任务、音效 DSP、曲线自动化、设备热插拔恢复与音频调试面板仍待实现。

```sh
make audio-test       # 不需要 GPU；包含纯混音/格式隔离与显式 dummy 测试
make audio-smoke      # 默认设备运行静态/流式示例；无设备时明确失败
```

### WAV 流式音乐与淡化

`make demo-audio-stream` 运行两个有界 WAV 流，在中途从左侧声源交叉淡化到右侧声源；
默认五秒，可使用 `--seconds 10 --file path/to/music.wav`。示例使用当前线程补充源数据，未实现后台解码任务。

```xu
music #"github.com/xulang-org/nexus/integration/audio_stream"

$track := music.open($&mixer, "music.wav", 8192, true) >>>
track.refill($&mixer, 4096) >>>
voice := mixer.play_stream(track.source_id(), music_bus, 0.0, 0.0) >>>
mixer.fade_volume(voice, 0.5, 4800, false) >>>
// 循环中先 refill，再 audio.pump；48 kHz 输出下 4800 帧为 0.1 秒。
// 离开时 track.close(mixer)，释放源缓冲并关闭文件。
```

[`examples/audio_stream/main.xu`](../examples/audio_stream/main.xu) 给出预填充、循环、交叉淡化和退出的完整顺序。
节点也可通过 `SceneAudio.play_stream` 绑定流式播放，沿用暂停、删除和空间参数更新规则。

- `formats/wav.LayoutParser` 同时服务静态加载与流式读取，校验 RIFF/块范围、编码、速率和数据对齐；`decode_samples` 是唯一的 PCM 归一化实现。
- `assets/audio.WavReader` 持有同一个文件描述符，只读取最多 4096 帧/32768 字节的范围；可跳过大数据区，源文件最大 2 GiB。路径原子替换不会切换已经打开的描述符。
- `audio/mixer` 最多八个 PCM 流，每流只有一个播放消费者；容量为 2...65536 帧，总计最多 524288 个缓冲样本。当前 SDK 使用 int64，环形样本存储最多 4 MiB，独立于静态片段和设备队列预算。
- 每次 feed/refill 最多 4096 帧，先完成样本校验、解码和容量检查再写入；失败不推进逻辑文件游标。较短循环最多缓存 4096 帧，避免每个极短循环都执行文件读取；缓存预算与环形缓冲分开，每个生产者最多 8192 个样本。
- 循环由生产者衔接 PCM 数据，跨块保留插值所需样本；EOF 显式封口。欠载时只有该声源补静音并冻结游标/淡化，其他声源继续；`MixBlock.underruns` / `PumpReport.underruns` 报告该块的欠载声源数/本次提交块计数之和。
- 混音 `prepare` 不消费环形缓冲，只有成功提交后 `commit` 才前移读取边界；成功追加数据或改变播放控制会使旧预览块失效。离线 `render` 返回样本，需要欠载诊断时使用 prepare/commit。
- `fade_volume` 的时长使用输出采样帧，独立于混音块大小；可在结束时停止。`crossfade` 同时安排旧声源淡出停止、新声源从零淡入。目标音量为 0.001 精度，样本之间按浮点线性插值；暂停和欠载冻结该声源的淡化，mute 只对已有可播放数据继续推进。

流式文件在打开期间应保持内容不可变。读取时检测总长度变化和短读；这不是整文件快照，也不承诺检测同一 inode 内相同长度的内容改写。
文件 I/O 发生在调用 refill 的线程，可能阻塞，不在 SDL 实时线程执行。欠载计数只描述源缓冲，不代表检测到了设备硬件队列欠载。
`MusicStream` 拥有文件描述符，PCM 环形缓冲由 mixer 拥有；须对同一 mixer 调用 `close(mixer)` 释放两者，单纯丢弃生产者只会自动关闭文件。
停止后重新 `play_stream` 从当前缓冲头继续。WAV 定位与重播接口如下；压缩格式解码尚未实现。

### 定位与重播

静态片段使用 `Mixer.seek_voice(voice, source_frame)` / `seek_voice_seconds(voice, seconds)`，
流式 WAV 使用生产者的 `seek_frames(mixer, frame)` / `seek_seconds(mixer, seconds)`。
流式定位从目标位置准备最多 4096 帧，成功读取、解码、校验后才替换原环形缓冲并重置消费游标；旧 MixBlock 随之失效。
失败保留原 PCM、逻辑文件游标、播放状态、淡化和有效预览块。已打开的描述符仍固定，定位不会重新打开路径。

```xu
actual_frame := track.seek_seconds($&mixer, 0.5) >>>
position := track.position_seconds(&mixer) >>>
duration := track.duration_seconds()
track.restart($&mixer) >>>
```

- 定位范围包含文件末尾，时间按源采样率舍入到最近帧（中点取偶数）；方法返回实际目标源帧。循环音源定位到末尾会规范化为帧零。
- seek 保留播放/停止、暂停、总线、声像和当前音量，取消后续淡化及 fade-stop；当前音量在淡化步长之间也保持原精度，不重新量化成 0.001。
- 非循环音源定位到 EOF 立即停止；向前定位不会隐式启动已经停止的声音。`Mixer.restart_voice` / `MusicStream.restart` 从头恢复现有播放句柄，同时保留暂停和当前音量；如果音量已经淡到零，重播也保留零音量，须另行设置音量或淡入。
- 流式 restart 要求消费句柄仍有效；槽位已被其他声音复用时拒绝，不会控制复用的新声音。重新播放可先 seek，再使用 `play_stream` 或 `SceneAudio.play_stream` 建立新消费/节点绑定；restart 不会恢复已被场景 sync 清除的绑定。
- `read_position` 是生产者预读位置；`position_seconds` 是混音器已提交的源位置，包含已排队的输出，并非扬声器正在播放的位置。旧消费者槽复用后仍保留源最后提交的位置。
- 源 seek 不修改共享设备队列，已提交的音频按顺序播放，新位置在后续混音生效。若应用显式 pause/clear 输出队列，会影响该队列中的所有声源，且不会回滚其他源的混音进度。

运行 `make demo-audio-seek`，或 `./build/audio-stream --seconds 5 --seek-frame 12000`，
可观察同一播放 ID 的定位、从头重播和后续交叉淡化。只对 WAV/PCM 提供同步定位；异步读取/解码仍待实现。
不要将 `MusicStream` 持有的 source 单独 feed/reset；生产者需要统一维护文件位置与环形缓冲。

静态、流式、原生设备与文件操作的预算分别受限；本次没有引入新的 Xu 标准库或 C 混音代码。
## XuScript 标量脚本与开发热重载

`make demo-script` 会构建独立 Xu 编译工具、编译发送/接收两个脚本，随后启动游戏和两个源码轮询器。
运行时修改 [`examples/script_reload/player.xus`](../examples/script_reload/player.xus) 中的 `speed := 180.0`，
例如改为 `360.0`，保存后角色行为在固定更新边界切换；位置、脚本持久字段和成功回调计数保留。
A/D 或方向键移动，Space 暂停，Esc 退出。顶部块数表示模块 epoch，底部条表示持续累积的回调计数。
最下方的小方块是独立的 MovementIndicator 节点，由脚本的 `moved` 信号驱动；速度改变时指示位置随事件数值改变。
它的处理函数位于 [`examples/script_reload/indicator.xus`](../examples/script_reload/indicator.xus)；
将 `value * 30.0` 改为 `value * 60.0` 可热替换接收逻辑，同时保留累计事件数。

```sh
make demo-script

# 也可独立检查/构建，再在另一终端运行源码轮询器
make script-tool
./build/xu-nexus-script check examples/script_reload/player.xus examples/script_reload/player.schema.json
./build/xu-nexus-script build examples/script_reload/player.xus examples/script_reload/player.schema.json build/player.xubc
./build/xu-nexus-script build examples/script_reload/indicator.xus examples/script_reload/indicator.schema.json build/indicator.xubc
python3 tools/watch_script.py --tool build/xu-nexus-script \
  --source examples/script_reload/player.xus --schema examples/script_reload/player.schema.json \
  --output build/player.xubc
```

首个 profile 为 `xu-scalar-v1`。编译工具直接复用 SDK 的 `xu/scanner`、`xu/parser`、公开 AST 常量，
再做标量 profile 类型/作用域检查与寄存器指令生成，没有复制一套 Xu 解析器。
SDK 前端在语法错误时会结束进程，因此源码编译由独立子进程执行；游戏只加载、验证并解释编译产物。
每个开发轮询器每 200 ms 检查一个源码和一个 JSON 元数据文件，读取有界快照，编译超时为 5 秒。
编译失败不覆盖现有产物；成功后在同目录写临时文件并重命名发布。退出集成示例会清理其轮询器/编译子进程。

脚本使用真实 Xu 语法，例如：

```xu
@scripts/player

pub struct Player {
    pub ticks f64
    pub distance f64
}

fn (self $&Player) physics_process(delta f64, axis f64) f64 {
    self.ticks += 1.0
    movement := axis * 180.0 * delta
    self.distance += movement
    emit_signal("moved", movement)
    << movement
}
```

`player.schema.json` 显式声明 profile、模块/类，以及每个字段的稳定 ID、名称、`f64` 类型和初值。
示例中 ID 1 为 ticks、ID 2 为 distance；distance 是累计请求位移，实际碰撞与节点移动由 Xu 宿主完成。
本版使用 JSON 的严格数值访问器校验元数据；尚未实现方案中的 XUN 元数据适配。
可选的 `signals` 数组声明信号 ID 和名称，例如 `"signals": [{"id": 1, "name": "moved"}]`。
可选的 `handlers` 数组声明处理函数 ID 和名称，例如 `"handlers": [{"id": 1, "name": "on_moved"}]`。
字段、信号、处理函数使用各自独立的 ID 空间；未声明 `signals` / `handlers` 的现有源码仍可编译。

| 项目 | `xu-scalar-v1` 的实际范围 |
| --- | --- |
| 入口 | 一个状态 struct；可选的 `physics_process(delta f64, axis f64) f64`，以及最多 16 个 schema 声明的 `handler(value f64) f64`；至少一个回调 |
| 状态 | 仅 f64 字段，按稳定 ID 持久化；bool 只用于局部变量/条件寄存器 |
| 表达式 | f64 字面量、局部变量、`self.field`、加减乘除、负号、浮点比较、布尔 `!`、短路 `&&` / `||` |
| 语句 | 不可变/`$` 可变局部变量、显式 f64/bool 局部类型、赋值/复合赋值、if/else-if/else、while、返回 |
| 信号 | 作为独立语句调用 `emit_signal("名称", f64值)`；名称必须是 schema 中声明的字符串字面量，事件在成功回调后延迟交给宿主 |
| 暂未支持 | int/通用字符串/数组/字典/对象字段、导入、脚本中的普通函数/方法调用、泛型/生存期标注、局部同名遮蔽、for、循环跳出/继续、异常语法、void 处理函数、协程和脚本堆/GC |
| 运算语义 | 所有 f64 数值须有限且绝对值 ≤ 1e9；除零/越界是 VM 错误；数字字面量写作 `1.0`，不做 int 隐式转换 |
| 宿主边界 | 不暴露原生句柄、引擎借用或文件/网络调用；physics 参数 delta 为 0...0.25、axis 为 -1...1、结果绝对值最多 1024；信号处理函数的参数/结果仍受标量 ≤ 1e9 约束，派发器忽略返回值 |

每源码/元数据最多 16 KiB，最多 8,192 token / 4,096 AST 节点 / 64 层编译嵌套；
每模块最多 32 个字段、32 个信号、17 个回调、合计 256 个寄存器/常量、2,048 条指令、128 KiB 编译产物。
产物采用标准 `XUSCRIPT-1` 头（解码兼容旧版 `XUNEXUS-SCRIPT-1` 头）和严格 JSON 寄存器指令，是便于检查的可移植文本格式，尚未承诺稳定发布 ABI。
字节码格式固定为 1，包含函数范围和稳定处理函数身份；不读取开发中间格式。运行 `make demo-script` 可构建工具、游戏和产物。
装载器校验格式/profile/API、字段、全部指令和操作数类型/范围、跳转、保留字和源码位置；不依赖“工具输出一定正确”。
函数范围须完整、连续、无重叠地覆盖代码，每个函数以 return 结束，跳转不能越过本函数范围。
每次进入回调都创建独立的临时寄存器状态，只有参数被初始化；局部变量不会在回调之间泄露。
VM 再检查未初始化寄存器读取和每步执行预算。NodeScript 默认每次回调最多 4,096 条指令；底层 VM 允许 1...100,000 的显式预算。

回调先在字段副本和临时事件队列中执行，仅在成功返回且满足宿主结果上限后提交。
除零、标量越界、无限循环预算耗尽、事件超限等失败不改变字段、已有事件或成功调用计数。
示例将脚本错误隔离为本帧零位移并继续输入/渲染，输出一次诊断；可以修复脚本后继续重载。

重载是同步调用之间的一次内存切换：先验证候选和完整状态迁移，再替换代码、状态及 epoch。
相同 ID 的字段保留旧值，改名/重排仍保留；新增字段取纯初值，删除字段被移除并将 ID 标为退役。
退役 ID 不允许重新使用；删除字段后直接退回包含该 ID 的旧 schema 会被拒绝，尚无 schema 回滚适配器。
修改已有字段的默认值不会覆盖其当前值；只修改函数体可正常往返重载。相同产物不重复增加 epoch。
每实例最多分别保留 4,096 个退役字段 ID、退役信号 ID 和退役处理函数 ID。
模块/类身份不匹配、产物非法、迁移失败时保持原实现和状态。
通过结构检查的代码仍可能发生运行时业务错误，按上述回调失败策略处理，不承诺自动回滚已激活模块。

节点暂停或排队删除时不执行 physics 回调；释放后旧节点 ID 不会绑定到复用的节点槽。
NodeScript 必须始终配合同一棵树使用，尚无跨世界 NodeRef、完整生命周期回调、依赖闭包或多模块更新事务。

低层 NodeScript 仍支持 `script.connect(&tree, "moved", target, "on_moved")` 建立连接，再在更新边界调用
`script.collect_signals(&tree)` 取得 `SignalDelivery`，由显式 Xu 代码按 handler 分派。
该接口的 handler 是路由键，调用者负责分派；也可用 `NodeScript.receive_signal` 调用经声明的处理函数 ID。
不会在 VM 内调用宿主或递归进入其他脚本。

每次回调最多发出 32 个事件，实例待取队列最多 128 个，单个 NodeScript 最多 32 个连接；
超出事件额度使整个本次回调失败，超出连接额度明确报错。
`collect_signals` 将事件仅取出一次，按发出顺序、再按连接建立顺序展开，单批最多 4,096 条投递。
没有连接的事件也会被取走。重复建立相同的信号/目标/handler 连接会返回原连接 ID；连接 ID 不复用。
`disconnect(id)` 返回是否删除；`prune_connections` 可主动清理失效连接。
连接列表在收集时确定；收集前新增或断开连接，也会影响已提交但尚未收集的事件。

信号同 ID 改名/重排后连接保留；成功重载删除信号时清除其连接、退役其 ID，再引入旧 ID 会被拒绝。
重载前已提交的事件保留原 epoch、回调序号、ID 和数值；仍有连接时可投递，信号已删除时丢弃。
收集时清理已排队删除/释放的源和目标，generation ID 防止复用节点槽接收旧事件。
已提交事件不受后续暂停影响，目标 process mode 也不阻止投递。
已收集的投递是连接快照，之后断开连接不撤销该快照；处理前若场景发生变更，应重新调用 `delivery.is_live(&tree)` 检查两端节点。

`SceneScripts` 进一步拥有节点脚本和连接，并自动派发到脚本处理函数；示例的指示器已使用此路径。
它支持 1...32 个脚本槽，同一管理器内每个节点只允许一个脚本；attachment ID 带 generation，
同节点卸载并重新挂脚本后也会生成不同 ID。ID 仅属于当前管理器，管理器始终配合同一 SceneTree、同一 owner 线程使用。

```xu
$scripts := host.new_scene_scripts(8) >>>
source := scripts.attach(&tree, actor, player_program) >>>
receiver := scripts.attach(&tree, indicator, indicator_program) >>>
scripts.connect(&tree, source, "moved", receiver, "on_moved") >>>
scripts.physics_process(&tree, source, delta, axis) >>>
report := scripts.dispatch(&tree, host.DEFAULT_DISPATCH_LIMIT) >>>
```

处理函数仍使用 Xu 方法语法，例如 `fn (self $&Indicator) on_moved(value f64) f64`。
`SceneScripts.connect` 在两端解析稳定信号/处理函数 ID，连接在双方改名/函数重排后保留；
删除处理函数会清理连接并退役其 ID。`reload` 支持按 attachment 单独重载，开发包的 `DevelopmentFile.poll_scene` 负责文件轮询后重载，
`epoch` / `calls` / `state` 查询各自实例，`detach` / `prune` 处理卸载和节点生命周期。

管理器全局最多 32 条连接，单个实例待取事件仍最多 128 个，因此一次收集最多 4,096 条投递。
每次 `dispatch` 默认示例传入 64，最多允许 128 次尝试；每个处理函数最多执行 4,096 条指令。
按槽位、该源的事件顺序、连接顺序收集；已有队列优先处理，未处理完时不收集新事件。
只有进入时队列为空才收集新一批，处理函数发出的信号留到后续 dispatch；本轮不会递归执行新事件。
反馈环仍可持续到后续帧，调用方应在固定更新边界按预算调用 dispatch；这不是整个事件图的自动终止保证。

每个回调独立提交：接收失败不会撤销已成功的发送回调，失败投递消耗一次尝试且不重试，其他投递继续。
`DispatchReport` 返回 collected/attempted/delivered/rejected/dropped/remaining/deferred_events 和首个错误；
示例显示错误但继续渲染。暂停不取消已提交事件；排队删除/卸载的两端、已删除的处理函数会使待派发快照丢弃。
已收集队列是连接快照，断开连接影响未来收集；attachment generation 检查防止旧消息进入重挂的新脚本。

生产内容分发、签名/反重放、A/B 持久恢复、源映射调试器和资源热替换仍待实现。
`.xus` 与元数据是源码；`.xubc`、临时文件、测试和截图保持忽略。

分包：领域无关的 `#script/bytecode`、`#script/vm`、`#script/compiler` 与 `#script/aot` 已提升入 Xu 标准库（其中 `#script/compiler` 与 `#script/aot` 仅限引擎 `toolchain` 层导入）；
引擎侧保留 `script/abi`（宿主调用 ABI 常量）、`script/host`（绑定场景暂停/删除、协同协程与节点信号）、`script/development`（开发态文件轮询更新）与 `script/profile`（引擎专属 `HostIntrinsic` 注册表）。文件有界快照与原子发布隔离在 `internal/file_snapshot`。
## 基础 3D 物理

`github.com/xulang-org/nexus/physics3d` 以 +Y 为上方，复用 `foundation/math.Aabb3` 和向量。调用方按固定时间步计算位移，将碰撞结果写回角色或节点。查询在 CPU 上执行，碰撞体由调用方传入。

| 接口 | 行为 |
| --- | --- |
| `raycast(origin, direction, distance, &solids)` | 按指定世界距离返回最近的静态盒，以及命中点和法线。同距离返回输入靠前的盒。起点在盒内或表面时距离和法线为零，未命中时 `collider == -1`。 |
| `sweep_aabb(body, motion, solid)` | 沿整段位移查询首次阻挡，`time` 为 0 至 1 的比例。支持高速越过薄墙的检测，纯擦边可通过。起始重叠通过 `started_overlapping` 返回。 |
| `move_and_slide(body, motion, &solids)` | 返回最终包围盒和实际位移。碰撞时移除法线方向的位移，沿接触面继续运动。`on_floor`、`on_wall`、`on_ceiling` 表示本次运动中的接触。起始盒与静态盒重叠时报错。 |

查询坐标限制在各轴 ±10⁹，盒的三个轴均须具有正长度。多个静态盒的查询最多接受 4096 个碰撞体并线性扫描。

`StaticWorld3D.move_character` 为轴对齐盒角色提供独立的实体和触发区掩码、地面探测及上台阶。触发区查询返回步进结束时相交的索引。

```sh
make physics3d-test physics3d-gpu-test
make demo-physics3d
```

交互示例支持方向键移动、Space 重置、Esc 退出。自动样例以 60 Hz 运行 120 帧，检查落地、薄墙阻挡、贴墙滑动与射线命中，并把最终 Metal 画面保存到 `build/physics3d.png`。 [示例源码](../examples/physics_3d/main.xu)

### 胶囊体与斜坡

`capsule_3d(center, radius, half_segment)` 构造直立胶囊体，总高度为 `2 * (radius + half_segment)`。半径至少 `0.0001`，`half_segment == 0` 表示球。`sweep_capsule_box` 和 `sweep_capsule_ramp` 沿整段位移查询首次阻挡，返回归一化时间、法线和起始重叠状态。接触采用 `0.000001` 世界单位容差。

`StaticRamp3D` 是由 AABB 定义边界的实体三棱柱。沿 ±X 或 ±Z 从最低点线性升至最高点，另一水平轴保持等宽。升高与水平长度至少为 `0.0001`。扫掠按斜面、侧边与圆角接触计算。

`CapsuleWorld3D.move_capsule` 接收独立的实体和触发区掩码。`min_floor_y` 是可行走坡角的余弦，范围为 `[0.1, 1]`。可行走坡面保留水平输入，陡坡阻止上攀。`floor_ramp` 返回当前支撑斜坡的索引，盒面或腾空时为 `-1`。角色离地前可用 `ground_snap` 沿短距离向下贴地，主动向上位移时跳过吸附。静态盒上台阶验证头部空间、水平路径和可行走落点。单帧到不了圆角后的落点时，可沿原输入方向额外前探至多半径的一半，且不会超过配置的台阶高度。

世界合计最多 4096 个盒、斜坡与任意三角面。触发区是轴对齐盒，在移动终点与实际胶囊体检查重叠。`make physics3d-test` 覆盖高速薄墙、圆角擦过、四向斜坡、任意 3D 三角面扫掠与网格行走、地面接缝、上下坡、陡坡限制、台阶净空、跳离地面和异常输入。

### 任意 3D 三角面与动态刚体

`StaticTriangle3D`（`static_triangle_3d` / `transform_triangle_3d`）描述任意朝向的非退化 3D 静态三角碰撞面，支持精确 Voronoi 最近点 `closest_point_triangle`、双面射线 `raycast_triangles` 以及直立胶囊体/球体连续扫掠 `sweep_capsule_triangle`。通过 `new_capsule_mesh_world(boxes, ramps, triangles)` 可将任意角度斜坡、墙体或网格三角面接入 `CapsuleWorld3D.move_capsule`（`floor_triangle` 返回当前支撑三角面索引）。

`RigidWorld3D`（`new_rigid_world`）提供纯 CPU 的平移式 3D 动态刚体与运动学刚体模拟，最多容纳 `MAX_RIGID_BODIES = 256` 个刚体（`dynamic_sphere_3d`、`dynamic_box_3d`、`kinematic_sphere_3d`、`kinematic_box_3d`）：
- **宽相位与 CCD**：静态碰撞体预计算包围盒，动态刚体高速位移超过半尺寸 0.5 倍时自动执行连续防穿透扫掠（支持薄盒、斜坡与零厚度任意三角面）。
- **窄相位与迭代冲量求解**：支持球-盒、球-斜坡、球-三角面、盒-盒、盒-斜坡（4 轴 SAT）、盒-任意三角面（13 轴 SAT）以及刚体间（球-球、球-盒、盒-盒）碰撞；求解器采用累积冲量限幅、静止接触阈值防抖、3D 各向同性库仑摩擦锥与分离冲量位置投影（支持多盒稳定堆叠）。
- **休眠、唤醒与查询**：静止受支撑刚体自动进入休眠，外力/冲量/位置改动或高速撞击自动沿接触岛链唤醒；支持双向层掩码过滤、触发区查询 `body_triggers` 及覆盖静态盒/斜坡/三角面与动态刚体的统一射线 `raycast_all`。刚体旋转惯量/角动量、关节约束与通用物理组件场景持久化待后续实现。

`examples/physics_3d/main.xu` 同时驱动运动学玩家盒与包含斜向 3D 三角斜坡、动态球体及双层堆叠箱体的 `RigidWorld3D`。`make physics3d-test` 回归覆盖 7 区域最近点、旋转三角斜坡行走、自由落体回弹、弹性与不等质量动量守恒、高低摩擦斜坡、300 m/s CCD 防穿透、三盒堆叠休眠与岛链唤醒、运动学推挤、层掩码隔离、统一射线与异常参数拒绝。
## 可玩 3D 关卡与性能基线

```sh
make demo-character-course
make character-course-test
make benchmark-course benchmark-webgl
```

方向键移动、Space 跳跃、R 重开、Esc 退出。样例从 `.xuscene` 读取静态盒和斜坡，使用胶囊体角色、第三人称跟随相机和待机、移动、腾空三种程序化姿态。240 帧 Metal 自动验收要求沿斜坡上行、爬过两级台阶、跳过缺口并接触终点，同时覆盖三种姿态。截图位于 `build/character-course.png`。 [关卡项目](../examples/character_course/project.json)

`benchmark-course` 先构建项目，再使用同一条路线采样。原始帧数据保存到 `build/nexus-benchmark/frames.csv`。`report.json` 记录热身后通关前的 p50/p95/p99 墙钟帧时间、CPU 模拟和编码耗时、呈现等待、首次出帧、绘制数、三角形计数及 macOS/Linux 子进程峰值 RSS。呈现等待包括排队和同步，GPU 执行计时需要后端时间戳。

`benchmark-webgl` 用 Node.js 分别测量微信小程序与抖音小游戏的 3D Wasm 加载、3000 次相机更新和线性内存，写入 `build/nexus-benchmark/webgl-wasm.json`。这一基线覆盖本地 Wasm 与帧包生成。宿主 GPU、应用进程内存和真机帧时间单独验收。
## XACP (智能体自动化控制)

本库原生内置了对 **Xu Agent Control Protocol (XACP)** 的完整支持，模块路径为 `github.com/xulang-org/nexus/xacp`。外部 AI 智能体（Agent）、自动化测试套件或调试器可以通过标准 XACP/1 TCP 协议帧连接正在运行的游戏，实现对场景状态的高精度无感检测与闭环控制。

### 核心支持功能

| XACP 操作 | 对应能力 | 说明 |
| --- | --- | --- |
| `xacp.hello` | 握手与权限协商 | 强校验 `ver: !ver 1.0.0`、`XU_XACP_TOKEN`（无令牌默认仅 `PERM_INFO=1`；配令牌默认 `15`、`XU_XACP_ALLOW_RAW=1` 允许 `31`）与跨连接 SHA-256 Nonce 防重放 |
| `proc.status` | 运行健康探测 | 返回进程 PID 与 `OPEN` 状态（`PERM_INFO`） |
| `proc.output` | 日志与输出分页 | 分页读取受控环形输出缓冲或 `foundation/diagnostics.Logger` 日志流，严格 XUN v0.2.0-dev（`!b64` / 引号）编码并按帧上限自动缩页（`PERM_PROCESS`） |
| `ui.tree` | 场景与 UI 树序列化 | 支持 `scope`（`scene`/`ui`/`all`）、`node` 子树过滤、`focused_only`、`revision`、合法 `!f` 浮点与路径脱敏（`PERM_UI_READ`） |
| `ui.input` | 全量虚拟输入注入 | 支持键盘、`pointer_move`/`pointer_down`/`pointer_up`、`scroll` 与修饰键，返回消费动作列表并写入事件环（`PERM_UI_MUTATE`） |
| `ui.act` | 仿真与控件行为控制 | 支持 `pause`/`unpause` 及 UI 控件 `focus`/`click`/`set_checked`/`set_text`/`set_value`（`PERM_UI_MUTATE`） |
| `ui.record` | 有界 XAR1 录制 | 拉取式 XAR1 采样：`events` 排出 128 条交互/动作事件环（空环回退当前状态），`frames` 输出画布尺寸与帧号元数据（`PERM_UI_READ`） |
| `nexus.step` | 逐帧步进控制 | 支持暂停状态下推进 `N` 物理帧，支持 `wait: !b true` 在步进完成后再回包（`PERM_UI_MUTATE`） |
| `nexus.state` | 引擎指标快照 | 查询帧号、`revision`、节点计数、鼠标坐标；接入 `poll_full` 后含 `FrameProfiler` FPS/耗时与日志数（`PERM_INFO`） |
| `nexus.cvar` | 运行时调试控制台 | 接入 `poll_full` 后可直接执行 `CVarRegistry` 查询/赋值/命令（`PERM_UI_MUTATE`） |
| `ui.screenshot` | 渲染周期同步截图 | 在 `present()` 前捕获画面，支持 `inline_b64` 帧预算检查、脱敏 basename `file` 模式及 `reject_screenshot` 错误反馈（`PERM_UI_READ`） |

> 响应体严格遵循 **XUN v0.2.0-dev**（含换行/制表符/二进制字节的标量使用 `!b64` 标签，客户端可用 `xacp.decode_scalar` 解码），未握手直接发送其他操作会返回 `hello_required` 并断开连接。

### 快速启用

启动示例游戏或编辑器并暴露 XACP 端口：
```sh
# 无令牌默认仅授予 PERM_INFO（可查 proc.status / nexus.state）
./build/arena --xacp-tcp

# 配置 XU_XACP_TOKEN 开启完整 UI/输入/截屏/录制控制，并使用 xu xacp call 联调
XU_XACP_TOKEN=dev-secret ./build/arena --xacp-port 20000
xu xacp call --token dev-secret 20000 ui.tree 'scope: "all"'
xu xacp call --token dev-secret --save-png /tmp/frame.png 20000 ui.screenshot 'win: !i 1'
```

在自定义游戏中接入：
```xu
xacp #"github.com/xulang-org/nexus/xacp"

// 1. 初始化控制实例（例如监听 19876）
$ctrl := xacp.attach_tcp(19876)

// 2. 在游戏主循环中轮询（或使用 ctrl.poll_full 接入 Logger/CVar/FrameProfiler）
while !quit {
    input.begin_frame()
    if ctrl.is_open() {
        ctrl.set_frame(frame_number)
        for _ in 0:8 {
            if !ctrl.poll($&tree, $&input) { <- }
        }
        if ctrl.screenshot_requested() {
            shot_path := "build/shot.png"
            renderer.capture(shot_path + "") >>> (err) {
                ctrl.reject_screenshot("capture failed: " + err.msg())
            }
            if ctrl.screenshot_requested() {
                ctrl.fulfill_screenshot(renderer.width() >>>, renderer.height() >>>, shot_path)
            }
        }
    }
    // ... 原有事件轮询、物理步进与渲染流程 ...
    if ctrl.is_open() { _ := ctrl.complete_step_if_done(tree.paused) }
}
```

### 运行 XACP 回归测试

```sh
# 运行全部 18 组 XACP 协议端到端集成测试（含严格 XUN v0.2.0-dev 往返解析）
make xacp-test
```
## 核心子系统强化（Spatial Audio 2.0 / 多手柄 / 本地化 i18n / 性能门槛 / ASM 序列化）

- **3D 空间音频 2.0 (`audio/mixer`)**：在 `spatial.xu` 与 `mod.xu` 中实现反平方/指数/线性三种衰减模型、多普勒频移、多 AABB 声学遮挡率计算、Woodworth 球面头模双耳 ITD/ILD 与耳背滚降，并在混音器中支持逐音轨浮点音高、样本级双耳延迟与单极点 IIR 头影遮挡低通滤波器。
- **多手柄热插拔与输入缓冲 (`input/gamepad.xu`)**：`GamepadManager` 支持 4 路手柄连接/断开事件、Xbox/PlayStation/Switch/Steam Deck 模板同步至 `InputMap`、径向死区与幂曲线整形，以及支持土狼时间与出招搓招序列匹配的 `InputBuffer`。
- **多语言本地化 (`resources/i18n` + `i18n`)**：支持 BCP-47 语言标签规范化与回退链（如 `zh-Hans-CN -> zh-Hans -> zh -> en-US -> en`）、RTL 检测、单复数词、参数模板插值、JSON/RFC-4180 CSV 目录编解码与运行时热切换。
- **性能回归门槛 (`timing/budget.xu`) & 状态机序列化 (`animation/skeletal/serialize.xu`)**：提供 4 档平台性能预算（Desktop 60 / Console 120 / Switch Handheld 30 / Mobile 60）及相对基线 `p95`/`avg` 回归判定，以及完整覆盖 1D/2D 混合空间、转换条件、事件与 Root Motion 的骨骼动画状态机 JSON 编解码。

```sh
make spatial-audio-test gamepad-test i18n-test anim-serialize-budget-test
```
