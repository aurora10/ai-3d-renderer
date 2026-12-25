from __future__ import annotations

import json
from pathlib import Path

import pytest

from adapters.generic_video import probe_video, verify_video_decodable
from orchestrator.verify import check_sequence, exr_info, png_dimensions


@pytest.mark.integration
def test_required_demo_tree_and_frames(project_root: Path, demo_raw: dict):
    demo_dir = project_root / "output" / "demo"
    if not demo_dir.is_dir():
        pytest.skip(
            "Generated demo outputs are not stored in Git. "
            "Run 'python3 main.py demo' to create output/demo, then rerun this test."
        )

    required = [
        "scene.json",
        "scene.blend",
        "preview.mp4",
        "manifest.json",
        "rgb",
        "depth",
        "normals",
        "masks",
        "edges",
    ]
    for name in required:
        assert (demo_dir / name).exists(), name
    assert (demo_dir / "scene.blend").read_bytes()[:7] == b"BLENDER"
    assert (demo_dir / "preview.mp4").stat().st_size > 1000
    assert not (demo_dir / ".work").exists()

    expected = demo_raw
    width = expected["scene"]["resolution"]["width"]
    height = expected["scene"]["resolution"]["height"]
    duration = expected["scene"]["duration"]
    fps = expected["scene"]["fps"]
    frame_count = int(round(duration * fps))
    assert frame_count == 60

    manifest = json.loads((demo_dir / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["render"]["effective_profile"] == "draft"
    assert manifest["render"]["resolution"] == {"width": 512, "height": 288}
    assert manifest["render"]["fps"] == 12
    assert manifest["render"]["frame_count"] == 60
    assert manifest["render"]["duration_seconds"] == 5.0
    assert manifest["object_id_map"] == {"ground": 1, "cube": 2, "sphere": 3, "cylinder": 4}
    assert manifest["passes"]["depth"]["depth"]["normalization"].startswith("clamp(")
    assert manifest["passes"]["depth"]["depth"]["clip_start"] == 0.1
    assert manifest["passes"]["depth"]["depth"]["clip_end"] == 100.0
    assert manifest["passes"]["normals"]["space"] == "world"
    assert len(manifest["camera"]["samples"]) == frame_count
    assert manifest["video"]["frame_count"] == frame_count
    assert manifest["video"]["width"] == width
    assert manifest["video"]["height"] == height
    assert manifest["coordinate_conventions"]["coordinate_system"] == "right_handed_z_up"
    assert manifest["render"]["fallback_history"][-1]["outcome"] == "success"

    assert len(list((demo_dir / "rgb").glob("rgb_*.png"))) == frame_count
    assert len(list((demo_dir / "depth").glob("depth_*.exr"))) == frame_count
    assert len(list((demo_dir / "normals").glob("normal_*.exr"))) == frame_count
    assert len(list((demo_dir / "edges").glob("edge_*.png"))) == frame_count
    for object_id in ("ground", "cube", "sphere", "cylinder"):
        assert len(list((demo_dir / "masks" / object_id).glob("mask_*.png"))) == frame_count

    video = probe_video(demo_dir / "preview.mp4")
    assert video["codec"] == "h264"
    assert video["frame_count"] == frame_count
    assert video["width"] == width
    assert video["height"] == height
    assert video["pixel_format"] == "yuv420p"
    assert video["fps"] == pytest.approx(fps)
    assert video["duration_seconds"] == pytest.approx(duration, abs=0.05)
    verify_video_decodable(demo_dir / "preview.mp4")

    assert png_dimensions(demo_dir / "rgb" / "rgb_0001.png") == (width, height)
    assert png_dimensions(demo_dir / "edges" / "edge_0001.png") == (width, height)
    assert png_dimensions(demo_dir / "masks" / "cube" / "mask_0001.png") == (width, height)
    for rel in ("depth/depth_0001.exr", "normals/normal_0001.exr", "masks/object_index_0001.exr"):
        info = exr_info(demo_dir / rel)
        assert (info["width"], info["height"]) == (width, height)
        assert info["channels"]

    # Frame numbering is contiguous in every pass.
    for pattern, label in (
        (str(demo_dir / "rgb" / "rgb_%04d.png"), "RGB"),
        (str(demo_dir / "depth" / "depth_%04d.exr"), "Depth"),
        (str(demo_dir / "normals" / "normal_%04d.exr"), "Normals"),
        (str(demo_dir / "edges" / "edge_%04d.png"), "Edges"),
    ):
        check_sequence(pattern, frame_start=1, frame_count=frame_count, width=width, height=height, label=label)

    # The output scene is parseable JSON and preserves the object IDs.
    exported_scene = json.loads((demo_dir / "scene.json").read_text(encoding="utf-8"))
    assert [obj["id"] for obj in exported_scene["objects"]] == ["ground", "cube", "sphere", "cylinder"]
    assert exported_scene["scene"]["duration"] == 5.0
