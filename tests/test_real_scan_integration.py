from __future__ import annotations

import os
import shutil
import tempfile
import time
from pathlib import Path

import pytest

from vestige.real.scanner import ScanManager, ScanStore

ROOT = Path(__file__).resolve().parents[1]
E_COMBINED = ROOT / "extensions" / "e_combined"

pytestmark = pytest.mark.skipif(
    os.name != "nt" or os.environ.get("VESTIGE_INTEGRATION") != "1",
    reason="set VESTIGE_INTEGRATION=1 on Windows to run the browser pipeline",
)


@pytest.fixture()
def short_scan_root() -> Path:
    """Keep the disposable profile near the temp root.

    Chromium's service-worker cache paths can exceed Windows' legacy path
    limit under a deep pytest tmp_path. That makes the worker register but
    fail to activate, so the test would miss the S7c/S7d evidence it is
    meant to exercise.
    """
    root = Path(tempfile.mkdtemp(prefix="vestige-it-"))
    try:
        yield root
    finally:
        shutil.rmtree(root, ignore_errors=True)


def test_real_scan_end_to_end(short_scan_root: Path) -> None:
    store = ScanStore(short_scan_root / "scans")
    manager = ScanManager(store)
    scan = manager.submit(
        str(E_COMBINED),
        "playwright",
        {"headless": True, "trigger_limit": 4, "keep_profile": False},
    )
    scan_id = scan["id"]

    deadline = time.monotonic() + 240
    try:
        while time.monotonic() < deadline:
            current = store.load(scan_id)
            if current.get("status") not in ("queued", "running"):
                break
            time.sleep(0.5)
        result = store.load(scan_id)
    finally:
        manager.shutdown()

    assert result["status"] == "complete", result.get("error")
    assert result["summary"]["residual_total"] > 0
    assert result["summary"]["persistent_total"] == 0
    assert result["summary"]["worker_started"] is True
    assert result["retention"]["profile"] == "deleted"
    assert "profile" not in (result.get("paths") or {})
    assert not (store.scan_dir(scan_id) / "profile").exists()

    report = Path(result["paths"]["report"])
    assert report.exists()
    html = report.read_text("utf-8", errors="replace")
    assert "post-uninstall evidence" in html
    assert scan_id in html
    assert "status complete" in html
    assert "status running" not in html

    artifacts = result["artifacts"]
    cookies = [artifact for artifact in artifacts if artifact["type"] == "cookie"]
    assert cookies
    assert all(cookie["first_seen"] == "active" for cookie in cookies)
    assert all(cookie["status"] in ("residual", "evicted", "persistent") for cookie in cookies)
    stages: dict[str, set[str]] = {}
    for artifact in artifacts:
        stages.setdefault(artifact["type"], set()).add(artifact.get("evicted_at"))
    assert "S7a" in stages["cookie"]
    assert "S7b" in stages["local_storage"]
    assert "S7c" in stages["service_worker"]
    assert "S7d" in stages["cache_storage"]
