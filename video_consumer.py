#!/usr/bin/env python3
"""Shared video download + verification helpers for local and Runpod flows."""

from __future__ import annotations

import math
import json
import tempfile
import tomllib
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from typing import TYPE_CHECKING
from urllib.request import urlopen

if TYPE_CHECKING:
    from video_config import VideoConfig


def verification_contract(config: dict[str, Any]) -> dict[str, Any]:
    verification = config.get("verification", {})
    return {
        "method": verification.get("method", "decode_min_seconds"),
        "min_playable_seconds": float(verification.get("min_playable_seconds", 1.0)),
    }


def download_to_local(url: str, destination: Path, timeout_seconds: int = 120) -> dict[str, Any]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        import requests  # type: ignore

        with requests.get(url, timeout=timeout_seconds, stream=True) as resp:
            resp.raise_for_status()
            with destination.open("wb") as f:
                for chunk in resp.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
    except ImportError:
        # Stdlib fallback so local validation can run even when requests isn't installed.
        with urlopen(url, timeout=timeout_seconds) as resp, destination.open("wb") as f:  # noqa: S310
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                f.write(chunk)
    return {"downloaded_to": str(destination), "size_bytes": destination.stat().st_size}


def resolve_video_url(video_url: str | None, consumer_config_path: Path | None) -> dict[str, Any]:
    """Resolve a usable video URL from explicit input or consumer-config.toml."""
    explicit_url = str(video_url or "").strip()
    if explicit_url:
        return {
            "video_url": explicit_url,
            "source": "input.video_url",
            "consumer_config_path": str(consumer_config_path) if consumer_config_path else "",
        }

    if not consumer_config_path:
        raise RuntimeError("Missing input.video_url (or valid consumer_config_path)")

    source = ConsumerConfig.load(consumer_config_path).get_valid_source()
    return {
        "video_url": source["presigned_url"],
        "source": "consumer-config",
        "consumer_config_path": str(consumer_config_path),
        "asset_id": source.get("asset_id", ""),
        "object_key": source.get("object_key", ""),
        "expires_at_epoch": source.get("expires_at_epoch", 0),
        "expires_at_utc": source.get("expires_at_utc", ""),
        "seconds_remaining": source.get("seconds_remaining", 0),
    }


def download_video_for_job(
    video_url: str,
    destination: Path,
    timeout_seconds: int = 120,
) -> dict[str, Any]:
    """Download step only; can be used independently from validation."""
    return download_to_local(video_url, destination, timeout_seconds=timeout_seconds)


def validate_downloaded_video(
    video_path: Path,
    method: str = "decode_min_seconds",
    min_playable_seconds: float = 1.0,
) -> dict[str, Any]:
    """Validation step only; kept separate from download for reusable workflows."""
    if method != "decode_min_seconds":
        return {
            "ok": False,
            "method": method,
            "min_playable_seconds": float(min_playable_seconds),
            "details": f"Unsupported verification method: {method}",
        }

    result = playability_check(video_path, min_seconds=float(min_playable_seconds))
    result["method"] = method
    result["min_playable_seconds"] = float(min_playable_seconds)
    return result


def playability_check(video_path: Path, min_seconds: float = 1.0) -> dict[str, Any]:
    """Verify that at least min_seconds of video can be decoded."""
    if not video_path.exists() or not video_path.is_file():
        return {
            "checked_with": "imageio",
            "ok": False,
            "min_seconds_required": min_seconds,
            "details": f"file not found: {video_path}",
        }
    if video_path.stat().st_size <= 0:
        return {
            "checked_with": "imageio",
            "ok": False,
            "min_seconds_required": min_seconds,
            "details": f"file is empty: {video_path}",
        }

    try:
        import imageio  # type: ignore
    except ImportError as exc:
        return {
            "checked_with": "imageio",
            "ok": False,
            "min_seconds_required": min_seconds,
            "details": f"imageio not installed: {exc}",
        }

    try:
        reader = imageio.get_reader(str(video_path))
        meta = reader.get_meta_data() or {}
        fps = float(meta.get("fps") or 0.0)
        duration = float(meta.get("duration") or 0.0)
        target_frames = max(1, math.ceil(fps * min_seconds)) if fps > 0 else 24

        decoded_frames = 0
        for _ in reader:
            decoded_frames += 1
            if decoded_frames >= target_frames:
                break
        reader.close()

        duration_ok = True if duration <= 0 else duration >= min_seconds
        ok = decoded_frames >= target_frames and duration_ok
        return {
            "checked_with": "imageio",
            "ok": ok,
            "decoded_frames": decoded_frames,
            "target_frames": target_frames,
            "fps": fps,
            "duration_seconds": duration,
            "min_seconds_required": min_seconds,
            "details": "decoded at least one second" if ok else "could not decode one full second",
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "checked_with": "imageio",
            "ok": False,
            "min_seconds_required": min_seconds,
            "details": f"decoder error: {exc}",
        }


def _toml_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\"", "\\\"")


def _asset_id_from_object_key(object_key: str) -> str:
    key = object_key.strip("/")
    if not key:
        return ""
    return key.split("/", 1)[0]


@dataclass
class ConsumerConfig:
    path: Path
    source: dict[str, Any]
    runpod: dict[str, Any]

    @classmethod
    def load(cls, path: Path) -> "ConsumerConfig":
        """Load consumer-config.toml; return empty sections if file is absent."""
        if not path.exists():
            return cls(path=path, source={}, runpod={})
        with path.open("rb") as f:
            data = tomllib.load(f)
        return cls(path=path, source=data.get("source", {}), runpod=data.get("runpod", {}))

    def set_source(self, object_key: str, presigned_url: str, expires_at_epoch: int) -> None:
        """Set source section with object key, pre-signed URL, and expiry metadata."""
        self.source = {
            "asset_id": _asset_id_from_object_key(object_key),
            "object_key": object_key,
            "presigned_url": presigned_url,
            "expires_at_epoch": int(expires_at_epoch),
            "expires_at_utc": datetime.fromtimestamp(int(expires_at_epoch), timezone.utc).isoformat(timespec="seconds"),
            "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    def set_runpod_job(self, job_id: str) -> None:
        """Set last submitted Runpod job id for command defaults (status/poll/stop)."""
        self.runpod = {
            "job_id": str(job_id),
            "job_updated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    def save(self) -> None:
        """Write current source/runpod sections to consumer-config.toml."""
        source = self.source or {}
        runpod = self.runpod or {}
        lines = [
            "# Generated by main.py create-pre-signed-url",
            "[source]",
            f"asset_id = \"{_toml_escape(str(source.get('asset_id', '')))}\"",
            f"object_key = \"{_toml_escape(str(source.get('object_key', '')))}\"",
            f"presigned_url = \"{_toml_escape(str(source.get('presigned_url', '')))}\"",
            f"expires_at_epoch = {int(source.get('expires_at_epoch', 0) or 0)}",
            f"expires_at_utc = \"{_toml_escape(str(source.get('expires_at_utc', '')))}\"",
            f"created_at_utc = \"{_toml_escape(str(source.get('created_at_utc', '')))}\"",
            "",
        ]
        if runpod:
            lines.extend(
                [
                    "[runpod]",
                    f"job_id = \"{_toml_escape(str(runpod.get('job_id', '')))}\"",
                    f"job_updated_at_utc = \"{_toml_escape(str(runpod.get('job_updated_at_utc', '')))}\"",
                    "",
                ]
            )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("\n".join(lines))

    def get_runpod_job_id(self) -> str:
        """Return stored runpod.job_id or raise if missing."""
        job_id = str(self.runpod.get("job_id", "")).strip()
        if not job_id:
            raise RuntimeError(f"consumer-config missing runpod.job_id in {self.path}")
        return job_id

    def get_valid_source(self, min_remaining_seconds: int = 5) -> dict[str, Any]:
        """Return source info and enforce pre-signed URL expiry safety checks."""
        if not self.path.exists():
            raise RuntimeError(
                f"consumer-config not found at {self.path}. "
                "Run: python3 main.py create-pre-signed-url"
            )
        source = self.source or {}
        presigned_url = str(source.get("presigned_url", "")).strip()
        object_key = str(source.get("object_key", "")).strip()
        expires_at_epoch = int(source.get("expires_at_epoch", 0) or 0)
        if not presigned_url or not object_key or not expires_at_epoch:
            raise RuntimeError(
                f"consumer-config missing source fields in {self.path}. Run: python3 main.py create-pre-signed-url"
            )

        now = int(datetime.now(timezone.utc).timestamp())
        if expires_at_epoch <= now + min_remaining_seconds:
            expires_at_utc = datetime.fromtimestamp(expires_at_epoch, timezone.utc).isoformat(timespec="seconds")
            raise RuntimeError(
                f"Pre-signed URL expired (or nearly expired) at {expires_at_utc}. "
                "Run: python3 main.py create-pre-signed-url"
            )

        return {
            "asset_id": str(source.get("asset_id", "")).strip(),
            "object_key": object_key,
            "presigned_url": presigned_url,
            "expires_at_epoch": expires_at_epoch,
            "expires_at_utc": datetime.fromtimestamp(expires_at_epoch, timezone.utc).isoformat(timespec="seconds"),
            "seconds_remaining": expires_at_epoch - now,
            "consumer_config_path": str(self.path),
        }


class VideoConsumer:
    """Consumer facade for local run-job/status/stop and shared download/validate flows."""

    def __init__(self, config: "VideoConfig"):
        """Initialize with a loaded VideoConfig instance."""
        self.config = config

    def verification_contract(self) -> dict[str, Any]:
        """Return the shared verification contract from publisher-config.toml."""
        return verification_contract(self.config.raw)

    def resolve_source_url(self, video_url: str | None = None) -> dict[str, Any]:
        """Resolve a video URL from explicit input or consumer-config.toml."""
        return resolve_video_url(video_url=video_url, consumer_config_path=self.config.runpod_config_path)

    def download_from_source(
        self,
        video_url: str | None = None,
        destination: Path | None = None,
        timeout_seconds: int = 120,
    ) -> dict[str, Any]:
        """Download from resolved source URL to destination (or temp .mp4 path)."""
        source = self.resolve_source_url(video_url=video_url)
        dst = destination
        if dst is None:
            dst = Path(tempfile.gettempdir()) / f"download-{uuid.uuid4().hex}.mp4"
        result = download_to_local(source["video_url"], dst, timeout_seconds=timeout_seconds)
        return {**source, **result}

    def validate_video(
        self,
        video_path: Path,
        method: str | None = None,
        min_playable_seconds: float | None = None,
    ) -> dict[str, Any]:
        """Validate a local video path with shared contract defaults."""
        contract = self.verification_contract()
        return validate_downloaded_video(
            video_path=video_path,
            method=method or str(contract.get("method", "decode_min_seconds")),
            min_playable_seconds=float(
                min_playable_seconds if min_playable_seconds is not None else contract.get("min_playable_seconds", 1.0)
            ),
        )

    def run_local_job(self, video_local: str | None = None) -> dict[str, Any]:
        """Run local job flow, with optional cloudflare_to_local download stage."""
        contract = self.verification_contract()
        if self.config.download_mode == "cloudflare_to_local" and not video_local:
            source = ConsumerConfig.load(self.config.runpod_config_path).get_valid_source()
            suffix = self.config.default_video.suffix if self.config.default_video else ".mp4"
            tmp_path = Path(tempfile.gettempdir()) / f"download-{uuid.uuid4().hex}{suffix or '.mp4'}"
            downloaded = download_to_local(source["presigned_url"], tmp_path)
            local_job = local_submit_job(
                video_key_or_path=downloaded["downloaded_to"],
                storage_dir=self.config.local_storage_dir,
                jobs_file=self.config.local_jobs_file,
                verification_contract=contract,
            )
            return {
                "mode": "local",
                "source": "cloudflare_to_local",
                "presigned_download": source,
                "download": downloaded,
                "job": local_job,
            }

        local_source = video_local
        if not local_source:
            if not self.config.default_video:
                raise RuntimeError("No local video source. Pass --video-local or set app.default_video.")
            local_source = str(self.config.default_video)
        return local_submit_job(
            video_key_or_path=local_source,
            storage_dir=self.config.local_storage_dir,
            jobs_file=self.config.local_jobs_file,
            verification_contract=contract,
        )

    def job_status(self, job_id: str) -> dict[str, Any]:
        """Return local job status from local jobs store."""
        return local_job_status(job_id=job_id, jobs_file=self.config.local_jobs_file)

    def stop_job(self, job_id: str) -> dict[str, Any]:
        """Cancel local job in local jobs store."""
        return local_cancel_job(job_id=job_id, jobs_file=self.config.local_jobs_file)


def get_presigned_url_from_runpod_config(path: Path, min_remaining_seconds: int = 5) -> dict[str, Any]:
    # Backward-compatible wrapper while callers migrate to ConsumerConfig.
    return ConsumerConfig.load(path).get_valid_source(min_remaining_seconds=min_remaining_seconds)


def _human_ts() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _read_jobs(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"jobs": {}}
    return json.loads(path.read_text())


def _write_jobs(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n")


def local_submit_job(
    video_key_or_path: str,
    storage_dir: Path,
    jobs_file: Path,
    verification_contract: dict[str, Any],
) -> dict[str, Any]:
    candidate = Path(video_key_or_path)
    if candidate.exists():
        source = candidate.resolve()
    else:
        source = (storage_dir / video_key_or_path).resolve()

    if not source.exists():
        raise FileNotFoundError(f"Local video source not found: {source}")

    min_seconds = float(verification_contract.get("min_playable_seconds", 1.0))
    method = str(verification_contract.get("method", "decode_min_seconds"))
    check = playability_check(source, min_seconds=min_seconds)
    check["method"] = method

    job_id = f"local-{Path(source).stem}-{int(datetime.now(timezone.utc).timestamp())}"
    payload = _read_jobs(jobs_file)
    payload.setdefault("jobs", {})[job_id] = {
        "created_at": _human_ts(),
        "status": "COMPLETED" if check.get("ok") else "FAILED",
        "source": str(source),
        "result": check,
    }
    _write_jobs(jobs_file, payload)
    return {"mode": "local", "job_id": job_id, "status": payload["jobs"][job_id]["status"], "result": check}


def local_job_status(job_id: str, jobs_file: Path) -> dict[str, Any]:
    payload = _read_jobs(jobs_file)
    job = payload.get("jobs", {}).get(job_id)
    if not job:
        raise KeyError(f"Job not found: {job_id}")
    return {"mode": "local", "job_id": job_id, **job}


def local_cancel_job(job_id: str, jobs_file: Path) -> dict[str, Any]:
    payload = _read_jobs(jobs_file)
    jobs = payload.setdefault("jobs", {})
    if job_id not in jobs:
        raise KeyError(f"Job not found: {job_id}")
    jobs[job_id]["status"] = "CANCELED"
    jobs[job_id]["canceled_at"] = _human_ts()
    _write_jobs(jobs_file, payload)
    return {"mode": "local", "job_id": job_id, "status": "CANCELED"}
