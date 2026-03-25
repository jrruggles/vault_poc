#!/usr/bin/env python3
"""Configuration model and loaders for video workflow CLI."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from video_consumer import ConsumerConfig
from video_consumer import verification_contract

class ConfigError(RuntimeError):
    pass


@dataclass
class VideoConfig:
    raw: dict[str, Any]
    warnings: list[str]
    config_path: Path

    @property
    def default_video(self) -> Path | None:
        path = self.raw.get("app", {}).get("default_video", "").strip()
        return Path(path).expanduser().resolve() if path else None

    @property
    def default_asset_id(self) -> str:
        return self.raw.get("app", {}).get("default_asset_id", "").strip()

    @property
    def runpod_config_path(self) -> Path:
        path = self.raw.get("app", {}).get("runpod_config_path", str(default_aim_config_dir() / "consumer-config.toml"))
        return Path(path).expanduser().resolve()

    @property
    def publisher_secrets_path(self) -> Path:
        path = self.raw.get("app", {}).get(
            "publisher_secrets_path",
            str(default_aim_config_dir() / "publisher-secrets.toml"),
        )
        return Path(path).expanduser().resolve()

    @property
    def upload_mode(self) -> str:
        return self.raw.get("workflow", {}).get("upload_mode", "local").strip().lower()

    @property
    def run_job_mode(self) -> str:
        mode = self.raw.get("workflow", {}).get("run_job_mode", "local").strip().lower()
        if mode == "cloud_runpod":
            return "cloudrunpod"
        return mode

    @property
    def download_mode(self) -> str:
        return self.raw.get("workflow", {}).get("download_mode", "local").strip().lower()

    @property
    def local_storage_dir(self) -> Path:
        path = self.raw.get("local", {}).get("storage_dir", "./.local_storage")
        return Path(path).expanduser().resolve()

    @property
    def local_jobs_file(self) -> Path:
        path = self.raw.get("local", {}).get("jobs_file", "./.local_jobs.json")
        return Path(path).expanduser().resolve()

    @property
    def local_signing_secret(self) -> str:
        return self.raw.get("local", {}).get("signing_secret", "CHANGE_ME")

    @property
    def local_url_ttl_seconds(self) -> int:
        return int(self.raw.get("local", {}).get("url_ttl_seconds", 1800))


def default_aim_config_dir() -> Path:
    env = os.getenv("AIM_CONFIG_DIR", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / ".aim-config").resolve()


def _is_sensitive_key(section: str, key: str) -> bool:
    return (section, key) in {
        ("cloudflare", "access_key_id"),
        ("cloudflare", "secret_access_key"),
        ("runpod", "api_key"),
        ("runpod", "pause_endpoint_url"),
    }


_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$")


def _require_safe_name(value: str, label: str) -> str:
    name = value.strip()
    if not name:
        raise ConfigError(f"Missing runpod.{label}")
    if not _SAFE_NAME_RE.fullmatch(name):
        raise ConfigError(
            f"Invalid runpod.{label}: {name!r}. Allowed chars: letters, numbers, '_', '-', '.'."
        )
    return name


def _merge_sensitive(base: dict[str, Any], overlay: dict[str, Any]) -> None:
    for section, key in [
        ("cloudflare", "access_key_id"),
        ("cloudflare", "secret_access_key"),
        ("runpod", "api_key"),
        ("runpod", "pause_endpoint_url"),
    ]:
        value = overlay.get(section, {}).get(key)
        if value not in ("", None):
            base.setdefault(section, {})[key] = value


def _detect_local_sensitive(data: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    for section, values in data.items():
        if not isinstance(values, dict):
            continue
        for key, value in values.items():
            if _is_sensitive_key(section, key) and str(value or "").strip():
                warnings.append(f"Sensitive value in repo config: [{section}].{key}")
    return warnings


def load_config(config_path: Path) -> VideoConfig:
    if not config_path.exists():
        raise ConfigError(f"Config file not found: {config_path}")

    with config_path.open("rb") as f:
        base_data = tomllib.load(f)
    data = dict(base_data)

    app = data.setdefault("app", {})
    if not app.get("runpod_config_path"):
        app["runpod_config_path"] = str(default_aim_config_dir() / "consumer-config.toml")
    if not app.get("publisher_secrets_path"):
        app["publisher_secrets_path"] = str(default_aim_config_dir() / "publisher-secrets.toml")

    warnings: list[str] = []
    warnings.extend(_detect_local_sensitive(base_data))

    # Merge secrets file (if present) before env vars.
    secrets_path = Path(str(app["publisher_secrets_path"])).expanduser().resolve()
    if secrets_path.exists():
        with secrets_path.open("rb") as f:
            secret_data = tomllib.load(f)
        _merge_sensitive(data, secret_data)
    else:
        warnings.append(f"Publisher secrets file not found: {secrets_path}")

    cloudflare = data.setdefault("cloudflare", {})
    runpod = data.setdefault("runpod", {})
    cloudflare["access_key_id"] = os.getenv("CLOUDFLARE_R2_ACCESS_KEY_ID", cloudflare.get("access_key_id", ""))
    cloudflare["secret_access_key"] = os.getenv(
        "CLOUDFLARE_R2_SECRET_ACCESS_KEY",
        cloudflare.get("secret_access_key", ""),
    )
    runpod["api_key"] = os.getenv("RUNPOD_API_KEY", runpod.get("api_key", ""))

    runpod_cfg = Path(str(app["runpod_config_path"])).expanduser().resolve()
    if runpod_cfg.is_relative_to(config_path.parent):
        warnings.append(
            f"consumer-config path is inside repo: {runpod_cfg}. Recommend using {default_aim_config_dir()}."
        )

    return VideoConfig(raw=data, warnings=warnings, config_path=config_path.resolve())


def resolve_video_path(config: VideoConfig, cli_video: str | None) -> Path:
    if cli_video:
        return Path(cli_video).expanduser().resolve()
    if config.default_video:
        return config.default_video
    raise ConfigError("No video provided. Pass --video or set app.default_video in publisher-config.toml")


def validate_config(config: VideoConfig) -> dict[str, Any]:
    allowed_upload = {"local", "local_to_cloudflare"}
    allowed_run_job = {"local", "cloudrunpod"}
    allowed_download = {"local", "cloudflare_to_local"}
    if config.upload_mode not in allowed_upload:
        raise ConfigError(f"workflow.upload_mode must be one of: {', '.join(sorted(allowed_upload))}")
    if config.run_job_mode not in allowed_run_job:
        raise ConfigError(f"workflow.run_job_mode must be one of: {', '.join(sorted(allowed_run_job))}")
    if config.download_mode not in allowed_download:
        raise ConfigError(f"workflow.download_mode must be one of: {', '.join(sorted(allowed_download))}")

    summary: dict[str, Any] = {
        "workflow": {
            "upload_mode": config.upload_mode,
            "run_job_mode": config.run_job_mode,
            "download_mode": config.download_mode,
        },
        "runpod_config_path": str(config.runpod_config_path),
        "local_storage_dir": str(config.local_storage_dir),
        "local_jobs_file": str(config.local_jobs_file),
        "default_video": str(config.default_video) if config.default_video else "",
        "default_asset_id": config.default_asset_id,
        "publisher_secrets_path": str(config.publisher_secrets_path),
        "verification_contract": verification_contract(config.raw),
        "warnings": list(config.warnings),
    }

    if config.upload_mode == "local_to_cloudflare":
        cloudflare = config.raw.get("cloudflare", {})
        required_cf = ["account_id", "bucket", "access_key_id", "secret_access_key"]
        missing_cf = [k for k in required_cf if not cloudflare.get(k)]
        if missing_cf:
            raise ConfigError(f"Cloudflare upload mode missing cloudflare config: {', '.join(missing_cf)}")
        summary["cloudflare_bucket"] = cloudflare["bucket"]

    if config.download_mode == "cloudflare_to_local":
        cloudflare = config.raw.get("cloudflare", {})
        required_cf = ["account_id", "bucket", "access_key_id", "secret_access_key"]
        missing_cf = [k for k in required_cf if not cloudflare.get(k)]
        if missing_cf:
            raise ConfigError(f"Cloudflare download mode missing cloudflare config: {', '.join(missing_cf)}")
        summary["cloudflare_bucket"] = cloudflare["bucket"]

    if config.run_job_mode == "local" and config.download_mode == "cloudflare_to_local":
        try:
            presign = ConsumerConfig.load(config.runpod_config_path).get_valid_source(min_remaining_seconds=0)
        except RuntimeError as exc:
            raise ConfigError(str(exc)) from exc
        summary["runpod_source"] = {
            "object_key": presign["object_key"],
            "expires_at_utc": presign["expires_at_utc"],
        }

    if config.run_job_mode == "cloudrunpod":
        try:
            presign = ConsumerConfig.load(config.runpod_config_path).get_valid_source(min_remaining_seconds=0)
        except RuntimeError as exc:
            raise ConfigError(str(exc)) from exc
        summary["runpod_source"] = {
            "object_key": presign["object_key"],
            "expires_at_utc": presign["expires_at_utc"],
        }
        runpod = config.raw.get("runpod", {})
        if not runpod.get("api_key"):
            raise ConfigError("Cloud Runpod mode missing runpod.api_key (or RUNPOD_API_KEY env var)")
        if not runpod.get("endpoint_id"):
            raise ConfigError("Cloud Runpod mode missing runpod.endpoint_id")
        worker_name = _require_safe_name(str(runpod.get("worker_name", "runpod_worker")), "worker_name")
        template_name = _require_safe_name(str(runpod.get("template_name", "runpod_worker")), "template_name")
        summary["runpod_worker_name"] = worker_name
        summary["runpod_template_name"] = template_name
        summary["runpod_endpoint_id"] = runpod["endpoint_id"]

    return summary


def _toml_quote(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\"", "\\\"")


def _ensure_app_key(config_text: str, key: str, value: str) -> str:
    pattern = re.compile(r"(?m)^(\[app\]\n(?:[^\[]|\n)*?)$")
    if "[app]" not in config_text:
        return f"[app]\n{key} = \"{_toml_quote(value)}\"\n\n" + config_text

    lines = config_text.splitlines()
    app_start = None
    app_end = len(lines)
    for i, line in enumerate(lines):
        if line.strip() == "[app]":
            app_start = i
            continue
        if app_start is not None and line.startswith("[") and line.endswith("]"):
            app_end = i
            break
    if app_start is None:
        return config_text

    key_prefix = f"{key} = "
    for i in range(app_start + 1, app_end):
        if lines[i].strip().startswith(key_prefix):
            lines[i] = f'{key} = "{_toml_quote(value)}"'
            return "\n".join(lines) + "\n"

    lines.insert(app_end, f'{key} = "{_toml_quote(value)}"')
    return "\n".join(lines) + "\n"


def setup_external_config(config_path: Path, config_dir: Path | None = None) -> dict[str, Any]:
    """Create ~/.aim-config secrets files and point project config to them."""
    target_dir = (config_dir or default_aim_config_dir()).expanduser().resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    publisher_secrets_path = target_dir / "publisher-secrets.toml"
    consumer_config_path = target_dir / "consumer-config.toml"

    created: list[str] = []
    existing: list[str] = []
    if not publisher_secrets_path.exists():
        publisher_secrets_path.write_text(
            "\n".join(
                [
                    "# Private secrets for vault_poc. Do not commit.",
                    "[cloudflare]",
                    'access_key_id = ""',
                    'secret_access_key = ""',
                    "",
                    "[runpod]",
                    'api_key = ""',
                    'pause_endpoint_url = ""',
                    "",
                ]
            )
            + "\n"
        )
        os.chmod(publisher_secrets_path, 0o600)
        created.append(str(publisher_secrets_path))
    else:
        existing.append(str(publisher_secrets_path))

    if not consumer_config_path.exists():
        consumer = ConsumerConfig.load(consumer_config_path)
        consumer.save()
        os.chmod(consumer_config_path, 0o600)
        created.append(str(consumer_config_path))
    else:
        existing.append(str(consumer_config_path))

    project_text = config_path.read_text() if config_path.exists() else ""
    project_text = _ensure_app_key(project_text, "publisher_secrets_path", str(publisher_secrets_path))
    project_text = _ensure_app_key(project_text, "runpod_config_path", str(consumer_config_path))
    config_path.write_text(project_text)

    return {
        "ok": True,
        "config_dir": str(target_dir),
        "publisher_secrets_path": str(publisher_secrets_path),
        "consumer_config_path": str(consumer_config_path),
        "project_config_updated": str(config_path.resolve()),
        "created_files": created,
        "existing_files_preserved": existing,
        "required_env_vars": [
            "CLOUDFLARE_R2_ACCESS_KEY_ID",
            "CLOUDFLARE_R2_SECRET_ACCESS_KEY",
            "RUNPOD_API_KEY",
            "AIM_CONFIG_DIR (optional override)",
        ],
    }
