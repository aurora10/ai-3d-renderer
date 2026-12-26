# Render on a Google Colab GPU

This guide covers the single-scene notebook. For multi-shot videos, use the production notebooks described in [`productions.md`](productions.md).

Use the local Mac to create and validate scenes. Push each new scene to GitHub, open one notebook in Google Colab, and let a rented NVIDIA GPU render the final frames. The notebook selects the newest scene changed under `examples/`; no scene path or render setting needs to be edited in Colab.

The helper notebook is [`notebooks/colab_gpu_render.ipynb`](../notebooks/colab_gpu_render.ipynb). The guide here explains the full round trip.

## What runs where

| Step | Local Mac default | Colab notebook |
|---|---|---|
| Colour frames (RGB) | Eevee, Blender's fast real-time renderer, on the CPU | Cycles, Blender's physically based renderer, on the GPU |
| Depth, normals, object masks | Cycles on the CPU | Cycles on the GPU |
| Edge maps | FFmpeg on the CPU | FFmpeg on the CPU |
| MP4 encoding | FFmpeg (libx264) on the CPU | FFmpeg (libx264) on the CPU |
| Orchestration, validation and file writes | Python on the CPU | Python on the CPU |

Three terms matter here:

- **Cycles** is Blender's high-quality renderer. It can use an NVIDIA graphics card through the CUDA or OptiX backend.
- **Eevee** is Blender's faster real-time renderer. It needs a working display/OpenGL context, which a headless Colab runtime does not reliably provide.
- **FFmpeg** is the video tool used for edge detection and H.264 encoding. Those two steps stay on the CPU.

The notebook therefore uses Cycles for RGB as well as the data passes, so the GPU does the expensive image rendering. It does not promise that every stage is on the GPU.

## Prerequisites

- A GitHub repository for this project. The repository configured in this working copy is `https://github.com/aurora10/ai-3d-renderer`, branch `main`.
- The repository must be **public**. The notebook clones it without a GitHub token and never asks for one. Do not commit a token or password.
- A Google account that can run Colab notebooks.
- A Colab runtime with a GPU. A T4 is the default example, but any NVIDIA GPU that Blender's CUDA or OptiX backend sees will work.

Do not upload render outputs or `.venv` to GitHub. The repository's [`.gitignore`](../.gitignore) already excludes `output/`, ZIP files, caches, credentials and notebook checkpoints.

## 1. Push the code to GitHub

From the local project folder:

```bash
cd /Users/albert/Desktop/CodeWork/ai-3d-renderer
git status
git add .
git commit -m "Add Colab GPU rendering workflow"
git push origin main
```

Before the commit, use `git status --short` to confirm that `output/`, `.venv/`, ZIP files and any secrets are absent. If the repository is private, make it public before using this notebook. If you use a fork, edit the fixed `REPO_URL` in the notebook's first code cell.

The notebook needs these files in the pushed branch:

- `main.py` and the `orchestrator/`, `scene_engine/`, `blender/`, `adapters/` and `configs/` folders.
- `blender/probe_devices.py`, which reports the devices Blender can see and tests the same GPU selection code the renderer uses.
- `notebooks/colab_gpu_render.ipynb`.

### Every later scene

The usual workflow is three steps:

```bash
# 1. Create or edit one scene under examples/, for example:
#    examples/scene_2026_12_26.json

# 2. Commit and push that one scene file.
git add examples/scene_2026_12_26.json
git commit -m "Add next render scene"
git push origin main

# 3. Rerun all cells in the Colab notebook.
```

The notebook reads Git history, so you do not update the notebook. A push that changes more than one scene file stops the run with a message; push one scene per commit. If a later push changes only documentation or code, the most recent scene change is still selected.

Scene files belong under `examples/`. The selector ignores JSON outside that folder. Imported-model files should be committed with the scene (normally under `assets/models/`).

## 2. Open the notebook in Colab

Open the notebook directly:

https://colab.research.google.com/github/aurora10/ai-3d-renderer/blob/main/notebooks/colab_gpu_render.ipynb

If you use a fork, replace the owner and repository name in that URL. You can also open Colab, choose **File → Open notebook → GitHub**, and paste the notebook URL.

Then choose **Runtime → Change runtime type → T4 GPU** (or another GPU) and click **Connect**. If the notebook reconnects later, confirm the runtime still has a GPU.

## 3. Automatic scene selection

There is no scene or render form. The fixed settings are:

| Setting | Value |
|---|---|
| Repository | `https://github.com/aurora10/ai-3d-renderer.git` |
| Branch | `main` |
| Render profile | `reference` |
| Cycles device | `auto` |
| Output folder | `output/colab_runs/<scene file stem>` |
| ZIP | always created |

The notebook runs `python3 main.py latest-scene` after cloning. That command uses Git history to find the most recent commit that added or edited a scene JSON under `examples/`. It then prints the selected path, commit, and commit subject.

If a commit adds one scene and edits an older scene, the newly added scene is selected. If it changes multiple scenes in an unavoidable way, such as adding two new scenes at once, the notebook stops before rendering. To fix that, put each scene in its own commit.

## 4. Run the notebook

Run the cells from top to bottom. The notebook does the following:

1. Clones the repository with full history, or unshallows/fetches an existing checkout and pulls it.
2. Selects the latest scene change automatically.
3. Runs `nvidia-smi` to list the NVIDIA GPU.
4. Installs FFmpeg, the small Blender runtime libraries, and the project's `requirements.txt`.
5. Downloads the official Blender **3.6.23** Linux x64 archive, checks its SHA-256 digest, and extracts it under `/content`.
6. Runs `blender/probe_devices.py` to list the CUDA and OptiX devices Blender can see and to test the same GPU selection code the renderer uses.
7. Runs the existing `main.py validate` command.
8. Runs the existing `main.py render` command with `--engine cycles --cycles-device auto --profile reference` and shows its output as it is produced.
9. Prints the actual device recorded by Blender, shows the manifest summary and displays an inline preview.
10. Creates a ZIP of the output folder and asks Colab to download it.

At the probe, the notebook prints the GPU Blender can see and a preflight device-selection test. After the render it prints the actual device recorded by Blender. Those messages include the requested device, the actual device, the backend and any CPU fallback reason. The final message is the authoritative result.

If `nvidia-smi` shows a GPU but Blender cannot use it, the notebook still finishes. Cycles reports the requested and actual device in `manifest.json` under `render.cycles_device`. When the requested device is not available, `render.gpu_fallback` is `true` and the reason is recorded.

If a GPU-capable render fails, the project's own retry path first tries Cycles on CPU. The notebook can make one more CPU attempt. The failure and fallback attempts are printed in the notebook output and recorded in the manifest.

## 5. Download and keep the result

The ZIP is written to `/content/ai3d_zips/`. The notebook asks the browser to download it. If no download starts, open the **Files** pane at the left of Colab and download the ZIP there.

The archive contains the whole selected output folder, including:

- `preview.mp4`
- `rgb/`, `depth/`, `normals/`, and `edges/`
- `masks/` and the raw object-index frames
- `scene.json`, `scene.blend`, `manifest.json`, and `logs/`

Unzip it locally:

```bash
mkdir -p "$HOME/Desktop/colab_render"
unzip /path/to/<scene_stem>_YYYYMMDDTHHMMSSZ.zip -d "$HOME/Desktop/colab_render"
```

Colab storage is temporary. Download the ZIP before the runtime is reset or disconnected.

## Testing status

- The local test suite (89 tests) passes on this Mac. It includes the single-scene tests above plus production-manifest validation, two-shot rendering, preview shot reuse, video assembly, latest-production selection, production notebook checks, the reusable asset catalog, story-plan generation, image textures, environment images, rigged-character import and the preflight device probes.
- The Linux setup was exercised in a Debian 13 container (not Colab itself): FFmpeg, the Blender 3.6.23 Linux download, its SHA-256 check, Blender startup, the device probe and selection test, validation, and a full six-frame render with CPU fallback. That run has no NVIDIA device.
- All 13 notebook cells were executed end to end in that container against a local `file://` Git repository with a two-commit history. The latest commit added one test scene. The notebook selected that scene with no edited settings, installed Blender, rendered it, displayed the new preflight and actual GPU status messages, the summary and the ZIP with no error outputs. The CPU-only test correctly reported the CPU fallback both before and after rendering.
- **Not yet tested:** an actual CUDA/OptiX render on a T4 or other NVIDIA GPU, and full notebook execution inside the real Colab interface (as opposed to the Debian container). Those require a GPU-enabled Colab runtime. The first real run should be checked against the manifest device fields above. The GitHub clone URL itself needs the pushed repository; the configured remote is `https://github.com/aurora10/ai-3d-renderer.git`.

## Limits and things that stay on the CPU

- **Eevee is not used in Colab.** The notebook uses Cycles so that RGB images use the GPU and because Eevee needs a display/OpenGL context that is not reliable in a headless Colab session. The local Mac workflow still uses Eevee by default.
- **The local default is still CPU.** Both supplied profiles still request `cycles.device = "cpu"`, and the default CLI commands are unchanged. GPU rendering is opt-in through `--cycles-device auto` (or `cuda`/`optix`) and `--engine cycles`.
- **FFmpeg stays on the CPU.** Edge detection and H.264 encoding use FFmpeg's CPU filters and the `libx264` encoder. The GPU does not accelerate these steps in this workflow.
- **Blender still needs some CPU.** Scene creation, Python orchestration, probes, file writes and Blender startup run on the CPU.
- **Apple Metal is not enabled.** The local Mac continues to use CPU for Cycles. The Metal probe on the tested Intel Mac aborted, so the project does not select Metal. `auto` looks for NVIDIA CUDA/OptiX devices, then falls back to CPU.
- **No GPU hardware was available on the authoring Mac.** The CPU fallback and the notebook's structure were tested locally. The actual T4/CUDA render path has to be exercised by the first Colab run with a GPU runtime.
- **Colab sessions are temporary.** The GPU type, runtime lifetime and network speed are controlled by Colab. Large scenes or the detailed car model can take several minutes.
- **The repository must be public.** Private cloning would need a credential flow. This workflow deliberately avoids storing GitHub tokens, so private repositories are not supported by the supplied notebook.
- **Generated outputs are not stored in Git.** The `.gitignore` covers `output/`, ZIPs, caches and secrets. Download the ZIP if you want to keep or share the result.

## What to check after a Colab render

In the manifest:

- `render.cycles_device.requested` is `auto`.
- `render.cycles_device.actual` is `GPU` or `CPU`.
- `render.cycles_device.backend` is `CUDA`, `OPTIX`, or `CPU`.
- `render.cycles_device.gpu_names` lists the selected GPU(s).
- `render.gpu_fallback` is `true` if CPU was used after a GPU request.
- `render.cycles_device.reason` explains a fallback.

The notebook prints this same information before and after the render. If those fields show GPU, the render used the NVIDIA card. If they show CPU, read the reason and the notebook's preflight output. A missing GPU runtime, an unavailable CUDA/OptiX build, or a driver problem will produce the CPU fallback.

## Troubleshooting

| Symptom | Check |
|---|---|
| The clone cell fails | Is the repository public, is the branch pushed, and does `REPO_URL` point to it? The notebook refuses to prompt for credentials. |
| `nvidia-smi` reports no GPU | Change the Colab runtime type to GPU and reconnect. A CPU runtime can still render with the fallback. |
| Blender sees no CUDA/OptiX device | Check the probe output above the render. The manifest's `render.cycles_device.reason` says why Cycles used CPU. Reconnect a GPU runtime if needed. |
| The Colab GPU graph looks flat | Use the notebook's `GPU status before render` and `GPU status after render` messages. They come from Blender's own device report. The Colab graph is separate. |
| The notebook says no scene was found | Add a scene `.json` under `examples/`, commit it, and push it. Files outside `examples/` are not considered. |
| The notebook says more than one scene changed | The newest scene-changing commit contains several scene files. Push each scene in its own commit. |
| The notebook picked the wrong scene | The selected scene is the one changed in the most recent scene-changing commit. Push the scene you want in a newer commit. |
| A failed render takes a long time | The project's own fallback chain may retry with CPU and the Draft profile. Inspect the console and `render.fallback_history`. |
| Eevee would be faster locally | Keep local rendering for Eevee. In Colab the notebook uses Cycles for RGB, which is what makes the GPU path possible. |
| The ZIP is missing | Check the last notebook cell's output. The archive is in `/content/ai3d_zips/` and can also be downloaded from the Colab Files pane. |
| The Colab VM disconnected | A running cell and its files may be lost. Rerun the notebook and let it render again; no state is kept on the local Mac. |
