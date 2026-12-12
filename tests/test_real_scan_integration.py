from __future__ import annotations

import os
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


def test_real_scan_end_to_end(tmp_path: Path) -> None:
    store = ScanStore(tmp_path / "scans")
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
