from __future__ import annotations

"""FastAPI backend for the Vestige desktop app."""

import json
import os
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import __version__
from ..real.acquire import AcquireError, acquire, capabilities
from ..real.browser import detect_browsers
from ..real.scanner import ScanManager, ScanStore

APP_ROOT = Path(__file__).resolve().parent
STATIC_ROOT = APP_ROOT / "static"


def app_data_root() -> Path:
    override = os.environ.get("VESTIGE_APP_DATA")
    if override:
        return Path(override).expanduser().resolve()
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "Vestige"
    return Path.home() / ".vestige"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _browser_cache() -> tuple[float, list[dict[str, Any]]]:
    now = time.time()
    cached = getattr(_browser_cache, "value", None)
    if cached and now - cached[0] < 30:
        return cached
    browsers = [info.to_dict() for info in detect_browsers()]
    _browser_cache.value = (now, browsers)  # type: ignore[attr-defined]
    return _browser_cache.value  # type: ignore[attr-defined]


def _summary(scan: dict[str, Any]) -> dict[str, Any]:
    extension = scan.get("extension") or {}
    summary = scan.get("summary") or {}
    return {
        "id": scan.get("id"),
        "created_at": scan.get("created_at"),
        "updated_at": scan.get("updated_at"),
        "finished_at": scan.get("finished_at"),
        "status": scan.get("status"),
        "phase": scan.get("phase"),
        "progress": scan.get("progress", 0),
        "message": scan.get("message", ""),
        "extension": {
            "name": extension.get("name") or "Preparing…",
            "version": extension.get("version") or "",
            "extension_id": extension.get("runtime_id") or extension.get("extension_id") or "",
            "icon": extension.get("icon"),
            "source_kind": extension.get("source_kind"),
        },
        "browser": {
            "name": (scan.get("browser") or {}).get("name", ""),
            "version": (scan.get("browser") or {}).get("version", ""),
        },
        "options": scan.get("options", {}),
        "summary": summary,
        "coverage": scan.get("coverage", {}),
        "event_count": scan.get("event_count", 0),
        "report": bool((scan.get("paths") or {}).get("report")),
        "error": scan.get("error") if scan.get("status") == "failed" else None,
    }


def _file_under(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    if root.resolve() not in candidate.parents and candidate != root.resolve():
        raise HTTPException(status_code=400, detail="invalid path")
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="file not found")
    return candidate


class ScanCreate(BaseModel):
    source: str = Field(min_length=1, max_length=4096)
    browser_id: str = "playwright"
    headless: bool = True
    trigger_limit: int = Field(default=8, ge=1, le=20)
    keep_profile: bool = False


class InspectRequest(BaseModel):
    source: str = Field(min_length=1, max_length=4096)


def create_app(*, data_dir: Path | None = None) -> FastAPI:
    store = ScanStore(data_dir or (app_data_root() / "scans"))
    manager = ScanManager(store)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        recovered = store.recover_interrupted()
        if recovered:
            print(f"[vestige] recovered {recovered} interrupted scan(s)")
        yield
        manager.shutdown()

    app = FastAPI(title="Vestige", version=__version__, lifespan=lifespan)
    app.state.store = store
    app.state.manager = manager
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "version": __version__,
            "data_root": str(store.root),
            "running": manager.running,
            "time": _now(),
        }

    @app.get("/api/browsers")
    def browsers() -> dict[str, Any]:
        return {"browsers": _browser_cache()[1]}

    @app.get("/api/overview")
    def overview() -> dict[str, Any]:
        scans = store.list()
        complete = [s for s in scans if s.get("status") == "complete"]
        residual = sum(int((s.get("summary") or {}).get("residual_total") or 0) for s in scans)
        persistent = sum(int((s.get("summary") or {}).get("persistent_total") or 0) for s in scans)
        requests = sum(int((s.get("summary") or {}).get("requests") or 0) for s in scans)
        return {
            "stats": {
                "scans": len(scans),
                "complete": len(complete),
                "residual": residual,
                "persistent": persistent,
                "network_attempts": requests,
                "running": manager.running,
            },
            "scans": [_summary(scan) for scan in scans[:24]],
            "browsers": _browser_cache()[1],
        }

    @app.get("/api/scans")
    def list_scans() -> dict[str, Any]:
        return {"scans": [_summary(scan) for scan in store.list()]}

    @app.post("/api/scans", status_code=201)
    def create_scan(payload: ScanCreate) -> dict[str, Any]:
        if manager.running:
            raise HTTPException(status_code=409, detail="a scan is already running")
        source = payload.source.strip()
        if not source:
            raise HTTPException(status_code=400, detail="extension source is required")
        try:
            browser = next((b for b in _browser_cache()[1] if b["id"] == payload.browser_id), None)
        except Exception:
            browser = None
        if not browser:
            raise HTTPException(status_code=400, detail="unknown browser")
        if not browser.get("supported"):
            raise HTTPException(status_code=400, detail=browser.get("note") or "browser is not supported")
        scan = manager.submit(
            source,
            payload.browser_id,
            {
                "headless": payload.headless,
                "trigger_limit": payload.trigger_limit,
                "keep_profile": payload.keep_profile,
            },
        )
        return _summary(scan)

    @app.get("/api/scans/{scan_id}")
    def get_scan(scan_id: str, after: int = Query(default=0, ge=0)) -> dict[str, Any]:
        try:
            scan = store.load(scan_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="scan not found") from None
        events = store.events(scan_id, after=after, limit=600)
        return {"scan": scan, "events": events, "next": (events[-1]["seq"] if events else after)}

    @app.get("/api/scans/{scan_id}/events")
    def get_events(scan_id: str, after: int = Query(default=0, ge=0)) -> dict[str, Any]:
        try:
            store.load(scan_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="scan not found") from None
        events = store.events(scan_id, after=after, limit=600)
        return {"events": events, "next": (events[-1]["seq"] if events else after)}

    @app.post("/api/scans/{scan_id}/cancel")
    def cancel_scan(scan_id: str) -> dict[str, Any]:
        try:
            store.load(scan_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="scan not found") from None
        if not manager.cancel(scan_id):
            raise HTTPException(status_code=409, detail="scan is not running")
        return {"ok": True}

    @app.delete("/api/scans/{scan_id}")
    def delete_scan(scan_id: str) -> dict[str, Any]:
        if manager.running == scan_id:
            raise HTTPException(status_code=409, detail="cannot delete a running scan")
        try:
            store.load(scan_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="scan not found") from None
        store.delete(scan_id)
        return {"ok": True}

    @app.post("/api/extensions/inspect")
    def inspect_extension(payload: InspectRequest) -> dict[str, Any]:
        source = payload.source.strip()
        token = uuid.uuid4().hex[:10]
        destination = app_data_root() / "inspect" / token
        try:
            bundle = acquire(source, destination)
            data = bundle.to_public_dict()
            data["capabilities"] = capabilities(bundle)
            if bundle.icon:
                icon_name = f"icon{bundle.icon.suffix.lower() or '.png'}"
                shutil.copyfile(bundle.icon, destination / icon_name)
                data["icon_url"] = f"/api/inspect/{token}/icon"
            data["inspect_token"] = token
            return data
        except AcquireError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}") from exc

    @app.get("/api/inspect/{token}/icon")
    def inspect_icon(token: str) -> FileResponse:
        if not token.isalnum():
            raise HTTPException(status_code=400, detail="invalid token")
        directory = app_data_root() / "inspect" / token
        icons = list(directory.glob("icon.*"))
        if not icons:
            raise HTTPException(status_code=404, detail="icon not found")
        return FileResponse(icons[0])

    @app.get("/api/scans/{scan_id}/file/{relative:path}")
    def scan_file(scan_id: str, relative: str) -> FileResponse:
        try:
            store.load(scan_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="scan not found") from None
        root = store.scan_dir(scan_id)
        return FileResponse(_file_under(root, relative))

    @app.get("/api/scans/{scan_id}/report")
    def scan_report(scan_id: str) -> FileResponse:
        try:
            scan = store.load(scan_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="scan not found") from None
        path = (scan.get("paths") or {}).get("report")
        if not path:
            report = store.scan_dir(scan_id) / "report.html"
            if not report.exists():
                raise HTTPException(status_code=404, detail="report not ready")
            path = str(report)
        return FileResponse(
            path,
            media_type="text/html",
            filename=f"{scan_id}.html",
            content_disposition_type="inline",
        )

    @app.get("/api/scans/{scan_id}/export")
    def scan_export(scan_id: str) -> JSONResponse:
        try:
            scan = store.load(scan_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="scan not found") from None
        return JSONResponse(scan)

    @app.get("/api/scans/{scan_id}/evidence.zip")
    def scan_zip(scan_id: str, background: BackgroundTasks) -> FileResponse:
        try:
            scan = store.load(scan_id)
        except FileNotFoundError:
            raise HTTPException(status_code=404, detail="scan not found") from None
        directory = store.scan_dir(scan_id)
        fd, name = tempfile.mkstemp(prefix=f"vestige-{scan_id}-", suffix=".zip")
        os.close(fd)
        path = Path(name)
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for candidate in directory.rglob("*"):
                if not candidate.is_file():
                    continue
                rel = candidate.relative_to(directory)
                if str(rel).startswith("profile" + os.sep) or str(rel).startswith("profile/"):
                    continue
                archive.write(candidate, arcname=str(Path(scan_id) / rel))
        background.add_task(lambda: path.unlink(missing_ok=True))
        return FileResponse(path, media_type="application/zip", filename=f"{scan_id}-evidence.zip")

    if STATIC_ROOT.exists():
        assets = STATIC_ROOT / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                raise HTTPException(status_code=404, detail="not found")
            candidate = STATIC_ROOT / path
            if path and candidate.is_file():
                return FileResponse(candidate)
            index = STATIC_ROOT / "index.html"
            if index.exists():
                return FileResponse(index)
            return HTMLResponse(
                "<h1>Vestige UI is not built</h1><p>Run <code>npm run build</code> in <code>ui/</code>.</p>",
                status_code=503,
            )
    else:
        @app.get("/", include_in_schema=False)
        def no_ui():
            return HTMLResponse(
                "<h1>Vestige API is running</h1><p>The UI bundle is missing. Build <code>ui/</code> first.</p>",
                status_code=503,
            )

    return app
