from __future__ import annotations

import argparse
import json
import sys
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vestige",
        description="Canary-attributed post-uninstall browser-extension residual-state measurement",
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
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
