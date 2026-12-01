"""Smoke test against the deployed system (or docker compose).

Only reads, so it is safe to run against production. Uses the standard library
only, so it runs anywhere with Python 3.

    python tests/smoke/smoke_test.py \
        --bill https://sdd-xx-g2-bill.<region>.azurecontainerapps.io \
        --split https://sdd-xx-g2-split.<region>.azurecontainerapps.io \
        --ui https://<name>.azurestaticapps.net

The URLs can also come from BILL_URL, SPLIT_URL and UI_URL. Only the Split
Service URL is required.
Container Apps scale to zero and Azure SQL pauses, so the first request can be
slow. Each check is retried for up to --wait seconds before it counts as failed.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request


def fetch(url, headers=None):
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def check(name, wait, test):
    deadline = time.time() + wait
    last = None
    while True:
        try:
            ok, detail = test()
        except (OSError, ValueError) as error:
            ok, detail = False, str(error)
        if ok:
            print(f"PASS  {name}")
            return True
        last = detail
        if time.time() >= deadline:
            print(f"FAIL  {name}: {last}")
            return False
        time.sleep(5)


def health(base):
    def test():
        status, _, body = fetch(f"{base}/health")
        return status == 200 and json.loads(body).get("status") == "ok", f"status {status}"

    return test


def menu(base):
    def test():
        status, _, body = fetch(f"{base}/menu")
        return status == 200 and isinstance(json.loads(body), list), f"status {status}"

    return test


def cors(base, ui):
    def test():
        status, headers, _ = fetch(f"{base}/health", {"Origin": ui})
        allowed = {k.lower(): v for k, v in headers.items()}.get("access-control-allow-origin")
        return allowed == ui, f"status {status}, allow-origin {allowed!r}"

    return test


def clean_error(base):
    """Asking for a bill that doesn't exist gives a JSON error, not a crash page."""

    def test():
        status, _, body = fetch(f"{base}/api/bills/0")
        data = json.loads(body)
        return status in (404, 409, 503) and "error" in data, f"status {status}"

    return test


def ui_page(ui):
    def test():
        status, _, body = fetch(ui)
        return status == 200 and b"<html" in body.lower(), f"status {status}"

    return test


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--bill", default=os.environ.get("BILL_URL"))
    parser.add_argument("--split", default=os.environ.get("SPLIT_URL"))
    parser.add_argument("--ui", default=os.environ.get("UI_URL"))
    parser.add_argument("--wait", type=int, default=180, help="seconds to wait per check")
    args = parser.parse_args()
    if not args.split:
        parser.error("give --split (or SPLIT_URL)")

    # --bill is optional: the Bill Service can't be reached from outside while its
    # ingress is internal.
    bill = args.bill.rstrip("/") if args.bill else None
    split = args.split.rstrip("/")
    ui = args.ui.rstrip("/") if args.ui else None
    checks = [
        ("Split Service /health", health(split)),
        ("Split Service gives a clean error for a missing bill", clean_error(split)),
    ]
    if bill:
        checks += [("Bill Service /health", health(bill)), ("Bill Service /menu", menu(bill))]
    if ui:
        checks.append(("UI loads", ui_page(ui)))
    if ui and bill:
        checks.append(("Bill Service allows the UI origin (CORS)", cors(bill, ui)))

    results = [check(name, args.wait, test) for name, test in checks]
    print(f"\n{sum(results)}/{len(results)} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
