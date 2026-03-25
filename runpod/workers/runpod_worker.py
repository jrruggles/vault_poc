#!/usr/bin/env python3
"""Runpod worker reference using consumer-only runtime dependencies.

Expected input:
{
  "video_url": "https://...",
  "consumer_config_path": "./consumer-config.toml",
  "validate": true,
  "verification": {
    "method": "decode_min_seconds",
    "min_playable_seconds": 1.0
  }
}
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from video_consumer import download_video_for_job
from video_consumer import resolve_video_url
from video_consumer import validate_downloaded_video


def handler(event: dict[str, Any]) -> dict[str, Any]:
    payload = event.get("input", event)
    consumer_config_path_raw = payload.get("consumer_config_path", "./consumer-config.toml")
    consumer_config_path = Path(str(consumer_config_path_raw)).expanduser().resolve()
    should_validate = bool(payload.get("validate", True))

    try:
        source = resolve_video_url(
            video_url=payload.get("video_url"),
            consumer_config_path=consumer_config_path,
        )
    except RuntimeError as exc:
        return {"ok": False, "error": str(exc)}

    verification = payload.get("verification", {})
    method = verification.get("method", "decode_min_seconds")
    min_seconds = float(verification.get("min_playable_seconds", 1.0))

    with tempfile.TemporaryDirectory() as td:
        dst = Path(td) / "source_video.mp4"
        try:
            download = download_video_for_job(source["video_url"], dst)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"Download failed: {exc}"}

        response: dict[str, Any] = {
            "ok": True,
            "source": {
                "source": source.get("source", ""),
                "consumer_config_path": source.get("consumer_config_path", ""),
                "asset_id": source.get("asset_id", ""),
                "object_key": source.get("object_key", ""),
                "expires_at_utc": source.get("expires_at_utc", ""),
            },
            "download": download,
            "validation_requested": should_validate,
        }

        if not should_validate:
            return response

        verification_result = validate_downloaded_video(
            dst,
            method=str(method),
            min_playable_seconds=min_seconds,
        )
        response["verification"] = verification_result
        response["ok"] = bool(verification_result.get("ok"))
        return {
            **response,
        }


if __name__ == "__main__":
    # Tiny local smoke example.
    sample = {
        "input": {
            "video_url": "https://example.invalid/video.mp4",
            "verification": {"method": "decode_min_seconds", "min_playable_seconds": 1.0},
        }
    }
    print("Reference Runpod worker script ready.")
    print("Deploy this file as your endpoint handler and remove this __main__ block if preferred.")
