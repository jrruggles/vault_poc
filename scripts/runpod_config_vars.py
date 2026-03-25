#!/usr/bin/env python3
"""Read Runpod build variable values from publisher-config.toml."""

from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path


def _read_value(config_path: Path, key: str, default: str) -> str:
    if not config_path.exists():
        return default
    with config_path.open("rb") as f:
        data = tomllib.load(f)
    runpod = data.get("runpod", {})
    if not isinstance(runpod, dict):
        return default
    value = str(runpod.get(key, "")).strip()
    return value or default


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--key", required=True, choices=["worker_name", "template_name"])
    parser.add_argument("--default", required=True)
    args = parser.parse_args()

    value = _read_value(Path(args.config).expanduser().resolve(), args.key, args.default)
    sys.stdout.write(value)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
