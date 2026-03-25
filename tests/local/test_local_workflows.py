from __future__ import annotations

from pathlib import Path


def test_upload_video_local_mode_command(run_cli, make_config, tmp_path: Path) -> None:
    cfg = make_config(upload_mode="local", run_job_mode="local", download_mode="local")
    code, payload, _, _ = run_cli(["--config", str(cfg), "upload-video"])
    assert code == 0
    assert payload is not None
    assert payload["mode"] == "local"
    object_key = payload["object_key"]
    stored_at = Path(payload["stored_at"])
    assert object_key.endswith("/source/input.mp4")
    assert stored_at.exists()


def test_run_job_local_mode_command(run_cli, make_config) -> None:
    cfg = make_config(upload_mode="local", run_job_mode="local", download_mode="local")
    code, payload, _, _ = run_cli(["--config", str(cfg), "run-job"])
    assert code == 0
    assert payload is not None
    assert payload["mode"] == "local"
    assert "job_id" in payload
    assert payload["status"] in {"COMPLETED", "FAILED"}
