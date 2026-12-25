# Nexus Node Scenes, Project Scaffolding & Verification Contracts Guide

> Back to Overview: [README.en.md](../README.en.md)

## Node Scene Files

`integration/scene` saves node scenes as `.xuscene`, and loaded documents can be converted to existing `PackedScene` objects for repeated instantiation.
Saved data covers plain groups, Node2D/Node3D hierarchy, names, local transforms, visibility, process modes, and camera parameters.
Loading supports versions 1 through 8. Saving writes the minimum version required by the declared features. Attachment arrays defined by that version are written as `[]` even when unused.
Tree pause and execution state are managed by the application. Surface, audio, script, light, 3D sprite, and tilemap attachments are managed by their respective service integration packages.

| Minimum Version | Added Scene Fields |
| --- | --- |
| 1 | Nodes and basic attachments |
| 2 | Node3D perspective camera |
| 3 | Node3D orthographic camera and Node2D camera |
| 4 | `lights[].cascades` for directional lights |
| 5 | `lights[].shadow` for point and spot lights; see [Saving and Restoring Scene Lights](RENDERING.md#saving-and-restoring-scene-lights) |
| 6 | `surfaces[].lod` for GLB surfaces; see [Declaring Distance LOD in Scenes](RENDERING.md#declaring-distance-lod-in-scenes) |
| 7 | `sprites_3d`, `tilemaps_2d`, and their `image_rgba` PNG resources; see [2.5D Examples](RENDERING.md#2-5d-examples) |
| 8 | `tilemaps_2d[].solid_tiles` storing solid collision tile IDs per layer; use `[]` when a layer has no solid tiles |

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
// For a one-shot instantiation, you can also call files.instantiate(&loaded, $&tree, parent, "Loaded").
```

[`examples/scene_file/main.xu`](../examples/scene_file/main.xu) restores mixed nodes from a file, explicitly binds materials, preserves hidden nodes, and chooses perspective or orthographic projection via `tree.camera_view_projection_3d` based on the node's lens. Plain Node3D nodes use the default perspective lens. `scene.new_camera_node_2d` derives the camera from the node's world position and X-axis direction, with zoom controlled by the lens's `zoom`. Re-reading after moving the parent node updates the view.
To save, exit, and reload in a fresh process:

```sh
make demo-scene-file
./build/scene-file --frames 1 --save build/saved-world.xuscene
./build/scene-file --scene build/saved-world.xuscene --frames 120 --capture build/scene-file.png
```

Run `make scene-camera-gpu-test` to re-verify orthographic and 2D rendering for the same scene. This target renders both the original file and the saved file reloaded in a fresh process using `scene-file --camera Ortho` and `two-d --camera-scene`, and compares the PNGs.

| Contract | Behavior |
| --- | --- |
| File | UTF-8 JSON with `format: "xu.scene"`, integer `version` 1–8, `nodes`, `resources`, `surfaces`, `audio_buses`, `audio_emitters`, `scripts`, `script_connections`, and `lights`. Versions 7+ also include `sprites_3d` and `tilemaps_2d`. Unknown versions, fields, or types fail with an error |
| Nodes | Single-root preorder array; root `parent=-1`, all other `parent` values are array indices within the current ancestor chain; sibling names must be unique |
| Names | 1–255 UTF-8 bytes; rejects control characters, `/`, `.`, `..`; standard JSON escaping preserves quotes, backslashes, and Unicode |
| Transforms | `[a,b,c,d,tx,ty]` for Node2D; 16 column-major numbers for Node3D with last row `[0,0,0,1]`; groups have no `transform` |
| Lenses | Node3D perspective lens since v2 (`vertical_fov` in radians, `near`, `far`). v3 Node3D orthographic lens uses `projection: "orthographic"`, `vertical_size`, `near`, `far`. v3 Node2D camera uses `design_width`, `design_height`, `zoom`. Lenses are copied independently with `PackedScene`, and 3D projection uses finite Reverse-Z |
| Numbers | Finite `f64` formatted with the SDK's shortest round-trip decimal representation to avoid precision loss from ordinary string formatting; supports shear and negative scale without forcing TRS decomposition |
| Modes | `inherit` / `pausable` / `always` / `when_paused` / `disabled`; visibility and mode save local values and inherit along the target tree after loading |
| Scale Limits | Both load and save enforce a 4 MiB file limit and 131,072 JSON nodes. Scenes hold up to 4,096 nodes and depth up to 256 levels including the root |
| Instantiation | Validated in a private tree first, then reuses `PackedScene`'s target-name and capacity preflight checks; failures do not mutate the target tree or fire `ready` notifications |
| Identity | Each instantiation allocates target-tree IDs; parent indices belong only to the file and are not resource UIDs or stable cross-save node identities; the root name is set by the instantiation argument |
| Atomic Save | Encodes in full, writes an exclusive temp file in the same directory, closes, and renames; on failure the old file stays intact and the temp file is cleaned up; no `fsync` durability or multi-file transaction guarantees |

`capture_nodes` preserves the subtree root's local transform and drops its external parent relationship; queued-free or invalid nodes are rejected.
Each instance owns independent node storage; deletion, reuse, and process notifications follow `SceneTree` contracts without serializing transient execution state.
Pure resource/format packages are compiled and run in isolated directories without `SceneTree`, SDL, or native archives; scene adapters do not initialize SDL/GPU.
Both scene node and script restoration are built and run cross-process in temporary directories without native archives or rendering/audio/compiler-frontend source code. Audio restoration links only the audio device archive and does not require the GPU archive.

All scene semantics stay in the engine; JSON, UTF-8 validation, exact floating-point formatting, and file operations reuse the Xu standard library. Compiler fixes are maintained separately without pushing scene semantics into the SDK.
Regressions cover 94 malformed-file checks, the 4,096-node / 256-depth boundary, failed binds / file replacements, and cross-process reloads. After saving and restoring cameras, the orthographic and 2D Metal outputs match pixel-for-pixel.
GLB sources and surface attachments are covered in the next section; project-level static GLB UID indexing and incremental re-import are in the project tooling section. Project indexing for other asset types, instance overrides, and runtime hot swapping remain to be implemented.

## Scene Resources & GLB Surface Restoration

`.xuscene` `resources` and `surfaces` describe pinned sources and surface bindings, allowing automatic restoration of GLB meshes, materials, and five-slot textures in a new process.
Starting at version 6, `surfaces` can declare coarser GLB primitives and switching thresholds via `lod`. `resources` use the same fields and validation across versions.

```xu
loader #"github.com/xulang-org/nexus/integration/scene_render"

$models := loader.load(&device, "world.xuscene") >>>
parent := tree.root()
instance := models.instantiate($&scene, $&tree, parent, "World") >>>
// Read the active camera's world position and call scene.select_lods before scene.draw_lit.
// models must stay alive while these weak-reference draws run.
models.save("saved.xuscene", &tree, instance) >>>
```

Resource declaration example (node array omitted):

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

`sha256` must match the referenced file exactly. See the full runnable scene in
[`examples/scene_assets/assets/world.xuscene`](../examples/scene_assets/assets/world.xuscene).
Its ten nodes declare eight surfaces and one source model; after saving and reopening in a new process, Metal completes 120 frames with 8 instances and 16 triangles per frame.

```sh
make demo-scene-assets
# Stage the scene and source files in a writable build directory, save, and reopen in a new process.
mkdir -p build/scene-assets
cp examples/scene_assets/assets/world.xuscene examples/scene_assets/assets/panels.glb build/scene-assets/
./build/scene-assets-demo --scene build/scene-assets/world.xuscene --frames 1 --save build/scene-assets/saved.xuscene
./build/scene-assets-demo --scene build/scene-assets/saved.xuscene --frames 120 --capture build/scene-assets.png
```

| Contract | Current Behavior |
| --- | --- |
| Identity / Version | Non-zero 32-char lowercase hex resource ID for identity, 64-char SHA-256 for source version; `integration/scene.new_resource_id()` reuses the stdlib cryptographic RNG for 128-bit IDs |
| Path Resolution | Paths are relative to the scene file's directory, 1–1,024 UTF-8 bytes using `/`; rejects absolute paths, drive letters, backslashes, empty segments, and `.` / `..` segments |
| Resources | Surfaces use `glb_model`; IDs and paths must be unique within a document. A project manifest can maintain one stable UID for the same GLB across multiple scenes |
| Surfaces | At most one surface per Node3D, declaring base resource ID, source primitive index, and optional LOD; reads flattened primitives from the pinned source version and uses the scene node's transform |
| Preparation | Bounded read of each source, verifying full-byte SHA-256 before parsing/uploading; within a single prepare call, sources with matching hashes share one owning GLB model, while each path is still read and verified individually |
| Budgets | 1–32 resources, 1–4,096 surfaces; at most 16 MiB per GLB and 32 MiB cumulative across all source reads; existing per-model PNG decode and GPU mesh/image budgets continue to apply |
| Commit / Publish | After all uploads succeed and actual primitive bounds are verified, all GPU surfaces are preflight-checked off-tree before instantiating target nodes and bindings; capacity, name, cross-device, or closed-resource failures leave no partial target nodes |
| Rebinding | `models.bind` checks total node count, names, types, parent relations, and all candidate resources on an existing instance before committing in bulk; local transforms, visibility, and process modes can be mutated at runtime |
| Ownership | `SceneModels3D` owns deduplicated source models, source models own meshes/images, and the scene holds weak references; closing or dropping invalidates old bindings, and `close` is idempotent |
| Saving | `models.capture` saves current node values while preserving declared resource IDs, paths, hashes, primitives, and LOD configs; `models.save` rebases relative paths to the target directory and reuses atomic file replacement; sources must reside within the target directory |

For staged assembly, `loader.prepare(&device, document, base_directory)` accepts a validated document and prepares its resources;
`resource.with_attachments` supplies source, surface, audio, script, routing, and light descriptors together, passing empty arrays explicitly for unused categories. `files.to_packed` / `files.instantiate` reject documents with attachments;
explicit `files.to_packed_nodes` builds nodes only, after which the caller must restore surfaces via `models.bind`. `capture_nodes` remains strictly scoped to nodes.

Saving does not copy, pack, or rewrite GLBs, nor does it infer runtime temporary material swaps or ad-hoc attachment edits; capturing relies on the originally declared topology, so renaming, adding/removing, or reparenting nodes requires rebuilding the declaration.
Primitive indices belong to the hash-pinned source version. Project builds verify index ranges, LOD triangle counts, and vertex attributes required by the base material. Reordering primitives in a source GLB requires checking scene bindings.
GLB surfaces, audio, scripts, and 2D/3D cameras can all be saved to scene files; instance overrides remain to be implemented. GLBs themselves remain restricted to PNG/OPAQUE/UV0/explicit normals and tangents.

Pure data and codec packages remain free of file/SceneTree/GPU dependencies, and isolated builds include full attachment descriptors; the new runtime integration packages only compose existing services without modifying the native renderer or Xu stdlib.
Regressions cover 69 malformed resource/path/binding/LOD format cases, round-trips with 4,096 plain surfaces, and write-budget checks on dense LOD documents. GPU checks verify rollback on SHA mismatch, corrupt PNG, invalid normals, out-of-range actual primitives, and source budget failure,
as well as cross-device checks, closed models, preserving prior materials when a later node fails, path rebasing on save, and preserving the old file on failure.
Hardware GPU coverage in this round remains macOS arm64 / Metal; Vulkan and D3D12 await verification on their respective platforms.

## Standard Game Project Layout

For indie games built with Nexus, we recommend the official standard project layout, with `nexus-project init`, `doctor`, and `layout` to scaffold, diagnose, and connect multi-platform distribution:

```text
<my_game>/
├── xu.xun                  # Xu module manifest (requires github.com/xulang-org/nexus)
├── project.json            # nexus.project v1 main manifest (optional meta / paths / platforms + assets / scenes)
├── .gitignore              # Ignores build/, .nexus/, *.xubc
├── src/                    # Game source code (main.xu entry point and src/game/ modules)
├── scenes/                 # .xuscene scenes (create_scene writes here automatically)
├── prefabs/                # Reusable .xuscene prefab templates
├── assets/                 # models/, textures/, audio/, animations/, shaders/
├── scripts/                # XuScript (.xus) and .schema.json
├── locales/                # strings.json (nexus.i18n v1 localization catalog)
├── config/                 # input_bindings.json, perf_budgets.json, platform_mapping.json
├── platforms/              # steam.json, xbox.json, playstation.json, switch.json, taptap.json, mobile/, miniprogram/
├── tests/                  # Game tests and performance budget regressions
└── build/ & .nexus/        # [Git-ignored] Build artifacts, generations/, and editor cache
```

```sh
make project-cli project-validator
./build/nexus-project layout
./build/nexus-project init ./my_game --name "Star Odyssey" --id com.studio.starodyssey --template 3d --locale zh-CN --platforms all --nexus-path "$(pwd)"
# Accepts a directory or project.json; supports --fix (--dry-run preview), --toolchain, --category <name>, --json, --strict
./build/nexus-project doctor ./my_game --toolchain
./build/nexus-project doctor ./my_game --fix --dry-run
(cd ./my_game && xu check src/main.xu && xu build src/main.xu -o build/game && ./build/game --smoke)
./build/nexus-project steam-stage ./my_game/project.json --output ./my_game/build/stage-steam
```

Minimal project manifests containing only the 4 fields `format`, `version`, `assets`, and `scenes` (such as `examples/*` in this repo) remain 100% backward compatible. For the full schema definition, see [resources/project/mod.xu](../resources/project/mod.xu) (or run `./build/nexus-project layout`); the automated verification target is `make project-scaffold-test`.

## Project Asset Indexing & Scene Editing

`project.json` uses `format: "nexus.project"`, `version: 1`, `assets`, and `scenes`. The asset table maps stable 128-bit UIDs to in-project GLB or PNG paths. The scene table maps output filenames to in-project `.xuscene` source files. Mesh surfaces, tilemaps, and Sprite3D atlases can reference assets by UID, and multiple scenes can share the same UID.

```sh
make project-cli project-validator project-preview
./build/nexus-project build examples/scene_assets/project.json --output build/project-gallery --validator build/nexus-project-validate
./build/nexus-project-preview --scene "$(./build/nexus-project scene gallery.xuscene --output build/project-gallery)"
```

`register <project.json> <source-relative.glb>` assigns an ID. After moving a source file, run `relocate <project.json> <uid> <new-relative.glb>` to update its path. On subsequent `build` runs, renames do not alter scene references; asset edits only re-validate that asset and the scenes depending on it. Change detection uses SHA-256, and switching validators invalidates and re-verifies the cache. Import reuses Xu scene decoding, GLB PBR validation, and image decoding, scoped to static GLBs with embedded images.

Builds produce read-only scene and asset generations and switch the published entry atomically via `current.json`. If a GLB or any dependent scene fails validation, the previous generation entry and artifacts stay intact. The output directory must be on a filesystem supporting hard links. At runtime, the existing `.xuscene` and source-hash contracts continue to apply.

```sh
make demo-project-editor
make demo-course-editor
```

Both the desktop editor (`cmd/project_editor`) and the project builder (`cmd/project`) are implemented in pure Xu (native XUUI desktop UI) with no Python/Tk runtime required. The demo commands edit writable copies inside `build/`. The workspace, snap settings, and native 3D viewport use XUUI Light (Paper) tokens. Drag the dividers to resize the Scene Tree, Top View, and Inspector panes.

- On the left, select a node in **Scene Tree**, pick a GLB in **Assets**, click **Place GLB**, and place it in Top View. Press `Esc` to exit placement mode.
- In the center **Top View**, scroll to zoom around the cursor, right-drag to pan, and click **Fit** or focus the canvas and press `F` to frame nodes. Click **3D View** to open the perspective viewport.
- On the right **Inspector**, edit name, visibility, and local position, then click **Apply Changes**. The name input uses a XUUI outlined Field with the label embedded in the border, length/validation hints underneath, and `×` to clear. The top bar provides Undo, Redo, **Save Scene**, and **Preview**. Use `Cmd+S` or `Ctrl+S` to save the active scene; the bottom bar shows save status.

Courses read axis-aligned boxes from the `Solids` subtree and wedge ramps rising toward `-Z` from the optional `Ramps` subtree. `Spawn` and `Finish` specify the spawn point and goal respectively.

CPU and hardware GPU regressions use two scenes sharing one GLB alongside a third independent scene. They cover UID relocation, selective rebuilds, corrupt assets, out-of-range primitives, and rollback on LOD material incompatibility. Run `make project-test project-gpu-test project-editor-test` to verify the asset, rendering, and editor paths.

### Native 3D Edit Viewport

Click **3D View** in the **Top View** title bar. A standalone native GPU window opens with the current scene draft, including unsaved edits. The scene renders with static GLB PBR materials and fixed editor lighting.

| Input | Action |
| --- | --- |
| Left click | Picks the nearest visible mesh triangle along the ray, honoring camera clipping, single/double-sided materials, and current LOD |
| Shift + Left click | Adds or removes a mesh from the selection. Selected node origins show dark markers; local-axis mode highlights the last selected node in vermilion |
| `1`, drag arrow | Translates along X, Y, or Z in the active coordinate frame |
| `2`, drag ring | Rotates around the corresponding axis. Rings nearly edge-on to the camera hide automatically; orbit to access them |
| `3`, drag handle | Scales along the corresponding axis. Dragging the center cube scales uniformly across all three axes |
| `Q` | Toggles World vs. Local axes. Multi-selection uses the last selected node as the local-axis reference |
| `S` | Toggles snapping. Default step sizes are 0.25 world units (move), 15° (rotate), and 10% relative factor (scale) |
| Right-drag, Middle-drag, Scroll | Orbit, pan, and zoom view distance |
| `F`, `Home` | Focus current selection / frame all visible meshes |
| `Enter`, `Esc` | Apply transforms and return to editor / cancel. Pressing `Esc` or losing window focus mid-drag restores the entire selection to its pre-drag state |

Multi-selection transforms around the average origin of the valid selected nodes. When both parent and child are selected, the child moves with the parent. Local axes are orthogonalized from the reference node's world matrix, stripping scale and shear while preserving reflection handedness. Axis directions stay locked during a drag, and results write back to each node's local affine matrix.

Click **Snap Settings** in the **Top View** title bar to set translation step (0.0001–1,000,000 world units), rotation step (0.01–180°), and scale step (0.01–100%). Outlined Fields show units inside the box and per-field validation hints below, preserving pending invalid input for correction. Clicking **Apply** writes the steps to `editor-snap.json` in the `--output` directory. Reopening the 3D viewport or restarting the editor restores these values. Standalone `nexus-project-viewport` also accepts `--snap-move`, `--snap-rotate`, and `--snap-scale`. Snapping is toggled per viewport session with `S`, and the status bar shows the active tool's step size.

World-axis translation snaps the shared pivot's coordinate along the dragged axis to the grid; local-axis translation snaps from the drag origin in configured increments. Clicking a handle preserves position. Rotation and scale measure from the drag-start state. Scale factor is clamped to `[0.01, 100]` and steps to the nearest increment inside that range when snapping is enabled (for example, a 40% step allows scaling down to 0.2× or up to 1.4×).

Applying merges node transforms back into the same draft, and the entire viewport session can be undone or redone as a unit. If the draft was concurrently modified in the main editor, stale viewport results are rejected. Click **Save Scene** to write the scene source file, then **Preview** to build and run the published build.

`make project-picking-test` checks occlusion order, mirrored and non-uniform scales, inherited visibility, clip range, and empty space inside a bounding box but outside triangles. `make project-editor-test` verifies step input validation and persistence, and validates on Metal multi-selection, parent-child transform inheritance, default and custom steps, local-axis snapping under mirror and shear, undo/redo, publish, and stale-result rejection. It also retains a regression that translates a ramp and auto-completes the course.

## Scene & Service Composition Example

Consumer `xu.xun`:

```yaml
module: example/my_game
version: !ver 0.1.0
xu: !ver 0.20.27
require:
  "github.com/xulang-org/nexus": file:/path/to/nexus
```

Run `make native` in the engine directory first when GPU or audio devices are needed; pure scenes and scripts require no native archives.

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
// Main loop reads platform events, updates input via integration/input,
// schedules fixed steps with clock.advance, computes motion with physics.move_and_slide,
// writes results back to tree; integration/rendering reads the tree and submits to rendering.
```

See [`examples/arena/main.xu`](../examples/arena/main.xu) for the complete main loop, device initialization, exit paths, and multi-frame execution. Run [`examples/headless/main.xu`](../examples/headless/main.xu) to execute the simulation standalone.

## Core Contracts

| Concept | Interface & Contract |
| --- | --- |
| Scene Tree | `SceneTree` owns node storage exclusively; node IDs are valid only for the originating tree and invalidate on free/reuse |
| Node Paths | `find_node` supports relative paths, absolute paths, `.`, and `..`; sibling node names must be unique |
| Transforms | `Transform2D` / `Mat4` stored in separate pools; 2D +Y is down, 3D +Y is up, angles are in radians |
| Camera | `Camera2D` preserves design aspect ratio; provides position, rotation, zoom, viewport, and screen/world coordinate transforms |
| Atlas Animation | `AtlasAnimation` defines rows, columns, frame range, FPS, and loop; `SpriteAnimator` manages pause, frame seeking, and one-shot completion |
| Lifecycle | `take_ready()` yields one-shot child-before-parent notifications; the application dispatches Xu behaviors |
| Updates | `process_order()` yields updatable nodes in scene preorder, honoring inheritance and pause modes |
| Deletion | `queue_free` marks an entire subtree and disables it immediately; end-of-frame `flush_free` frees and returns old IDs child-before-parent |
| Scene Resources | `pack_scene` / `PackedScene.instantiate` copy mixed nodes; `integration/scene` loads/saves versioned docs, `integration/scene_render` restores declared GLB surfaces; instance node state is independent |
| Input | Multiple keys can bind to one action; auto-repeat does not emit new pressed edges; call `release_all` on focus loss |
| Clock | `Clock.advance` returns fixed step count, interpolation weight, and dropped time; caps catch-up steps to prevent spiral of death |
| Collision | Continuous sweep-and-slide against static axis-aligned rectangles; initial overlap returns an explicit error; no rigid-body solver here |
| Textures | `Texture2D` is an exclusive GPU resource with synchronous RGBA8 copy; closing the renderer frees its textures |

### Camera & PNG Animation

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

Call `animator.advance(delta_seconds)` in fixed updates and assign `animator.region()` to
`Sprite2D.region` before drawing. After `renderer.begin()`, use `renderer.clip_rect(viewport)` to confine world drawing,
then record the scene with `view`. Call `renderer.reset_clip()` when drawing into letterbox margins.
Each `begin()` resets clipping automatically; fractional clip bounds expand outward to whole pixels.

`camera.position` is the world point at the viewport center, larger `zoom` enlarges objects, and angles are in radians.
`screen_to_world` and `world_to_screen` use output-size screen units.
Points in letterbox bars also map to world coordinates; filter them with `viewport.contains(point)` before picking.

Atlas frame indices are zero-based row-major indices. Paused animations accumulate no time; `play()` restarts from the beginning after completion,
and `seek_frame()` resets intra-frame time while keeping play/pause state. For non-looping clips, the final frame displays for one full frame interval,
then `advance().finished` fires once; `is_finished()` retains completion state.
Single `advance` steps allow `0...3600` seconds; skipping many frames uses arithmetic rather than a frame-by-frame loop.

Core objects must be updated by the caller on a single thread. GPU resource creation, events, drawing, closing, and destruction must run on the application main thread.
2D and 3D windows share the standard event entry point: call `window.pump()` once per iteration, then `poll()` per window. Call `InputMap.begin_frame()` before event handling;
edge states are scoped to render frames, so one-shot actions spanning multiple physics steps must be consumed once by the game.

`PackedScene` is an in-memory node resource that copies node types, local transforms, common properties, and camera lenses. Document source and surface declarations are managed separately by `integration/scene_render`, while GPU handles and script execution state live on runtime instances.
`Canvas2D` records colored nodes in scene preorder; textured sprites register into shared-texture batches via `Sprite2D.record`.
Batches draw in submission order, so transparent objects spanning multiple textures must be split by the caller as needed.
Readbacks and screenshots must be called after `submit` and before `present`, synchronizing GPU and CPU.

Capacities: up to 65,536 nodes per tree, 4,096 nodes per scene resource; up to 128 actions / 512 keys;
up to 393,216 vertices per frame. Textures allow up to 4,096 per side and 4,194,304 pixels per texture,
with a 64 MiB total user RGBA texture budget per renderer; up to 1,024 textures per 2D device and 512 per 3D device (including full mip chains).
CPU images and input bytes use integer arrays in the current SDK, so CPU memory exceeds compressed file size and does not count against this GPU budget.
PNG input files are capped at 32 MiB; signature and IHDR dimensions are verified before decoding from an immutable byte copy;
file, dimension, decode, or GPU upload failures raise errors. Decoded surfaces and file copies are not retained after return.

## Local Verification

Per Xu project conventions, `tests/` and build outputs remain local and Git-ignored.
Locally you can run `make test` (transforms, nodes, scene instances, input, clock, continuous collision, cameras, and animation),
`make xacp-test` (standalone XACP protocol integration tests), and
`make gpu-smoke` (2D GPU draw, PNG, atlas, alpha sampling, clipping, plus 3D upload, GPU MVP, depth order,
per-frame depth clear, near/behind-camera clipping, readback, frame state, and lifetimes). `make test` also runs 3D math/mesh validation and PNG decoding checks without video/GPU initialization.
2D and 3D services are each compiled in temporary directories without nexus native archives, scene, script, or adapter source code and complete Metal pixel readbacks;
devices and textures pass 12 window auto-release checks and 1,080-texture owned-array drop checks verifying automatic destructor cleanup.
Audio additionally covers SDL-free WAV/mixer/streaming isolated builds, 48 MB sparse file head/tail reads, 100 buffer wraps and random seeks, underrun/EOF/error recovery, fades/crossfades, seeking without altering shared output queues,
standalone device builds, 16 malformed WAVs, playback generations, buses/loops/resampling, node spatial parameters,
and closing either audio or GPU in the same process while the other keeps running. `make audio-test` runs audio checks standalone.
Other tests cover 3D/mixed hierarchies, world-transform-preserving reparenting, component pool reuse, mixed `PackedScene`, camera rigs,
scene hiding/deletion, stale resource handle rejection, and mesh reference ownership. GLB tests cover varied index/color/UV encodings, scenes and transforms,
rejection of 64 geometry errors and 33 material profile errors, shared GPU instances, source hash matching, atomic batch bind preflight, and upload rollback after forced capacity failure.
Material GPU checks cover known pixels across all 5 slots, MR not misusing R, standalone AO, colorspace/sampler deduplication, single/double-sided and model/camera mirroring,
plus recovery after corrupt PNG, cumulative decode/GPU budget exhaustion, and mid-upload mesh exhaustion; failed batch binds preserve old surfaces while replacements can heal stale materials.
Node file checks cover 70 malformed inputs, `f64` extremes / subnormals / `-0.0`, preorder / depth / sibling naming, 4,096-node instantiation,
independent instances / `ready` / generations, target-tree immutability, preserving old files and cleaning temp files, and SDL-free cross-process save/reload.
Isolated builds for pure formats, node scene adapters, and script restoration require no native archives; audio scenes link only the audio device archive.
Resource scene checks cover 54 malformed declarations, 4,096 surfaces, ID generation, source/surface sharing, pinned hashes, 32 MiB cumulative source budget,
full model reclamation, cross-device/closed rejections, atomic batch binding, and metadata-preserving save/reopen.
Run `make gpu3d-smoke` for standalone 3D GPU checks.
Script tests cover 59 malformed source/metadata files not overwriting valid artifacts, rejecting invalid bytecode and non-current formats, zero-value object rejection,
100 rounds of state-preserving reloads, field/signal rename/reorder/add/remove, failed callbacks committing no partial state or events,
event/connection capacities, 4,096-delivery bounds, function ranges and register isolation, script handlers and attachment generations,
and 100 rounds of bounded feedback dispatch, pause, and node deletion.
`make script-live-smoke` edits source files while a real GPU process is running: syntax errors preserve prior behavior, fixing switches speed,
sender speed 180→360, receiver multiplier 30→60, and handler renames all preserve state and connections,
while rejecting/recovering from corrupt artifacts and completing 300 frames / 300 sender callbacks / 300 receiver callbacks / 300 signal deliveries.
These targets require the local `tests/` directory; source consumers can run `make check` / `make smoke` above.
Regressions execute as regular Xu programs; pure-Xu and device-linked targets are verified separately using the same patched SDK.

Linux and Windows have not yet completed build, window input, and hardware GPU runtime verification; this release does not claim verification on those two operating systems.
