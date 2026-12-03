"""Device gateway CLI (`python -m scripts.send_meter`).

Reads meter-specific device key from SPARK_DEVICE_KEY environment variable and posts
a single completed UTC-aligned hourly interval reading to `/api/operations/ingest`.
For remote deployments over untrusted networks, always use an HTTPS endpoint URL.
"""

from __future__ import annotations

import argparse
import os
import sys
from urllib.parse import urlparse

import httpx


def main() -> int:
    parser = argparse.ArgumentParser(description="Send a meter interval reading using X-Device-Key.")
    parser.add_argument("--url", default="http://127.0.0.1:8000/api/operations/ingest", help="Ingestion endpoint URL")
    parser.add_argument("--timestamp", required=True, help="UTC hour-aligned ISO-8601 timestamp (e.g. 2026-10-01T10:00:00Z)")
    parser.add_argument("--value", required=True, type=float, help="Interval consumption value (kWh or L)")
    args = parser.parse_args()

    device_key = os.getenv("SPARK_DEVICE_KEY", "").strip()
    if not device_key:
        print("ERROR: SPARK_DEVICE_KEY environment variable is required.", file=sys.stderr)
        return 1

    parsed = urlparse(args.url)
    if parsed.scheme == "http" and parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        print("WARNING: Sending device credentials over plain HTTP to a non-local host is insecure. Use HTTPS in production.", file=sys.stderr)

    try:
        resp = httpx.post(
            args.url,
            headers={"X-Device-Key": device_key},
            json={"timestamp": args.timestamp, "value": args.value},
            timeout=15.0,
        )
        print(f"HTTP {resp.status_code}: {resp.text}")
        return 0 if resp.status_code < 400 else 1
    except Exception as exc:
        print(f"ERROR: Request failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
