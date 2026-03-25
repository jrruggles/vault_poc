from __future__ import annotations

import subprocess
from pathlib import Path


def test_make_worker_build_dry_run(repo_root: Path) -> None:
    proc = subprocess.run(
        ["make", "-C", str(repo_root), "-n", "worker-build"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "runpod/templates/runpod_worker/Dockerfile" in proc.stdout


def test_make_worker_build_dry_run_override_worker_and_template(repo_root: Path) -> None:
    proc = subprocess.run(
        [
            "make",
            "-C",
            str(repo_root),
            "-n",
            "worker-build",
            "WORKER_NAME=my_worker",
            "TEMPLATE_NAME=my_template",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "--build-arg TEMPLATE_NAME=my_template" in proc.stdout
    assert "--build-arg WORKER_NAME=my_worker" in proc.stdout
    assert "runpod/templates/my_template/Dockerfile" in proc.stdout


def test_make_worker_build_dry_run_reads_worker_and_template_from_config(repo_root: Path, tmp_path: Path) -> None:
    custom_cfg = tmp_path / "publisher-config.toml"
    custom_cfg.write_text(
        "\n".join(
            [
                "[runpod]",
                'worker_name = "alpha_worker"',
                'template_name = "beta_template"',
                "",
            ]
        )
    )
    proc = subprocess.run(
        [
            "make",
            "-C",
            str(repo_root),
            "-n",
            "worker-build",
            f"CONFIG={custom_cfg}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0
    assert "--build-arg TEMPLATE_NAME=beta_template" in proc.stdout
    assert "--build-arg WORKER_NAME=alpha_worker" in proc.stdout
    assert "runpod/templates/beta_template/Dockerfile" in proc.stdout


def test_worker_template_files_exist(repo_root: Path) -> None:
    assert (repo_root / "runpod/templates/runpod_worker/Dockerfile").exists()
    assert (repo_root / "runpod/templates/runpod_worker/handler_entrypoint.py").exists()
    assert (repo_root / "runpod/workers/runpod_worker.py").exists()
