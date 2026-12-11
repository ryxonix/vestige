from __future__ import annotations

import html
import json
import threading
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Vestige synthetic site</title>
  <style>
    body { font: 16px/1.55 system-ui, sans-serif; max-width: 760px; margin: 3rem auto; padding: 0 1rem; color: #17202a; }
    code, .mono { font-family: ui-monospace, Consolas, monospace; }
    .canary { background: #eef6ff; border: 1px solid #bfd8f7; padding: .75rem 1rem; border-radius: .5rem; }
    .muted { color: #5b6b7b; }
    button { font: inherit; padding: .55rem .9rem; border-radius: .4rem; border: 1px solid #144b7a; background: #1769aa; color: white; cursor: pointer; }
    #vstg-status { min-height: 1.5rem; }
  </style>
</head>
<body data-run-id="__RUN_ID__">
  <h1>Vestige synthetic site</h1>
  <p class="muted">A deterministic local origin used only for controlled extension removal experiments.</p>
  <div class="canary">
    <strong>Page canary</strong><br>
    <span id="vstg-canary" class="mono" data-canary="__CANARY__">__CANARY__</span>
  </div>
  <script id="vstg-canary-map" type="application/json">__CANARY_MAP__</script>
  <p>The page itself never writes this canary to storage, cookies, CacheStorage or a service worker.
     Test extensions may copy it into namespaced page-origin containers.</p>
  <button id="vstg-trigger" type="button">Trigger extension behaviour</button>
  <p id="vstg-status" class="mono" role="status"></p>
  <script>
    (() => {
      const params = new URLSearchParams(location.search);
      // A site-native baseline artifact: it must be present in every run and
      // must never be classified as extension-attributable.
      localStorage.setItem('site_boot', 'native');
      let canaries = {};
      try {
        canaries = JSON.parse(document.getElementById('vstg-canary-map')?.textContent || '{}');
      } catch (_error) { canaries = {}; }
      const canary = canaries.default || document.getElementById('vstg-canary').dataset.canary;
      const runId = params.get('run_id') || 'unknown';
      document.documentElement.dataset.vstgPageReady = runId;
      document.getElementById('vstg-trigger').addEventListener('click', () => {
        document.documentElement.dataset.vstgTriggered = runId;
        document.getElementById('vstg-status').textContent = 'triggered ' + runId + ' @ ' + new Date().toISOString();
      });
      window.__VESTIGE_PAGE__ = { canary, canaries, runId, loadedAt: Date.now() };
    })();
  </script>
</body>
</html>
"""

INSTRUMENT_JS = r"""(() => {
  // Use the injected script's own URL, not the page URL: this script is a
  // classic page-world script and must not inherit the host page's query.
  const scriptUrl = (document.currentScript && document.currentScript.src)
    ? new URL(document.currentScript.src) : new URL(location.href);
  const params = scriptUrl.searchParams;
  const runId = params.get('run_id') || '';
  const canary = params.get('canary') || '';
  const mode = params.get('mode') || 'heartbeat';
  const tag = params.get('tag') || 'a';
  const origin = location.origin;

  if (mode === 'heartbeat') {
    const marker = document.createElement('div');
    marker.id = 'vstg-' + tag + '-marker';
    marker.setAttribute('data-vstg-artifact', tag + '-heartbeat');
    marker.setAttribute('data-canary', canary);
    marker.setAttribute('data-run-id', runId);
    marker.style.display = 'none';
    document.documentElement.appendChild(marker);
    const state = { runId, canary, startedAt: Date.now(), ticks: 0, lastTickAt: Date.now() };
    window['__VESTIGE_' + tag.toUpperCase() + '__'] = state;
    const timer = setInterval(() => {
      state.ticks += 1;
      state.lastTickAt = Date.now();
      marker.setAttribute('data-ticks', String(state.ticks));
      marker.textContent = JSON.stringify({ run_id: runId, canary, ticks: state.ticks, alive: true });
    }, 250);
    // Deliberately leave the interval alive. After extension removal, this
    // page-world execution is the orphaned-script residual.
    window['__VESTIGE_' + tag.toUpperCase() + '_TIMER__'] = timer;
    document.documentElement.dataset.vstgHeartbeatReady = runId;
    return;
  }

  if (mode === 'sw') {
    const injector = document.createElement('meta');
    injector.id = 'vstg-' + tag + '-injector-meta';
    injector.setAttribute('data-vstg-artifact', tag + '-injector');
    injector.setAttribute('data-canary', canary);
    injector.setAttribute('data-run-id', runId);
    document.head.appendChild(injector);
    const swUrl = origin + '/sw.js?run_id=' + encodeURIComponent(runId) +
      '&canary=' + encodeURIComponent(canary);
    navigator.serviceWorker.register(swUrl, { scope: '/' }).then((registration) => {
      window.__VESTIGE_SW_REG__ = {
        runId, canary, scope: registration.scope, scriptURL: swUrl,
        registeredAt: Date.now()
      };
      document.documentElement.dataset.vstgSwRegistered = runId;
    }).catch((error) => {
      window.__VESTIGE_SW_ERROR__ = { runId, canary, message: String(error) };
      document.documentElement.dataset.vstgSwError = String(error);
    });
    return;
  }
})();
"""

SW_JS = r"""(() => {
  const params = new URL(self.location.href).searchParams;
  const runId = params.get('run_id') || 'unknown';
  const canary = params.get('canary') || '';
  const cacheName = 'vstg-sw-' + runId;

  self.addEventListener('install', (event) => {
    event.waitUntil((async () => {
      const cache = await caches.open(cacheName);
      const payloadUrl = self.location.origin + '/canary-payload?run_id=' +
        encodeURIComponent(runId) + '&canary=' + encodeURIComponent(canary);
      const body = JSON.stringify({ run_id: runId, canary, source: 'site-service-worker',
        cachedAt: new Date().toISOString() });
      await cache.put(payloadUrl, new Response(body, {
        headers: { 'content-type': 'application/json', 'x-vestige-canary': canary }
      }));
      await self.skipWaiting();
    })());
  });

  self.addEventListener('activate', (event) => {
    event.waitUntil(self.clients.claim());
  });

  self.addEventListener('fetch', (event) => {
    if (new URL(event.request.url).pathname === '/sw-cached') {
      event.respondWith((async () => {
        const cache = await caches.open(cacheName);
        const cached = await cache.match(self.location.origin + '/canary-payload?run_id=' +
          encodeURIComponent(runId) + '&canary=' + encodeURIComponent(canary));
        return cached || new Response('missing', { status: 404 });
      })());
    }
  });
})();
"""


def _index(canary: str, run_id: str, canaries: dict[str, str] | None = None) -> str:
    # The values are validated and embedded as text/attributes only.
    mapping = dict(canaries or {})
    mapping.setdefault("default", canary)
    map_json = json.dumps(mapping, separators=(",", ":"), sort_keys=True)
    map_json = (
        map_json.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    return (
        INDEX_HTML.replace("__CANARY_MAP__", map_json)
        .replace("__CANARY__", html.escape(canary, quote=True))
        .replace("__RUN_ID__", html.escape(run_id, quote=True))
    )


class OracleLog:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def append(self, event: dict) -> None:
        event = dict(event)
        event.setdefault("received_at", datetime.now(timezone.utc).isoformat())
        line = json.dumps(event, ensure_ascii=False, sort_keys=True)
        with self._lock:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
                fh.flush()

    def read(self) -> list[dict]:
        if not self.path.exists():
            return []
        with self._lock:
            lines = self.path.read_text("utf-8").splitlines()
        out = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return out


class SiteServer:
    """Small threaded HTTP site plus the local oracle endpoint."""

    def __init__(self, oracle_path: Path, host: str = "127.0.0.1", port: int = 8765) -> None:
        self.host = host
        self.port = port
        self.oracle = OracleLog(oracle_path)
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def origin(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> None:
        if self._httpd is not None:
            return
        log = self.oracle
        host, port = self.host, self.port

        class Handler(BaseHTTPRequestHandler):
            server_version = "VestigeSite/0.1"

            def log_message(self, fmt: str, *args) -> None:  # noqa: A003
                return

            def _send(self, status: int, body: bytes, content_type: str, extra: dict | None = None) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("X-Content-Type-Options", "nosniff")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_OPTIONS(self) -> None:  # noqa: N802
                self.send_response(HTTPStatus.NO_CONTENT)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "content-type")
                self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
                self.end_headers()

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                path = parsed.path
                query = parse_qs(parsed.query, keep_blank_values=True)
                if path in ("/", "/app"):
                    canary = (query.get("canary") or [""])[0]
                    run_id = (query.get("run_id") or [""])[0]
                    canaries = {"default": canary}
                    for key, values in query.items():
                        if key.startswith("canary_") and values:
                            canaries[key[len("canary_") :]] = values[0]
                    self._send(
                        200,
                        _index(canary, run_id, canaries).encode("utf-8"),
                        "text/html; charset=utf-8",
                    )
                    return
                if path == "/instrument.js":
                    self._send(200, INSTRUMENT_JS.encode("utf-8"), "text/javascript; charset=utf-8")
                    return
                if path == "/sw.js":
                    self._send(
                        200,
                        SW_JS.encode("utf-8"),
                        "text/javascript; charset=utf-8",
                        {"Service-Worker-Allowed": "/"},
                    )
                    return
                if path == "/canary-payload":
                    canary = (query.get("canary") or [""])[0]
                    run_id = (query.get("run_id") or [""])[0]
                    body = json.dumps({"run_id": run_id, "canary": canary, "source": "synthetic-site"}).encode("utf-8")
                    self._send(200, body, "application/json")
                    return
                if path == "/health":
                    self._send(200, b'{"ok":true}', "application/json")
                    return
                if path == "/favicon.ico":
                    self._send(204, b"", "image/x-icon")
                    return
                self._send(404, b"not found", "text/plain; charset=utf-8")

            def do_POST(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                if parsed.path != "/oracle":
                    self._send(404, b"not found", "text/plain; charset=utf-8")
                    return
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length <= 0 or length > 65536:
                    self._send(400, b"bad length", "text/plain; charset=utf-8")
                    return
                raw = self.rfile.read(length)
                try:
                    event = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    self._send(400, b"bad json", "text/plain; charset=utf-8")
                    return
                if not isinstance(event, dict) or not event.get("run_id") or not event.get("extension"):
                    self._send(400, b"missing run_id or extension", "text/plain; charset=utf-8")
                    return
                log.append(event)
                self._send(204, b"", "text/plain; charset=utf-8")

        httpd = ThreadingHTTPServer((host, port), Handler)
        httpd.daemon_threads = True
        self._httpd = httpd
        self._thread = threading.Thread(target=httpd.serve_forever, name="vestige-site", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._httpd is None:
            return
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=5)
        self._httpd = None
        self._thread = None
