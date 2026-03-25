from __future__ import annotations

import os

import pytest

from video_admin_runpod import RunpodClient
from video_admin_runpod import evaluate_runpod_verification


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
        pytest.skip("missing required env vars for live Runpod test: " + ", ".join(missing))
    return values


@pytest.mark.live
def test_runpod_submit_and_poll_live() -> None:
    required = _required_many(["RUNPOD_API_KEY", "RUNPOD_ENDPOINT_ID", "LIVE_RUNPOD_VIDEO_URL"])
    api_key = required["RUNPOD_API_KEY"]
    endpoint_id = required["RUNPOD_ENDPOINT_ID"]
    video_url = required["LIVE_RUNPOD_VIDEO_URL"]

    client = RunpodClient(
        api_key=api_key,
        endpoint_id=endpoint_id,
        api_base=os.getenv("RUNPOD_API_BASE", "https://api.runpod.ai/v2").rstrip("/"),
    )
    contract = {"method": "decode_min_seconds", "min_playable_seconds": 1.0}

    submit = client.submit_job(
        video_url=video_url,
        verification_contract=contract,
        extra_input={"validate": True},
    )
    job_id = str(submit.get("id") or submit.get("jobId") or "").strip()
    assert job_id

    timeout_seconds = int(os.getenv("LIVE_RUNPOD_TIMEOUT_SECONDS", "300"))
    poll = client.poll_job(job_id=job_id, poll_interval_seconds=5, timeout_seconds=timeout_seconds)
    assert not poll.get("timed_out", False), poll

    status = str(poll.get("status", "")).upper()
    assert status in {"COMPLETED", "FAILED", "CANCELED", "TIMED_OUT"}

    verification = evaluate_runpod_verification(poll.get("last_status", {}), contract)
    assert isinstance(verification, dict)
