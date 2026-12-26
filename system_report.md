# System and performance report

Inspection and benchmark date: 2026-12-22 (local time, Europe/Paris).

This report records the hardware and software found on the Mac, the Blender version chosen, how render passes behaved, and measurements from the working demonstration and both render profiles. The measurements were made locally without a cloud service or a system-wide installation. The opt-in Colab GPU workflow was added later and is described under [GPU and Colab support](#gpu-and-colab-support).

## Machine

| Item | Detected value |
|---|---|
| Model identifier | MacBookPro10,1 |
| Machine type | Intel x86_64 notebook |
| CPU | Intel Core i7-3720QM at 2.60 GHz |
| CPU cores | 4 physical, 8 logical with hyper-threading |
| Installed memory | 8 GiB |
| macOS | 14.6.1, build 23G93 |
| Display | Built-in Retina, 2880 × 1800 |
| Free disk at first inspection | 181 GiB of 466 GiB |
| GPU 1 | Intel HD Graphics 4000, up to 1536 MB shared memory, Metal 2 |
| GPU 2 | NVIDIA GeForce GT 650M, 1 GB VRAM, Metal 2 |
| Graphics switching | Supported |
| NVIDIA CUDA | Not used or configured |

The GPU is shared between integrated and discrete graphics. Blender prints two Metal capability warnings at startup ("Device does not support barycentrics coordinates" and "Device does not support metal 2.2 or higher"). Eevee nevertheless rendered RGB frames in background mode throughout this project. No NVIDIA-specific acceleration is required.

Because this is an older Intel Mac with 8 GiB of memory, the safe rendering plan is to keep RGB rendering light, use the CPU for the extra geometric passes, and ignore GPU-only features.

## Software found

| Software | Version and location |
|---|---|
| Python (orchestrator) | 3.9.6, `/usr/bin/python3` |
| Blender embedded Python | 3.10.13 |
| FFmpeg | 7.0.2, `/usr/local/bin/ffmpeg` |
| FFprobe | 7.0.2, `/usr/local/bin/ffprobe` |
| Homebrew | 4.6.17, `/usr/local` |
| Blender (initial state) | Not installed |
| Blender (installed) | 3.6.23, user-level application |
| pytest | 8.4.2, project `.venv` |

The FFmpeg build includes `libx264`, Apple VideoToolbox, and the other libraries listed by `ffmpeg -version`. The preview export uses `libx264` on the CPU, not a hardware encoder.

No system admin rights were used. Blender was downloaded from the official Blender 3.6 release directory and installed with `ditto` into:

```text
/Users/albert/Applications/Blender-3.6.23/Blender.app/Contents/MacOS/Blender
```

SHA-256 verification:

```text
910bd19e4d0f87be301df380a4fb03a08b9dcdb2b164dd0cabfb889a8dac03c2  blender-3.6.23-macos-x64.dmg
```

The installed application is 759 MiB. Its reported build date is 2025-06-17.

## Why Blender 3.6 LTS

Blender 3.6.23 was selected because:

- It is the last long-term-support line with the classic Eevee renderer. The scripts use that Eevee API.
- It still ships an official Intel macOS build.
- It starts and renders in background mode on macOS 14.6.1 on this older Intel Mac.
- Its embedded Python confirms the separation the project needs: `bpy` is available only inside Blender, not as a pip package.
- Newer Blender 4.x versions replaced classic Eevee with a new engine and changed relevant settings. They are deliberately rejected by the current runner rather than failing partway through a render.

The code support range is configured in `configs/defaults.json` as Blender 3.6.x. The runner reports an error for versions outside that range.

## Rendering configuration

| Step | Tool | Reason |
|---|---|---|
| Build scene and bind lights/materials | Blender 3.6.23, embedded Python | All 3D work stays inside Blender |
| RGB pass | Eevee by default | Fast, light, and verified on this machine; Cycles can be selected |
| Depth, normals, object index, masks | Cycles, CPU by default | Eevee did not emit a usable object-index pass; Cycles does; CUDA/OptiX is opt-in |
| Depth normalization and index masks | Blender compositor nodes | Use real pass outputs, not RGB-derived estimates |
| Edge maps | FFmpeg `edgedetect` (Canny mode) | A standard local image operation on RGB frames |
| Preview video | FFmpeg with `libx264` | H.264 MP4 preview |
| Output checks and metadata | External Python | Validation, EXR header checks, file counts, manifest |

The render profiles are in `configs/render_profiles.json`:

- **Draft:** 512 × 288, 12 fps, Eevee with 8 TAA samples, shadows with low bit depth, ambient occlusion off, soft shadows off, no expensive effects. Geometric passes use 2 Cycles samples.
- **Reference:** 1280 × 720, 24 fps, Eevee with 32 TAA samples, ambient occlusion on, soft shadows on, high-bit-depth shadows on. Geometric passes use 4 Cycles samples.

TAA means temporal anti-aliasing; it takes several samples per pixel to smooth edges. A Cycles sample count of 2 or 4 here is only enough to smooth the boundaries of geometric data, not to produce polished RGB renders.

The local profiles use Cycles on the CPU. GPU rendering is opt-in through the project's engine and device options. The pipeline records the requested device, actual device and any fallback.

## Blender pass probe

A small 160 × 90 test scene was rendered to check each pass before the demo. This probe measured local CPU behavior before GPU support was added; the local defaults are still CPU.

| Pass | Eevee 3.6.23 | Cycles CPU | Final local implementation |
|---|---|---|---|
| RGB | Works | Works | Eevee |
| Depth | Works | Works | Cycles CPU |
| Normals | Works | Works | Cycles CPU |
| Object index | No index images produced in background mode | Works | Cycles CPU |
| Per-object masks | Not available without index | Works | Cycles CPU ID Mask nodes |

Measured behavior:

- **Depth units:** the raw Cycles depth pass is in metres. A cube 4.5 m in front of the camera produced raw depth 4.5. The background is a very large value before clamping.
- **Depth normalization:** the compositor maps `clip_start..clip_end` to `0..1` and clamps. The saved formula is `clamp((depth_m - clip_start) / (clip_end - clip_start), 0, 1)`. Background becomes 1.0.
- **Normals:** the normal pass is in world coordinates. For a cube front face pointing along world −Y, the measured value was `(0, −1, 0)`, not a camera-space `(0, 0, 1)`. The final files store world-space normals.
- **Object index:** Cycles produced raw index values (for example 2 for the cube and 1 for the ground). ID Mask nodes produced separate white-inside masks.
- **Speed probe:** two 160 × 90 Cycles frames with 4 samples and all passes took 0.23 s. This was only a feasibility check; the larger demo and benchmark measurements below are more useful.

The old Eevee engine did render RGB, so it remains the default RGB engine. Its lack of object-index output is the reason the structural passes moved to Cycles on the CPU.

### Metal check

Because both GPUs report Metal 2 support, Metal was checked directly instead of being dismissed from the hardware list:

- Blender's Cycles device list offers only two devices: the CPU and the Intel HD Graphics 4000 as a `METAL` device. The NVIDIA GeForce GT 650M is not exposed as a Cycles Metal device.
- A direct Cycles Metal test at 512 × 288, two samples, with depth, normals and a mask, aborted the Blender process with signal 6 (shell exit code 134) before writing any image.
- The Mac's startup messages already said the device lacks barycentrics coordinates and Metal 2.2.

As a result, the local profiles deliberately request CPU rendering for the geometric passes. That is slower, but it is the configuration that actually completes on this machine. Eevee's viewport rendering still works for RGB. No CUDA stack is present on this Mac. The optional Colab workflow requests CUDA/OptiX and records whether it actually received a GPU.

## Delivered five-second demo

Scene: `examples/demo.json`. Output: `output/demo/`.

| Metric | Value |
|---|---|
| Render profile | Draft |
| Resolution | 512 × 288 |
| FPS | 12 |
| Frame count | 60 |
| Duration | 5.0 s |
| RGB engine | Eevee 3.6.23 |
| Data-pass engine | Cycles 3.6.23, CPU |
| Blender render time | 28.71 s |
| Blender wall time, including startup/save | 31.30 s |
| Eevee RGB stage | 9.49 s |
| Cycles geometric-pass stage | 19.22 s |
| Total command wall time | 35.52 s |
| Peak Blender memory | 265.0 MiB |
| Output directory size | about 18 MiB |

All pass sequences contain 60 frames at 512 × 288. Verified counts:

```text
RGB 60, depth 60, normals 60, edges 60
masks/ground 60, masks/cube 60, masks/sphere 60, masks/cylinder 60
object-index EXR 60
```

The manifest records 60 per-frame camera samples, read back from the rendered Blender scene. The camera starts at `[0, -7.2, 2.8]` and ends near `[0, -6.0, 2.3]`, moving toward its fixed point target. The render included the sphere's rotation, the cube's linear movement, and the cylinder's eased scale.

Data checks on frame 1:

- Depth channel range: 0.0499 to 1.0. The far background is exactly 1.0.
- Depth EXR channels: three float channels, with the same normalized value repeated in each channel.
- Normal EXR channels: half-float values in the range about −1 to 1. World-space ground normals point along +Z.
- Object-index EXR: values 0 to 4. The four objects are mapped to 1–4 in the manifest.
- Edge maps: grayscale Canny output generated from the RGB frames.

The MP4 was probed and fully decoded:

```text
codec_name=h264
width=512
height=288
pix_fmt=yuv420p
avg_frame_rate=12/1
duration=5.000000
nb_read_frames=60
```

## Profile benchmark

The benchmark uses `examples/benchmark_scene.json`: one second, four objects, all passes, edge maps, MP4 encode, checks and manifest. It was run with:

```bash
python3 main.py benchmark --overwrite
```

| Profile | Resolution | FPS | Frames | Eevee RGB (s) | Cycles data (s) | Blender render (s) | Full pipeline (s) | Peak RSS | Output |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Draft | 512 × 288 | 12 | 12 | 5.12 | 5.13 | 10.26 | 16.87 | 265.5 MiB | 3.8 MiB |
| Reference | 1280 × 720 | 24 | 24 | 34.84 | 92.75 | 127.59 | 135.18 | 377.0 MiB | 34.7 MiB |

The benchmark outputs are in `output/benchmark/draft/` and `output/benchmark/reference/`. Raw numbers are in `output/benchmark/benchmark_report.json`, with a short table in `output/benchmark/benchmark.md`. These are generated files and are not stored in Git.

Observations:

- The benchmark time includes fixed startup and file-writing costs. The 60-frame demo is more efficient per frame than the short draft benchmark.
- On this machine, Eevee RGB is much faster than the Cycles data passes at Reference resolution. Reference frames cost roughly 5.63 s each in the benchmark, so a full 5-second Reference render would take about 10–11 minutes. Draft is the practical default for iteration.
- Peak memory remained below 400 MiB. The main pressure is CPU time, not memory.
- A Draft render at the demonstration settings completed comfortably in about half a minute.

Automatic profile selection uses 16 GiB as the RAM threshold. This 8 GiB machine therefore selects Draft when the scene says `"render_profile": "auto"`. Reference can still be selected explicitly with `--profile reference`.

If a render fails after it starts or exceeds the configured timeout, the pipeline can retry with CPU on a failed GPU request, then Cycles, then the Draft profile. The manifest records every attempt, the effective resolution, FPS and engine, and the requested and actual Cycles device. It never silently changes those settings.

## Tests run

```text
.venv/bin/python -m pytest -q
89 passed in 88.22s
```

The tests include:

- Schema validation, defaults, invalid objects, invalid animations, missing cameras and unsafe import paths.
- Animation timing, keyframes, easing, object placement, multiple sequences, visibility, camera targeting, dolly and orthographic cameras.
- Planner and profile selection, Cycles device planning, fallback ordering and output-directory safety.
- Validation and profile-based planning for the 13-second monkey story, including its generated model files.
- Scene and production selection from the newest relevant Git commit, including fallback and ambiguity checks.
- Production manifest validation, ordered per-shot rendering, video assembly and production output manifests.
- Reusable asset catalog validation, filtering, path safety and CLI search.
- Story-plan validation, catalog asset resolution, environment and lighting presets, action expansion and production generation.
- Image-texture path safety, material validation, environment-image validation, texture nodes, refraction inputs and a real textured Cycles render.
- The Blender device probe and its preflight Cycles device-selection result.
- Blender discovery and version validation.
- A real six-frame, 128 × 72 render with a custom mesh, an imported OBJ model, all passes, a moving camera target, dolly movement and a visibility change.
- A real six-frame Cycles render with `cycles_device=auto`, checking the requested/actual device and CPU fallback metadata. On this Mac it selected CPU.
- A real two-shot production render, checking per-shot outputs, the joined preview and the production manifest.
- A real rigged-character render, then a Blender inspection of the saved scene for skeleton, clip selection, looping, root motion, visibility and character mask.
- Sequence counts, dimensions, EXR channel types, manifest contents, H.264 encoding and a full video decode.
- The 60-frame demo output tree when generated locally.
- Notebook structure, code-cell compilation, automatic scene and production selection, fixed settings, production notebook checks and absence of embedded credentials.

The integration tests start the real Blender and FFmpeg programs. They are not mocks or precomputed fixtures.

## GPU and Colab support

The local default remains Eevee for RGB and Cycles on the CPU for the data passes. Cycles device support is opt-in:

- `--engine cycles` makes Cycles render RGB as well as the data passes.
- `--cycles-device auto|cpu|cuda|optix` selects the device. `auto` tries CUDA, then OptiX, then CPU.
- The same options are available through `create_render_job(engine=..., cycles_device=...)` and the Colab notebook.
- The requested device, actual device, GPU name(s), backend and fallback reason are stored in `render.cycles_device` in the manifest. The GUI and CLI print the actual device.
- A failed GPU run can retry the same profile on the CPU before the existing engine and profile fallbacks.

On this Mac, a direct test of `--cycles-device auto` completed and reported `actual: CPU`, `fallback: true`. The Blender probe exposed only the Metal device for the integrated Intel GPU, which this project does not select. There is no CUDA/OptiX-capable Blender device here, so the actual NVIDIA render path was not executed; that must be checked in the first Colab GPU run.

The Colab notebook (`notebooks/colab_gpu_render.ipynb`) clones the GitHub repository with full history, installs Blender 3.6.23 for Linux after checking its SHA-256, probes CUDA/OptiX, runs the existing validation and rendering commands, shows a summary, and offers a ZIP download. It automatically selects the scene changed by the newest scene-changing commit under `examples/` and uses a fixed `reference` profile. There are no per-render scene, output or profile fields. The notebook uses Cycles for RGB because Eevee needs a display/OpenGL context that headless Colab does not reliably provide. FFmpeg edge detection and H.264 encoding remain on the CPU. The repository must be public; no GitHub token is stored or requested.

The single-scene notebook prints the GPU Blender can see, a preflight device-selection result and the actual device recorded after the render. The probe preflight is covered by a Blender integration test. The notebook's other code cells are compile-checked, and the scene-selection logic has Git-repository tests. The Blender Linux install, checksum check, device probe and CPU fallback render were also run in a Debian 13 container (not Colab itself). All 13 single-scene notebook cells were executed there against a local two-commit Git repository; the latest commit added one scene, the notebook selected it without edited settings, installed Blender, rendered the test scene, printed both the preflight and actual CPU fallback status, and created the ZIP with no error outputs. Two additional production notebooks were run end to end against a committed two-shot test production. The preview notebook produced its fixed 512 x 288, 12 fps preview; the final notebook produced its fixed 1280 x 720, 24 fps result; both assembled the shot videos and created their ZIPs. They were not executed inside the real Colab UI, and no NVIDIA GPU was available to test a CUDA/OptiX render. Those are the remaining validation gaps.

## Reproduce the measurements

```bash
cd /Users/albert/Desktop/CodeWork/ai-3d-renderer
python3 main.py inspect
python3 main.py demo --overwrite
python3 main.py benchmark --overwrite
.venv/bin/python -m pytest -q
```

The `.venv` was created only for pytest and its dependencies. Runtime rendering depends on the system Python, the installed Blender application and the installed FFmpeg executables.

## Known constraints on this machine

- Local profiles request Cycles on the CPU. Reference resolution is several times slower than Draft unless the render is moved to a GPU runtime.
- The NVIDIA GPU on this Mac is not used for CUDA rendering, and no CUDA stack was installed.
- Cycles Metal is exposed only for the Intel HD Graphics 4000 here and aborted during a direct probe. The NVIDIA GPU is not in Cycles' Metal device list.
- There is no CUDA/OptiX-capable Blender device on this Mac. The actual T4/CUDA path is not tested here; the CPU fallback is.
- Eevee cannot produce the object-index pass here, so the structural passes need the second Cycles stage on local CPU profiles.
- Blender's startup Metal warnings are visible in the logs. Rendering succeeded; the warnings were not treated as harmless for features that were not tested.
- Motion blur is off in both profiles and has not been validated.
- The project is tested with Blender 3.6.x only. Newer major versions are rejected by the runner.

The functional design and the remaining limitations are documented in [`README.md`](README.md).
