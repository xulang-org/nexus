<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/nexus_lockup_horizontal_dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="brand/nexus_lockup_horizontal_light.svg">
    <img alt="Nexus Engine" src="brand/nexus_lockup_horizontal_light.svg" width="420">
  </picture>
</p>

# Nexus Engine

[English](README.en.md) · [简体中文](README.md)

Nexus Engine is a standalone Xu game engine library (`github.com/xulang-org/nexus`), currently at version `0.1.10` (aligned with **Xu SDK v0.20.27**).

The engine is built around composition and explicit lifetimes: 2D/3D rendering and windowing sit directly on top of the Xu standard library `gpu` and `window` packages, while Nexus independently provides the scene tree (`SceneTree` + `RuntimeWorld`), explicit frame graph (`FrameGraph3D` + `TransientTexturePool3D` + `ModernPipeline3D`), Meshlet + Reverse-Z Hi-Z + `R32_UINT` Visibility Buffer, Clustered Forward (`16×16×24`, up to 1,024 lights), Split-Sum GGX IBL, L1 SH + DDGI, GTAO / SSR / Karis Bloom / ACES / TAA, modular software HDR/raster rendering (`soft_hdr_*3d` / `software_*3d`), GPU Compute 3×4 linear skinning and animation state machines, 6-DOF rigid bodies (`MAX_RIGID_BODIES = 1024`) / XPBD / articulated ragdolls / vehicle physics, tiled NavMesh + RVO crowd avoidance, zero-allocation XuScript VM + dual-track C99/Xu AOT, the signed `AssetVfs` / `AssetServer` asset pipeline, Audio DSP and Spatial 2.0, XACP automation control, the XUUI editor (`cmd/project_editor`), and multi-platform export. All 56 3D shaders provide MSL / GLSL 450 / HLSL SM 6.0 source parity and verification (hardware GPU pixel verification currently covers macOS arm64 / Metal, alongside project export for iOS / Android / WeChat Mini Games / Douyin Mini Games).

This release uses Xu **0.20.27** (the compiler, standard library, and native bridge tools must come from the same SDK). For historical phone hardware baselines (Android Sony XQ-BE72 / iOS iPhone 8) and mini-program / mini-game details, see the [Multi-Platform Build & Store Distribution Guide](guides/PLATFORMS.md).

## Required Xu SDK

Use the Xu **0.20.27** toolchain (you can reuse a locally installed or bootstrapped SDK):

```sh
# 1. If the matching SDK is already installed in ~/.xu or via env, activate it first:
source ~/.xu/env.sh
make sdk

# 2. Or point directly to a workspace/adjacent Xu 0.20.27 SDK:
NEXUS_XU_SDK="$(pwd)/build/xu-sdk-0.19.0"
export NEXUS_XU_SDK
export XU_ROOT="$NEXUS_XU_SDK" XU_STDLIB_ROOT="$NEXUS_XU_SDK/src" XUPATH="$NEXUS_XU_SDK/src:$NEXUS_XU_SDK/packages" XU="$NEXUS_XU_SDK/bin/xu"
export PATH="$NEXUS_XU_SDK/bin:$PATH"
make sdk
```

`make sdk` should print `PASS: Xu SDK 0.20.27`. Minimal consumer project manifest `xu.xun`:

```yaml
module: example/my_game
version: !ver 0.1.0
xu: !ver 0.20.27
deps:
  nexus: github.com/xulang-org/nexus@^0.1.10
```

Common targeted and regression verification targets (see [Node Scenes, Project Scaffolding & Verification Contracts Guide](guides/SCENES_AND_PROJECTS.md#core-contracts) for the full test list):

- `make nexus-v016-upgrades-test`: runs `tests/nexus_v016_upgrades_checks.xu` (Phases 1–12: multi-scattering PBR, PCSS, DDGI, `FrameGraph3D` transient pool, `WorldPartition`, netcode, Spatial 2.0, and more; set `NEXUS_V016_CPU_ONLY=1` for CPU-only gates).
- `make tetris-3d-test` / `make face-sculpt-3d-test`: runs GPU/software/signed `.app` regressions for 3D Tetris and 3D Face Sculpt Studio.
- `make shader-cross-backend-test`: validates MSL / GLSL 450 / HLSL SM 6.0 source parity, entry points, and binding slot conventions across all 56 3D shaders.
- `make render-parity-test`: runs the four-pipeline material & lighting parity gate (CPU Soft-HDR, SAH-BVH path tracer, WebGL `NX3D` v1, optional hardware GPU PBR); see `guides/AI_AGENT_WORKFLOW.md` for KTX2/DDS compressed texture streaming, the XuScript debugger, and all 22 MCP tools.
- `make modern-sandbox-test`: runs `examples/modern_sandbox` offscreen/headless for 60 frames across all modern features.
- `make check-core test-core`: windowless, GPU-free, SDL-free core package checks and regressions.
- `make layers` / `make release-identity-check`: verifies the 8-layer architecture dependency rules and repository-wide manifest/doc version consistency.

## Documentation Map

To keep the main README concise, detailed examples, CLI flags, and technical specifications are split by topic under `guides/`:

| Document | Scope |
| --- | --- |
| [guides/RENDERING.md](guides/RENDERING.md) | 2D / 2.5D (isometric & HD-2D) / 3D PBR materials and textures, GLB/OBJ/STL import, multi-light shadows & CSM, light culling, frustum culling, LOD hysteresis, and Xu stdlib GPU/window examples |
| [guides/SCENES_AND_PROJECTS.md](guides/SCENES_AND_PROJECTS.md) | `.xuscene` v1–v10 format, scene & GLB surface restoration, standard game project layout (`nexus-project init/doctor/layout`), asset indexing & editing, scene service composition, core contracts, and local verification |
| [guides/AUDIO_SCRIPT_AND_SYSTEMS.md](guides/AUDIO_SCRIPT_AND_SYSTEMS.md) | Scene audio & script attachments, WAV/ADPCM/bus DSP/Spatial Audio 2.0, XuScript VM & AOT hot reload, 3D physics & playable course baseline, XACP agent control, multi-gamepad & i18n |
| [guides/PLATFORMS.md](guides/PLATFORMS.md) | Native iOS / Android Phone 2D/3D examples, WeChat Mini Program & Douyin Mini Game 2D/3D WebGL export, Steamworks, consoles (Xbox/PS/Switch), and TapTap v4 integration |
| [guides/AI_AGENT_WORKFLOW.md](guides/AI_AGENT_WORKFLOW.md) | AI-Native closed-loop workflow: `nexus-mcp` server, `scene.patch`, `critic.check`/`critic.play`, pure-CPU HDR `material.compare`, deterministic replay fingerprinting, Argus XACP inspection, and editor Activity Feed |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution workflow and development constraints |
| [RELEASES.md](RELEASES.md) / [RELEASES.zh-CN.md](RELEASES.zh-CN.md) | Release notes (English & Simplified Chinese) |

## Quickstart & Common Commands

Building and running requires **Xu 0.20.27**, Clang, Python 3, and SDL 3.4+ development headers and runtime libraries (on macOS, install with `brew install sdl3 pkg-config`; see [Rendering Guide](guides/RENDERING.md#gpu-backends) for environment and shader setup).

```sh
# 1. Verify the toolchain (uses xu from PATH by default, or set XU to pick a Xu 0.20.27 SDK)
make sdk

# 2. Full cross-platform CI suite (contracts + native bridges + shaders + 62 static checks + 69 headless tests + 6 tool builds)
python3 tools/ci_run.py --modes contracts,shaders,check,test --xu "$XU" --jobs 4

# 3. Common desktop 2D/3D/tool checks and demos
make check
make demo
make demo2d
make demo3d
make demo-physics3d
make demo-glb
```

## Feature Completeness

Completeness is verified against whether a 2D or 3D game can be authored, edited, debugged, packaged, and run standalone, with runnable samples, isolated builds, and failure-path checks per subsystem (see [guides/RENDERING.md](guides/RENDERING.md) and [guides/SCENES_AND_PROJECTS.md](guides/SCENES_AND_PROJECTS.md) for concrete examples and verification criteria).

| Domain | Current `0.1.8` Capabilities |
| --- | --- |
| Scenes & World | Hybrid 2D/3D `SceneTree` (SoA global transform cache, generational pools, `ConstraintSolver3D`), `RuntimeWorld`, `ecs` parallel chunks & `EcsCommandBuffer`, Scene v1–v10, `WorldPartitionGrid`, cross-world persistence |
| 2D / 2.5D / 3D Rendering | Stdlib GPU batches, TileMap/Y-Sort, 2D lighting soft shadows & bloom, `ModernPipeline3D` (`FrameGraphBuilder3D` + `TransientTexturePool3D`, Clustered Forward, Meshlet VisBuffer, Split-Sum IBL, DDGI, GTAO/SSR/Bloom/ACES/TAA), modular `soft_hdr_*3d`/`software_*3d`, 56/56 cross-backend 3D shaders |
| Assets & Modeling | `AssetVfs`/`AssetServer` (HMAC-SHA256 signed `BundleMount` + hot reload / LRU streaming), glTF/OBJ/STL codecs + MikkTSpace/QEM, B-Rep blockout modeling & BSP CSG |
| Physics / Nav / Script / Gameplay | `PhysicsWorld2D`, `RigidBody3D` (`MAX_RIGID_BODIES = 1024`/CCD/BVH/SAP), XPBD cloth & soft bodies, 6-DOF ragdolls, Pacejka vehicles; tiled NavMesh + RVO + BT/Utility AI; XuScript VM + dual-track AOT; full `gameplay` components |
| Audio / UI / Net / Tooling | 32-voice mixer, ADPCM, DSP, Spatial 2.0; `UiControlTree`, `Overlay2D`, i18n; UDP Delta/prediction/RPC rate-limiting; 36-module `cmd/project_editor`, `project_viewport --modern`, `nexus-project` 5-target distribution & XACP |

## Architecture Layering

The product maintains a single `xu.xun` and unified version. All 492 Xu source files and 109 packages across the repo are partitioned into 8 strictly acyclic layers defined by [architecture.json](architecture.json) (continuously enforced by `make layers` / [tools/check_layers.py](tools/check_layers.py) and 20 isolated build scripts).

| Layer | Responsibilities | Allowed Dependencies |
| --- | --- | --- |
| `foundation` | Math, quaternions/geometry intersections, color, logging/history, event bus, spatial indices, atomic snapshots | Xu stdlib only |
| `platform` | Stdlib `PresentSession` presentation and 5 dynamically loaded native ABIs (zero proprietary SDKs bundled) | `foundation` |
| `data` | Resource descriptors, format codecs (Scene v1–v10/glTF/OBJ/STL/WAV), script ABI | `foundation` |
| `service` | Rendering (`rendering/{two_d,three_d}`), physics, audio, navigation, AI, animation, ECS, gameplay, modeling, networking, store services | `foundation`, `platform`, `data` |
| `scene` | `Node`, `SceneTree` SoA cache, `NodePool`, `ConstraintSolver3D`, `PackedScene`, cameras | `foundation`, `data` |
| `integration` | `RuntimeWorld`, `AssetVfs`/`AssetServer`, frame session bridges, script host, UI tree, `AppHost`, XACP | `foundation`, `platform`, `data`, `service`, `scene` |
| `development` | Development-mode source/bytecode file-polling hot-swap helpers | `foundation`, `data`, `scene`, `integration` |
| `toolchain` | Only layer permitted to import `#script/{compiler,aot}` (`script/profile`) plus 6 CLI/Studio tools | `foundation`, `data` |

## Boundary with the Xu Standard Library

For GPU and window stdlib details and cross-backend samples, see [guides/RENDERING.md](guides/RENDERING.md#gpu-stdlib-boundary) and [guides/SCENES_AND_PROJECTS.md](guides/SCENES_AND_PROJECTS.md#core-contracts).

| Capability | Ownership |
| --- | --- |
| Hardware GPU, window events, generic UI, format layouts | Xu stdlib `gpu`, `gpu/layout`, `window`, `window/events`, `app`, `ui/*` |
| Scalar math, binary I/O, serialization, cryptography, PNG/JPEG codecs | Xu stdlib `math`, `encoding/*`, `crypto/*`, `image/{png,jpeg}` |
| XuScript bytecode, zero-alloc scalar VM, Fibers, dual-track AOT | Xu stdlib `script/{bytecode,vm,compiler,aot}` (34 host ABIs registered via `script/profile`) |
| Scene tree, FrameGraph/PBR/IBL/DDGI pipelines, physics/nav/AI/audio/editor | Nexus Engine |

> **Pure-Xu GPU & Shader Stack**: Nexus Engine's GPU rendering and 56-shader 3D pipeline are implemented natively in pure Xu over the Xu standard library `gpu` / `window` packages, targeting native backend shader languages (MSL / GLSL 450 / HLSL SM 6.0 / WebGL 2.0) with **zero dependency on Rust `wgpu` or `naga`**. Optional desktop interactive windowing links system SDL 3.4+ solely for OS surface and input presentation; headless core checks and software rendering (`make check-core test-core`) have zero SDL or GPU runtime dependency.

## CI & Releases

- `python3 tools/ci_run.py --modes all`: cross-platform CI entry point covering architecture/boundary/cross-backend shader & release-identity contract checks (`contracts`), 3 native `.xulib` bridge builds (`native`: `nexus_steam` / `nexus_console` / `nexus_taptap`), per-backend shader generation (`shaders`), static checks on core entry points (`check`), windowless/GPU-free core regression suite (`test`), and 7 distributable CLI/Studio tool builds (`build-tools`).
- `python3 tools/check_release_identity.py` (or `make release-identity-check`): verifies version consistency across root `xu.xun`, all 50 `xu:` manifests, `resources/project/mod.xu`, `README.md`, `guides/`, and `RELEASES*.md`.
- `.github/workflows/ci.yml` runs architecture contracts, native bridges, shader generation, static checks, windowless/GPU-free core regressions, and release tool builds across `macos-arm64`, `macos-x64`, `linux-x64`, `linux-arm64`, and `windows-x64` (GPU pixel verification runs on `macos-arm64` Metal and in the `gpu-metal-smoke` job); `.github/workflows/release.yml` uses a split build-and-publish workflow that builds tools and multi-platform `.xulib` archives on `v*` tags or manual dispatch, verifies `SHA256SUMS` and `validation.json`, and publishes the GitHub Release (see [RELEASES.zh-CN.md](RELEASES.zh-CN.md) and [RELEASES.md](RELEASES.md)).

## References & Acknowledgments

Nexus Engine's rendering, geometry, animation, physics, navigation, AI, and audio subsystems stand on the shoulders of seminal research across computer graphics, physical simulation, numerical computing, and digital signal processing. See [REFERENCES.md](REFERENCES.md) for the complete bibliography of papers, technical reports, and open specifications (audited and updated before every release).

## License

Licensed under the [Xu Commercial License 1.0](LICENSE) (free for personal, non-commercial, and evaluation use; commercial, production, and AI/ML training uses require a separate written commercial license — see [xulang.org](https://xulang.org)).
