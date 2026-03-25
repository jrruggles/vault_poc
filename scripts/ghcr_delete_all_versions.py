#!/usr/bin/env python3
"""Delete all versions of a GHCR container package."""

from __future__ import annotations

import os
import sys
from typing import Any


def _requests() -> Any:
    try:
        import requests  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("requests is required. Install with: pip install -r requirements.txt") from exc
    return requests


def main() -> int:
    owner = os.environ.get("GHCR_OWNER", "jrruggles")
    package = os.environ.get("GHCR_PACKAGE", "docker_test")
    token = os.environ.get("CR_PAT", "")

    if not token:
        print("CR_PAT is required", file=sys.stderr)
        return 1

    api_base = f"https://api.github.com/users/{owner}/packages/container/{package}/versions"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "vault-poc-make",
    }

    requests = _requests()

    # List versions (paginated)
    versions: list[dict[str, Any]] = []
    page = 1
    while True:
        resp = requests.get(api_base, headers=headers, params={"per_page": 100, "page": page}, timeout=30)
        if resp.status_code == 404:
            print(f"Package not found: {owner}/{package}", file=sys.stderr)
            return 1
        resp.raise_for_status()
        batch = resp.json() or []
        if not batch:
            break
        versions.extend(batch)
        page += 1

    if not versions:
        print(f"No versions to delete for {owner}/{package}")
        return 0

    print(f"Deleting {len(versions)} version(s) from {owner}/{package}")
    deleted = 0
    for version in versions:
        vid = version.get("id")
        if not vid:
            continue
        delete_url = f"{api_base}/{vid}"
        dresp = requests.delete(delete_url, headers=headers, timeout=30)
        if dresp.status_code in (204, 202):
            deleted += 1
        else:
            print(f"Failed to delete version {vid}: {dresp.status_code} {dresp.text}")

    print(f"Deleted {deleted}/{len(versions)} version(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
