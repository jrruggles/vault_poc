#!/usr/bin/env python3
"""Runpod serverless entrypoint that uses the shared worker handler."""

from __future__ import annotations

import runpod  # type: ignore

from runpod_worker import handler


if __name__ == "__main__":
    runpod.serverless.start({"handler": handler})
