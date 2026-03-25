from __future__ import annotations

from video_admin_runpod import RunpodClient
from video_admin_runpod import evaluate_runpod_verification


def test_runpod_poll_job_terminal_state(monkeypatch) -> None:
    client = RunpodClient(api_key="x", endpoint_id="e")
    calls = {"n": 0}

    def _fake_status(_job_id: str):
        calls["n"] += 1
        if calls["n"] < 2:
            return {"status": "IN_PROGRESS"}
        return {"status": "COMPLETED", "output": {"verification": {"ok": True, "method": "decode_min_seconds", "min_playable_seconds": 1.0}}}

    monkeypatch.setattr(client, "job_status", _fake_status)
    result = client.poll_job(job_id="job-1", poll_interval_seconds=1, timeout_seconds=5)
    assert result["timed_out"] is False
    assert result["status"] == "COMPLETED"
    assert result["attempts"] >= 2


def test_evaluate_runpod_verification_matches_contract() -> None:
    contract = {"method": "decode_min_seconds", "min_playable_seconds": 1.0}
    status_payload = {
        "status": "COMPLETED",
        "output": {
            "verification": {
                "ok": True,
                "method": "decode_min_seconds",
                "min_playable_seconds": 1.0,
            }
        },
    }
    result = evaluate_runpod_verification(status_payload, contract)
    assert result["ok"] is True
    assert result["contract_matches"] is True
