# Porsche 911 GT3: rain, tunnel and sunlight

This is a 20-second, five-shot, 16:9 production built from the existing
structured 3D renderer. The production files are in
[`productions/porsche_gt3_rain_tunnel`](../productions/porsche_gt3_rain_tunnel/).

The renderer makes a 3D animation from scene data and a fixed render recipe. It
is not a text-to-video image generator. The result is therefore a structured
previsualisation (a rough visual plan of the shot), not a photorealistic
photograph. The table below separates what is present from what is still
missing.

## Files

| Purpose | File or folder |
|---|---|
| Production and shot list | [`production.json`](../productions/porsche_gt3_rain_tunnel/production.json) |
| Five shot scenes | [`shots/`](../productions/porsche_gt3_rain_tunnel/shots/) |
| Route, speed and steering model | [`porsche_route.py`](../tools/porsche_route.py) |
| Car asset builder | [`build_porsche_gt3_asset.py`](../tools/build_porsche_gt3_asset.py) |
| Environment and rain builder | [`build_porsche_world.py`](../tools/build_porsche_world.py) |
| Shot generator | [`build_porsche_production.py`](../tools/build_porsche_production.py) |
| Animated car | [`porsche_911_gt3.glb`](../assets/models/porsche_911_gt3.glb) |
| Mountain road and tunnel | [`porsche_mountain_world.glb`](../assets/models/porsche_mountain_world.glb) |
| Rain volume | [`porsche_rain_field.glb`](../assets/models/porsche_rain_field.glb) |
| Local preview output | [`output/productions/porsche_gt3_rain_tunnel/preview/`](../output/productions/porsche_gt3_rain_tunnel/preview/) |

## The five shots

All five shots are four seconds long. Each shot has its own camera.

| Time | Shot | Camera | Weather |
|---|---|---|---|
| 0–4 s | Wide aerial view of the mountain road with the car approaching | High, fixed, looking at the car | Heavy rain |
| 4–8 s | Low front three-quarter tracking shot | Low and ahead of the car, following it | Heavy rain |
| 8–12 s | Close view of the rear-right wheel, wet road and spray | Beside and behind the rear wheel, following it | Heavy rain |
| 12–16 s | Rear tracking shot into and through the tunnel | Behind the car | Tunnel, warm ceiling lights |
| 16–20 s | Side tracking shot as the car exits and turns | To the side and slightly ahead | Sunlight, wet road |

The car covers about 428 m in 20 s. Its speed profile is 18, 22, 24, 21, 24 and
14 m/s at the five shot boundaries. The tunnel runs from 262 m to 352 m along
the route. That puts the car at the tunnel mouth at 12 s and at the exit at
16 s.

## What the car does

The car is a 239,088-triangle red Porsche 911 GT3 model. It has bodywork,
separate wheels, brake discs and calipers, lights, mirrors, windows and an
interior. The model is deep red with emissive headlights.

Its animation is built from the route:

- Each wheel spins at the rate implied by the current speed and wheel radius.
- Both front wheels turn with the road curvature.
- The body pitches under acceleration and braking, rolls in corners, and has a
  small suspension bounce.
- The wheels have a small vertical suspension movement.
- A plume of small water droplets sits behind each rear wheel.

The wheel and body motion uses five named clips, `Shot01` to `Shot05`, one per
shot. The car root follows the route, and the selected clip supplies the local
wheel and suspension motion.

The model and its source are credited in
[`assets/models/README.md`](../assets/models/README.md). The source is CC-BY-4.0
“Porsche 911 GT3 (992)” by ChevroletSS. The source is named as a GT3 but has the
large rear wing associated with a GT3 RS.

## The environment

The environment is generated from the same route as the car:

- A 470 m wet road with dashed and edge lane markings, a shoulder and 34
  puddles.
- A metal guardrail on the valley side, with posts every four metres.
- A rock cliff on one side and a valley with distant mountain ridges on the
  other. Both sides are generated terrain.
- 243 generated pine trees.
- A 90 m concrete tunnel with side walls, a ceiling, a rectangular portal at
  each end, a rock cap above it, and ceiling light fixtures.
- The tunnel also gets separate point lights inside the fourth shot.

The rock, concrete, road, trees and car use solid-colour materials. This
production does not use image textures.

## Render and review

Validate the production without rendering:

```bash
.venv/bin/python main.py validate-production \
  productions/porsche_gt3_rain_tunnel/production.json --mode preview
.venv/bin/python main.py validate-production \
  productions/porsche_gt3_rain_tunnel/production.json --mode final
```

Render the local preview:

```bash
.venv/bin/python main.py render-production \
  productions/porsche_gt3_rain_tunnel/production.json \
  --mode preview --overwrite
```

Render the final version on Colab:

1. Commit and push this production. Push one production per commit.
2. Open [`notebooks/colab_production_final.ipynb`](../notebooks/colab_production_final.ipynb).
3. Run all cells. The notebook finds the newest production by itself.

The final notebook does not need a path or a render setting typed into it. It
uses the fixed final recipe: 1280 × 720 at 24 fps. The preview recipe is
512 × 288 at 12 fps.

The preview is [`output/productions/porsche_gt3_rain_tunnel/preview/preview.mp4`](../output/productions/porsche_gt3_rain_tunnel/preview/preview.mp4).
Each shot also keeps its own rendered frames under
`output/productions/porsche_gt3_rain_tunnel/preview/shots/<shot-id>/`.

This production turns off the depth, normal, mask and edge outputs and renders
only RGB. Those other outputs remain a feature of the renderer, but they are
not part of this video's deliverable.

## Requirement status

| Requirement | Status |
|---|---|
| 20 seconds, five shots | Yes: five four-second shots, 240 preview frames. |
| 16:9 | Yes: 512 × 288 preview and 1280 × 720 final. |
| 24 FPS | The final recipe is 24 fps. The local preview is 12 fps, as required by the fixed preview recipe. |
| Separate camera for each shot | Yes. |
| Red Porsche with bodywork, wheels, brakes, lights, windows, mirrors and interior | Yes, as geometry. The glass is dark because the renderer's fixed Cycles settings disable light transmission through glass. |
| Consistent car geometry and appearance | Yes: one animated asset is used in all five shots. |
| Wheels rotate by speed | Yes. |
| Front wheels steer through the corner | Yes. |
| Suspension and body movement | Yes: body bounce, pitch and roll, plus small wheel travel. |
| Water spray | Partly: fine solid droplets are modelled behind the rear wheels. There is no soft alpha mist, no collision and no particle simulation. |
| Continuous rain | Yes within the three exterior rain shots. The tunnel shot has no rain, and the sunlit exit shot has no rain. |
| Wet asphalt, reflections and puddles | Yes at the material level: low-roughness road and separate puddles. There are no surface textures. |
| Headlights illuminate the wet road | Partly: the headlights glow. There are no moving spotlights, so there is no strong modelled beam. |
| Motion blur and depth of field | No. The renderer does not use them, and the fixed profiles keep them off. |
| Heavy clouds, fog and volumetric light | No. The cloudy sky is a flat world colour; there is no cloud geometry, fog volume or visible light shaft. |
| Rocky cliffs, distant mountains and forest | Yes, as generated terrain and low-detail pine geometry. The result is stylised, not photorealistic. |
| Detailed concrete tunnel with ceiling lights and reflections | Yes for geometry, fixtures and lights. The concrete has no texture. |
| Reusable environment and car assets | Yes: the car, world and rain volume are separate files listed in the asset catalog. |
| Low-resolution preview first | Yes: the preview is the deliverable of this pass. |
| Separate 24 fps final render | The final recipe is defined, but it has not been rendered on this machine. Use the final Colab notebook. |
| Photorealistic quality | No. This is a structured 3D previsualisation with solid-colour materials, stylised trees and terrain, and no image textures. |
| Smooth camera transitions | No: the five shots are joined with hard cuts. |

## Known limits

- The fixed preview uses 8 Cycles samples and no denoising, so it is noisy.
- The car, road, stone, concrete and trees have solid-colour materials, not image
  textures.
- The renderer has no working transparent materials: the fixed Cycles settings
  set transparent and transmission bounces to zero. Glass and alpha mist
  therefore cannot render correctly.
- Wheel rotation can alias (the spokes appear to jump or turn backwards) because
  there is no motion blur. This is more visible in the 12 fps preview than it
  would be at 24 fps.
- The tire spray is geometry. It does not change with speed, disappear in the
  tunnel, or react to the road.
- No camera crossfades, titles or audio are produced.
- The final 24 fps render is left to the Colab final notebook and has not been
  checked on an NVIDIA GPU here.

## Verification

- The production validates in both preview and final modes. It has five
  four-second shots, 240 preview frames and a 20.0-second planned timeline.
- The preview was rendered locally: H.264, 512 × 288, 12 fps, 240 frames,
  20.0 seconds, 5,224,177 bytes. The production manifest has `complete: true`
  and records all five shots as rendered on CPU through the Cycles CPU fallback.
- The full automated test suite passes on this Mac.
- The final 1280 × 720, 24 fps render has **not** been run on this machine. It
  is left to the final Colab notebook.

## Builder commands

The checked-in assets can be rebuilt from the source with Blender 3.6:

```bash
/Applications/Blender-3.6.23/Blender.app/Contents/MacOS/Blender \
  --background --factory-startup \
  --python tools/build_porsche_gt3_asset.py

/Applications/Blender-3.6.23/Blender.app/Contents/MacOS/Blender \
  --background --factory-startup \
  --python tools/build_porsche_world.py

.venv/bin/python tools/build_porsche_production.py
```

The builders write the GLB assets and the five shot scene files. They do not
download anything. The car source is kept under `assets/models/source/`.
