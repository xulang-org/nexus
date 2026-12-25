# Nexus Engine Releases

## v0.1.10

Aligns all 53 manifests and toolchain gates with **Xu SDK v0.20.27**, adds the unified WebGL `NX3D` v1 pipeline & SDK, delivers a four-pipeline material/lighting parity gate, pure-Xu KTX2/DDS compressed texture codecs with async VFS streaming, editor `PrefabInstance` visual diff/revert & ASM/timeline curve editing, and a XuScript debugger with Argus XACP/MCP introspection.

### Highlights

- **Xu SDK v0.20.27 Alignment**: Pins all 53 `xu.xun` manifests, `resources/project/mod.xu`, `tests/phone_isometric_checks.py`, and release docs to **Xu `0.20.27`**.
- **Unified WebGL `NX3D` v1 Pipeline, Dual-Format SDK & Xiaozhan Runtime**: Adds unified `NX3D` v1 3D WebGL pipeline, dual-format (IIFE + ESM) WebGL SDK, Douyin Xiaozhan runtime, `.xuhead` parametric anatomical head studio (`xuhead.studio`), and generic `NX2D` splash.
- **Addons, Horizon WebView Host & Power Telemetry**: Adds drop-in project addons discovery (`nexus-project addons`), Horizon WebView surface host, and power telemetry helpers.
- **Four-Pipeline Material & Lighting Parity Gate**: Adds `integration/agent/render_parity.xu`, `tests/render_parity_checks.xu`, `make render-parity-test`, CLI `nexus-project render-parity`, and MCP tool `material.parity` verifying consistency across CPU Soft-HDR, CPU SAH-BVH Path Tracer, WebGL `NX3D` v1, and optional hardware GPU PBR.
- **Pure-Xu KTX2/DDS Compressed Textures & VFS Streaming**: Adds `resources/image/compressed.xu`, `formats/ktx2/{mod,dds}.xu`, and `rendering/three_d/texture_compressed3d.xu` supporting BC1/BC3/BC5/BC7, ETC2 RGB8/EAC RGBA8, and ASTC 4×4 LDR with zero-transcode hardware BCn upload, transparent RGBA8 fallback, and async `AssetVfs` / `StreamingManager3D` streaming.
- **Editor Productivity (`cmd/project_editor`)**: Adds `PrefabInstance` multi-override upsert/revert and visual diff summary (`[Δ]` overrides and `[!]` missing-target orphans) plus `animation/timeline/serialize.xu` (`nexus.timeline` JSON) and the `STAGE_MODE_ANIM` skeletal state-machine & timeline curve/event scrubber canvas.
- **XuScript Debugger & Argus XACP/MCP Introspection**: Adds `script/host/debug.xu` (37-opcode disassembler, line/function/host-call breakpoints, field watchpoints, trap `line:col` + disassembly capture, and coroutine/slot inspection), XACP ops `nexus.script.inspect` & `nexus.script.breakpoint`, `integration/inspect` collectors/command applier, CLI `nexus-project script-inspect`, and MCP tool `script.inspect` (22 MCP tools total).

## v0.1.9

Adds a Talos-inspired AI-Native closed-loop developer workflow across `input`, `integration/world`, `xacp`, `integration/inspect`, `integration/agent`, `cmd/nexus_mcp`, `cmd/project`, and `cmd/project_editor`, adds a deterministic CPU SAH-BVH path tracer and procedural CAD/CSG/character/garment/hair studio with glTF export, hardens the WebAssembly host-guest boundary, and aligns with **Xu SDK v0.20.5**.

### Highlights

- **Deterministic Simulation, State Fingerprinting & `InputTape` v2**: Adds `TAPE_VERSION_V2` metadata and SHA-256 checkpoints to `input/replay.xu`, plus deterministic PRNG, `step_fixed()`, canonical `state_fingerprint()`, and `DeterministicReplaySession` in `integration/world`.
- **Argus Deep Subsystem Inspection & Parallel Headless XACP**: Adds read-only collectors (`integration/inspect`), 7 new XACP ops (`nexus.physics.inspect`, `nexus.anim.inspect`, `nexus.ecs.query`, `nexus.frame.profile`, `nexus.determinism.state`, `nexus.replay.load`, `nexus.replay.step`), and `xacp.parse_headless_cli()` supporting ephemeral `--xacp-port 0` for concurrent headless instances.
- **Agent Workflow Core (`integration/agent`)**: Adds semantic `scene.patch` (with `dry_run` diff preview and attachment remapping), unified `critic.check` (doctor + transforms + PBR energy conservation + physics + budget warnings), deterministic headless NavMesh `critic.play` (unreachable goal, softlock, bounds, silent audio, and replay determinism verification), and pure-CPU multi-lighting HDR `material.compare` (`afternoon_sun` / `backlight` / `dusk`).
- **Native MCP Server (`cmd/nexus_mcp`) & CLI Integration**: Adds standalone stdio JSON-RPC 2.0 `nexus-mcp` (8 tools + 4 recipe resources) and `critic` / `scene-patch` / `material-compare` subcommands on `nexus-project`.
- **Editor Activity Feed & One-Click Revert (`cmd/project_editor`)**: Adds bounded 64-entry `ActivityFeed` with semantic `.xuscene` diff summaries and idempotent rollback exposed via XACP node `900025` (`activity:revert_last`).
- **CPU SAH-BVH Path Tracer, À-Trous Denoiser & AgX Display Transform**: Adds `rendering/three_d/soft_pathtrace3d.xu`, `soft_pathtrace_bvh3d.xu`, `soft_pathtrace_denoise3d.xu`, and `soft_hdr_stylized3d.xu` with G-buffer edge-avoiding À-Trous wavelet denoising and Troy Sobotka / Blender 4.0 AgX tone mapping.
- **Procedural CAD/CSG, Character/Garment/Hair Studio & glTF Export**: Adds `modeling/cad_ops.xu`, `cad_modifiers.xu`, `csg_fast.xu`, `character_anatomy.xu`, `character_skeleton.xu`, `garment_drape.xu`, `hair_groom.xu`, `topology_audit.xu`, `physics3d/softbody_tissue.xu`, and `formats/gltf/encode_scene_glb.xu` / `encode_skinned_glb.xu`.
- **WebAssembly Host-Guest Boundary Hardening (`platform/webgl/wasm.js`)**: Enforces 4-byte WASI pointer alignment, `0xffffffff` bounds and `written` overflow guards, strict RFC 3629 UTF-8 decoding, iterative host-JSON depth/node/prototype-key validation, and `auxPacket` shrink-back after large raw calls, covered by `tests/wasm_boundary_checks.cjs`.

## v0.1.8

Aligns with **Xu SDK v0.19.0**, completes pure-Xu platform/audio/GPU migration without SDL3 native bindings, adds `XUPERCP1` multimodal perception and `nx2d` vector/audio/compliance pipelines, hardens mini-game fortify/HarmonyOS support, and resolves NLL borrow-checking across all 62 static check targets and 69 headless test suites.

### Highlights

- **Xu SDK v0.19.0 Alignment & NLL Borrow Hardening**: Upgrades all 49 `xu.xun` manifests and build/release tooling to **Xu SDK v0.19.0**; fixes NLL aliasing and borrow-lifetime checks across 3D rendering, GLB meshes, ECS, terrain LOD, networking, gameplay, Steam, Console, and platform services, passing all 62 check targets and 69 headless test suites.
- **Pure-Xu Platform, Audio & GPU Migration**: Replaces SDL3 native bindings with pure-Xu stdlib `window`, `audio`, and `gpu` backends while keeping headless isolation contracts intact.
- **`ai` Perception & `nx2d` 2D Rendering Pipeline**: Adds `ai` service (`XUPERCP1` zero-copy multimodal perception bridge for Nexus scenes and world models) and `integration/rendering/nx2d` (`NX2D` vector stream, `NXA1` audio score, splash, and CADPA compliance UI).
- **Mini-Game, WeChat HarmonyOS & `minigame_fortify` Hardening**: Adds WeChat 3.7.0+ HarmonyOS (`ohos`/`ohos_pc`) and pure-Xu Wasm stream bridges, mini-game share/launch/sidebar host helpers, Promise-chain `loadGame`/`loadSession` lowering for mini-game transpilers, and `harness.wasi` fortify verification.

## v0.1.7

Aligns with **Xu SDK v0.18.4** and completes XuScript stdlib convergence, `FrameGraph3D` + `TransientTexturePool3D` wiring in `ModernPipeline3D`, software HDR/raster modularization with multi-core optimization waves (P115–P247), 3D rigid-body capacity expansion (`1024`), and CI/documentation hardening.

### Highlights

- **Xu SDK v0.18.4 Alignment & XuScript Stdlib Convergence**: Upgrades all 49 `xu.xun` manifests and build/release tooling to **Xu SDK v0.18.4**; moves domain-agnostic XuScript bytecode, scalar VM, fibers, dual-track AOT, and compiler into `#script/{bytecode,vm,compiler,aot}` while keeping `script/{abi,host,development,profile}` isolated in Nexus.
- **FrameGraph Compilation & Transient Pool Integration (`ModernPipeline3D`)**: Wires `FrameGraphBuilder3D` compilation and `TransientTexturePool3D` physical realization directly into `ModernPipeline3D` and `ModernFrameSession3D`.
- **Software HDR/Raster Modularization & Multi-Core Waves (P115–P247)**: Delivers 8-core work-stealing tiled soft HDR rasterization, bilateral SSSS/ACES postprocessing, and `face_sculpt_3d` scan-sculpt performance waves; splits monolithic `soft_hdr3d.xu` and `software3d.xu` into 11 focused modules (`soft_hdr_*3d.xu` x8, `software_*3d.xu` x3) with boundary safety tests and GPU frame-stability checks.
- **Physics3D Expansion, Subsystem Optimizations & CI/Docs Hardening**: Raises `MAX_RIGID_BODIES` from `256` to `1024` (with 300-body stepping coverage); optimizes math, mesh/GLB/OBJ/STL codecs, physics, modeling, scene, and editor hot paths; wires all 62 static check targets, 69 headless suites, and `nexus_v016_upgrades_checks` into CI; splits `README.md` guides into `guides/*.zh-CN.md` with release-identity enforcement, and adds & updates the `nexus.xulang.org` project homepage.

## v0.1.6

GPU-driven VisBuffer & continuous LOD hierarchy, denoised Layered CSM & hardware depth shadows, Bent-Normal GI/AO, open-world pipeline upgrades, SSSS soft HDR character shading & `face_sculpt_3d` anatomy/micro-detail overhaul, and alignment with **Xu SDK v0.18.2**.

### Highlights

- **GPU-Driven VisBuffer & Watertight Continuous LOD (`MeshletVisRenderer3D`)**: Adds continuous LOD hierarchy watertight GPU DAG cut, single-encoder two-phase Hi-Z + indirect disocclusion compaction, and 8×8 tile-classified indirect VisBuffer shading.
- **Denoised Layered CSM, Hardware Depth Shadows & Bent-Normal GI/AO**: Adds 4-cascade `Texture2DArray` `LayeredCsm3D` and zero-color `HardwareDepthShadow3D` with 16-tap Vogel PCSS, screen-space ray-marched contact shadows, SVGF spatiotemporal variance-guided denoising, and depth-only silhouette-safe RGBA16F GTAO world-space Bent Normals with L1 SH/DDGI steering & spherical-cap specular cone occlusion.
- **Open-World Pipeline & Core Subsystems**: Adds declarative `FrameGraphBuilder3D` VRAM aliasing, pure-Xu BC1/BC5 mip encoding, `Texture2DArray`, 16× anisotropic & hardware compare sampling, mmap PNG, `simd_f32` SoA math, ECS/SceneTree/audio upgrades, terrain Z+Normal prepass & multi-biome array terrain, single-draw instanced decals, pure-GPU reset + 8-level Hi-Z foliage culling, 4-cascade CSM + 3D temporal froxel volumetric god-rays, and 56/56 cross-backend 3D shaders (MSL / GLSL 450 / HLSL SM 6.0).
- **SSSS, Soft HDR Character Shading & `face_sculpt_3d` Upgrade**: Adds screen-space subsurface scattering (`ssss_blur.comp`), soft HDR skin/eye/hair shading, grazing detail filtering, MIT ICT-FaceKit anatomy, real-scan micro-pore/albedo transfer, hairline baby-hair, ocular micro-details, and Hanfu brocade.
- **Xu SDK v0.18.2 Alignment**: Aligns all 49 `xu.xun` manifests, project templates (`resources/project/mod.xu`), script/compiler lexer migration, and SDK verification checks to **Xu SDK v0.18.2**.

## v0.1.5

Typed read-only `const` lookup-table refactor, new `tetris_3d` and `face_sculpt_3d` examples, 2D/3D rendering updates, and alignment with **Xu SDK v0.16.7**.

### Highlights

- **Typed Read-Only `const` Lookup Tables**: Hoist ADPCM, diagnostic log, software bloom, 3D decal geometry, 2D shadow, and editor lookup tables to top-of-file typed `const` declarations (`formats/wav/adpcm.xu`, `foundation/diagnostics/log.xu`, `rendering/`, `resources/lighting2d/`, `cmd/project_editor/`).
- **New 3D Examples & Rendering Polish**: Add `examples/tetris_3d` and `examples/face_sculpt_3d` with verification suites (`tests/tetris_3d_checks.xu`, `tests/face_sculpt_3d_checks.xu`), updated `overlay.xu`/`present.xu` rendering paths, and semver-compatible `tools/check_sdk.py` matching on **Xu SDK v0.16.7**.

## v0.1.4

Architecture modularization Phases 2–10, CPU/GPU performance Waves P11–P12 across physics, rendering, runtime, audio, and editor IPC, plus XACP v0.2.0-dev protocol alignment on **Xu SDK v0.14.4**.

### Highlights

- **Architecture Modularization (`Phases 2–10`)**: Unifies the world loop, script runtime, and asset/VFS pipeline; modularizes `project_editor`, `project_viewport`, `project_doctor`, `physics3d` narrowphase/contacts, `rendering/three_d` DDGI/BVH/meshlet/post-process passes, `audio` mixer rendering, skeletal blend spaces, and `steam`/`console` service layers.
- **Zero-Allocation Physics, Nav & Runtime (`Waves P11–P12`)**: Adds pooled rigid solver scratch, flat warm-start caches, `DynamicBvh3D` queries, spatial-grid broadphase and stamp-hashed contacts across `physics3d`/`nav`, plus pooled sync VM fibers, subtree `flush_free`, 32-slot LRU nav caching, and ECS epoch pruning.
- **3D Render Graph, 2D Canvas & Mixer Hot Paths (`Waves P11–P12`)**: Adds single-submit frame-graph light binning, upload dedup, per-span meshlet backface culling, pose/particle/indirect graph passes, dirty-span sync, split meshlet shading, and zero-alloc `canvas2d`/audio-mixer scratch buffers.
- **Editor Incremental Draft & XACP v0.2.0-dev Alignment**: Adds incremental draft updates, cached parent selectors, in-place pipeline resize, fast scene-delta IPC sync in `project_editor`/`project_viewport`, and XACP protocol security with XUN v0.2.0-dev wire encoding.

## v0.1.3

Architecture modularization Phase 0–1, GPU 1080p–4K performance overhaul, major physics/rendering/AI algorithm upgrades, cross-subsystem CPU optimization & reliability waves, and WebGL host improvements, verified green across all 5 desktop CI platforms on **Xu SDK v0.14.4**.

### Highlights

- **Rendering & Shader Architecture (`Phase 1`, `PR #27`)**: Introduces `rendering/three_d/shaders_common` unifying shared WGSL/MSL/GLSL/HLSL include snippets (`pbr.inc`, `shadow.inc`, `clustered.inc`, `math.inc`), single-submit `FrameGraph3D`, cached `TextureSampling3D` GPU samplers, and deferred 2D canvas batching across sprites, primitives, and text.
- **1080p–4K GPU Performance & WebGL Host (`Wave 3 Batch 9`, `PR #11`, `PR #23`)**: Enforces strict 256 MiB RT VRAM separation across 1080p–4K targets, half-resolution GTAO/SSR with separable bilateral blur, zero `fence.wait` GPU stalls, workgroup-parallel DDGI probe updates and VisBuffer culling, plus WebGL 3D camera orbit/filtering fixes and 2D VBO reuse.
- **Algorithm & Paper Upgrades (`PR #13`, `PR #17`, `PR #18`)**: Adds QEM mesh LOD simplification with boundary/seam preservation, SAH BVH acceleration, watertight Woop ray-triangle intersection, multi-scatter GGX PBR energy compensation, Neo-Hookean softbodies, Dual Quaternion Skinning (`DQS`) blended with skeletal ragdolls, adaptive DDGI irradiance probes, shadowed volumetric fog, and reactive Behavior Trees.
- **Engine Reliability & CPU Hotspot Optimizations (`Waves 1–3`, `PR #12`–`#15`, `#19`–`#25`)**: Resolves P0/P1 correctness issues and hot-path allocations across XPBD physics/joints/vehicle/2D platformers, 3D navigation (`SSFA`/`RVO2`/tiled portals), multiplayer networking (delta baselines, ack/expiry, AOI, prediction quantization), audio mixer/DSP/ADPCM, Archetype ECS, glTF/skeletal animation, native C bridges (`console`, `steam`, `taptap`), and unified toolbar dropdown styling (`PR #10`).
- **Contract Gate & Multi-Platform CI Parity (`Phase 0`, `PR #16`, `PR #26`)**: Enforces repo-wide top-level `const` placement before declarations, adds the 20-script isolation dependency closure verifier (`tools/check_isolation_deps.py`), unifies build/check/headless test lists (`tools/manifest.py`), and validates 6 prebuilt tools across `macos-arm64`, `macos-x64`, `linux-x64`, `linux-arm64`, and `windows-x64`.

## v0.1.2

Unified Project Editor, real-time 3D effects pipeline, XACP automation, `>>>` error-handling syntax migration, and **Xu SDK v0.14.4** alignment.

### Highlights

- **Unified 3D Studio Editor (`nexus-project-editor`)**: Retires legacy `cmd/nexus_studio` and integrates the embedded Metal 3D viewport, Split Persp/Ortho, 2D Stage, and TileMap editing directly into `nexus-project-editor` with interactive whitebox modeling, CSG booleans, multi-selection batch editing, and per-row visibility brush-drag painting with coalesced undo.
- **Real-Time 3D Lighting, Shadows & Effects Pipeline**: Wires `shadow.inc` cascade/punctual shadow sampling and metallic/clearcoat environment reflections into `hdr_clustered` shaders; enables `ModernPipeline3D`, 512px cascade/spot/directional shadows with shared-VRAM budget fallback, `AtmosphereRenderer3D` Rayleigh/Mie sky & volumetric fog, sorted transparent PBR queue, HDR Bloom/GTAO/SSR/ACES post-processing, and `GpuParticleSystem3D` across Editor and Preview (`examples/scene_assets`, `cmd/project_viewport`), plus Outliner quick-add presets (`PointLight`, `Sun Light`, `Spot Light`, `Environment`, `Particle VFX`).
- **PBR Material Presets & Preview Sync**: Adds 10 PBR material presets and editable surface fields synced between the Editor viewport and standalone Preview.
- **XACP Live UI/Scene Automation**: Integrates `xacp` (`ui.tree`, `ui.act`, `ui.input`, `ui.screenshot`) into `nexus-project-editor` and `nexus-project-preview`.
- **Deep Project Audits & `>>>` Syntax Migration**: Adds `nexus-project doctor` audits (`--fix`, `--dry-run`, `--toolchain`, `--category`), migrates `.xu` sources and templates from legacy `or` / `or >>` to `>>>` / `>>> (err) {}`, and pins **Xu SDK v0.14.4**.
- **Tools**: Prebuilt binaries per target platform (`macos-arm64`, `macos-x64`, `linux-x64`, `linux-arm64`, `windows-x64`): `nexus-project`, `nexus-project-validate`, `nexus-project-viewport`, `xu-nexus-script`, `nexus-project-editor`, `nexus-tilemap-editor`.

## v0.1.1

First public tagged release of Nexus Engine (`github.com/xulang-org/nexus`), aligned with **Xu SDK v0.14.2**.

### Highlights

- **Core Architecture & Data Model**: Layered module contract (`architecture.json` + `tools/check_layers.py`) isolating pure CPU foundation (`foundation/math`, `color`, `diagnostics`, `events`, `spatial`), resource schemas/codecs (`resources/*`, `formats/*`), deterministic runtime subsystems (`scene`, `ecs`, `physics2d`, `physics3d`, `navigation`, `ai/bt`, `audio/mixer`, `networking`, `animation`, `input`, `timing`, `modeling`), and `integration/*` bridges.
- **3D & 2D Rendering**: Clustered Forward lighting, Split-Sum IBL, Meshlet Visibility Buffer (`ModernPipeline3D`), HDR Bloom/GTAO/SSR/TAA/ACES, 2D dynamic lighting & soft shadows, `Sprite3D`, GPU linear skinning, and MSL / GLSL 450 / HLSL SM 6.0 shader parity across 45 3D shaders and 7 2D shaders.
- **Developer Core Systems (Rounds 1–4)**:
  - Deterministic `Xoshiro128++` PRNG & 2D Poisson-disc sampling, 2D loose quadtree, universal Undo/Redo `CommandHistory`, `EcsCommandBuffer` & `EntityTemplate`.
  - Tiled dynamic NavMesh + portal stitching + Utility AI reasoner, budgeted DAG job queue & partition streaming scheduler, layered input context stack & replay.
  - Multi-slot save catalog with SHA-256 checksum & fallback recovery, `AudioCueBank` with round-robin/random/shuffle-no-repeat & voice stealing, pole-safe analytical springs & `MotionSequence`.
  - Authoritative RPC registry with token-bucket rate limiter & peer heartbeat tracker, 3D constraint solver (`ConstraintSolver3D`) & `NodePool`.
- **Tools & Native Bridges**:
  - Prebuilt desktop/CLI binaries per target platform (`macos-arm64`, `macos-x64`, `linux-x64`, `linux-arm64`, `windows-x64`): `nexus-project`, `nexus-project-validate`, `nexus-project-viewport`, `nexus-studio`, `xu-nexus-script`, `nexus-project-editor`, `nexus-tilemap-editor`.
  - Unified multi-platform `.xulib` bridges (`nexus_audio`, `nexus_image`, `nexus_steam`, `nexus_console`, `nexus_taptap`) bundled in `nexus-v0.1.1-native-all.tar.gz` as well as per-platform release archives.
