from __future__ import annotations

import json
import re
from pathlib import Path

from main import build_parser


def test_colab_notebook_code_cells_compile(project_root: Path):
    notebook_path = project_root / "notebooks" / "colab_gpu_render.ipynb"
    notebook = json.loads(notebook_path.read_text(encoding="utf-8"))
    assert notebook["nbformat"] == 4
    assert notebook["cells"]

    code_cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
    assert code_cells
    for index, cell in enumerate(code_cells):
        source = "".join(cell["source"])
        compile(source, f"colab-cell-{index}", "exec")
        assert cell.get("execution_count") is None
        assert cell.get("outputs") == []


def test_colab_notebook_contains_required_workflow(project_root: Path):
    notebook = json.loads(
        (project_root / "notebooks" / "colab_gpu_render.ipynb").read_text(encoding="utf-8")
    )
    source = "\n".join("".join(cell["source"]) for cell in notebook["cells"])
    for expected in (
        "REPO_URL",
        "PROJECT_DIR",
        "RENDER_PROFILE",
        "latest-scene",
        "SELECTED_SCENE",
        "SCENE_PATH",
        "OUTPUT_PATH",
        "nvidia-smi",
        "probe_devices.py",
        "--engine",
        "cycles",
        "--cycles-device",
        "auto",
        "--profile",
        "files.download",
        "shutil.make_archive",
        "AI3D_BLENDER_BIN",
        "--unshallow",
        "auto_selection",
        "print_gpu_status",
        "GPU status before render",
        "GPU status after render",
        "-u",
    ):
        assert expected in source, expected
    assert "git\", \"clone" in source
    assert "linux_x64_sha256" in source
    # The scene, output directory and profile are not editable form settings.
    assert "# @param" not in source
    for removed in ("SCENE_JSON =", "OUTPUT_DIR =", "PREFER_GPU", "MAKE_ZIP", "OVERWRITE_OUTPUT"):
        assert removed not in source
    assert 'RENDER_PROFILE = "reference"' in source
    # The notebook must not act as a Git client that commits or uploads results.
    assert "git\", \"commit" not in source
    assert "git\", \"push" not in source
    # No credential-looking strings may be embedded in the notebook.
    assert not re.search(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}\b", source)
    assert "GITHUB_TOKEN" not in source


def test_colab_notebook_bootstrap_matches_project_config(project_root: Path):
    notebook = json.loads(
        (project_root / "notebooks" / "colab_gpu_render.ipynb").read_text(encoding="utf-8")
    )
    settings_source = "".join(notebook["cells"][1]["source"])
    defaults = json.loads((project_root / "configs" / "defaults.json").read_text(encoding="utf-8"))
    colab = defaults["colab"]

    assert colab["repository_url"] in settings_source
    assert colab["branch"] in settings_source
    assert 'RENDER_PROFILE = "reference"' in settings_source
    assert colab["blender_version"] == "3.6.23"
    assert re.fullmatch(r"[0-9a-f]{64}", colab["linux_x64_sha256"])
    assert colab["linux_x64_url"].endswith(f"blender-{colab['blender_version']}-linux-x64.tar.xz")


def test_colab_related_cli_flags_parse():
    parser = build_parser()
    args = parser.parse_args(
        [
            "render",
            "examples/demo.json",
            "--profile",
            "reference",
            "--engine",
            "cycles",
            "--cycles-device",
            "auto",
        ]
    )
    assert args.engine == "cycles"
    assert args.cycles_device == "auto"
    validated = parser.parse_args(
        ["validate", "examples/demo.json", "--cycles-device", "cuda", "--engine", "cycles"]
    )
    assert validated.engine == "cycles"
    assert validated.cycles_device == "cuda"
    latest = parser.parse_args(["latest-scene"])
    assert latest.repo is None


def test_colab_production_notebooks_are_fixed_and_compile(project_root: Path):
    defaults = json.loads((project_root / "configs" / "defaults.json").read_text(encoding="utf-8"))
    colab = defaults["colab"]
    for mode in ("preview", "final"):
        path = project_root / "notebooks" / f"colab_production_{mode}.ipynb"
        notebook = json.loads(path.read_text(encoding="utf-8"))
        assert notebook["nbformat"] == 4
        code_cells = [cell for cell in notebook["cells"] if cell["cell_type"] == "code"]
        assert code_cells
        for index, cell in enumerate(code_cells):
            compile("".join(cell["source"]), f"production-{mode}-cell-{index}", "exec")
            assert cell.get("execution_count") is None
            assert cell.get("outputs") == []

        source = "\n".join("".join(cell["source"]) for cell in notebook["cells"])
        settings_source = "".join(notebook["cells"][1]["source"])
        for expected in (
            "latest-production",
            "render-production",
            "validate-production",
            "PRODUCTION_MODE",
            "production_manifest.json",
            "files.download",
            "shutil.make_archive",
            "probe_devices.py",
            "--unshallow",
            "nvidia-smi",
        ):
            assert expected in source, (path.name, expected)
        assert f'PRODUCTION_MODE = "{mode}"' in settings_source
        if mode == "preview":
            assert "--reuse-shots" in source
            assert "--overwrite" not in source
        else:
            assert "--overwrite" in source
            assert "--reuse-shots" not in source
        assert colab["repository_url"] in settings_source
        assert colab["branch"] in settings_source
        assert "# @param" not in source
        assert "latest-scene" not in source
        for removed in ("SCENE_JSON =", "OUTPUT_DIR =", "SCENE_PATH =", "RENDER_PROFILE ="):
            assert removed not in source, (path.name, removed)
        assert "git\", \"commit" not in source
        assert "git\", \"push" not in source
        assert not re.search(r"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}\b", source)
        assert "GITHUB_TOKEN" not in source
