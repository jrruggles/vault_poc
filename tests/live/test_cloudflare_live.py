from __future__ import annotations

import os
from pathlib import Path

import pytest

from video_consumer import download_to_local
from video_publisher import presign_download_cloudflare


def _required_many(names: list[str]) -> dict[str, str]:
    values: dict[str, str] = {}
    missing: list[str] = []
    for name in names:
        value = os.getenv(name, "").strip()
        if not value:
            missing.append(name)
        else:
            values[name] = value
    if missing:
        pytest.skip("missing required env vars for live Cloudflare test: " + ", ".join(missing))
    return values


@pytest.mark.live
def test_cloudflare_presign_and_download_live(tmp_path: Path) -> None:
    required = _required_many(
        [
            "CLOUDFLARE_R2_ACCOUNT_ID",
            "CLOUDFLARE_R2_BUCKET",
            "CLOUDFLARE_R2_ACCESS_KEY_ID",
            "CLOUDFLARE_R2_SECRET_ACCESS_KEY",
            "LIVE_CLOUDFLARE_OBJECT_KEY",
        ]
    )
    account_id = required["CLOUDFLARE_R2_ACCOUNT_ID"]
    bucket = required["CLOUDFLARE_R2_BUCKET"]
    access_key_id = required["CLOUDFLARE_R2_ACCESS_KEY_ID"]
    secret_access_key = required["CLOUDFLARE_R2_SECRET_ACCESS_KEY"]
    object_key = required["LIVE_CLOUDFLARE_OBJECT_KEY"]

    cloudflare = {
        "account_id": account_id,
        "bucket": bucket,
        "access_key_id": access_key_id,
        "secret_access_key": secret_access_key,
        "endpoint_url": os.getenv("CLOUDFLARE_R2_ENDPOINT_URL", f"https://{account_id}.r2.cloudflarestorage.com"),
        "region": os.getenv("CLOUDFLARE_R2_REGION", "auto"),
        "url_ttl_seconds": int(os.getenv("LIVE_CLOUDFLARE_URL_TTL_SECONDS", "300")),
    }

    presign = presign_download_cloudflare(object_key=object_key, cloudflare=cloudflare)
    assert presign["download_url"].startswith("http")
    assert int(presign["expires_in_seconds"]) > 0

    downloaded = download_to_local(presign["download_url"], tmp_path / "live-download.mp4", timeout_seconds=120)
    assert downloaded["size_bytes"] > 0
