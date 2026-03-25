from __future__ import annotations

import os

import pytest


LIVE_REQUIRED_ENV_VARS = [
    "CLOUDFLARE_R2_ACCOUNT_ID",
    "CLOUDFLARE_R2_BUCKET",
    "CLOUDFLARE_R2_ACCESS_KEY_ID",
    "CLOUDFLARE_R2_SECRET_ACCESS_KEY",
    "LIVE_CLOUDFLARE_OBJECT_KEY",
    "RUNPOD_API_KEY",
    "RUNPOD_ENDPOINT_ID",
    "LIVE_RUNPOD_VIDEO_URL",
]


def pytest_report_header(config: pytest.Config) -> str | None:
    if os.getenv("RUN_LIVE_TESTS") != "1":
        return "live tests disabled (set RUN_LIVE_TESTS=1 to enable)"
    missing = [name for name in LIVE_REQUIRED_ENV_VARS if not os.getenv(name, "").strip()]
    if missing:
        return (
            "live tests enabled; missing env vars detected (some live tests will skip): "
            + ", ".join(missing)
        )
    return "live tests enabled; required env vars present"


def pytest_runtest_setup(item: pytest.Item) -> None:
    if "live" in item.keywords and os.getenv("RUN_LIVE_TESTS") != "1":
        pytest.skip("live tests are disabled (set RUN_LIVE_TESTS=1 to enable)")
