from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def test_test_main_init_env_prints_exports(tmp_path: Path, repo_root: Path) -> None:
    config = tmp_path / "publisher-config.toml"
    config.write_text(
        "\n".join(
            [
                "[cloudflare]",
                'account_id = "acct-1"',
                'bucket = "video-assets"',
                'endpoint_url = "https://example.invalid"',
                'region = "auto"',
                "",
                "[runpod]",
                'endpoint_id = "ep-1"',
                'api_base = "https://api.runpod.ai/v2"',
                "",
            ]
        )
        + "\n"
    )

    secrets = tmp_path / "publisher-secrets.toml"
    secrets.write_text(
        "\n".join(
            [
                "[cloudflare]",
                'access_key_id = "cf-ak"',
                'secret_access_key = "cf-sk"',
                "",
                "[runpod]",
                'api_key = "rp-key"',
                "",
            ]
        )
        + "\n"
    )

    proc = subprocess.run(
        [
            sys.executable,
            str(repo_root / "tests" / "test-main.py"),
            "init-env",
            "--config",
            str(config),
            "--secrets",
            str(secrets),
            "--include-live-templates",
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(repo_root),
    )

    assert proc.returncode == 0
    out = proc.stdout
    assert 'export CLOUDFLARE_R2_ACCESS_KEY_ID="cf-ak"' in out
    assert 'export CLOUDFLARE_R2_SECRET_ACCESS_KEY="cf-sk"' in out
    assert 'export RUNPOD_API_KEY="rp-key"' in out
    assert 'export CLOUDFLARE_R2_ACCOUNT_ID="acct-1"' in out
    assert 'export RUNPOD_ENDPOINT_ID="ep-1"' in out
    assert 'export RUN_LIVE_TESTS="1"' in out

