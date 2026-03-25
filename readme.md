# Environment variable setup
```
TOOD runpod api_key
github PAT
github user
cloudfare api_key
cloudflare endpoint_id
```



python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# publisher-config.toml

## Upload to cloudflare
python3 main.py validate-config
python3 main.py upload-video

## 1) Generate pre-signed URL
```
python3 main.py validate-config
python3 main.py upload-video > upload.json
cat upload.json
The pre-signed URL is download_url in upload.json:

jq -r '.download_url' upload.json
```

## Docker installation
brew install docker
brew install --cask docker-desktop

## github Classic PATs:
https://github.com/settings/tokens/new
# becomes personal+access+token

## build docker file
cd /Users/jruggles/dev/aim/vault_poc
docker build -f runpod/templates/runpod_worker/Dockerfile -t docker_test/vault-poc-worker:latest .

## Choose worker/template from config
Set in `publisher-config.toml`:
```
[runpod]
worker_name = "runpod_worker"
template_name = "runpod_worker"
```
Then use:
```
make worker-build
```

## test github docker registry personal access token
 docker login ghcr.io -u jrruggles -p <personal access token>

## For Make file
export GHCR_USER=jrruggles
export CR_PAT=<personal+access+token>

worker-login
worker-push
worker-info

```
export GHCR_USER=jrruggles
export CR_PAT=YOUR_GHCR_PAT

make worker-login
make worker-build IMAGE=ghcr.io/docker_test/vault-poc-worker
make worker-push IMAGE=ghcr.io/docker_test/vault-poc-worker
```

## One step docker deploy
```
make deploy-worker IMAGE=ghcr.io/jrruggles/vault-poc-worker
```

## Test docker container locally
```
python3 main.py create-pre-signed-url

python3 - <<'PY'
import importlib.util
from pathlib import Path

worker_path = Path("runpod/workers/runpod_worker.py").resolve()
spec = importlib.util.spec_from_file_location("vault_runpod_worker", worker_path)
module = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(module)
handler = module.handler

event = {
  "input": {
    "consumer_config_path": "./consumer-config.toml",
    "validate": True,
    "verification": {
      "method": "decode_min_seconds",
      "min_playable_seconds": 1.0
    }
  }
}

print(handler(event))
PY

```

## List docker containers in repository
```
make worker-remote-images GHCR_OWNER=jrruggles GHCR_PACKAGE=docker_test

```

## Delete old non-tagged containers
```
make worker-remote-delete-all GHCR_OWNER=jrruggles GHCR_PACKAGE=docker_test
```

# Testing with runpod
## 1) Update config (publisher-config.toml)
```
[workflow]
upload_mode = "local_to_cloudflare"
run_job_mode = "cloudrunpod"
download_mode = "cloudflare_to_local"

[runpod]
endpoint_id = "YOUR_ENDPOINT_ID"
api_key = ""   # leave empty, use env var

```

## 2) Refresh your pre‑signed URL (local)
```
python3 main.py create-pre-signed-url

```

## 3) Submit the Runpod job (async /run)

```
export RUNPOD_API_KEY="rp_..."
python3 main.py run-job

```

## 4) Poll for output
```
python3 main.py job-status --job-id <JOB_ID>

```

## 5) Confirm success
Look for:
- output.download.size_bytes > 0
- output.verification.ok = true
```
```

## 6) Ensure it stops (cost control)
```
python3 main.py stop-job --job-id <JOB_ID>

```

## Optional: Set TTL on status
```
https://api.runpod.ai/v2/<ENDPOINT_ID>/status/<JOB_ID>?ttl=6000
```

## Optional - runpod-poll
```
python3 main.py runpod-poll --job-id <JOB_ID> --poll-interval 5 --timeout-seconds 180 --cancel-on-timeout

```
