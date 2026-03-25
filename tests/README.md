# Tests

This project uses a suite-based test layout so local/unit tests stay fast and
live infrastructure checks are opt-in.

## Suites

- `tests/basic/`
  - CLI basics: `-h`, `--help`, `-help`
  - `setup-config` create/preserve behavior
  - `validate-config` invalid mode checks

- `tests/local/`
  - Local workflow command behavior
  - `workflow.upload_mode = local` with `upload-video`
  - `workflow.run_job_mode = local` with `run-job`

- `tests/cloudflare/`
  - Cloudflare publisher/consumer behavior with mocks
  - Pre-sign output and consumer-config source resolution

- `tests/docker/`
  - Docker/Makefile path contracts and dry-run build command checks
  - Config-driven worker/template selection from `publisher-config.toml`

- `tests/runpod/`
  - Runpod client polling logic and verification contract checks (mocked/offline)

- `tests/live/`
  - Real Cloudflare/Runpod integration tests
  - Requires explicit opt-in: `RUN_LIVE_TESTS=1`

## Run tests

Run all non-live tests:

```bash
python3 -m pytest -q -m not_live
```

Print environment exports from your config files:

```bash
python3 tests/test-main.py init-env --include-live-templates
```

Run everything (including live tests, if env vars are set):

```bash
RUN_LIVE_TESTS=1 python3 -m pytest -q
```

Run only live tests:

```bash
RUN_LIVE_TESTS=1 python3 -m pytest -q -m live
```

## Live test environment variables

Cloudflare live test (`tests/live/test_cloudflare_live.py`):

- Required:
  - `CLOUDFLARE_R2_ACCOUNT_ID`
  - `CLOUDFLARE_R2_BUCKET`
  - `CLOUDFLARE_R2_ACCESS_KEY_ID`
  - `CLOUDFLARE_R2_SECRET_ACCESS_KEY`
  - `LIVE_CLOUDFLARE_OBJECT_KEY`
- Optional:
  - `CLOUDFLARE_R2_ENDPOINT_URL`
  - `CLOUDFLARE_R2_REGION`
  - `LIVE_CLOUDFLARE_URL_TTL_SECONDS`

Runpod live test (`tests/live/test_runpod_live.py`):

- Required:
  - `RUNPOD_API_KEY`
  - `RUNPOD_ENDPOINT_ID`
  - `LIVE_RUNPOD_VIDEO_URL`
- Optional:
  - `RUNPOD_API_BASE`
  - `LIVE_RUNPOD_TIMEOUT_SECONDS`

## Notes

- Live tests may incur cloud costs. Keep runs short and clean up resources.
- If `pytest` is not installed in your shell, install dependencies first:

```bash
python3 -m pip install -r requirements.txt
```
