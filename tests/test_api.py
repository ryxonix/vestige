from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from vestige.app.server import _file_under, create_app
from vestige.config import extension_id

ROOT = Path(__file__).resolve().parents[1]
E_COMBINED = ROOT / "extensions" / "e_combined"


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("VESTIGE_APP_DATA", str(tmp_path / "app-data"))
    app = create_app(data_dir=tmp_path / "scans")
    with TestClient(app) as test_client:
        yield test_client, app


def _fake_scan(app) -> dict:
    store = app.state.store
    scan = store.create()
    scan["status"] = "complete"
    scan["phase"] = "done"
    scan["progress"] = 100
    scan["message"] = "Scan complete"
    scan["extension"] = {
        "name": "Synthetic fixture",
        "version": "1.0.0",
        "extension_id": "a" * 32,
        "runtime_id": "a" * 32,
        "source_kind": "folder",
    }
    scan["browser"] = {"name": "Managed Chromium", "version": "test"}
    scan["summary"] = {
        "residual_total": 12,
        "persistent_total": 0,
        "evicted_total": 12,
        "disk_references": 1,
        "observed_total": 4,
        "requests": 7,
    }
    report = store.scan_dir(scan["id"]) / "report.html"
    report.write_text("<html><body>report</body></html>", encoding="utf-8")
    scan["paths"] = {"report": str(report)}
    store.save(scan)
    return scan


def test_health_and_empty_overview(client) -> None:
    http, _app = client
    health = http.get("/api/health")
    assert health.status_code == 200
    payload = health.json()
    assert payload["ok"] is True
    assert payload["running"] is None
    assert payload["data_root"].endswith("scans")

    overview = http.get("/api/overview")
    assert overview.status_code == 200
    body = overview.json()
    assert body["stats"]["scans"] == 0
    assert body["stats"]["residual"] == 0
    assert body["scans"] == []


def test_unknown_scan_is_404(client) -> None:
    http, _app = client
    assert http.get("/api/scans/scan-missing").status_code == 404
    assert http.get("/api/scans/scan-missing/events").status_code == 404
    assert http.delete("/api/scans/scan-missing").status_code == 404


def test_scan_lifecycle_and_evidence_zip(client) -> None:
    http, app = client
    scan = _fake_scan(app)
    scan_id = scan["id"]
    directory = app.state.store.scan_dir(scan_id)
    (directory / "profile").mkdir()
    (directory / "profile" / "secret.txt").write_text("must not be exported", encoding="utf-8")

    listing = http.get("/api/scans").json()["scans"]
    assert listing[0]["id"] == scan_id
    assert listing[0]["extension"]["name"] == "Synthetic fixture"
    assert listing[0]["report"] is True

    detail = http.get(f"/api/scans/{scan_id}").json()["scan"]
    assert detail["status"] == "complete"
    assert detail["summary"]["residual_total"] == 12

    report = http.get(f"/api/scans/{scan_id}/report")
    assert report.status_code == 200
    assert "report" in report.text
    assert report.headers["content-disposition"].startswith("inline")

    exported = http.get(f"/api/scans/{scan_id}/export")
    assert exported.status_code == 200
    assert exported.json()["id"] == scan_id

    stored = http.get(f"/api/scans/{scan_id}/file/scan.json")
    assert stored.status_code == 200
    assert stored.json()["id"] == scan_id

    archive = http.get(f"/api/scans/{scan_id}/evidence.zip")
    assert archive.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive.content)) as zf:
        names = zf.namelist()
    assert all(name.startswith(scan_id + "/") for name in names)
    assert not any("profile/" in name for name in names)
    assert f"{scan_id}/report.html" in names

    assert http.delete(f"/api/scans/{scan_id}").status_code == 200
    assert http.get(f"/api/scans/{scan_id}").status_code == 404


def test_overview_aggregates_residuals(client) -> None:
    http, app = client
    _fake_scan(app)
    stats = http.get("/api/overview").json()["stats"]
    assert stats == {
        "scans": 1,
        "complete": 1,
        "residual": 12,
        "persistent": 0,
        "network_attempts": 7,
        "running": None,
    }


def test_create_scan_rejects_unknown_browser(client) -> None:
    http, _app = client
    response = http.post(
        "/api/scans",
        json={"source": str(E_COMBINED), "browser_id": "no-such-browser"},
    )
    assert response.status_code == 400
    assert "unknown browser" in response.json()["detail"]


def test_create_scan_rejects_busy_manager(client) -> None:
    http, app = client
    app.state.manager._running = "scan-holding-the-slot"
    try:
        response = http.post("/api/scans", json={"source": str(E_COMBINED)})
    finally:
        app.state.manager._running = None
    assert response.status_code == 409
    assert "already running" in response.json()["detail"]


def test_inspect_local_extension(client) -> None:
    http, _app = client
    response = http.post("/api/extensions/inspect", json={"source": str(E_COMBINED)})
    assert response.status_code == 200
    bundle = response.json()
    assert bundle["name"] == "Vestige E - combined"
    assert bundle["source_kind"] == "folder"
    assert bundle["manifest_version"] == 3
    assert bundle["extension_id"] == extension_id("e_combined")
    assert any(item["label"] == "Reads and writes cookies" for item in bundle["capabilities"])
    assert bundle["inspect_token"]


def test_inspect_rejects_missing_source(client) -> None:
    http, _app = client
    response = http.post("/api/extensions/inspect", json={"source": "Z:\\definitely-missing"})
    assert response.status_code == 400


def test_file_under_rejects_parent_traversal(tmp_path: Path) -> None:
    root = tmp_path / "case"
    root.mkdir()
    (root / "scan.json").write_text("{}", encoding="utf-8")
    (tmp_path / "outside.txt").write_text("secret", encoding="utf-8")

    with pytest.raises(HTTPException) as excinfo:
        _file_under(root, "../outside.txt")
    assert excinfo.value.status_code == 400


def test_spa_routes_serve_the_built_ui(client) -> None:
    http, _app = client
    for route in ("/", "/scans/scan-xyz", "/settings"):
        response = http.get(route)
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "<div id=\"root\">" in response.text

    assert http.get("/api/definitely-not-a-route").status_code == 404


def test_interrupted_scans_are_recovered(tmp_path: Path) -> None:
    from vestige.real.scanner import ScanStore

    store = ScanStore(tmp_path / "scans")
    scan = store.create()
    assert scan["status"] == "queued"

    recovered = ScanStore(tmp_path / "scans").recover_interrupted()
    loaded = ScanStore(tmp_path / "scans").load(scan["id"])
    assert recovered == 1
    assert loaded["status"] == "interrupted"
    assert loaded["error"]
