"""Capture the documentation screenshots from a running Vestige app.

Usage: python scripts/shoot_docs.py [scan-id]

When no scan id is supplied, the newest complete case is used. Set
VESTIGE_URL to point at a server other than http://127.0.0.1:8787.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("VESTIGE_URL", "http://127.0.0.1:8787").rstrip("/")
OUT = Path(__file__).resolve().parents[1] / "docs" / "assets"


def latest_scan() -> str:
    with urllib.request.urlopen(BASE + "/api/scans", timeout=10) as response:
        scans = json.load(response).get("scans") or []
    for scan in scans:
        if scan.get("status") == "complete":
            return str(scan["id"])
    raise SystemExit("no complete scan found; run one first or pass a scan id")


def main() -> None:
    scan = sys.argv[1] if len(sys.argv) > 1 else latest_scan()
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": 1440, "height": 960},
            device_scale_factor=1,
            color_scheme="light",
        )
        page = context.new_page()

        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_timeout(900)
        page.screenshot(path=str(OUT / "overview.jpg"), type="jpeg", quality=84)

        page.goto(BASE + "/new", wait_until="networkidle")
        page.wait_for_timeout(700)
        page.screenshot(path=str(OUT / "new-scan.jpg"), type="jpeg", quality=84)

        page.goto(BASE + "/scans", wait_until="networkidle")
        page.wait_for_timeout(700)
        page.screenshot(path=str(OUT / "archive.jpg"), type="jpeg", quality=84)

        page.goto(f"{BASE}/scans/{scan}", wait_until="networkidle")
        page.wait_for_selector("text=Eviction ladder", timeout=20_000)
        page.wait_for_timeout(700)
        page.screenshot(path=str(OUT / "case-file.jpg"), type="jpeg", quality=84)

        evidence = page.locator(".evidence").first
        evidence.scroll_into_view_if_needed()
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / "artifact-ledger.jpg"), type="jpeg", quality=84)

        row = page.locator("table.artifact-table tbody tr").first
        row.click()
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / "artifact-drawer.jpg"), type="jpeg", quality=84)

        print("wrote", *(str(p.name) for p in sorted(OUT.glob("*.jpg"))))
        context.close()
        browser.close()


if __name__ == "__main__":
    main()
