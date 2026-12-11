from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

from vestige.site import SiteServer


def test_site_and_oracle(tmp_path: Path):
    server = SiteServer(tmp_path / "events.jsonl", port=8877)
    server.start()
    try:
        with urllib.request.urlopen(
            "http://127.0.0.1:8877/?run_id=r1&canary=VSTG-abc&canary_a=VSTG-A&canary_b=VSTG-B"
        ) as r:
            page = r.read().decode("utf-8")
        assert "VSTG-abc" in page
        assert "vstg-canary-map" in page
        assert "VSTG-A" in page and "VSTG-B" in page
        assert "vstg-trigger" in page
        assert "localStorage.setItem('site_boot'" in page

        body = json.dumps(
            {"run_id": "r1", "extension": "test", "artifact_class": "local_storage"}
        ).encode()
        request = urllib.request.Request(
            "http://127.0.0.1:8877/oracle",
            data=body,
            headers={"content-type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request) as r:
            assert r.status == 204
        events = server.oracle.read()
        assert events and events[0]["run_id"] == "r1"
        assert "received_at" in events[0]
    finally:
        server.stop()


def test_service_worker_script_is_served_with_allowed_scope(tmp_path: Path):
    server = SiteServer(tmp_path / "events.jsonl", port=8878)
    server.start()
    try:
        with urllib.request.urlopen("http://127.0.0.1:8878/sw.js?run_id=r1&canary=c") as r:
            text = r.read().decode("utf-8")
            assert r.headers["Service-Worker-Allowed"] == "/"
        assert "install" in text and "caches.open" in text
    finally:
        server.stop()
