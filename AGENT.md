# AGENT.md

## Mission
Build and test a single Python project in `/Users/jruggles/dev/aim/vault_poc` for:
1. Secure video upload workflow.
2. Test Runpod job submission with presigned video download URL.
3. Video usability validation in the test job path.
4. Explicit stop/cleanup controls to reduce accidental cloud costs.
5. Local-first testing before cloud execution.

## Project Artifacts
- `main.py`: CLI entrypoint for all operations.
- `publisher-config.toml`: Runtime config for local, Cloudflare, and Runpod.
- `consumer-config.toml`: Generated source of truth for Cloudflare pre-signed URL + expiration used by local/cloud run-job flows.
- `requirements.txt`: Explicit package list.
- `AGENT.md`: Source of truth for scope, security, and cost controls.
- `videos/count_source.mp4`: Local default countdown video used for upload tests.
- `runpod/workers/runpod_worker.py`: Reference Runpod handler implementing the same verification contract as local.
- `video_admin_runpod.py`: Runpod admin client (run/status/cancel/poll + verification evaluation) used by `main.py`.
- `video_consumer.py`: Shared library for video download, verification contract, and playability enforcement used by both local and Runpod paths.
  - Also owns local job-store consumer operations: `local_submit_job`, `local_job_status`, and `local_cancel_job`.
- `video_publisher.py`: Shared library for local/cloud upload, Cloudflare presign/delete utilities, `create_and_store_presigned_url`, and `write_runpod_source_config` used by `main.py`.
  - Also owns `_slugify_asset_id`, `_asset_source_object_key`, `local_upload_video`, `cloud_upload_video`, and `cloud_delete_object`.
- `video_config.py`: Shared config model and loader for `publisher-config.toml` (`VideoConfig`, `ConfigError`, `load_config`, `resolve_video_path`, `validate_config`).
- `runpod/templates/runpod_worker/`: Worker image template (Dockerfile, handler entrypoint, minimal deps).
- `runpod/workers/`: Runpod handler implementations (can grow beyond the test worker).
- `Makefile`: Build/push helpers for the worker image and GHCR listing/cleanup tools.
- `scripts/ghcr_list_versions.py`: Lists GHCR container tags/versions for a package.
- `scripts/ghcr_delete_all_versions.py`: Deletes all versions in a GHCR package (requires delete:packages).

## Required CLI Operations
- `validate-config`: Ensure required config is present.
- `create-pre-signed-url`: Generate Cloudflare pre-signed URL and store it in `consumer-config.toml`.
- `upload-video`: Upload to local store or Cloudflare R2.
- `run-job`: Submit local test job or Runpod job.
- `job-status`: Query local/Runpod job status.
- `runpod-poll`: Poll Runpod job until terminal state or timeout (optional cancel on timeout).
- `stop-job`: Cancel local/Runpod job.
- `cleanup`: Cancel job, delete object, optional endpoint pause hook.
- `full-test`: Upload + submit + poll quick status.

## Default Test Video Wiring
- `publisher-config.toml` now includes `app.default_video = "./videos/count_source.mp4"`.
- `publisher-config.toml` includes `app.default_asset_id = "count-source"`.
- `upload-video` uses `app.default_video` when `--video` is omitted.
- `full-test` uses `app.default_video` when `--video` is omitted.
- Default upload key format is now `{asset_id}/source/input.mp4` (bucket-relative).
- Current default path is `count-source/source/input.mp4`.

## Shared Verification Contract
- `publisher-config.toml` section `[verification]` defines one shared rule set:
  - `method = "decode_min_seconds"`
  - `min_playable_seconds = 1.0`
- Local `run-job` enforces this via frame decoding.
- Local and Runpod enforcement both import `video_consumer.py` to avoid drift.
- Cloud `run-job` sends this contract in Runpod input (`input.verification`).
- `full-test` (cloud mode) evaluates whether Runpod output includes matching verification results.

## Workflow Modes
- Global `app.mode` has been removed.
- Command behavior is controlled by:
  - `workflow.upload_mode` (`local` | `local_to_cloudflare`)
  - `workflow.run_job_mode` (`local` | `cloudrunpod`)
  - `workflow.download_mode` (`local` | `cloudflare_to_local`)
- When `run_job_mode = "local"` and `download_mode = "cloudflare_to_local"`, `run-job`:
  1) loads presigned URL from `consumer-config.toml`,
  2) validates URL expiration,
  3) downloads the object locally,
  3) runs local decode-based validation on the downloaded file.
- When `run_job_mode = "cloudrunpod"`, `run-job` uses the presigned URL from `consumer-config.toml` and sends that URL to Runpod.

## Runpod Worker Packaging (Custom Docker)
Worker image template lives in `runpod/templates/runpod_worker/` and copies canonical worker code from `runpod/workers/` plus shared `video_consumer.py`.
- Worker/template are configurable via `publisher-config.toml`:
  - `runpod.worker_name` (maps to `runpod/workers/<name>.py`)
  - `runpod.template_name` (maps to `runpod/templates/<name>/`)
- Build: `make worker-build`
- Push: `make worker-push`
- Combined: `make worker-build-push`
- Image defaults to `ghcr.io/jrruggles/docker_test:latest` (override with `IMAGE=...`).
- Platform defaults to `linux/amd64` (override with `PLATFORM=...`).
- You can still override at command line:
  - `make worker-build WORKER_NAME=my_worker TEMPLATE_NAME=my_template`

## Runpod Private GHCR Checklist
If the GHCR image is private, Runpod must be given registry credentials.
1. Create a GitHub PAT for GHCR:
   - Fine-grained PAT: `Packages` permission `Read` (pull only) or `Read and write` (push).
   - Classic PAT: `read:packages` (pull) and `write:packages` (push).
2. In Runpod endpoint creation:
   - Image: `ghcr.io/jrruggles/docker_test:latest`
   - Registry credentials:
     - Username: `jrruggles`
     - Password: `<PAT>`
3. Confirm Docker login locally (optional):
   - `echo $CR_PAT | docker login ghcr.io -u jrruggles --password-stdin`

## Runpod Job Tracking in consumer-config.toml
When `run-job` submits a cloud Runpod job, it writes:
- `[runpod].job_id`
- `[runpod].job_updated_at_utc`
If `--job-id` is omitted, `job-status`, `runpod-poll`, and `stop-job` will read from `consumer-config.toml`.

## Suggested Runpod End-to-End Flow
1. `python3 main.py validate-config`
2. `python3 main.py upload-video`
3. `python3 main.py create-pre-signed-url`
4. `python3 main.py run-job`
5. `python3 main.py runpod-poll --cancel-on-timeout`
6. `python3 main.py cleanup --object-key count-source/source/input.mp4`

## Mermaid Class Diagram (vault_poc)
```mermaid
classDiagram
    direction LR

    class Main["main.py"]
    class VideoConfig["video_config.py"]
    class VideoPublisher["video_publisher.py"]
    class VideoConsumer["video_consumer.py"]
    class VideoAdminRunpod["video_admin_runpod.py"]
    class RunpodWorker["runpod/workers/runpod_worker.py"]
    class WorkerEntrypoint["runpod/templates/runpod_worker/handler_entrypoint.py"]
    class WorkerDockerfile["runpod/templates/runpod_worker/Dockerfile"]
    class WorkerReqs["runpod/templates/runpod_worker/requirements.txt"]
    class MakefileNode["Makefile"]
    class GHCRList["scripts/ghcr_list_versions.py"]
    class GHCRDelete["scripts/ghcr_delete_all_versions.py"]

    Main --> VideoConfig
    Main --> VideoPublisher
    Main --> VideoConsumer
    Main --> VideoAdminRunpod

    VideoConfig --> VideoConsumer
    VideoPublisher --> VideoConsumer
    RunpodWorker --> VideoConsumer

    WorkerEntrypoint --> RunpodWorker
    WorkerDockerfile --> WorkerEntrypoint
    WorkerDockerfile --> RunpodWorker
    WorkerDockerfile --> VideoConsumer
    WorkerDockerfile --> WorkerReqs

    MakefileNode --> WorkerEntrypoint
    MakefileNode --> WorkerDockerfile
    MakefileNode --> GHCRList
    MakefileNode --> GHCRDelete
```

## Local-First Test Policy
1. Start with:
   - `workflow.upload_mode = "local"`
   - `workflow.run_job_mode = "local"`
2. Run `full-test` against a sample video.
3. Confirm `job-status` and `stop-job` behavior.
4. Switch workflow modes to cloud targets only after local pass.

## Security Baseline
- Credentials should be provided via environment variables whenever possible:
  - `CLOUDFLARE_R2_ACCESS_KEY_ID`
  - `CLOUDFLARE_R2_SECRET_ACCESS_KEY`
  - `RUNPOD_API_KEY`
- Keep buckets non-public; use short-lived presigned URLs.
- Validate object/file paths and reject empty files.

## Cost-Control Baseline
### Runpod
- Use `stop-job --job-id <id>` for immediate cancellation checks.
- Use `cleanup --job-id <id> --pause-endpoint` when endpoint pause hook is configured.
- Verify canceled status with `job-status`.

### Cloudflare R2
- Delete test objects with `cleanup --object-key <key>`.
- Keep low TTL for presigned URLs in test runs.
- Periodically verify bucket contents and lifecycle policy externally.

## Python Package Review (for sign-off)
### 1) `boto3`
- Purpose: Cloudflare R2 upload/delete and presigned URL generation via S3-compatible API.
- Why needed: Avoid custom signing logic and reduce security mistakes.
- Risks: Large dependency tree (`botocore`, `s3transfer`) and occasional API behavior differences with R2.
- Mitigation: Pin major version range in `requirements.txt`, keep calls limited to upload/delete/presign.
- Sign-off recommendation: **Approve**.

### 2) `requests`
- Purpose: Runpod API calls (run/status/cancel/optional pause hook).
- Why needed: Reliable HTTP client with simple auth/header handling.
- Risks: Potential indefinite retries only if custom adapters are added (not used here).
- Mitigation: Timeouts are explicitly set on requests.
- Sign-off recommendation: **Approve**.

### 3) Standard library modules
- `argparse`, `tomllib`, `pathlib`, `json`, `subprocess`, etc.
- Purpose: CLI, config loading, local simulation, and best-effort video validation.
- Sign-off recommendation: **Approve**.

### 4) `imageio`
- Purpose: Decode video frames in local tests to verify actual playability.
- Why needed: Enables a stronger test than metadata-only checks.
- Risks: Adds dependency footprint and relies on codec backend.
- Mitigation: Paired with `imageio-ffmpeg`; failures are surfaced clearly in job results.
- Sign-off recommendation: **Approve**.

### 5) `imageio-ffmpeg`
- Purpose: FFmpeg runtime backend for `imageio` video decode.
- Why needed: Supports reliable frame decoding without depending on system ffmpeg install.
- Risks: Larger binary wheel download.
- Mitigation: Pinned major version and used only for local test validation.
- Sign-off recommendation: **Approve**.

### 6) `numpy`
- Purpose: Underlying array support required by `imageio` frame handling.
- Why needed: Transitively required for video frame decode/read flow.
- Risks: Native wheel compatibility across platforms.
- Mitigation: Version-pinned major range.
- Sign-off recommendation: **Approve**.

## Remaining Assumptions
- Runpod endpoint exists and is reachable by `runpod.endpoint_id` (create endpoint first in Runpod Console).
- `runpod.pause_endpoint_url` is optional and account-specific.
- Local video usability check decodes at least 1 second of frames (`imageio`), with `ffprobe` metadata fallback only when decoder deps are missing.

## Suggested Execution Order
1. `python3 main.py --config publisher-config.toml validate-config`
2. `python3 main.py --config publisher-config.toml full-test --video /absolute/path/to/video.mp4`
3. Switch workflow modes to cloud values, fill credentials/endpoints, then repeat `full-test`.
4. Run `cleanup` after every cloud test.
