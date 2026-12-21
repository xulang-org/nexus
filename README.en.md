<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="brand/nexus_lockup_horizontal_dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="brand/nexus_lockup_horizontal_light.svg">
    <img alt="Nexus Engine" src="brand/nexus_lockup_horizontal_light.svg" width="420">
  </picture>
</p>

# Nexus Engine

[English](README.en.md) · [简体中文](README.md)

Nexus Engine is a standalone Xu game engine library (`github.com/xulang-org/nexus`), currently at version `0.1.9` (aligned with **Xu SDK v0.19.0**).

The engine is built around composition and explicit lifetimes: 2D/3D rendering and windowing sit directly on top of the Xu standard library `gpu` and `window` packages, while Nexus independently provides the scene tree (`SceneTree` + `RuntimeWorld`), explicit frame graph (`FrameGraph3D` + `TransientTexturePool3D` + `ModernPipeline3D`), Meshlet + Reverse-Z Hi-Z + `R32_UINT` Visibility Buffer, Clustered Forward (`16×16×24`, up to 1,024 lights), Split-Sum GGX IBL, L1 SH + DDGI, GTAO / SSR / Karis Bloom / ACES / TAA, modular software HDR/raster rendering (`soft_hdr_*3d` / `software_*3d`), GPU Compute 3×4 linear skinning and animation state machines, 6-DOF rigid bodies (`MAX_RIGID_BODIES = 1024`) / XPBD / articulated ragdolls / vehicle physics, tiled NavMesh + RVO crowd avoidance, zero-allocation XuScript VM + dual-track C99/Xu AOT, the signed `AssetVfs` / `AssetServer` asset pipeline, Audio DSP and Spatial 2.0, XACP automation control, the XUUI editor (`cmd/project_editor`), and multi-platform export. All 56 3D shaders provide MSL / GLSL 450 / HLSL SM 6.0 source parity and verification (hardware GPU pixel verification currently covers macOS arm64 / Metal, alongside project export for iOS / Android / WeChat Mini Games / Douyin Mini Games).

This release uses Xu **0.19.0** (the compiler, standard library, and native bridge tools must come from the same SDK). For historical phone hardware baselines (Android Sony XQ-BE72 / iOS iPhone 8) and mini-program / mini-game details, see the [Multi-Platform Build & Store Distribution Guide](guides/PLATFORMS.md).

## Required Xu SDK

Use the Xu **0.19.0** toolchain (you can reuse a locally installed or bootstrapped SDK):

```sh
# 1. If the matching SDK is already installed in ~/.xu or via env, activate it first:
source ~/.xu/env.sh
make sdk

# 2. Or point directly to a workspace/adjacent Xu 0.19.0 SDK:
NEXUS_XU_SDK="$(pwd)/build/xu-sdk-0.19.0"
export NEXUS_XU_SDK
export XU_ROOT="$NEXUS_XU_SDK" XU_STDLIB_ROOT="$NEXUS_XU_SDK/src" XUPATH="$NEXUS_XU_SDK/src:$NEXUS_XU_SDK/packages" XU="$NEXUS_XU_SDK/bin/xu"
export PATH="$NEXUS_XU_SDK/bin:$PATH"
make sdk
```

`make sdk` should print `PASS: Xu SDK 0.19.0`. Minimal consumer project manifest `xu.xun`:

```yaml
module: example/my_game
version: !ver 0.1.0
xu: !ver 0.19.0
deps:
  nexus: github.com/xulang-org/nexus@^0.1.9
```

Common targeted and regression verification targets (see [Node Scenes, Project Scaffolding & Verification Contracts Guide](guides/SCENES_AND_PROJECTS.md#core-contracts) for the full test list):

- `make nexus-v016-upgrades-test`: runs `tests/nexus_v016_upgrades_checks.xu` (Phases 1–12: multi-scattering PBR, PCSS, DDGI, `FrameGraph3D` transient pool, `WorldPartition`, netcode, Spatial 2.0, and more; set `NEXUS_V016_CPU_ONLY=1` for CPU-only gates).
- `make tetris-3d-test` / `make face-sculpt-3d-test`: runs GPU/software/signed `.app` regressions for 3D Tetris and 3D Face Sculpt Studio.
- `make shader-cross-backend-test`: validates MSL / GLSL 450 / HLSL SM 6.0 source parity, entry points, and binding slot conventions across all 56 3D shaders.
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

Building and running requires **Xu 0.19.0**, Clang, Python 3, and SDL 3.4+ development headers and runtime libraries (on macOS, install with `brew install sdl3 pkg-config`; see [Rendering Guide](guides/RENDERING.md#gpu-backends) for environment and shader setup).

```sh
# 1. Verify the toolchain (uses xu from PATH by default, or set XU to pick a Xu 0.19.0 SDK)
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

## CI & Releases

- `python3 tools/ci_run.py --modes all`: cross-platform CI entry point covering architecture/boundary/cross-backend shader & release-identity contract checks (`contracts`), 3 native `.xulib` bridge builds (`native`: `nexus_steam` / `nexus_console` / `nexus_taptap`), per-backend shader generation (`shaders`), static checks on core entry points (`check`), windowless/GPU-free core regression suite (`test`), and 7 distributable CLI/Studio tool builds (`build-tools`).
- `python3 tools/check_release_identity.py` (or `make release-identity-check`): verifies version consistency across root `xu.xun`, all 50 `xu:` manifests, `resources/project/mod.xu`, `README.md`, `guides/`, and `RELEASES*.md`.
- `.github/workflows/ci.yml` runs architecture contracts, native bridges, shader generation, static checks, windowless/GPU-free core regressions, and release tool builds across `macos-arm64`, `macos-x64`, `linux-x64`, `linux-arm64`, and `windows-x64` (GPU pixel verification runs on `macos-arm64` Metal and in the `gpu-metal-smoke` job); `.github/workflows/release.yml` uses a split build-and-publish workflow that builds tools and multi-platform `.xulib` archives on `v*` tags or manual dispatch, verifies `SHA256SUMS` and `validation.json`, and publishes the GitHub Release (see [RELEASES.zh-CN.md](RELEASES.zh-CN.md) and [RELEASES.md](RELEASES.md)).

## References & Acknowledgments

Nexus Engine's rendering, geometry, animation, physics, navigation, AI, and audio subsystems stand on the shoulders of seminal research across computer graphics, physical simulation, numerical computing, and digital signal processing. We extend sincere thanks to the authors of the papers, technical reports, and open specifications below, as well as the broader research community (SIGGRAPH, EGSR, JCGT, HPG, MIG, GDC, W3C, and beyond). In addition to the academic literature below, the engine's architecture and engineering practices also benefited from Godot's [Node / SceneTree](https://docs.godotengine.org/en/stable/tutorials/scripting/scene_tree.html) / [Resource](https://docs.godotengine.org/en/stable/tutorials/scripting/resources.html) design and Google Filament's [Physically Based Rendering in Filament](https://google.github.io/filament/main/filament.html) documentation.

### Real-Time Rendering, PBR, Global Illumination & Atmospheric Scattering

- **GGX Microfacet BRDF**: Bruce Walter, Stephen R. Marschner, Hongsong Li, Kenneth E. Torrance (EGSR 2007), [*Microfacet Models for Refraction through Rough Surfaces*](https://doi.org/10.2312/EGWR/EGSR07/195-206) — implemented in `rendering/three_d/shaders/lighting.inc`, `hdr_clustered.frag`, `mesh_clustered.frag`, and `visbuffer_shade.comp`.
- **Height-Correlated Smith Masking-Shadowing Function**: Eric Heitz (JCGT 2014), [*Understanding the Masking-Shadowing Function in Microfacet-Based BRDFs*](https://jcgt.org/published/0003/02/03/) — implemented in `rendering/three_d/shaders/lighting.inc` and `ibl_brdf_lut.comp`.
- **Schlick Fresnel Approximation**: Christophe Schlick (CGF 1994), [*An Inexpensive BRDF Model for Physically-Based Rendering*](https://doi.org/10.1111/1467-8659.1330233) — implemented in `rendering/three_d/shaders/lighting.inc` and `ssr.comp`.
- **Principled PBR & Clearcoat Model**: Brent Burley (SIGGRAPH 2012 Courses), [*Physically-Based Shading at Disney*](https://blog.selfshadow.com/publications/s2012-shading-course/burley/s2012_pbs_disney_brdf_notes_v3.pdf) — implemented in `rendering/three_d/shaders/hdr_clustered.frag`.
- **Split-Sum IBL & Real-Time PBR**: Brian Karis (SIGGRAPH 2013 Courses), [*Real Shading in Unreal Engine 4*](https://blog.selfshadow.com/publications/s2013-shading-course/karis/s2013_pbs_epic_notes_v2.pdf) — implemented in `rendering/three_d/ibl3d.xu`, `ibl_brdf_lut.comp`, and `ibl_prefilter_env.comp`.
- **Multiple-Scattering Microfacet Energy Compensation**: Carmelo J. Fdez-Agüera (JCGT 2019), [*A Multiple-Scattering Microfacet Model for Real-Time Image Based Lighting*](https://jcgt.org/published/0008/01/03/); also referencing Emmanuel Turquin (2019), [*Practical Multiple Scattering Compensation for Microfacet Models*](https://blog.selfshadow.com/publications/turquin/ms_comp_final.pdf) — implemented in `rendering/three_d/shaders/lighting.inc`, `hdr_clustered.frag`, `mesh_clustered.frag`, and `visbuffer_shade.comp`.
- **Charlie Sheen Cloth Microfacet BRDF**: Alejandro Conty Estevez & Christopher Kulla (SIGGRAPH 2017 Courses), [*Production Friendly Microfacet Sheen BRDF*](https://blog.selfshadow.com/publications/s2017-shading-course/imageworks/s2017_pbs_imageworks_sheen.pdf); also referencing David Neubelt & Matt Pettineo (SIGGRAPH 2013 Courses), [*Crafting a Next-Gen Material Pipeline for The Order: 1886*](https://blog.selfshadow.com/publications/s2013-shading-course/rad/s2013_pbs_rad_notes.pdf) — implemented in `rendering/three_d/shaders/hdr_clustered.frag`.
- **Clustered Forward Shading**: Ola Olsson, Markus Billeter, Ulf Assarsson (HPG 2012), [*Clustered Deferred and Forward Shading*](https://doi.org/10.2312/EGGH/HPG12/087-096) — implemented in `rendering/three_d/shaders/cluster_lights.comp`, `hdr_clustered.frag`, and `mesh_clustered.frag`.
- **Decoupled Visibility Buffer Shading**: Christopher A. Burns & Warren A. Hunt (JCGT 2013), [*The Visibility Buffer: A Cache-Friendly Approach to Deferred Shading*](https://jcgt.org/published/0002/02/04/) — implemented in `rendering/three_d/meshlet3d.xu`, `visbuffer_geo.*`, and `visbuffer_shade.comp`.
- **2D Homogeneous Clip-Space Barycentric Coordinates**: Marc Olano & Trey Greer (HWWS 1997), [*Triangle Scan Conversion using 2D Homogeneous Coordinates*](https://doi.org/10.1145/253284.253303) ([Author PDF](https://userpages.cs.umbc.edu/~olano/papers/2dh-tri/2dh-tri.pdf)) — implemented in `rendering/three_d/shaders/visbuffer_shade.comp`.
- **Dynamic Diffuse Global Illumination (DDGI)**: Zander Majercik, Jean-Philippe Guertin, Derek Nowrouzezahrai, Morgan McGuire (JCGT 2019), [*Dynamic Diffuse Global Illumination with Ray-Traced Irradiance Fields*](https://jcgt.org/published/0008/02/01/) — implemented in `rendering/three_d/ddgi3d.xu`, `ddgi_trace.comp`, `ddgi_update.comp`, and `ddgi_apply.frag`.
- **Octahedral Unit Vector Encoding**: Zina H. Cigolle, Sam Donow, Daniel Evangelakos, Michael Mara, Morgan McGuire, Quirin Meyer (JCGT 2014), [*A Survey of Efficient Representations for Independent Unit Vectors*](https://jcgt.org/published/0003/02/01/) — implemented in `rendering/three_d/ddgi3d.xu`, `ddgi_update.comp`, and `ddgi_apply.frag`.
- **Spherical Harmonics Irradiance Environment Maps**: Ravi Ramamoorthi & Pat Hanrahan (SIGGRAPH 2001), [*An Efficient Representation for Irradiance Environment Maps*](https://doi.org/10.1145/383259.383317) — implemented in `rendering/three_d/irradiance3d.xu`.
- **Volumetric Froxel Fog**: Bart Wronski (SIGGRAPH 2014 Advances in Real-Time Rendering), [*Volumetric Fog: Unified Compute Shader-Based Solution to Atmospheric Scattering*](https://bartwronski.com/wp-content/uploads/2014/08/bwronski_volumetric_fog_siggraph2014.pdf) — implemented in `rendering/three_d/atmosphere3d.xu`, `froxel_scatter.comp`, and `froxel_accum.comp`.
- **Atmospheric Sky Scattering & Phase Functions**: Tomoyuki Nishita, Takao Sirai, Katsumi Tadamura, Eihachiro Nakamae (SIGGRAPH 1993), [*Display of the Earth Taking into Account Atmospheric Scattering*](https://doi.org/10.1145/166117.166140); Sébastien Hillaire (EGSR / CGF 2020), [*A Scalable and Production Ready Sky and Atmosphere Rendering Technique*](https://doi.org/10.1111/cgf.14050); Louis G. Henyey & Jesse L. Greenstein (ApJ 1941), [*Diffuse radiation in the Galaxy*](https://doi.org/10.1086/144246); William M. Cornette & Joseph G. Shanks (Applied Optics 1992), [*Physically reasonable analytic expression for the single-scattering phase function*](https://doi.org/10.1364/AO.31.003152) — implemented in `rendering/three_d/atmosphere3d.xu`, `atmosphere_apply.frag`, and `froxel_scatter.comp`.

### Shadows & Post-Processing Pipeline

- **Parallel-Split / Cascaded Shadow Maps (PSSM / CSM)**: Fan Zhang, Hanqiu Sun, Leilei Xu, Lee Kit Lun (VRCIA 2006), [*Parallel-Split Shadow Maps for Large-Scale Virtual Environments*](https://doi.org/10.1145/1128923.1128975) — implemented in `resources/shadow/cascades.xu` and `rendering/three_d/shaders/shadow.inc`.
- **Percentage-Closer Soft Shadows (PCSS)**: Randima Fernando (SIGGRAPH 2005 Sketches), [*Percentage-Closer Soft Shadows*](https://doi.org/10.1145/1187112.1187153) — implemented in `rendering/three_d/shaders/shadow.inc`.
- **GTAO Ambient Occlusion & Multi-Bounce Colored AO**: Jorge Jimenez, Xian-Chun Wu, Angelo Pesce, Adrián Jarabo (SIGGRAPH 2016 Courses), [*Practical Real-Time Strategies for Accurate Indirect Occlusion*](https://www.activision.com/cdn/research/Practical_Real_Time_Strategies_for_Accurate_Indirect_Occlusion_NEW%20VERSION_COLOR.pdf) — implemented in `rendering/three_d/shaders/gtao.comp`, `gtao_blur.comp`, and `post_composite.frag`.
- **13-Tap Bloom Downsampling & Interleaved Gradient Noise (IGN)**: Jorge Jimenez (SIGGRAPH 2014 Advances in Real-Time Rendering), [*Next Generation Post Processing in Call of Duty: Advanced Warfare*](https://www.iryoku.com/next-generation-post-processing-in-call-of-duty-advanced-warfare/) — implemented in `rendering/three_d/shaders/bloom_down.comp`, `bloom_up.comp`, `gtao.comp`, `ssr.comp`, and `taa_resolve.comp`.
- **High-Quality Temporal Anti-Aliasing (TAA)**: Brian Karis (SIGGRAPH 2014 Advances in Real-Time Rendering), [*High-Quality Temporal Supersampling*](https://de45xmedrsdbp.cloudfront.net/Resources/files/TemporalAA_small-59732822.pdf) ([Course Page](https://advances.realtimerendering.com/s2014/)); Marco Salvi (GDC 2016), [*An Excursion in Temporal Supersampling*](https://developer.download.nvidia.com/gameworks/events/GDC2016/msalvi_temporal_supersampling.pdf) — implemented in `rendering/three_d/shaders/taa_resolve.comp`.
- **Hi-Z Screen-Space Reflections (SSR)**: Yasin Uludag (GPU Pro 5, CRC Press, 2014), [*Hi-Z Screen-Space Cone-Traced Reflections*](https://doi.org/10.1201/b16668) — implemented in `rendering/three_d/shaders/ssr.comp` and `hiz_*.comp`.
- **Tone Mapping (Reinhard & ACES Filmic)**: Erik Reinhard, Michael Stark, Peter Shirley, James Ferwerda (SIGGRAPH 2002), [*Photographic Tone Reproduction for Digital Images*](https://doi.org/10.1145/566570.566575); Krzysztof Narkowicz (2016), [*ACES Filmic Tone Mapping Curve*](https://knarkowicz.wordpress.com/2016/01/06/aces-filmic-tone-mapping-curve/) — implemented in `rendering/three_d/shaders/post_composite.frag` and `rendering/two_d/shaders/lighting_2d.frag`.

### Geometry, Mesh Processing, Math & Skeletal Animation

- **MikkTSpace Tangent Space Generation**: Morten S. Mikkelsen (Master's Thesis, University of Copenhagen / DIKU, 2008), *Simulation of Wrinkled Surfaces Revisited* ([Official MikkTSpace Reference](https://github.com/mmikk/MikkTSpace)) — implemented in `resources/mesh/mikktspace.xu`.
- **Quadric Error Metric Mesh Simplification (QEM)**: Michael Garland & Paul S. Heckbert (SIGGRAPH 1997), [*Surface Simplification Using Quadric Error Metrics*](https://doi.org/10.1145/258734.258849) — implemented in `resources/mesh/qem.xu`.
- **BSP-Tree Polyhedral Boolean Operations (CSG)**: Bruce Naylor, John Amanatides, William Thibault (SIGGRAPH 1990), [*Merging BSP Trees Yields Polyhedral Set Operations*](https://doi.org/10.1145/97880.97892) — implemented in `modeling/csg_eval.xu`.
- **Watertight Ray/Triangle Intersection**: Sven Woop, Carsten Benthin, Ingo Wald (JCGT 2013), [*Watertight Ray/Triangle Intersection*](https://jcgt.org/published/0002/01/05/) — implemented in `foundation/math/geometry.xu`.
- **Centripetal Catmull-Rom Spline Parameterization**: Cem Yuksel, Scott Schaefer, John Keyser (Computer-Aided Design, 2011), [*Parameterization and Applications of Catmull-Rom Curves*](https://doi.org/10.1016/j.cad.2010.08.008) — implemented in `foundation/math/scalar_curves.xu`.
- **Quaternion Interpolation, Uniform Random Rotations & Numerically Robust Angles**: Ken Shoemake (SIGGRAPH 1985), [*Animating Rotation with Quaternion Curves*](https://doi.org/10.1145/325165.325242); Ken Shoemake (Graphics Gems III, 1992), [*Uniform Random Rotations*](https://doi.org/10.1016/B978-0-08-050755-2.50036-1); Du Q. Huynh (JMIV 2009), [*Metrics for 3D Rotations: Comparison and Analysis*](https://doi.org/10.1007/s10851-009-0161-2); William Kahan (UC Berkeley Technical Notes), [*Miscalculating Area and Angles of a Needle-like Triangle*](https://people.eecs.berkeley.edu/~wkahan/Triangle.pdf) — implemented in `foundation/math/quaternion.xu`, `foundation/math/math3d.xu`, and `rendering/three_d/ddgi3d.xu`.
- **Parallel Transport Frames**: Richard L. Bishop (American Mathematical Monthly, 1975), [*There Is More Than One Way to Frame a Curve*](https://doi.org/10.1080/00029890.1975.11993807) — implemented in `vfx/ribbon.xu`.
- **FABRIK Inverse Kinematics**: Andreas Aristidou & Joan Lasenby (Graphical Models, 2011), [*FABRIK: A Fast, Iterative Solver for the Inverse Kinematics Problem*](https://doi.org/10.1016/j.gmod.2011.05.003) — implemented in `animation/skeletal/ik.xu`.
- **Dual Quaternion Skinning (DQS) & Inertialization**: Ladislav Kavan, Steven Collins, Jiří Žára, Carol O'Sullivan (ACM TOG, 2008), [*Geometric Skinning with Approximate Dual Quaternion Blending*](https://doi.org/10.1145/1409625.1409627); David Bollo (GDC 2018), [*Inertialization: High-Performance Animation Transitions in 'Gears of War'*](https://www.gdcvault.com/play/1025331/Inertialization-High-Performance-) — implemented in `formats/gltf/skin_pose.xu` and `animation/skeletal/state_machine.xu`.

### Physics Simulation, Vehicle Dynamics & Spatial Acceleration Structures

- **Extended Position-Based Dynamics (XPBD) & Rigid/Soft Body Simulation**: Miles Macklin, Matthias Müller, Nuttapong Chentanez (MIG 2016), [*XPBD: Position-Based Simulation of Compliant Constrained Dynamics*](https://doi.org/10.1145/2994258.2994272); Matthias Müller, Miles Macklin, Nuttapong Chentanez, Stefan Jeschke, Tae-Yong Kim (CGF / MIG 2020), [*Detailed Rigid Body Simulation with Extended Position Based Dynamics*](https://doi.org/10.1111/cgf.14105); Miles Macklin & Matthias Müller (MIG 2021), [*A Constraint-based Formulation of Stable Neo-Hookean Materials*](https://matthias-research.github.io/pages/publications/neohookean.pdf) — implemented in `physics3d/xpbd.xu`, `physics3d/joints.xu`, and `physics3d/softbody.xu`.
- **SAH Static BVH & Dynamic AABB Trees**: Ingo Wald (IEEE/EG RT 2007), [*On fast Construction of SAH-based Bounding Volume Hierarchies*](https://doi.org/10.1109/RT.2007.4342588); Erin Catto (GDC 2019), [*Dynamic Bounding Volume Hierarchies*](https://box2d.org/files/ErinCatto_DynamicBVH_Full.pdf) — implemented in `physics3d/bvh.xu` and `physics3d/dynamic_bvh.xu`.
- **Pacejka Magic Formula Tire Dynamics**: Hans B. Pacejka (Butterworth-Heinemann, 3rd ed., 2012), [*Tire and Vehicle Dynamics*](https://doi.org/10.1016/B978-0-08-097016-5.00001-2) — implemented in `physics3d/vehicle.xu`.

### Navigation, AI, Noise & Procedural Sampling

- **Reciprocal Velocity Obstacles (RVO) Crowd Avoidance**: Jur van den Berg, Ming Lin, Dinesh Manocha (ICRA 2008), [*Reciprocal Velocity Obstacles for Real-Time Multi-Agent Navigation*](https://doi.org/10.1109/ROBOT.2008.4543489) — implemented in `navigation/crowd.xu`.
- **Funnel / String-Pulling Path Straightening**: Der-Tsai Lee & Franco P. Preparata (Networks, 1984), [*Euclidean Shortest Paths in the Presence of Rectilinear Barriers*](https://doi.org/10.1002/net.3230140304); Mikko Mononen (2010), [*Simple Stupid Funnel Algorithm*](https://digestingduck.blogspot.com/2010/03/simple-stupid-funnel-algorithm.html) — implemented in `navigation/mod.xu` and `navigation/tiles.xu`.
- **Reactive Behavior Trees**: Michele Colledanchise & Petter Ögren (CRC Press, 2018), [*Behavior Trees in Robotics and AI: An Introduction*](https://doi.org/10.1201/9780429489105) ([arXiv preprint](https://arxiv.org/abs/1709.00084)) — implemented in `ai/bt/mod.xu`.
- **Perlin Gradient Noise**: Ken Perlin (SIGGRAPH 1985), [*An Image Synthesizer*](https://doi.org/10.1145/325334.325247); Ken Perlin (SIGGRAPH 2002), [*Improving Noise*](https://doi.org/10.1145/566570.566636) — implemented in `foundation/math/noise.xu`.
- **Fast Poisson Disk Sampling**: Robert Bridson (SIGGRAPH 2007 Sketches), [*Fast Poisson Disk Sampling in Arbitrary Dimensions*](https://doi.org/10.1145/1278780.1278807) — implemented in `foundation/math/random.xu`.
- **Xoshiro128++ PRNG**: David Blackman & Sebastiano Vigna (ACM TOMS, 2021), [*Scrambled Linear Pseudorandom Number Generators*](https://doi.org/10.1145/3460772) — implemented in `foundation/math/random.xu`.

### Audio DSP & 3D Spatial Audio

- **Artificial Reverberation (Schroeder & Moorer)**: Manfred R. Schroeder (JAES 1962, 10(3): 219–223), [*Natural Sounding Artificial Reverberation*](https://www.aes.org/e-lib/browse.cfm?elib=659); James A. Moorer (Computer Music Journal, 1979), [*About This Reverberation Business*](https://doi.org/10.2307/3680280) — implemented in `audio/mixer/dsp.xu`.
- **Audio EQ Biquad Filter Cookbook**: Robert Bristow-Johnson (W3C Audio Working Group Note), [*Cookbook Formulae for Audio EQ Biquad Filter Coefficients*](https://www.w3.org/TR/audio-eq-cookbook/) — implemented in `audio/mixer/dsp.xu`.
- **Spherical-Head Interaural Time Difference (Woodworth ITD)**: Robert S. Woodworth (1938), *Experimental Psychology* (Henry Holt & Co.); and azimuthal spherical-head ITD analysis George F. Kuhn (JASA 1977), [*Model for the interaural time differences in the azimuthal plane*](https://doi.org/10.1121/1.381498) — implemented in `audio/mixer/spatial.xu`.

## License

Licensed under the [Xu Commercial License 1.0](LICENSE) (free for personal, non-commercial, and evaluation use; commercial, production, and AI/ML training uses require a separate written commercial license — see [xulang.org](https://xulang.org)).
