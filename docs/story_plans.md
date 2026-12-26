# Story plans: an AI director's output

A **story plan** is the compact JSON a language-model director writes after reading a prompt. A deterministic builder expands it into ordinary shot scenes and a production manifest. It removes the need for the director to write Blender code or repeat low-level scene plumbing.

The plan is data only. The builder validates it, resolves catalog assets, expands the supported actions, writes the scenes and production, and then uses the existing fixed production modes. It never executes a script named in the plan.

## Workflow

1. The director searches the asset catalog (`python3 main.py assets <words>`).
2. It creates one production directory, for example `productions/mountain_car/`.
3. It writes `story_plan.json` in that directory.
4. It runs:

   ```bash
   python3 main.py build-story-plan productions/mountain_car/story_plan.json
   ```

5. It optionally checks the generated production:

   ```bash
   python3 main.py validate-production productions/mountain_car/production.json --mode preview
   python3 main.py validate-production productions/mountain_car/production.json --mode final
   ```

6. Push the production. The production preview notebook renders it, reusing unchanged shots when its output still exists; the final notebook renders it at the reference settings.

The builder writes:

```text
productions/<slug>/
  story_plan.json        # the director's source
  production.json        # generated
  shots/
    shot_01.json         # generated
    shot_02.json         # generated
```

Edit the story plan, rebuild, and commit the regenerated files. Do not hand-edit generated shot scenes; if a manual scene is needed, use the separate single-scene workflow.

## A minimal plan

```json
{
  "version": "1.0",
  "metadata": {
    "title": "Monkey in the meadow",
    "description": "One short shot.",
    "style": "low-poly"
  },
  "materials": {
    "grass": {"base_color": "#3F6D3B", "roughness": 1.0}
  },
  "environment": {
    "lighting": "storm",
    "ground": {"size": 18, "material": "grass"}
  },
  "shots": [
    {
      "id": "shot_01",
      "title": "Climb",
      "duration": 3.0,
      "objects": [
        {"id": "tree", "asset": "tree", "position": [-3.0, 0.0, 0.0]},
        {
          "id": "monkey",
          "asset": "monkey_a_climb",
          "position": [-3.3, -0.55, 0.0],
          "actions": [
            {
              "type": "move",
              "start": 0.0,
              "end": 2.0,
              "to": [-3.3, -0.55, 2.2],
              "easing": "ease_in_out"
            },
            {"type": "disappear", "time": 2.8}
          ]
        }
      ],
      "camera": {
        "type": "perspective",
        "position": [0.0, -12.0, 3.5],
        "focal_length": 35.0,
        "target": {"type": "point", "position": [-2.0, 0.0, 2.0]}
      }
    }
  ]
}
```

The plan writes no `fps`, `resolution`, `render_profile`, `engine` or `passes`. The production notebook supplies the fixed preview or final settings.

## Top-level fields

| Field | Required | Meaning |
|---|---|---|
| `version` | no | `"1.0"` when present. |
| `metadata` | no | Free-form title, description, style, storyboard. Copied to the production. |
| `materials` | no | Named materials shared by all shots. They support the scene image-map fields. |
| `environment` | no | Default lighting, world and ground for all shots. A shot can override it. |
| `shots` | yes | Ordered list of shots. |

## Shots

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Unique shot identifier. Also the scene file name. |
| `duration` | yes | Shot length in seconds. The fixed preview and final modes convert it to frames. |
| `objects` | yes | Non-empty list of objects. |
| `title` | no | Short human title. |
| `description` | no | What happens in the shot. |
| `environment` | no | Per-shot environment override. |
| `materials` | no | Additional or replacement materials for this shot. |
| `camera` | no | Scene-format camera. If omitted, the builder uses a basic perspective camera. |

## Objects

An object must have either an `asset` or a `type`.

```json
{
  "id": "tree",
  "asset": "tree",
  "position": [-3.0, 0.0, 0.0],
  "rotation": [0.0, 0.0, 0.0],
  "scale": [1.0, 1.0, 1.0],
  "visible": true,
  "actions": []
}
```

- `asset` is an id from `assets/catalog.json`. The builder fills in the model path. An imported model cannot be referenced by a path directly in a story plan. A rigged or animated catalog entry is preserved automatically and can use its listed clips.
- `type` is a built-in scene type: `cube`, `sphere`, `cylinder`, `plane`, `cone`, `torus`, `custom_mesh`. The imported model type is reserved for `asset` entries.
- `params` are the usual type-specific parameters and are allowed only for a `type` object.
- `material` may be a material name from `materials` or an inline material.
- `position`, `rotation` and `scale` work as in a scene. Rotation is in degrees.
- `visible` is the base visibility.
- `shading` is `auto`, `flat` or `smooth`.
- Use `actions` or raw scene `animation`, not both.
- `import` is an optional object for a catalog asset: `preserve_hierarchy` (keep the model's parent/child structure and skeleton), `animation` (a clip name listed in the catalog entry) and `loop` (repeat the clip). For example, `"import": {"animation": "Wave", "loop": true}`. The rigged robot lists `Wave` and `Lean`.

The builder adds a ground object with id `ground` when the environment has a ground. A shot cannot also define an object named `ground` when that happens.

## Environment and lighting

An environment can set:

```json
{
  "lighting": "storm",
  "world": {"color": "#303A48", "strength": 0.65},
  "lights": [{"id": "my_sun", "type": "sun", "rotation": [50, 0, 30], "energy": 2.0}],
  "ground": {"size": 30.0, "material": "grass"}
}
```

- `lighting` names a preset from [`configs/lighting_presets.json`](../configs/lighting_presets.json): `day`, `sunset`, `storm`, `night` or `studio`. It is `day` when omitted.
- `world` overrides the preset's background colour and strength and may add an `image` (a relative environment image) and `rotation` in degrees.
- `lights` replaces the preset's lights with an explicit list.
- `ground` adds a plane at `z = 0` with the given size and optional material. `"ground": null` removes a ground inherited from the plan.
- A shot environment is merged over the plan environment. Nested `world` and `ground` objects merge by field. A shot that changes `lighting` uses the new preset's lights unless it also supplies its own `lights`.

The preset files contain no licence information. The language-model director may use or rewrite a preset in a production plan.

## Actions

Actions are compact ways to write common animation. The builder expands them into normal scene tracks.

| Action | Required fields | Effect |
|---|---|---|
| `move` | `start`, `end`, `to` | Move from the current position to `to`. |
| `rotate` | `start`, `end`, `to` | Rotate from the current rotation to `to`, in degrees. |
| `scale` | `start`, `end`, `to` | Scale from the current scale to `to`. |
| `jump` | `start`, `end`, `to`, `height` | Move to `to` while rising by `height` above the higher endpoint. |
| `appear` | `time` | Switch visibility on at `time`. |
| `disappear` | `time` | Switch visibility off at `time`. |

`easing` is optional and defaults to `linear`. Supported values are `linear`, `ease_in`, `ease_out`, `ease_in_out` and `step`. Start and end times must be inside the shot duration and `start < end` for movement actions. `height` must be positive. Visibility is on/off, not a fade.

Actions are sorted by time. Each movement action starts from the object's state at that time, including earlier actions. This lets a director chain several movement or rotation actions without repeating `from` values.

For anything the compact actions cannot express, use raw scene animation tracks:

```json
{
  "id": "monkey",
  "asset": "monkey_a_ground",
  "animation": [
    {"property": "location", "start": 0.0, "end": 1.0, "from": [0, 0, 0], "to": [2, 0, 0], "easing": "linear"}
  ]
}
```

Camera animation follows the normal scene camera format.

## Materials

Plan-level `materials` use the existing scene material fields: solid colours, roughness, metallic, emission, alpha, transmission, IOR, normal strength and optional image maps under `textures`. A shot may add or replace entries. An imported model with no scene material keeps the materials inside its model file. A built-in object with no material uses the default grey. Texture paths should be relative to the project root because the generated scene files live in the production's `shots/` directory.

## What the plan does not do yet

- It does not produce a story from a prompt by itself. The language-model director writes the plan.
- It does not find or generate missing models. Unknown asset ids fail; the agent must use the catalog or a human-approved new asset.
- It does not supply a rigged character or a way to author bones. A suitable file must already exist in the catalog. A rigged file can play one listed clip at a time, optionally looped; there is no clip blending or retargeting. Imported camera and light objects are removed.
- It does not create camera moves automatically. The director sets the camera.
- The ground helper adds only a flat plane. Roads, buildings, interiors and terrain need catalog assets, primitives or future environment presets.
- It does not have a texture registry; image maps are referenced by relative path.
- It does not support audio, titles, crossfades or physics.
- All shots must obey the current fixed production rules: no FPS, resolution, profile or engine overrides.

## Prompt for the director agent

Give an external AI agent this instruction. The agent should read this file and the asset catalog first.

```text
You are working in /Users/albert/Desktop/CodeWork/ai-3d-renderer.

Read docs/story_plans.md and assets/catalog.json first. Search the catalog for reusable models before deciding that an asset is missing.

Create one new production under productions/<slug>/ with a story_plan.json built from this prompt:

<SCENE PROMPT>

Then run:

python3 main.py build-story-plan productions/<slug>/story_plan.json

Do not edit generated shot scenes by hand. Do not edit the Colab notebooks, render profiles, configs, renderer code, or any other production. Do not commit or push. Report the plan path, the generated files, the validation result, and any unsupported part of the prompt.
```

The plan's `metadata.storyboard` should contain one human-readable line per story beat. The plan's shot descriptions should say what the camera should show. Keep time values in seconds and rotations in degrees.
