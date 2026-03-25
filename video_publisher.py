#!/usr/bin/env python3
"""Shared upload/publish helpers for local and Cloudflare R2."""

from __future__ import annotations

import hashlib
import hmac
import mimetypes
import re
import shutil
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from typing import TYPE_CHECKING

from video_consumer import ConsumerConfig

if TYPE_CHECKING:
    from video_config import VideoConfig


class PublisherError(RuntimeError):
    pass


class VideoPublisher:
    """Publisher facade for upload/presign/delete operations driven by VideoConfig.

    This encapsulates mode-based behavior from `publisher-config.toml` so callers
    can use one API for local and Cloudflare publish flows.
    """

    def __init__(self, config: "VideoConfig"):
        """Initialize with a loaded VideoConfig instance."""
        self.config = config

    def default_source_object_key(self, video_path: Path) -> str:
        """Return default bucket-relative source key: {asset_id}/source/input.<ext>."""
        return _asset_source_object_key(self.config.default_asset_id, video_path)

    def upload_source(
        self,
        video_path: Path,
        object_key: str | None = None,
        persist_consumer_source: bool = True,
    ) -> dict[str, Any]:
        """Upload a source video using workflow.upload_mode.

        Local mode writes into local storage and returns a local pre-signed URL.
        Cloudflare mode uploads to R2, returns a pre-signed download URL, and
        optionally persists that source into `consumer-config.toml`.
        """
        if self.config.upload_mode == "local":
            return local_upload_video(
                video_path=video_path,
                object_key=object_key,
                default_asset_id=self.config.default_asset_id,
                storage_dir=self.config.local_storage_dir,
                signing_secret=self.config.local_signing_secret,
                url_ttl_seconds=self.config.local_url_ttl_seconds,
            )
        if self.config.upload_mode == "local_to_cloudflare":
            result = cloud_upload_video(
                video_path=video_path,
                object_key=object_key,
                default_asset_id=self.config.default_asset_id,
                cloudflare=self.config.raw["cloudflare"],
            )
            if persist_consumer_source:
                expires_at_epoch = int(datetime.now(timezone.utc).timestamp()) + int(result["expires_in_seconds"])
                runpod_source = write_runpod_source_config(
                    object_key=result["object_key"],
                    presigned_url=result["download_url"],
                    expires_at_epoch=expires_at_epoch,
                    runpod_config_path=self.config.runpod_config_path,
                )
                result["runpod_source_config"] = runpod_source
            return result
        raise PublisherError(f"Unsupported workflow.upload_mode: {self.config.upload_mode}")

    def create_presigned_source_url(
        self,
        object_key: str | None = None,
        expires_seconds: int | None = None,
        video_path: Path | None = None,
    ) -> dict[str, Any]:
        """Create and persist Cloudflare pre-signed URL for a source object.

        Object key resolution priority:
        1) explicit object_key
        2) derived from provided video_path
        3) derived from app.default_video
        """
        resolved_video = video_path or self.config.default_video
        if object_key:
            resolved_key = object_key
        elif resolved_video:
            resolved_key = self.default_source_object_key(resolved_video)
        else:
            raise PublisherError("No object key provided and no app.default_video is configured.")
        return create_and_store_presigned_url(
            cloudflare=self.config.raw["cloudflare"],
            runpod_config_path=self.config.runpod_config_path,
            object_key=resolved_key,
            expires_seconds=expires_seconds,
        )

    def delete_source(self, object_key: str) -> dict[str, Any]:
        """Delete a source object from local storage or Cloudflare based on upload_mode."""
        if self.config.upload_mode == "local":
            local_path = self.config.local_storage_dir / object_key
            existed = local_path.exists()
            if existed:
                local_path.unlink()
            return {"mode": "local", "deleted_object_key": object_key, "existed": existed}
        return cloud_delete_object(object_key=object_key, cloudflare=self.config.raw["cloudflare"])


def _must_video_file(file_path: Path) -> None:
    if not file_path.exists() or not file_path.is_file():
        raise PublisherError(f"Video file not found: {file_path}")
    if file_path.stat().st_size <= 0:
        raise PublisherError(f"File is empty: {file_path}")


def _guess_content_type(file_path: Path) -> str:
    content_type, _ = mimetypes.guess_type(str(file_path))
    return content_type or "application/octet-stream"


def _slugify_asset_id(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "asset"


def _asset_source_object_key(default_asset_id: str, video_path: Path) -> str:
    asset_id = default_asset_id.strip() or _slugify_asset_id(video_path.stem)
    suffix = video_path.suffix.lower() or ".mp4"
    return f"{asset_id}/source/input{suffix}"


def _local_sign(secret: str, payload: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def _local_presigned_url(secret: str, key: str, expires_at: int) -> str:
    encoded_key = urllib.parse.quote(key, safe="")
    sig = _local_sign(secret, f"{encoded_key}:{expires_at}")
    return f"local://r2/{encoded_key}?exp={expires_at}&sig={sig}"


def upload_video_local(
    video_path: Path,
    object_key: str,
    storage_dir: Path,
    signing_secret: str,
    url_ttl_seconds: int,
) -> dict[str, Any]:
    _must_video_file(video_path)
    storage_dir.mkdir(parents=True, exist_ok=True)
    destination = storage_dir / object_key
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(video_path, destination)

    expires_at = int((datetime.now(timezone.utc) + timedelta(seconds=int(url_ttl_seconds))).timestamp())
    return {
        "mode": "local",
        "object_key": object_key,
        "stored_at": str(destination),
        "download_url": _local_presigned_url(signing_secret, object_key, expires_at),
        "expires_at_epoch": expires_at,
    }


def create_cloudflare_client(cloudflare: dict[str, Any]):
    try:
        import boto3  # type: ignore
    except ImportError as exc:
        raise PublisherError("Cloudflare publishing requires boto3. Install with: pip install -r requirements.txt") from exc

    required = ["account_id", "bucket", "access_key_id", "secret_access_key"]
    missing = [k for k in required if not cloudflare.get(k)]
    if missing:
        raise PublisherError(f"Missing cloudflare config: {', '.join(missing)}")

    endpoint_url = cloudflare.get("endpoint_url") or f"https://{cloudflare['account_id']}.r2.cloudflarestorage.com"
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=cloudflare["access_key_id"],
        aws_secret_access_key=cloudflare["secret_access_key"],
        region_name=cloudflare.get("region", "auto"),
    )


def upload_video_cloudflare(video_path: Path, object_key: str, cloudflare: dict[str, Any]) -> dict[str, Any]:
    _must_video_file(video_path)
    client = create_cloudflare_client(cloudflare)
    bucket = cloudflare["bucket"]

    content_type = _guess_content_type(video_path)
    extra_args: dict[str, Any] = {"ContentType": content_type}
    if cloudflare.get("kms_key_id"):
        extra_args["SSEKMSKeyId"] = cloudflare["kms_key_id"]

    client.upload_file(str(video_path), bucket, object_key, ExtraArgs=extra_args)

    expires = int(cloudflare.get("url_ttl_seconds", 1800))
    download_url = client.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": object_key},
        ExpiresIn=expires,
    )
    return {
        "mode": "cloud",
        "bucket": bucket,
        "object_key": object_key,
        "content_type": content_type,
        "download_url": download_url,
        "expires_in_seconds": expires,
    }


def local_upload_video(
    video_path: Path,
    object_key: str | None,
    default_asset_id: str,
    storage_dir: Path,
    signing_secret: str,
    url_ttl_seconds: int,
) -> dict[str, Any]:
    """Compatibility helper: local upload with default object-key resolution."""
    resolved_key = object_key or _asset_source_object_key(default_asset_id, video_path)
    return upload_video_local(
        video_path=video_path,
        object_key=resolved_key,
        storage_dir=storage_dir,
        signing_secret=signing_secret,
        url_ttl_seconds=url_ttl_seconds,
    )


def cloud_upload_video(
    video_path: Path,
    object_key: str | None,
    default_asset_id: str,
    cloudflare: dict[str, Any],
) -> dict[str, Any]:
    """Compatibility helper: Cloudflare upload with default object-key resolution."""
    resolved_key = object_key or _asset_source_object_key(default_asset_id, video_path)
    return upload_video_cloudflare(video_path=video_path, object_key=resolved_key, cloudflare=cloudflare)


def cloud_delete_object(object_key: str, cloudflare: dict[str, Any]) -> dict[str, Any]:
    """Compatibility helper: delete object from Cloudflare R2."""
    return delete_object_cloudflare(object_key=object_key, cloudflare=cloudflare)


def delete_object_cloudflare(object_key: str, cloudflare: dict[str, Any]) -> dict[str, Any]:
    client = create_cloudflare_client(cloudflare)
    bucket = cloudflare["bucket"]
    client.delete_object(Bucket=bucket, Key=object_key)
    return {"mode": "cloud", "bucket": bucket, "deleted_object_key": object_key}


def presign_download_cloudflare(object_key: str, cloudflare: dict[str, Any]) -> dict[str, Any]:
    client = create_cloudflare_client(cloudflare)
    bucket = cloudflare["bucket"]
    expires = int(cloudflare.get("url_ttl_seconds", 1800))
    download_url = client.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": object_key},
        ExpiresIn=expires,
    )
    return {
        "bucket": bucket,
        "object_key": object_key,
        "download_url": download_url,
        "expires_in_seconds": expires,
    }


def write_runpod_source_config(
    object_key: str,
    presigned_url: str,
    expires_at_epoch: int,
    runpod_config_path: Path,
) -> dict[str, Any]:
    """Persist source object + pre-signed URL into consumer-config.toml."""
    consumer = ConsumerConfig.load(runpod_config_path)
    consumer.set_source(
        object_key=object_key,
        presigned_url=presigned_url,
        expires_at_epoch=int(expires_at_epoch),
    )
    consumer.save()
    return {"consumer_config_path": str(runpod_config_path), "source": consumer.source}


def create_and_store_presigned_url(
    cloudflare: dict[str, Any],
    runpod_config_path: Path,
    object_key: str,
    expires_seconds: int | None = None,
) -> dict[str, Any]:
    """Generate Cloudflare pre-signed URL and store it in consumer-config.toml."""
    cloudflare_cfg = dict(cloudflare)
    if expires_seconds is not None:
        cloudflare_cfg["url_ttl_seconds"] = int(expires_seconds)

    presign = presign_download_cloudflare(object_key=object_key, cloudflare=cloudflare_cfg)
    expires_at_epoch = int(datetime.now(timezone.utc).timestamp()) + int(presign["expires_in_seconds"])
    return write_runpod_source_config(
        object_key=presign["object_key"],
        presigned_url=presign["download_url"],
        expires_at_epoch=expires_at_epoch,
        runpod_config_path=runpod_config_path,
    )
