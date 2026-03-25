from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark every non-live test with `not_live` for simple `-m not_live` selection."""
    for item in items:
        if "live" not in item.keywords:
            item.add_marker(pytest.mark.not_live)


@pytest.fixture
def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


@pytest.fixture
def run_cli(repo_root: Path):
    def _run(args: list[str], *, cwd: Path | None = None) -> tuple[int, dict[str, Any] | None, str, str]:
        cmd = [sys.executable, str(repo_root / "main.py"), *args]
        proc = subprocess.run(
            cmd,
            cwd=str(cwd or repo_root),
            capture_output=True,
            text=True,
            check=False,
        )
        payload: dict[str, Any] | None = None
        text = (proc.stdout or proc.stderr or "").strip()
        if text:
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                payload = None
        return proc.returncode, payload, proc.stdout, proc.stderr

    return _run


def _q(path: Path) -> str:
    return str(path).replace("\\", "\\\\")


@pytest.fixture
def make_config(tmp_path: Path):
    def _make(
        *,
        upload_mode: str = "local",
        run_job_mode: str = "local",
        download_mode: str = "local",
        default_video: Path | None = None,
    ) -> Path:
        video = default_video or (tmp_path / "videos" / "sample.mp4")
        video.parent.mkdir(parents=True, exist_ok=True)
        if not video.exists():
            video.write_bytes(b"not-empty-video-content")

        cfg = tmp_path / "publisher-config.toml"
        cfg.write_text(
            "\n".join(
                [
                    "[app]",
                    f'default_video = "{_q(video)}"',
                    'default_asset_id = "count-source"',
                    f'runpod_config_path = "{_q(tmp_path / "consumer-config.toml")}"',
                    f'publisher_secrets_path = "{_q(tmp_path / "publisher-secrets.toml")}"',
                    "",
                    "[workflow]",
                    f'upload_mode = "{upload_mode}"',
                    f'run_job_mode = "{run_job_mode}"',
                    f'download_mode = "{download_mode}"',
                    "",
                    "[local]",
                    f'storage_dir = "{_q(tmp_path / ".local_storage")}"',
                    f'jobs_file = "{_q(tmp_path / ".local_jobs.json")}"',
                    'signing_secret = "test-secret"',
                    "url_ttl_seconds = 1800",
                    "",
                    "[cloudflare]",
                    'account_id = "test-account"',
                    'bucket = "video-assets"',
                    'endpoint_url = "https://example.invalid"',
                    'region = "auto"',
                    'access_key_id = ""',
                    'secret_access_key = ""',
                    "url_ttl_seconds = 1800",
                    "",
                    "[runpod]",
                    'api_key = ""',
                    'api_base = "https://api.runpod.ai/v2"',
                    'endpoint_id = "test-endpoint"',
                    'pause_endpoint_url = ""',
                    "",
                    "[verification]",
                    'method = "decode_min_seconds"',
                    "min_playable_seconds = 1.0",
                    "",
                ]
            )
            + "\n"
        )
        return cfg

    return _make
