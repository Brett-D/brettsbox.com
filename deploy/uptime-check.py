#!/usr/bin/env python3
"""Public uptime check for the golf tee sheet: the app page and the booking API both answer.

    python3 deploy/uptime-check.py https://brettsbox.com

Retries for about a minute so a brief network blip doesn't raise an alert. Exits nonzero with the
reason on stderr when either check still fails.
"""
import argparse
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HEALTH = Path(__file__).resolve().parent / "golf-health.py"


def page_ok(url: str) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "brettsbox-uptime-check"})
    with urllib.request.urlopen(request, timeout=10) as response:
        body = response.read(500_000).decode("utf-8", "replace")
    if response.status != 200 or "<title>Tee Sheet</title>" not in body:
        raise ValueError("the page is not the tee sheet app")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="site origin, e.g. https://brettsbox.com")
    parser.add_argument("--wait", type=float, default=60, help="seconds to keep retrying a failing check")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    problems = []

    deadline = time.monotonic() + args.wait
    while True:
        try:
            page_ok(f"{base}/golf/")
            break
        except (OSError, ValueError) as exc:
            if time.monotonic() >= deadline:
                problems.append(f"{base}/golf/: {exc}")
                break
            time.sleep(5)

    api = subprocess.run([sys.executable, str(HEALTH), "--wait", str(args.wait), f"{base}/api/golf/app"],
                         capture_output=True, text=True)
    if api.returncode:
        problems.append(api.stderr.strip() or f"{base}/api/golf/app: no valid answer")

    for problem in problems:
        print(problem, file=sys.stderr)
    if not problems:
        print(f"{base}: tee sheet page and booking API are up")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
