# Nexus Audio, XuScript, Physics, XACP & Core Subsystems Guide

> Back to Overview: [README.en.md](../README.en.md)

## Scene Audio Attachments & Audio-Visual Composition

`audio_buses` / `audio_emitters` describe startup audio state using `wav_clip` sources.
Author-defined initial audio settings are restored: on reopen, autoplaying emitters start from the beginning; the file does not record playback cursors, fade progress, or audio device queues.
Audio, surfaces, and scripts share the same scene format; the encoder always writes all top-level arrays.

```xu
worlds #"github.com/xulang-org/nexus/integration/scene_audio"
audio #"github.com/xulang-org/nexus/audio"

$world := worlds.load("audio.xuscene", 48000) >>>
$output := audio.open_output(world.sample_rate()) >>>
world.pump(&output, 2048, 512) >>>
output.pause(false) >>>
// Game loop repeatedly calls world.pump; edit node poses/process modes in world.tree.
world.save("saved.xuscene") >>>
// On exit, pause/clear/close external output first, then close world.
```

`AudioScene` owns the node tree, a private `Mixer`, the decoded PCM bank, and fixed emitter-to-voice mappings; loading a candidate does not open an audio device or touch output queues.
External `audio.Output` is managed by the application. Each `AudioScene` is an independent sound world; a global service mixing across multiple worlds into one output is not yet integrated.

| Aspect | Audio Contract |
| --- | --- |
| WAV Sources | Reuses non-zero 128-bit resource IDs, relative paths, and full-source SHA-256; accepts only constrained static WAVs, verifying the hash of the same snapshot before decoding |
| Sharing / Budgets | Identical file hashes within a single prepare share one PCM clip; combined GLB/WAV sources max 32 items, 32 MiB per WAV source, 64 MiB cumulative WAV sources; decoded bank max 8,388,608 samples, keeping existing PCM/WAV format limits |
| Buses | 1–16 buses; first entry must be `Master` with `parent=-1`; all other parents must precede children and names must be unique; saves `volume` 0–4, `muted`, and `paused` |
| Emitters | 1–32 emitters, at most one per node; declares `node`/`resource`/`bus`/`volume`/`pan`/`looping`/`autoplay`/`spatial`/`listener`/`max_distance`; voice IDs are assigned at runtime |
| Non-Spatial Emitters | `spatial=none`, attachable to any node; `pan` -1–1, `listener=-1`, `max_distance=0` |
| Spatial Emitters | `spatial=2d`/`3d`, emitter and listener dimensions must match; explicit listener node, distance `0...1e9` (excluding 0), `pan=0`; uses squared linear distance attenuation and listener world X-axis panning |
| Sync | Computes all active emitter parameters before render/pump, then updates `Mixer`; node pause/process mode freezes cursor, deleting emitter or listener stops playback, hiding alone does not mute |
| Control | `play(index)` restarts or starts an emitter, `stop` / `is_playing` / `position_frames`; `set_bus_volume` / `mute_bus` / `pause_bus` control the current sound world with Mixer's 0.001 quantization |
| Capture | Saves current node values while preserving author-defined sources, surfaces, buses, and emitters; runtime playback/bus controls do not overwrite initial declarations; topology changes require rebuilding declarations |
| Failure / Close | Load failure discards only the private candidate; spatial sync failure does not partially stop other voices; output failure preserves uncommitted cursors; `close` cleans up uncommitted voices and PCM bank while the external queue stays owned by the output owner |

See [`examples/scene_audio/assets/world.xuscene`](../examples/scene_audio/assets/world.xuscene) and run `make demo-scene-audio`.
This demo saves via CoreAudio, exits, then reloads and plays in a new process; `--scene`, `--seconds`, and `--save` specify input and save locations.
Saving adjusts relative paths using the same rules as GLB scenes; there is no asset copying or multi-file transaction.

Files containing both audio and surfaces require explicit composition of both services so neither attachment class is dropped:

```xu
$world := worlds.load_audio("av.xuscene", 48000) >>>
document := world.capture() >>>
$models := loader.prepare_surfaces(&device, document, world.base_directory()) >>>
models.bind($&scene, &world.tree, world.root()) >>>
// Start audio output only after GPU resources also prepare successfully; use the same world.tree for drawing and audio sync.
```

Here `loader` is `integration/scene_render`. Standard `worlds.load` rejects surfaces, and standard GPU `loader.load/prepare` rejects audio;
only explicit `load_audio/prepare_audio` and `prepare_surfaces` allow partial restoration while always preserving metadata for both attachment types.
Both `models.save` and `world.save` reuse unified metadata preservation and path rebasing, so saving from the renderer does not strip WAV/bus/emitter declarations.
[`examples/scene_av/main.xu`](../examples/scene_av/main.xu) demonstrates restoring 11 nodes, 8 surfaces, and 1 emitter in a fresh process with 120 Metal frames and CoreAudio running together.

```sh
make demo-scene-av
# make smoke also copies original sources into build/, saves audio and AV scenes, and reopens them in fresh processes.
```

Additional tests cover 60 malformed format cases, exact PCM/bus/mute/pause/loop/manual-start/replay behavior, 32 voices / 16 buses, 2D/3D listener transforms and deletion,
source-read / PCM-bank budget failure isolation, SDL-free cross-process reopening, and ensuring closed or wrong-sample-rate outputs do not advance cursors.
Pure codecs require no native/`SceneTree`; the audio runtime adapter links only the audio archive, offline mixing loads no SDL, and builds require no GPU source or archives.
No Xu standard library or native transport bridge changes were made for this feature; RNG, hashing, UTF-8, JSON, and paths reuse existing public APIs.
Scene restoration of streaming music, compressed decoding, DSP/occlusion/Doppler/HRTF, global audio services, and instance overrides remain to be implemented.

## Scene Script Attachments, Stable Signals & Hot Reload

`scripts` / `script_connections` describe script attachments and stable routing with source type `xu_bytecode`.
Nodes, surfaces, audio, and scripts can all be restored from the same scene document. The script build tool preserves camera lenses from templates.
Scripts continue to use the `xu-scalar-v1` subset: `physics_process` and scalar signal handlers with finite `f64` state; full object bindings, coroutines, and general function calls are not yet included.

```xu
scripting #"github.com/xulang-org/nexus/integration/scene_script"

$scripts := scripting.load("scripts.xuscene") >>>
parent := tree.root()
instance := scripts.instantiate($&tree, parent, "Level") >>>
movement := scripts.physics_process(&tree, 0, delta, axis) >>>
report := scripts.dispatch(&tree, 64) >>>
// movement is applied explicitly by the app to update nodes; the VM holds no mutable engine objects.
scripts.save("saved.xuscene", &tree) >>>
```

Each script attachment declares a node index, resource ID, and initial field overrides; fields use schema-stable IDs.
Each connection declares source/target node indices and stable IDs for the signal and handler so renames do not break connections.
Sources remain constrained by relative paths, resource identity, and full-file SHA-256; each bytecode blob is capped at 128 KiB, up to 32 declarations and 4 MiB total.
Limits are 32 scripts, 32 initial fields per script, and 32 connections; field values must be finite with magnitude ≤ 1e9, and actual field/signal IDs are validated against bytecode at attach time.

`ScriptScene` prepares encoded data and owns a private `SceneScripts` manager; each instance executes independently and keeps its own VM state.
`instantiate` validates mounting, field overrides, and routing completely in a temporary tree before creating target nodes; bad fields/handlers, capacity, or naming errors leave no partial target scene or `ready` notifications.
`bind` can also be called on already-restored nodes, committing the new manager only after all preparations succeed; a `ScriptScene` binds only once, and multiple instances are prepared separately.
`state` / `calls` / `epoch` / `connection_count` inspect runtime results, and `close` is idempotent.

Hot reload is an explicit local candidate activation without embedding a compiler at runtime:

```xu
changed := scripts.reload_from(&tree, resource_uid, "updates/mover.xubc") >>>
```

Candidates first pass bytecode, module/class identity, and scene contract checks, then copy manager slots (preserving field values, retired ID history, and pending signals),
prepare the new version for every attachment using that resource, and finally commit the slot array atomically. Failure on a later instance prevents publishing earlier candidates, while existing delivery queues and connection IDs remain intact.
Identical module fingerprints do not increment `epoch`; distinct resource IDs can update independently even if their original contents matched. The cache retains only the currently accepted revision rather than growing unboundedly across reloads.
Stable IDs referenced by initial field overrides and declared routes must continue to exist; renaming is allowed, while removing referenced IDs requires rebuilding the scene declaration first.
The underlying VM still supports removing fields, signals, and handlers not referenced by the scene along with their retirement rules.

Saving records current node values, author-defined initial overrides/routes, and accepted bytecode paths/hashes; reopening creates fresh VMs without saving execution counts, active fields, or pending signals.
Before saving, accepted bytecode files are re-verified; if a file is corrupt or missing, the previous scene file is preserved.
Composite scenes with scripts should be saved with `scripts.save`; plain audio/render instance `save` calls explicitly reject them to avoid overwriting hot-reloaded script revisions with stale metadata.

Offline build and execution for [`examples/scene_scripts`](../examples/scene_scripts/main.xu):

```sh
make demo-scene-scripts
# The build tool can also run standalone; templates and sources are not compiled at runtime.
python3 tools/build_script_scene.py --project examples/scene_scripts/project.json --output build/scene-scripts/world.xuscene
./build/scene-scripts-demo --scene build/scene-scripts/world.xuscene --frames 120 --save build/scene-scripts/saved.xuscene
```

The tool builds a complete resource generation from `.xuscene.in` and sources/schemas, then atomically publishes the scene file; subsequent script compile failures leave previous scenes and referenced assets untouched. The build tool handles asset compilation and publishing, while scene semantics are still validated by the Xu format and runtime adapter.
Bytecode and generated scenes live only in `build/`; the repository keeps source code, schemas, templates, and original assets. Multi-file `fsync`, generated-asset GC, and production signed distribution protocols are not included here.

Composite restoration uses explicit entry points: `worlds.load_audio` prepares nodes/audio, `loader.prepare_surfaces` prepares surfaces,
and `scripting.prepare_scripts(document, base_directory)` prepares scripts; each service binds to the same tree and audio output opens only after all succeed.
Plain single-service loaders and node conversions refuse to ignore script attachments. The full example restores 12 document nodes, 8 surfaces, 1 emitter, 2 scripts, and 1 signal route.

Regressions cover 63 malformed format cases, 32 scripts / 32 routes, initial overrides, missing actual IDs, count/queue/retirement-history preservation, multi-instance late failures, alias independent updates, failed callbacks, and save version validation.
Isolated processes save and reopen without compiler-frontend/GPU/audio source code, SDL runtime libraries, or any native archives.
The Metal/CoreAudio demo accepts a prepared candidate at frame 60, preserves counts and routes, completes 120 updates/signals, saves the accepted version, and reopens it in a fresh process.
Stdlib and native bridges were unchanged. Global UID indexing, stable node identities, full script types/object APIs/lifecycle/coroutines, camera attachments, and instance overrides remain to be implemented.

## Audio

`make demo-audio` builds and runs the standalone audio demo with no window or GPU. By default it loads the repository's original mono `chime.wav`,
loops for 5 seconds, and pans between left and right channels; pass `--file path/to/clip.wav --seconds 10` to customize.
To build audio only, run `make native-audio`, which requires no GPU archive, shader compiler, or window resources.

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
// Game loop calls pump every few milliseconds; consumption rate is driven by the audio device.
// mixer.set_volume / set_pan / pause_voice / stop control this playback.
```

The snippet requires continuous queue pumping to play; see [`examples/audio/main.xu`](../examples/audio/main.xu) for the full loop and shutdown cleanup.
Devices start paused by default and consume the queue once `pause(false)` is called; `close` and destructors close the audio stream and device. All device calls run on the owner's main thread.
Audio output directly uses the pure-Xu standard library `#audio/stream` (no external SDL runtime dependency).
Unavailable devices or unknown drivers fail explicitly rather than silently falling back to `dummy`; tests can explicitly set `XU_AUDIO_DRIVER=dummy`.
Local hardware verification covers macOS arm64 / pure-Xu CoreAudio; `dummy` checks are used only for deterministic queue and failure tests.
Linux/Windows audio recipes are provided but have not yet been hardware-verified on those platforms.

| Component | Current Contract |
| --- | --- |
| Data / Loading | Immutable, interleaved PCM16; mono/stereo, 8,000–192,000 Hz; max 8,388,608 samples |
| WAV | Little-endian RIFF/WAVE, single `fmt`/`data`, skips bounded unknown chunks; integer PCM 8/16/24/32 and finite `float32` in `[-1, 1]`; normalized to PCM16 on load |
| WAV Limits | Static load max 32 MiB, streaming max 2 GiB; max 256 chunks; validates bounds, chunk padding, sample alignment, rate, and length; rejects RF64/RIFX, extensible/compressed formats, multi-channel, duplicate `fmt`/`data`, and unsupported bit depths |
| Mixing | 1–32 voice slots, up to 64 static clips, total sample budget 8,388,608; outputs stereo PCM16 with linear resampling and saturating clamping after summing |
| Buses | Master is 0; up to 16 buses, parent bus must already exist, cycles forbidden; volumes multiply hierarchically, `mute` silences while advancing cursors, `pause` freezes cursors |
| Controls | Volume `0...4`, pan `-1...1`, target precision `0.001`; linear L/R balance keeping dual-channel gain at center; per-sample linear fade/crossfade, looping, stop, pause, and independent voice state |
| Identity | Voice IDs carry slot generations; finished/stopped slots can be reused without stale IDs controlling new voices; clips are owned by the mixer |
| Output | Max 4,096 frames per block, max 24,000 frames queued; `pump` submits up to 4 blocks per call; sample rates must match |

`Mixer.prepare` builds a `MixBlock` on a state copy; only `commit` after successful submission advances playback cursors.
Blocks carry fingerprints of the PCM bank and full control/cursor state, so control edits, PCM append/EOF/seek, duplicate commits, or mismatched state/audio blocks are rejected.
`audio.pump` drives this cycle; device failures do not advance uncommitted cursors while previously submitted blocks stay queued.
`Mixer.render` provides device-free offline mixing. Clip data and budgets are CPU-side and independent of GPU texture or mesh budgets.
The output backend synchronously copies PCM data and drains the queue without holding Xu borrows, calling Xu/VM from the real-time audio thread, or decoding files on that thread.
`queued_frames` measures frames in the output input queue, not speaker latency or already-heard playback progress.
Premixed data introduces queue latency for source controls such as volume/stop/pause; device `pause` / `clear` are managed separately from source pause.

Node-bound playback uses `integration/audio.SceneAudio.play`, calling `sync(tree, mixer)` before `pump` in the loop.
Scene pause / `PROCESS_ALWAYS` governs unmixed playback time; queued deletion, free, or node/voice slot reuse cleans up bindings, while hidden nodes do not automatically mute.
Bindings must be paired with the same tree and mixer. Replacement creates the new voice first and rejects without dropping the old voice on capacity exhaustion.

2D/3D emitters can explicitly call `SceneAudio.spatial_2d` / `spatial_3d` before mixing, passing emitter node, listener node, max distance, and base volume.
Positions and the listener's right axis use full world transforms; distance gain is `max(0, 1 - distance / maximum)^2`, and directional projection maps to L/R pan.
Pure parameter helpers live in `audio/mixer` with no scene dependency. Currently this covers distance attenuation and stereo balance without HRTF, occlusion, Doppler, or surround encoding.
Compressed music, async file/decode jobs, sound-effect DSP, curve automation, device hot-plug recovery, and audio debug panels remain to be implemented.

```sh
make audio-test       # GPU-free; includes pure mixer/format isolation and explicit dummy tests
make audio-smoke      # Runs static/streaming demos on default device; fails explicitly if no device exists
```

### Streaming WAV Music & Fades

`make demo-audio-stream` runs two bounded WAV streams, crossfading mid-way from the left emitter to the right emitter;
default duration is 5 seconds, customizable with `--seconds 10 --file path/to/music.wav`. The example refills source data on the calling thread and does not use a background decode worker.

```xu
music #"github.com/xulang-org/nexus/integration/audio_stream"

$track := music.open($&mixer, "music.wav", 8192, true) >>>
track.refill($&mixer, 4096) >>>
voice := mixer.play_stream(track.source_id(), music_bus, 0.0, 0.0) >>>
mixer.fade_volume(voice, 0.5, 4800, false) >>>
// In loop: refill first, then audio.pump; at 48 kHz, 4800 frames equals 0.1 s.
// On exit: track.close(mixer) to free the source buffer and close the file.
```

[`examples/audio_stream/main.xu`](../examples/audio_stream/main.xu) shows the full sequence for prefill, looping, crossfading, and exit.
Nodes can also bind streaming playback via `SceneAudio.play_stream`, following pause, deletion, and spatial parameter update rules.

- `formats/wav.LayoutParser` serves both static loading and streaming reads, validating RIFF/chunk bounds, encoding, rate, and data alignment; `decode_samples` is the single PCM normalization path.
- `assets/audio.WavReader` holds a single file descriptor and reads at most 4,096 frames / 32,768 bytes per call; it can skip large data regions up to 2 GiB source files. Atomic path replacements do not switch an already-open descriptor.
- `audio/mixer` supports up to 8 PCM streams with one playback consumer each; capacity is `2...65536` frames, up to 524,288 buffered samples total. In the current SDK using `int64`, ring sample storage uses at most 4 MiB, separate from static clip and device queue budgets.
- Each feed/refill handles at most 4,096 frames, validating samples, decoding, and checking capacity before writing; failures do not advance the logical file cursor. Short loops cache up to 4,096 frames to avoid reading the file on tiny loops; this cache budget is separate from the ring buffer, capped at 8,192 samples per producer.
- Looping stitches PCM across blocks by retaining samples needed for interpolation; EOF seals explicitly. On underrun, only that voice inserts silence and freezes its cursor/fade while other voices continue; `MixBlock.underruns` / `PumpReport.underruns` report the underrun voice count for the block / sum across committed blocks.
- Mixer `prepare` does not consume the ring buffer; only `commit` after successful submission advances the read cursor; appending data or changing playback controls invalidates stale preview blocks. Offline `render` returns samples; use `prepare`/`commit` when underrun diagnostics are needed.
- `fade_volume` durations are measured in output sample frames independently of mix block size and can stop on completion. `crossfade` schedules fade-out-and-stop on the old voice simultaneously with fade-in from zero on the new voice. Target volume has `0.001` precision with floating-point linear interpolation between samples; pause and underrun freeze a voice's fade, while `mute` continues advancing fade state when playable data is available.

Streaming files should remain immutable while open. Reads detect length changes and short reads; this is not a whole-file snapshot and does not promise detection of same-length in-place writes to the same inode.
File I/O runs on the thread calling `refill` and may block; it never runs on the real-time audio thread. Underrun counts describe the source buffer only and do not detect hardware device queue underruns.
`MusicStream` owns the file descriptor while `mixer` owns the PCM ring buffer; call `close(mixer)` on the same mixer to release both, as simply dropping the producer only closes the file.
Calling `play_stream` again after stopping resumes from the current buffer head. WAV seeking and restart APIs follow below; compressed format decoding is not yet implemented.

### Seeking & Restart

Static clips use `Mixer.seek_voice(voice, source_frame)` / `seek_voice_seconds(voice, seconds)`,
while streaming WAV uses the producer's `seek_frames(mixer, frame)` / `seek_seconds(mixer, seconds)`.
Streaming seek prepares up to 4,096 frames from the target position and replaces the ring buffer and resets the consumer cursor only after reading, decoding, and validation succeed; stale `MixBlock`s are invalidated.
Failures preserve the existing PCM, logical file cursor, playback state, fades, and valid preview blocks. The open descriptor stays pinned; seeking never reopens the path.

```xu
actual_frame := track.seek_seconds($&mixer, 0.5) >>>
position := track.position_seconds(&mixer) >>>
duration := track.duration_seconds()
track.restart($&mixer) >>>
```

- Seek range includes EOF, rounding time to the nearest source frame at the source sample rate (round-half-to-even); methods return the actual target source frame. Seeking to EOF on a looping voice normalizes to frame 0.
- Seeking preserves playing/stopped state, pause, bus, pan, and current volume, while canceling pending fades and fade-stop; current volume mid-fade keeps its exact value without re-quantizing to `0.001`.
- Seeking a non-looping voice to EOF stops it immediately; forward seeks do not implicitly start stopped voices. `Mixer.restart_voice` / `MusicStream.restart` restart an existing voice handle from frame 0 while preserving pause and current volume; if volume already faded to zero, restarting keeps zero volume until volume or fade-in is set.
- Streaming `restart` requires the consumer handle to remain valid; if the slot was reused by another voice, it rejects without affecting the new voice. To replay after slot loss, seek first and call `play_stream` or `SceneAudio.play_stream` to establish a new consumer/node binding; `restart` does not restore bindings already cleared by scene `sync`.
- `read_position` is the producer's read-ahead position; `position_seconds` is the mixer's committed source position (including queued output, not what is currently audible at the speaker). Reusing an old consumer slot still retains the source's last committed position.
- Source seeks do not alter shared device queues: already-submitted audio plays in order and the new position takes effect in subsequent mixes. Explicitly calling `pause`/`clear` on the output queue affects all voices on that queue and does not roll back mix progress of other sources.

Run `make demo-audio-seek` or `./build/audio-stream --seconds 5 --seek-frame 12000`
to observe seeking, restarting from the beginning, and subsequent crossfading on the same voice ID. Synchronous seeking is provided for WAV/PCM only; async reading/decoding remains to be implemented.
Do not feed or reset a `MusicStream`-owned source independently; the producer must keep file position and ring buffer synchronized together.

Static, streaming, native device, and file-operation budgets are bounded separately; no new Xu stdlib or C mixing code was introduced here.

## XuScript Scalar Scripting & Dev Hot Reload

`make demo-script` builds the standalone Xu script compiler tool, compiles both sender and receiver scripts, and then launches the game alongside two source file pollers.
While running, edit `speed := 180.0` in [`examples/script_reload/player.xus`](../examples/script_reload/player.xus)
(for example, to `360.0`) and save; character behavior switches at the next fixed-update boundary while preserving position, persistent script fields, and successful callback counts.
Move with A/D or Arrow keys, Space pauses, Esc exits. The top blocks show the module `epoch`, and the bottom bar shows the accumulating callback count.
The bottom-most small square is an independent `MovementIndicator` node driven by the script's `moved` signal; changing speed updates its displacement accordingly.
Its handler lives in [`examples/script_reload/indicator.xus`](../examples/script_reload/indicator.xus);
changing `value * 30.0` to `value * 60.0` hot-swaps receiver logic while preserving accumulated event counts.

```sh
make demo-script

# You can also check/build standalone and run the source watcher in another terminal
make script-tool
./build/xu-nexus-script check examples/script_reload/player.xus examples/script_reload/player.schema.json
./build/xu-nexus-script build examples/script_reload/player.xus examples/script_reload/player.schema.json build/player.xubc
./build/xu-nexus-script build examples/script_reload/indicator.xus examples/script_reload/indicator.schema.json build/indicator.xubc
python3 tools/watch_script.py --tool build/xu-nexus-script \
  --source examples/script_reload/player.xus --schema examples/script_reload/player.schema.json \
  --output build/player.xubc
```

The first profile is `xu-scalar-v1`. The compiler tool directly reuses the SDK's `xu/scanner`, `xu/parser`, and public AST constants,
adding scalar-profile type/scope checking and register instruction generation without duplicating a Xu parser.
Because the SDK frontend exits on syntax errors, source compilation runs in a separate subprocess; the game itself only loads, validates, and interprets compiled artifacts.
Each dev poller checks one source file and one JSON metadata file every 200 ms, reads bounded snapshots, and enforces a 5-second compile timeout.
Compile errors never overwrite existing artifacts; successful builds write a temp file in the same directory and rename atomically. Exiting the integration demo cleans up its pollers and compiler subprocesses.

Scripts use real Xu syntax, for example:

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

`player.schema.json` explicitly declares the profile, module/class, and each field's stable ID, name, `f64` type, and initial value.
In the example, ID 1 is `ticks` and ID 2 is `distance`; `distance` tracks cumulative requested motion while actual collision and node movement are performed by the Xu host.
This release validates metadata using JSON's strict numeric accessors; the planned XUN metadata adapter is not yet implemented.
An optional `signals` array declares signal IDs and names, e.g. `"signals": [{"id": 1, "name": "moved"}]`.
An optional `handlers` array declares handler IDs and names, e.g. `"handlers": [{"id": 1, "name": "on_moved"}]`.
Fields, signals, and handlers occupy separate ID spaces; existing sources without `signals` / `handlers` declarations still compile.

| Aspect | Actual Scope of `xu-scalar-v1` |
| --- | --- |
| Entry Points | One state `struct`; optional `physics_process(delta f64, axis f64) f64`, plus up to 16 schema-declared `handler(value f64) f64` methods; at least one callback required |
| State | `f64` fields only, persisted by stable ID; `bool` is permitted only for locals/condition registers |
| Expressions | `f64` literals, locals, `self.field`, `+ - * /`, unary `-`, floating comparisons, boolean `!`, short-circuit `&&` / `||` |
| Statements | Immutable / `$` mutable locals, explicit `f64`/`bool` local types, assignment / compound assignment, `if`/`else-if`/`else`, `while`, `<<` return |
| Signals | Standalone statement `emit_signal("name", f64_value)`; name must be a string literal declared in the schema; events are deferred to the host after a successful callback |
| Unsupported | `int` / general strings / arrays / dicts / object fields, imports, general function/method calls in script, generics / lifetime annotations, local shadowing, `for`, `break`/`continue`, exception syntax, `void` handlers, coroutines, and script heap/GC |
| Arithmetic Semantics | All `f64` values must be finite with `|x| <= 1e9`; divide-by-zero / out-of-range are VM errors; numeric literals are written as `1.0` with no implicit `int` conversion |
| Host Boundary | Exposes no native handles, engine borrows, or file/network calls; `physics` args `delta` in `0...0.25`, `axis` in `-1...1`, result `|r| <= 1024`; handler args/results obey `<= 1e9` and dispatcher ignores return values |

Each source/metadata file is capped at 16 KiB, 8,192 tokens, 4,096 AST nodes, and 64 nesting levels;
each module allows up to 32 fields, 32 signals, 17 callbacks, 256 combined registers/constants, 2,048 instructions, and 128 KiB compiled artifact size.
Artifacts use the standard `XUSCRIPT-1` header (decoder stays backward-compatible with legacy `XUNEXUS-SCRIPT-1`) and strict JSON register instructions, providing an inspectable portable text format without yet promising a stable release ABI.
Bytecode format version is pinned to 1, including function ranges and stable handler identities; dev intermediate formats are not read. Run `make demo-script` to build the tool, game, and artifacts.
The loader validates format/profile/API, fields, all instructions and operand types/bounds, jumps, reserved words, and source locations without trusting "tool output is always valid".
Function ranges must cover code completely, contiguously, and without overlap; every function ends with `return`, and jumps cannot leave their function's range.
Each callback entry creates fresh temporary register state with only arguments initialized; locals never leak across callbacks.
The VM further checks uninitialized register reads and per-step execution budgets. `NodeScript` defaults to 4,096 instructions per callback; the lower-level VM accepts explicit budgets from `1...100,000`.

Callbacks execute against a field copy and temporary event queue, committing only upon returning cleanly within host result bounds.
Divide-by-zero, scalar overflow, infinite-loop budget exhaustion, or event overflow leave fields, existing events, and successful call counts untouched.
The demo isolates script errors to zero displacement for that frame, prints a single diagnostic, and keeps input/rendering running so you can fix and reload the script.

Reloading is an in-memory swap between synchronous calls: it validates the candidate and full state migration first, then swaps code, state, and `epoch`.
Fields with matching IDs keep their previous values across renames and reordering; new fields take their clean initial values, and removed fields are dropped with their IDs retired.
Retired IDs cannot be reused; rolling back directly to an older schema that reintroduces a retired ID is rejected (no schema rollback adapter yet).
Changing default values of existing fields does not overwrite live values; editing only function bodies round-trips cleanly. Identical artifacts do not increment `epoch`.
Each instance tracks up to 4,096 retired field IDs, 4,096 retired signal IDs, and 4,096 retired handler IDs.
Module/class mismatches, invalid artifacts, or migration failures preserve the existing implementation and state.
Structurally valid code may still hit runtime logic errors, which follow the callback failure policy above without automatic rollback of an already-activated module.

Paused or queued-free nodes skip `physics` callbacks; after freeing, stale node IDs never bind to reused node slots.
`NodeScript` must always be used with the same tree; cross-world `NodeRef`, full lifecycle callbacks, dependency closures, and multi-module update transactions are not yet available.

Low-level `NodeScript` still supports `script.connect(&tree, "moved", target, "on_moved")` followed by
`script.collect_signals(&tree)` at update boundaries to obtain a `SignalDelivery` dispatched explicitly by Xu code per handler.
In that API, `handler` is a routing key dispatched by the caller; `NodeScript.receive_signal` can also invoke a declared handler ID directly.
It never calls into the host or recurses into other scripts from inside the VM.

Callbacks emit at most 32 events per call, instance pending queues hold at most 128 events, and a single `NodeScript` holds at most 32 connections;
exceeding the event cap fails the whole callback, and exceeding the connection cap returns an explicit error.
`collect_signals` drains pending events once, expanding in emission order and then connection-creation order, up to 4,096 deliveries per batch.
Events with no connections are still drained. Re-creating the same signal/target/handler connection returns the existing connection ID; connection IDs are never reused.
`disconnect(id)` returns whether a connection was removed; `prune_connections` eagerly cleans stale connections.
Connection lists are resolved at collection time, so adding or removing connections before collection affects already-committed uncollected events.

Renaming or reordering a signal with the same ID preserves its connections; removing a signal on reload clears its connections and retires its ID so reintroducing it later is rejected.
Events committed prior to reload retain their original `epoch`, callback sequence, ID, and value; they still deliver if connected, or drop if the signal was removed.
Collection prunes queued-free/freed sources and targets, and generation IDs prevent reused node slots from receiving stale events.
Committed events are unaffected by subsequent pausing, and target process modes do not block delivery.
Collected deliveries are a connection snapshot so later disconnects do not revoke that snapshot; if the scene mutates before handling, re-check both endpoints with `delivery.is_live(&tree)`.

`SceneScripts` further owns node scripts and connections and automatically dispatches to script handlers (used by the demo's indicator).
It supports 1–32 script slots, allowing at most one script per node within a manager; attachment IDs carry generations,
so detaching and reattaching a script on the same node yields a new ID. IDs belong only to that manager, and the manager always pairs with one `SceneTree` on one owner thread.

```xu
$scripts := host.new_scene_scripts(8) >>>
source := scripts.attach(&tree, actor, player_program) >>>
receiver := scripts.attach(&tree, indicator, indicator_program) >>>
scripts.connect(&tree, source, "moved", receiver, "on_moved") >>>
scripts.physics_process(&tree, source, delta, axis) >>>
report := scripts.dispatch(&tree, host.DEFAULT_DISPATCH_LIMIT) >>>
```

Handlers use standard Xu method syntax, e.g. `fn (self $&Indicator) on_moved(value f64) f64`.
`SceneScripts.connect` resolves stable signal/handler IDs on both ends so connections survive renames and function reordering on either side;
removing a handler cleans its connections and retires its ID. `reload` supports per-attachment reloading, `DevelopmentFile.poll_scene` in the development package polls files and triggers reloads,
`epoch` / `calls` / `state` inspect individual instances, and `detach` / `prune` handle detachment and node lifetimes.

The manager allows up to 32 connections globally, and each instance holds up to 128 pending events, yielding up to 4,096 deliveries per collection.
Each `dispatch` defaults to 64 in the demo and allows up to 128 attempts; each handler executes up to 4,096 instructions.
Collection proceeds by slot, emission order per source, and connection order; existing queued deliveries drain before new events are collected.
A new batch is collected only when the queue is empty on entry; signals emitted by handlers wait for subsequent `dispatch` calls so the current pass never recurses.
Feedback loops can still continue across frames, so callers should invoke `dispatch` within a budget at fixed-update boundaries; automatic termination of arbitrary event graphs is not guaranteed.

Each callback commits independently: a receiver failure does not roll back a succeeded sender callback, failed deliveries consume one attempt without retry, and remaining deliveries continue.
`DispatchReport` returns `collected`/`attempted`/`delivered`/`rejected`/`dropped`/`remaining`/`deferred_events` and the first error;
the demo displays errors while continuing to render. Pausing does not cancel committed events; queued-free/detached endpoints or deleted handlers drop pending snapshots.
The collected queue is a connection snapshot, so disconnects affect future collections; attachment generation checks block stale messages from reaching newly attached scripts.

Production asset distribution, signing/anti-replay, A/B persistent recovery, source-mapped debuggers, and asset hot swapping remain to be implemented.
`.xus` and metadata are source files; `.xubc`, temp files, tests, and screenshots stay ignored.

Package split: domain-agnostic `#script/bytecode`, `#script/vm`, `#script/compiler`, and `#script/aot` have been promoted into the Xu standard library (with `#script/compiler` and `#script/aot` restricted to the engine `toolchain` layer);
the engine retains `script/abi` (host call ABI constants), `script/host` (scene pause/delete bindings, coroutines, and node signals), `script/development` (dev file-polling reload), and `script/profile` (engine-specific `HostIntrinsic` registry). Bounded file snapshots and atomic publishing are isolated in `internal/file_snapshot`.

## Basic 3D Physics

`github.com/xulang-org/nexus/physics3d` uses +Y up and reuses `foundation/math.Aabb3` and vectors. Callers compute motion on fixed timesteps and write collision results back to characters or nodes. Queries execute on CPU with colliders passed by the caller.

| API | Behavior |
| --- | --- |
| `raycast(origin, direction, distance, &solids)` | Returns the nearest static box within `distance`, along with hit point and normal. Ties pick the earlier box in input order. Origin inside or on a box surface returns zero distance and zero normal; misses set `collider == -1`. |
| `sweep_aabb(body, motion, solid)` | Queries first impact along the full displacement, returning `time` in `0...1`. Detects high-speed tunneling past thin walls while grazing touches pass cleanly. Initial overlap is reported via `started_overlapping`. |
| `move_and_slide(body, motion, &solids)` | Returns final bounding box and actual displacement. On impact, strips the normal component and slides along the contact plane. `on_floor`, `on_wall`, and `on_ceiling` report contacts during the step. Errors if the starting box overlaps a static box. |

Query coordinates are bounded to `±10⁹` per axis, and boxes must have positive extents on all three axes. Multi-box queries accept up to 4,096 colliders via linear scan.

`StaticWorld3D.move_character` provides separate solid and trigger masks, ground probing, and step-up for AABB characters. Trigger queries return indices overlapping at the end of the step.

```sh
make physics3d-test physics3d-gpu-test
make demo-physics3d
```

The interactive demo supports Arrow keys to move, Space to reset, and Esc to exit. Automated tests step 120 frames at 60 Hz checking landing, thin-wall blocking, wall sliding, and ray hits, saving the final Metal frame to `build/physics3d.png`. [Example Source](../examples/physics_3d/main.xu)

### Capsules & Ramps

`capsule_3d(center, radius, half_segment)` constructs an upright capsule with total height `2 * (radius + half_segment)`. Radius must be at least `0.0001`, and `half_segment == 0` represents a sphere. `sweep_capsule_box` and `sweep_capsule_ramp` query first impact along full displacement, returning normalized time, normal, and initial overlap state. Contacts use a `0.000001` world-unit tolerance.

`StaticRamp3D` is a solid triangular prism bounded by an AABB, rising linearly from lowest to highest elevation along `±X` or `±Z` with uniform width along the other horizontal axis. Rise and horizontal run must be at least `0.0001`. Sweeps resolve slope, side, and rounded-corner contacts.

`CapsuleWorld3D.move_capsule` takes separate solid and trigger masks. `min_floor_y` is the cosine of the maximum walkable slope angle in `[0.1, 1]`. Walkable slopes preserve horizontal input while steep slopes block climbing. `floor_ramp` returns the supporting ramp index, or `-1` on box tops or airborne. Before leaving ground, `ground_snap` snaps downward across short distances and is skipped during upward displacement. Static-box step-up verifies headroom, horizontal clearance, and a walkable landing spot. When a single frame cannot clear a rounded-corner landing, it can probe ahead along the input direction up to half the radius without exceeding the configured step height.

A world holds up to 4,096 combined boxes, ramps, and arbitrary triangles. Triggers are AABBs checked for overlap against the actual capsule at the end of movement. `make physics3d-test` covers high-speed thin walls, corner grazing, 4-direction ramps, arbitrary 3D triangle sweeps and mesh walking, ground seams, ascending/descending slopes, steep-slope limits, step-up clearance, jumping off ground, and invalid inputs.

### Arbitrary 3D Triangles & Dynamic Rigid Bodies

`StaticTriangle3D` (`static_triangle_3d` / `transform_triangle_3d`) describes non-degenerate static 3D collision triangles at any orientation, supporting exact Voronoi closest points (`closest_point_triangle`), two-sided raycasts (`raycast_triangles`), and continuous upright capsule/sphere sweeps (`sweep_capsule_triangle`). Arbitrary-angle slopes, walls, and mesh triangles plug into `CapsuleWorld3D.move_capsule` via `new_capsule_mesh_world(boxes, ramps, triangles)` (`floor_triangle` returns the supporting triangle index).

`RigidWorld3D` (`new_rigid_world`) provides pure-CPU translational dynamic and kinematic rigid-body simulation with up to `MAX_RIGID_BODIES = 256` bodies (`dynamic_sphere_3d`, `dynamic_box_3d`, `kinematic_sphere_3d`, `kinematic_box_3d`):
- **Broadphase & CCD**: precomputes bounding boxes for static colliders and automatically runs continuous anti-tunneling sweeps when dynamic body displacement exceeds `0.5×` half-extent (covering thin boxes, ramps, and zero-thickness arbitrary triangles).
- **Narrowphase & Iterative Impulse Solver**: supports sphere-box, sphere-ramp, sphere-triangle, box-box, box-ramp (4-axis SAT), box-triangle (13-axis SAT), and body-body (sphere-sphere, sphere-box, box-box) collisions; uses clamped accumulated impulses, resting contact threshold stabilization, 3D isotropic Coulomb friction cones, and split-impulse position projection (supporting stable multi-box stacking).
- **Sleeping, Waking & Queries**: resting supported bodies sleep automatically and wake along contact islands on external forces, impulses, position edits, or high-speed impacts; supports bidirectional layer-mask filtering, `body_triggers` trigger queries, and unified `raycast_all` across static boxes/ramps/triangles and dynamic rigid bodies. Rotational inertia/angular momentum, joint constraints, and general physics component scene persistence remain to be implemented.

`examples/physics_3d/main.xu` drives both a kinematic player box and a `RigidWorld3D` containing tilted 3D triangle ramps, dynamic spheres, and two-high stacked crates. `make physics3d-test` covers 7-region closest points, walking on rotated triangle ramps, free-fall bounce, elastic and unequal-mass momentum conservation, high/low friction ramps, 300 m/s CCD anti-tunneling, 3-crate stack sleeping and island waking, kinematic pushing, layer-mask isolation, unified raycasts, and invalid-argument rejection.

## Playable 3D Course & Performance Baselines

```sh
make demo-character-course
make character-course-test
make benchmark-course benchmark-webgl
```

Move with Arrow keys, Space to jump, R to restart, Esc to exit. The demo loads static boxes and ramps from `.xuscene` and uses a capsule character, third-person follow camera, and three procedural poses (idle, moving, airborne). The 240-frame Metal automated check climbs the ramp, steps up two ledges, jumps a gap, and reaches the finish while exercising all three poses. Screenshot output goes to `build/character-course.png`. [Course Project](../examples/character_course/project.json)

`benchmark-course` builds the project first and samples the same route. Raw per-frame data is written to `build/nexus-benchmark/frames.csv`. `report.json` records post-warmup pre-finish p50/p95/p99 wall-clock frame times, CPU simulation and encoding times, present wait, time-to-first-frame, draw counts, triangle counts, and macOS/Linux child-process peak RSS. Present wait includes queuing and synchronization; GPU execution timing requires backend timestamps.

`benchmark-webgl` uses Node.js to measure 3D Wasm loading, 3,000 camera updates, and linear memory for WeChat Mini Program and Douyin Mini Game, writing `build/nexus-benchmark/webgl-wasm.json`. This baseline covers local Wasm and frame-packet generation; host GPU, app process memory, and real-device frame times are verified separately.

## XACP (Agent Automation Control)

Nexus natively includes full support for the **Xu Agent Control Protocol (XACP)** at `github.com/xulang-org/nexus/xacp`. External AI agents, automated test suites, or debuggers can connect to a running game over standard XACP/1 TCP framing for high-precision non-intrusive inspection and closed-loop control of scene state.

### Core Supported Operations

| XACP Operation | Capability | Notes |
| --- | --- | --- |
| `xacp.hello` | Handshake & capability negotiation | Strictly checks `ver: !ver 1.0.0`, `XU_XACP_TOKEN` (no token defaults to `PERM_INFO=1`; with token defaults to `15`, and `XU_XACP_ALLOW_RAW=1` enables `31`), plus cross-connection SHA-256 nonce anti-replay |
| `proc.status` | Health probe | Returns process PID and `OPEN` status (`PERM_INFO`) |
| `proc.output` | Log & output pagination | Paginates bounded ring output buffers or `foundation/diagnostics.Logger` streams with strict XUN v0.2.0-dev (`!b64` / quoted) encoding and auto-shrinking pages per frame cap (`PERM_PROCESS`) |
| `ui.tree` | Scene & UI tree serialization | Supports `scope` (`scene`/`ui`/`all`), `node` subtree filtering, `focused_only`, `revision`, valid `!f` floats, and sanitized paths (`PERM_UI_READ`) |
| `ui.input` | Full virtual input injection | Supports keyboard, `pointer_move`/`pointer_down`/`pointer_up`, `scroll`, and modifiers; returns consumed actions and writes to the event ring (`PERM_UI_MUTATE`) |
| `ui.act` | Simulation & control actions | Supports `pause`/`unpause` and UI widget `focus`/`click`/`set_checked`/`set_text`/`set_value` (`PERM_UI_MUTATE`) |
| `ui.record` | Bounded XAR1 recording | Pull-based XAR1 sampling: `events` drains the 128-entry interaction/action ring (falling back to current state when empty), `frames` emits canvas dimensions and frame metadata (`PERM_UI_READ`) |
| `nexus.step` | Frame-by-frame stepping | Advances `N` physics frames while paused, supporting `wait: !b true` to reply after stepping completes (`PERM_UI_MUTATE`) |
| `nexus.state` | Engine metrics snapshot | Queries frame number, `revision`, node count, cursor coordinates; with `poll_full`, includes `FrameProfiler` FPS/timings and log counts (`PERM_INFO`) |
| `nexus.cvar` | Runtime debug console | With `poll_full`, directly runs `CVarRegistry` queries, assignments, and commands (`PERM_UI_MUTATE`) |
| `ui.screenshot` | Render-cycle sync screenshot | Captures before `present()`, supporting `inline_b64` frame-budget checks, sanitized basename `file` mode, and `reject_screenshot` error reporting (`PERM_UI_READ`) |

> Responses strictly follow **XUN v0.2.0-dev** (scalars with newlines, tabs, or binary bytes use the `!b64` tag, decodable on the client via `xacp.decode_scalar`). Sending any other operation before handshake returns `hello_required` and closes the connection.

### Quick Enablement

Launch a demo game or editor with an XACP port exposed:
```sh
# Without a token, only PERM_INFO is granted (allows proc.status / nexus.state)
./build/arena --xacp-tcp

# Set XU_XACP_TOKEN for full UI/input/screenshot/recording control and inspect with xu xacp call
XU_XACP_TOKEN=dev-secret ./build/arena --xacp-port 20000
xu xacp call --token dev-secret 20000 ui.tree 'scope: "all"'
xu xacp call --token dev-secret --save-png /tmp/frame.png 20000 ui.screenshot 'win: !i 1'
```

Integrating in a custom game:
```xu
xacp #"github.com/xulang-org/nexus/xacp"

// 1. Initialize controller (e.g., listening on 19876)
$ctrl := xacp.attach_tcp(19876)

// 2. Poll inside the main game loop (or use ctrl.poll_full to wire Logger/CVar/FrameProfiler)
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
    // ... existing event polling, physics stepping, and rendering ...
    if ctrl.is_open() { _ := ctrl.complete_step_if_done(tree.paused) }
}
```

### Running XACP Regression Tests

```sh
# Run all 18 XACP protocol end-to-end integration suites (including strict XUN v0.2.0-dev round-trip parsing)
make xacp-test
```

## Core Subsystem Enhancements (Spatial Audio 2.0 / Multi-Gamepad / i18n / Perf Budgets / ASM Serialization)

- **3D Spatial Audio 2.0 (`audio/mixer`)**: `spatial.xu` and `mod.xu` implement inverse-square, exponential, and linear attenuation models, Doppler pitch shift, multi-AABB acoustic occlusion ratios, Woodworth spherical-head binaural ITD/ILD, and rear-ear roll-off, backed in the mixer by per-voice floating-point pitch, sample-level binaural delay, and single-pole IIR head-shadow occlusion low-pass filters.
- **Multi-Gamepad Hot-Plug & Input Buffering (`input/gamepad.xu`)**: `GamepadManager` supports 4-slot controller connect/disconnect events, Xbox/PlayStation/Switch/Steam Deck templates synced to `InputMap`, radial deadzones and power-curve shaping, and `InputBuffer` supporting coyote time and fighting-game motion-input sequence matching.
- **Localization (`resources/i18n` + `i18n`)**: supports BCP-47 language tag normalization and fallback chains (e.g., `zh-Hans-CN -> zh-Hans -> zh -> en-US -> en`), RTL detection, singular/plural forms, parameterized template interpolation, JSON/RFC-4180 CSV catalog codecs, and runtime hot-switching.
- **Performance Regression Gates (`timing/budget.xu`) & State Machine Serialization (`animation/skeletal/serialize.xu`)**: provides 4 platform performance budgets (Desktop 60 / Console 120 / Switch Handheld 30 / Mobile 60) with baseline `p95`/`avg` regression checks, plus full JSON codecs for skeletal animation state machines covering 1D/2D blend spaces, transition conditions, events, and Root Motion.

```sh
make spatial-audio-test gamepad-test i18n-test anim-serialize-budget-test
```
