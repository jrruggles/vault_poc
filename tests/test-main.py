#!/usr/bin/env python3
"""Test helper CLI utilities.

Currently supports:
- init-env: print shell exports from publisher config + secrets files.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import tomllib


def _load_toml(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("rb") as f:
        data = tomllib.load(f)
    if isinstance(data, dict):
        return data
    return {}


def _safe_export(name: str, value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'export {name}="{escaped}"'


def cmd_init_env(config_path: Path, secrets_path: Path, include_live_templates: bool) -> int:
    config = _load_toml(config_path)
    secrets = _load_toml(secrets_path)

    cloud_cfg = config.get("cloudflare", {}) if isinstance(config.get("cloudflare"), dict) else {}
    runpod_cfg = config.get("runpod", {}) if isinstance(config.get("runpod"), dict) else {}
    cloud_secret = secrets.get("cloudflare", {}) if isinstance(secrets.get("cloudflare"), dict) else {}
    runpod_secret = secrets.get("runpod", {}) if isinstance(secrets.get("runpod"), dict) else {}

    values = {
        "CLOUDFLARE_R2_ACCESS_KEY_ID": str(cloud_secret.get("access_key_id", "")).strip(),
        "CLOUDFLARE_R2_SECRET_ACCESS_KEY": str(cloud_secret.get("secret_access_key", "")).strip(),
        "RUNPOD_API_KEY": str(runpod_secret.get("api_key", "")).strip(),
        "CLOUDFLARE_R2_ACCOUNT_ID": str(cloud_cfg.get("account_id", "")).strip(),
        "CLOUDFLARE_R2_BUCKET": str(cloud_cfg.get("bucket", "")).strip(),
        "CLOUDFLARE_R2_ENDPOINT_URL": str(cloud_cfg.get("endpoint_url", "")).strip(),
        "CLOUDFLARE_R2_REGION": str(cloud_cfg.get("region", "")).strip(),
        "RUNPOD_ENDPOINT_ID": str(runpod_cfg.get("endpoint_id", "")).strip(),
        "RUNPOD_API_BASE": str(runpod_cfg.get("api_base", "")).strip(),
    }

    print("# copy/paste into your shell")
    print(_safe_export("AIM_CONFIG_DIR", str(secrets_path.parent)))
    for key, value in values.items():
        if value:
            print(_safe_export(key, value))

    if include_live_templates:
        print("# optional live test variables (fill values)")
        print(_safe_export("RUN_LIVE_TESTS", "1"))
        print('export LIVE_CLOUDFLARE_OBJECT_KEY="count-source/source/input.mp4"')
        print('export LIVE_RUNPOD_VIDEO_URL="<paste-presigned-url-here>"')

    if not config_path.exists():
        print(f"# warning: config not found: {config_path}")
    if not secrets_path.exists():
        print(f"# warning: secrets not found: {secrets_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="test helper CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init-env", help="Print environment exports from config+secrets")
    init.add_argument("--config", default="publisher-config.toml", help="Path to publisher-config.toml")
    init.add_argument(
        "--secrets",
        default=str(Path.home() / ".aim-config" / "publisher-secrets.toml"),
        help="Path to publisher-secrets.toml",
    )
    init.add_argument(
        "--include-live-templates",
        action="store_true",
        help="Also print template exports for live pytest variables",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "init-env":
        return cmd_init_env(
            config_path=Path(args.config).expanduser().resolve(),
            secrets_path=Path(args.secrets).expanduser().resolve(),
            include_live_templates=bool(args.include_live_templates),
        )
    raise ValueError(f"Unsupported command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
