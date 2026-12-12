from __future__ import annotations

"""Real-extension scan pipeline.

The pipeline is intentionally evidence-first: every stage writes a snapshot and
an event before the UI sees a result. Controlled canary experiments remain in
the original runner; this module never relies on extension cooperation.
"""

import hashlib
import json
import re
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import data_root
from .acquire import AcquireError, ExtensionBundle, acquire, capabilities
from .browser import ChromiumSession, browser_by_id, detect_browsers
from .triggers import TriggerPage, TriggerServer, plan_triggers

STAGES = [
    ("prepare", "Prepare extension"),
    ("launch", "Launch isolated browser"),
    ("baseline", "Capture baseline"),
    ("install", "Install extension"),
    ("trigger", "Run declared pages"),
    ("uninstall", "Uninstall extension"),
    ("residue", "Collect residue"),
    ("evict", "Selective eviction"),
    ("disk", "Disk evidence"),
    ("report", "Build report"),
]

EVICTION_STAGES = [
    ("S7a", "cookies", "cookies only"),
    ("S7b", "local_storage,indexeddb", "localStorage + IndexedDB"),
    ("S7c", "service_workers", "service-worker unregister"),
    ("S7d", "cache_storage", "CacheStorage only"),
]
FINAL_STAGE = "S7"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")[:80] or "item"


def _sha(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _preview(value: Any, limit: int = 320) -> str:
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, sort_keys=True)
        except Exception:
            text = str(value)
    text = text.replace("\r", "").replace("\n", "\\n")
    return text[:limit] + ("..." if len(text) > limit else "")


def _artifact(
    *,
    artifact_type: str,
    origin: str,
    container: str,
    key: str,
    value: Any,
    metadata: dict[str, Any] | None = None,
    status: str = "observed",
    confidence: str = "observed",
) -> dict[str, Any]:
    preview = _preview(value)
    artifact_id = f"{artifact_type}|{origin}|{container}|{key}"
    return {
        "id": artifact_id,
        "type": artifact_type,
        "origin": origin,
        "container": container,
        "key": key,
        "value_preview": preview,
        "value_hash": _sha(preview),
        "size": len(preview),
        "metadata": metadata or {},
        "status": status,
        "confidence": confidence,
        "first_seen": "active",
        "last_seen": "active",
        "evicted_at": None,
    }


def _state_artifacts(state: dict[str, Any], status: str) -> list[dict[str, Any]]:
    origin = str(state.get("origin") or "")
    out: list[dict[str, Any]] = []
    for item in state.get("localStorage") or []:
        key = str(item.get("key", ""))
        if key.startswith("vstg_page_"):
            continue
        out.append(
            _artifact(
                artifact_type="local_storage",
                origin=origin,
                container="localStorage",
                key=key,
                value=item.get("value", ""),
                status=status,
            )
        )
    for item in state.get("sessionStorage") or []:
        key = str(item.get("key", ""))
        if key.startswith("vstg_page_"):
            continue
        out.append(
            _artifact(
                artifact_type="session_storage",
                origin=origin,
                container="sessionStorage",
                key=key,
                value=item.get("value", ""),
                status=status,
            )
        )
    for item in state.get("indexedDB") or []:
        database = str(item.get("database", ""))
        store = str(item.get("store", ""))
        out.append(
            _artifact(
                artifact_type="indexeddb",
                origin=origin,
                container=f"{database}/{store}",
                key=str(item.get("key", "")),
                value=item.get("value", ""),
                metadata={"database": database, "store": store},
                status=status,
            )
        )
    for item in state.get("cacheStorage") or []:
        cache = str(item.get("cache", ""))
        url = str(item.get("url", ""))
        out.append(
            _artifact(
                artifact_type="cache_storage",
                origin=origin,
                container=cache,
                key=url,
                value={"body": item.get("body", ""), "status": item.get("status")},
                metadata={"cache": cache},
                status=status,
            )
        )
    for item in state.get("serviceWorkers") or []:
        active = item.get("active") or item.get("waiting") or item.get("installing") or {}
        scope = str(item.get("scope", ""))
        script = str(active.get("scriptURL", ""))
        out.append(
            _artifact(
                artifact_type="service_worker",
                origin=origin,
                container=scope,
                key=script or scope,
                value={
                    "scope": scope,
                    "active": item.get("active"),
                    "waiting": item.get("waiting"),
                    "installing": item.get("installing"),
                },
                metadata={"scope": scope, "state": active.get("state")},
                status=status,
            )
        )
    return out


def _cookie_artifacts(cookies: list[dict[str, Any]], status: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for cookie in cookies:
        name = str(cookie.get("name", ""))
        if not name:
            continue
        domain = str(cookie.get("domain", ""))
        path = str(cookie.get("path", "/"))
        out.append(
            _artifact(
                artifact_type="cookie",
                origin=domain,
                container=name,
                key=path,
                value=str(cookie.get("value", "")),
                metadata={
                    "domain": domain,
                    "path": path,
                    "httpOnly": bool(cookie.get("httpOnly")),
                    "secure": bool(cookie.get("secure")),
                    "sameSite": cookie.get("sameSite"),
                    "expires": cookie.get("expires"),
                },
                status=status,
            )
        )
    return out


def _merge_artifacts(
    target: dict[str, dict[str, Any]],
    artifacts: list[dict[str, Any]],
    *,
    baseline: dict[str, dict[str, Any]],
    stage: str,
) -> None:
    """Merge observed state into the artifact ledger.

    Baseline-equivalent values are not extension evidence. A value change is
    evidence even when the key already existed.
    """
    for artifact in artifacts:
        if artifact["id"] in baseline:
            previous = baseline[artifact["id"]]
            if previous.get("value_hash") == artifact.get("value_hash"):
                continue
        current = target.get(artifact["id"])
        if current is None:
            artifact["first_seen"] = stage
            artifact["last_seen"] = stage
            if stage != "active" and artifact["status"] == "residual":
                artifact["status"] = "residual"
            target[artifact["id"]] = artifact
        else:
            current["last_seen"] = stage
            current["value_preview"] = artifact["value_preview"]
            current["value_hash"] = artifact["value_hash"]
            current["size"] = artifact["size"]
            if stage != "active" and current.get("status") == "observed":
                current["status"] = "residual"
                current["evicted_at"] = None
            if current.get("status") == "evicted":
                current["status"] = artifact["status"]
                current["evicted_at"] = None


class ScanCancelled(RuntimeError):
    pass


class ScanStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or (data_root() / "app" / "scans")).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._event_seq: dict[str, int] = {}

    def scan_dir(self, scan_id: str) -> Path:
        return self.root / _safe_name(scan_id)

    def create(self) -> dict[str, Any]:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        scan_id = f"scan-{stamp}-{uuid.uuid4().hex[:5]}"
        directory = self.scan_dir(scan_id)
        (directory / "evidence").mkdir(parents=True, exist_ok=True)
        scan = {
            "id": scan_id,
            "created_at": _now(),
            "updated_at": _now(),
            "status": "queued",
            "phase": "queued",
            "progress": 0,
            "message": "Queued",
            "extension": {},
            "browser": {},
            "options": {},
            "stages": [
                {"id": stage_id, "label": label, "status": "pending", "detail": ""}
                for stage_id, label in STAGES
            ],
            "coverage": {},
            "summary": {},
            "paths": {},
            "warnings": [],
            "error": None,
            "event_count": 0,
        }
        self.save(scan)
        return scan

    def save(self, scan: dict[str, Any]) -> None:
        with self._lock:
            scan["updated_at"] = _now()
            directory = self.scan_dir(scan["id"])
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / "scan.json"
            temporary = path.with_suffix(".json.tmp")
            temporary.write_text(json.dumps(scan, indent=2, ensure_ascii=False), encoding="utf-8")
            temporary.replace(path)

    def load(self, scan_id: str) -> dict[str, Any]:
        path = self.scan_dir(scan_id) / "scan.json"
        if not path.exists():
            raise FileNotFoundError(scan_id)
        with self._lock:
            return json.loads(path.read_text("utf-8"))

    def exists(self, scan_id: str) -> bool:
        return (self.scan_dir(scan_id) / "scan.json").exists()

    def list(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for path in sorted(self.root.glob("*/scan.json"), reverse=True):
            try:
                scan = json.loads(path.read_text("utf-8"))
            except Exception:
                continue
            out.append(scan)
        return out

    def append_event(
        self,
        scan_id: str,
        event_type: str,
        title: str,
        detail: str = "",
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        directory = self.scan_dir(scan_id)
        directory.mkdir(parents=True, exist_ok=True)
        with self._lock:
            seq = self._event_seq.get(scan_id, 0) + 1
            self._event_seq[scan_id] = seq
            event = {
                "seq": seq,
                "at": _now(),
                "type": event_type,
                "title": title,
                "detail": detail,
                "data": data or {},
            }
            with (directory / "events.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    def events(self, scan_id: str, after: int = 0, limit: int = 800) -> list[dict[str, Any]]:
        path = self.scan_dir(scan_id) / "events.jsonl"
        if not path.exists():
            return []
        out: list[dict[str, Any]] = []
        with self._lock:
            lines = path.read_text("utf-8", errors="replace").splitlines()
        for line in lines:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if int(event.get("seq", 0)) > after:
                out.append(event)
                if len(out) >= limit:
                    break
        return out

    def write_json(self, scan_id: str, name: str, value: Any) -> Path:
        path = self.scan_dir(scan_id) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def delete(self, scan_id: str) -> None:
        directory = self.scan_dir(scan_id)
        if directory.exists():
            shutil.rmtree(directory, ignore_errors=True)
        with self._lock:
            self._event_seq.pop(scan_id, None)

    def recover_interrupted(self) -> int:
        count = 0
        for scan in self.list():
            if scan.get("status") in ("queued", "running"):
                scan["status"] = "interrupted"
                scan["phase"] = "interrupted"
                scan["message"] = "App closed before the scan finished"
                scan["error"] = scan.get("error") or "Interrupted by app shutdown"
                for stage in scan.get("stages") or []:
                    if stage.get("status") == "running":
                        stage["status"] = "failed"
                        stage["detail"] = "Interrupted"
                self.save(scan)
                count += 1
        return count


class ScanManager:
    def __init__(self, store: ScanStore) -> None:
        self.store = store
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vestige-scan")
        self._cancel: dict[str, threading.Event] = {}
        self._lock = threading.RLock()
        self._running: str | None = None

    def submit(self, source: str, browser_id: str, options: dict[str, Any]) -> dict[str, Any]:
        scan = self.store.create()
        scan["options"] = {
            "source": source,
            "browser_id": browser_id,
            "headless": bool(options.get("headless", True)),
            "trigger_limit": int(options.get("trigger_limit", 8)),
            "keep_profile": bool(options.get("keep_profile", False)),
        }
        scan["browser"] = browser_by_id(browser_id).to_dict()
        self.store.save(scan)
        cancel = threading.Event()
        with self._lock:
            self._cancel[scan["id"]] = cancel
        self._executor.submit(self._run, scan["id"], cancel)
        return scan

    def _run(self, scan_id: str, cancel: threading.Event) -> None:
        with self._lock:
            self._running = scan_id
        try:
            run_scan(self.store, scan_id, cancel)
        except Exception as exc:  # noqa: BLE001 - persisted for the UI
            try:
                scan = self.store.load(scan_id)
                scan["status"] = "failed"
                scan["phase"] = "failed"
                scan["message"] = f"{type(exc).__name__}: {exc}"
                scan["error"] = traceback.format_exc()
                for stage in scan.get("stages") or []:
                    if stage.get("status") == "running":
                        stage["status"] = "failed"
                        stage["detail"] = str(exc)
                self.store.save(scan)
                self.store.append_event(scan_id, "error", "Scan failed", str(exc))
            except Exception:
                pass
        finally:
            with self._lock:
                self._running = None
                self._cancel.pop(scan_id, None)

    def cancel(self, scan_id: str) -> bool:
        with self._lock:
            cancel = self._cancel.get(scan_id)
            if not cancel:
                return False
            cancel.set()
        self.store.append_event(scan_id, "cancel", "Cancellation requested", "The scan will stop at the next safe boundary.")
        return True

    @property
    def running(self) -> str | None:
        with self._lock:
            return self._running

    def shutdown(self) -> None:
        with self._lock:
            for cancel in self._cancel.values():
                cancel.set()
        self._executor.shutdown(wait=False, cancel_futures=True)


def _check_cancel(cancel: threading.Event) -> None:
    if cancel.is_set():
        raise ScanCancelled("cancelled by user")


class ScanContext:
    def __init__(self, store: ScanStore, scan: dict[str, Any], cancel: threading.Event) -> None:
        self.store = store
        self.scan = scan
        self.cancel = cancel
        self.scan_id = scan["id"]
        self.directory = store.scan_dir(scan["id"])
        self.evidence = self.directory / "evidence"
        self.evidence.mkdir(parents=True, exist_ok=True)
        self.artifacts: dict[str, dict[str, Any]] = {}
        self.baseline: dict[str, dict[str, Any]] = {}
        self.stage_map = {stage["id"]: stage for stage in self.scan["stages"]}
        self.requests: list[dict[str, Any]] = []
        self.storage_events: list[dict[str, Any]] = []
        self.mutations: list[dict[str, Any]] = []
        self.screenshots: list[dict[str, str]] = []

    def event(self, event_type: str, title: str, detail: str = "", data: dict[str, Any] | None = None) -> None:
        self.store.append_event(self.scan_id, event_type, title, detail, data)
        self.scan["event_count"] = int(self.scan.get("event_count", 0)) + 1

    def set_stage(self, stage_id: str, status: str, detail: str = "") -> None:
        stage = self.stage_map.get(stage_id)
        if stage:
            stage["status"] = status
            stage["detail"] = detail
            if status == "running":
                stage["started_at"] = stage.get("started_at") or _now()
            if status in ("complete", "failed", "skipped"):
                stage["finished_at"] = _now()
        index = next((i for i, (sid, _) in enumerate(STAGES) if sid == stage_id), 0)
        self.scan["phase"] = stage_id
        self.scan["progress"] = int(round((index / len(STAGES)) * 100))
        self.scan["message"] = detail or (stage or {}).get("label", stage_id)
        self.store.save(self.scan)

    def finish_stage(self, stage_id: str, detail: str = "") -> None:
        self.set_stage(stage_id, "complete", detail)

    def check(self) -> None:
        _check_cancel(self.cancel)
        if self.scan.get("cancel_requested"):
            raise ScanCancelled("cancelled by user")

    def add_request(self, request: dict[str, Any]) -> None:
        url = str(request.get("url") or "")
        if not url.startswith(("http://", "https://")):
            return
        if "/__vestige/" in url:
            return
        entry = {
            "at": _now(),
            "method": request.get("method", "GET"),
            "url": url,
            "resource_type": request.get("resource_type", ""),
            "frame_url": request.get("frame_url", ""),
            "host": url.split("/")[2] if "://" in url else "",
            "phase": "active",
        }
        self.requests.append(entry)
        self.event("network", "Request attempted", f"{entry['method']} {entry['host']}", entry)

    def add_storage(self, event: dict[str, Any]) -> None:
        key = str(event.get("key") or "")
        if not key or key.startswith("vstg_page_"):
            return
        entry = dict(event)
        entry["at"] = _now()
        entry["phase"] = "active"
        self.storage_events.append(entry)
        self.event(
            "storage_write",
            "Storage write",
            f"{event.get('origin', '')} · {key}",
            entry,
        )


def _service_worker_diagnostics(session: ChromiumSession) -> dict[str, Any]:
    if session.page is None:
        return {}
    try:
        return dict(
            session.page.evaluate(
                """() => ({
                  supported: !!navigator.serviceWorker,
                  registered: document.documentElement.dataset.vstgSwRegistered || null,
                  error: document.documentElement.dataset.vstgSwError || null,
                  visibility: document.visibilityState,
                  controller: navigator.serviceWorker && navigator.serviceWorker.controller
                    ? navigator.serviceWorker.controller.scriptURL : null
                })"""
            )
        )
    except Exception as exc:
        return {"diagnostics_error": str(exc)}


def _await_service_worker(
    session: ChromiumSession, *, generic_ms: int = 3500, marked_ms: int = 9000
) -> bool:
    """Wait for a page-initiated service worker to finish installing.

    Registration is asynchronous: the trigger can inject the registration
    script and the browser can still be fetching it when the active snapshot
    is taken. Navigating away at that point can leave the case with no worker
    and no cache even though the extension attempted both. For Vestige's
    marked injector the worker is only useful once its cache exists, so the
    wait covers both activation and the install-time cache write.
    """
    if session.page is None:
        return False
    try:
        marked = bool(
            session.page.evaluate(
                """() => !!document.querySelector(
                  'script[data-vstg-artifact$="-sw-injector"], script[id$="-sw-injector"]'
                )"""
            )
        )
    except Exception:
        marked = False
    limit = marked_ms if marked else generic_ms
    deadline = time.monotonic() + limit / 1000
    while True:
        activated = False
        try:
            registrations = [
                item
                for item in session.service_workers()
                if str(item.get("scope") or "").startswith(("http://", "https://"))
            ]
            activated = any(item.get("active") for item in registrations)
        except Exception:
            activated = False
        if not activated:
            try:
                activated = bool(
                    session.page.evaluate(
                        """async () => {
                          if (!navigator.serviceWorker) return false;
                          const regs = await navigator.serviceWorker.getRegistrations();
                          return regs.some(r => !!(r.active || r.waiting || r.installing));
                        }"""
                    )
                )
            except Exception:
                activated = False
        cache_ready = True
        if marked:
            try:
                cache_ready = bool(
                    session.page.evaluate("() => caches.keys().then(keys => keys.length)")
                )
            except Exception:
                cache_ready = False
        if activated and cache_ready:
            return True
        if time.monotonic() >= deadline:
            return False
        session.page.wait_for_timeout(200)


def _collect_pages(
    session: ChromiumSession,
    pages: list[TriggerPage],
    *,
    phase: str,
    ctx: ScanContext,
    screenshots: bool = True,
    await_registration: bool = False,
) -> dict[str, dict[str, Any]]:
    states: dict[str, dict[str, Any]] = {}
    for index, page in enumerate(pages):
        ctx.check()
        try:
            visit = session.go(page.url, wait_ms=900)
            try:
                if session.page is not None and session.page.locator("#vstg-trigger").count():
                    session.page.evaluate(
                        "() => document.getElementById('vstg-trigger')?.click()"
                    )
                    session.page.wait_for_timeout(900)
                    if await_registration:
                        ready = _await_service_worker(session)
                        if not ready:
                            # A marked injector failed to reach activation (for
                            # example a fetch interrupted during page load).
                            # Revisit the page so the extension runs again;
                            # clicking in place would hit its once-per-page
                            # guard and never retry the registration.
                            try:
                                marked = bool(
                                    session.page.evaluate(
                                        """() => !!document.querySelector(
                                          'script[data-vstg-artifact$="-sw-injector"], script[id$="-sw-injector"]'
                                        )"""
                                    )
                                )
                                if marked:
                                    visit = session.go(page.url, wait_ms=900)
                                    session.page.evaluate(
                                        "() => document.getElementById('vstg-trigger')?.click()"
                                    )
                                    session.page.wait_for_timeout(900)
                                    ready = _await_service_worker(session)
                            except Exception:
                                ready = False
                            if not ready:
                                ctx.scan["warnings"].append(
                                    f"{phase}: service worker did not activate for {page.url}: "
                                    f"{_service_worker_diagnostics(session)}"
                                )
            except Exception:
                pass
        except Exception as exc:
            ctx.scan["warnings"].append(f"{phase}: could not open {page.url}: {exc}")
            continue
        if screenshots:
            name = f"{phase}-{index:02d}-{_safe_name(page.host)}.png"
            path = session.screenshot(ctx.evidence / "screens" / name)
            if path:
                ctx.screenshots.append(
                    {
                        "phase": phase,
                        "host": page.host,
                        "url": page.url,
                        "name": name,
                        "path": str(Path(path).relative_to(ctx.directory)).replace("\\", "/"),
                    }
                )
        try:
            state = session.page_state()
        except Exception as exc:
            ctx.scan["warnings"].append(f"{phase}: state read failed for {page.url}: {exc}")
            continue
        state["visit"] = visit
        state["page"] = page.to_dict()
        states[page.url] = state
        ctx.event(
            "visit",
            "Page visited",
            f"{page.scheme}://{page.host}{page.path}",
            {"phase": phase, "url": page.url, "status": visit.get("status"), "title": visit.get("title")},
        )
    return states


def _collect_residual_state(ctx: ScanContext, session: ChromiumSession, pages: list[TriggerPage], stage: str) -> None:
    states = _collect_pages(session, pages, phase=stage, ctx=ctx, screenshots=False)
    for state in states.values():
        _merge_artifacts(
            ctx.artifacts,
            _state_artifacts(state, "residual"),
            baseline=ctx.baseline,
            stage=stage,
        )
    cookies = session.cookies()
    _merge_artifacts(
        ctx.artifacts,
        _cookie_artifacts(cookies, "residual"),
        baseline=ctx.baseline,
        stage=stage,
    )


def _profile_artifacts(profile_dir: Path, extension_id: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    extension_dir_present = False
    local_settings = False
    sync_settings = False
    preferences = False
    profile_root = profile_dir / "Default"
    if not profile_root.exists():
        profile_root = profile_dir
    for path in profile_root.rglob("*"):
        if not path.is_file():
            continue
        try:
            rel = path.relative_to(profile_root).as_posix()
        except ValueError:
            continue
        if extension_id in rel or f"chrome-extension_{extension_id}" in rel:
            matches.append(
                {
                    "path": rel,
                    "size": path.stat().st_size,
                    "name": path.name,
                }
            )
            if rel.startswith("Extensions/"):
                extension_dir_present = True
            if rel.startswith("Local Extension Settings/"):
                local_settings = True
            if rel.startswith("Sync Extension Settings/"):
                sync_settings = True
        if path.name in ("Preferences", "Secure Preferences"):
            try:
                text = path.read_text("utf-8", errors="ignore")
            except OSError:
                continue
            if extension_id in text:
                preferences = True
                matches.append(
                    {
                        "path": rel,
                        "size": path.stat().st_size,
                        "name": path.name,
                        "preference_reference": True,
                    }
                )
    artifacts = []
    for item in matches[:400]:
        artifacts.append(
            _artifact(
                artifact_type="profile_file",
                origin="chrome-profile",
                container="profile",
                key=item["path"],
                value={
                    "size": item["size"],
                    "name": item["name"],
                    "preference_reference": bool(item.get("preference_reference")),
                },
                metadata={"kind": "extension-profile-path"},
                status="reference",
                confidence="observed",
            )
        )
    summary = {
        "matched_files": len(matches),
        "extension_dir_present": extension_dir_present,
        "local_extension_settings_present": local_settings,
        "sync_extension_settings_present": sync_settings,
        "preferences_reference": preferences,
        "profile_root": str(profile_root),
    }
    return artifacts, summary


def _finalise_retention(scan: dict[str, Any], profile: Path | None) -> None:
    """Apply the declared retention policy exactly once.

    The terminal status must not be written before this runs: a case marked
    complete should already have a final retention record and no dangling
    profile path in the UI.
    """
    if scan.get("retention"):
        return
    keep = bool(scan.get("options", {}).get("keep_profile"))
    if not keep:
        # The disk manifest was already read. Remove the raw profile so a
        # scan costs a manifest rather than hundreds of megabytes; the
        # manifest, screenshots, and artifacts remain in the case file.
        if profile is not None and profile.exists():
            shutil.rmtree(profile, ignore_errors=True)
        scan["retention"] = {
            "profile": "deleted",
            "at": _now(),
            "path": str(profile) if profile is not None else None,
        }
        scan.get("paths", {}).pop("profile", None)
    else:
        scan["retention"] = {
            "profile": "retained",
            "path": str(profile) if profile is not None else None,
        }


def run_scan(store: ScanStore, scan_id: str, cancel: threading.Event) -> None:
    scan = store.load(scan_id)
    scan["status"] = "running"
    scan["phase"] = "prepare"
    scan["message"] = "Preparing extension"
    store.save(scan)
    ctx = ScanContext(store, scan, cancel)
    ctx.event("scan", "Scan started", scan_id)
    session: ChromiumSession | None = None
    server: TriggerServer | None = None
    profile: Path | None = None
    extension_id = ""
    try:
        if scan.get("cancel_requested"):
            raise ScanCancelled("cancelled by user")

        # ---- prepare -------------------------------------------------
        ctx.set_stage("prepare", "running", "Resolving extension source")
        source = str(scan["options"].get("source") or "")
        source_dir = ctx.directory / "source"
        bundle = acquire(source, source_dir)
        extension_id = bundle.extension_id or ""
        scan["extension"] = bundle.to_public_dict()
        scan["extension"]["capabilities"] = capabilities(bundle)
        if bundle.icon:
            scan["extension"]["icon"] = str(bundle.icon.relative_to(ctx.directory)).replace("\\", "/")
        scan["paths"]["extension"] = str(bundle.directory)
        scan["warnings"].extend(bundle.warnings)
        for warning in bundle.warnings:
            ctx.event("warning", "Acquisition warning", warning)
        ctx.event(
            "extension",
            "Extension acquired",
            f"{bundle.name} {bundle.version}",
            {
                "source_kind": bundle.source_kind,
                "source_value": bundle.source_value,
                "tree_hash": bundle.tree_hash,
                "extension_id": bundle.extension_id,
            },
        )
        ctx.finish_stage("prepare", f"{bundle.name} {bundle.version}")

        # ---- launch --------------------------------------------------
        ctx.set_stage("launch", "running", "Starting isolated browser profile")
        profile = ctx.directory / "profile"
        if profile.exists():
            shutil.rmtree(profile, ignore_errors=True)
        session = ChromiumSession(
            browser_id=str(scan["options"].get("browser_id") or "playwright"),
            headless=bool(scan["options"].get("headless", True)),
            profile_dir=profile,
            on_request=ctx.add_request,
            on_storage=ctx.add_storage,
        )
        session.launch()
        scan["paths"]["profile"] = str(profile)
        ctx.event(
            "browser",
            "Browser launched",
            f"{session.info.name} {session.info.version}",
            {"browser_id": session.info.id, "version": session.info.version, "headless": session.headless},
        )
        ctx.finish_stage("launch", session.info.name)

        # ---- plan ----------------------------------------------------
        pages = plan_triggers(bundle, limit=int(scan["options"].get("trigger_limit", 8)))
        canary = f"VSTG-{scan_id}"
        for page in pages:
            separator = "&" if "?" in page.url else "?"
            page.url = f"{page.url}{separator}run_id={scan_id}&canary={canary}"
        scan["triggers"] = [page.to_dict() for page in pages]
        ctx.event(
            "plan",
            "Trigger plan generated",
            f"{len(pages)} local page(s) from manifest match patterns",
            {"pages": scan["triggers"]},
        )

        # ---- baseline ------------------------------------------------
        ctx.set_stage("baseline", "running", "Capturing pre-install state")
        server = TriggerServer(run_id=scan_id, log_path=ctx.evidence / "requests.jsonl")
        server.start()
        scan["paths"]["trigger_server"] = f"http://127.0.0.1:{server.http_port}"
        baseline_states = _collect_pages(session, pages, phase="baseline", ctx=ctx)
        for state in baseline_states.values():
            for artifact in _state_artifacts(state, "baseline"):
                ctx.baseline[artifact["id"]] = artifact
        for artifact in _cookie_artifacts(session.cookies(), "baseline"):
            ctx.baseline[artifact["id"]] = artifact
        ctx.finish_stage("baseline", f"{len(ctx.baseline)} baseline object(s)")

        # ---- install -------------------------------------------------
        ctx.set_stage("install", "running", "Installing unpacked extension")
        installed = session.install(bundle.directory)
        runtime_id = str(installed.get("id") or "")
        if not runtime_id:
            raise RuntimeError("browser returned no extension id")
        if bundle.extension_id and runtime_id != bundle.extension_id:
            scan["warnings"].append(
                f"Runtime id {runtime_id} differs from manifest id {bundle.extension_id}"
            )
        scan["extension"]["runtime_id"] = runtime_id
        scan["extension"]["install_method"] = installed["method"]
        extension_id = runtime_id
        ctx.event(
            "install",
            "Extension installed",
            runtime_id,
            {"id": runtime_id, "method": installed["method"], "path": installed["path"]},
        )
        # Let install handlers and the service worker start.
        worker_targets = []
        for _ in range(30):
            targets = session.extension_targets(runtime_id)
            worker_targets = [
                target
                for target in targets
                if target.get("type") in ("service_worker", "background_page", "worker")
                or "service_worker" in (target.get("url") or "")
            ]
            if worker_targets:
                break
            time.sleep(0.1)
        session.page.wait_for_timeout(900)
        scan["coverage"] = {
            "installed_id": runtime_id,
            "worker_started": bool(worker_targets),
            "worker_targets": worker_targets,
        }
        if worker_targets:
            ctx.event(
                "worker",
                "Service worker started",
                worker_targets[0].get("url", ""),
                {"targets": worker_targets},
            )
        ctx.finish_stage("install", f"id {runtime_id}")

        # ---- trigger -------------------------------------------------
        ctx.set_stage("trigger", "running", "Running declared match patterns locally")
        before_mutations = len(server.mutations)
        active_states = _collect_pages(
            session, pages, phase="active", ctx=ctx, await_registration=True
        )
        for state in active_states.values():
            _merge_artifacts(
                ctx.artifacts,
                _state_artifacts(state, "observed"),
                baseline=ctx.baseline,
                stage="active",
            )
        session.page.wait_for_timeout(700)
        # Cookies live outside page state. Read them while the extension is
        # still active so the ledger records both creation and survival, not a
        # post-uninstall snapshot that makes origin-time attribution impossible.
        _merge_artifacts(
            ctx.artifacts,
            _cookie_artifacts(session.cookies(), "observed"),
            baseline=ctx.baseline,
            stage="active",
        )
        ctx.mutations = list(server.mutations[before_mutations:])
        # A bounded, de-duplicated mutation ledger.
        seen: set[str] = set()
        for mutation in ctx.mutations:
            selector = str(mutation.get("selector") or "")
            key = selector + "|" + str(mutation.get("tag") or "")
            if key in seen:
                continue
            seen.add(key)
            artifact = _artifact(
                artifact_type="mutated_dom",
                origin=f"{mutation.get('host', '')}",
                container=str(mutation.get("tag") or "element"),
                key=selector,
                value={
                    "text": mutation.get("text", ""),
                    "attrs": mutation.get("attrs", {}),
                },
                metadata={"host": mutation.get("host", ""), "at": mutation.get("at")},
                status="observed",
                confidence="observed",
            )
            ctx.artifacts[artifact["id"]] = artifact
            if len(seen) >= 80:
                break
        scan["coverage"].update(
            {
                "trigger_pages": len(pages),
                "mutations": len(ctx.mutations),
                "storage_writes": len(ctx.storage_events),
                "requests": len(ctx.requests),
                "content_script_observed": bool(ctx.mutations or ctx.storage_events),
            }
        )
        ctx.event(
            "trigger",
            "Trigger pass complete",
            f"{len(ctx.mutations)} DOM mutation(s), {len(ctx.storage_events)} storage write(s)",
            {"pages": len(pages), "mutations": len(ctx.mutations)},
        )
        ctx.finish_stage("trigger", f"{len(pages)} page(s) exercised")

        # ---- uninstall ----------------------------------------------
        ctx.set_stage("uninstall", "running", "Uninstalling through Chromium")
        uninstall = session.uninstall(runtime_id)
        if not uninstall.get("success"):
            raise RuntimeError(
                "uninstall failed: " + "; ".join(uninstall.get("errors") or ["no method succeeded"])
            )
        ctx.event(
            "uninstall",
            "Extension uninstalled",
            uninstall.get("method", ""),
            {"id": runtime_id, "method": uninstall.get("method")},
        )
        scan["coverage"]["uninstalled"] = True
        session.page.wait_for_timeout(500)
        ctx.finish_stage("uninstall", uninstall.get("method", "ok"))

        # ---- residue ------------------------------------------------
        ctx.set_stage("residue", "running", "Reading page-visible residue")
        _collect_residual_state(ctx, session, pages, "residue")
        ctx.finish_stage("residue", f"{len(ctx.artifacts)} tracked object(s)")

        # ---- eviction -----------------------------------------------
        ctx.set_stage("evict", "running", "Applying selective cleanup operations")

        def residual_ids() -> set[str]:
            return {
                artifact_id
                for artifact_id, artifact in ctx.artifacts.items()
                if artifact.get("status") == "residual"
            }

        for stage, storage_types, label in EVICTION_STAGES:
            ctx.check()
            before = residual_ids()
            if stage == "S7a":
                session.clear_cookies()
            else:
                for page in pages:
                    try:
                        session.clear_origin(f"{page.scheme}://{page.host}", storage_types)
                    except Exception as exc:
                        scan["warnings"].append(f"{stage}: clear failed for {page.host}: {exc}")
            session.page.wait_for_timeout(250)
            _collect_residual_state(ctx, session, pages, stage)
            after = {
                artifact_id
                for artifact_id in residual_ids()
                if ctx.artifacts[artifact_id].get("last_seen") == stage
            }
            for artifact_id in before - after:
                ctx.artifacts[artifact_id]["status"] = "evicted"
                ctx.artifacts[artifact_id]["evicted_at"] = stage
            ctx.event(
                "eviction",
                f"{stage} · {label}",
                f"{len(after)} residual object(s) remain",
                {"stage": stage, "operation": label, "remaining": len(after)},
            )

        # Final all-site clear.
        ctx.check()
        before_final = residual_ids()
        session.clear_cookies()
        for page in pages:
            try:
                session.clear_origin(f"{page.scheme}://{page.host}", "all")
            except Exception as exc:
                scan["warnings"].append(f"S7: final clear failed for {page.host}: {exc}")
        session.page.wait_for_timeout(250)
        _collect_residual_state(ctx, session, pages, FINAL_STAGE)
        after_final = {
            artifact_id
            for artifact_id in residual_ids()
            if ctx.artifacts[artifact_id].get("last_seen") == FINAL_STAGE
        }
        for artifact_id in before_final - after_final:
            ctx.artifacts[artifact_id]["status"] = "evicted"
            ctx.artifacts[artifact_id]["evicted_at"] = FINAL_STAGE
        for artifact_id in after_final:
            ctx.artifacts[artifact_id]["status"] = "persistent"
        ctx.event(
            "eviction",
            "S7 · all remaining site data",
            f"Final clear complete; {len(after_final)} object(s) persisted",
            {"stage": FINAL_STAGE, "remaining": len(after_final)},
        )
        ctx.finish_stage("evict", "S7a–S7d + final clear")

        # ---- disk ---------------------------------------------------
        ctx.set_stage("disk", "running", "Closing browser and reading profile")
        try:
            session.close()
        finally:
            session = None
        if server:
            server.stop()
            server = None
        disk_artifacts, disk_summary = _profile_artifacts(profile, runtime_id)
        for artifact in disk_artifacts:
            ctx.artifacts.setdefault(artifact["id"], artifact)
        scan["coverage"]["disk"] = disk_summary
        ctx.event(
            "disk",
            "Profile manifest read",
            f"{disk_summary['matched_files']} extension-linked file(s)",
            disk_summary,
        )
        ctx.finish_stage("disk", f"{disk_summary['matched_files']} file(s)")

        # ---- summarize ----------------------------------------------
        artifacts = list(ctx.artifacts.values())
        page_artifacts = [a for a in artifacts if a.get("type") != "profile_file"]
        residual = [a for a in page_artifacts if a.get("status") in ("residual", "persistent", "evicted")]
        persistent = [a for a in page_artifacts if a.get("status") == "persistent"]
        evicted = [a for a in page_artifacts if a.get("status") == "evicted"]
        classes: dict[str, int] = {}
        for artifact in residual:
            classes[artifact["type"]] = classes.get(artifact["type"], 0) + 1
        scan["artifacts"] = artifacts
        scan["summary"] = {
            "residual_total": len(residual),
            "persistent_total": len(persistent),
            "evicted_total": len(evicted),
            "disk_references": len([a for a in artifacts if a.get("type") == "profile_file"]),
            "observed_total": len([a for a in artifacts if a.get("status") == "observed"]),
            "by_type": classes,
            "evicted_by_stage": {
                stage: len([a for a in evicted if a.get("evicted_at") == stage])
                for stage, _, _ in EVICTION_STAGES + [(FINAL_STAGE, "all", "all remaining site data")]
            },
            "persistent_by_type": {
                type_name: len([a for a in persistent if a["type"] == type_name])
                for type_name in sorted({a["type"] for a in persistent})
            },
            "requests": len(ctx.requests),
            "domains": sorted({r.get("host", "") for r in ctx.requests if r.get("host")})[:60],
            "storage_writes": len(ctx.storage_events),
            "mutations": len(ctx.mutations),
            "worker_started": bool(scan["coverage"].get("worker_started")),
            "content_script_observed": bool(scan["coverage"].get("content_script_observed")),
            "disk": disk_summary,
        }
        scan["screenshots"] = ctx.screenshots
        scan["requests"] = ctx.requests[:500]
        scan["storage_events"] = ctx.storage_events[:500]
        scan["mutations"] = ctx.mutations[:300]
        scan["baseline_count"] = len(ctx.baseline)

        # Persist raw evidence before rendering.
        store.write_json(scan_id, "evidence/artifacts.json", scan["artifacts"])
        store.write_json(scan_id, "evidence/requests.json", scan["requests"])
        store.write_json(scan_id, "evidence/storage-events.json", scan["storage_events"])
        store.write_json(scan_id, "evidence/mutations.json", scan["mutations"])
        store.write_json(scan_id, "evidence/summary.json", scan["summary"])

        # ---- report -------------------------------------------------
        ctx.set_stage("report", "running", "Rendering evidence report")
        from .report import render_scan_report

        report_path = ctx.directory / "report.html"
        report_path.write_text(render_scan_report(scan), encoding="utf-8")
        scan["paths"]["report"] = str(report_path)
        ctx.finish_stage("report", "report.html")

        scan["status"] = "complete"
        scan["phase"] = "done"
        scan["progress"] = 100
        scan["message"] = "Scan complete"
        scan["finished_at"] = _now()
        _finalise_retention(scan, profile)
        store.save(scan)
        ctx.event("complete", "Scan complete", f"{len(residual)} residual object(s) recorded")
    except ScanCancelled:
        scan["status"] = "cancelled"
        scan["phase"] = "cancelled"
        scan["message"] = "Cancelled"
        scan["finished_at"] = _now()
        for stage in scan.get("stages") or []:
            if stage.get("status") == "running":
                stage["status"] = "cancelled"
        _finalise_retention(scan, profile)
        store.save(scan)
        ctx.event("cancel", "Scan cancelled", "Stopped at a safe boundary")
    except Exception as exc:  # noqa: BLE001
        scan["status"] = "failed"
        scan["phase"] = "failed"
        scan["message"] = f"{type(exc).__name__}: {exc}"
        scan["error"] = traceback.format_exc()
        scan["finished_at"] = _now()
        for stage in scan.get("stages") or []:
            if stage.get("status") == "running":
                stage["status"] = "failed"
                stage["detail"] = str(exc)
        _finalise_retention(scan, profile)
        store.save(scan)
        ctx.event("error", "Scan failed", str(exc), {"traceback": scan["error"]})
    finally:
        if session is not None:
            try:
                session.close()
            except Exception:
                pass
        if server is not None:
            try:
                server.stop()
            except Exception:
                pass
        # Fallback for an unexpected path. Terminal branches above already
        # wrote retention before their status transition.
        if not scan.get("retention"):
            _finalise_retention(scan, profile)
            try:
                store.save(scan)
            except Exception:
                pass
