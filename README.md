# Local AI-Controlled 3D Video Pre-Rendering Engine

This project turns a JSON description of a simple 3D scene into an animation and a synchronized set of extra images that later AI video tools can use as structure: depth, surface direction, object masks and edge maps. It runs entirely on the local Mac. There is no cloud rendering, no external AI API, and no manual Blender interaction.

A "render pass" here means one type of image produced from the same frame. For example, the RGB pass is the ordinary color image, and the depth pass records how far each pixel is from the camera.

The working five-second demonstration is already rendered in [`output/demo/`](output/demo/). The preview is [`output/demo/preview.mp4`](output/demo/preview.mp4), and the machine-readable description is [`output/demo/manifest.json`](output/demo/manifest.json).

![Demo frame 30](output/demo/rgb/rgb_0030.png)

## Delivered demonstration

| Item | Result |
|---|---|
| Duration | 5.0 s |
| Resolution | 512 × 288 |
| Frame rate | 12 fps |
| Frames | 60 |
| RGB renderer | Eevee, Blender's fast real-time renderer (Blender 3.6.23) |
| Data renderer | Cycles, Blender's slower physically based renderer, on the CPU |
| Passes | RGB, depth, normals, object index, four object masks, edges |
| Preview video | H.264 MP4 (a common compressed video format), 60 frames, 5.0 s, verified by full decode |
| Render wall time | 31.30 s in Blender, 35.52 s for the whole command |
| Peak Blender memory | 265.0 MiB |
| Test result | 52 passed |

The scene is generated only from [`examples/demo.json`](examples/demo.json). It contains a ground plane, a cube moving left to right, a sphere rotating, a cylinder changing scale, a forward-moving camera, and two simple lights. Blender stores ("bakes") the animation as an explicit transform on every frame, so each pass is reproducible from one timeline.

The output includes:

```text
output/demo/
├── scene.json                  # validated scene snapshot
├── scene.blend                 # baked Blender scene
├── preview.mp4                 # H.264 preview
├── rgb/rgb_0001.png ...        # 60 PNG frames
├── depth/depth_0001.exr ...    # 60 normalized depth frames
├── normals/normal_0001.exr ... # 60 world-space normal frames
├── masks/object_index_0001.exr ...  # raw object-index frames
├── masks/cube/mask_0001.png ...     # one binary mask per object
├── masks/sphere/...
├── masks/cylinder/...
├── masks/ground/...
├── edges/edge_0001.png ...     # 60 Canny edge maps
├── manifest.json               # metadata and verification result
└── logs/                       # Blender, FFmpeg and render reports
```

## Quick start

### Requirements

- Python 3.9 or newer for the orchestrator.
- Blender **3.6.x** with its embedded Python for all 3D work. This project was built and tested with Blender 3.6.23 on Intel macOS.
- FFmpeg and FFprobe, including the `libx264` encoder.
- `pytest` for the automatic tests.

Do **not** install `bpy` with pip. Blender's own Python already contains it. The external Python never imports `bpy`; it only starts Blender in background mode.

### Installation on the tested Mac

Blender 3.6.23 is already installed at:

```text
/Users/albert/Applications/Blender-3.6.23/Blender.app/Contents/MacOS/Blender
```

No administrator password was needed. The official Intel disk image was verified with SHA-256 `910bd19e4d0f87be301df380a4fb03a08b9dcdb2b164dd0cabfb889a8dac03c2`.

To install the same build on another Intel Mac:

```bash
mkdir -p "$HOME/Applications/Blender-3.6.23"
curl -fL -o /tmp/blender-3.6.23-macos-x64.dmg \
  https://download.blender.org/release/Blender3.6/blender-3.6.23-macos-x64.dmg
echo "910bd19e4d0f87be301df380a4fb03a08b9dcdb2b164dd0cabfb889a8dac03c2  /tmp/blender-3.6.23-macos-x64.dmg" \
  | shasum -a 256 -c -
hdiutil attach -nobrowse -readonly /tmp/blender-3.6.23-macos-x64.dmg
ditto "/Volumes/Blender/Blender.app" "$HOME/Applications/Blender-3.6.23/Blender.app"
hdiutil detach "/Volumes/Blender"
xattr -dr com.apple.quarantine "$HOME/Applications/Blender-3.6.23/Blender.app" 2>/dev/null || true
```

FFmpeg is installed with Homebrew in this environment. If it is missing:

```bash
brew install ffmpeg
```

Create the small test environment and install pytest:

```bash
cd /Users/albert/Desktop/CodeWork/ai-3d-renderer
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

The runtime itself uses only the Python standard library, Blender and FFmpeg. `requirements.txt` contains only pytest.

### Check the machine and render

```bash
python3 main.py inspect
python3 main.py validate examples/demo.json
python3 main.py demo --overwrite
```

`--overwrite` replaces this tool's earlier artifacts in the chosen output directory. It preserves unknown files in that directory. Without `--overwrite`, a non-empty output directory is refused.

To use a different Blender 3.6.x executable, set `AI3D_BLENDER_BIN` (or `BLENDER_BIN`) to its full path. To use a different FFmpeg binary, set `AI3D_FFMPEG_BIN` (or `FFMPEG_BIN`). Otherwise the runner checks `PATH` and the search patterns in [`configs/defaults.json`](configs/defaults.json). These environment variables are also documented in the system report.

To render any other scene description:

```bash
python3 main.py render examples/simple_movement.json --output output/simple_movement
```

If the scene file has a relative imported-model path, this command resolves it relative to the scene file first and then relative to the project root.

### Test

```bash
.venv/bin/python -m pytest -q
```

The suite runs unit tests plus two integration checks. One integration test renders a six-frame scene with a custom mesh, an imported OBJ model, an animated camera target, dolly movement, visibility animation and all passes. The other checks the delivered `output/demo/` directory. On this Mac the suite took roughly 15–18 s.

## How it works

```text
scene JSON
   ↓  strict validation, defaults, import-path checks
render plan / job
   ↓  Blender background process
build meshes, materials, lights, camera, baked animation
   ↓
RGB frames (Eevee)  +  depth, normals and masks (Cycles CPU)
   ↓  FFmpeg
edge maps and H.264 preview
   ↓
verify frame counts and resolutions, write manifest
```

The order is deliberately simple. The JSON document is parsed as data. No value from it is passed to `eval`, `exec`, a shell, or a Python expression. The LLM or other source that writes a scene is never given control of Blender; it only supplies JSON. The system does not depend on any particular AI provider.

### Main modules

| Module | Purpose |
|---|---|
| [`main.py`](main.py) | Command-line interface |
| [`orchestrator/validator.py`](orchestrator/validator.py) | Strict scene validation and normalisation |
| [`orchestrator/pipeline.py`](orchestrator/pipeline.py) | Public load → validate → job → render → export interface |
| [`orchestrator/job_manager.py`](orchestrator/job_manager.py) | Job data, output safety and request writing |
| [`orchestrator/blender_runner.py`](orchestrator/blender_runner.py) | Blender discovery and background execution |
| [`scene_engine/planner.py`](scene_engine/planner.py) | Resolves profile, resolution, FPS, frames, paths and pass IDs |
| [`scene_engine/animation.py`](scene_engine/animation.py) | Pure deterministic animation, camera and look-at math |
| [`scene_engine/geometry.py`](scene_engine/geometry.py) | Primitives, custom meshes and imported meshes |
| [`scene_engine/materials.py`](scene_engine/materials.py) | Simple Principled BSDF materials (Blender's standard surface model for solid colors) |
| [`scene_engine/camera.py`](scene_engine/camera.py) | Blender camera and baked camera animation |
| [`scene_engine/lighting.py`](scene_engine/lighting.py) | World background and sun/point/area/spot lights |
| [`blender/render_scene.py`](blender/render_scene.py) | Blender-side entry point |
| [`blender/render_passes.py`](blender/render_passes.py) | RGB, depth, normals and mask rendering |
| [`blender/export.py`](blender/export.py) | `.blend` saving and render metadata |
| [`adapters/generic_video.py`](adapters/generic_video.py) | FFmpeg encoding, edge maps and probing |
| [`orchestrator/verify.py`](orchestrator/verify.py) | Frame, resolution, EXR-header and video checks |

### Deterministic timing

- Frames are numbered from 1.
- Frame 1 is sampled at `t = 0`.
- Frame `n` is sampled at `t = (n - 1) / fps`.
- The number of frames is `round(duration × fps)`.
- The exported clip lasts `frames / fps` seconds.
- Animations use seconds, not Blender frame fractions, in the JSON. All frames are baked from that timeline.

Example: a 5 s clip at 12 fps gives 60 frames. The last frame is at 5 − 1/12 = 4.9167 s.

## Scene JSON reference

The validator rejects unknown fields, duplicate object IDs, missing references and values outside supported ranges. Validation returns a normalised copy; see [`configs/`](configs/) for profiles and defaults.

### Top level

| Field | Required | Meaning |
|---|---|---|
| `version` | no | Must be `"1.0"` if present |
| `metadata` | no | Free-form object for title and notes |
| `scene` | yes | Timing, resolution, world and profile settings |
| `materials` | no | Object-name → material definition |
| `objects` | yes | At least one object |
| `camera` | yes | One camera; a missing camera is an error |
| `lights` | no | Sun, point, area or spot lights |
| `passes` | no | Booleans for `rgb`, `depth`, `normals`, `masks`, `edges` |

### `scene`

| Field | Default | Meaning |
|---|---|---|
| `name` | `"untitled"` | Used for the default output folder |
| `duration` | required | Seconds, greater than 0 |
| `fps` | profile setting | Integer from 1 to 120 |
| `resolution` | profile setting | `{ "width": even, "height": even }` |
| `render_profile` | `"draft"` | `"draft"`, `"reference"` or `"auto"` |
| `engine` | profile setting | Optional `"eevee"` or `"cycles"` override |
| `world` | dark blue-grey | `{ "color": "#rrggbb" or [r,g,b], "strength": number }` |
| `units` | metric, scale 1 | Only `{ "system": "metric", "scale_length": positive }` is supported |
| `coordinate_system` | `"right_handed_z_up"` | Only this system is supported |

Colors in JSON are sRGB. Hex strings and three-component lists in the range 0–1 are accepted. The renderer converts them to linear values for Blender.

### Objects

Every object has a unique `id`, a `type`, and usually a `position`, `rotation` and `scale`.

| Field | Default | Notes |
|---|---|---|
| `position` | `[0,0,0]` | Metres, world coordinates |
| `rotation` | `[0,0,0]` | Degrees, Euler XYZ |
| `scale` | `[1,1,1]` | Positive factors |
| `material` | default grey | Name from `materials`, or an inline material object |
| `visible` | `true` | Base visibility |
| `shading` | `"auto"` | `"auto"`, `"flat"` or `"smooth"` |
| `params` | `{}` | Type-specific geometry |
| `animation` | `[]` | Tracks, described below |

Supported object types and parameters:

| Type | Parameter defaults and notes |
|---|---|
| `cube` | `size: 1.0` |
| `sphere` | `radius: 0.5`, `segments: 32`, `rings: 16` |
| `cylinder` | `radius: 0.5`, `depth: 1.0`, `vertices: 32` |
| `plane` | `size: 10.0` |
| `cone` | `radius1: 0.5`, `radius2: 0.0`, `depth: 1.0`, `vertices: 32` |
| `torus` | `major_radius: 1.0`, `minor_radius: 0.25`, `major_segments: 48`, `minor_segments: 12`; the major radius must be larger |
| `custom_mesh` | `vertices` as `[x,y,z]` points and `faces` as index lists; the data is checked before use |
| `imported_model` | `path`: relative path to an `.obj`, `.fbx`, `.glb`, `.gltf`, `.stl` or `.ply` file |

`"mesh"` is accepted as an alias for `"custom_mesh"`, and `"model"` as an alias for `"imported_model"`. Imported models are flattened to one mesh per object. Absolute paths and `..` are rejected.

Materials use solid values only:

```json
{
  "base_color": "#e6a23c",
  "roughness": 0.55,
  "metallic": 0.0,
  "emission_color": "#000000",
  "emission_strength": 0.0,
  "alpha": 1.0
}
```

### Animation

A track animates one object or camera property:

```json
{
  "property": "location",
  "start": 0.0,
  "end": 5.0,
  "from": [-1.25, 0.0, 0.55],
  "to": [1.25, 0.0, 0.55],
  "easing": "linear"
}
```

Object properties are `location`, `rotation`, `scale` and `visibility`. Camera properties are `location`, `rotation`, `dolly`, `focal_length` and `ortho_scale`.

Supported easings: `linear`, `ease_in`, `ease_out`, `ease_in_out` and `step`. `interpolation` is accepted as a synonym for `easing`.

A track may instead use keyframes:

```json
{
  "property": "location",
  "easing": "ease_in_out",
  "keyframes": [
    {"time": 0.0, "value": [-1.25, 0.0, 0.55]},
    {"time": 2.5, "value": [0.0, 0.0, 0.55]},
    {"time": 5.0, "value": [1.25, 0.0, 0.55]}
  ]
}
```

Rule for several tracks of the same property: tracks are ordered by start time. The latest track whose start has passed supplies the value, and it holds its final value after its end. Values before the first track come from the object's or camera's base value. This allows separate animation sequences without hidden interpolation.

Visibility uses booleans and switches at the end of its segment. It is not a fade or alpha animation.

### Camera

| Field | Default | Meaning |
|---|---|---|
| `type` | required | `"perspective"` or `"orthographic"` |
| `position` | `[0,-6,2]` | World position in metres |
| `rotation` | `[70,0,0]` | Euler XYZ degrees, used when no target is set |
| `focal_length` | `35.0` | Millimetres for a perspective camera; can be animated |
| `ortho_scale` | `10.0` | Width of the orthographic view; can be animated |
| `sensor_width_mm` | `36.0` | Camera sensor width |
| `clip_start` | `0.1` | Near clipping plane |
| `clip_end` | `100.0` | Far clipping plane |
| `target` | none | Point or object target |
| `animation` | `[]` | Camera tracks |

Targets:

```json
{"type": "point", "position": [0, 0, 0.75]}
```

```json
{"type": "object", "object": "cube", "offset": [0, 0, 0.2]}
```

A point target or an object target overrides rotation tracks: the camera is aimed at the target at every frame. An object target follows that object's animated origin. The optional offset is added to the target position. With a target, `dolly` moves the camera forward or backward along the direction to the target. Without a target, dolly follows the camera's local −Z direction.

### Lights

`lights` is a list of objects with `id`, `type`, `position`, `rotation`, `color`, `energy`, `radius`, `size`, `spot_size`, `spot_blend` and `shadow`. Types are `sun`, `point`, `area` and `spot`. If no lights are listed, one default sun is created. Simple solid lights are used; no light textures or IES profiles are supported.

### Passes

All five passes are enabled by default:

```json
"passes": {"rgb": true, "depth": true, "normals": true, "masks": true, "edges": true}
```

The RGB pass is required for preview export. Other passes can be switched off. Masks create one PNG per object plus a raw object-index EXR. Edges are generated from RGB after rendering.

### Minimal example

```json
{
  "version": "1.0",
  "scene": {
    "name": "hello",
    "duration": 2.0,
    "fps": 12,
    "resolution": {"width": 320, "height": 180},
    "render_profile": "draft"
  },
  "materials": {
    "box": {"base_color": "#e6a23c", "roughness": 0.5}
  },
  "objects": [
    {"id": "floor", "type": "plane", "params": {"size": 12}, "position": [0, 0, 0]},
    {
      "id": "box", "type": "cube", "params": {"size": 1},
      "position": [-1, 0, 0.55], "material": "box",
      "animation": [
        {"property": "location", "start": 0, "end": 2,
         "from": [-1, 0, 0.55], "to": [1, 0, 0.55], "easing": "ease_in_out"}
      ]
    }
  ],
  "camera": {
    "type": "perspective", "position": [0, -5.5, 2.4], "focal_length": 35,
    "target": {"type": "point", "position": [0, 0, 0.55]}
  },
  "lights": [{"id": "sun", "type": "sun", "rotation": [50, 0, 30], "energy": 3}]
}
```

More complete scenes are in [`examples/`](examples/):

| File | Demonstrated feature |
|---|---|
| [`demo.json`](examples/demo.json) | Mandatory five-second demonstration |
| [`simple_movement.json`](examples/simple_movement.json) | Linear/eased object movement |
| [`rotating_object.json`](examples/rotating_object.json) | Rotation, orthographic camera, visibility change |
| [`camera_movement.json`](examples/camera_movement.json) | Dolly, object tracking and a moving target |
| [`benchmark_scene.json`](examples/benchmark_scene.json) | One-second scene used for profile benchmarks |

## Rendering passes and data conventions

| Pass | Engine | File | Data |
|---|---|---|---|
| RGB | Eevee | `rgb/rgb_%04d.png` | 8-bit RGB PNG |
| Depth | Cycles CPU | `depth/depth_%04d.exr` | 32-bit float RGB EXR (OpenEXR, a high-precision image format), one normalized value replicated in RGB |
| Normals | Cycles CPU | `normals/normal_%04d.exr` | 16-bit float RGB EXR, world-space normal |
| Object index | Cycles CPU | `masks/object_index_%04d.exr` | 32-bit float EXR, raw `pass_index` |
| Object masks | Cycles CPU | `masks/<id>/mask_%04d.png` | 8-bit RGB PNG, white inside the object |
| Edges | FFmpeg | `edges/edge_%04d.png` | 8-bit grayscale PNG |

### Depth

Depth comes from the actual Cycles Z pass in metres, not from RGB.

```text
normalized_depth = clamp((depth_metres - clip_start) / (clip_end - clip_start), 0, 1)
```

- `clip_start` and `clip_end` are the camera's near and far planes from the scene JSON.
- Background pixels have value 1.0.
- The EXR has float channels. Blender's File Output node for EXR accepts RGB or RGBA, so the grayscale value is repeated in all three channels. The manifest records the format and the formula.
- For the demo, the camera uses 0.1–100.0 m; observed normalized values range from about 0.050 to 1.0, with background at 1.0.

### Normals

Normals come from the actual Cycles Normal pass. They are in **world coordinates** (X, Y, Z, each in −1 to 1), not camera coordinates. For example, the demo's ground plane has normals pointing along world +Z. The manifest records this.

### Object masks

Objects receive a `pass_index` from 1 upward in the order they appear in the scene. The index is saved in the manifest as `object_id_map`. The renderer writes both:

- `masks/object_index_NNNN.exr`: the raw index buffer, useful as a segmentation image.
- `masks/<object_id>/mask_NNNN.png`: a separate binary mask (white inside, black outside) for every object and every frame.

Masks are derived from the actual index pass with Blender ID Mask nodes, not from RGB segmentation.

### Edges

Edge maps are generated after RGB rendering by FFmpeg's `edgedetect` filter in Canny mode (`low=0.1`, `high=0.3`, grayscale). Canny is an edge-detection method that marks places where brightness changes sharply. These are two-dimensional contours, not 3D geometry.

### Synchronization

One Blender scene is built per job. Camera and object transforms are baked for the same frame range. RGB uses Eevee and the geometric passes use Cycles, but both use the same scene, camera, animation and frame numbers. The planner and the verification step check that every enabled pass has exactly the same frame count and resolution. The manifest records per-frame camera samples read back from the Blender scene.

No depth or normal image is fabricated from RGB pixels. If a requested pass is unavailable, the pipeline fails rather than silently substituting data.

### Why Cycles is used for the data passes

In the installed Blender 3.6.23, Eevee rendered RGB, depth and normals in background mode, but its object-index output produced no files. Cycles on the CPU produced the true index pass and all masks reliably. The profiles therefore use:

- Eevee for the RGB pass.
- Cycles CPU for depth, normals, object index and masks.

This is a deliberate compatibility choice, and it is recorded in the manifest. If `scene.engine` is set to `"cycles"`, RGB is rendered by Cycles as well and all passes can be produced in one render.

## Profiles, fallback and performance

Profiles live in [`configs/render_profiles.json`](configs/render_profiles.json).

| Setting | Draft | Reference |
|---|---:|---:|
| Resolution | 512 × 288 | 1280 × 720 |
| FPS | 12 | 24 |
| Eevee TAA samples (extra pixel samples for smoother anti-aliasing) | 8 | 32 |
| Ambient occlusion | off | on |
| Soft shadows | off | on |
| High-bit-depth shadows | off | on |
| Glow / screen-space reflections / motion blur | off | off |
| Cycles geometry-pass samples | 2 | 4 |
| Cycles RGB samples, if selected | 8 | 32 |
| PNG output | 8-bit RGB | 8-bit RGB |
| Depth EXR | 32-bit float | 32-bit float |
| Normal EXR | 16-bit float | 16-bit float |

Resolution and FPS precedence is: values explicitly set in the scene win; otherwise the selected profile supplies them. An explicit scene `engine` overrides the profile engine. `"render_profile": "auto"` selects a profile from RAM using the threshold in [`configs/defaults.json`](configs/defaults.json). On this 8 GiB machine, auto selects Draft. Reference can still be requested explicitly.

Before rendering, the pipeline checks for output conflicts. If rendering fails after it has begun, or times out, it may retry with:

1. The same profile with Cycles as RGB engine (a GPU-compatibility fallback).
2. The Draft profile with Cycles.

Every attempt is recorded in `render.fallback_history` in the manifest. Resolution, FPS and engine changes are never silent. Each attempt has its own Blender log.

Measured performance on this Mac is in [`system_report.md`](system_report.md), with raw numbers in [`output/benchmark/benchmark_report.json`](output/benchmark/benchmark_report.json) and a short table in [`output/benchmark/benchmark.md`](output/benchmark/benchmark.md).

The renderer logs:

- Blender build, save and render time.
- Eevee and Cycles stage time.
- Peak process memory.
- FFmpeg encode and edge-map logs.
- Per-frame camera samples.
- Total external wall time.

## Output layout and manifest

Every successful render writes `manifest.json`. The manifest includes:

- Scene name, source path, render profile, requested profile, engine and fallback history.
- Resolution, FPS, frame count, duration, frame start/end and stage list.
- Camera type, position, rotation, focal length, ortho scale, clipping range, target and animation.
- Per-frame camera samples read back from the rendered scene.
- Object IDs, types and pass indices.
- Pass formats, engines, frame counts, directories and patterns.
- Depth clip range and normalization formula.
- Normal coordinate space.
- Object-mask mapping and mask method.
- Edge algorithm and thresholds.
- Coordinate and timing conventions.
- Render settings and profile snapshot.
- Timing and peak memory.
- Video probe result and decode check.
- Verification results for every rendered sequence.

The manifest is generated after FFmpeg encoding and after all sequences have been checked. If any frame is missing or has the wrong resolution, the pipeline fails and does not write a successful manifest.

The `.blend` file is saved before rendering with the baked animation and a relative RGB output path. The final `.blend` and `scene.json` refer to the same normalized scene; rerendering from JSON is the most portable way to reproduce the outputs.

## Public Python interface

```python
from orchestrator.pipeline import (
    load_scene,
    validate_scene,
    create_render_job,
    render_scene,
    export_outputs,
)

scene = load_scene("examples/simple_movement.json")
validated = validate_scene(scene)
job = create_render_job(validated)
result = render_scene(job)
result = export_outputs(result)
```

`create_render_job` accepts optional `output_dir`, `profile`, `scene_path` and `job_id`. The loaded scene remembers its source file, so relative imported-model paths still resolve when the loaded document is passed through the API. To replace an existing generated output, call `render_scene(job, overwrite=True)`.

The architecture is intentionally independent of any LLM provider. A future natural-language front end should translate text into this JSON shape, run the validator, and call the pipeline. It should not generate Python for this engine to execute.

### CLI

```bash
python3 main.py inspect
python3 main.py validate examples/demo.json
python3 main.py render scene.json --output output/my_scene
python3 main.py demo
python3 main.py benchmark
```

- `render --profile draft|reference` overrides the scene profile.
- `render --overwrite` replaces generated artifacts in the output directory.
- `benchmark --overwrite` refreshes both profile benchmark folders.

## Tests

The automated tests use `pytest`:

```bash
.venv/bin/python -m pytest -q
```

They cover:

- JSON schema validation and default filling.
- Invalid object types, animations, materials, lights and references.
- Missing cameras and invalid camera targets.
- Duplicate IDs and unsafe imported-model paths.
- Frame counts and deterministic timing.
- Object positioning, rotation and scale.
- Linear, eased, step and piecewise keyframe interpolation.
- Multiple animation sequences and visibility changes.
- Camera look-at, object tracking, dolly and focal-length animation.
- Profile selection and automatic profile choice.
- Output-directory safety.
- Blender discovery and version checks.
- A real six-frame end-to-end render with all passes.
- Synchronized frame counts and dimensions.
- EXR header widths, heights and channel types.
- PNG/MP4 output checks and a full video decode.
- Manifest metadata, object IDs and pass mappings.
- The delivered five-second demo and its required output tree.

The integration tests start Blender and FFmpeg; they are not mocked. The checked-in `output/demo/` is required by the demo tests, so render it first if you delete it.

## Known limitations

- **Blender 3.6.x only.** Newer Blender releases use a different Eevee API. The runner rejects unsupported versions instead of failing halfway through a render.
- **Eevee cannot supply the object index.** Depth, normals and masks are rendered by Cycles CPU. RGB uses Eevee. This means two render stages for the default profiles.
- **Cycles uses the CPU.** No CUDA or GPU rendering is assumed or configured. On this Mac, a direct Cycles Metal probe aborted on the Intel GPU, and the NVIDIA GPU was not listed by Cycles. Reference renders are therefore markedly slower than Draft.
- **Motion blur is disabled** in the supplied profiles. The setting exists, but it has not been validated on this machine.
- **Imported models are flattened.** Mesh hierarchies, armatures (skeletons that deform a mesh), imported animations, imported cameras and imported lights are not preserved. The imported geometry is joined into one object. Materials from the file are kept unless the scene supplies one.
- **Solid materials only.** Image textures, UV mapping controls, shader graphs and procedural textures are not part of the scene schema.
- **No depth/normal video.** Data passes are image sequences only; only the RGB pass is encoded to MP4.
- **Euler rotation.** Camera and object rotations use Euler XYZ, three angles applied in a fixed order. Large or unusual rotations can reach gimbal lock, where two axes line up and one degree of freedom is lost.
- **Discrete visibility.** Visibility has hard on/off transitions, not alpha fades.
- **Camera target precedence.** A target overrides rotation tracks; rotation tracks are only used without a target.
- **Mask edges are hard.** Object masks intentionally disable anti-aliasing. Depth and normal images use only a few Cycles samples and are not denoised (averaged with a noise-removal pass).
- **H.264 needs even dimensions.** The validator requires both width and height to be even.
- **Export is H.264 preview quality.** Structural data is in the PNG/EXR sequences, not in the MP4.
- **No audio.**
- **Last frame semantics.** For `N` frames, the last rendered frame is at `(N−1)/fps`, while the clip length is `N/fps`.
- **One camera and one scene.** The schema supports one camera; multi-camera editing and scene transitions are out of scope.

## Related files

- [`system_report.md`](system_report.md): detected hardware, software, Blender choices, pass probes, benchmark results and limits.
- [`output/demo/manifest.json`](output/demo/manifest.json): machine-readable demo metadata.
- [`configs/defaults.json`](configs/defaults.json): default profile, Blender search paths, FFmpeg and depth conventions.
- [`configs/render_profiles.json`](configs/render_profiles.json): Draft and Reference quality presets.
- [`tests/`](tests/): automated tests and fixtures.

