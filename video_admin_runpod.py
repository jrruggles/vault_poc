#!/usr/bin/env python3
"""Runpod API client and verification helpers."""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import requests


class RunpodError(RuntimeError):
    pass


@dataclass
class RunpodClient:
    api_key: str
    endpoint_id: str
    api_base: str = "https://api.runpod.ai/v2"
    pause_endpoint_url: str = ""

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> "RunpodClient":
        runpod = config.get("runpod", {})
        api_key = str(runpod.get("api_key", "")).strip()
        endpoint_id = str(runpod.get("endpoint_id", "")).strip()
        api_base = str(runpod.get("api_base", "https://api.runpod.ai/v2")).strip().rstrip("/")
        pause_endpoint_url = str(runpod.get("pause_endpoint_url", "")).strip()

        if not api_key:
            raise RunpodError("Missing runpod.api_key (or RUNPOD_API_KEY env var).")
        if not endpoint_id:
            raise RunpodError("Missing runpod.endpoint_id in publisher-config.toml")
        return cls(
            api_key=api_key,
            endpoint_id=endpoint_id,
            api_base=api_base,
            pause_endpoint_url=pause_endpoint_url,
        )

    @property
    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    @staticmethod
    def _requests_module() -> "requests":
        try:
            import requests  # type: ignore
        except ImportError as exc:
            raise RunpodError("Runpod operations require requests. Install with: pip install -r requirements.txt") from exc
        return requests

    @staticmethod
    def _safe_json(resp: Any) -> dict[str, Any]:
        try:
            body = resp.json()
        except Exception:
            return {"text": str(getattr(resp, "text", ""))[:500]}
        if isinstance(body, dict):
            return body
        return {"data": body}

    def _url(self, suffix: str) -> str:
        return f"{self.api_base}/{self.endpoint_id}/{suffix.lstrip('/')}"

    def _request(self, method: str, suffix: str, *, json_payload: dict[str, Any] | None = None) -> dict[str, Any]:
        requests = self._requests_module()
        url = self._url(suffix)
        resp = requests.request(method, url, headers=self._headers, json=json_payload, timeout=60)
        resp.raise_for_status()
        return self._safe_json(resp)

    def submit_job(self, video_url: str, verification_contract: dict[str, Any], extra_input: dict[str, Any] | None = None) -> dict[str, Any]:
        payload_input: dict[str, Any] = {"video_url": video_url, "verification": verification_contract}
        if extra_input:
            payload_input.update(extra_input)
        payload = {"input": payload_input}
        return self._request("POST", "run", json_payload=payload)

    def job_status(self, job_id: str) -> dict[str, Any]:
        return self._request("GET", f"status/{job_id}")

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        return self._request("POST", f"cancel/{job_id}")

    def pause_endpoint_if_configured(self) -> dict[str, Any]:
        if not self.pause_endpoint_url:
            return {"attempted": False, "reason": "No runpod.pause_endpoint_url configured"}
        requests = self._requests_module()
        resp = requests.post(self.pause_endpoint_url, headers=self._headers, timeout=60)
        body = self._safe_json(resp)
        return {"attempted": True, "status_code": resp.status_code, "ok": resp.ok, "response": body}

    def poll_job(
        self,
        job_id: str,
        poll_interval_seconds: int = 5,
        timeout_seconds: int = 300,
    ) -> dict[str, Any]:
        start = time.time()
        attempts = 0
        last_status: dict[str, Any] = {}
        terminal_states = {"COMPLETED", "FAILED", "CANCELED", "TIMED_OUT"}

        while True:
            attempts += 1
            last_status = self.job_status(job_id)
            status = str(last_status.get("status", "")).upper()
            if status in terminal_states:
                return {
                    "job_id": job_id,
                    "status": status,
                    "attempts": attempts,
                    "timed_out": False,
                    "last_status": last_status,
                }
            if time.time() - start >= timeout_seconds:
                return {
                    "job_id": job_id,
                    "status": status or "TIMEOUT",
                    "attempts": attempts,
                    "timed_out": True,
                    "last_status": last_status,
                }
            time.sleep(max(1, int(poll_interval_seconds)))


def evaluate_runpod_verification(status_payload: dict[str, Any], expected_contract: dict[str, Any]) -> dict[str, Any]:
    output = status_payload.get("output") if isinstance(status_payload, dict) else None
    verification = output.get("verification") if isinstance(output, dict) else None
    if not isinstance(verification, dict):
        return {
            "contract_present": False,
            "contract_matches": False,
            "ok": False,
            "details": "Runpod output.verification missing; ensure worker returns verification result.",
            "expected_contract": expected_contract,
        }

    method_matches = verification.get("method") == expected_contract.get("method")
    min_seconds_matches = float(verification.get("min_playable_seconds", -1)) == float(
        expected_contract.get("min_playable_seconds", -2)
    )
    ok = bool(verification.get("ok")) and method_matches and min_seconds_matches
    return {
        "contract_present": True,
        "contract_matches": method_matches and min_seconds_matches,
        "ok": ok,
        "details": "Runpod verification matches local contract" if ok else "Verification mismatch or failed check",
        "expected_contract": expected_contract,
        "runpod_verification": verification,
    }
