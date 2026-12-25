# AI-Native Workflow Guide (MCP / Deterministic Replay / Argus / Critic)

Nexus `0.1.10` introduces a Talos-inspired **AI-Native closed-loop workflow** on top of the full industrial rendering, physics, and multi-platform engine stack. AI coding agents (Claude Code, Codex, Cursor, Antigravity) can iterate end-to-end with low token overhead: structured patch → static critic check → deterministic replay → headless playtest → multi-lighting HDR material comparison → four-pipeline parity gate → XuScript debugging → human Activity Feed review & one-click revert.

## 1. Native MCP Server (`nexus-mcp`)

Build and self-test the stdio JSON-RPC 2.0 MCP server (supports both newline-delimited JSON and `Content-Length:` framing):

```sh
xu build cmd/nexus_mcp -o build/nexus-mcp
./build/nexus-mcp --self-test
```

### Exposed MCP Tools (22)

| Tool | Purpose |
| --- | --- |
| `project.info` | Load `project.json` and return compact scene and asset UID inventories |
| `scene.inspect` | Return a compact JSON summary of a `.xuscene` file |
| `scene.patch` | Atomic semantic edits (`add_node`, `remove_node`, `rename_node`, `set_visible`, `set_trs_3d`, `set_transform_2d`, `set_material_override`, `set_solid_pipe`, `spawn_solid_pipe`) with `dry_run` diff preview and optional auto-`critic.check` |
| `scene.render` | Render a `.xuscene` 3D world with AgX SAH-BVH path tracing (optional À-Trous denoiser) or soft-HDR rasterization |
| `material.write` | Create or update a PBR `MaterialOverrideAttachment` on a `Node3D` slot |
| `material.compare` | Render a material swatch under `afternoon_sun`, `backlight`, and `dusk` using pure-CPU HDR and emit numeric delta multipliers |
| `material.parity` | Verify material & lighting parity across CPU Soft-HDR, SAH-BVH Path Tracer, WebGL `NX3D` v1, and optional hardware GPU PBR |
| `critic.check` | Unified project `doctor` + scene/transform/PBR energy-conservation/physics/budget validation |
| `critic.play` | Deterministic headless `NavMesh3D` playtest auditing unreachable goals, softlocks, out-of-bounds, silent audio, and replay determinism |
| `xacp.call` | Invoke any live runtime/editor XACP op (including Argus inspection, script debugging, and replay controls) |
| `controls.list` / `controls.set` | List and atomically CAS-mutate `.xuhuman` parametric character/expression/style controls |
| `viewport.capture_triptych` / `character.measurements` / `fitting.critic` / `character.studio` | Digital human landmark triptych rendering, anthropometrics, IoU/contact regression checks, and export |
| `solid.spec` / `solid.eval` / `solid.audit` / `character.attach_prop` | `.xupipe` declarative hard-surface CAD, 2-manifold auditing, path-traced preview, and rigged prop mounting |
| `xuhead.studio` | Inspect/build/map/render/export `.xuhead` parametric anatomical head models (OpenXR 68 ↔ ARKit 52) |
| `script.inspect` | Inspect compiled `.xubc` metadata, disassemble all 37 opcodes, and optionally run one debugged tick with line breakpoint or field watchpoint |

### Built-in Agent Recipes (MCP Resources)

- `nexus://recipes/index`
- `nexus://recipes/scene-patch`
- `nexus://recipes/xuscript-quickstart`
- `nexus://recipes/pbr-materials`

## 2. Deterministic Simulation, State Fingerprinting & `InputTape` v2

- `input/replay.xu` adds `TAPE_VERSION_V2` (backward compatible with v1) with `seed`, `ticks_per_second`, and SHA-256 `checkpoints`.
- `integration/world` adds `new_deterministic_world_2d/3d`, `set_seed`, `step_fixed()`, and `state_fingerprint()` producing a canonical 64-char lowercase SHA-256 hex digest over tick count, PRNG state, clock, preorder `SceneTree` topology/transforms, active timers, and pending events.
- `DeterministicReplaySession` (`step_one`, `run_to_frame`) replays recorded input tapes and pinpoints `first_mismatch_frame` on any divergence.

## 3. Argus Deep Inspection & Parallel Headless Instances

- `xacp` exposes 9 Argus ops: `nexus.physics.inspect`, `nexus.anim.inspect`, `nexus.ecs.query`, `nexus.frame.profile`, `nexus.determinism.state`, `nexus.script.inspect` (`PERM_INFO`), plus `nexus.replay.load`, `nexus.replay.step`, and `nexus.script.breakpoint` (`PERM_UI_MUTATE`).
- `integration/inspect` collects snapshots without coupling `xacp` to heavy engine subsystems.
- `xacp.parse_headless_cli()` parses `--headless`, `--xacp-tcp`, `--xacp-port 0` (ephemeral OS-assigned port for concurrent headless agent runs), `--seed <N>`, and `--fixed-dt <sec>`.

## 4. `nexus-project` CLI Commands

```sh
./build/nexus-project critic project.json --json --strict
./build/nexus-project scene-patch scenes/main.xuscene --ops ops.json --dry-run --json
./build/nexus-project render-parity --suite --gpu --json
./build/nexus-project script-inspect path/to/mod.xubc --disasm --tick --watch acc
./build/nexus-project material-compare --base 0.2,0.18,0.15 --roughness 0.5 --ref-luma 0.65 --json
```

## 5. Editor Activity Feed & One-Click Revert

`cmd/project_editor/editor_activity.xu` maintains a bounded 64-entry audit feed of agent mutations with semantic `.xuscene` diff summaries and `before/after` snapshots, exposed via XACP control node `900025` (`activity:revert_last`) for idempotent one-click rollback integrated with the editor undo stack.

## 6. Verification

```sh
make agent-ai-test XU=/path/to/xu
```
