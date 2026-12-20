# Nexus 2D / 2.5D / 3D Rendering & GPU Stdlib Guide

> Back to Overview: [README.en.md](../README.en.md)

## GPU Backends

2D rendering must successfully create a `Window`, `Device`, `Surface`, shaders, pipelines, and an offscreen color target through the standard library; 3D rendering creates a device, shaders, pipelines, and color/depth targets through the standard library.
There is no software rendering fallback. A backend is chosen automatically by default or can be specified explicitly; requesting an unavailable backend raises an error.

| Backend | Target Systems | Current Verification |
| --- | --- | --- |
| Metal | macOS / iOS | Verified on macOS arm64 and iPhone 8 (iOS 16.7.16) for Metal 2D/3D, HUD overlay, pixel readback, and resource reclamation |
| Vulkan | Android / Linux / Windows | Verified on Sony XQ-BE72 (Android 13) for Vulkan 2D/3D + HUD live presentation and events/Back pause; Linux/Windows paths wired |
| D3D12 | Windows | Stdlib `#gpu` D3D12 path wired; not yet executed and verified on Windows hardware |

Backends are driven by the Xu standard library `#gpu` and pure-Xu `#internal/platform` (Metal / Vulkan / D3D12), with no external SDL runtime library required.
Current rendering features include colored triangles, affine-transformed quads, RGBA GPU textures, texture atlas regions,
PNG file uploads, nearest/linear sampling, alpha blending, GPU clipping, ordered batch submission, vsync, and explicit pixel readback / PNG capture.
2D vertex transforms run on the Xu side; rasterization, texture sampling, and blending execute on the GPU.
3D vertices apply MVP in GPU shaders using persistent vertex/index buffers, RGBA8 color targets, and D32 Reverse-Z depth testing.
Both 2D and 3D use offline tooling to prepare MSL (Metal), SPIR-V (Vulkan), or DXIL (D3D12) for the target backend.
Shader sources live under `rendering/two_d/shaders` and `rendering/three_d/shaders`; target toolchains and real GPU execution must be verified separately.

## 2.5D Examples

```sh
make demo-isometric-2d
make demo-hd2d
make 25d-core-test 25d-gpu-test
```

- The isometric tile demo moves with WASD, tints the ground tile under the cursor on left click, and exits on Esc. Characters slide along the diamond ground footprint of pillars on contact. Tiles Y-sort by their ground anchor so elevated tiles only shift draw position. Foreground pillars occlude characters by depth, and the background scrolls with camera parallax.
- The HD-2D demo moves with WASD, toggles between orthographic and perspective cameras with C, and exits on Esc. `Sprite3D` supports fixed-plane, Y-billboard, and camera-facing orientations, along with atlas frames, flipping, lighting, and alpha cutout. Cascaded shadows from directional lights project sprite cutout silhouettes onto the 3D scene.

Both demos support `--scene`, `--save`, `--frames`, and `--capture`. Save destinations must sit in or above the atlas directory so asset paths remain relative beneath the save location. The example below copies the scene and assets, saves, and reloads the saved scene in a fresh process:

```sh
make hd2d-scene
mkdir -p build/hd2d-assets
cp examples/hd2d_scene/assets/* build/hd2d-assets/
./build/hd2d-scene --scene build/hd2d-assets/world.xuscene --frames 12 --save build/hd2d-assets/saved.xuscene
./build/hd2d-scene --scene build/hd2d-assets/saved.xuscene --camera CameraPersp --frames 1 --capture build/hd2d.png
```

Scene v8 `tilemaps_2d[].solid_tiles` lists the atlas tile IDs that block characters per layer. `physics2d.new_tilemap_collider_2d` builds static collision data from the tilemap layer and its world transform. Movement accepts world position, world displacement, and character half-extents measured in cells along both grid axes. Collision checks up to 4,096 candidate solid cells and returns an error if the starting position already overlaps. Recreate collision data whenever map contents, solid flags, or tile layer transforms change. The isometric demo uses one static collision layer where empty cells are passable.

Core regressions check picking, depth, parallax, and collision across three layouts, including anti-tunneling across large steps and wall sliding. GPU regressions additionally cover cross-atlas occlusion, camera switching, animation, and shadows, and compare movement paths before and after saving the isometric demo. 2.5D GPU regressions have run on macOS Metal.

### Tilemap Painting

```sh
make demo-tilemap-editor
make isometric-2d
./build/isometric-2d --scene build/isometric-edit/world.xuscene
```

The standalone Xu desktop tilemap editor opens an existing `.xuscene`. Select a layer on the left, pick an atlas tile on the right, and left-click or drag to paint. The Erase tool clears cells. Scroll to zoom, right-drag to pan, and press F to fit-center. Each stroke can be undone with Cmd/Ctrl+Z, redone with Shift, and saved with Cmd/Ctrl+S. The demo entry edits a copy under `build/isometric-edit`.

The editor displays tiles layer by layer and preserves collision IDs, heights, tints, and other scene attachments on save. `make tilemap-editor-test` verifies brush, eraser, undo/redo, and save/reload in a native window, then loads the edited result in the isometric runtime. Two screenshots are saved under `build/tilemap-editor-check/`.

### Phone Isometric Scene

```sh
python3 tools/build_phone.py --example isometric_2d --target android-arm64 \
  --sdl-source /path/to/SDL-3.4.14 --output build/isometric-phone \
  --bundle-id org.xulang.nexus.isometric
./build/isometric-phone/build.sh
```

Add `--scene build/isometric-edit/world.xuscene` to package an edited scene. The builder verifies PNG atlas hashes and preserves relative atlas paths in `.xuscene`. Switch to `--target ios-arm64` to generate an iOS project. `make phone-isometric-test` reads the packaged layout from a standalone directory and verifies portrait controls, tile collision, and saves. On desktop, inspect the portrait layout with `./build/isometric-2d --touch`.

The app saves character position, camera position, and pause state on exit. After Android recreates the Activity, it resumes from the private save for the same scene. If the scene changes or the saved position overlaps a solid tile, it falls back to the scene's initial state.

### Isometric Two-Map Campaign

`examples/isometric_2d/project.json` registers two maps and a shared atlas. Copy the project to a writable directory first, then open the scene to edit from the project manifest:

```sh
make tilemap-editor isometric-2d project-validator
mkdir -p build/isometric-campaign/assets
cp -n examples/isometric_2d/project.json build/isometric-campaign/
cp -n examples/isometric_2d/assets/* build/isometric-campaign/assets/
./build/nexus-tilemap-editor --project build/isometric-campaign/project.json world.xuscene
```

The cyan diamond on the first map is the exit. Click **Move Exit**, then click a destination tile on the map. Moving the exit and painting tiles share the same undo/redo history. Save, republish, and run from the published output:

```sh
make project-cli project-validator
./build/nexus-project build build/isometric-campaign/project.json --output build/isometric-published --validator build/nexus-project-validate
./build/isometric-2d --campaign --scene "$(./build/nexus-project scene world.xuscene --output build/isometric-published)" \
  --data build/isometric-campaign-save.json
```

Walking near the `Exit_grove` node transitions to `grove.xuscene` in the same project, starting at that map's initial character and camera position. Other exits use `Exit_<target_scene_stem>` Node2D nodes under the root. Once the new map presents a frame, level, character, and camera state are written atomically to the save file. State is saved periodically while moving and committed on release or pause. `make isometric-campaign-test` verifies exit editing, publishing, map transitions, and restoring the second map after restarting the process.

Export to Android from the same project manifest, or use `--target ios-arm64` with a separate output directory for iOS:

```sh
python3 tools/build_phone.py --example isometric_2d --project build/isometric-campaign/project.json \
  --target android-arm64 --sdl-source /path/to/SDL-3.4.14 --output build/isometric-campaign-android \
  --bundle-id org.xulang.nexus.isometric.campaign
./build/isometric-campaign-android/build.sh
```

`--entry` selects the project's entry scene (default `world.xuscene`). Export validates exit destinations and packages shared atlases across multiple levels once.

### Phone HD-2D Scene

```sh
python3 tools/build_phone.py --example hd2d_scene --target android-arm64 \
  --sdl-source /path/to/SDL-3.4.14 --output build/hd2d-phone \
  --bundle-id org.xulang.nexus.hd2d
./build/hd2d-phone/build.sh
```

Use `--target ios-arm64` for an iOS project. `--scene` selects a scene containing `sprites_3d` and optional `lights`. Mobile builds use the same atlases, cutouts, and lighting data while enforcing resolution caps at presentation time. Run `make phone-hd2d-test` to re-verify packaged asset loading, two-finger interaction, resolution caps, and alpha-cutout shadows. On desktop, run `./build/hd2d-scene --touch` to preview the Phone layout.

The app writes a private save on exit. When Android recreates the Activity due to configuration changes such as app language, it restores character position, orientation, camera, and pause state from the save. Use distinct `--bundle-id` values when packaging standalone scenes so each keeps an isolated save sandbox.

## 2D Layered Interface

The 2D service uses `rendering/two_d.Renderer2D` / `Texture2D`, and CPU batches use `resources/canvas.Batch2D`. `clear()` resets only the logical vertex count while reusing allocated capacity; subsequent recordings overwrite the active prefix, and both reads and draws are bounded by the logical vertex count.
Scene canvas/sprites live in `integration/rendering/two_d`, which records CPU data only and runs without GPU or native archives.
PNGs decode into `resources/image` data first and are uploaded explicitly; window and GPU services never read asset files directly.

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

The same CPU image can be uploaded to different devices; each upload copies data synchronously and returns an independent GPU resource.
PNG bounded reading, dimension checks, and CPU decoding precede upload so failures leave no partial GPU textures; `decode_png(&raw)` can reuse in-memory snapshots.
Conversion to RGBA8 does not attach material colorspace/gamma policy or provide an ICC color-management contract.
Image fields are publicly editable and the upload adapter re-validates dimensions, pixel counts, and value ranges; it is not a full asset manager with UIDs, caching, or async residency.

[`examples/two_d/main.xu`](../examples/two_d/main.xu) demonstrates composing platform events, input, PNG images, atlas animation, scene canvas/sprites, and the standalone rendering service.
Move with Arrow keys, Space to pause, Esc to exit; window resizing uses camera fitting and clipping. Run `make demo2d`, or:

```sh
./build/two-d --backend metal --frames 120 --capture build/two-d.png
```

Shaders are supplied explicitly by the caller; `open_2d` does not read files or invoke compilers. The demo reads `build/canvas-shaders` by default, overrideable with `--shaders DIR`:

```sh
make canvas-shaders
python3 tools/canvas_shaders.py --backend metal --out-dir build/canvas-shaders
./build/two-d --shaders build/canvas-shaders --frames 120
```

Vulkan artifacts require `glslangValidator`, and D3D12 artifacts require `DXC`. Hardware verification currently covers Metal only.
Each frame, the app calls `window.pump()` once and then `renderer.poll()` per window, receiving standard `window/events.Event` values;
actions use `integration/input.apply_window_input` and physical keys use standard HID constants directly. `renderer.window()` returns a standard window borrow to query/resize the window or configure text/pointer input.

The service maintains a sampleable, readable RGBA8 offscreen target and presents via the standard `Surface` after drawing.
Outputs support up to 16,384 per side and 16M total pixels; each user texture supports up to 4,096 per side and 4M pixels, with up to 1,024 user textures and a 64 MiB logical texture budget per device (excluding internal targets and the white texture).
Per-frame vertex capacity is 393,216. Geometry remains `f64` on CPU and is packed via standard `encoding/binary` as `FLOAT2/UNORM8X4/FLOAT2` on submission.
Readbacks are cached per draw revision and invalidated by subsequent draws; `capture` encodes readback bytes directly using standard `image/png.encode_rgba_bytes`, skipping `image.RGBA` object construction and requiring no CPU decode bridge.
Resizes recreate targets on the next `begin`; when minimized, the last positive-sized offscreen target is retained and an unavailable `Surface` image is treated as a normal skipped frame.
Closing a renderer frees its device, all child resources, and its window while other renderers remain usable.

## 3D Drawing Interface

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

`Vec3` / `Vec4` / `Mat4` use `f64` and convert explicitly to IEEE `binary32` on submission, with column-vector matrix order
`projection * view * model`. The 3D world is right-handed with +Y up and camera looking down -Z; angles are in radians.
Perspective projection uses depth range `0...1` with near at `1` and far at `0`; depth clears to `0` and tests with `GREATER`.
Shaders follow SDL's unified clip space without extra Vulkan Y-flipping.
Camera and projection conventions live independently in `camera3d.xu`, and vector/matrix algebra lives in `foundation/math`.

`Device3D` owns its window and swapchain exclusively; mixing `Renderer` 2D passes on the same window is not currently supported.
`begin → draw → present` defines a frame; the first `read_pixel` / `capture` closes drawing and waits for GPU readback,
after which further readbacks and captures remain valid in that frame before `present`, with no additional draws allowed. Captures read from the GPU color target.
Window resizes recreate color/depth targets on the next frame; when minimized, the application pauses drawing.
Closing the device frees all its meshes, making subsequent child `close` calls safe; stale or cross-device meshes cannot be drawn.

`draw` / `demo3d` above preserves the unlit vertex-colored path (double-sided, single-sampled, SDR); lit material paths with normals are covered below.
Per-mesh limits are 262,144 vertices / 1,048,575 indices; per-device mesh budget is 64 MiB, with global caps of 512 meshes and 8 3D devices.
Per-frame draw cap is 16,384; 3D targets allow up to 4,096 per side and 4,194,304 pixels total.
Submitted scalars must be finite with magnitude `<= 1e9`; `f64` to `binary32` conversion uses round-half-to-even and normalizes `-0.0` to `+0.0`.

### 3D Scenes & Resource Binding

`new_scene_tree` creates a 2D root node; `new_scene_tree_3d` creates a 3D root node.
Common nodes manage only identity, hierarchy, visibility, and lifetime, while 2D and 3D transforms each have recyclable component pools.
`add_child`, `add_child_3d`, and `add_group` create 2D, 3D, and transformless group nodes respectively.
`node_info` reads common metadata; `node` / `node_3d` read dimension-specific snapshots and error on dimension mismatch.

Given an existing `device` and `mesh`, key scene-layer calls look like this (see [`examples/three_d/main.xu`](../examples/three_d/main.xu) for the complete loop):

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

Plain group nodes propagate ancestor transforms of the same dimension; upon crossing into a node of the other dimension, transform inheritance restarts from that boundary.
For instance, a 2D node under a 3D node uses its own 2D space, while visibility, pause, and deletion still propagate across the full shared hierarchy.
Sharing a tree between 2D and 3D does not imply same-window compositing; the two GPU draw paths still use separate windows.

`set_transform_3d` accepts only finite affine matrices; projection matrices belong to cameras. `Mat4.affine_inverse` supports non-uniform/negative scales and shear,
raising an error if normalized `|det| <= 1e-12`, the matrix is non-affine, or the result overflows.
`reparent(..., true)` preserves world transforms when reparenting 2D/3D nodes, leaving hierarchy unchanged on failure.
Plain groups have no local transform and reject `keep_global=true`; use a spatial node of the appropriate dimension when descendant world poses must be preserved.

`CameraNode3D` binds projection parameters to an existing Node3D whose view matrix is the inverse of that node's full world affine matrix;
parent scaling also affects the view. Singular, deleted, or queued-free camera nodes fail with an error.
Pausing controls game updates while the scene continues to render; in the demo, the camera rig uses `PROCESS_ALWAYS` so you can still orbit while paused.

`Scene3D` draws attached visible meshes in scene preorder, returning instance and triangle counts.
Attachments hold non-owning references and must always be used with the same tree; attachments store full node IDs and GPU handles carry reuse generations so stale handles are rejected.
`attach_mesh` replaces an existing attachment on the same node, and `detach_mesh` does not close the mesh; hidden or queued-free nodes emit no draws.
Scene drawing automatically performs conservative frustum culling; returned `instances/triangles` count submitted meshes only, while `culled_instances/culled_triangles` count visible attachments culled by the frustum (excluding hidden or queued-free nodes).
Reused node slots do not inherit old attachments; `prune(tree)` clears references to deleted/queued-free nodes and returns the count removed.
Each scene retains up to 65,536 attachments; drawing after closing a mesh still referenced by a visible node fails explicitly.
Current object IDs remain scoped to their owning tree without cross-world or on-disk persistent identities.

`PackedScene` copies and instantiates mixed 2D, 3D, and group nodes with independent local transforms and instance states;
saving and reloading node files is covered in the Scenes & Projects guide.
It remains an in-memory snapshot; camera projection attachments, mesh bindings, scripts, and GPU resources are configured separately by the caller.

## 3D Direct Lighting Materials

```sh
make demo-materials
```

[`examples/materials`](../examples/materials/main.xu) draws 15 instances of the same sphere mesh.
Three rows use metallic `0 / 0.5 / 1`, with roughness increasing left-to-right from `0.1` to `1`; light direction animates over time.
Arrow keys orbit the camera, Space pauses light animation, and Esc exits. All specular highlights and shading run on the GPU using normals.

`MeshData3D.vertex_lit(position, color, normal)` accepts a non-zero finite normal, normalizes it, and requires opaque color.
`vertex` still constructs unlit vertices; only meshes where every vertex has valid normals can bind materials.
`sphere_mesh_3d` generates an outward-facing CCW indexed sphere with normals and seam UVs, capped at 128 segments / 64 rings, omitting degenerate pole triangles.
The GLB geometry uploader `upload` preserves `NORMAL` / `TEXCOORD_0`, leaving primitives without `NORMAL` on the unlit path;
the material entry `upload_model` requires every primitive to have `NORMAL`, and normal maps additionally require explicit tangents.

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

Material `base` is linear RGB `0...1`, `metallic` is `0...1`, `roughness` is `0.045...1`, and `emission` is linear RGB `0...16`.
Light direction is the world-space vector from surface toward light; `radiance` is linear RGB `0...64`, `diffuse ambient` is `0...1`, and `exposure` is `0.01...16`.
This interface does not auto-decode 8-bit sRGB; callers must supply linear colors.
Shading uses GGX distribution, height-correlated Smith visibility, Schlick Fresnel, and diffuse BRDF (see [Filament Documentation](https://google.github.io/filament/main/filament.html)).
Normals transform by the inverse-transpose of the model matrix, inheriting non-uniform/negative scales and shear from the world affine matrix; singular matrices are rejected.
Direct lighting, simple diffuse ambient, and emission sum in linear space, followed by exposure, Reinhard tone mapping, and sRGB encoding into RGBA8.
This path is opaque direct lighting supporting directional/point/spot lights and single/double-sided policies; directional, spot, and point shadows are supported, while IBL/environment reflections, transparency sorting, and HDR intermediate targets live in `ModernPipeline3D`.

`Device3D.draw_material` draws a single mesh; `Scene3D.set_material` stores per-node material values while mesh bindings remain non-owning.
`draw_lit` draws lit nodes and allows unlit meshes in the same pass; calling unlit `draw` on a scene with material attachments fails explicitly.
`clear_material` reverts to the unlit path, and `detach_mesh` / `prune` clear materials too.
When replacing a mesh on a lit node, normal and texture UV requirements are preflight-checked in read-only mode; GLB batch binding never partially mutates the scene on failure.
Generation checks after closing meshes or devices remain active.

MSL, GLSL, and HLSL share the same `lighting.inc` algorithm, and platform bindings follow Xu stdlib `#gpu` shader slot conventions.
Material validation, mesh generation, normal normalization, scenes, and matrix packing run in Xu; GPU shaders do not yet compile from Xu source.
Hardware verification in this section ran on Metal; GLSL/DXIL toolchains and corresponding GPUs remain to be verified separately.

## 3D Base Color Textures

```sh
make demo-textures3d
# Bounded run and capture:
./build/textures3d --frames 120 --capture build/textures3d.png
```

[`examples/textures3d`](../examples/textures3d/main.xu) loads a CPU image from an original PNG, uploads it to a standalone 3D device, and renders three rotating spheres.
Left to right, they compare sRGB nearest-neighbor, sRGB linear filtering, and linear-data filtering; interpreting a color PNG as linear data makes it noticeably brighter.
Arrow keys orbit the camera, Space pauses rotation, and Esc exits. The rightmost sphere highlights explicit colorspace selection—ordinary color PNGs should use sRGB.

```xu
images #"github.com/xulang-org/nexus/assets/image"
image_render #"github.com/xulang-org/nexus/integration/image_render/three_d"

image := images.load_png("base-color.png") >>>
// Arguments: srgb, linear_filter, repeat; here sRGB + linear + repeat.
$texture := image_render.upload_image_3d(&device, &image, true, true, true) >>>
textured := material.with_base_texture(&texture) >>>
scene.set_material(&tree, object, textured) >>>
// Keep texture alive until draws using this material finish; without_base_texture() returns a copy without the map.
```

`Texture3D` is a **2D sampled image on a 3D device**, not a volumetric 3D texture; it owns an independent GPU image and sampler.
Low-level `Device3D.texture_rgba(width, height, &pixels, srgb, linear, repeat)` accepts in-memory RGBA8;
`assets/image` handles loading, `integration/image_render` handles uploading, and `rendering` stays free of file or scene dependencies.
Uploads copy CPU data synchronously so input arrays can be mutated or freed immediately; GPU upload and subsequent draws execute in device command order.

`vertex_lit_uv(position, color, normal, uv)` provides lit vertices with UVs; `vertex_uv` provides UVs only for unlit draws.
UV `(0,0)` maps to the start of the image's first row and `(1,1)` to the end of its last row; finite coordinates within `±1,000,000` are allowed for repeat addressing.
Original `vertex` / `vertex_lit` explicitly mark no UV, and textured materials require normals and UVs on every vertex, rejecting attachments or draws when missing.
CPU vertices use `resources/mesh.Vertex3D` (`f64` vectors/UV, RGBA8, and attribute presence flags). `Device3D.upload` validates and packs them via `encoding/binary` into position3, color4, normal3, UV2, and tangent4 (16 floats / 64 bytes) with `uint32` indices, without any nexus vertex word-span ABI.

| Aspect | Current Contract |
| --- | --- |
| Colorspace | `srgb=true` uses a GPU sRGB image format so RGB decodes before filtering; `false` uses UNORM linear data without modifying CPU pixels |
| Base Color | Sampled RGB × linear `base` × vertex RGB in linear space before lighting, exposure, and output encoding; parameters and vertex RGB remain linear |
| Filtering / Addressing | Convenience API offers nearest/bilinear, synchronized U/V addressing, and 1 mip level; explicit sampling descriptors support independent min/mag, U/V, and mip filtering (below) |
| Alpha | Material remains opaque and ignores texture alpha; cutout/alpha-blend modes are not exposed on this path |
| Budgets | Max `4096` per side and `4,194,304` base pixels per texture; total RGBA8 mip-chain texel storage per device `<= 64 MiB` (separate from meshes/render targets); global cap `<= 512` active 3D textures |
| Lifetime | Materials hold non-owning `owner`/`generation` references invalidated on `close`, drop, or device close; slot reuse never lets old materials sample new images |
| Upload Timing | Must occur outside active frames; `set_material` and draws verify owner, generation, normals, and UVs; failures preserve existing scene bindings |

Every draw explicitly binds all images and samplers; untextured materials and unlit draws bind the device-private white image to prevent cross-draw state leakage.
Closing the device frees all child resources and explicit `close` is idempotent; callers manage resource lifetimes, and materials never extend GPU resource lifetimes.
PNG decoding sets no ICC color-management contract; sRGB vs. linear is specified explicitly by the caller.
Metal uploads currently use tight row pitch while other backends use 256-byte alignment, matching [SDL 3.4.14's Metal upload implementation](https://github.com/libsdl-org/SDL/blob/release-3.4.14/src/gpu/metal/SDL_gpu_metal.m#L1669).

Metal pixel verification covers known sRGB/linear outputs, decode-before-filter, 2×2 corners / 7×3 unaligned row pitch, U/V repeat and edge clamping,
GLB UV upload, missing/mixed UVs, same-frame material switching, stale/cross-device references, and 64 MiB / 512-texture release recovery.
GLSL/HLSL bindings and sources are updated in lockstep, though Vulkan/D3D12 lack builds and real-device runs in this round; glTF MikkTSpace generation, anisotropy/LOD bias, custom mip chains, compressed textures, full glTF material compatibility, and texture hot-swapping remain separate features.

### Mipmaps & Independent Sampling Configuration

```sh
make demo-mipmaps3d
# Auto-move camera, run 120 frames, and capture:
./build/mipmaps3d --frames 120 --capture build/mipmaps3d.png
```

[`examples/mipmaps3d`](../examples/mipmaps3d/main.xu) renders three ground planes extending into the distance using the same Xu-generated checkerboard image and mesh.
Left to right are no-mip, nearest-mip, and trilinear filtering; near regions stay crisp while mip filtering suppresses aliasing and camera-motion shimmering in the distance.
Up/Down adjusts camera distance, Space pauses automatic motion, and Esc exits. All three use identical sRGB data, bilinear texel filtering, and ambient brightness to isolate mip policies.
Anisotropic filtering is not enabled on this basic path, so grazing surfaces can still over-blur.

```xu
sampling := ren.TextureSampling3D{
    min_linear: true, mag_linear: true,
    repeat_u: true, repeat_v: false,
    mip_filter: ren.MIP_LINEAR,
}
$texture := image_render.upload_image_3d_sampled(&device, &image, true, sampling) >>>
// Or device.texture_rgba_sampled(width, height, &pixels, srgb, sampling).
levels := texture.mip_levels() >>>
texel_bytes := texture.storage_bytes() >>>
```

`TextureSampling3D` only describes sampling configuration at upload time and is not a separate GPU owner; `Texture3D` still owns both image and sampler.
`min_linear` / `mag_linear` control minification and magnification texel filtering, and `repeat_u` / `repeat_v` control wrapping per axis.
`MIP_NONE` allocates only the base level; `MIP_NEAREST` generates the full mip chain and selects the nearest level; `MIP_LINEAR` interpolates linearly between adjacent levels.
Combining `min_linear=true` with `MIP_LINEAR` produces trilinear minification; inter-level filtering is independent of intra-level texel filtering.
Zero-value defaults are single-level, nearest-neighbor, and clamp-to-edge on both axes; invalid `mip_filter` rejects upload. Convenience `texture_rgba` / `upload_image_3d` remain single-level.

Mip chains are generated on the GPU after uploading the base level, with commands submitted outside copy/render passes per Xu stdlib `#gpu` mipmap rules.
Each level halves dimensions by flooring down to at least 1 until `1×1` (at most 13 levels), supporting non-power-of-two and `1×N` / `N×1` textures.
sRGB images are processed in sRGB-aware space during mip generation/filtering; Metal has been verified via readback against known linear averages of black/white texels.
Edge resampling weights for odd dimensions are backend-defined without a strict box-average contract.

The 64 MiB limit sums `4 × width × height` across every allocated level rather than counting only the base level or estimating `4/3`.
For example, `128×128` single-level is 65,536 bytes and 8-level is 87,380 bytes; `1×4096` with 13 levels is 32,764 bytes.
`storage_bytes()` returns this exact budget value (excluding driver alignment/metadata, private white images, and render targets, and not equal to physical GPU residency);
`mip_levels()` returns the allocated level count, and both validate owner/generation and error after close. Closing a texture reclaims its full chain budget.
There is no CPU mip fallback; unsupported image formats/usages or creation/submission failures raise explicit errors.

Metal verification covers level `0.25` / `0.75` nearest vs. linear checks, sRGB mip averaging, independent min/mag and U/V wrapping, NPOT/1D/1×1,
three full `2048×2048` mip chains leaving exactly one texel under the 64 MiB cap, and reallocation after release.
Single-level textures also preserve independent min/mag without clamping sampler max LOD to zero, preventing Metal from selecting magnification filters during minification.
No shader ABI changes were made here; Vulkan/D3D12 still await platform builds and hardware verification.

### ORM & Emission Maps

```sh
make demo-material-maps
./build/material-maps --frames 120 --capture build/material-maps.png
./build/material-maps --frames 120 --lights off --capture build/material-maps-dark.png
```

[`examples/material_maps`](../examples/material_maps/main.xu) uses Xu-generated panel colors, ORM data, and light-strip images across four spheres sharing one mesh:
top-left shows base color, top-right base color + ORM, bottom-left emission map, and bottom-right all three slots combined.
Arrow keys orbit, Space toggles external lights, and Esc exits; with lights off, the bottom two spheres still glow along their strips.
Here emission illuminates only the emitting surface itself without bloom, GI, or environment reflections.

```xu
// CPU image and loading entry points preserve existing layering; upload ORM with srgb=false.
$orm_texture := image_render.upload_image_3d_sampled(&device, &orm_image, false, sampling) >>>
$emission_texture := image_render.upload_image_3d_sampled(&device, &emission_image, true, sampling) >>>
color_material := material.with_base_texture(&base_texture) >>>
orm_material := color_material.with_orm_texture(&orm_texture, 1.0) >>>
mapped := orm_material.with_emission_texture(&emission_texture) >>>
scene.set_material(&tree, object, mapped) >>>
```

Texture math runs in GPU linear space following [glTF Material Conventions](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#materials).
All three slots share the same UV set while keeping independent colorspace, filtering, mip, and wrap settings.

| Slot | Convention & Formula |
| --- | --- |
| Base Color | `with_base_texture`; sampled RGB × linear `base` × vertex RGB, preserving existing behavior |
| ORM | `with_orm_texture(texture, strength)`; `R` = ambient occlusion, `G` = roughness, `B` = metallic; must be linear (sRGB rejected) |
| Roughness / Metallic | `max(0.045, material.roughness × G)` and `material.metallic × B`; map channels multiply existing material scalars |
| Occlusion | Finite `strength` in `0...1`; `1 + strength × (R - 1)` modulates diffuse ambient only, leaving direct lights and emission untouched; `strength=0` does not disable `G`/`B` |
| Emission | `with_emission_texture`; sampled RGB × linear `emission`, unmultiplied by base/vertex color; emits nothing when `emission=0` |
| Colorspace | Base color and emission typically upload as sRGB (explicit linear also permitted); ORM accepts linear only. `texture.is_srgb() >>>` queries actual format and errors after close |
| Alpha | All three slots ignore image alpha and output opaque results; no alpha-blend/cutout modes added here |

`has_base_texture` / `has_orm_texture` / `has_emission_texture` and `has_textures` query attachments.
`without_*_texture()` returns a copy preserving other slots and parameters; removing emission restores constant emission, removing ORM restores constant metallic/roughness, while ambient occlusion can still come from the standalone AO slot.
These methods never allocate or own GPU textures; all bound textures must remain alive, and all three slots validate owner/generation.
Every textured slot requires vertex normals and UVs; ORM and emission can be used standalone without a base-color texture.
`set_material` and mesh swaps run read-only preflight checks; each draw validates all textures before encoding GPU commands, rejecting stale, cross-device, or invalid-format textures.

Every draw explicitly binds five material image/sampler slots (including normal and standalone AO) plus a sixth shadow slot, binding the device-private white image to empty slots; material slot switches and unlit draws follow the same convention.
Fragment slot 0 is a 64-byte material uniform (base color/metallic, emission/roughness, 5-slot masks, occlusion/normal strengths, single/double-sided, and facing). Slot 1 is a 1,056-byte environment/light uniform (ambient, camera/exposure, and 16 × 64-byte light descriptors); slot 2 is a 416-byte common shadow uniform.
All three shader dialects share `lighting.inc` channel/factor/occlusion math and BRDF; resource validity and GPU bindings are validated by stdlib `gpu`, while material and colorspace policies stay in the Xu rendering service without modifying the stdlib.

Metal pixel checks verify all 8 slot combinations, `G`/`B` scaling vs. constant materials, roughness floor, occlusion strength and isolation from direct/emission light,
emission sRGB/linear outputs, alpha ignoring, same-frame 3-slot switching, ORM/emission mip sampling, missing/mixed UVs, and rejection after cross-device/close/slot-reuse.
Standalone AO and constrained GLB material import are covered below; procedural mesh tangent generation is implemented, while glTF MikkTSpace generation, extra UV sets/transforms, full glTF compatibility, and IBL belong to dedicated sections/pipelines.
MSL ran on Metal hardware; GLSL/HLSL sources and bindings are synced, while Vulkan/D3D12 builds and device runs remain to be verified.

### Tangent-Space Normal Maps

```sh
make demo-normal-maps
./build/normal-maps --frames 120 --capture build/normal-maps.png
```

[`examples/normal_maps`](../examples/normal_maps/main.xu) uses the same sphere geometry with original procedural images.
Top-left shows original lighting, top-right uses normal strength `0.5`, bottom-left uses strength `1.5`, and bottom-right combines base color, ORM, emission, and normal maps under negative X scaling.
Shading updates on the GPU with normal and view direction while the silhouette remains the sphere geometry; Arrow keys orbit, Space toggles external lighting, and Esc exits.

```xu
// Tangent XYZ runs along texture +U and W is handedness ±1; normal and tangent normalize on build.
data.vertex_tangent(position, color, normal, uv, fm.vec4(tx, ty, tz, 1.0)) >>>
$normal_texture := image_render.upload_image_3d_sampled(&device, &normal_image, false, sampling) >>>
mapped := material.with_normal_texture(&normal_texture, 1.0) >>>
scene.set_material(&tree, object, mapped) >>>
```

`vertex_tangent` requires opaque vertex color, finite non-zero normal and tangent XYZ perpendicular to each other, and `W` equal to `-1` or `+1`; UV limits follow existing conventions.
All three vertices of a triangle must share the same tangent `W` (mixed handedness is rejected before adding indices); authors split vertices at UV seams and handedness boundaries.
Existing `vertex` / `vertex_lit` / `vertex_lit_uv` remain available; having UVs does not imply tangents are present.
`sphere_mesh_3d` generates analytic tangents consistent with sphere UVs, including seam and pole duplicates.

CPU mesh construction imports from `meshes #"github.com/xulang-org/nexus/resources/mesh"`, providing `MeshData3D`,
`Vertex3D`, `new_mesh_data_3d`, and `sphere_mesh_3d`. The rendering package owns only uploaded `Mesh3D` device resources.
Vertices and indices are publicly editable; `validate()` checks counts/indices, finite positions, unit normals/tangents, UVs/colors, and handedness, and uploads re-validate.

Procedural meshes can call `mesh.generate_tangents() >>>` explicitly without hand-authoring tangents:

```xu
meshes #"github.com/xulang-org/nexus/resources/mesh"

$source := meshes.new_mesh_data_3d()
// Populate position / normal / UV via vertex_lit_uv(...), then append triangle(...).
added_vertices := source.generate_tangents() >>>
$uploaded := device.upload(&source) >>>
```

The algorithm weights by triangle UV gradients and vertex corner angles, orthogonalizing against existing normals; it accumulates per original vertex index without welding separate UV/normal seams.
Shared indices spanning opposite handedness split automatically and rebuild indices, returning the count of added vertices; CPU limits remain 262,144 vertices and 1,048,575 indices.
Degenerate geometry/UVs (normalized area or conditioning `<= 1e-12`), missing normals/UVs, unreferenced vertices, canceling tangents, invalid indices, or splitting past budget all fail while preserving the original mesh intact.
Computations run in `f64` in Xu and encode to `binary32` only on upload without creating a GPU or invoking native geometry code.
This is an angle-weighted algorithm for procedural meshes; for glTF meshes missing tangents, [MikkTSpace](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html#meshes-overview) is recommended.
Current GLB material import continues to require author-provided `TANGENT` so baked normal map bases are never silently altered.

```sh
make mesh-core-test        # Copies math and mesh data packages only; no rendering/platform/scene/native archives
make demo-generated-tangents
./build/generated-tangents --frames 120 --capture build/generated-tangents.png
```

`examples/generated_tangents` uses a curved mesh with analytic normals; the left side shows geometric normals while the right uses auto-generated tangents with a procedural normal map.
GPU readbacks compare against independently baked normals across X/Y perturbations, scales `0/1/2`, both handednesses, automatic vertex splitting, mirror/non-uniform/shear transforms, and `1e±7` scales.

`with_normal_texture(texture, scale)` requires a linear image and finite `scale` in `0...8`; sRGB inputs are rejected.
Normal RGB decodes as `2×RGB - 1`, with `+X` along tangent, `+Y` along handed bitangent, and `+Z` along geometric normal; alpha is ignored.
`scale` multiplies decoded `X/Y` before renormalizing; `scale=0` uses the geometric normal directly, and zero-length filtered vectors fall back to the geometric normal.
Normal maps are filtered by the existing sampler/mip pipeline and renormalized prior to lighting without normal-variance or specular anti-aliasing compensation.
`has_normal_texture` queries binding state, `without_normal_texture()` returns a copy preserving other slots and parameters, and edits to the first three slots likewise preserve the normal slot and scale.

The GPU vertex stage transforms tangent and local bitangent reference by the model matrix and normal by the inverse-transpose, while the fragment stage re-orthogonalizes and normalizes the tangent basis.
Carrying the bitangent reference preserves model reflection and input `W` orientation so non-uniform/negative scales, rotations, and shear avoid unstable floating-point determinant sign checks.
All math shares `lighting.inc`, while the stdlib GPU backend handles generic resources and commands only; vertex packing, mesh generation, and material rules live in Xu.

The normal slot occupies the fourth image/sampler slot with independent filtering, mip, and wrap settings; all five slots (including AO) share `TEXCOORD_0`.
Every vertex must carry normal, UV, and tangent even when `scale=0`.
Material setup and mesh swaps run read-only preflight checks, and every draw validates linear format, owner/generation, and complete tangent basis, rejecting closed/reused/cross-device references.
Engine shaders use five material image slots and one shadow image slot, a 192-byte matrix uniform, 64-byte material uniform, 1,056-byte environment/light uniform, and 416-byte shadow uniform, binding the internal white texture to unused slots. Material references do not own textures; typed stdlib GPU references validate during scene preflight and on every draw, refusing use after close while recorded commands retain resources until completion.

Constrained GLB geometry import supports explicit `TANGENT`: unnormalized `float32 VEC4`, matching count, unit XYZ perpendicular to normal, `W = ±1`, and consistent triangle handedness.
This profile requires `TANGENT` to be accompanied by `NORMAL` and `TEXCOORD_0`; the upload adapter preserves both tangents and handedness.
GLBs without tangents do not auto-generate them; both manual binding and automatic normal-map import require author-supplied tangents.
Full glTF material/image/texture import, runtime MikkTSpace generation, additional UV sets/transforms, GPU skinning, parallax/displacement, and IBL are covered in later features/TODOs.

Metal pixel verification bakes world positions and expected normals into reference meshes to verify X/Y perturbations, scale `0/1/2`, `W ±1`,
rotation/non-uniform scale/mirror/shear, and `1e±7` scale; it also covers all 16 slot combinations, normal mipmaps,
GLB normal/mirrored tangent upload and atomic batch bind preflight, mixed/missing bases, invalid scale/format, and closed/reused/cross-device rejections.
Vulkan/D3D12 sources and bindings are synced and await platform builds and real-device verification.

## Multi-Format Static Model Loading

| Input | Currently Supported | Explicit Limits |
| --- | --- | --- |
| GLB 2.0 | Geometry, node hierarchy, multiple primitives, opaque PBR/PNG, constrained TRS animation & CPU skinning | Detailed scope below; not a full animation system, no standalone `.gltf` JSON |
| Wavefront OBJ | Positions, independent UV/normal indices, negative indices, triangles, convex planar quads, UV seams | Geometry only; does not read MTL, no arbitrary polygons, free-form surfaces, vertex colors, or implicit smooth-normal generation |
| ASCII STL | Single-solid triangles | Strict `facet/loop/vertex` syntax; no multiple solids or vendor color extensions |
| Binary STL | 80-byte opaque header, triangle count, 50-byte triangle records | File length must match exactly; attribute byte count must be zero, color extensions rejected |
| FBX, PLY, DAE, Blend, standalone glTF JSON | Not yet implemented | Loader entry points reject extensions explicitly; rejection tests do not imply support |

`formats/obj.decode(&raw)` and `formats/stl.decode(&raw)` return `resources/mesh.MeshData3D` without reading files or depending on scene, rendering, platform, or native modules.
`assets/mesh.load(path)` dispatches case-insensitively on `.obj` / `.stl` extensions, validating extension first and reading a snapshot up to 16 MiB via a single file descriptor.
GLB continues using `assets/gltf` hierarchy/material APIs rather than flattening into a single mesh and losing semantics.

```xu
mesh_files #"github.com/xulang-org/nexus/assets/mesh"

data := mesh_files.load("assets/model.obj") >>>
mesh := device.upload(&data) >>>
scene.attach_mesh(&tree, node, &mesh) >>>
// Caller owns mesh lifetime; scene holds only a weak reference.
```

OBJ expands each face corner into an independent vertex preserving UV/normal seams; `v/vt/vn`, `v//vn`, `v/vt`, and position-only indices are supported, with consistent attribute sets required within each face.
Indices may reference only already-declared elements. Explicit normals are normalized, and missing normals generate flat face normals from winding order; smoothing groups require explicit normals. `o/g` tags merge into a single mesh without preserving hierarchy.
Optional homogeneous vertex weight accepts only `1`, and third UV component accepts only `0`; non-planar/concave/self-intersecting quads, degenerate or near-collinear faces, and unknown statements fail explicitly.
`mtllib/usemtl` and `call/csh` are neither ignored silently nor executed, and sidecar files are never read.

STL identifies binary layout first using triangle count and exact file length, loading properly even when a binary header begins with `solid`. Both STL formats validate finite input normals and recompute flat normals from vertex winding.
Import preserves coordinates, winding, and units without implicitly flipping axes, welding vertices, repairing topology, or generating tangents; each mesh follows the 262,144-vertex, 1,048,575-index, and `±1e9` position budgets.
Text STL further caps lines at 64 KiB and 1,048,576 lines and rejects invalid UTF-8/NUL; failures never return partial meshes.

```sh
make demo-models
./build/model-formats --model path/to/model.obj --frames 120 --capture build/model.png
./build/model-formats --model path/to/model.stl --backend metal
./build/model-formats --model path/to/model.glb
make mesh-format-core-test model-format-gpu-test
```

The demo opens a device only after CPU import succeeds, rendering unlit white geometry to inspect shape and winding; auto-centering/camera fitting modifies only the preview root node without altering imported data. GLB material inspection continues using `demo-glb-materials`.
Window resizes update projection aspect ratio, Esc exits, and `--shaders DIR` overrides the offline shader directory.

Verification covers original triangles, cubes, and asymmetric tetrahedra exported to GLB, OBJ, ASCII STL, binary STL, and `solid`-prefixed binary STL.
Three optimization levels verify per-index positions, unit normals, UV seams, and error inputs in isolated directories without scene, GPU, or native source; all 15 Metal `800×600` captures match pixel-for-pixel per model.
43 corrupt files, 5 unsupported extensions, and missing files fail before device creation. Independent Trimesh 5.2.1 verified triangle counts, bounds, and areas across the same 15 files; an additional 320-triangle model exported by Trimesh passed all four Xu format loaders and hardware GPU PNG parity checks.
The independent validator lives only in an ignored test virtualenv and is not a product dependency; Vulkan/D3D12 lack hardware evidence for this check.

OBJ semantics follow the [Wavefront Original Appendix](https://raw.githubusercontent.com/mokiat/java-data-front/master/documents/OBJ%20Specification.txt), and STL layout follows [Apache Commons Geometry](https://svn.apache.org/repos/infra/websites/production/commons/content/proper/commons-geometry/commons-geometry-io-euclidean/xref/org/apache/commons/geometry/io/euclidean/threed/stl/StlConstants.html). The scope above is a subset of those specs.
Format semantics and mesh budgets remain in Nexus; UTF-8, text numbers, binary floats, and file primitives reuse the Xu stdlib with no compiler or stdlib changes required.

## GLB Static Geometry Import

`formats/gltf` handles pure-CPU byte decoding and format descriptors; `assets/gltf` handles file reading and scene instantiation using the format package's data types directly, and `integration/gltf_render` handles GPU upload and scene binding. The format package does not depend on `SceneTree` or GPU.
Parsing reuses stdlib `encoding/json`, `encoding/binary`, `os`, and `crypto/sha256`.
IEEE bit conversions reuse stdlib `math.float32_from_bits`, while GLB/WAV validate finiteness and domain bounds; script literals reuse `math.float64_from_bits`, preserving VM scalar constraints. Legacy `internal/float32` and `internal/float64` were removed, while quaternion math stays in the engine math layer.

```xu
assets #"github.com/xulang-org/nexus/assets/gltf"
glb #"github.com/xulang-org/nexus/integration/gltf_render"

asset := assets.load_glb_geometry("model.glb") >>>
root := tree.root()
instance := assets.instantiate(&asset, $&tree, root, "Model") >>>
$model := glb.upload_unlit(&device, &asset) >>>
model.bind($&scene, &tree, &instance) >>>
// Draw thereafter via scene.draw; keep model alive until these bindings stop being used.
```

See the full example in [`examples/glb_preview/main.xu`](../examples/glb_preview/main.xu).
By default it loads the repository's original `tower.glb`: 2 meshes, 3 primitives, and 8 source nodes, producing 11 mesh attachments / 62 triangles in the selected scene.
This model passes local Khronos glTF Validator 2.0.0-dev.3.10 with 0 errors and 0 warnings.
The validator is for local verification only; building and running the engine do not depend on Node or npm.

`glb.upload_unlit` / `GlbUnlit3D` provides the unlit geometry preview entry point, and `glb_preview` continues using unlit vertex colors.
Format parsing also preserves constrained materials, images, textures, samplers, and primitive material indices;
`glb.upload_model` / `GlbModel3D` converts these into a PBR model owning its meshes and textures for `draw_lit` (next section).
Full specification reference: [Khronos glTF 2.0 Specification](https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html), with current implementation scope below:

| Aspect | Currently Supported Scope |
| --- | --- |
| Container | GLB 2.0, glTF asset 2.0; first JSON chunk, second embedded BIN chunk, unknown trailing chunks skipped by length |
| Buffers | Single embedded buffer; validates chunk lengths, BIN padding, `bufferView`/`accessor` bounds, stride, role, and alignment |
| Primitives | `TRIANGLES`; multiple meshes/primitives allowed; `u8`/`u16`/`u32` or omitted indices; primitive restart values forbidden |
| Positions | `float32 VEC3`; `min`/`max` required and checked against actual values within `1e-6` relative/absolute tolerance |
| Normals | Optional `float32 VEC3`, must be unit vectors; queryable, uploaded, and used for lighting when materials are manually bound |
| Tangents | Optional `TANGENT`: `float32 VEC4`, unit XYZ and `W = ±1`; requires normals and UVs, orthogonalized into engine basis; parallel/degenerate directions rejected, MikkTSpace not auto-generated |
| UVs | Optional `TEXCOORD_0`: `float32` or normalized `u8`/`u16 VEC2`; preserved and uploaded for manual base-color texture binding |
| Colors | Optional `COLOR_0`: `float32` or normalized `u8`/`u16 VEC3`/`VEC4`, quantized to RGBA8; colors in `0...1`, alpha must be `1`; defaults to white if omitted |
| Nodes | TRS or column-major matrix; matrix cannot mix with TRS and must decompose to TRS; quaternions must be approximately unit length |
| Scenes | Validates all nodes form an acyclic single-parent forest; imports the default scene or scene 0 when unspecified |
| Names | Original names preserved via `node_name`; instances use `Node_N` / `Primitive_N` names to avoid path characters and sibling collisions |
| Animation / Skinning | TRS keyframes, `LINEAR`/`STEP`/`CUBICSPLINE`, shortest-arc quaternion slerp, `JOINTS_0`/`WEIGHTS_0`, and inverse bind matrices; uses the explicit pose entry below |
| Explicitly Rejected | External buffers / standalone `.gltf`, sparse / bufferView-less accessors, morph targets, imported cameras, extensions beyond the scope below, and unsupported attributes |

`decode_glb_geometry(&raw)` decodes an in-memory byte string; `load_glb_geometry(path)` performs a bounded read and never returns partial assets on error.
General `extras` metadata is not interpreted as format semantics. This is not a full glTF validator; files exceeding the scope above raise errors.

Limits per file: 16 MiB file size, 512 KiB JSON chunk, 8 MiB BIN chunk / 32,768 JSON nodes; up to 256 meshes,
1,024 primitives, 1,024 source nodes, 4,096 `bufferView` / `accessor` entries, 64 scenes, and node depth 64.
Cumulative decoded totals are capped at 262,144 vertices and 1,048,575 indices; shared accessors expanded across primitives count toward the cumulative cap.
Positions and local transforms are capped at `±1e9`; non-finite floats are rejected.
Instantiation (including container and primitive child nodes) allows up to 4,096 nodes, building in a temporary tree first and reusing `PackedScene`'s atomic capacity/naming checks.
These are data scale limits; because the stdlib currently represents buffer bytes as integer arrays, peak CPU memory exceeds file size.

`GlbInstance.source_node(i)` returns the source node's ID in the current tree, or `0` if excluded from the selected scene.
Each mesh primitive receives an independent child node, with `primitive_node` / `primitive_index` linking back to source primitives.
`GlbUnlit3D` owns the GPU mesh for each source primitive and shares resources across multiple instances; `bind` checks source file SHA-256, nodes, and device,
running full preflight checks before writing scene attachments. Batch upload failures free any temporary meshes uploaded so far, and model drop or explicit `close` frees all meshes.
GPU uploads also obey the global 512 active mesh and per-device 64 MiB budgets; `glb.upload_primitive` can upload a single primitive individually.
This preview path draws double-sided opaque vertex colors, while the material import entry handles glTF default materials and face culling; linear HDR targets and full color management live in `ModernPipeline3D`.

## GLB Opaque PBR Material Import

```xu
// asset / tree / instance creation matches the geometry example above.
$model := glb.upload_model(&device, &asset) >>>
model.bind($&scene, &tree, &instance) >>>
// Draw each frame with scene.draw_lit; model owns meshes and images and must stay alive.
```

Run `make demo-glb-materials`, or see [`examples/glb_materials/main.xu`](../examples/glb_materials/main.xu).
Original `panels.glb` contains 8 material panels and 5 embedded PNGs covering constant, base color, metallic/roughness, standalone AO, normal, emission, 5-slot combined, and double-sided back-face lighting.
The asset passes local Khronos glTF Validator with 0 errors and 0 warnings; the Metal demo runs 120 frames, uploads 5 GPU image variants and 9 material values (including default), and draws 8 bindings / 16 triangles.

| Aspect | Currently Supported Scope |
| --- | --- |
| PBR | Core metallic-roughness; base RGBA, metallic, roughness, emissive RGB; opaque `OPAQUE` mode, alpha ignored, roughness floor `0.045` |
| Textures | sRGB for base/emissive, linear for MR/normal/occlusion; unified `TEXCOORD_0`; normal scale `0...8`, AO strength `0...1` |
| MR / AO | MR `G`/`B` multiply material roughness/metallic; MR alone never uses `R`; standalone occlusion `R` modulates diffuse ambient only |
| Images | Embedded in `bufferView` or relative PNG / baseline JPEG inside the asset directory; rejects network URIs, parent paths, percent-encoding, and symlinks in image paths; no progressive JPEG/CMYK/compressed textures |
| Samplers | 6 core `minFilter` modes, 2 `magFilter` modes; repeat / clamp; defaults to linear filtering, trilinear mip, and repeat; `MIRRORED_REPEAT` unsupported |
| Double-Sided | Single-sided with backface culling by default; `doubleSided=true` draws both sides and flips backface shading normals, compatible with model/camera mirroring |
| Geometry | Material entry requires `NORMAL` on every primitive; any texture requires UV; normal maps require explicit `TANGENT` without auto-generating normals or MikkTSpace |
| Limits | No `MASK`/`BLEND`, extra UV sets, non-identity texture transforms, or material extensions; accepts identity UV0 `KHR_texture_transform`. Skinning/animation uses `upload_animated`; this remains a constrained profile |

`Material3D.with_occlusion_texture(texture, strength)` binds a standalone linear AO map overriding `ORM.R` without double-multiplying AO;
`without_occlusion_texture()` restores prior `ORM.R` behavior, and `has_occlusion_texture()` queries it. Editing other slots preserves AO and surface policy.
`material_3d` defaults to single-sided with logical backface culling; `with_double_sided(true)` renders both sides and flips backface normals. GLB import adopts the format's policy.
All texture references are non-owning generational handles that do not extend texture lifetimes; `GlbModel3D` owns all uploaded meshes and textures, and closing or dropping invalidates old bindings.

Limits per file: 32 images, 64 textures, 64 samplers, and 128 materials; copied encoded image bytes total at most 8 MiB, counting each image even if multiple images share a `bufferView`.
A single model upload decodes at most 8,388,608 pixels while keeping only one CPU image resident at a time; per-image limits remain 4,194,304 pixels / 4,096 per side.
GPU image deduplication keys on source image index, resolved full sampler state, and colorspace; linear and sRGB uses of the same image upload separately, with all mips counting toward the per-device 64 MiB budget.
Uploads cover images referenced by all primitives and declared materials in the asset, not just the selected scene; there is no cross-model global cache.
`material_count()` includes the implicit default material at index 0 plus source materials; `texture_count()` reports actual GPU variants created.

Parsing and descriptors live in `formats/gltf`, in-memory PNG decoding reuses `assets/image.decode_png_bytes`, upload policy lives in `integration/gltf_render`, and the rendering service never imports format packages.
Failed uploads free temporary meshes/images; binding validates all candidate surfaces, source hashes, nodes, and capacities before committing atomically, allowing valid candidates to replace stale materials too.
`Scene3D.attach_surface` updates mesh and material together so stale material requirements are never checked against a new mesh.
No Xu stdlib changes were made here; generic `Mat4.determinant_sign` lives in the foundation math package while surface policies and format semantics stay in the engine.
Vulkan/D3D12 sources and bindings are synced and await platform builds and hardware verification.

## Real Characters, Animals, Plants & glTF Animation

Three official CC0 asset packs from Kenney were downloaded and pinned, with original archives, models, and licenses kept in git-ignored `build/external-models` rather than added as engine source dependencies or committed to the repository.

| Category | Model / Official Pack | Triangles | Animations / Skins |
| --- | --- | --- | --- |
| Character | character-male-a / [Mini Characters](https://kenney.nl/assets/mini-characters) | 771 | 32 / 2 |
| Character | character-female-a / Mini Characters | 924 | 32 / 2 |
| Animal | animal-cat / [Cube Pets](https://kenney.nl/assets/cube-pets) | 684 | 8 / 0 |
| Animal | animal-fox / Cube Pets | 568 | 8 / 0 |
| Plant | tree_oak / [Nature Kit](https://kenney.nl/assets/nature-kit) | 196 | 0 / 0 |
| Plant | flower_redA / Nature Kit | 76 | 0 / 0 |

Characters and animals load directly from the original GLBs and bundled PNGs without pre-converting to static geometry. Khronos Validator reports 0 errors on all four models (with 2 non-root skinned-mesh warnings on each character).
The two source plant GLBs contain `SCENE_NON_ROOT_NODE` errors and remain explicitly rejected by the engine. Tests generate `.scene-root-fixed.glb` variants that merely set the existing identity parent node as scene root while keeping BIN/geometry/materials unchanged, yielding 0 errors and 0 warnings. `sources.json` tracks hashes of originals, patched variants, and zip archives so patched assets are never confused with unmodified originals.

```sh
# Explicit network download; fails if upstream pack SHA-256 changes.
make external-model-fixtures
make external-model-test

# Inspect real skinned characters after building with the selected Xu dev SDK.
./build/model-formats --model build/external-models/original/mini-characters/character-male-a.glb --view pbr --animation walk --loop true
./build/model-formats --model build/external-models/original/cube-pets/animal-fox.glb --view pbr --animation walk --time 0.25 --frames 1 --capture build/fox.png
```

`formats/gltf` stores and validates animation and skin data only, exposing scene/device-independent `animation_count/name/duration`, `sample_pose(clip, time)`, `world_pose(locals)`, `skin_palette(node, worlds)`, and `skin_matrix(primitive, vertex, palette)`.
Sampling starts from author original TRS (`clip=-1` selects rest pose); time clamps per track with looping handled explicitly by the player. Rotations use shortest-arc slerp, cubic splines sample glTF Hermite tangents over interval duration with normalized rotation outputs, and matrix-authored nodes cannot be TRS animation targets.
Limits: up to 128 clips, 4,096 channels/samplers per clip, and 262,144 cumulative output keys; input timestamps must be finite, non-negative, and strictly increasing, with output counts, shapes, and unit rotations validated. Each skin allows up to 256 joints and each asset up to 128 skins; joints, inverse bind matrices, 4 indices/weights, and weight sums are validated together.

```xu
$player := glb.upload_animated(&device, &asset) >>>
// Sample explicitly before begin each frame; instance comes from assets/gltf.instantiate.
player.sample(&device, $&scene, $&tree, &asset, &instance, clip_index, seconds) >>>
device.begin(background) >>>
scene.draw_lit($&device, &tree, view_projection, &lighting) >>>
device.present() >>>
```

`GlbAnimated3D` holds per-instance posed meshes, preparing all CPU poses and GPU meshes first and validating nodes/bindings before publishing; invalid clips, stale/queued-free nodes, and upload failures preserve the last accepted pose. CPU linear-blend skinning computes `inverse(meshWorld) * jointWorld * inverseBind`, transforming positions, normals, and tangents while updating bounding boxes for frustum and light culling.
Per-pose owned mesh replacement relies on stdlib GPU retaining recorded resources until completion while reclaiming previous owners; this is a correctness baseline alongside GPU compute skinning (`ModernPipeline3D`) rather than dynamic buffer streaming on this legacy path. Static upload entry points reject skinned assets so unskinned vertices are never drawn accidentally.

External PNG path handling and reading stay in `assets/gltf`, while the format package declares URIs and parses caller-supplied bytes; cumulative encoded images remain capped at 8 MiB. Parsed `content_hash` covers both the GLB and external PNGs so texture changes update the instance/model fingerprint.
Existing hash-pinned `.xuscene` surface restoration remains scoped to static assets with embedded images and does not implicitly restore external images, animation state, or skinning players.
`KHR_texture_transform` currently accepts default/identity UV0 transforms only; accepting known unused extension names does not imply support for those material extensions.

Verification covers 98 real Metal PBR captures, 80 animation clips, 4 × 600-frame continuous runs, and visible walk-cycle motion.
An independent Python numerical implementation cross-checked 326 poses, 2,847 skinned/world points, and all node matrices; parsing and sampling pass under `--no-opt` and `--release` in directories without scene, asset, rendering, or native source.
Additional tests cover analytic `LINEAR`/`STEP`/`CUBICSPLINE`/antipodal-quaternion solutions, 27 invalid animation/skin/URI cases, independent scene instances and queued-free node atomic failures, and missing/fake PNGs/symlinks. Full engine regressions continue verifying OBJ/STL, PBR, scenes, audio, and script hot reload.
Animation and model semantics remain in Nexus; stdlib provides only foundational math, numeric/byte, file, PNG, window, and GPU capabilities with no Xu changes required.

## Detail Models & Quality Preview

The earlier Kenney characters contain only 771 / 924 triangles, where blocky silhouettes and flat color regions reflect low-poly art style rather than aliasing—extra anti-aliasing cannot synthesize nostrils, skin pores, leaf veins, or hair strands that aren't in the mesh.
The Lee Perry-Smith / Infinite Realities head scan serves as a high-detail reference: 17,684 triangles with original 1K JPEG color and normal maps from the [three.js official example](https://threejs.org/examples/webgl_materials_normalmap.html), retaining attribution under its bundled [CC-BY-3.0 license](https://github.com/mrdoob/three.js/blob/dev/examples/models/gltf/LeePerrySmith/LeePerrySmith_License.txt).
Tests pin the upstream commit and per-file SHA-256s, keeping original files in git-ignored `build/detail-models`.

Because the original example attaches Phong materials outside the GLB, the test import step builds a documented derived asset: unindexing triangles, normalizing normals, flipping V to match `TextureLoader`, generating glTF tangents with offline `mikktspace 1.1.1`, and binding the original JPEGs into a `metallic=0`, `roughness=0.6` PBR material.
This is a documented material adaptation rather than an unmodified source GLB, and does not imply skin subsurface scattering or runtime automatic MikkTSpace generation on this path. The derived asset keeps 17,684 triangles (53,052 vertices after tangent-seam splits) and passes Khronos Validator with 0 errors and 0 warnings for both external and embedded JPEG variants.

```sh
make detail-model-fixtures  # Explicit download and verification; npm tools install only into ignored build/
make detail-model-test
./build/model-formats --model build/detail-models/head-prepared.glb --view pbr --studio true --distance 3.2 --fov 40 --yaw 0.15 --pitch 0 --render-scale 2
```

`Device3D.set_render_scale(1|2)` is set outside active frames (default `1`). Mode `2` runs mesh and PBR draws into 2× width/height color and depth targets, then downsamples on the GPU via linear sampling into the output size; both window presentation and `capture/read_pixel` observe the composited result.
Resolution/mode switches allocate all new targets before swapping atomically; failures retain the previous targets. User texture budgets (512 textures / 64 MiB) exclude these internal supersampling targets.
High-resolution targets remain bounded by `4096` per side and `4M` total pixels. Mode `2` multiplies source fragments and color/depth storage by 4× without MSAA/TAA/FXAA or dynamic resolution; this basic compositing path operates in RGBA8 display-encoded space rather than linear HDR targets (`ModernPipeline3D` handles HDR + TAA).

Preview adds `--studio true` (3-point directional light rig) alongside distance, FOV, and yaw/pitch controls for close material inspection. `--shadows true --ground true` adds directional shadows and a ground plane anchored at the initial bounding-box bottom (use `--pitch 0` for upright ground contact). The 3-light rig does not imply IBL or GI on this preview path.
GPU verification compares Mode `2` at `64×48` against a 4-pixel average of an independent `128×96` render to within 1 8-bit code value, checking partial edge coverage, output sizing, alpha, scale/mode restoration, and invalid in-frame calls.

`assets/image.decode_jpeg` / `decode_jpeg_bytes` validate bytes, SOF0, dimensions, and caller pixel budgets before invoking Xu stdlib `image/jpeg`, covering the stdlib's 8-bit grayscale and YCbCr baseline scope. PNG continues using the existing CPU codec without adding native modules or duplicate JPEG decoders.
RGB 4:4:4, 4:2:0, grayscale, and odd dimensions were compared against libjpeg/Pillow alongside rejections for truncation, bad headers, budget overflow, progressive, and CMYK JPEGs. Because stdlib 4:2:0 chroma reconstruction differs slightly from libjpeg (`19×11` check: mean diff `3.426`, max `12`), bit-exact parity with libjpeg is not claimed.
External and embedded JPEG versions of the head scan produce identical Metal PNGs while toggling off the normal map produces a distinct image; preview outputs `800×600` with color/normal maps and supersampling executed on the live engine path.
Test fixtures and pixel comparisons use local Pillow, while product builds do not depend on Pillow; the offline MikkTSpace tool stays outside runtime. No Xu compiler or stdlib changes were made here.

## 3D Multi-Light & Scene Binding

`resources/lighting` defines pure-CPU `Light3D` and `Environment3D`, with materials, scenes, and GPU holding no mutual ownership; `rendering/three_d.draw_material` / `Scene3D.draw_lit` accept `&Environment3D`.

```xu
lights #"github.com/xulang-org/nexus/resources/lighting"
light_scene #"github.com/xulang-org/nexus/integration/lighting"

$world := light_scene.new_scene_lights_3d()
source := lights.point(fm.vec3(0.0, 0.0, 0.0), fm.vec3(12.0, 2.0, 1.0), 8.0) >>>
world.attach(&tree, light_node, source) >>>
// Re-gather after modifying Node3D transforms or visibility; creates no GPU resources.
sources := world.gather(&tree) >>>
environment := lights.environment(fm.vec3(0.02, 0.02, 0.02), camera_position, 1.0, sources) >>>
scene.draw_lit($&device, &tree, view_projection, &environment) >>>
```

- `directional(toward_light, radiance)`: direction points from surface toward the light and is normalized before use.
- `point(position, radiance, radius)`: inverse-square intensity times smooth radius cutoff `(1 - (distance/radius)^4)^2`; contributes zero at and beyond `radius`, clamps near-field at `0.01` world units, and contributes zero when coincident where incident direction is undefined.
- `spot(position, forward, radiance, radius, inner_half_angle, outer_half_angle)`: direction points from light along the cone; half-angles are in radians with `0 <= inner < outer < pi/2`, minimum cosine separation `1e-6`, and smooth cosine-domain interpolation between inner and outer cones.

Linear RGB radiance allows `0...64` per channel, radius `0.001...1e6` world units, position and camera coordinates `±1e9`, exposure `0.01...16`, and ambient `0...1` per channel. Environments and scene gathering accept up to 256 candidate sources; after per-mesh bounding-box culling, up to 16 influencing lights may affect a mesh, raising an error before GPU encoding rather than silently truncating if exceeded. Direct lighting sums in linear space, ambient and emission add once each, followed by exposure, Reinhard tone mapping, and sRGB encoding; AO modulates ambient only.

`SceneLights3D` binds one light per Node3D with atomic replacement and gathers in scene preorder. Position inherits the full affine transform while direction uses the linear part and normalizes; non-uniform scale and shear do not alter world radius or cone angles. Hidden, queued-free, or freed nodes emit no light, while paused nodes remain lit. Full-generation node IDs prevent stale bindings from hitting reused slots, and `prune` reclaims retired bindings. Bindings must pair with the originating `SceneTree` with no cross-world references.

```sh
make demo-lighting
./build/lighting --frames 120 --capture build/lighting.png
./build/lighting --mode point --frames 120 --capture build/lighting-point.png
./build/lighting --mode spot --frames 120 --capture build/lighting-spot.png
make lighting-core-test lighting-gpu-test lighting-demo-test
```

D/P/S toggle directional/point/spot lights, Arrow keys orbit, Space pauses light motion, and Esc exits; `--mode all|directional|point|spot|none` runs bounded comparisons and `--shaders DIR` overrides the offline shader directory. The demo draws 15 material spheres and light markers sharing one mesh.

Directional, point, and spot lights support scene-file saving and restoration; spatial light indexing/clustering lives in `ModernPipeline3D`. MSL/GLSL/HLSL share the exact same BRDF and attenuation math; hardware GPU pixel verification currently covers macOS arm64 Metal.

## Directional, Spot & Point Light Shadows

`resources/shadow.ShadowDescription3D` holds pure-CPU light descriptors and projections; `rendering/three_d.ShadowMap3D` owns double-buffered GPU targets; `integration/rendering/three_d.Scene3D.shadow_casters` collects visible nodes, active LODs, world transforms, and weak mesh references. The resource layer depends only on math and pure light data without importing GPU, scene, or file packages.

```xu
// Directional: fixed world frustum box; toward_light matches the corresponding light in the environment.
description := shadow.directional(center, toward_light, 4.0, 16.0, 1024) >>>
// Spot light uses shadow.spot(source, 0.1, 1024).
// Point light uses shadow.point(source, 0.1, 512), where source is the matching Light3D.
program := shaders.load_shadow("build/mesh-shaders") >>>
$shadow_map := device.shadow_map(description, &program) >>>
// Apply animation/LOD first each frame, then update all projections before main frame begin.
casters := scene.shadow_casters(&tree) >>>
submitted_triangles := shadow_map.render(&device, &casters, description) >>>
device.begin(255) >>>
scene.draw_lit_shadowed($&device, &tree, view_projection, &environment, &shadow_map, 0) >>>
device.present() >>>
```

`directional(center, toward_light, half_extent, depth, resolution)` builds a texel-snapped orthographic Reverse-Z volume; `spot(source, near, resolution)` builds a perspective projection from the spot light's position, forward direction, radius, and outer cone cosine.
`point(source, near, resolution)` generates six world-axis-aligned 90° perspective projections in `+X, -X, +Y, -Y, +Z, -Z` order. `face_count()` returns `1` (single), `2–4` (cascaded), or `6` (point), and `view_projection(face)` bounds-checks indices. For background on 6-face 90° coverage, see [Cubic Environment Mapping](https://learn.microsoft.com/en-us/windows/win32/direct3d9/cubic-environment-mapping); Nexus packs faces into a standard 2D atlas rather than requiring cube textures from stdlib GPU.

Spot and point lights require `near >= 0.0001`, far-minus-near `>= near * 0.000001`, and far equal to light radius; actual illumination remains bounded by spherical radius and the spot cone. Spot outer-cone cosine must be at least `0.001` (rejecting overly wide cones). Point lights leave a small cube around the source inside the six near planes; receivers inside near planes or outside the frustum treat the light as unoccluded, so choose an appropriate `near`.

Directional/spot resolutions range over `128...1024`, and point faces range over `128...512` (powers of two). Resolution and face count are immutable after map creation, while descriptions with matching face count can refresh the map. `with_bias(constant, slope)` sets non-negative normalized depth biases (`<= 0.05` each): defaults are `0.0003 / 0.001` for directional and `0.00002 / 0.00005` for spot/point. Perspective depth precision and bias effect vary with near/far and distance; excessive bias detaches shadows from surfaces ([Shadow Bias Reference](https://learn.microsoft.com/en-us/windows/win32/dxtecharts/common-techniques-to-improve-shadow-depth-maps)).

Each draw applies shadows to at most one light by its original index in the environment; per-mesh culling preserves source identity so duplicate lights are not darkened together. Shadows attenuate direct light from that source only, leaving ambient and emission unaffected. Binding and drawing validate source type, directional vector, spot position/direction/radius/outer cone, and point position/radius. Refresh with a new description when lights move; color, intensity, or spot inner-cone edits can reuse the existing map.

The shadow pass queries stdlib `gpu` for sampleable `R32_FLOAT` color target support paired with `D32_FLOAT` Reverse-Z depth testing. Directional and spot lights use shared NDC receiver-plane derivative compensation and 3×3 PCF. Point lights render six faces into a `3×2` atlas via `RenderPass.viewport/scissor`; PCF taps crossing face edges reproject onto the proper adjacent face, quantize to that face's actual texel center, and compute reference depth by intersecting the ray with the receiver's geometric plane, avoiding false self-shadowing from smooth normals, cross-face derivatives, or neighboring atlas tiles.
Point-light 3×3 tent weights vary smoothly with sub-texel position to prevent brightness pops across texel boundaries with box-filtered PCF. MSL/GLSL/HLSL share `shadow.inc` using nearest/explicit LOD 0 sampling without requiring comparison samplers, cube textures, or new native bridges.

Visible, non-queued-free attachments are collected without culling casters against the main camera frustum. All opaque triangles cast double-sided shadows without per-object cast/receive flags, alpha cutout, or transparent shadows. Shadows reflect CPU-skinned poses rather than GPU skinning. Every mesh, face, and matrix is preflight-checked before recording, and even empty caster lists verify GPU projection encodability; refreshing inside an active main frame is forbidden. Point lights commit all six faces together and publish atomically, retaining the old six faces on failure.

Each logical map holds four physical textures (two color/depth pairs): `1024²` directional/spot uses `16 MiB`; `512`-per-face point uses a `1536×1024` atlas totaling `24 MiB`. All count against the shared 512-texture / 64 MiB user texture budget (excluding driver in-flight allocations). `render` returns cumulative submitted triangles across projections rather than visible counts or GPU timings; currently all casters are submitted per projection and clipped on GPU without per-projection CPU culling or update scheduling.
`binding` is a short-lived weak reference that must be re-acquired after refreshes rather than cached across updates; scene entry points acquire it automatically and reject closed owners.

```sh
make shadow-core-test shadow-gpu-test gpu-failure-test
./build/model-formats --model build/detail-models/head-prepared.glb --view pbr --studio true --distance 3.5 --fov 40 --yaw 0.4 --pitch 0 --render-scale 2 --ground true --shadow-light point --shadows true --frames 1 --capture build/point-shadows/head-on.png
```

`--shadow-light directional|spot|point` picks the primary light type and `--shadows true|false` toggles shadows independently under identical lighting. The ground plane anchors at the initial bounding-box bottom (`--pitch 0` for upright contact).
Pure policies pass in isolated `--no-opt` / `--release` builds; Metal covers all three light types, closed/cross-device errors, source identity, frame recovery, budgets, and failure retention. Point lights test 26 real occluder boxes across all 6 faces, 12 edges, and 8 corners; an independent Python ray/plane/AABB reference verified 28,672 pixels, 3,672 cross-face taps, and moving sources to within 1 code value without skipping texel-boundary samples. Small camera jitter differs by at most 1 code value across two frames, and cross-face sloped self-projection matches the unshadowed PNG identically.
The head scan passed on/off comparisons; character and cat walk animations ran 120 frames each, and the tree model passed point shadows (using the documented scene-root-fixed variant without silently patching invalid originals). Submission/depth-allocation failures across all three projection types preserve previous PNGs and recover cleanly.

### Directional Cascades (CSM)

`shadow.cascade_camera(view, projection)` accepts an affine world-to-camera matrix and a centered finite Reverse-Z projection, supporting both perspective and orthographic lenses. `integration/rendering/three_d.cascade_scene_camera` extracts both projections from a Node3D's current lens and parent world transform. Explicit perspective cameras can continue using `cascade_camera` or `cascade_node_camera`. Off-axis and jittered projections remain unsupported on this path.

```xu
shadow_camera := scene_render.cascade_scene_camera(&tree, camera_node, aspect) >>>
$settings := shadow.default_cascades()
settings.count=4
settings.distance=50.0
description := shadow.cascaded(directional_light,shadow_camera,settings) >>>
$shadow_map := device.shadow_map(description,&program) >>>
// Rebuild description and render outside the main frame whenever camera, lens, or light direction changes.
```

| `CascadeSettings3D` | Default | Range & Units |
| --- | --- | --- |
| `count` | `4` | `2`, `3`, or `4`; immutable after map creation |
| `resolution` | `512` | Power of two per cascade in `128...1024`; immutable after map creation |
| `distance` | `100` | Camera-space shadow distance, clamped to camera `far`, must exceed `near` |
| `split_lambda` | `0.6` | `0...1`, blends uniform vs. logarithmic splits for perspective lenses; orthographic lenses always split uniformly |
| `blend_fraction` | `0.1` | `0...0.3`, overlap blend fraction at each cascade tail and fade-out at the final cascade; `0` disables blending |
| `caster_padding` | `20` | World units added along the light axis on both sides of the fitted sphere for occluders |
| `stabilization_step` | `0.0625` | World units quantizing fitted sphere radius; tune to project scale |
| `raster_bias_texels` | `1/256` | `0...0.5`, receiver geometric slope bias measured in local texels per cascade |

Each split fits a bounding sphere around its perspective frustum slice or orthographic box, quantizes its radius, and snaps the light-plane center to the texel grid, reserving three texels of margin for rounding and filter footprint. Each next cascade extends back to cover the preceding cascade's blend band. Fragments select cascades by linear camera depth, smoothstep-blend across overlap bands, and smoothly fade out to lit at the far bound. Derivatives are computed once in cascade 0 space and scaled per cascade to avoid taking derivatives inside divergent branch paths.
CSM defaults depth/slope biases to `0.0003 / 0.001` (adjustable via `with_bias`), scaling other cascades by cascade-0 depth so base depth/normal-angle bias covers consistent world distance. Geometric slope texel bias further compensates for rasterization precision and smooth authored normals. Excessive bias loses contact detail and can be tuned to model scale.

The atlas uses two columns: 1 row for 2 cascades, 2 rows for 3 or 4 cascades. Double-buffered 4-texture maps at `512`/cascade occupy `8 MiB` or `16 MiB`; `1024`/cascade with 3 or 4 cascades fills the entire `64 MiB` shared texture budget and explicitly rejects when other user textures exist. All projection and receiver parameters validate before recording and publish atomically after a single pass. Cached maps apply only to the camera they were fitted for; both scene entry points and direct material draws reject mismatched view-projection matrices to avoid silently reusing stale splits after camera movement.

`caster_padding` does not scan the entire world to fit casters, so distant occluders outside the depth margin can clip. All current casters still submit per cascade and clip on GPU. Applications explicitly refit and update on camera/light changes without an automatic update scheduler or multi-light shared allocator ([CSM Reference](https://learn.microsoft.com/en-us/windows/win32/dxtecharts/cascaded-shadow-maps)).

```sh
./build/model-formats --model build/detail-models/head-prepared.glb --view pbr --studio true --pitch 0 --ground true --render-scale 2 --shadows true --cascades 4 --shadow-distance 15 --camera-motion true --frames 120 --capture build/cascaded-shadows/head-on.png
make scene-camera-gpu-test
./build/scene-camera-gpu/scene-file --camera Ortho --frames 1 --capture build/scene-camera-gpu/ortho-preview.png
```

Model preview `--cascades 0|2|3|4` (default `0`) requires directional lights, with `--shadow-distance` in `0.1...100` (default `15`) and `--camera-motion true` orbiting the camera and refitting each frame. The scene demo uses camera and shadow configs from the scene by default; passing `--cascades 2|3|4` previews with the visible directional light, and `--cascades 0` disables preview shadows. Saving preserves scene-authored configs.

Pure-CPU isolated checks cover rotated/scaled cameras, all overlap corners, and texel stability. An independent reference using camera rays, sloped plane intersections, analytic spheres, occluder rects, and tent PCF checked 110,592 pixels (including 49,152 orthographic pixels), covering 10,944 blend-band pixels and 2,784 far-fade pixels to within 1 8-bit code value. Test geometry first verifies edges stay away from hardware subpixel tie-breaking before checking every output pixel.
Metal additionally verifies sloped self-shadowing, invalid camera / unencodable parameter retention of old maps, parented camera adaptation, 64 MiB budget recovery, and cascade allocation/submission failures; the head scan on/off test and character/cat/tree runs with 4/2/3 cascades passed under camera motion.

Multi-light shared atlases/allocators, automatic update scheduling, transparent shadows, and IBL on this legacy path remain outside its scope (see `ModernPipeline3D`). Scene shadow regressions ran on macOS arm64 Metal while Vulkan and D3D12 await device verification. Nexus's `ShadowDescription3D` and `ShadowMap3D` manage 6-face projections, atlases, and filtering while devices, textures, viewports, scissors, samplers, and submissions reuse the Xu stdlib.

## Saving and Restoring Scene Lights

`xu.scene` versions 1 through 8 all require the `lights` array (`[]` when empty).
Each entry's `node` is a `Node3D` index in the file (at most one light per node); parameters are stored in node-local space and converted to world coordinates on each gather.

| `type` | Additional Required Fields |
| --- | --- |
| `directional` | `node`, `radiance: [r,g,b]`, `direction: [x,y,z]` (surface toward light) |
| `point` | `node`, `radiance`, `position: [x,y,z]`, `radius` |
| `spot` | `node`, `radiance`, `position`, `radius`, `direction` (light along cone), `inner_cosine`, `outer_cosine` |

Directional lights since version 4 can include `cascades`, containing the eight `CascadeSettings3D` fields listed above ([Sample Scene](../examples/scene_file/assets/world.xuscene)).

Point and spot lights since version 5 can include `shadow` (all four fields required; removing `shadow` disables shadows for that light):

| `shadow` Field | Range & Units |
| --- | --- |
| `near` | Light-space near clip plane, at least `0.0001` world units, with `radius - near >= near * 0.000001` |
| `resolution` | Pixels per face side: `128`, `256`, or `512` for point lights; `1024` also supported for spot lights |
| `constant_bias` | Reverse-Z depth bias in `0...0.05` |
| `slope_bias` | Normal-angle slope bias in `0...0.05` |

`shadow.cascade_profile(settings)` and `shadow.punctual_profile(source, settings)` create CPU profiles that persist with lights. Hidden lights preserve their profiles. `SceneLights3D.gather_with_shadows` writes the first visible shadow-configured light and its candidate index into `ShadowSelection3D`. Directional lights fit cascades against the current camera, while point and spot lights construct projections via `selection.punctual.description(source)` from the gathered world-space light. Each draw uses one shadow map, recreating the map when projection type or resolution changes. Scenes save only the profile; GPU budgets are validated when creating the shadow map.

`make scene-camera-gpu-test` generates `build/scene-camera-gpu/point-authored.xuscene` and `spot-authored.xuscene`. For example, run from the Nexus root to inspect spot shadows and save the scene:

```sh
./build/scene-camera-gpu/scene-file --scene build/scene-camera-gpu/spot-authored.xuscene \
  --camera Ortho --frames 1 --capture build/scene-camera-gpu/spot.png \
  --save build/scene-camera-gpu/spot-saved.xuscene
```

Metal regressions compare full images before saving and after reloading in a new process for both point and spot scenes, matching pixel-for-pixel in each pair. Raising only the saved `constant_bias` increases the red channel by at least 8 code values across 134,708 pixels in the point scene and 131,534 pixels in the spot scene. `make scene-lighting-test` additionally tests GPU-free cross-process save/load for versions 4 and 5 plus 89 invalid light files.

Files store spot cone cosines to avoid repeated `acos`/`cos` round-trips; `spot(...)` continues accepting half-angles in radians while `spot_cosines(...)` accepts cosines directly with the same validation. Positions, radiances, radii, and cosines use shortest round-trip `f64` decimals, and directions normalize on decode. Unknown/missing/duplicate fields, invalid types, duplicate nodes, non-finite numbers, zero directions, and overly narrow cones all fail with errors.
Each file allows up to 256 lights including hidden nodes; runtime environments allow up to 256 visible candidates and up to 16 lights per mesh after culling. File saving ignores hidden status, while exceeding runtime candidate or per-mesh limits raises an explicit error.

```xu
light_files #"github.com/xulang-org/nexus/integration/scene_lighting"
files #"github.com/xulang-org/nexus/integration/scene"

// Explicitly captures nodes and current local lights without inferring other service attachments.
document := light_files.capture_nodes(&world, &tree, light_root) >>>
files.save("lights.xuscene", &document) >>>

restored := files.load("lights.xuscene") >>>
parent := target.root()
root := light_files.instantiate(&restored, $&target_lights, $&target, parent, "Lights") >>>
```

`instantiate` validates light capacity before mutating the target tree and reuses `PackedScene`'s name/node capacity preflight checks; `bind(document, world, tree, root)` binds onto an existing composite-service scene after verifying full topology match atomically. Any expected binding error prevents partial replacement; existing bindings undeclared by the file stay intact unless explicitly removed via `detach`.
Plain node instantiation and single-service loaders reject unrecoverable attachments. Composite scenes explicitly compose `to_packed_nodes` or audio trees, `prepare_surfaces`, `prepare_scripts`, and light `bind` without implicit cross-service initialization.

`capture(document, world, tree, root)` captures current nodes/visibility, light additions/removals, and local parameters on matching topology while preserving other attachments and source metadata. Other services' `capture`/`save` preserve declared light parameters; if lights changed at runtime, merge with light `capture` last and call `files.save_rebased`. After script updates, feed the accepted revision from `scripts.capture` so the newer bytecode hash is not overwritten. Saves exclude animation playback phase and VM execution state.

```sh
./build/lighting --mode spot --frames 120 --capture build/saved-lights.png --save-scene build/lights.xuscene
./build/lighting --scene build/lights.xuscene --frames 1 --capture build/restored-lights.png
make scene-lighting-test scene-lighting-services-test lighting-demo-test
```

The lighting demo loads four sources from `examples/lighting/assets/lights.xuscene` by default; custom files reuse the demo's named nodes. Loading with `--scene` preserves saved poses and visibility, Space resumes motion, and `--mode` overrides type toggles.
Automated checks save and load in separate processes and verify identical Metal PNGs before and after restoration; editing only the saved shadow distance changes the rendered shadow accordingly. Pure-CPU tests run in isolated directories without native archives, SDL, GPU, audio, or script services under `--no-opt` and `--release`. Composite tests verify PBR drawing, PCM audio, script signals, and preserving other attachments when saving light edits alongside accepted script revisions.

## Per-Mesh Light Culling & Counters

`resources/lighting.Environment3D` and `SceneLights3D.gather` accept up to 256 candidate sources. All lit draw entry points automatically cull candidates against each mesh's world bounding box, while shaders still receive a 1,056-byte environment block of up to 16 lights. Directional lights are always kept; point lights test sphere radius against AABB; spot lights additionally test conservative outer-cone support planes and AABB bounding spheres to reject disjoint sources. Boundary and uncertain floating-point cases are kept conservatively, and exceeding 16 potentially influencing lights after culling raises an error rather than truncating by intensity or distance.

`MeshData3D.bounds()` returns a closed AABB enclosing all CPU vertices (including unindexed vertices). Uploaded `Mesh3D` / `MeshRef3D.local_bounds()` reflect actual `binary32` vertices; `world_bounds(world)` reflects the `binary32` model coefficients used by shaders, including multiply-add/interpolation margins so reflection, shear, non-uniform scale, and floating-point cancellation never drop lights. Bounds apply to static or rigidly transformed meshes; future vertex deformation must update bounds accordingly.
Large coordinates, wide bounding boxes, or cone boundaries retain more candidates and may hit the 16-light limit. Light culling does not infer invisibility from camera frustum, surface facing, or occlusion.

```xu
// Pure-CPU query: requires no Mesh3D, SceneTree, GPU, or window.
selected := environment.for_bounds(world_box) >>>
assert(selected.source_count() <= lights.MAX_LIGHTS)

// Read CPU-recorded counters for the current/last frame after drawing.
stats := device.lighting_stats() >>>
println("candidates=" + str(stats.candidates) + " selected=" + str(stats.selected))
```

`LightingStats3D.draws/candidates/selected/culled` accumulate successfully recorded lit draws and their candidate, selected, and culled light counts. Successful `begin` resets counters; failed draws do not increment them, and unlit draws are excluded. The environment uniform remains fixed at 1,056 bytes per draw with unused slots zeroed; culling reduces active light records and shader loop iterations. Counters do not represent transferred bytes, shaded fragments, GPU time, or speedup ratios.

```sh
./build/lighting --extra-lights 252 --frames 120 --capture build/lighting-many.png --save-scene build/lighting-many.xuscene
./build/lighting --scene build/lighting-many.xuscene --frames 1
make light-culling-core-test light-culling-gpu-test lighting-demo-test
```

The demo adds up to 252 distant point lights beyond the original 4 and logs final-frame submission counts on exit; extra lights also persist in scene saves. Automated checks compare the same frame against the 4-light PNG pixel-for-pixel, with 18 lit draws culling 4,608 candidates down to at most 72 active light records. Tests also verify splitting 17 scene lights as 9/8 across two meshes, over-budget failure recovery, closed-resource checks, floating-point edge cases, and 512 mandatory bounding boxes generated by an independent Python point-in-cone oracle. Pure-CPU checks run isolated under `--no-opt` and `--release`.
This basic path scans candidates per mesh in `O(lit_draws * candidates)` CPU work; clustered light indexing (`16×16×24`, up to 1,024 lights) lives in `ModernPipeline3D`.

## Scene Mesh Frustum Culling

Before GPU submission, `Scene3D.draw` and `draw_lit` test the uploaded vertices' local bounding box against the exact `binary32` MVP received by the shader, computing `view_projection * world` first and quantizing that product rather than multiplying separately quantized matrices. Direct `Device3D.draw` / `draw_material` calls still submit explicitly for custom visibility policies and GPU ground truth.

The clip volume is `-w <= x,y <= w`, `0 <= z <= w`, matching Metal/Vulkan/D3D12 depth conventions while engine cameras continue using Reverse-Z. Each of the six clip planes tests the bounding box's maximum support value, culling only when the entire box lies strictly outside any plane. No perspective divide or plane normalization is performed, handling near/far planes, behind-camera geometry, `w=0` crossings, and boxes enclosing the camera.
Boundary contacts, multiply-add cancellation, `binary32` rounding, and overflow uncertainty are kept conservatively. Foundation `Aabb3.intersects_clip(matrix, relative_error, absolute_error)` is usable independently of scenes and devices, while the rendering layer selects floating-point tolerances and GPU quantization policies.

```xu
device.begin(background) >>>
report := scene.draw_lit($&device, &tree, view_projection, &environment) >>>
println("submitted=" + str(report.instances) + " culled=" + str(report.culled_instances))
device.present() >>>
```

Offscreen meshes still validate weak resources, material textures, and existing transform/scalar bounds; closed/cross-device resources, singular normal transforms, and GPU scalars exceeding `±1e9` are never hidden by culling. Scenes with zero submitted draws still require a valid active frame not yet closed by readback. Hidden and queued-free nodes follow existing skip rules.
Frustum culling runs before per-mesh light culling, so offscreen meshes consume zero draw budget, material/light submission counts, or per-mesh 16-light budgets. The environment's 256-candidate cap and data validation still execute.

```sh
./build/lighting --extra-lights 252 --distant-meshes 128 --frames 120 --capture build/lighting-distant.png
make frustum-core-test frustum-gpu-test lighting-demo-test
```

The lighting demo logs final-frame submitted and culled mesh counts on exit. Under the default camera, all 128 added distant shared meshes are culled, preserving 18 lit submissions and producing a byte-identical PNG compared to the run without extra meshes. Standalone Metal verification also confirms submissions drop from 129 to 1 with one visible mesh plus 128 offscreen attachments, matching direct unculled draws identically across both unlit and lit paths.
Checks cover all 6 planes, near/far Reverse-Z, grazing contacts, partial intersections after reflection/shear/rotation, MVP quantization bounds, error recovery, isolated `--no-opt`/`--release` math without scene/resource/GPU sources, and 512 independent Python visible-point samples.
This path performs per-mesh conservative frustum checks without hierarchical BVH; Hi-Z occlusion culling and GPU indirect draws live in `ModernPipeline3D` (`MeshletVisRenderer3D`). Counts do not directly imply shaded fragment or FPS improvements.

## Distance LOD & Hysteresis

`resources/lod.distance_lod(thresholds, hysteresis)` defines a 1–8 level policy: threshold count equals `levels - 1`, must be strictly increasing, finite, and within `(0, 1e9]` world units, with hysteresis fraction in `[0, 0.5)`. Level `0` is highest detail.
Initial selection chooses based on nominal thresholds (selecting the coarser level on exact equality). Subsequently, moving away selects a coarser level only past `threshold * (1 + h)`, and approaching selects a finer level only strictly below `threshold * (1 - h)`. A single camera move can jump multiple levels; hysteresis suppresses boundary popping without geometry blending or cross-fades.

```xu
lod_data #"github.com/xulang-org/nexus/resources/lod"

policy := lod_data.distance_lod([12.0, 22.0], 0.1) >>>
scene.attach_lods(&tree, node, [high.reference(), medium.reference(), low.reference()], &policy) >>>
// Select explicitly after updating camera or node transforms and before drawing.
selection := scene.select_lods(&tree, camera_position) >>>
device.begin(background) >>>
report := scene.draw_lit($&device, &tree, view_projection, &environment) >>>
device.present() >>>
```

Distance is Euclidean distance from `camera_position` to the Node3D's world origin including ancestor translations; mesh size or node scale does not alter thresholds automatically. The policy never inspects projection matrices or switches implicitly on light eye positions. If multiple cameras need independent hysteresis history, use separate `Scene3D` binding sets while sharing the owning `Mesh3D` resources.

`attach_lods` takes weak references while the caller keeps owning every `Mesh3D`; level count must match the policy and triangle counts must be non-increasing. All levels share the same node-local coordinate frame and material, leaving geometry quality and alignment to the author. Setup and material swaps preflight-check device, lifetime, and required attributes on every level so coarser levels never silently drop textures due to missing UVs or tangents. Closing any level causes subsequent selection and draws to fail.

After initial multi-level setup, `lod_level(node)` returns `-1` until `select_lods` runs; single-level groups preselect `0`, and plain meshes also return `0`. `select_lods` preflight-checks all visible LOD groups before publishing atomically, keeping prior selections intact if a later node fails. Hidden and queued-free groups are skipped and retain prior state until unhidden or pruned.
`LodSelection3D.nodes/changed/levels` report evaluated nodes, transitions, and the fixed 8-bucket level distribution prior to frustum culling. Drawing uses the selected level's own bounding box for frustum and light culling.

`SceneDraw3D.lod_instances` counts submitted instances at level `> 0`, and `lod_triangles_saved` sums triangles saved relative to level `0` for those submitted instances. Frustum-culled objects do not count toward saved triangles, while `culled_triangles` uses the selected level's triangle count. Plain mesh or full-surface replacement clears the LOD group; `detach` and `prune` never close GPU owners, and node generations follow existing isolation rules.

```sh
make demo-lod
./build/lod --mode lod --distance 6 --frames 120 --capture build/lod-near.png
./build/lod --mode lod --distance 18 --frames 120 --capture build/lod-middle.png
./build/lod --mode lod --distance 36 --frames 120 --capture build/lod-far.png
./build/lod --mode high --distance 36 --frames 120 --capture build/lod-fixed-high.png
make lod-core-test lod-gpu-test lod-demo-test
```

In the demo, Up/Down moves the camera, Esc exits, and `--shaders DIR` / `--backend auto|metal|vulkan|d3d12` select artifacts and backend. 15 instances share three sphere meshes of `2208 / 224 / 48` triangles: near/mid/far submit `33,120 / 3,360 / 720` triangles while the fixed-high baseline submits `33,120`, all with 15 draws. Exit logs report level distribution and submitted/saved counts without inferring frame-rate gains.

Pure policies pass in temp directories without vector, scene, or GPU sources under `--no-opt` and `--release`, including 10,000 boundary jitter steps and multi-level jumps; Metal verifies `4/2/1`-triangle live switching matching direct draws pixel-for-pixel, alongside full-level material/resource validation, atomic rollback, independent nodes, rebinding, generation reuse, and ownership checks.

### Declaring Distance LOD in Scenes

In `.xuscene` v6 `surfaces` entries, `resource` and `primitive` specify the highest-detail geometry and the material used across all levels. `lod.levels` lists 1–7 coarser levels in near-to-far order, each referencing the same GLB or another SHA-256-verified GLB. Example using two declared resources:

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

The loader verifies all model sources and primitive indices first, then checks per-level triangle counts and vertex attributes required by the base material. Bindings publish only after full preflight succeeds. Saving preserves declared geometry sources, thresholds, and hysteresis. After loading, the first `scene.select_lods` chooses the level for the current camera distance and applies hysteresis thereafter on that instance.

```sh
make scene-lod-gpu-test
./build/scene-lod-preview --scene build/scene-asset-fixtures/lod-far.xuscene \
  --frames 1 --capture build/scene-lod-far.png
```

Metal regressions verify near and far scenes saved and reopened in fresh processes match pixel-for-pixel, reducing submitted triangles from 2 to 1. Screen-space error LOD, automatic simplification (beyond `resources/mesh/qem.xu`), cross-level fading, and importing glTF-embedded LOD declarations remain to be integrated here.

## GPU Stdlib Boundary

`#gpu/layout` shipped in Xu `0.12.3-dev.2`. It computes format block sizes, mip levels, byte ranges, row pitches, and level offsets without hardcoding any backend's 256/512-byte alignment rules or this engine's `64 MiB / 4096` caps into stdlib policy.
2D reuses stdlib GPU format and transfer validation; 3D uploads cross-check mip counts and logical byte sizes against actual device creation results, reclaiming the texture and raising an error on mismatch.

Optional `#gpu` in Xu `0.12.6` onwards provides headless devices, buffers, async upload/GPU copy/download, `Fence`/`Readback`, and logical resource stats.
`&[]u8` inputs copy to backend staging before returning; readbacks write exact-size `$&[]u8` only upon completion, and closing the device frees all child resources.
Transfers use 4-byte alignment, and all owners/borrows stay on the application main thread; headless operation may still require a platform video driver.
On import, `xu-native` from the same SDK compiles source backends per `native.xun`, loading SDL only when opening a device without requiring app `native` declarations or SDL dev headers.
`make gpu-transfer-smoke` compiles only the standalone stdlib demo—without building nexus native archives or shaders—and verifies 4,096-byte upload/copy/fence/readback; pure `gpu/layout` triggers no C compilation.

`Texture`/`Sampler`/`Shader`/`Pipeline`, `CommandEncoder`, offscreen render passes, compute `ComputePipeline`/passes, read/write bindings, uniforms, and dispatches are all implemented in the stdlib GPU layer alongside standard `window` and SDR `Surface`/`Frame`.
Cross-platform SDK verification of GPU/float batches and buffer compute passed across 6 platforms (including compute API compilation, source-backend import and missing-library diagnostics, byte spans, and 912 float checks across O0/O2/O3). Real GPU device runs remain verified on macOS arm64 Metal.
Legacy nexus GPU native modules, 3D C bridges, shader C header generation, and legacy event protocols have been removed. Both 2D and 3D use stdlib `gpu`/`window`, while PBR, cameras, and resource budgets stay in the engine.
Scenes, cameras, PBR/lighting/shadow policies, batching, asset import, and app budgets remain in Nexus; windows and events do not belong to the core GPU device.
`gpu/layout` describes memory layouts only and does not imply that a format, render/storage usage, or backend passes device capability queries.

License: MIT.

## Standalone Stdlib GPU Offscreen Example

```sh
make gpu-offscreen-smoke
```

`examples/gpu_offscreen` depends only on the standard library: it creates sampled textures, shaders, graphics pipelines, and command encoders,
packing 3D vertices, 4×4 matrices, and tint uniforms at runtime with standard `encoding/binary.put_f32`. Four frames verify matrix clipping and RGB channels, reading back `7×5` pixels byte-for-byte per frame; closing CPU resources early on the final frame still completes drawing.
Isolated-directory verification includes no game sources, game native archives, or windows. The demo includes MSL, GLSL, and HLSL sources;
macOS uses MSL directly, Linux requires `glslangValidator`, and Windows requires `DXC` for shader precompilation.
`tools/gpu_offscreen_shaders.py --backend ... --out-dir ...` prepares backend artifacts explicitly.
Hardware drawing is verified on macOS arm64 Metal; shader sources and APIs on other backends await real-device verification.

Both 2D and 3D now run on stdlib `gpu`/`window` sharing `window.pump`/`poll`, while scenes, PBR, cameras, and rendering budgets remain in the engine layer.

## Standalone Stdlib GPU Compute Example

```sh
make gpu-compute-smoke
```

`examples/gpu_compute` imports only the standard library: it uploads 1,027 `uint32` values, computes `3x + 7`, computes `5x + 11` in a new compute pass,
and downloads to verify element-by-element against a CPU `uint32` reference including overflow wrap-around and partial tail workgroups. Even after closing input, temp buffers, and pipelines early,
recorded commands still complete; closing `fence`/`readback` zeroes resources. The demo also passes in temp directories without nexus source or native archives, including paths with spaces.

Read buffers and write targets bind separately; end the current pass before reading results from a prior dispatch rather than relying on intra-pass dispatch ordering.
General compute primitives live in Xu `gpu`, while particles, physics, culling, and application rules stay in the engine.
MSL, GLSL, and HLSL sources are provided and staged by `tools/gpu_compute_shaders.py` per host; Vulkan needs `glslangValidator` and D3D12 needs `DXC`.
Hardware verification covers macOS arm64 Metal, while other shader toolchains and real-device runs await verification.

## Float Storage & Stdlib Division of Responsibilities

Xu `math.float64_bits`/`from_bits` preserve `binary64` bit patterns; `float32_bits`/`from_bits` provide `binary32` conversion,
and `encoding/binary` provides big/little-endian integer/float reads and writes with round-half-to-even, `-0.0` / `NaN` rules, and all-or-nothing writes on failure.
These primitives require no GPU, UI, or C tooling. Engine GLB, WAV, script literals, and render scalars reuse standard conversions.
The renderer still enforces finiteness, `±1e9` bounds, and `+0.0` normalization; formats and VM keep their own domain constraints.
Layer checks cover 53 packages with no temporary float-decoding packages or compatibility shims.

## Standalone Stdlib Window & GPU Presentation Example

```sh
make gpu-surface-smoke
./build/gpu-surface --frames 240 --backend auto --shaders build/gpu-surface-shaders
```

`examples/gpu_surface` imports only the standard library: `window` owns the window and lifecycle loop, and `gpu.Device` creates a `Surface` from a typed borrow.
Each frame sets scissor to the acquired pixel size and draws left-red / right-blue; unavailable images skip frames cleanly. Only one uncommitted frame is allowed at a time;
frame submission returns a `Fence` whose owner the demo releases without stalling per frame for device idle. Only closing the `Surface` waits for in-flight work before releasing the window binding.
Minimized windows may still return valid images, so never treat window flags as acquisition results.

Closing an acquired but uncommitted `Frame` ends the active pass, clears to black, and submits (possibly presenting a black frame); never use an offscreen command cancellation path.
Errors also clean up cleanly while preserving the first failure. Swapchain images are never exposed as ordinary `Texture`s and cannot be sampled or read back.
`window.pump` copies keyboard/mouse/text events into bounded per-window queues consumed via `poll`; overflows emit explicit input-reset events,
while foreign windows, user events, and global quit events stay separate for their respective consumers. Game actions, scenes, and materials remain in the engine.

The stdlib shares the pure-Xu `#internal/platform` backend supporting `XU_GPU_BACKEND` / `XU_WINDOW_BACKEND` overrides;
Nexus no longer has GPU/PNG/audio native modules, using pure-Xu stdlib `#image/png` and `#audio/stream` directly with no nexus native archives required in isolated verification.
2D and 3D now use standard per-window queues; standalone builds test joint pumping alongside window identity, resizing, and close isolation.
MSL, GLSL, and HLSL sources plus standalone shader staging tools are provided; local hardware presentation/visual verification covers macOS arm64 Metal only,
and SDK compilation/installation checks on other platforms do not imply Vulkan/D3D12 GPU execution.

## Stdlib Window Input & Engine Actions Example

```sh
NEXUS_XU_SDK=/path/to/xu-dev
XU_ROOT="$NEXUS_XU_SDK" XU_STDLIB_ROOT="$NEXUS_XU_SDK/src" XUPATH="$NEXUS_XU_SDK/src" XU="$NEXUS_XU_SDK/bin/xu" make window-input-smoke
./build/window-input --frames 600
```

`examples/window_input` uses standard windows, events, and GPU `Surface`, reusing only Nexus's CPU action mapping and input integration
without building engine native archives, scenes, or shaders. Holding W/Space turns the screen green, releasing restores blue, Escape requests exit,
and text and IME composition print to the terminal. Automated smoke verifies real Metal clears, presentation, and resource cleanup without treating key-free runs as interactive verification.

Stdlib `window/events` is pure Xu data carrying window identity, physical USB HID keys, logical keys, portable modifiers,
fractional coordinates/deltas/scroll, standalone UTF-8 text, and Unicode-codepoint-indexed IME selection. `window` provides per-window
`pump`/`poll`, key/mouse snapshots, text input start/stop/rect, relative pointer, and grab requests, reporting failures explicitly where unsupported.

Caps are 256 events per window, 64 KiB per text event, and 256 KiB total queued text. Overflows, allocation failures, and invalid inputs clear pending history and pressed states,
emit `INPUT_RESET` with a reason, and drop subsequent owned input until that reset is consumed without affecting other windows. Close requests stay latched; after focus loss or reset,
key-repeat events without a fresh press cannot restore held state. Returned text remains valid across subsequent event advances, queue reuse, and window closure.

`integration/input.apply_window_input` feeds only physical keys into Nexus's action map; reset, focus loss, and close release all actions,
ignoring repeat presses, unknown keys, and text/pointer events while never dropping key releases due to repeat flags. Pure action checks pass under `--no-opt` and `--release` in temp directories without a C compiler, SDL, scenes, or engine native source.
The stdlib window/GPU demo passes in temp directories copying only those CPU packages. Both 2D and 3D use standard events and action adapters, with the legacy global event loop removed.

The input pipeline is verified via injected events and public Xu ABIs on real SDL queues—covering Chinese/emoji paste, IME selection, fractional mouse/scroll,
overflow/OOM handling, foreign-event preservation, and repeat-key recovery—which differs from live OS typing. On macOS, focus notifications, mouse clicks, physical keys, and ASCII text were observed interactively; live OS Chinese/emoji/IME interaction,
live input on other OSes, clipboard, touch, gamepads (note `input/gamepad.xu` covers gamepad state), and custom IME candidate rendering remain separate checks.

End-to-end macOS OS interaction was verified: W/Space triggered engine actions and presented green GPU frames, releasing restored blue, and Escape exited with resources zeroed. Chinese/emoji and native IME composition still rely on injection checks rather than claiming live OS composition verification.

3D runtime shares standard window events with 2D (`Device3D.window()` returns a borrow), and shaders are passed explicitly to `open_3d`. All 3D demos accept `--shaders DIR` (default `build/mesh-shaders`).
Meshes are capped at 512 / 64 MiB per device and textures at 512 / 64 MiB per device (including full mip chains), excluding internal color, depth, and white textures. Targets cap at 4,096 per side / 4M total pixels, with 16,384 draws per frame. Uploads must occur outside frames and readback closes the active frame's drawing.
Stdlib `DeviceRef`/`BufferRef`/`TextureRef`/`SamplerRef` never extend owner lifetimes or expose native integers/pointers; close and cross-device checks run on both preflight and actual binding.

For local Metal failure injection, run `make gpu-failure-test` to verify consumed command submission failures and resize depth-target allocation failures, preserving the first error and recovering on the next frame. Set `XU_TEST_SYSROOT` if Clang needs a specific compatible macOS SDK for that test.
