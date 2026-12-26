# Create one scene with an AI agent

This guide is for an AI agent working in this repository before the owner commits and pushes. The agent creates files locally. The owner commits and pushes them, then reruns the Colab notebook.

The final render is done on Google Colab. The local work is scene authoring plus validation.

This guide creates one standalone scene under `examples/`. For a prompt-driven multi-shot video, start with [`story_plans.md`](story_plans.md): a small structured plan expands into a production and shot scenes. The guide below is for hand-authoring one detailed scene when the plan helpers are not enough.

## What you must produce

For an ordinary scene you must create exactly one new scene file:

```text
examples/<scene_slug>.json
```

`<scene_slug>` is a short lowercase name with underscores, for example `robot_garden`. The file stem becomes the output folder name in Colab. Use the same value for `scene.name`.

Add other files only when the scene needs them:

| File | When it is required | What it is |
|---|---|---|
| `examples/<scene_slug>.json` | Always | The scene to render. This is the only file Colab reads as the scene. |
| `assets/models/<scene_slug>/<name>.glb` | When the scene uses a new imported model | The static 3D model. `.glb` is a single-file 3D format; `.obj`, `.fbx`, `.gltf`, `.stl` and `.ply` are also supported. |
| `tools/build_<scene_slug>_assets.py` | Optional | An offline helper that creates the models above. The renderer never runs this file. |
| `tools/build_<scene_slug>_scene.py` | Optional | An offline helper that writes the scene JSON. The committed JSON is the source of truth. The renderer never runs this file. |
| `tests/test_<scene_slug>_scene.py` | Recommended for complex scenes | A small check that the scene validates and important objects or events are present. |
| `assets/models/README.md` | Optional | Update only if you add reusable assets and want to document them. |

If the scene uses only built-in geometry and existing assets, the minimum is one new JSON file.

Do not create any of these for a normal scene:

- Any other file under `examples/`.
- Any change to `notebooks/colab_gpu_render.ipynb`.
- Any change to `configs/render_profiles.json`, `configs/defaults.json`, `main.py`, `blender/`, `scene_engine/` or `orchestrator/`.
- Any change to an existing scene in `examples/`.
- Files under `output/`, `output/colab_runs/`, `.work/`, `.blend`, `.zip`, logs or caches.
- Any credentials or tokens.

## The render settings are fixed

The Colab notebook always runs the scene with:

```text
profile: reference
engine: cycles
cycles device: auto
```

The notebook overrides the scene profile. Do not set `fps`, `resolution`, `render_profile`, `engine` or `passes` in the new scene. Leave those out.

The final reference output is 1280 × 720 at 24 frames per second with all five outputs: RGB, depth, normals, object masks and edges. Design the animation at 24 frames per second. The only timing value you set in the scene is `duration`.

Do not change the notebook or any render configuration to suit the scene.

## Step 1: Check the working tree

Start in the repository root:

```bash
cd /Users/albert/Desktop/CodeWork/ai-3d-renderer
git status --short
```

Do not overwrite or revert unrelated uncommitted work. Do not commit or push. If the scene file you plan to create already exists, choose a different new name rather than editing an old scene.

Read these project references:

- `README.md` — the “Scene JSON reference” section has the full field list.
- `examples/monkey_motorcycle_story.json` — a 13-second scene with imported models, pose changes, visibility switches, lightning, camera moves and a second actor.
- `examples/sports_car_reference_orbit.json` — camera orbit and imported-vehicle motion.
- `tests/test_story_scene.py` — an example of a scene test.
- `assets/models/` — the models already available for reuse.
- `configs/render_profiles.json` — read only, to know the final `reference` timing and size.

## Step 2: Turn the prompt into a short scene plan

Before writing files, decide:

- The scene name and new slug.
- The duration in seconds.
- The setting, main objects and their sizes.
- The story beats in time order, with start and end times inside `0..duration`.
- The camera: fixed shot, moving shot, orbit, tracking shot or cuts through separate camera movement tracks.
- The lighting and world colour.
- Which objects need independent motion.
- Which assets already exist and which are missing.

Use metres and a right-handed coordinate system with Z up. Floors normally sit at `z = 0`; for example, a cube of size 1 that sits on the floor has `position: [x, y, 0.5]`.

The default camera position is on the negative Y side looking toward the scene. A target is the easiest way to keep the subject framed:

```json
"target": {"type": "object", "object": "car", "offset": [0, 0, 0.4]}
```

Keep the duration and object count modest unless the prompt requires more. Every object creates mask output, so many small objects make the final Colab render slower.

If the prompt asks for something this project cannot do, create the nearest supported scene and say what was left out. You cannot author bones in a scene, but you can import a rigged model and play one of its named clips. The project has no particle systems, cloth, fluids, smoke or text objects. Surface materials support solid values, image maps, a texture scale, transmission and IOR; see the README for the image-map fields.

## Step 3: Choose the geometry

Built-in object types:

| Type | Main parameters |
|---|---|
| `cube` | `size` |
| `sphere` | `radius`, `segments`, `rings` |
| `cylinder` | `radius`, `depth`, `vertices` |
| `plane` | `size` |
| `cone` | `radius1`, `radius2`, `depth`, `vertices` |
| `torus` | `major_radius`, `minor_radius`, `major_segments`, `minor_segments` |
| `custom_mesh` | `vertices` as `[x,y,z]` points and `faces` as index lists |
| `imported_model` | `path` to a model file below the project root, plus optional `preserve_hierarchy`, `animation` clip name and `loop` |

`mesh` is an alias for `custom_mesh`, and `model` is an alias for `imported_model`.

Use `custom_mesh` for simple flat shapes such as lightning bolts, signs or low-poly props. Use an imported model for characters, vehicles or any shape that is too complex to list as vertices in JSON.

Each object has a unique `id`. Reuse material names carefully. Every object can have `position`, `rotation` in degrees, `scale`, `material`, `visible`, `shading` and `animation`.

Static imported models are flattened into one object by default. Set `preserve_hierarchy` to keep their parts, or let the importer auto-preserve a file that contains an armature or animation. A rigged character can play one named clip from `params.animation`; `params.loop` repeats it. Imported cameras and lights are removed. If a character needs separate poses without a rig, use separate model variants at the same place and switch them with `visibility`, as the monkey story does.

## Step 4: Add or reuse assets

Prefer existing assets first. Useful existing models include the monkey poses, tree, bananas, storm cloud, motorcycle body and wheels under `assets/models/story/`, and the supercar under `assets/models/`. List the directory before assuming a file exists.

When a new model is genuinely needed:

1. Put the static model under `assets/models/<scene_slug>/`.
2. Use a lower-case filename with underscores.
3. Use a path relative to the project root in the scene, for example:

   ```json
   {
     "id": "robot",
     "type": "imported_model",
     "params": {"path": "assets/models/robot_garden/robot.glb"},
     "position": [0, 0, 0]
   }
   ```

4. Never use an absolute path, a `..` path or a URL.
5. Commit the model file with the scene. A scene that points at a local-only model will fail in Colab.
6. Keep the mesh low-poly. Split a model into separate objects when its parts must animate independently.
7. Before creating a new model, search the existing catalog with `.venv/bin/python main.py assets <words>` or inspect `assets/catalog.json`. Add a catalog entry for every new reusable model.

If you need a model that the prompt requires and no reusable asset exists, you may write an offline generator under `tools/` in the style of `tools/build_story_assets.py`. A GLB generator must be reviewed and run by the human, or be produced under their explicit approval. The renderer and notebook must never run scene-specific Python. The renderer's input remains the JSON and inert model files.

The local Blender used for offline asset work on this Mac is:

```text
/Users/albert/Applications/Blender-3.6.23/Blender.app/Contents/MacOS/Blender
```

Do not download assets from the internet. Do not change the renderer to support an object type, hierarchy or animation feature for one scene. Ask for that as a separate engineering change.

## Step 5: Write the scene JSON

The minimal top-level shape is:

```json
{
  "version": "1.0",
  "metadata": {"title": "Robot in the garden"},
  "scene": {
    "name": "robot_garden",
    "duration": 6.0,
    "world": {"color": "#203040", "strength": 0.6}
  },
  "materials": {
    "ground": {"base_color": "#4a5a4a", "roughness": 0.9},
    "robot": {"base_color": "#e06c2f", "roughness": 0.5}
  },
  "objects": [
    {
      "id": "ground",
      "type": "plane",
      "params": {"size": 20},
      "position": [0, 0, 0],
      "material": "ground"
    },
    {
      "id": "robot",
      "type": "cube",
      "params": {"size": 1},
      "position": [-3, 0, 0.5],
      "material": "robot",
      "animation": [
        {
          "property": "location",
          "start": 0.0,
          "end": 4.0,
          "from": [-3, 0, 0.5],
          "to": [3, 0, 0.5],
          "easing": "ease_in_out"
        }
      ]
    }
  ],
  "camera": {
    "type": "perspective",
    "position": [0, -8, 3.5],
    "focal_length": 35,
    "target": {"type": "point", "position": [0, 0, 1.0]}
  },
  "lights": [
    {"id": "sun", "type": "sun", "rotation": [50, 0, 30], "energy": 3.0}
  ]
}
```

This example is deliberately simple. Notice that it has no `fps`, `resolution`, `render_profile`, `engine` or `passes`. The Colab notebook supplies those.

Use `metadata` for the title and notes. Use `scene.world` for the background colour, strength, optional image and rotation. Use `materials` for solid values and optional image maps. Check `README.md` for the complete material fields and image-path rules.

### Animation rules

- Object properties are `location`, `rotation`, `scale` and `visibility`.
- Camera properties are `location`, `rotation`, `dolly`, `focal_length` and `ortho_scale`.
- Tracks use either `start`/`end`/`from`/`to` or `keyframes`.
- Easings are `linear`, `ease_in`, `ease_out`, `ease_in_out` and `step`.
- Rotation values are degrees.
- Times are seconds from the start.
- Keep every event inside `0` to `duration`.
- Tracks for the same property are sorted by start time. The latest started track supplies the value and holds its last value after it ends.
- Visibility is on/off, not a fade. It changes at the end of its segment. Use a scale change if you need a visual shrink.
- A camera target overrides camera rotation tracks. Move the camera with `location` or `dolly`; do not also try to animate `rotation` when a target is set.

For multi-step action, use a keyframe track with timed values. For a character that appears in different poses, use separate model objects and toggle their `visibility` with `step` easing. The monkey story is the reference for this pattern.

For lightning or other flashes, make bright emissive `custom_mesh` objects and switch them on and off. Do not use particle systems.

## Step 6: Build an optional scene helper

For a long sequence with many repeated keyframes, a small deterministic helper can reduce typing errors. Put it at `tools/build_<scene_slug>_scene.py` and follow the style of `tools/build_story_scene.py`.

The helper writes the JSON. The committed `examples/<scene_slug>.json` is the file that gets rendered. Do not make `main.py`, the Blender renderer or the notebook call the helper.

Do not add Python to the scene itself. The scene is data only.

## Step 7: Validate before handing off

Run validation with the same settings the notebook will use. This does not render anything:

```bash
.venv/bin/python main.py validate examples/<scene_slug>.json \
  --profile reference --engine cycles --cycles-device auto
```

Fix every validation error. Check that:

- The scene has one camera and at least one object.
- Every object ID is unique.
- Every material name, light type and object type exists.
- Every imported-model path exists and is relative.
- All animation times fit inside the duration.
- The camera target points at something visible.
- No render-only field was added by accident.
- The scene does not set `fps`, `resolution`, `render_profile`, `engine` or `passes`.

If you added `tests/test_<scene_slug>_scene.py`, run it:

```bash
.venv/bin/python -m pytest -q tests/test_<scene_slug>_scene.py
```

Do not run the final reference render locally. The final render happens in Colab after the owner pushes. If the owner asks for a visual preview, a short `draft` render is allowed as a draft only; never present it as the final result and never commit its output.

## Step 8: Final file and Git review

Run:

```bash
git status --short
git diff --stat
```

Confirm all of the following:

- There is exactly one new or changed scene JSON under `examples/`.
- New model files are under `assets/models/<scene_slug>/` and are present.
- No other scene file is modified.
- The notebook and render configuration are untouched.
- No files under `output/`, `.work/`, ZIPs, logs or caches are staged or newly created for the commit.
- If you added an offline helper, it is under `tools/`, and no renderer or notebook file calls it.

Do not commit or push. The owner does that.

## Step 9: Handoff to the owner

Report:

- The scene path and a one-paragraph description of the scene.
- The duration and the main beats.
- Any new or reused model files.
- The validation command and its result.
- Any optional test result.
- The exact list of files the owner should commit.
- Any unsupported request, limitation or assumption.

The owner should commit one scene per commit. These files can share that commit:

```text
examples/<scene_slug>.json
assets/models/<scene_slug>/...        (if new models were created)
tools/build_<scene_slug>_assets.py    (optional)
tools/build_<scene_slug>_scene.py     (optional)
tests/test_<scene_slug>_scene.py      (optional)
```

Then the owner pushes and reruns the Colab notebook. The notebook finds the newest scene change under `examples/` and renders it. No notebook setting needs to be changed.

The scene must be in its own commit relative to other scene files. If one commit changes more than one scene under `examples/`, the notebook stops. Assets, helpers and tests do not affect the scene chooser.

## Definition of done

- One new scene under `examples/`.
- Scene contains no render-profile, FPS, resolution or engine settings.
- All referenced assets are present and relative.
- Validation passes.
- No existing scene, notebook, config or renderer file was changed.
- No final reference render was run locally.
- No commit or push was made by the agent.
- The handoff report names the exact files for the owner to commit.

## Copy-paste instruction for the agent

Use this when starting an agent:

```text
You are working in /Users/albert/Desktop/CodeWork/ai-3d-renderer.

Read docs/create_scene_agent_instructions.md and follow it. Create exactly one new scene from this prompt:

<SCENE PROMPT>

Do not edit the Colab notebook, render profiles, configs, renderer code or any existing scene. Do not commit or push. Use existing assets where possible. Run the validation command with the reference profile and report the result and the exact files you created or changed.
```
