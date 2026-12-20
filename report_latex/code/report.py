from __future__ import annotations

"""Standalone evidence report for a real-extension scan."""

import html
import json
from collections import Counter
from pathlib import Path
from typing import Any

TYPE_LABELS = {
    "cookie": "Cookie",
    "local_storage": "localStorage",
    "session_storage": "sessionStorage",
    "indexeddb": "IndexedDB",
    "cache_storage": "CacheStorage",
    "service_worker": "Service worker",
    "profile_file": "Profile file",
    "mutated_dom": "DOM mutation",
    "network": "Network request",
    "extension": "Extension",
}
STATUS_LABELS = {
    "residual": "Residual",
    "persistent": "Persistent",
    "evicted": "Evicted",
    "observed": "Observed",
    "baseline": "Baseline",
}
STAGE_LABELS = {
    "active": "Active session",
    "residue": "After uninstall",
    "S7a": "S7a · cookies",
    "S7b": "S7b · storage",
    "S7c": "S7c · worker",
    "S7d": "S7d · cache",
    "S7": "S7 · all data",
}
STAGE_OPERATIONS = {
    "S7a": "Clear cookies only",
    "S7b": "Clear localStorage + IndexedDB",
    "S7c": "Unregister service workers",
    "S7d": "Clear CacheStorage only",
    "S7": "Clear all remaining site data",
}


def _e(value: Any) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _json(value: Any) -> str:
    return _e(json.dumps(value, ensure_ascii=False, sort_keys=True))


def _status_chip(status: str) -> str:
    label = STATUS_LABELS.get(status, status)
    return f'<span class="chip chip-{_e(status)}">{_e(label)}</span>'


def _artifact_rows(artifacts: list[dict[str, Any]]) -> str:
    if not artifacts:
        return '<tr><td colspan="6" class="empty">No extension-linked objects were recorded.</td></tr>'
    rows = []
    for artifact in artifacts:
        if artifact.get("status") == "observed":
            continue
        rows.append(
            "<tr>"
            f'<td><span class="type">{_e(TYPE_LABELS.get(artifact.get("type"), artifact.get("type")))}</span></td>'
            f'<td class="mono">{_e(artifact.get("origin"))}</td>'
            f'<td class="mono">{_e(artifact.get("key"))}</td>'
            f'<td>{_status_chip(artifact.get("status", ""))}</td>'
            f'<td class="mono">{_e(STAGE_LABELS.get(artifact.get("evicted_at") or "", artifact.get("evicted_at") or "—"))}</td>'
            f'<td class="preview">{_e(artifact.get("value_preview", ""))}</td>'
            "</tr>"
        )
    if not rows:
        return '<tr><td colspan="6" class="empty">No residual objects were recorded.</td></tr>'
    return "".join(rows)


def _observed_rows(artifacts: list[dict[str, Any]]) -> str:
    rows = []
    for artifact in artifacts:
        if artifact.get("status") != "observed":
            continue
        rows.append(
            "<tr>"
            f'<td><span class="type">{_e(TYPE_LABELS.get(artifact.get("type"), artifact.get("type")))}</span></td>'
            f'<td class="mono">{_e(artifact.get("origin"))}</td>'
            f'<td class="mono">{_e(artifact.get("key"))}</td>'
            f'<td class="preview">{_e(artifact.get("value_preview", ""))}</td>'
            "</tr>"
        )
    return "".join(rows) or '<tr><td colspan="4" class="empty">No live changes were observed.</td></tr>'


def _eviction_rows(scan: dict[str, Any]) -> str:
    summary = scan.get("summary") or {}
    by_stage = summary.get("evicted_by_stage") or {}
    residual = int(summary.get("residual_total") or 0)
    persistent = int(summary.get("persistent_total") or 0)
    rows = []
    remaining = residual
    for stage in ("S7a", "S7b", "S7c", "S7d", "S7"):
        removed = int(by_stage.get(stage) or 0)
        remaining = max(0, remaining - removed)
        rows.append(
            "<tr>"
            f'<td class="mono">{_e(stage)}</td>'
            f'<td>{_e(STAGE_OPERATIONS[stage])}</td>'
            f'<td class="num">{removed}</td>'
            f'<td class="num">{remaining if stage != "S7" else persistent}</td>'
            "</tr>"
        )
    return "".join(rows)


def _request_rows(requests: list[dict[str, Any]]) -> str:
    rows = []
    for request in requests[:120]:
        host = str(request.get("host") or "")
        rows.append(
            "<tr>"
            f'<td class="mono">{_e(request.get("method", ""))}</td>'
            f'<td class="mono">{_e(host)}</td>'
            f'<td class="preview mono">{_e(request.get("url", ""))}</td>'
            f'<td class="mono">{_e(request.get("resource_type", ""))}</td>'
            "</tr>"
        )
    return "".join(rows) or '<tr><td colspan="4" class="empty">No network requests were observed.</td></tr>'


def _mutation_rows(mutations: list[dict[str, Any]]) -> str:
    rows = []
    seen: set[str] = set()
    for mutation in mutations:
        selector = str(mutation.get("selector") or "")
        key = selector + "|" + str(mutation.get("tag") or "")
        if key in seen:
            continue
        seen.add(key)
        rows.append(
            "<tr>"
            f'<td class="mono">{_e(mutation.get("host", ""))}</td>'
            f'<td class="mono">{_e(mutation.get("tag", ""))}</td>'
            f'<td class="mono">{_e(selector)}</td>'
            f'<td class="preview">{_e(mutation.get("text", ""))}</td>'
            "</tr>"
        )
        if len(rows) >= 80:
            break
    return "".join(rows) or '<tr><td colspan="4" class="empty">No DOM mutations were observed.</td></tr>'


def render_scan_report(scan: dict[str, Any]) -> str:
    extension = scan.get("extension") or {}
    browser = scan.get("browser") or {}
    coverage = scan.get("coverage") or {}
    summary = scan.get("summary") or {}
    artifacts = list(scan.get("artifacts") or [])
    requests = list(scan.get("requests") or [])
    mutations = list(scan.get("mutations") or [])
    stages = list(scan.get("stages") or [])
    warnings = list(scan.get("warnings") or [])
    status = str(scan.get("status") or "unknown")
    residual = int(summary.get("residual_total") or 0)
    persistent = int(summary.get("persistent_total") or 0)
    observed = int(summary.get("observed_total") or 0)
    name = extension.get("name") or scan.get("options", {}).get("source") or "Unknown extension"
    version = extension.get("version") or ""
    ext_id = extension.get("runtime_id") or extension.get("extension_id") or "—"
    content_observed = bool(summary.get("content_script_observed"))
    worker_started = bool(summary.get("worker_started"))
    requests_count = int(summary.get("requests") or 0)
    storage_writes = int(summary.get("storage_writes") or 0)
    mutations_count = int(summary.get("mutations") or 0)

    if content_observed or worker_started:
        behavior = (
            f"The extension executed during the scan. "
            f"{'A service worker started. ' if worker_started else ''}"
            f"{f'{mutations_count} DOM mutation(s) were recorded. ' if mutations_count else ''}"
            f"{f'{storage_writes} storage write(s) were observed. ' if storage_writes else ''}"
        )
    else:
        behavior = (
            "The extension installed but no content-script mutation, service-worker "
            "start, or storage write was observed on the generated trigger pages. "
            "This scan has low behavioral coverage; do not read it as proof of inactivity."
        )
    if requests_count:
        behavior += f"{requests_count} network request(s) were attempted through the local trigger origin."

    stage_rows = "".join(
        "<tr>"
        f'<td class="mono">{_e(stage.get("id"))}</td>'
        f'<td>{_e(stage.get("label"))}</td>'
        f'<td><span class="stage stage-{_e(stage.get("status"))}">{_e(stage.get("status"))}</span></td>'
        f'<td class="preview">{_e(stage.get("detail"))}</td>'
        "</tr>"
        for stage in stages
    )

    warning_html = ""
    if warnings:
        warning_html = (
            '<section class="section"><h2>Warnings</h2><ul class="warnings">'
            + "".join(f"<li>{_e(w)}</li>" for w in warnings)
            + "</ul></section>"
        )

    capabilities = extension.get("capabilities") or []
    capability_html = "".join(
        f'<span class="cap">{_e(item.get("label"))}</span>' for item in capabilities
    ) or '<span class="muted">No broad capabilities declared.</span>'

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vestige report · {_e(name)} · {_e(scan.get("id"))}</title>
<style>
  :root {{ --paper:#f4f1e8; --panel:#fbf9f3; --ink:#171a1f; --muted:#62676f; --rule:#d8d2c4; --rust:#a63d2a; --green:#2e6b4f; --amber:#a96a12; --blue:#2c5d87; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--paper); color:var(--ink); font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif; }}
  .page {{ max-width:1180px; margin:0 auto; padding:44px 40px 90px; }}
  header {{ display:flex; justify-content:space-between; gap:32px; border-bottom:2px solid var(--ink); padding-bottom:22px; }}
  .kicker {{ font:700 11px/1 ui-monospace,Consolas,monospace; letter-spacing:.14em; text-transform:uppercase; color:var(--rust); }}
  h1 {{ margin:10px 0 4px; font-size:38px; line-height:1.05; letter-spacing:-.035em; }}
  h2 {{ margin:0 0 12px; font-size:19px; letter-spacing:-.01em; }}
  h3 {{ margin:0 0 8px; font-size:13px; text-transform:uppercase; letter-spacing:.08em; color:var(--muted); }}
  .sub {{ color:var(--muted); max-width:720px; }}
  .meta {{ font:12px/1.6 ui-monospace,Consolas,monospace; text-align:right; color:var(--muted); white-space:nowrap; }}
  .grid {{ display:grid; grid-template-columns:repeat(4,1fr); gap:1px; background:var(--rule); border:1px solid var(--rule); margin:26px 0; }}
  .metric {{ background:var(--panel); padding:16px; }}
  .metric .n {{ font-size:30px; font-weight:650; letter-spacing:-.03em; }}
  .metric .l {{ font-size:11px; text-transform:uppercase; letter-spacing:.08em; color:var(--muted); }}
  .section {{ margin:34px 0; }}
  .section-head {{ display:flex; align-items:baseline; justify-content:space-between; gap:20px; border-bottom:1px solid var(--rule); padding-bottom:8px; margin-bottom:14px; }}
  .section-head .note {{ font-size:12px; color:var(--muted); }}
  .chip {{ display:inline-block; padding:1px 7px; border:1px solid var(--rule); border-radius:999px; font:11px/1.6 ui-monospace,monospace; background:var(--panel); }}
  .chip-residual {{ border-color:#d9a441; color:#7a4c08; background:#fdf5e3; }}
  .chip-persistent {{ border-color:#c2675a; color:#7d2418; background:#fbece8; }}
  .chip-evicted {{ border-color:#8db6a3; color:#245843; background:#edf6f0; }}
  .chip-observed {{ border-color:#9db8cf; color:#234c6b; background:#eef4f8; }}
  .cap {{ display:inline-block; margin:0 6px 6px 0; padding:3px 8px; border:1px solid var(--rule); background:var(--panel); font-size:12px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th {{ text-align:left; font:600 11px/1.4 ui-monospace,monospace; text-transform:uppercase; letter-spacing:.06em; color:var(--muted); border-bottom:1px solid var(--ink); padding:7px 8px; }}
  td {{ border-bottom:1px solid var(--rule); padding:8px; vertical-align:top; }}
  tr:hover td {{ background:#f8f5ed; }}
  .mono {{ font-family:ui-monospace,Consolas,monospace; font-size:12px; }}
  .preview {{ max-width:420px; overflow-wrap:anywhere; color:#3d4249; }}
  .num {{ text-align:right; font-family:ui-monospace,monospace; }}
  .empty {{ color:var(--muted); text-align:center; padding:22px; }}
  .stage {{ font:11px/1.5 ui-monospace,monospace; }}
  .stage-complete {{ color:var(--green); }}
  .stage-failed, .stage-cancelled {{ color:var(--rust); }}
  .stage-running {{ color:var(--amber); }}
  .stage-pending {{ color:var(--muted); }}
  .warnings {{ margin:0; padding-left:18px; color:#7a4c08; }}
  .callout {{ border-left:3px solid var(--blue); background:#eef4f8; padding:14px 16px; }}
  .muted {{ color:var(--muted); }}
  .footer {{ margin-top:50px; border-top:1px solid var(--rule); padding-top:14px; color:var(--muted); font-size:12px; }}
  @media (max-width:820px) {{ .page {{ padding:24px 18px 60px; }} header {{ display:block; }} .meta {{ text-align:left; margin-top:14px; }} .grid {{ grid-template-columns:1fr 1fr; }} th:nth-child(5), td:nth-child(5) {{ display:none; }} }}
  @media print {{ body {{ background:#fff; }} .page {{ max-width:none; padding:0; }} tr:hover td {{ background:transparent; }} }}
</style>
</head>
<body>
<div class="page">
  <header>
    <div>
      <div class="kicker">Vestige · post-uninstall evidence</div>
      <h1>{_e(name)}</h1>
      <div class="sub">Version {_e(version or "unknown")} · <span class="mono">{_e(ext_id)}</span></div>
      <div class="sub">Scanned in {_e(browser.get("name", "Chromium"))} {_e(browser.get("version", ""))} with a disposable profile.</div>
    </div>
    <div class="meta">
      report {_e(scan.get("id"))}<br>
      {_e(scan.get("created_at"))}<br>
      status {_e(status)}<br>
      behavior, not intent
    </div>
  </header>

  <div class="grid">
    <div class="metric"><div class="n">{residual}</div><div class="l">residual objects</div></div>
    <div class="metric"><div class="n">{persistent}</div><div class="l">survived final clear</div></div>
    <div class="metric"><div class="n">{requests_count}</div><div class="l">network attempts</div></div>
    <div class="metric"><div class="n">{mutations_count}</div><div class="l">DOM mutations</div></div>
  </div>

  <section class="section">
    <div class="section-head"><h2>What it did</h2><span class="note">observed behavior</span></div>
    <div class="callout">{_e(behavior)}</div>
    <p class="muted">Declared capabilities: {capability_html}</p>
    <table>
      <thead><tr><th>Stage</th><th>Operation</th><th>Status</th><th>Detail</th></tr></thead>
      <tbody>{stage_rows}</tbody>
    </table>
  </section>

  <section class="section">
    <div class="section-head"><h2>Residue and eviction</h2><span class="note">ordered operations, cumulative</span></div>
    <table>
      <thead><tr><th>Stage</th><th>Operation</th><th>Removed</th><th>Remaining</th></tr></thead>
      <tbody>{_eviction_rows(scan)}</tbody>
    </table>
    <h3 style="margin-top:22px">Residual objects</h3>
    <table>
      <thead><tr><th>Type</th><th>Origin</th><th>Key</th><th>Status</th><th>Evicted at</th><th>Value</th></tr></thead>
      <tbody>{_artifact_rows(artifacts)}</tbody>
    </table>
  </section>

  <section class="section">
    <div class="section-head"><h2>Live effects</h2><span class="note">during the extension session</span></div>
    <h3>DOM mutations</h3>
    <table>
      <thead><tr><th>Host</th><th>Tag</th><th>Selector</th><th>Text</th></tr></thead>
      <tbody>{_mutation_rows(mutations)}</tbody>
    </table>
    <h3 style="margin-top:22px">Network attempts</h3>
    <table>
      <thead><tr><th>Method</th><th>Host</th><th>URL</th><th>Type</th></tr></thead>
      <tbody>{_request_rows(requests)}</tbody>
    </table>
    <h3 style="margin-top:22px">Observed storage</h3>
    <table>
      <thead><tr><th>Type</th><th>Origin</th><th>Key</th><th>Value</th></tr></thead>
      <tbody>{_observed_rows(artifacts)}</tbody>
    </table>
  </section>

  {warning_html}

  <section class="section">
    <div class="section-head"><h2>Method and limits</h2><span class="note">read before citing</span></div>
    <p>Vestige installed the extension into a fresh Chromium profile, generated local pages from its declared match patterns, and mapped every hostname to loopback. It recorded page mutations, storage writes and network attempts, uninstalled the extension through Chromium, then collected page-visible and profile-side residue.</p>
    <p>The eviction ladder is cumulative and fixed: cookies, then localStorage + IndexedDB, then service-worker unregister, then CacheStorage, then a final all-data clear. The first stage after which an object disappears is its <em>ordered minimal eviction stage</em>, not proof that the operation alone caused removal.</p>
    <p>This report describes observed behavior in one controlled profile. It is not a malware verdict, not a reputation score, and not a survey of arbitrary Chrome Web Store extensions. A low-coverage scan (no content script, no worker, no writes) cannot support a claim that the extension is inert.</p>
  </section>

  <div class="footer">
    Generated by Vestige · scan {_e(scan.get("id"))} · evidence files are stored next to this report.
  </div>
</div>
</body>
</html>
"""
