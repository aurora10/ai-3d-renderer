# Multi-shot productions

The renderer still renders one scene at a time. A **production** is the layer above it: a short manifest that lists shots in playback order. Each shot is an ordinary scene JSON file. A runner renders every shot with the existing engine, keeps the shot outputs separate, and joins the shot preview videos into one final preview.

This first production layer adds no vehicle, character, environment or licence fields. The content lives in the shot scenes and their assets, so the same code can render a car, a character, an interior or a landscape.

## What the production file contains

```text
productions/<slug>/
  production.json
  shots/
    shot_01.json
    shot_02.json
```

`production.json` lists the shots in order:

```json
{
  "version": "1.0",
  "metadata": {
    "title": "Production title",
    "description": "What this video is."
  },
  "shots": [
    {"id": "shot_01", "title": "Establishing shot", "scene": "shots/shot_01.json"},
    {"id": "shot_02", "title": "Close shot", "scene": "shots/shot_02.json"}
  ]
}
```

Shot IDs are unique. Shot scene paths are relative to the production directory, stay inside that directory and must point to existing `.json` files. A shot scene is a normal scene that follows the existing scene format.

A production shot must not set `fps`, `resolution`, `render_profile` or `engine`. The production mode supplies those fixed settings. The version and metadata fields are descriptive only.

## The two fixed modes

A production runs in one of two fixed modes:

| Mode | Profile | Engine | Device | Output size and frame rate |
|---|---|---|---|---|
| `preview` | `draft` | Cycles | Auto: CUDA, then OptiX, then CPU | 512 × 288 at 12 fps |
| `final` | `reference` | Cycles | Auto: CUDA, then OptiX, then CPU | 1280 × 720 at 24 fps |

Preview is the quick review print. Final uses the same reference settings as the final single-scene notebook. The final render settings themselves are unchanged.

Every shot in a production must produce the same resolution and frame rate. The runner stops before rendering if the planned shots differ. The fixed modes reject scene-level FPS, resolution, profile and engine overrides so a production cannot silently mix settings.

## Commands

Validate every production entry and every shot scene without rendering:

```bash
.venv/bin/python main.py validate-production productions/<slug>/production.json --mode preview
.venv/bin/python main.py validate-production productions/<slug>/production.json --mode final
```

Render a quick preview, reusing unchanged shots:

```bash
.venv/bin/python main.py render-production productions/<slug>/production.json --mode preview --reuse-shots
```

Render the final version from scratch:

```bash
.venv/bin/python main.py render-production productions/<slug>/production.json --mode final --overwrite
```

`--reuse-shots` and `--overwrite` cannot be combined. Use `--overwrite` when you want every shot rendered again.

Find the production changed by the newest production-changing Git commit:

```bash
.venv/bin/python main.py latest-production
```

The Git selector groups changed JSON files by the directory below `productions/`. A commit that changes one production can change its manifest, one of its shots or several shots. A commit that changes more than one production is rejected. Push one production per commit.

## Outputs

By default the runner writes to:

```text
output/productions/<slug>/<mode>/
  preview.mp4
  production_manifest.json
  shots/
    shot_01/
      preview.mp4
      manifest.json
      rgb/
      depth/
      normals/
      masks/
      edges/
      ...
    shot_02/
      ...
```

- `preview.mp4` is the assembled video. It is a hard cut between the shots.
- `shots/<shot-id>/` is the full existing render output for that shot, including every enabled pass and its own manifest.
- `production_manifest.json` lists the shot order, per-shot frame counts, durations, output locations, GPU/CPU result and the assembled video information.
- The preview mode applies to every shot in the run. The final mode applies to every shot in the run.
- The same output is never silently replaced. Use `--overwrite` to replace every shot, or `--reuse-shots` to keep shots whose inputs are unchanged. Reuse requires an output folder marked by a previous production run.

The `preview` and `final` output directories are separate, so producing a quick preview does not destroy the final render.

## Preview revision

`--reuse-shots` keeps a finished shot video and its full output when the shot's revision fingerprint still matches. It rerenders only changed shots, then joins the complete shot list again. The preview notebook uses this mode by default; the final notebook keeps a full render.

Each shot folder contains `revision.json`. The fingerprint covers:

- the shot scene file;
- referenced imported model files;
- referenced image maps and the world image;
- glTF buffers and images and OBJ/MTL sidecar files;
- the fixed production mode, render plan, resolution, frame rate, passes and camera;
- the renderer code and the fixed profile/defaults files.

It uses file contents, not modification times. A change to any covered input invalidates that shot. A change to a model, texture or renderer file can affect several shots and invalidates each affected shot. An unchanged run skips Blender completely for reused shots and still runs FFmpeg to join the shot videos.

The production manifest records `revision.enabled`, `revision.reused_shots`, `revision.rendered_shots`, the renderer code hash and one `reused` flag plus fingerprint per shot. Old shot folders that are no longer in the production are removed after a successful run. The cache lives in the local output folder and is not committed. A fresh Colab runtime has no cache. Some format-specific external references, such as some FBX texture links, are not exposed to the fingerprint; use `--overwrite` when you need a guaranteed full render.

Reuse refuses an output folder that is not marked as a previous production output. It also refuses to run when combined with `--overwrite`.

## First production

`productions/monkey_storm_two_shot/` is the first test production. It uses only assets that were already in the repository:

- `monkey_a_climb.glb`, `monkey_a_ground.glb`, `monkey_a_ride.glb`
- `monkey_b_ride.glb`
- `tree.glb`, `banana.glb`, `storm_cloud.glb`
- `motorcycle_body.glb`, `motorcycle_wheel.glb`

The existing 13-second monkey story is split at 6.5 seconds:

- Shot 01 is the wide view of the climb, banana eating and storm arrival.
- Shot 02 is a closer side view of the leap, motorcycle arrival and ride away.

The source for the split is `examples/monkey_motorcycle_story.json`. The shot scenes are under `productions/monkey_storm_two_shot/shots/`. The generator is `tools/build_monkey_storm_production.py`; it only samples existing poses and creates the two shot scenes, it does not create new models.

Run the production preview with:

```bash
.venv/bin/python main.py render-production \
  productions/monkey_storm_two_shot/production.json \
  --mode preview --reuse-shots
```

## Colab notebooks

Two production notebooks use the same automatic workflow and fixed settings:

- [`notebooks/colab_production_preview.ipynb`](../notebooks/colab_production_preview.ipynb) uses the fixed `preview` mode and writes to `output/productions/<slug>/preview/`.
- [`notebooks/colab_production_final.ipynb`](../notebooks/colab_production_final.ipynb) uses the fixed `final` mode and writes to `output/productions/<slug>/final/`.

Each notebook finds the production changed by the newest production-changing commit, so you do not type a path or choose a mode. Push one production per commit, reopen the appropriate notebook once, and run all cells. Each notebook prints per-shot GPU/CPU results and offers the production output as a ZIP.

The preview notebook uses `--reuse-shots`, so a second run in the same runtime skips unchanged shots. The final notebook uses `--overwrite` and renders every shot into its separate final output folder. A fresh runtime starts from scratch because the output cache is local.

Both production notebooks were executed end to end against a committed two-shot test production in a Debian container before the preview-reuse flag was added. The preview notebook rendered at 512 x 288 and 12 fps; the final notebook rendered at 1280 x 720 and 24 fps. Both used the CPU fallback in that container. The reuse path and the updated fixed notebook commands are covered by local tests. The original single-scene notebook remains for one-scene tests.

## Porsche production

[`productions/porsche_gt3_rain_tunnel/`](../productions/porsche_gt3_rain_tunnel/) is the second production. It is a 20-second, five-shot sequence of a red Porsche 911 GT3 on a rainy mountain road, through a tunnel, and out into sunlight. It uses the animated car asset, a generated road/tunnel/forest environment, a reusable rain volume and five separate shot cameras.

The car, the environment and the shot scenes are generated by:

- `tools/porsche_route.py`
- `tools/build_porsche_gt3_asset.py`
- `tools/build_porsche_world.py`
- `tools/build_porsche_production.py`

The shots, render commands, credits and the current visual limits are documented in [`porsche_production.md`](porsche_production.md).

A production can also be generated from a structured story plan. The plan, its action helpers, lighting presets and AI-director prompt are documented in [`story_plans.md`](story_plans.md).

## Current limits

- This layer renders existing manifests and existing scene files. A structured story plan can generate those files; the plan builder is documented in [`story_plans.md`](story_plans.md). The language model remains external and no new models are generated.
- There are no crossfades, titles or audio; the assembled video uses hard cuts.
- All shots need the same resolution and frame rate.
- Imported character rigs and named animation clips are supported. Static imports can keep a mesh hierarchy with `preserve_hierarchy`; a rigged or animated file does that automatically. There is no in-scene bone authoring, clip blending or procedural environment system. Image textures and environment images are supported through the ordinary scene material and world fields.
- A production is data. The runner never executes a script named by a scene or production.
