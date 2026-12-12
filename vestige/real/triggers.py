from __future__ import annotations

"""Manifest-derived local trigger pages and a dual HTTP/HTTPS capture server.

All hostnames resolve to 127.0.0.1 through Chromium's host-resolver rules, so
the extension sees its declared match patterns while no real site is contacted.
The server logs requests and page mutations; it never executes extension code.
"""

import json
import ssl
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from .acquire import ExtensionBundle
from ..site import INSTRUMENT_JS, SW_JS

try:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
except Exception:  # pragma: no cover - surfaced by start()
    x509 = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class TriggerPage:
    url: str
    host: str
    scheme: str
    pattern: str
    path: str = "/"

    def to_dict(self) -> dict[str, Any]:
        return {
            "url": self.url,
            "host": self.host,
            "scheme": self.scheme,
            "pattern": self.pattern,
            "path": self.path,
        }


def match_pattern_to_url(pattern: str) -> str | None:
    pattern = pattern.strip()
    if not pattern:
        return None
    if pattern == "<all_urls>":
        return "https://vestige.test/"
    if "://" not in pattern:
        return None
    scheme, rest = pattern.split("://", 1)
    if scheme not in ("http", "https", "*"):
        return None
    if "/" in rest:
        host, path = rest.split("/", 1)
        path = "/" + path
    else:
        host, path = rest, "/"
    if host == "*":
        host = "vestige.test"
    elif host.startswith("*."):
        host = "probe." + host[2:]
    if not host or host.startswith("."):
        return None
    if scheme == "*":
        scheme = "https"
    if "*" in path:
        path = path.replace("*", "probe")
    if not path.startswith("/"):
        path = "/" + path
    return f"{scheme}://{host}{path}"


def plan_triggers(bundle: ExtensionBundle, limit: int = 8) -> list[TriggerPage]:
    pages: list[TriggerPage] = []
    seen: set[str] = set()

    def add(pattern: str) -> None:
        url = match_pattern_to_url(pattern)
        if not url or url in seen:
            return
        parsed = urlparse(url)
        if not parsed.hostname:
            return
        seen.add(url)
        pages.append(
            TriggerPage(
                url=url,
                host=parsed.hostname,
                scheme=parsed.scheme,
                pattern=pattern,
                path=parsed.path or "/",
            )
        )

    add("https://vestige.test/")
    for pattern in bundle.all_matches:
        add(pattern)
        if len(pages) >= limit:
            break
    # If every declared pattern is unsupported (file://, ftp://), still run
    # the generic origin so the extension worker gets a chance to start.
    if not pages:
        add("<all_urls>")
    return pages


def _make_certificate(directory: Path) -> tuple[Path, Path]:
    if x509 is None:
        raise RuntimeError("cryptography is required for local HTTPS triggers")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(
        [
            x509.NameAttribute(NameOID.COMMON_NAME, "Vestige local trigger"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Vestige"),
        ]
    )
    san = x509.SubjectAlternativeName(
        [
            x509.DNSName("vestige.test"),
            x509.DNSName("*.test"),
            x509.DNSName("localhost"),
            x509.DNSName("*.example.com"),
            x509.DNSName("*.example.org"),
            x509.DNSName("*.example.net"),
            x509.IPAddress(__import__("ipaddress").ip_address("127.0.0.1")),
        ]
    )
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - __import__("datetime").timedelta(days=1))
        .not_valid_after(now + __import__("datetime").timedelta(days=30))
        .add_extension(san, critical=False)
        .sign(key, hashes.SHA256())
    )
    key_path = directory / "trigger-key.pem"
    cert_path = directory / "trigger-cert.pem"
    key_path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path


PAGE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vestige trigger · __HOST__</title>
<style>
  :root { color-scheme: light; }
  * { box-sizing: border-box; }
  body { margin:0; background:#f4f1e8; color:#171a1f; font:16px/1.55 "IBM Plex Sans",system-ui,sans-serif; }
  .wrap { max-width:920px; margin:0 auto; padding:40px 28px 80px; }
  header { display:flex; justify-content:space-between; gap:20px; border-bottom:1px solid #d8d2c4; padding-bottom:18px; }
  .kicker { font:600 11px/1 ui-monospace,monospace; letter-spacing:.12em; text-transform:uppercase; color:#a63d2a; }
  h1 { margin:8px 0 0; font-size:34px; line-height:1.12; letter-spacing:-.03em; }
  .meta { font:12px/1.5 ui-monospace,monospace; color:#62676f; text-align:right; }
  article { display:grid; grid-template-columns:minmax(0,1fr) 240px; gap:36px; margin-top:32px; }
  @media (max-width:760px){ article { grid-template-columns:1fr; } header { display:block; } .meta{ text-align:left; margin-top:12px; } }
  p { margin:0 0 16px; }
  .lede { font-size:19px; line-height:1.5; color:#33383f; }
  .card { border:1px solid #d8d2c4; background:#fbf9f3; padding:16px; margin:18px 0; }
  .card h2 { font-size:14px; margin:0 0 8px; text-transform:uppercase; letter-spacing:.08em; }
  button { font:inherit; border:1px solid #171a1f; background:#171a1f; color:#fbf9f3; padding:8px 14px; cursor:pointer; }
  button:active { transform:translateY(1px) scale(.985); }
  input, textarea { width:100%; font:inherit; border:1px solid #c9c2b3; background:#fffdf8; padding:8px 10px; }
  aside .row { display:flex; justify-content:space-between; gap:12px; border-bottom:1px solid #e3ded2; padding:8px 0; font:12px/1.4 ui-monospace,monospace; }
  .note { color:#62676f; font-size:13px; }
  #vstg-status { font:12px/1.5 ui-monospace,monospace; color:#2e6b4f; }
</style>
</head>
<body data-vestige-run="__RUN_ID__" data-vestige-host="__HOST__">
<span id="vstg-canary" data-canary="__CANARY__" hidden></span>
<script id="vstg-canary-map" type="application/json">__CANARY_MAP__</script>
<button id="vstg-trigger" type="button" hidden>Trigger extension behaviour</button>
<div id="vstg-native" class="wrap">
  <header>
    <div>
      <div class="kicker">Vestige synthetic page</div>
      <h1>Local trigger for <span style="font-family:ui-monospace,monospace">__HOST__</span></h1>
    </div>
    <div class="meta">
      run __RUN_ID__<br>
      __SCHEME__://__HOST__<br>
      <span id="vstg-status">page ready</span>
    </div>
  </header>
  <article>
    <div>
      <p class="lede">This page exists so an extension's declared content scripts can run against a deterministic local origin. No real website is contacted.</p>
      <p>Extensions frequently inject controls, rewrite links, read forms, or place overlays. The mutation observer records those changes and sends a redacted summary back to the local scanner.</p>
      <div class="card">
        <h2>Account settings</h2>
        <p class="note">A form gives form-reading content scripts something realistic to inspect. The values are synthetic.</p>
        <label class="note" for="vstg-email">Email</label>
        <input id="vstg-email" value="analyst@vestige.test" autocomplete="off">
        <p></p>
        <label class="note" for="vstg-note">Note</label>
        <textarea id="vstg-note" rows="3">Local-only synthetic content.</textarea>
        <p></p>
        <button id="vstg-action" type="button">Save changes</button>
        <p id="vstg-action-status" class="note" role="status"></p>
      </div>
      <p>Some extensions only act after a scroll or a click. This page includes both a button and enough length to scroll. A guided capture can keep the browser open for manual interaction.</p>
      <div style="height:46vh"></div>
      <p class="note">End of synthetic document.</p>
    </div>
    <aside>
      <div class="row"><span>origin</span><span>__SCHEME__://__HOST__</span></div>
      <div class="row"><span>run</span><span>__RUN_ID__</span></div>
      <div class="row"><span>server</span><span>127.0.0.1</span></div>
      <div class="row"><span>egress</span><span>local only</span></div>
    </aside>
  </article>
</div>
<script>
(() => {
  const RUN_ID = "__RUN_ID__";
  const HOST = "__HOST__";
  const queue = [];
  const seen = new Set();
  let sent = 0;
  const selectorFor = (node) => {
    if (!(node instanceof Element)) return "";
    if (node.id) return "#" + CSS.escape(node.id);
    const parts = [];
    let current = node;
    while (current && current !== document.documentElement && parts.length < 5) {
      let part = current.tagName.toLowerCase();
      if (current.classList && current.classList.length) {
        part += "." + Array.from(current.classList).slice(0, 2).map((c) => CSS.escape(c)).join(".");
      }
      const parent = current.parentElement;
      if (parent) {
        const siblings = Array.from(parent.children).filter((c) => c.tagName === current.tagName);
        if (siblings.length > 1) part += `:nth-of-type(${siblings.indexOf(current) + 1})`;
      }
      parts.unshift(part);
      current = current.parentElement;
    }
    return parts.join(" > ");
  };
  const describe = (node) => {
    if (!(node instanceof Element)) return null;
    if (node.closest && node.closest("#vstg-native") && node.id !== "vstg-native") {
      return null;
    }
    const attrs = {};
    for (const attr of Array.from(node.attributes).slice(0, 12)) {
      if (attr.name.startsWith("on")) continue;
      attrs[attr.name] = attr.value.slice(0, 300);
    }
    return {
      tag: node.tagName.toLowerCase(),
      id: node.id || "",
      classes: node.className && typeof node.className === "string" ? node.className.slice(0, 200) : "",
      selector: selectorFor(node),
      attrs,
      text: (node.textContent || "").trim().slice(0, 240),
      at: Date.now(),
      runId: RUN_ID,
      host: HOST
    };
  };
  const record = (node) => {
    const item = describe(node);
    if (!item) return;
    const key = item.selector + "|" + item.tag + "|" + item.text;
    if (seen.has(key)) return;
    seen.add(key);
    item.seq = seen.size;
    queue.push(item);
    if (queue.length > 200) queue.splice(0, queue.length - 200);
  };
  const flush = (useBeacon = false) => {
    if (!queue.length) return;
    const batch = queue.splice(0, queue.length);
    sent += batch.length;
    const body = JSON.stringify({ run_id: RUN_ID, host: HOST, items: batch });
    try {
      if (useBeacon && navigator.sendBeacon) {
        navigator.sendBeacon("/__vestige/mutation", new Blob([body], { type: "application/json" }));
      } else {
        fetch("/__vestige/mutation", {
          method: "POST",
          headers: { "content-type": "application/json" },
          body,
          keepalive: true
        }).catch(() => {});
      }
    } catch (_) {}
  };
  const observer = new MutationObserver((mutations) => {
    for (const mutation of mutations) {
      if (mutation.type === "childList") {
        for (const node of mutation.addedNodes) record(node);
      } else if (mutation.type === "attributes" && mutation.target) {
        record(mutation.target);
      }
    }
  });
  const boot = () => {
    observer.observe(document.documentElement, {
      childList: true, subtree: true, attributes: true, attributeFilter: ["class", "style", "id", "src", "href", "data-vstg-artifact"]
    });
    window.__VESTIGE_PAGE__ = { runId: RUN_ID, host: HOST, loadedAt: Date.now() };
    document.documentElement.dataset.vestigeReady = RUN_ID;
    document.getElementById("vstg-action")?.addEventListener("click", () => {
      document.getElementById("vstg-action-status").textContent = "synthetic action saved at " + new Date().toISOString();
    });
    setInterval(() => flush(false), 700);
    window.addEventListener("pagehide", () => flush(true));
    setTimeout(() => {
      window.scrollTo({ top: Math.min(240, document.body.scrollHeight), behavior: "smooth" });
    }, 500);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot, { once: true });
  else boot();
})();
</script>
</body>
</html>
"""


class TriggerServer:
    """HTTP on port 80 and HTTPS on port 443, both bound to loopback."""

    def __init__(
        self,
        *,
        run_id: str,
        log_path: Path,
        http_port: int = 80,
        https_port: int = 443,
    ) -> None:
        self.run_id = run_id
        self.log_path = log_path
        self.http_port = http_port
        self.https_port = https_port
        self.requests: list[dict[str, Any]] = []
        self.mutations: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._servers: list[ThreadingHTTPServer] = []
        self._threads: list[threading.Thread] = []
        self._cert_dir: tempfile.TemporaryDirectory[str] | None = None
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def _handler_factory(self):
        server = self
        html = PAGE_HTML

        class Handler(BaseHTTPRequestHandler):
            server_version = "VestigeTrigger/1.0"

            def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
                return

            def _headers(self, status: int, content_type: str, length: int, extra: dict | None = None) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(length))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("X-Content-Type-Options", "nosniff")
                for key, value in (extra or {}).items():
                    self.send_header(key, value)
                self.end_headers()

            def _body(self, status: int, body: bytes, content_type: str, extra: dict | None = None) -> None:
                self._headers(status, content_type, len(body), extra)
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def _json(self, status: int, value: Any) -> None:
                self._body(status, json.dumps(value).encode("utf-8"), "application/json; charset=utf-8")

            def _record(self, body: bytes = b"") -> None:
                host = (self.headers.get("Host") or "").split(":", 1)[0]
                entry = {
                    "at": _now(),
                    "method": self.command,
                    "host": host,
                    "path": urlparse(self.path).path,
                    "url": self.path,
                    "scheme": "https" if isinstance(self.connection, ssl.SSLSocket) else "http",
                    "accept": (self.headers.get("Accept") or "")[:160],
                    "resource_type": (self.headers.get("Sec-Fetch-Dest") or "")[:40],
                    "user_agent": (self.headers.get("User-Agent") or "")[:220],
                    "body_length": len(body),
                }
                if body:
                    entry["body_preview"] = body[:1200].decode("utf-8", "replace")
                with server._lock:
                    server.requests.append(entry)
                    with server.log_path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

            def do_OPTIONS(self) -> None:  # noqa: N802
                self.send_response(204)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "content-type")
                self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
                self.end_headers()

            def do_POST(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length > 2_000_000:
                    self._json(413, {"error": "body too large"})
                    return
                body = self.rfile.read(length) if length > 0 else b""
                self._record(body)
                if parsed.path == "/__vestige/mutation":
                    try:
                        payload = json.loads(body.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        self._json(400, {"error": "bad json"})
                        return
                    items = payload.get("items") if isinstance(payload, dict) else None
                    if not isinstance(items, list):
                        self._json(400, {"error": "items required"})
                        return
                    with server._lock:
                        for item in items[:400]:
                            if isinstance(item, dict):
                                item = dict(item)
                                item["received_at"] = _now()
                                server.mutations.append(item)
                    self._json(204, {})
                    return
                if parsed.path == "/__vestige/event":
                    self._json(204, {})
                    return
                self._json(200, {"ok": True, "source": "vestige-trigger"})

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                self._record()
                if parsed.path == "/__vestige/health":
                    self._json(200, {"ok": True, "run_id": server.run_id})
                    return
                if parsed.path == "/__vestige/probe":
                    self._json(200, {"run_id": server.run_id, "host": (self.headers.get("Host") or "").split(":", 1)[0]})
                    return
                if parsed.path == "/favicon.ico":
                    self._body(204, b"", "image/x-icon")
                    return
                if parsed.path == "/instrument.js":
                    self._body(200, INSTRUMENT_JS.encode("utf-8"), "text/javascript; charset=utf-8")
                    return
                if parsed.path == "/sw.js":
                    self._body(
                        200,
                        SW_JS.encode("utf-8"),
                        "text/javascript; charset=utf-8",
                        {"Service-Worker-Allowed": "/"},
                    )
                    return
                if parsed.path == "/canary-payload":
                    self._json(200, {"run_id": server.run_id, "source": "synthetic-site"})
                    return
                accept = self.headers.get("Accept") or ""
                if parsed.path in ("/", "/index.html") or "text/html" in accept:
                    host = (self.headers.get("Host") or "vestige.test").split(":", 1)[0]
                    scheme = "https" if isinstance(self.connection, ssl.SSLSocket) else "http"
                    query = parse_qs(parsed.query, keep_blank_values=True)
                    canary = (query.get("canary") or [f"VSTG-{server.run_id}"])[0]
                    canary_map = json.dumps(
                        {tag: canary for tag in ("default", "a", "b", "c", "d", "e", "control")},
                        separators=(",", ":"),
                    ).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
                    body = (
                        html.replace("__RUN_ID__", server.run_id)
                        .replace("__HOST__", host)
                        .replace("__SCHEME__", scheme)
                        .replace("__CANARY__", canary)
                        .replace("__CANARY_MAP__", canary_map)
                    ).encode("utf-8")
                    self._body(200, body, "text/html; charset=utf-8")
                    return
                self._json(
                    200,
                    {
                        "ok": True,
                        "source": "vestige-trigger",
                        "run_id": server.run_id,
                        "path": parsed.path,
                        "note": "synthetic response; no real network was contacted",
                    },
                )

        return Handler

    def start(self) -> None:
        handler = self._handler_factory()
        httpd = ThreadingHTTPServer(("127.0.0.1", self.http_port), handler)
        httpd.daemon_threads = True
        self._servers.append(httpd)
        thread = threading.Thread(target=httpd.serve_forever, name="vestige-trigger-http", daemon=True)
        thread.start()
        self._threads.append(thread)

        if x509 is None:
            raise RuntimeError("cryptography is not installed; HTTPS triggers are unavailable")
        self._cert_dir = tempfile.TemporaryDirectory(prefix="vestige-cert-")
        cert_path, key_path = _make_certificate(Path(self._cert_dir.name))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
        httpsd = ThreadingHTTPServer(("127.0.0.1", self.https_port), handler)
        httpsd.daemon_threads = True
        httpsd.socket = context.wrap_socket(httpsd.socket, server_side=True)
        self._servers.append(httpsd)
        thread = threading.Thread(target=httpsd.serve_forever, name="vestige-trigger-https", daemon=True)
        thread.start()
        self._threads.append(thread)

    def stop(self) -> None:
        for server in self._servers:
            try:
                server.shutdown()
                server.server_close()
            except Exception:
                pass
        self._servers.clear()
        for thread in self._threads:
            thread.join(timeout=2)
        self._threads.clear()
        if self._cert_dir is not None:
            self._cert_dir.cleanup()
            self._cert_dir = None

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "requests": list(self.requests),
                "mutations": list(self.mutations),
            }
