#!/usr/bin/env python3
"""Single-project CLI for local/cloud video upload and Runpod test jobs.

This script supports two execution modes:
1) local   - no cloud calls; copies files into a local storage dir.
2) cloud   - Cloudflare R2 (S3 API) + Runpod HTTP API.

Use publisher-config.toml to control endpoints, buckets, and safety behavior.
Authors: jruggles, GPT-5.3-Codex
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

from video_consumer import ConsumerConfig
from video_consumer import VideoConsumer
from video_consumer import verification_contract as shared_verification_contract
from video_config import VideoConfig
from video_config import ConfigError
from video_config import load_config
from video_config import resolve_video_path as config_resolve_video_path
from video_config import setup_external_config
from video_config import validate_config
from video_publisher import VideoPublisher
from video_admin_runpod import RunpodClient
from video_admin_runpod import RunpodError
from video_admin_runpod import evaluate_runpod_verification


def _render_help_short() -> str:
    return """Video upload + Runpod test CLI

1. Supported commands:
  setup-config
  validate-config
  create-pre-signed-url
  upload-video
  run-job
  job-status
  runpod-poll
  stop-job
  cleanup
  full-test

2. Environment variables:
  CLOUDFLARE_R2_ACCESS_KEY_ID
  CLOUDFLARE_R2_SECRET_ACCESS_KEY
  RUNPOD_API_KEY
  AIM_CONFIG_DIR

3. Options:
  -h
  --help
  --config PATH
"""


def _render_help_full() -> str:
    return """Video upload + Runpod test CLI

1. Supported commands:
  setup-config
  validate-config
  create-pre-signed-url
  upload-video
  run-job
  job-status
  runpod-poll
  stop-job
  cleanup
  full-test

2. Environment variables:
  CLOUDFLARE_R2_ACCESS_KEY_ID
  CLOUDFLARE_R2_SECRET_ACCESS_KEY
  RUNPOD_API_KEY
  AIM_CONFIG_DIR

3. Command details:
  setup-config
    [--config-dir PATH] default: $AIM_CONFIG_DIR or ~/.aim-config

  validate-config

  create-pre-signed-url
    [--object-key KEY] default: {asset_id}/source/input.ext from app.default_video
    [--expires-seconds SECONDS] default: cloudflare.url_ttl_seconds

  upload-video
    [--video PATH] default: app.default_video
    [--object-key KEY] default: {asset_id}/source/input.ext

  run-job
    [--video-local PATH] default: app.default_video (or consumer-config source when download_mode=cloudflare_to_local)

  job-status
    [--job-id ID] default: consumer-config.toml [runpod].job_id (cloudrunpod mode)

  runpod-poll
    [--job-id ID] default: consumer-config.toml [runpod].job_id
    [--poll-interval SECONDS] default: 5
    [--timeout-seconds SECONDS] default: 300
    [--cancel-on-timeout] default: false

  stop-job
    [--job-id ID] default: consumer-config.toml [runpod].job_id (cloudrunpod mode)

  cleanup
    [--object-key KEY] default: none
    [--job-id ID] default: none (cloudrunpod fallback to consumer-config runpod.job_id)
    [--pause-endpoint] default: false

  full-test
    [--video PATH] default: app.default_video
    [--object-key KEY] default: none
    [--poll-seconds SECONDS] default: 8
"""


def _verification_contract(config: VideoConfig) -> dict[str, Any]:
    return shared_verification_contract(config.raw)


def _runpod_client(config: VideoConfig) -> RunpodClient:
    try:
        return RunpodClient.from_config(config.raw)
    except RunpodError as exc:
        raise ConfigError(str(exc)) from exc


def _command_warnings(config: VideoConfig) -> list[str]:
    warnings = list(config.warnings)
    consumer_path = config.runpod_config_path
    try:
        if consumer_path.exists() and consumer_path.is_relative_to(config.config_path.parent):
            consumer = ConsumerConfig.load(consumer_path)
            if str(consumer.source.get("presigned_url", "")).strip():
                warnings.append(
                    f"Sensitive pre-signed URL is stored in repo-local consumer config: {consumer_path}"
                )
    except Exception:
        pass
    return sorted(set(warnings))


def _print_json(payload: dict[str, Any], warnings: list[str] | None = None) -> None:
    if warnings:
        payload = {**payload, "warnings": warnings}
    print(json.dumps(payload, indent=2))


def _resolve_runpod_job_id(config: VideoConfig, job_id: str | None) -> str:
    if job_id:
        return job_id
    return ConsumerConfig.load(config.runpod_config_path).get_runpod_job_id()


def _run_full_test(config: VideoConfig, video: Path, object_key: str | None, poll_seconds: int) -> dict[str, Any]:
    publisher = VideoPublisher(config)
    consumer = VideoConsumer(config)
    upload = None
    if config.upload_mode == "local":
        upload = publisher.upload_source(
            video_path=video,
            object_key=object_key,
            persist_consumer_source=False,
        )
    elif object_key or config.run_job_mode != "cloudrunpod":
        # Optional cloud upload for explicit object-key/full-test setup.
        upload = publisher.upload_source(
            video_path=video,
            object_key=object_key,
            persist_consumer_source=False,
        )

    if config.run_job_mode == "local":
        local_result = consumer.run_local_job(None if config.download_mode == "cloudflare_to_local" else str(video))
        return {
            "mode": "local",
            "upload": upload,
            **local_result,
            "next_steps": [
                "Use `stop-job --job-id ...` for cancellation tests.",
                "Use cleanup with --object-key to remove cloud objects if uploaded to Cloudflare.",
            ],
        }

    if config.run_job_mode != "cloudrunpod":
        raise ConfigError(f"Unsupported run_job_mode: {config.run_job_mode}")

    source = ConsumerConfig.load(config.runpod_config_path).get_valid_source()
    client = _runpod_client(config)
    submit = client.submit_job(
        video_url=source["presigned_url"],
        verification_contract=_verification_contract(config),
    )
    job_id = submit.get("id") or submit.get("jobId")
    if job_id:
        consumer = ConsumerConfig.load(config.runpod_config_path)
        consumer.set_runpod_job(str(job_id))
        consumer.save()

    response = {
        "mode": "cloudrunpod",
        "upload": upload,
        "source": "runpod-config",
        "presigned_download": source,
        "runpod_submit": submit,
        "verification_contract": _verification_contract(config),
        "polled_status": None,
    }

    if job_id and poll_seconds > 0:
        time.sleep(poll_seconds)
        try:
            response["polled_status"] = client.job_status(str(job_id))
            response["verification_check"] = evaluate_runpod_verification(
                response["polled_status"], _verification_contract(config)
            )
        except Exception as exc:  # noqa: BLE001
            response["polled_status"] = {"error": str(exc)}

    return response


def build_parser() -> argparse.ArgumentParser:
    supported_commands = """Supported commands:
  setup-config     Create ~/.aim-config files and update config paths
  validate-config  Validate configuration and credential presence
  create-pre-signed-url  Create and store Cloudflare pre-signed URL in consumer-config.toml
  upload-video     Upload to local storage or Cloudflare R2
  run-job          Submit a local test job or Runpod job
  job-status       Get status for a given job ID
  runpod-poll      Poll a Runpod job until completion or timeout
  stop-job         Cancel a running job
  cleanup          Cancel jobs / delete test objects / optional endpoint pause
  full-test        Upload + submit + optional status poll

Environment variables (override config and external secrets):
  CLOUDFLARE_R2_ACCESS_KEY_ID
  CLOUDFLARE_R2_SECRET_ACCESS_KEY
  RUNPOD_API_KEY
  AIM_CONFIG_DIR (optional override for ~/.aim-config)
"""
    parser = argparse.ArgumentParser(
        description="Video upload + Runpod test CLI. Secrets precedence: env vars > external secrets file > repo config.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=supported_commands,
    )
    parser.add_argument("--config", default="publisher-config.toml", help="Path to config file (TOML)")

    sub = parser.add_subparsers(dest="command", required=True)

    setup = sub.add_parser("setup-config", help="Create local config files and wire app paths")
    setup.add_argument("--config-dir", default=None, help="Optional target directory (defaults to $AIM_CONFIG_DIR or ~/.aim-config)")

    sub.add_parser("validate-config", help="Validate configuration and credentials presence")

    presign = sub.add_parser(
        "create-pre-signed-url",
        help="Create Cloudflare presigned URL and store it in consumer-config.toml",
    )
    presign.add_argument("--object-key", default=None, help="Optional object key; defaults to {asset_id}/source/input.mp4")
    presign.add_argument(
        "--expires-seconds",
        type=int,
        default=None,
        help="Optional URL TTL override in seconds (defaults to cloudflare.url_ttl_seconds)",
    )

    upload = sub.add_parser("upload-video", help="Upload video using workflow.upload_mode")
    upload.add_argument("--video", default=None, help="Path to source video file (defaults to app.default_video)")
    upload.add_argument("--object-key", default=None, help="Optional object key")

    run_job = sub.add_parser(
        "run-job",
        help="Submit job using workflow.run_job_mode (local or cloudrunpod)",
    )
    run_job.add_argument("--video-url", default=None, help="(Deprecated) ignored; pre-signed URL comes from consumer-config.toml")
    run_job.add_argument("--video-local", default=None, help="Local path (download_mode=local) or cloud object key override")

    status = sub.add_parser("job-status", help="Fetch job status")
    status.add_argument("--job-id", required=False)

    poll = sub.add_parser("runpod-poll", help="Poll a Runpod job until completion or timeout")
    poll.add_argument("--job-id", required=False)
    poll.add_argument("--poll-interval", type=int, default=5)
    poll.add_argument("--timeout-seconds", type=int, default=300)
    poll.add_argument("--cancel-on-timeout", action="store_true")

    cancel = sub.add_parser("stop-job", help="Cancel a running job")
    cancel.add_argument("--job-id", required=False)

    cleanup = sub.add_parser("cleanup", help="Cleanup cost-bearing resources")
    cleanup.add_argument("--object-key", default=None, help="Delete this uploaded object from cloud storage")
    cleanup.add_argument("--job-id", default=None, help="Cancel this Runpod/local job")
    cleanup.add_argument(
        "--pause-endpoint",
        action="store_true",
        help="Attempt Runpod endpoint pause via runpod.pause_endpoint_url",
    )

    full = sub.add_parser("full-test", help="Upload + submit job + optional poll")
    full.add_argument("--video", default=None, help="Path to local source video (defaults to app.default_video)")
    full.add_argument("--object-key", default=None)
    full.add_argument("--poll-seconds", type=int, default=8)

    return parser


def main() -> int:
    if "--help" in sys.argv[1:] or "-help" in sys.argv[1:]:
        print(_render_help_full())
        return 0
    if "-h" in sys.argv[1:]:
        print(_render_help_short())
        return 0

    parser = build_parser()
    args = parser.parse_args()
    config: VideoConfig | None = None

    try:
        config_path = Path(args.config).expanduser().resolve()
        if args.command == "setup-config":
            config_dir = Path(args.config_dir).expanduser().resolve() if args.config_dir else None
            _print_json(setup_external_config(config_path=config_path, config_dir=config_dir))
            return 0

        config = load_config(config_path)
        publisher = VideoPublisher(config)
        consumer = VideoConsumer(config)
        warnings = _command_warnings(config)

        if args.command == "validate-config":
            _print_json({"ok": True, "summary": validate_config(config)}, warnings=warnings)
            return 0

        if args.command == "create-pre-signed-url":
            default_video = config_resolve_video_path(config, None)
            _print_json(
                publisher.create_presigned_source_url(
                    object_key=args.object_key,
                    expires_seconds=args.expires_seconds,
                    video_path=default_video,
                ),
                warnings=warnings,
            )
            return 0

        if args.command == "upload-video":
            video_path = config_resolve_video_path(config, args.video)
            result = publisher.upload_source(video_path=video_path, object_key=args.object_key)
            _print_json(result, warnings=warnings)
            return 0

        if args.command == "run-job":
            if config.run_job_mode == "local":
                local_source = None
                if args.video_local and Path(args.video_local).expanduser().exists():
                    local_source = str(Path(args.video_local).expanduser().resolve())
                elif config.download_mode != "cloudflare_to_local":
                    local_source = args.video_local or str(config_resolve_video_path(config, None))
                _print_json(consumer.run_local_job(video_local=local_source), warnings=warnings)
            else:
                source = ConsumerConfig.load(config.runpod_config_path).get_valid_source()
                submit = _runpod_client(config).submit_job(
                    video_url=source["presigned_url"],
                    verification_contract=_verification_contract(config),
                )
                job_id = submit.get("id") or submit.get("jobId")
                if job_id:
                    consumer = ConsumerConfig.load(config.runpod_config_path)
                    consumer.set_runpod_job(str(job_id))
                    consumer.save()
                _print_json(
                    {
                        "mode": "cloudrunpod",
                        "source": "runpod-config",
                        "presigned_download": source,
                        "verification_contract": _verification_contract(config),
                        "runpod_submit": submit,
                    },
                    warnings=warnings,
                )
            return 0

        if args.command == "job-status":
            if config.run_job_mode == "cloudrunpod":
                args.job_id = _resolve_runpod_job_id(config, args.job_id)
            if not args.job_id:
                raise ConfigError("Missing --job-id (and no runpod.job_id in consumer-config.toml)")
            result = (
                consumer.job_status(job_id=args.job_id)
                if config.run_job_mode == "local"
                else _runpod_client(config).job_status(args.job_id)
            )
            _print_json(result, warnings=warnings)
            return 0

        if args.command == "runpod-poll":
            if config.run_job_mode == "local":
                raise ConfigError("runpod-poll only applies when workflow.run_job_mode = cloudrunpod")
            args.job_id = _resolve_runpod_job_id(config, args.job_id)
            client = _runpod_client(config)
            result = client.poll_job(
                job_id=args.job_id,
                poll_interval_seconds=args.poll_interval,
                timeout_seconds=args.timeout_seconds,
            )
            if result.get("timed_out") and args.cancel_on_timeout:
                result["cancel"] = client.cancel_job(args.job_id)
            last_status = result.get("last_status", {})
            if last_status:
                result["verification_check"] = evaluate_runpod_verification(
                    last_status, _verification_contract(config)
                )
            _print_json(result, warnings=warnings)
            return 0

        if args.command == "stop-job":
            if config.run_job_mode == "cloudrunpod":
                args.job_id = _resolve_runpod_job_id(config, args.job_id)
            if not args.job_id:
                raise ConfigError("Missing --job-id (and no runpod.job_id in consumer-config.toml)")
            result = (
                consumer.stop_job(job_id=args.job_id)
                if config.run_job_mode == "local"
                else _runpod_client(config).cancel_job(args.job_id)
            )
            _print_json(result, warnings=warnings)
            return 0

        if args.command == "cleanup":
            response: dict[str, Any] = {
                "workflow": {
                    "upload_mode": config.upload_mode,
                    "run_job_mode": config.run_job_mode,
                },
                "actions": [],
            }
            if args.job_id:
                response["actions"].append(
                    consumer.stop_job(job_id=args.job_id)
                    if config.run_job_mode == "local"
                    else _runpod_client(config).cancel_job(args.job_id)
                )
            elif config.run_job_mode == "cloudrunpod":
                try:
                    resolved_job_id = _resolve_runpod_job_id(config, None)
                except RuntimeError:
                    resolved_job_id = ""
                if resolved_job_id:
                    response["actions"].append(_runpod_client(config).cancel_job(resolved_job_id))

            if args.object_key:
                response["actions"].append(publisher.delete_source(args.object_key))

            if args.pause_endpoint and config.run_job_mode == "cloudrunpod":
                response["actions"].append(_runpod_client(config).pause_endpoint_if_configured())

            _print_json(response, warnings=warnings)
            return 0

        if args.command == "full-test":
            video_path = config_resolve_video_path(config, args.video)
            _print_json(_run_full_test(config, video_path, args.object_key, args.poll_seconds), warnings=warnings)
            return 0

        raise ValueError(f"Unsupported command: {args.command}")

    except Exception as exc:  # noqa: BLE001
        payload: dict[str, Any] = {"ok": False, "error": str(exc)}
        if config is not None:
            warn = _command_warnings(config)
            if warn:
                payload["warnings"] = warn
        print(json.dumps(payload, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
