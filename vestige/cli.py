from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import webbrowser
from pathlib import Path

from . import __version__
from .config import EXTENSIONS, ORIGIN, ROOT, extension_id
from .report import build_report
from .runner import batch_status, data_root, latest_batch, load_batch, run_all


def _extensions(value: str) -> list[str]:
    names = [x.strip() for x in value.split(",") if x.strip()]
    unknown = [x for x in names if x not in EXTENSIONS]
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown extension(s): {', '.join(unknown)}")
    return names


def _pair(value: str) -> list[str]:
    names = [x.strip() for x in value.split("+") if x.strip()]
    unknown = [x for x in names if x not in EXTENSIONS]
    if unknown:
        raise argparse.ArgumentTypeError(f"unknown extension(s): {', '.join(unknown)}")
    if len(names) != 2:
        raise argparse.ArgumentTypeError("a pair must contain exactly two slugs, e.g. a_dom+e_combined")
    if len(set(names)) != 2:
        raise argparse.ArgumentTypeError("a pair must contain two different extensions")
    if "control" in names:
        raise argparse.ArgumentTypeError("the control extension cannot be a dual-attribution writer")
    return names


def cmd_run(args: argparse.Namespace) -> int:
    extensions = args.extensions or list(EXTENSIONS)
    result = run_all(
        extensions,
        repeats=args.repeats,
        headless=not args.headed,
        batch_id=args.batch,
    )
    report_path = None
    if not args.no_report:
        report = build_report(result["batch_id"], min_confidence=args.min_confidence)
        report_path = report["html"]
        print(f"[vestige] report: {report_path}", flush=True)
    print(
        json.dumps(
            {
                "batch_id": result["batch_id"],
                "batch_dir": result["batch_dir"],
                "status": result["summary"]["status"],
                "runs": len(result["results"]),
                "failed": len([r for r in result["results"] if r["status"] != "ok"]),
                "report": report_path,
            },
            indent=2,
        )
    )
    return 0 if result["results"] and all(r["status"] == "ok" for r in result["results"]) else 1


def cmd_pair(args: argparse.Namespace) -> int:
    result = run_all(
        [],
        repeats=args.repeats,
        headless=not args.headed,
        batch_id=args.batch,
        pairs=args.pairs,
    )
    report_path = None
    if not args.no_report:
        report = build_report(result["batch_id"], min_confidence=args.min_confidence)
        report_path = report["html"]
        print(f"[vestige] report: {report_path}", flush=True)
    print(
        json.dumps(
            {
                "batch_id": result["batch_id"],
                "batch_dir": result["batch_dir"],
                "status": result["summary"]["status"],
                "runs": len(result["results"]),
                "failed": len([r for r in result["results"] if r["status"] != "ok"]),
                "pairs": args.pairs,
                "report": report_path,
            },
            indent=2,
        )
    )
    return 0 if result["results"] and all(r["status"] == "ok" for r in result["results"]) else 1


def cmd_report(args: argparse.Namespace) -> int:
    result = build_report(args.batch, min_confidence=args.min_confidence)
    print(result["html"])
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    data = batch_status(args.batch)
    print(json.dumps(data, indent=2))
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    for slug, spec in EXTENSIONS.items():
        print(f"{slug:12s} {extension_id(slug)}  {spec.name}")
    print(f"\norigin: {ORIGIN}")
    print(f"data:   {data_root()}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    ok = True
    print(f"vestige {__version__}")
    print(f"root: {ROOT}")
    print(f"data: {data_root()}")
    try:
        from .app.server import STATIC_ROOT, app_data_root

        print(f"app store: {app_data_root()}")
        print(f"ui bundle: {'present' if (STATIC_ROOT / 'index.html').exists() else 'MISSING'}")
    except Exception as exc:
        ok = False
        print(f"app: FAILED: {exc}")
    try:
        from playwright.sync_api import sync_playwright

        pw = sync_playwright().start()
        print(f"playwright chromium: {pw.chromium.executable_path}")
        pw.stop()
    except Exception as exc:
        ok = False
        print(f"playwright: FAILED: {exc}")
    for slug, spec in EXTENSIONS.items():
        manifest = spec.directory / "manifest.json"
        content = spec.directory / "content.js"
        background = spec.directory / "background.js"
        missing = [str(p.name) for p in (manifest, content, background) if not p.exists()]
        status = "ok" if not missing else "MISSING " + ",".join(missing)
        print(f"extension {slug:12s} id={extension_id(slug)} {status}")
        if missing:
            ok = False
    try:
        batches = sorted((data_root() / "batches").glob("*"))
        print(f"batches: {len(batches)}")
        if batches:
            print(f"latest:  {batches[-1]}")
    except Exception:
        pass
    print("doctor:", "ok" if ok else "issues found")
    return 0 if ok else 1


def cmd_setup(args: argparse.Namespace) -> int:
    """Check and optionally install the runtime pieces a fresh install needs."""
    import subprocess

    from .app.server import STATIC_ROOT, app_data_root
    from .real.browser import detect_browsers

    print(f"vestige {__version__}")
    print(f"app data: {app_data_root()}")
    print(f"ui bundle: {'present' if (STATIC_ROOT / 'index.html').exists() else 'MISSING'}")

    if args.install_chromium:
        print("[vestige] installing the managed Playwright Chromium…", flush=True)
        completed = subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            check=False,
        )
        if completed.returncode != 0:
            print(
                "[vestige] Chromium install failed. Run `python -m playwright install chromium` "
                "inside the environment that owns Vestige.",
                file=sys.stderr,
            )
            return 1

    browsers = detect_browsers()
    usable = [browser for browser in browsers if browser.supported and browser.path]
    print("\nbrowsers:")
    for browser in browsers:
        state = "ready" if browser.supported and browser.path else "unavailable"
        print(
            f"  {browser.id:12s} {browser.name:20s} {browser.version:24s} {state}"
        )
        if not browser.supported:
            print(f"  {'':12s} {browser.note}")

    if not usable:
        print(
            "\nNo supported Chromium browser was found. Install Google Chrome, Edge or Brave, "
            "or run `vestige setup --install-chromium`.",
            file=sys.stderr,
        )
        return 1
    print("\nsetup: ok - run `vestige` to open the workbench")
    return 0


def cmd_spike(args: argparse.Namespace) -> int:
    print("[vestige] week-1-style spike: extension A, one repeat", flush=True)
    result = run_all(["a_dom"], repeats=1, headless=not args.headed)
    report = build_report(result["batch_id"])
    run = result["results"][0]
    print(
        json.dumps(
            {
                "status": run["status"],
                "uninstall": run.get("uninstall"),
                "liveness": run.get("liveness"),
                "classification": run.get("classification"),
                "report": report["html"],
            },
            indent=2,
        )
    )
    return 0 if run["status"] == "ok" else 1


def _wait_for_health(url: str, timeout: float = 20.0) -> bool:
    import urllib.error
    import urllib.request

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as response:
                if response.status == 200:
                    return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.2)
    return False


def cmd_app(args: argparse.Namespace) -> int:
    import uvicorn

    from .app.server import STATIC_ROOT, create_app

    if not (STATIC_ROOT / "index.html").exists():
        print(
            "[vestige] UI bundle missing; run `npm install && npm run build` in ui/",
            file=sys.stderr,
        )
        return 1
    if args.host not in ("127.0.0.1", "localhost"):
        print(
            f"[vestige] warning: binding {args.host}; the API has no authentication",
            file=sys.stderr,
        )

    url = f"http://{args.host}:{args.port}/"
    config = uvicorn.Config(
        create_app(),
        host=args.host,
        port=args.port,
        log_level="warning" if not args.verbose else "info",
        access_log=args.verbose,
    )
    server = uvicorn.Server(config)

    if args.no_window:
        print(f"[vestige] serving {url}")
        server.run()
        return 0

    thread = threading.Thread(target=server.run, name="vestige-api", daemon=True)
    thread.start()
    if not _wait_for_health(f"{url}api/health"):
        print("[vestige] API did not become ready; check the port", file=sys.stderr)
        server.should_exit = True
        thread.join(timeout=5)
        return 1

    window = None
    try:
        import webview

        window = webview.create_window(
            "Vestige",
            url,
            width=1440,
            height=940,
            min_size=(1080, 700),
            background_color="#f3efe4",
        )
        webview.start()
    except Exception as exc:
        print(f"[vestige] native window unavailable ({exc}); opening browser", file=sys.stderr)
        webbrowser.open(url)
        try:
            while thread.is_alive():
                time.sleep(0.4)
        except KeyboardInterrupt:
            pass
    finally:
        server.should_exit = True
        thread.join(timeout=8)
        if window is not None:
            try:
                window.destroy()
            except Exception:
                pass
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    from .app.server import app_data_root
    from .real.browser import browser_by_id
    from .real.scanner import ScanManager, ScanStore

    browser = browser_by_id(args.browser)
    if not browser.supported:
        print(f"[vestige] browser unsupported: {browser.note}", file=sys.stderr)
        return 2
    store = ScanStore(app_data_root() / "scans")
    manager = ScanManager(store)
    scan = manager.submit(
        args.source,
        args.browser,
        {
            "headless": not args.headed,
            "trigger_limit": args.limit,
            "keep_profile": args.keep_profile,
        },
    )
    scan_id = str(scan["id"])
    print(f"[vestige] scan {scan_id}", flush=True)
    print(f"[vestige] store {store.root}", flush=True)
    if not args.quiet:
        last = ""
        try:
            while True:
                current = store.load(scan_id)
                line = f"{current.get('progress', 0):3d}%  {current.get('phase', '')}  {current.get('message', '')}"
                if line != last:
                    print(line, flush=True)
                    last = line
                if current.get("status") not in ("queued", "running"):
                    break
                time.sleep(0.7)
        except KeyboardInterrupt:
            manager.cancel(scan_id)
            print("[vestige] cancelling…", file=sys.stderr)
            while True:
                current = store.load(scan_id)
                if current.get("status") not in ("queued", "running"):
                    break
                time.sleep(0.4)
    else:
        while True:
            current = store.load(scan_id)
            if current.get("status") not in ("queued", "running"):
                break
            time.sleep(0.5)
    manager.shutdown()
    result = store.load(scan_id)
    summary = result.get("summary") or {}
    print(
        json.dumps(
            {
                "id": scan_id,
                "status": result.get("status"),
                "path": str(store.scan_dir(scan_id)),
                "report": (result.get("paths") or {}).get("report"),
                "residual": summary.get("residual_total", 0),
                "persistent": summary.get("persistent_total", 0),
                "evicted": summary.get("evicted_total", 0),
                "requests": summary.get("requests", 0),
                "warnings": result.get("warnings", []),
                "error": result.get("error"),
            },
            indent=2,
        )
    )
    return 0 if result.get("status") == "complete" else 1


def cmd_inspect(args: argparse.Namespace) -> int:
    import shutil
    import uuid

    from .app.server import app_data_root
    from .real.acquire import AcquireError, acquire, capabilities

    token = f"cli-{uuid.uuid4().hex[:8]}"
    destination = app_data_root() / "inspect" / token
    try:
        bundle = acquire(args.source, destination)
        data = bundle.to_public_dict()
        data["capabilities"] = capabilities(bundle)
        print(json.dumps(data, indent=2, default=str))
        return 0
    except AcquireError as exc:
        print(f"[vestige] {exc}", file=sys.stderr)
        return 2
    finally:
        shutil.rmtree(destination, ignore_errors=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vestige",
        description="Local evidence workbench for browser-extension behavior, residue, and eviction",
    )
    parser.add_argument("--version", action="version", version=f"vestige {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run one or more extensions through S0-S7")
    run.add_argument(
        "--extensions",
        type=_extensions,
        default=None,
        help="comma-separated extension slugs (default: all)",
    )
    run.add_argument("--repeats", type=int, default=1, help="repeats per extension (default: 1)")
    run.add_argument("--headed", action="store_true", help="run a visible browser")
    run.add_argument("--batch", default=None, help="batch id (default: timestamp)")
    run.add_argument("--no-report", action="store_true", help="skip HTML report generation")
    run.add_argument(
        "--min-confidence",
        choices=["confirmed", "probable", "possible"],
        default="probable",
        help="minimum confidence for the matrix (default: probable)",
    )
    run.set_defaults(func=cmd_run)

    pair = sub.add_parser(
        "pair",
        help="run two extensions simultaneously with independent canaries",
    )
    pair.add_argument(
        "--pair",
        dest="pairs",
        type=_pair,
        action="append",
        required=True,
        metavar="A+B",
        help="two extension slugs separated by '+', repeatable",
    )
    pair.add_argument("--repeats", type=int, default=1, help="repeats per pair (default: 1)")
    pair.add_argument("--headed", action="store_true", help="run a visible browser")
    pair.add_argument("--batch", default=None, help="batch id (default: timestamp)")
    pair.add_argument("--no-report", action="store_true", help="skip HTML report generation")
    pair.add_argument(
        "--min-confidence",
        choices=["confirmed", "probable", "possible"],
        default="probable",
        help="minimum confidence for the matrix (default: probable)",
    )
    pair.set_defaults(func=cmd_pair)

    spike = sub.add_parser("spike", help="run the minimal extension A kill-switch spike")
    spike.add_argument("--headed", action="store_true")
    spike.set_defaults(func=cmd_spike)

    report = sub.add_parser("report", help="render a report from a batch")
    report.add_argument("--batch", default="latest")
    report.add_argument(
        "--min-confidence",
        choices=["confirmed", "probable", "possible"],
        default="probable",
    )
    report.set_defaults(func=cmd_report)

    status = sub.add_parser("status", help="show a batch summary")
    status.add_argument("--batch", default="latest")
    status.set_defaults(func=cmd_status)

    listing = sub.add_parser("list", help="list controlled extensions and IDs")
    listing.set_defaults(func=cmd_list)

    doctor = sub.add_parser("doctor", help="check browser and extension prerequisites")
    doctor.set_defaults(func=cmd_doctor)

    setup = sub.add_parser("setup", help="check or install runtime prerequisites")
    setup.add_argument(
        "--install-chromium",
        action="store_true",
        help="download the managed Playwright Chromium runtime",
    )
    setup.set_defaults(func=cmd_setup)

    app = sub.add_parser("app", help="launch the local Vestige application")
    app.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1)")
    app.add_argument("--port", type=int, default=8787, help="port (default: 8787)")
    app.add_argument(
        "--no-window",
        action="store_true",
        help="serve the UI without opening a native window",
    )
    app.add_argument("--verbose", action="store_true", help="log HTTP requests")
    app.set_defaults(func=cmd_app)

    scan = sub.add_parser("scan", help="scan one real extension source")
    scan.add_argument("source", help="folder, CRX/XPI/ZIP file, or Chrome Web Store ID/URL")
    scan.add_argument("--browser", default="playwright", help="browser id (default: playwright)")
    scan.add_argument("--headed", action="store_true", help="show the disposable browser")
    scan.add_argument("--limit", type=int, default=8, help="maximum trigger pages (default: 8)")
    scan.add_argument(
        "--keep-profile",
        action="store_true",
        help="retain the raw profile after the disk manifest is read",
    )
    scan.add_argument("--quiet", action="store_true", help="only print the final JSON")
    scan.set_defaults(func=cmd_scan)

    inspect = sub.add_parser("inspect", help="read an extension bundle without scanning")
    inspect.add_argument("source", help="folder, CRX/XPI/ZIP file, or Chrome Web Store ID/URL")
    inspect.set_defaults(func=cmd_inspect)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw = list(sys.argv[1:] if argv is None else argv)
    if not raw:
        raw = ["app"]
    args = parser.parse_args(raw)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
