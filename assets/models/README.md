# Model credits

The searchable index of available models is [`assets/catalog.json`](../catalog.json). Add an entry there when a reusable model is added. The catalog `animations` field lists the named clips inside a rigged or animated model.

## Locally generated story assets (`assets/models/story/`)

These files are original to this project:

- `monkey_a_climb.glb`, `monkey_a_ground.glb`, `monkey_a_ride.glb`: the first monkey in three poses.
- `monkey_b_ride.glb`: the darker second monkey.
- `tree.glb`, `banana.glb`, `storm_cloud.glb`: scenery and props.
- `motorcycle_body.glb`, `motorcycle_wheel.glb`: the red motorcycle.

They were generated with Blender 3.6.23 by [`tools/build_story_assets.py`](../../tools/build_story_assets.py). The monkey heads use Blender's built-in Suzanne mesh; the bodies, limbs, tails, vehicles, banana, clouds and tree are procedural geometry with plain materials. No external model, texture or download was used for these files.

[`tools/build_story_scene.py`](../../tools/build_story_scene.py) builds the story scene JSON. The scene is `examples/monkey_motorcycle_story.json`.

## Porsche 911 GT3 (`porsche_911_gt3.glb`)

- **Source geometry:** from the public `namank221/pgt3` repository, `tier1/assets/gt3.glb`.
- **Original author:** ChevroletSS on Sketchfab, "Porsche 911 GT3 (992)".
- **Source page:** https://sketchfab.com/3d-models/porsche-911-gt3-78d5c47ab2554c2592b7e499179a0792
- **License:** Creative Commons Attribution 4.0 International (CC-BY-4.0). Attribution is required for redistribution.
- **Model facts:** 8,594,444 bytes, 239,088 triangles, 56 PBR materials, no image textures, detailed interior and separate wheel, brake, disc, hub and caliper parts.
- **Local changes:** the unprocessed source is kept under `assets/models/source/`. The production asset is built locally by [`tools/build_porsche_gt3_asset.py`](../../tools/build_porsche_gt3_asset.py). It recolours the paint deep red, makes the headlights emissive, adds wheel pivots with front steering, a body suspension group and five named clips (`Shot01`–`Shot05`) matching the five production shots. The source file is not executed and is not downloaded by the renderer.

## Rigged robot (`rigged_robot.glb`)

A small original two-bone character with two clips:

- `Wave` rotates the upper bone.
- `Lean` rotates the root bone.

It was generated with Blender 3.6.23 by [`tools/build_rigged_robot.py`](../../tools/build_rigged_robot.py). It is a small working example of the rig-preserving import path, not a detailed production character. Its mesh has no scene material of its own, so the renderer uses its default grey unless the scene supplies a material.

The scene object's optional `params` can select a clip and loop it; the catalog entry also lists the clip names.

## McLaren 720S (`mclaren_720s_blue.glb`)

- **Title:** McLaren 720S
- **Author:** Marc Llach Gomila
- **Source:** https://github.com/marcllachgomila-cyber/Engine-ering
- **Credit in the source project:** "own-work"; repository license: MPL-2.0 (see `LICENSE-Engine-ering.txt`).
- **Local change:** the original mesh-optimized GLB was decoded to plain GLB and its body paint material was changed to blue. Geometry was not altered.
- **License note:** the model is a fan-made 3D asset from a third-party repository. The repository states it is the author's own work. This local copy is used with attribution for this project's reference-driven animation. Confirm the source's terms before redistributing commercially.

The reference image supplied for this task is a blue wireframe illustration of a McLaren 720S/765LT-style supercar. A single image cannot supply an exact mesh; this licensed model is the closest practical base available for the local renderer.

## Reference image (`reference_supercar_wireframe.jpg`)

- Supplied by the project user as the design reference: https://chatgpt.com/s/i_6b2ebbe1fa288191a9255afb934198ca
- Stored locally only so the visual comparison remains available if the share link expires. Its original author and licence are unknown; do not redistribute it as a standalone asset.


## Porsche mountain environment and rain

The production environment is generated locally by
[`tools/build_porsche_world.py`](../../tools/build_porsche_world.py) from the
same route as the car animation.

- `porsche_mountain_world.glb` — wet road with lane markings and puddles,
  guardrails, rock cliffs, a valley with distant mountains, 243 generated pine
  trees, and a concrete tunnel with portal walls, a rock cap and ceiling light
  fixtures. It is a single reusable mesh with material slots.
- `porsche_rain_field.glb` — a 48 m × 100 m × 58 m volume of 2,800 modelled rain
  streaks. The scene drops it through the shot with a location track.
