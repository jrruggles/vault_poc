from __future__ import annotations

from pathlib import Path


def test_help_short_and_full(run_cli) -> None:
    code_h, _, out_h, _ = run_cli(["-h"])
    code_full, _, out_full, _ = run_cli(["--help"])
    code_alias, _, out_alias, _ = run_cli(["-help"])

    assert code_h == 0
    assert "1. Supported commands:" in out_h
    assert "2. Environment variables:" in out_h
    assert "3. Options:" in out_h

    assert code_full == 0
    assert "3. Command details:" in out_full
    assert "[--video PATH]" in out_full

    assert code_alias == 0
    assert out_alias == out_full


def test_setup_config_creates_then_preserves(run_cli, tmp_path: Path, make_config) -> None:
    cfg = make_config()
    target_dir = tmp_path / "aim-config"

    code1, payload1, _, _ = run_cli(["--config", str(cfg), "setup-config", "--config-dir", str(target_dir)])
    assert code1 == 0
    assert payload1 and payload1["ok"] is True
    assert str(target_dir / "publisher-secrets.toml") in payload1["created_files"]
    assert str(target_dir / "consumer-config.toml") in payload1["created_files"]

    code2, payload2, _, _ = run_cli(["--config", str(cfg), "setup-config", "--config-dir", str(target_dir)])
    assert code2 == 0
    assert payload2 and payload2["ok"] is True
    assert payload2["created_files"] == []
    assert str(target_dir / "publisher-secrets.toml") in payload2["existing_files_preserved"]


def test_validate_config_rejects_invalid_modes(run_cli, make_config) -> None:
    cfg = make_config(upload_mode="invalid-mode")
    code, payload, _, _ = run_cli(["--config", str(cfg), "validate-config"])
    assert code == 1
    assert payload and "workflow.upload_mode must be one of" in payload["error"]
