#!/usr/bin/env python3
"""List GHCR container versions/tags for a package."""

from __future__ import annotations

import json
import os
import sys
import urllib.request


def main() -> int:
    owner = os.environ.get("GHCR_OWNER", "jrruggles")
    package = os.environ.get("GHCR_PACKAGE", "docker_test")
    token = os.environ.get("CR_PAT", "")

    if not token:
        print("CR_PAT is required", file=sys.stderr)
        return 1

    url = f"https://api.github.com/users/{owner}/packages/container/{package}/versions?per_page=100"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "vault-poc-make",
        },
    )
    with urllib.request.urlopen(req) as resp:  # noqa: S310
        data = json.loads(resp.read().decode("utf-8"))

    if not data:
        print(f"No versions found for {owner}/{package}")
        return 0

    print(f"GHCR package: {owner}/{package}")
    for version in data:
        tags = version.get("metadata", {}).get("container", {}).get("tags", [])
        created = version.get("created_at", "")
        updated = version.get("updated_at", "")
        digest = version.get("name", "")
        tags_str = ", ".join(tags) if tags else "(no tags)"
        print(f"- {tags_str} | created={created} | updated={updated} | digest={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
