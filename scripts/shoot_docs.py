"""Capture the documentation screenshots from a running Vestige app.

Usage:
    python scripts/shoot_docs.py [scan-id] [--live] [--no-mobile]

When no scan id is supplied, the complete case with the richest evidence is
used. Set VESTIGE_URL to point at a server other than http://127.0.0.1:8787.

The desktop gallery is captured at 2x device pixels. ``--live`` starts a new
scan, captures the running pipeline and the cancel confirmation, lets it
finish, and then exits. The static gallery always uses the complete case.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import Locator, Page, sync_playwright

BASE = os.environ.get("VESTIGE_URL", "http://127.0.0.1:8787").rstrip("/")
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "assets"
DEMO_EXTENSION = ROOT / "extensions" / "e_combined"

VIEWPORT = {"width": 1520, "height": 1000}
MOBILE_VIEWPORT = {"width": 390, "height": 844}
QUALITY = 90

TABS = [
    ("artifacts", "Artifacts"),
    ("network", "Network"),
    ("storage", "Storage writes"),
    ("dom", "Page changes"),
    ("disk", "Disk"),
    ("screens", "Screens"),
    ("run", "Run log"),
]


def api(path: str, method: str = "GET", payload: dict | None = None) -> dict:
    request = urllib.request.Request(BASE + path, method=method)
    if payload is not None:
        request.data = json.dumps(payload).encode("utf-8")
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise SystemExit(f"{method} {path} -> {error.code}: {detail}") from error


def pick_scan(explicit: str | None) -> str:
    scans = api("/api/scans").get("scans") or []
    if explicit:
        match = next((scan for scan in scans if scan.get("id") == explicit), None)
        if match is None:
            raise SystemExit(f"scan {explicit!r} is not in the archive")
        if match.get("status") != "complete":
            raise SystemExit(f"scan {explicit!r} is {match.get('status')}, not complete")
        return explicit

    complete = [scan for scan in scans if scan.get("status") == "complete"]
    if not complete:
        raise SystemExit("no complete scan found; run one first or pass a scan id")

    def score(scan: dict) -> tuple[int, int, str]:
        summary = scan.get("summary") or {}
        evidence = (
            (summary.get("residual_total") or 0)
            + (summary.get("requests") or 0)
            + (summary.get("mutations") or 0)
        )
        return evidence, int(scan.get("event_count") or 0), str(scan.get("created_at") or "")

    return str(max(complete, key=score)["id"])


def settle(page: Page, milliseconds: int = 500) -> None:
    try:
        page.wait_for_function("document.fonts.status === 'loaded'", timeout=5_000)
    except Exception:
        pass
    page.wait_for_timeout(milliseconds)


def visit(page: Page, path: str) -> None:
    page.goto(BASE + path, wait_until="networkidle", timeout=45_000)
    settle(page)


def shot(page: Page, name: str, *, full_page: bool = False) -> Path:
    path = OUT / name
    page.screenshot(
        path=str(path),
        type="jpeg",
        quality=QUALITY,
        full_page=full_page,
        animations="disabled",
        caret="hide",
    )
    print(f"  {name}  {path.stat().st_size / 1024:.0f} KiB")
    return path


def shot_element(locator: Locator, name: str) -> Path:
    path = OUT / name
    locator.scroll_into_view_if_needed(timeout=10_000)
    locator.page.wait_for_timeout(350)
    locator.screenshot(
        path=str(path),
        type="jpeg",
        quality=QUALITY,
        animations="disabled",
        caret="hide",
    )
    print(f"  {name}  {path.stat().st_size / 1024:.0f} KiB")
    return path


def scroll_to(locator: Locator, offset: int = 96) -> None:
    locator.evaluate(
        """(element, offset) => {
            const top = element.getBoundingClientRect().top + window.scrollY - offset;
            window.scrollTo({ top: Math.max(0, top), left: 0, behavior: 'instant' });
        }""",
        offset,
    )
    locator.page.wait_for_timeout(400)


def capture_overview(page: Page) -> None:
    visit(page, "/")
    page.wait_for_selector("text=Recent case files", timeout=20_000)
    settle(page, 500)
    shot(page, "overview.jpg")


def capture_intake(page: Page) -> None:
    visit(page, "/new")
    page.wait_for_selector("text=Extension source", timeout=20_000)
    settle(page, 400)
    shot(page, "new-scan.jpg")

    if DEMO_EXTENSION.is_dir():
        source = page.get_by_label("Extension source")
        source.fill(str(DEMO_EXTENSION))
        page.get_by_role("button", name="Read manifest").click()
        page.wait_for_selector(".dossier-name", timeout=30_000)
        settle(page, 700)
        shot(page, "new-scan-manifest.jpg")

        scroll_to(
            page.locator("section.form-section").filter(has_text="Capture options").first,
            96,
        )
        shot(page, "new-scan-options.jpg")
        print("  (manifest preview uses the bundled e_combined test extension)")
    else:
        print(f"  ! skipped manifest preview; {DEMO_EXTENSION} is missing")


def capture_archive(page: Page) -> None:
    visit(page, "/scans")
    page.wait_for_selector("text=Every case file", timeout=20_000)
    settle(page, 400)
    shot(page, "archive.jpg")

    search = page.get_by_label("Search case files")
    search.fill("vestige")
    settle(page, 450)
    shot(page, "archive-search.jpg")
    search.fill("")
    settle(page, 250)


def capture_case(page: Page, scan: str) -> None:
    visit(page, f"/scans/{scan}")
    page.wait_for_selector("text=Eviction ladder", timeout=30_000)
    settle(page, 700)
    shot(page, "case-file.jpg")

    scroll_to(page.locator(".reading-grid").first, 150)
    shot(page, "case-reading.jpg")

    ladder = page.locator("section.section", has=page.locator(".ladder-table")).first
    if ladder.count():
        shot_element(ladder, "case-ladder.jpg")

    evidence = page.locator(".evidence").first
    evidence.scroll_into_view_if_needed(timeout=10_000)
    page.wait_for_timeout(400)

    for key, label in TABS:
        page.get_by_role("tab", name=re.compile(rf"^{re.escape(label)}")).click()
        page.wait_for_timeout(550)
        if key == "screens":
            page.wait_for_selector(".shot-card img", timeout=15_000)
            page.wait_for_function(
                "() => [...document.querySelectorAll('.shot-card img')].every((img) => img.complete)",
                timeout=15_000,
            )
        shot_element(page.locator(".evidence").first, f"evidence-{key}.jpg")

    page.get_by_role("tab", name=re.compile(r"^Artifacts")).click()
    page.wait_for_timeout(500)
    row = page.locator("table.artifact-table tbody tr").first
    row.click()
    page.wait_for_selector(".drawer", timeout=10_000)
    settle(page, 550)
    shot(page, "artifact-drawer.jpg")
    page.keyboard.press("Escape")
    page.wait_for_selector(".drawer", state="detached", timeout=10_000)

    page.get_by_role("tab", name=re.compile(r"^Screens")).click()
    page.wait_for_selector(".shot-card", timeout=15_000)
    page.locator(".shot-card").first.click()
    page.wait_for_selector(".drawer", timeout=10_000)
    page.wait_for_function(
        "() => { const img = document.querySelector('.shot-full'); return img && img.complete; }",
        timeout=15_000,
    )
    settle(page, 550)
    shot(page, "screenshot-preview.jpg")
    page.keyboard.press("Escape")
    page.wait_for_selector(".drawer", state="detached", timeout=10_000)

    method = page.locator("section.method-section").first
    if method.count():
        shot_element(method, "case-method.jpg")

    visit(page, f"/api/scans/{scan}/report")
    settle(page, 750)
    shot(page, "case-report.jpg")

    visit(page, f"/scans/{scan}")
    page.wait_for_selector("text=Eviction ladder", timeout=30_000)
    page.evaluate("window.scrollTo({ top: 0, behavior: 'instant' })")
    page.get_by_role("button", name="Delete case file").click()
    page.wait_for_selector("[role='alertdialog']", timeout=10_000)
    settle(page, 400)
    shot(page, "delete-dialog.jpg")
    page.keyboard.press("Escape")
    page.wait_for_selector("[role='alertdialog']", state="detached", timeout=10_000)


def capture_settings(page: Page) -> None:
    visit(page, "/settings")
    page.wait_for_selector("text=The workbench, locally", timeout=20_000)
    settle(page, 500)
    shot(page, "settings.jpg")

    scroll_to(
        page.locator(".section-head").filter(has_text="Browser engines").first,
        120,
    )
    shot(page, "settings-engines.jpg")


def capture_mobile(browser) -> None:
    context = browser.new_context(
        viewport=MOBILE_VIEWPORT,
        device_scale_factor=3,
        color_scheme="light",
        is_mobile=True,
        has_touch=True,
    )
    page = context.new_page()
    visit(page, "/")
    page.wait_for_selector(".mobile-nav", state="visible", timeout=20_000)
    settle(page, 500)
    shot(page, "mobile-overview.jpg")

    visit(page, f"/scans/{MOBILE_SCAN}")
    page.wait_for_selector(".mobile-nav", state="visible", timeout=20_000)
    page.wait_for_selector("text=Eviction ladder", timeout=30_000)
    settle(page, 600)
    shot(page, "mobile-case.jpg")

    scroll_to(page.locator(".evidence").first, 92)
    page.wait_for_timeout(500)
    shot(page, "mobile-evidence.jpg")
    context.close()


MOBILE_SCAN = ""


def capture_live(browser) -> None:
    browsers = api("/api/browsers").get("browsers") or []
    usable = [item for item in browsers if item.get("supported")]
    if not usable:
        print("  ! skipped live capture; no supported browser engine")
        return
    engine = next((item for item in usable if item.get("id") == "playwright"), usable[0])

    if not DEMO_EXTENSION.is_dir():
        print(f"  ! skipped live capture; {DEMO_EXTENSION} is missing")
        return

    summary = api(
        "/api/scans",
        "POST",
        {
            "source": str(DEMO_EXTENSION),
            "browser_id": engine["id"],
            "headless": True,
            "trigger_limit": 8,
            "keep_profile": False,
        },
    )
    live_id = str(summary["id"])
    print(f"  live scan {live_id} started on {engine.get('name', engine['id'])}")

    context = browser.new_context(
        viewport=VIEWPORT,
        device_scale_factor=2,
        color_scheme="light",
    )
    page = context.new_page()
    page.goto(f"{BASE}/scans/{live_id}", wait_until="networkidle", timeout=30_000)
    page.wait_for_selector(".live-panel", timeout=45_000)
    page.wait_for_function(
        "() => document.querySelectorAll('.event-row').length >= 6", timeout=60_000
    )
    page.wait_for_timeout(400)
    shot(page, "live-scan.jpg")

    shot_element(page.locator(".live-panel").first, "live-capture.jpg")

    cancel = page.get_by_role("button", name="Cancel", exact=True)
    if cancel.count():
        cancel.first.click()
        page.wait_for_selector("[role='alertdialog']", timeout=10_000)
        settle(page, 350)
        shot(page, "live-cancel-dialog.jpg")
        page.locator("[role='alertdialog']").get_by_role("button", name="Cancel").click()
        page.wait_for_selector("[role='alertdialog']", state="detached", timeout=10_000)
        print("  (cancel confirmation dismissed; the scan was left running)")
    else:
        print("  ! live scan completed before the cancel dialog could be opened")

    context.close()

    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        current = api(f"/api/scans/{live_id}")["scan"]
        if current.get("status") != "running":
            print(f"  live scan finished: {current.get('status')}")
            return
        time.sleep(3)
    print("  ! live scan is still running after 180s; leaving it to the engine")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scan", nargs="?", help="complete scan id (default: richest case)")
    parser.add_argument("--live", action="store_true", help="also capture a running scan")
    parser.add_argument("--no-mobile", action="store_true", help="skip the mobile viewport")
    args = parser.parse_args()

    global MOBILE_SCAN
    MOBILE_SCAN = pick_scan(args.scan)
    OUT.mkdir(parents=True, exist_ok=True)

    try:
        health = api("/api/health")
    except Exception as error:  # noqa: BLE001 - a readable message is the point
        raise SystemExit(
            f"cannot reach the app at {BASE}: {error}\n"
            "start it with: python -m vestige.cli app --no-window --port 8787"
        ) from error
    print(f"Vestige {health.get('version')} at {BASE}")
    print(f"case: {MOBILE_SCAN}")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        context = browser.new_context(
            viewport=VIEWPORT,
            device_scale_factor=2,
            color_scheme="light",
        )
        page = context.new_page()

        print("desktop")
        capture_overview(page)
        capture_intake(page)
        capture_archive(page)
        capture_case(page, MOBILE_SCAN)
        capture_settings(page)
        context.close()

        if not args.no_mobile:
            print("mobile")
            capture_mobile(browser)

        if args.live:
            print("live scan")
            capture_live(browser)

        browser.close()

    files = sorted(OUT.glob("*.jpg"))
    total = sum(path.stat().st_size for path in files)
    print(f"wrote {len(files)} images, {total / 1024 / 1024:.1f} MiB in {OUT}")


if __name__ == "__main__":
    main()
