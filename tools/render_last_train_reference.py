#!/usr/bin/env python3
"""Render THE LAST TRAIN's six reference clips, one scene at a time.

This intentionally does not use the production runner because that runner
concatenates the shots into a single video. The deliverable for this project is
six independent 4-second MP4 files plus one production manifest.

Example (Colab, after the repository is set up):

    python tools/render_last_train_reference.py --output output/the_last_train_reference --overwrite
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PRODUCTION = PROJECT_ROOT / "productions" / "the_last_train" / "production.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "output" / "the_last_train_reference"
FINAL_WIDTH = 1280
FINAL_HEIGHT = 720
FINAL_FPS = 24


def _run(command):
    print("$ " + " ".join(str(part) for part in command), flush=True)
    completed = subprocess.run(command, cwd=PROJECT_ROOT, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"Command failed with exit code {completed.returncode}")


def _probe(path: Path) -> dict:
    completed = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate,nb_frames",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"ffprobe failed for {path}: {completed.stderr.strip()}")
    data = json.loads(completed.stdout)
    stream = data["streams"][0]
    duration = float(data["format"]["duration"])
    numerator, denominator = (stream["r_frame_rate"].split("/") + ["1"])[:2]
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": float(numerator) / float(denominator or 1),
        "frames": int(stream["nb_frames"]),
        "duration": duration,
    }


def main():
    parser = argparse.ArgumentParser(description="Render the six reference episodes separately.")
    parser.add_argument("--production", default=str(DEFAULT_PRODUCTION))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--keep-temp", action="store_true")
    args = parser.parse_args()

    production_path = Path(args.production).expanduser().resolve()
    output_root = Path(args.output).expanduser().resolve()
    production = json.loads(production_path.read_text(encoding="utf-8"))
    shots = production.get("shots")
    if not isinstance(shots, list) or len(shots) != 6:
        raise RuntimeError("Expected exactly six shots in the production manifest.")
    if output_root.exists() and not args.overwrite:
        raise FileExistsError(f"Output exists: {output_root}. Use --overwrite.")
    if output_root.exists():
        shutil.rmtree(output_root)
    output_root.mkdir(parents=True, exist_ok=True)
    temp_root = output_root / ".render_temp"
    temp_root.mkdir(parents=True, exist_ok=True)

    manifest_source = production_path.parent / "production_manifest.json"
    if not manifest_source.is_file():
        raise FileNotFoundError(f"Missing detailed manifest: {manifest_source}")

    try:
        for shot in shots:
            scene_id = shot["id"]
            source_scene = (production_path.parent / shot["scene"]).resolve()
            scene = json.loads(source_scene.read_text(encoding="utf-8"))
            # The production scenes deliberately omit render settings. The
            # standalone render path gets final-mode settings here.
            scene["scene"]["fps"] = FINAL_FPS
            scene["scene"]["resolution"] = {"width": FINAL_WIDTH, "height": FINAL_HEIGHT}
            scene["scene"]["render_profile"] = "reference"
            scene["scene"]["engine"] = "cycles"
            scene["passes"] = {"rgb": True, "depth": False, "normals": False, "masks": False, "edges": False}
            temp_scene = temp_root / f"{scene_id}.json"
            temp_scene.write_text(json.dumps(scene, indent=2) + "\n", encoding="utf-8")
            render_dir = temp_root / "rendered" / scene_id
            _run(
                [
                    sys.executable,
                    "main.py",
                    "render",
                    str(temp_scene),
                    "--output",
                    str(render_dir),
                    "--profile",
                    "reference",
                    "--engine",
                    "cycles",
                    "--cycles-device",
                    "auto",
                    "--overwrite",
                ]
            )
            clip = render_dir / "preview.mp4"
            if not clip.is_file():
                raise FileNotFoundError(f"Render produced no preview clip: {clip}")
            target = output_root / f"{scene_id}.mp4"
            shutil.copy2(clip, target)
            info = _probe(target)
            if info["width"] != FINAL_WIDTH or info["height"] != FINAL_HEIGHT:
                raise RuntimeError(f"{target.name} has the wrong resolution: {info}")
            if abs(info["fps"] - FINAL_FPS) > 0.01:
                raise RuntimeError(f"{target.name} has the wrong frame rate: {info}")
            if abs(info["duration"] - 4.0) > 0.05:
                raise RuntimeError(f"{target.name} is not 4 seconds: {info}")
            print(f"WROTE {target} ({info['frames']} frames, {info['duration']:.3f} s)", flush=True)
        shutil.copy2(manifest_source, output_root / "production_manifest.json")
        print(f"WROTE {output_root / 'production_manifest.json'}", flush=True)
        print(f"DONE: six separate 4-second 24 fps clips in {output_root}", flush=True)
    finally:
        if not args.keep_temp:
            shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    main()
