"""Render the RGB pass plus synchronized geometric data passes.

Design notes
------------
* Eevee (3.6) can render the RGB image.  It does not emit a usable object-index
  pass in background mode, so every geometric data pass is rendered by Cycles
  using the *same* scene, camera, frame range and baked animation.
* Cycles uses CPU by default.  A profile or job can request CUDA/OptiX GPU
  rendering; if no usable GPU exists, the device helper falls back to CPU and
  records the reason.  The headless Colab workflow uses Cycles for all passes.
* Depth is the actual Cycles Z pass, in metres, mapped to [0, 1] with the
  camera clip range.
* Normals are the actual Cycles world-space normal pass.
* Masks use the true object-index pass (``pass_index``) plus ID Mask nodes.
* No depth or normal data is synthesised from RGB pixels.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import bpy

from blender.devices import configure_cycles_device


def _ensure_dir(path: str | Path) -> None:
    Path(path).mkdir(parents=True, exist_ok=True)


def _apply_color_management(scene: Any, profile: dict[str, Any]) -> None:
    color = profile.get("color_management", {})
    scene.view_settings.view_transform = color.get("view_transform", "Standard")
    scene.view_settings.look = color.get("look", "None")
    scene.view_settings.exposure = float(color.get("exposure", 0.0))
    scene.view_settings.gamma = float(color.get("gamma", 1.0))
    try:
        scene.display_settings.display_device = "sRGB"
    except Exception:
        pass


def _apply_common_render_settings(scene: Any, plan: dict[str, Any]) -> None:
    scene.render.resolution_x = int(plan["resolution"]["width"])
    scene.render.resolution_y = int(plan["resolution"]["height"])
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = 1.0
    scene.render.pixel_aspect_y = 1.0
    scene.render.fps = int(plan["fps"])
    scene.render.fps_base = 1.0
    scene.frame_start = int(plan["frame_start"])
    scene.frame_end = int(plan["frame_end"])
    scene.render.film_transparent = bool(plan["profile_config"].get("film_transparent", False))
    scene.render.use_file_extension = True
    _ensure_dir(plan["paths"]["rgb_dir"])


def _configure_eevee(scene: Any, plan: dict[str, Any]) -> None:
    profile = plan["profile_config"]
    scene.render.engine = "BLENDER_EEVEE"
    settings = profile.get("eevee", {})
    for key in (
        "taa_render_samples",
        "use_gtao",
        "use_soft_shadows",
        "use_shadow_high_bitdepth",
        "use_bloom",
        "use_ssr",
        "use_motion_blur",
    ):
        if key in settings:
            try:
                setattr(scene.eevee, key, settings[key])
            except AttributeError:
                pass
    scene.eevee.use_motion_blur = bool(profile.get("motion_blur", False))
    rgb = profile.get("rgb", {})
    image = scene.render.image_settings
    image.file_format = rgb.get("file_format", "PNG")
    image.color_mode = rgb.get("color_mode", "RGB")
    image.color_depth = rgb.get("color_depth", "8")
    image.compression = int(rgb.get("compression", 40))
    _apply_color_management(scene, profile)


def _configure_cycles(
    scene: Any,
    plan: dict[str, Any],
    *,
    samples: int,
    max_bounces: int,
) -> dict[str, Any]:
    scene.render.engine = "CYCLES"
    device_info = configure_cycles_device(scene, str(plan.get("cycles_device", "cpu")))
    scene.cycles.samples = int(samples)
    scene.cycles.preview_samples = 1
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.seed = 0
    scene.cycles.max_bounces = int(max_bounces)
    scene.cycles.diffuse_bounces = min(1, int(max_bounces))
    scene.cycles.glossy_bounces = min(1, int(max_bounces))
    scene.cycles.transmission_bounces = 0
    scene.cycles.transparent_max_bounces = 0
    scene.cycles.volume_bounces = 0
    profile = plan["profile_config"]
    rgb = profile.get("rgb", {})
    image = scene.render.image_settings
    image.file_format = rgb.get("file_format", "PNG")
    image.color_mode = rgb.get("color_mode", "RGB")
    image.color_depth = rgb.get("color_depth", "8")
    image.compression = int(rgb.get("compression", 40))
    _apply_color_management(scene, profile)
    _ensure_dir(Path(plan["paths"]["rgb_pattern"]).parent)
    return device_info


def configure_scene_for_save(scene: Any, plan: dict[str, Any]) -> None:
    """Apply profile settings to the scene before the .blend file is saved."""
    _apply_common_render_settings(scene, plan)
    if plan["engine"] == "cycles":
        cycles = plan["profile_config"].get("cycles", {})
        _configure_cycles(
            scene,
            plan,
            samples=int(cycles.get("rgb_samples", 8)),
            max_bounces=int(cycles.get("max_bounces", 2)),
        )
        if plan.get("structural_passes_requested"):
            _configure_passes(scene, plan)
    else:
        _configure_eevee(scene, plan)
    # The saved .blend should keep working if the project folder is moved.
    scene.render.filepath = "//rgb/rgb_"


def _file_output(
    node_tree: Any,
    *,
    name: str,
    base_path: str | Path,
    prefix: str,
    file_format: str,
    color_depth: str,
    color_mode: str = "RGB",
    exr_codec: str | None = None,
) -> Any:
    _ensure_dir(base_path)
    node = node_tree.nodes.new("CompositorNodeOutputFile")
    node.name = name
    node.label = name
    node.base_path = str(base_path)
    node.format.file_format = file_format
    node.format.color_mode = color_mode
    node.format.color_depth = str(color_depth)
    if exr_codec is not None:
        try:
            node.format.exr_codec = exr_codec
        except Exception:
            pass
    node.file_slots[0].path = prefix
    return node


def _configure_passes(scene: Any, plan: dict[str, Any]) -> None:
    view_layer = scene.view_layers[0]
    passes = plan.get("passes", {})
    view_layer.use_pass_z = bool(passes.get("depth", {}).get("enabled", False))
    view_layer.use_pass_normal = bool(passes.get("normals", {}).get("enabled", False))
    view_layer.use_pass_object_index = bool(passes.get("masks", {}).get("enabled", False))
    view_layer.use_pass_mist = False
    view_layer.use_pass_combined = True


def _build_data_node_tree(scene: Any, plan: dict[str, Any], *, include_rgb: bool) -> None:
    """Build a compositor tree with one File Output node per requested pass."""
    scene.use_nodes = True
    scene.render.use_compositing = True
    scene.render.use_sequencer = False
    node_tree = scene.node_tree
    node_tree.nodes.clear()
    render_layers = node_tree.nodes.new("CompositorNodeRLayers")
    composite = node_tree.nodes.new("CompositorNodeComposite")
    node_tree.links.new(render_layers.outputs["Image"], composite.inputs["Image"])

    passes = plan.get("passes", {})
    profile = plan["profile_config"]
    paths = plan["paths"]
    depth_enabled = bool(passes.get("depth", {}).get("enabled", False))
    normals_enabled = bool(passes.get("normals", {}).get("enabled", False))
    masks_enabled = bool(passes.get("masks", {}).get("enabled", False))

    if depth_enabled:
        format_cfg = profile.get("depth", {})
        file_output = _file_output(
            node_tree,
            name="depth",
            base_path=paths["depth_dir"],
            prefix="depth_",
            file_format=format_cfg.get("file_format", "OPEN_EXR"),
            color_depth=format_cfg.get("color_depth", "32"),
            exr_codec=format_cfg.get("exr_codec", "ZIP"),
        )
        map_range = node_tree.nodes.new("CompositorNodeMapRange")
        map_range.name = "depth_normalize"
        map_range.use_clamp = True
        clip_start = float(plan["depth"]["clip_start"])
        clip_end = float(plan["depth"]["clip_end"])
        map_range.inputs["From Min"].default_value = clip_start
        map_range.inputs["From Max"].default_value = clip_end
        map_range.inputs["To Min"].default_value = 0.0
        map_range.inputs["To Max"].default_value = 1.0
        node_tree.links.new(render_layers.outputs["Depth"], map_range.inputs["Value"])
        node_tree.links.new(map_range.outputs["Value"], file_output.inputs[0])

    if normals_enabled:
        format_cfg = profile.get("normals", {})
        file_output = _file_output(
            node_tree,
            name="normals",
            base_path=paths["normals_dir"],
            prefix="normal_",
            file_format=format_cfg.get("file_format", "OPEN_EXR"),
            color_depth=format_cfg.get("color_depth", "16"),
            exr_codec=format_cfg.get("exr_codec", "ZIP"),
        )
        node_tree.links.new(render_layers.outputs["Normal"], file_output.inputs[0])

    if masks_enabled:
        mask_cfg = profile.get("masks", {})
        index_output = _file_output(
            node_tree,
            name="object_index",
            base_path=paths["masks_dir"],
            prefix="object_index_",
            file_format=mask_cfg.get("index_format", "OPEN_EXR"),
            color_depth=mask_cfg.get("index_color_depth", "32"),
            exr_codec="ZIP",
        )
        node_tree.links.new(render_layers.outputs["IndexOB"], index_output.inputs[0])
        for object_id, mask_info in plan.get("masks", {}).items():
            id_mask = node_tree.nodes.new("CompositorNodeIDMask")
            id_mask.name = f"mask_{object_id}"
            id_mask.index = int(mask_info["pass_index"])
            id_mask.use_antialiasing = False
            file_output = _file_output(
                node_tree,
                name=f"mask_{object_id}",
                base_path=mask_info["directory"],
                prefix="mask_",
                file_format=mask_cfg.get("mask_format", "PNG"),
                color_depth=mask_cfg.get("mask_color_depth", "8"),
                color_mode="RGB",
            )
            node_tree.links.new(render_layers.outputs["IndexOB"], id_mask.inputs[0])
            node_tree.links.new(id_mask.outputs[0], file_output.inputs[0])


def render_rgb_eevee(scene: Any, plan: dict[str, Any]) -> None:
    """Render the RGB sequence with Eevee."""
    _apply_common_render_settings(scene, plan)
    _configure_eevee(scene, plan)
    scene.use_nodes = False
    scene.render.filepath = str(Path(plan["paths"]["rgb_dir"]) / "rgb_")
    bpy.ops.render.render(animation=True)


def render_cycles_all(scene: Any, plan: dict[str, Any]) -> dict[str, Any]:
    """Render RGB and every requested data pass in one Cycles render."""
    _apply_common_render_settings(scene, plan)
    cycles = plan["profile_config"].get("cycles", {})
    device_info = _configure_cycles(
        scene,
        plan,
        samples=int(cycles.get("rgb_samples", 8)),
        max_bounces=int(cycles.get("max_bounces", 2)),
    )
    if plan.get("structural_passes_requested"):
        _configure_passes(scene, plan)
        _build_data_node_tree(scene, plan, include_rgb=True)
        scene.render.filepath = str(Path(plan["paths"]["rgb_dir"]) / "rgb_")
    else:
        scene.use_nodes = False
        scene.render.filepath = str(Path(plan["paths"]["rgb_dir"]) / "rgb_")
    bpy.ops.render.render(animation=True)
    return device_info


def render_geometry_passes_cycles(scene: Any, plan: dict[str, Any]) -> dict[str, Any]:
    """Render depth/normals/masks with Cycles after the Eevee RGB pass.

    Cycles also writes a combined image.  It goes to a temporary work folder
    and is discarded; the delivered RGB pass comes from Eevee.
    """
    _apply_common_render_settings(scene, plan)
    cycles = plan["profile_config"].get("cycles", {})
    device_info = _configure_cycles(
        scene,
        plan,
        samples=int(cycles.get("pass_samples", 2)),
        max_bounces=0,
    )
    _configure_passes(scene, plan)
    _build_data_node_tree(scene, plan, include_rgb=False)
    temp_dir = Path(plan["paths"]["work_dir"]) / "cycles_rgb"
    _ensure_dir(temp_dir)
    scene.render.filepath = str(temp_dir / "rgb_")
    bpy.ops.render.render(animation=True)
    return device_info
