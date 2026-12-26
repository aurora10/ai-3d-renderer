from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

import pytest

from orchestrator.job_manager import create_render_job
from orchestrator.pipeline import export_outputs, render_scene
from orchestrator.validator import SceneValidationError, validate_scene


def _write_png(path: Path, rgb: tuple[int, int, int]) -> None:
    width = height = 2
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def _make_images(directory: Path) -> None:
    _write_png(directory / "base.png", (255, 32, 16))
    _write_png(directory / "normal.png", (128, 128, 255))
    _write_png(directory / "rough.png", (80, 80, 80))
    _write_png(directory / "metal.png", (0, 0, 0))
    _write_png(directory / "emission.png", (0, 0, 0))
    _write_png(directory / "alpha.png", (255, 255, 255))
    _write_png(directory / "sky.png", (16, 80, 32))


def _textured_scene(*, integration: bool = False) -> dict:
    scene = {
        "version": "1.0",
        "metadata": {"title": "Texture probe"},
        "scene": {
            "name": "texture_probe",
            "duration": 1 / 12,
            "world": {
                "color": "#202633",
                "strength": 0.5,
                "image": "sky.png",
                "rotation": 30.0,
            },
        },
        "materials": {
            "painted": {
                "base_color": "#e6a23c",
                "roughness": 0.5,
                "metallic": 0.0,
                "emission_color": "#000000",
                "emission_strength": 0.0,
                "alpha": 1.0,
                "textures": {
                    "base_color": "base.png",
                    "normal": "normal.png",
                    "roughness": "rough.png",
                    "metallic": "metal.png",
                    "emission": "emission.png",
                    "alpha": "alpha.png",
                },
                "texture_scale": [2.0, 3.0],
                "transmission": 0.2,
                "ior": 1.4,
                "normal_strength": 0.7,
            },
            "floor": {"base_color": "#333333", "roughness": 0.9},
        },
        "objects": [
            {"id": "floor", "type": "plane", "params": {"size": 12}, "position": [0, 0, 0], "material": "floor"},
            {
                "id": "box",
                "type": "custom_mesh",
                "params": {
                    "vertices": [[-0.5, -0.5, 0], [0.5, -0.5, 0], [0.5, 0.5, 0], [-0.5, 0.5, 0], [-0.5, -0.5, 1], [0.5, -0.5, 1], [0.5, 0.5, 1], [-0.5, 0.5, 1]],
                    "faces": [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]],
                },
                "position": [0, 0, 0.55],
                "material": "painted",
            },
        ],
        "camera": {
            "type": "perspective",
            "position": [0, -5.5, 2.4],
            "focal_length": 35,
            "target": {"type": "point", "position": [0, 0, 0.55]},
        },
        "lights": [{"id": "sun", "type": "sun", "rotation": [50, 0, 30], "energy": 3}],
    }
    if integration:
        scene["scene"].update(
            {
                "fps": 12,
                "resolution": {"width": 64, "height": 36},
                "render_profile": "draft",
            }
        )
        scene["passes"] = {"rgb": True, "depth": False, "normals": False, "masks": False, "edges": False}
    return scene


def test_texture_material_and_environment_validate(tmp_path: Path, profiles: dict, defaults: dict):
    _make_images(tmp_path)
    scene = validate_scene(
        _textured_scene(),
        profiles=profiles,
        defaults=defaults,
        base_dir=tmp_path,
    )
    material = scene["materials"]["painted"]
    assert material["textures"] == {
        "base_color": "base.png",
        "normal": "normal.png",
        "roughness": "rough.png",
        "metallic": "metal.png",
        "emission": "emission.png",
        "alpha": "alpha.png",
    }
    assert material["texture_scale"] == [2.0, 3.0]
    assert material["transmission"] == pytest.approx(0.2)
    assert material["ior"] == pytest.approx(1.4)
    assert material["normal_strength"] == pytest.approx(0.7)
    assert scene["scene"]["world"]["image"] == "sky.png"
    assert scene["scene"]["world"]["rotation"] == pytest.approx(30.0)
    assert scene["materials"]["floor"]["textures"] == {}


def test_texture_paths_and_channels_are_checked(tmp_path: Path, profiles: dict, defaults: dict):
    _make_images(tmp_path)
    scene = _textured_scene()
    scene["materials"]["painted"]["textures"] = {
        "base_color": "missing.png",
        "normal": str(tmp_path / "normal.png"),
        "roughness": "../outside.png",
        "metallic": "metal.png",
        "height": "rough.png",
    }
    scene["materials"]["painted"]["texture_scale"] = [0.0, 1.0]
    scene["scene"]["world"]["image"] = "missing_sky.png"
    with pytest.raises(SceneValidationError) as exc_info:
        validate_scene(scene, profiles=profiles, defaults=defaults, base_dir=tmp_path)
    message = str(exc_info.value)
    assert "missing.png" in message
    assert "absolute paths and '..' are not allowed" in message
    assert str(tmp_path / "normal.png") in message
    assert "../outside.png" in message
    assert "unknown channel" in message and "height" in message
    assert "texture_scale" in message
    assert "missing_sky.png" in message


@pytest.mark.integration
def test_textured_material_and_environment_render(tmp_path: Path):
    _make_images(tmp_path)
    scene_path = tmp_path / "scene.json"
    scene_path.write_text(json.dumps(_textured_scene(integration=True), indent=2), encoding="utf-8")
    job = create_render_job(
        _textured_scene(integration=True),
        output_dir=tmp_path / "out",
        scene_path=scene_path,
        engine="cycles",
        cycles_device="cpu",
    )
    result = render_scene(job, overwrite=True)
    assert result.report["status"] == "ok", result.report
    assert result.plan["frame_count"] == 1
    assert result.plan["engine"] == "cycles"
    result = export_outputs(result)
    assert (job.output_dir / "rgb" / "rgb_0001.png").is_file()
    assert (job.output_dir / "preview.mp4").is_file()
