# Model credits

## Locally generated story assets (`assets/models/story/`)

These files are original to this project:

- `monkey_a_climb.glb`, `monkey_a_ground.glb`, `monkey_a_ride.glb`: the first monkey in three poses.
- `monkey_b_ride.glb`: the darker second monkey.
- `tree.glb`, `banana.glb`, `storm_cloud.glb`: scenery and props.
- `motorcycle_body.glb`, `motorcycle_wheel.glb`: the red motorcycle.

They were generated with Blender 3.6.23 by [`tools/build_story_assets.py`](../../tools/build_story_assets.py). The monkey heads use Blender's built-in Suzanne mesh; the bodies, limbs, tails, vehicles, banana, clouds and tree are procedural geometry with plain materials. No external model, texture or download was used for these files.

[`tools/build_story_scene.py`](../../tools/build_story_scene.py) builds the story scene JSON. The scene is `examples/monkey_motorcycle_story.json`.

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
