from __future__ import annotations

import json
import time
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from .browser import (
    BrowserRuntime,
    clear_origin_data,
    clear_site_data,
    install_extension,
    primary_page,
    trigger,
    uninstall_extension,
    wait_content_script,
    wait_for_behavior,
    wait_page_ready,
)
from .collectors import collect_snapshot, profile_manifest, reset_profile
from .config import (
    CLEAR_STORAGE_TYPES,
    EXTENSIONS,
    EXTENSION_TAGS,
    ORIGIN,
    SITE_URL,
    ExtensionSpec,
    data_root,
    extension_id,
)
from .diff import classify_run
from .site import SiteServer


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text("utf-8"))


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def new_batch_id() -> str:
    root = data_root() / "batches"
    root.mkdir(parents=True, exist_ok=True)
    base = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = base
    suffix = 1
    while (root / candidate).exists():
        suffix += 1
        candidate = f"{base}-{suffix}"
    return candidate


def latest_batch() -> Path:
    root = data_root() / "batches"
    batches = sorted([p for p in root.glob("*") if p.is_dir()])
    if not batches:
        raise FileNotFoundError(f"no batches found under {root}")
    return batches[-1]


def site_url(run_id: str, canaries: dict[str, str]) -> str:
    """Build the synthetic-site URL with one canary per active extension tag."""
    if not canaries:
        raise ValueError("at least one canary is required")
    primary = canaries.get("default") or next(iter(canaries.values()))
    params = {"run_id": run_id, "canary": primary}
    for tag, canary in canaries.items():
        if tag == "default":
            continue
        params[f"canary_{tag}"] = canary
    return SITE_URL + "?" + urlencode(params)


def _load_snapshots(snapshot_dir: Path) -> dict[str, dict[str, Any]]:
    out = {}
    for stage in ("S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7a", "S7b", "S7c", "S7d", "S7"):
        path = snapshot_dir / f"{stage}.json"
        if path.exists():
            out[stage] = _read_json(path)
    return out


def run_experiment(
    runtime: BrowserRuntime,
    server: SiteServer,
    specs: list[ExtensionSpec],
    *,
    batch_dir: Path,
    batch_id: str,
    repeat: int,
) -> dict[str, Any]:
    if not specs:
        raise ValueError("run_experiment requires at least one extension")
    slugs = [spec.slug for spec in specs]
    label = "+".join(slugs)
    is_pair = len(slugs) > 1
    run_label = f"{label}-r{repeat}"
    run_id = uuid.uuid4().hex[:12]
    canaries = {
        slug: f"VSTG-{EXTENSION_TAGS[slug].upper()}-{uuid.uuid4()}"
        for slug in slugs
    }
    tag_canaries = {EXTENSION_TAGS[slug]: canaries[slug] for slug in slugs}
    primary_canary = canaries[slugs[0]]
    profile = batch_dir / "profiles" / run_label
    snapshot_dir = batch_dir / "snapshots" / run_label
    run: dict[str, Any] = {
        "batch_id": batch_id,
        "run_label": run_label,
        "run_id": run_id,
        "canary": primary_canary,
        "canaries": canaries,
        "extension_tags": {slug: EXTENSION_TAGS[slug] for slug in slugs},
        "extension": label,
        "extensions": slugs,
        "extension_name": " + ".join(spec.name for spec in specs),
        "extension_ids": {},
        "repeat": repeat,
        "profile": str(profile),
        "started_at": _now(),
        "status": "running",
        "stage_paths": {},
        "warnings": [],
        "errors": [],
        "oracle_events": [],
        "liveness": {},
        "installs": {},
        "uninstalls": {},
        "uninstall": {},
    }
    reset_profile(profile)
    url = site_url(run_id, tag_canaries)
    context = None
    try:
        # S0: clean profile, no extension. The page's own baseline artifact
        # (site_boot) is captured so it can be subtracted later.
        context = runtime.launch(profile)
        page = primary_page(context)
        page.goto(url, wait_until="load")
        wait_page_ready(page, run_id)
        page.wait_for_timeout(500)
        run["stage_paths"]["S0"] = collect_snapshot(
            context, page, stage="S0", run=run, snapshot_dir=snapshot_dir
        )["path"]
        context.close()
        context = None

        # S1-S5: install, observe, remove, recover.  Runtime installation via
        # CDP is required for Extensions.uninstall to recognize the extension
        # as unpacked on current Chromium builds.
        context = runtime.launch(profile)
        for spec in specs:
            installed = install_extension(context, spec.directory)
            run["installs"][spec.slug] = installed
            if not installed.get("success"):
                raise RuntimeError(
                    f"extension install failed for {spec.slug}: "
                    + "; ".join(installed.get("errors") or [])
                )
            ext_id = installed["id"]
            run["extension_ids"][spec.slug] = ext_id
            expected_id = extension_id(spec.slug)
            if ext_id != expected_id:
                run["warnings"].append(
                    f"runtime extension id {ext_id} for {spec.slug} differs from "
                    f"manifest-derived id {expected_id}"
                )
        if not is_pair:
            run["install"] = run["installs"][slugs[0]]
            run["extension_id"] = run["extension_ids"][slugs[0]]
        page = primary_page(context)
        page.goto(url, wait_until="load")
        wait_page_ready(page, run_id)
        for spec in specs:
            wait_content_script(page, spec.slug, run_id)
        page.wait_for_timeout(450)
        run["stage_paths"]["S1"] = collect_snapshot(
            context, page, stage="S1", run=run, snapshot_dir=snapshot_dir
        )["path"]

        trigger(page)
        for spec in specs:
            wait_for_behavior(page, spec.slug, run_id)
        run["stage_paths"]["S2"] = collect_snapshot(
            context, page, stage="S2", run=run, snapshot_dir=snapshot_dir
        )["path"]

        for spec in specs:
            uninstall = uninstall_extension(
                context, page, run["extension_ids"][spec.slug]
            )
            run["uninstalls"][spec.slug] = uninstall
            if not uninstall.get("success"):
                raise RuntimeError(
                    f"extension removal failed for {spec.slug}: "
                    + "; ".join(
                        uninstall.get("errors") or ["no CDP method succeeded"]
                    )
                )
        if not is_pair:
            run["uninstall"] = run["uninstalls"][slugs[0]]
        else:
            run["uninstall"] = {
                "success": all(
                    item.get("success") for item in run["uninstalls"].values()
                ),
                "by_extension": run["uninstalls"],
            }
        page.wait_for_timeout(350)
        run["stage_paths"]["S3"] = collect_snapshot(
            context, page, stage="S3", run=run, snapshot_dir=snapshot_dir
        )["path"]

        page.reload(wait_until="load")
        wait_page_ready(page, run_id)
        page.wait_for_timeout(650)
        run["stage_paths"]["S4"] = collect_snapshot(
            context, page, stage="S4", run=run, snapshot_dir=snapshot_dir
        )["path"]

        page.close()
        page = context.new_page()
        page.goto(url, wait_until="load")
        wait_page_ready(page, run_id)
        page.wait_for_timeout(650)
        run["stage_paths"]["S5"] = collect_snapshot(
            context, page, stage="S5", run=run, snapshot_dir=snapshot_dir
        )["path"]
        context.close()
        context = None

        # Disk-side manifest after the browser has released the profile.
        manifest_path = batch_dir / "disk" / f"{run_label}-after-S5.json"
        manifest = profile_manifest(profile, list(run["extension_ids"].values()))
        _write_json(manifest_path, manifest)
        run["disk_manifest"] = str(manifest_path)
        run["disk_file_count"] = manifest["file_count"]
        run["extension_ids_in_preferences"] = manifest[
            "extension_ids_in_preferences"
        ]
        run["extension_id_in_preferences"] = manifest[
            "extension_id_in_preferences"
        ]

        # S6: relaunch the same profile without the extension.
        context = runtime.launch(profile)
        page = primary_page(context)
        page.goto(url, wait_until="load")
        wait_page_ready(page, run_id)
        page.wait_for_timeout(900)
        run["stage_paths"]["S6"] = collect_snapshot(
            context, page, stage="S6", run=run, snapshot_dir=snapshot_dir
        )["path"]

        # S7a-S7d: selective recovery operations.  Each operation is applied
        # cumulatively and followed by a reload, so the first stage at which an
        # artifact disappears identifies the minimal eviction operation.
        run["clears"] = {}
        for stage in ("S7a", "S7b", "S7c", "S7d"):
            clear = clear_origin_data(
                context, page, ORIGIN, CLEAR_STORAGE_TYPES[stage]
            )
            run["clears"][stage] = clear
            if not clear.get("success"):
                run["warnings"].append(
                    f"{stage} clear failed ({CLEAR_STORAGE_TYPES[stage]}); stage is not clean"
                )
            page.reload(wait_until="load")
            wait_page_ready(page, run_id)
            page.wait_for_timeout(500)
            run["stage_paths"][stage] = collect_snapshot(
                context, page, stage=stage, run=run, snapshot_dir=snapshot_dir
            )["path"]

        # S7: clear all remaining site data, then reload.  This is the
        # clear-resistance test: anything still present at S7 survived a
        # standard all-storage clear.
        clear = clear_site_data(context, page, ORIGIN)
        run["clear"] = clear
        if not clear.get("success"):
            run["warnings"].append("site-data clear failed; S7 is not a clean clear stage")
        page.reload(wait_until="load")
        wait_page_ready(page, run_id)
        page.wait_for_timeout(650)
        run["stage_paths"]["S7"] = collect_snapshot(
            context, page, stage="S7", run=run, snapshot_dir=snapshot_dir
        )["path"]
        context.close()
        context = None

        # Oracle is evaluation ground truth only; it is not read by the
        # detector. Filter to this run to avoid cross-run contamination.
        run["oracle_events"] = [
            e for e in server.oracle.read() if e.get("run_id") == run_id
        ]
        if not run["oracle_events"]:
            run["warnings"].append("no oracle events received from the extension")
        run["status"] = "ok"
    except Exception as exc:
        run["status"] = "failed"
        run["errors"].append(f"{type(exc).__name__}: {exc}")
        run["traceback"] = traceback.format_exc()
    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass
        if run["status"] != "ok" and not run["oracle_events"]:
            try:
                run["oracle_events"] = [
                    e for e in server.oracle.read() if e.get("run_id") == run_id
                ]
            except Exception:
                pass
        run["finished_at"] = _now()
        run["stage_paths"] = {s: str(p) for s, p in run["stage_paths"].items()}

    snapshots = _load_snapshots(snapshot_dir)
    s3 = snapshots.get("S3", {})
    run["liveness"] = s3.get("liveness", {})
    classified = classify_run(run, snapshots)
    run["classification"] = {
        "strong": len([t for t in classified["tracks"] if t["confidence"] in ("confirmed", "probable")]),
        "possible": len([t for t in classified["tracks"] if t["confidence"] == "possible"]),
        "unattributed": len([t for t in classified["tracks"] if t["confidence"] == "unattributed"]),
        "residual": len(classified["residual"]),
    }
    _write_json(batch_dir / "runs" / f"{run_label}.json", run)
    _write_json(batch_dir / "classifications" / f"{run_label}.json", classified)
    return run


def run_all(
    extensions: list[str],
    *,
    repeats: int = 1,
    headless: bool = True,
    batch_id: str | None = None,
    pairs: list[list[str]] | None = None,
) -> dict[str, Any]:
    pair_groups = [list(pair) for pair in (pairs or [])]
    groups: list[list[str]] = [[slug] for slug in extensions] + pair_groups
    if not groups:
        raise ValueError("run_all requires at least one extension or pair")
    for group in groups:
        if len(group) not in (1, 2):
            raise ValueError("each run group must contain one or two extensions")
        if len(set(group)) != len(group):
            raise ValueError(f"duplicate extension in run group: {group}")
        for slug in group:
            if slug not in EXTENSIONS:
                raise ValueError(f"unknown extension: {slug}")
    batch_id = batch_id or new_batch_id()
    batch_dir = data_root() / "batches" / batch_id
    batch_dir.mkdir(parents=True, exist_ok=True)
    oracle_path = batch_dir / "oracle" / "events.jsonl"
    server = SiteServer(oracle_path)
    server.start()
    runtime = BrowserRuntime(headless=headless)
    started_at = _now()
    results: list[dict[str, Any]] = []
    try:
        _write_json(
            batch_dir / "batch.json",
            {
                "batch_id": batch_id,
                "started_at": started_at,
                "status": "running",
                "extensions": extensions,
                "pairs": pair_groups,
                "repeats": repeats,
                "origin": ORIGIN,
                "browser_channel": "chromium",
                "headless": headless,
            },
        )
        for group in groups:
            specs = [EXTENSIONS[slug] for slug in group]
            group_label = "+".join(group)
            for repeat in range(1, repeats + 1):
                print(
                    f"[vestige] run {group_label} repeat {repeat}/{repeats}",
                    flush=True,
                )
                result = run_experiment(
                    runtime,
                    server,
                    specs,
                    batch_dir=batch_dir,
                    batch_id=batch_id,
                    repeat=repeat,
                )
                results.append(result)
                if result["status"] == "ok":
                    print(
                        f"[vestige]   ok: strong={result['classification']['strong']} "
                        f"possible={result['classification']['possible']} "
                        f"liveness={any(info.get('alive_after_uninstall') for info in result['liveness'].values())}",
                        flush=True,
                    )
                else:
                    print(
                        f"[vestige]   FAILED: {'; '.join(result['errors'])}",
                        flush=True,
                    )
    finally:
        runtime.close()
        server.stop()
        finished_at = _now()
        summary = {
            "batch_id": batch_id,
            "started_at": started_at,
            "finished_at": finished_at,
            "status": "complete"
            if all(r["status"] == "ok" for r in results) and results
            else "partial",
            "extensions": extensions,
            "pairs": pair_groups,
            "repeats": repeats,
            "origin": ORIGIN,
            "runs": [
                {
                    "run_label": r["run_label"],
                    "extension": r["extension"],
                    "repeat": r["repeat"],
                    "status": r["status"],
                    "errors": r["errors"],
                    "classification": r.get("classification", {}),
                    "liveness": r.get("liveness", {}),
                }
                for r in results
            ],
        }
        _write_json(batch_dir / "batch.json", summary)
    return {
        "batch_id": batch_id,
        "batch_dir": str(batch_dir),
        "results": results,
        "summary": _read_json(batch_dir / "batch.json"),
    }


def load_batch(batch: str | Path = "latest") -> dict[str, Any]:
    path = latest_batch() if str(batch) == "latest" else Path(batch)
    if not path.is_absolute():
        path = data_root() / "batches" / str(batch)
    if not path.exists():
        raise FileNotFoundError(path)
    meta = _read_json(path / "batch.json")
    runs = []
    classifications = []
    for run_file in sorted((path / "runs").glob("*.json")):
        runs.append(_read_json(run_file))
    for cls_file in sorted((path / "classifications").glob("*.json")):
        classifications.append(_read_json(cls_file))
    status = [r.get("status") for r in runs]
    return {
        "path": path,
        "batch_id": meta.get("batch_id", path.name),
        "meta": meta,
        "runs": runs,
        "classifications": classifications,
        "ok_runs": len([s for s in status if s == "ok"]),
        "failed_runs": len([s for s in status if s != "ok"]),
    }


def batch_status(batch: str | Path = "latest") -> dict[str, Any]:
    data = load_batch(batch)
    return {
        "batch_id": data["batch_id"],
        "runs": len(data["runs"]),
        "ok": data["ok_runs"],
        "failed": data["failed_runs"],
        "path": str(data["path"]),
    }


def sleep(seconds: float) -> None:
    time.sleep(seconds)
