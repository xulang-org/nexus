# AI-Native Workflow Guide (MCP / Deterministic Replay / Argus / Critic)

Nexus `0.1.9` introduces a Talos-inspired **AI-Native closed-loop workflow** on top of the full industrial rendering, physics, and multi-platform engine stack. AI coding agents (Claude Code, Codex, Cursor, Antigravity) can iterate end-to-end with low token overhead: structured patch → static critic check → deterministic replay → headless playtest → multi-lighting HDR material comparison → human Activity Feed review & one-click revert.

## 1. Native MCP Server (`nexus-mcp`)

Build and self-test the stdio JSON-RPC 2.0 MCP server (supports both newline-delimited JSON and `Content-Length:` framing):

```sh
xu build cmd/nexus_mcp -o build/nexus-mcp
./build/nexus-mcp --self-test
```

### Exposed MCP Tools (8)

| Tool | Purpose |
| --- | --- |
| `project.info` | Load `project.json` and return compact scene and asset UID inventories |
| `scene.inspect` | Return a compact JSON summary of a `.xuscene` file |
| `scene.patch` | Atomic semantic edits (`add_node`, `remove_node`, `rename_node`, `set_visible`, `set_trs_3d`, `set_transform_2d`, `set_material_override`) with `dry_run` diff preview and optional auto-`critic.check` |
| `material.write` | Create or update a PBR `MaterialOverrideAttachment` on a `Node3D` slot |
| `material.compare` | Render a material swatch under `afternoon_sun`, `backlight`, and `dusk` using pure-CPU HDR and emit numeric delta multipliers |
| `critic.check` | Unified project `doctor` + scene/transform/PBR energy-conservation/physics/budget validation |
| `critic.play` | Deterministic headless `NavMesh3D` playtest auditing unreachable goals, softlocks, out-of-bounds, silent audio, and replay determinism |
| `xacp.call` | Invoke any live runtime/editor XACP op (including Argus inspection and replay controls) |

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

- `xacp` exposes 7 new ops: `nexus.physics.inspect`, `nexus.anim.inspect`, `nexus.ecs.query`, `nexus.frame.profile`, `nexus.determinism.state` (`PERM_INFO`), plus `nexus.replay.load` and `nexus.replay.step` (`PERM_UI_MUTATE`).
- `integration/inspect` collects snapshots without coupling `xacp` to heavy engine subsystems.
- `xacp.parse_headless_cli()` parses `--headless`, `--xacp-tcp`, `--xacp-port 0` (ephemeral OS-assigned port for concurrent headless agent runs), `--seed <N>`, and `--fixed-dt <sec>`.

## 4. `nexus-project` CLI Commands

```sh
./build/nexus-project critic project.json --json --strict
./build/nexus-project scene-patch scenes/main.xuscene --ops ops.json --dry-run --json
./build/nexus-project material-compare --base 0.2,0.18,0.15 --roughness 0.5 --ref-luma 0.65 --json
```

## 5. Editor Activity Feed & One-Click Revert

`cmd/project_editor/editor_activity.xu` maintains a bounded 64-entry audit feed of agent mutations with semantic `.xuscene` diff summaries and `before/after` snapshots, exposed via XACP control node `900025` (`activity:revert_last`) for idempotent one-click rollback integrated with the editor undo stack.

## 6. Verification

```sh
make agent-ai-test XU=/path/to/xu
```
