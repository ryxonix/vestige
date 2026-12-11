from __future__ import annotations

import csv
import html
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from .config import (
    CONFIDENCE_LABEL,
    EVICTION_LABELS,
    EVICTION_STAGES,
    EXTENSIONS,
    POST_REMOVAL_STAGES,
)
from .diff import eviction_matrix, matrix
from .evaluate import evaluate
from .runner import load_batch

TYPE_ORDER = [
    "dom_node",
    "injected_script",
    "local_storage",
    "session_storage",
    "indexeddb",
    "cookie",
    "cache_storage",
    "service_worker",
]

STAGE_LABEL = {
    "S3": "S3<br><small>same tab</small>",
    "S4": "S4<br><small>reload</small>",
    "S5": "S5<br><small>tab reopen</small>",
    "S6": "S6<br><small>restart</small>",
    "S7a": "S7a<br><small>cookies</small>",
    "S7b": "S7b<br><small>storage+IDB</small>",
    "S7c": "S7c<br><small>SW unregister</small>",
    "S7d": "S7d<br><small>CacheStorage</small>",
    "S7": "S7<br><small>clear all</small>",
}

EVICTION_STAGE_LABEL = {
    "S7a": "S7a<br><small>cookies only</small>",
    "S7b": "S7b<br><small>localStorage + IndexedDB</small>",
    "S7c": "S7c<br><small>SW unregister</small>",
    "S7d": "S7d<br><small>CacheStorage only</small>",
    "S7": "S7<br><small>all remaining</small>",
}


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _pct(hits: int, total: int) -> str:
    if total <= 0:
        return "n/a"
    pct = round(100 * hits / total)
    return f"{pct}%<span class='muted'> ({hits}/{total})</span>"


def _badge(confidence: str) -> str:
    label = CONFIDENCE_LABEL.get(confidence, confidence)
    return f"<span class='badge { _esc(confidence) }'>{_esc(label)}</span>"


def _matrix_rows(matrix_data: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(r["extension"], r["type"]): r for r in matrix_data["rows"]}


def _render_matrix(matrix_data: dict[str, Any]) -> str:
    rows = _matrix_rows(matrix_data)
    ext_order = list(EXTENSIONS)
    ext_types = defaultdict(list)
    for ext, type_ in rows:
        ext_types[ext].append(type_)
    body = []
    for ext in ext_order:
        types = sorted(
            set(ext_types.get(ext, [])),
            key=lambda t: TYPE_ORDER.index(t) if t in TYPE_ORDER else 99,
        )
        if not types:
            body.append(
                f"<tr><td><strong>{_esc(ext)}</strong><br><span class='muted'>{_esc(EXTENSIONS[ext].name)}</span></td>"
                f"<td colspan='{len(POST_REMOVAL_STAGES)}' class='empty'>No strong canary-attributed residual observed</td></tr>"
            )
            continue
        for idx, type_ in enumerate(types):
            row = rows[(ext, type_)]
            cells = "".join(
                f"<td class='num'>{_pct(row['stages'][stage], row['runs'])}</td>"
                for stage in POST_REMOVAL_STAGES
            )
            ext_cell = (
                f"<td rowspan='{len(types)}'><strong>{_esc(ext)}</strong><br>"
                f"<span class='muted'>{_esc(EXTENSIONS[ext].name)}</span><br>"
                f"<span class='pill'>{row['runs']} run(s)</span></td>"
                if idx == 0
                else ""
            )
            body.append(
                f"<tr>{ext_cell}<td>{_esc(row['type_label'])}</td>{cells}"
                f"<td>{_badge(row['max_confidence'])}</td></tr>"
            )
    head = "".join(f"<th>{STAGE_LABEL[s]}</th>" for s in POST_REMOVAL_STAGES)
    return (
        "<div class='scroll'><table class='matrix'><thead><tr><th>Extension</th><th>Artifact class</th>"
        f"{head}<th>Best evidence</th></tr></thead><tbody>{''.join(body)}</tbody></table></div>"
    )


def _render_combined(matrix_data: dict[str, Any]) -> str:
    combined = matrix_data["combined"]
    if not combined:
        return "<p class='muted'>No strong residual classes were detected.</p>"
    body = []
    total_runs = sum(matrix_data["totals"].values())
    for row in sorted(
        combined, key=lambda r: TYPE_ORDER.index(r["type"]) if r["type"] in TYPE_ORDER else 99
    ):
        cells = "".join(
            f"<td class='num'>{_pct(row['stages'][stage], row['runs'])}</td>"
            for stage in POST_REMOVAL_STAGES
        )
        body.append(
            f"<tr><td><strong>{_esc(row['type_label'])}</strong></td>{cells}"
            f"<td>{_badge(row['max_confidence'])}</td></tr>"
        )
    head = "".join(f"<th>{STAGE_LABEL[s]}</th>" for s in POST_REMOVAL_STAGES)
    return (
        f"<p class='muted'>Combined matrix over {total_runs} extension-runs. "
        "Each cell is the share of extension-runs in which at least one strong residual artifact of that "
        "class survived the stage.</p>"
        "<div class='scroll'><table class='matrix'><thead><tr><th>Artifact class</th>"
        f"{head}<th>Best evidence</th></tr></thead><tbody>{''.join(body)}</tbody></table></div>"
    )


def _render_eviction(eviction_data: dict[str, Any]) -> str:
    rows = {(r["extension"], r["type"]): r for r in eviction_data["rows"]}
    if not rows:
        return "<p class='muted'>No class was present after restart, so no eviction stage could be measured.</p>"
    ext_order = list(EXTENSIONS)
    ext_types: dict[str, list[str]] = defaultdict(list)
    for ext, type_ in rows:
        ext_types[ext].append(type_)
    body = []
    for ext in ext_order:
        types = sorted(
            set(ext_types.get(ext, [])),
            key=lambda t: TYPE_ORDER.index(t) if t in TYPE_ORDER else 99,
        )
        if not types:
            continue
        for idx, type_ in enumerate(types):
            row = rows[(ext, type_)]
            cells = "".join(
                f"<td class='num'>{_pct(row['operations'][stage], row['runs'])}</td>"
                for stage in EVICTION_STAGES
            )
            ext_cell = (
                f"<td rowspan='{len(types)}'><strong>{_esc(ext)}</strong><br>"
                f"<span class='muted'>{_esc(EXTENSIONS[ext].name)}</span><br>"
                f"<span class='pill'>{row['runs']} at-rest run(s)</span></td>"
                if idx == 0
                else ""
            )
            body.append(
                f"<tr>{ext_cell}<td>{_esc(row['type_label'])}</td>{cells}"
                f"<td class='num'>{_pct(row['survived'], row['runs'])}</td>"
                f"<td>{_badge(row['max_confidence'])}</td></tr>"
            )
    head = "".join(
        f"<th>{EVICTION_STAGE_LABEL[s]}</th>" for s in EVICTION_STAGES
    )
    return (
        "<p class='muted'>Denominator: runs in which at least one strong artifact of the class was "
        "present after restart (S6). Operations are applied cumulatively in this order. A cell is "
        "the share of at-rest runs in which that operation was the first one after which the class "
        "was absent.</p>"
        "<div class='scroll'><table class='matrix'><thead><tr><th>Extension</th><th>Artifact class</th>"
        f"{head}<th>Survived all</th><th>Best evidence</th></tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def _render_eviction_combined(eviction_data: dict[str, Any]) -> str:
    combined = eviction_data["combined"]
    if not combined:
        return "<p class='muted'>No combined eviction data.</p>"
    body = []
    for row in sorted(
        combined,
        key=lambda r: TYPE_ORDER.index(r["type"]) if r["type"] in TYPE_ORDER else 99,
    ):
        cells = "".join(
            f"<td class='num'>{_pct(row['operations'][stage], row['runs'])}</td>"
            for stage in EVICTION_STAGES
        )
        body.append(
            f"<tr><td><strong>{_esc(row['type_label'])}</strong></td>{cells}"
            f"<td class='num'>{_pct(row['survived'], row['runs'])}</td>"
            f"<td>{_badge(row['max_confidence'])}</td></tr>"
        )
    head = "".join(
        f"<th>{EVICTION_STAGE_LABEL[s]}</th>" for s in EVICTION_STAGES
    )
    return (
        "<div class='scroll'><table class='matrix'><thead><tr><th>Artifact class</th>"
        f"{head}<th>Survived all</th><th>Best evidence</th></tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def _render_attribution(evaluation: dict[str, Any]) -> str:
    attribution = evaluation.get("attribution") or {}
    runs = attribution.get("runs") or []
    if not runs:
        return (
            "<p class='muted'>No dual-extension runs in this batch. Run "
            "<code>vestige pair --pair a_dom+e_combined --repeats 3</code> "
            "to measure writer attribution under two simultaneous canaries.</p>"
        )
    rows = []
    for item in runs:
        by_ext = ", ".join(
            f"{_esc(ext)}={count}" for ext, count in sorted(item["by_extension"].items())
        ) or "-"
        rows.append(
            f"<tr><td>{_esc(item['run_label'])}</td>"
            f"<td>{_esc(' + '.join(item['extensions']))}</td>"
            f"<td class='num'>{item['strong_tracks']}</td>"
            f"<td class='num'>{item['unique_canary']}</td>"
            f"<td class='num'>{item['possible_tracks']}</td>"
            f"<td class='num'>{item['shared_class_tracks']}</td>"
            f"<td class='num'>{item['oracle_supported']}</td>"
            f"<td class='mono'>{by_ext}</td></tr>"
        )
    purity = attribution.get("purity")
    purity_text = "n/a" if purity is None else f"{purity:.0%}"
    return (
        f"<p>Each writer receives a different page-derived canary. A residual track is assigned "
        f"only when exactly one active writer's canary appears in it. Across "
        f"<strong>{attribution.get('dual_runs', 0)} dual-extension run(s)</strong>, "
        f"<strong>{attribution.get('unique_canary', 0)} / {attribution.get('strong_tracks', 0)}</strong> "
        f"strong tracks have a unique writer ({purity_text}); "
        f"<strong>{attribution.get('shared_class_tracks', 0)}</strong> belong to artifact classes "
        f"claimed by both writers, which a class-only rule could not separate.</p>"
        "<div class='scroll'><table><thead><tr><th>Run</th><th>Writers</th>"
        "<th>Strong tracks</th><th>Unique canary</th><th>Possible</th>"
        "<th>Shared-class tracks</th><th>Oracle-supported</th><th>By writer</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _render_runs(classifications: list[dict[str, Any]]) -> str:
    rows = []
    for run in classifications:
        status = run.get("status", "ok")
        if status != "ok":
            rows.append(
                f"<tr><td>{_esc(run['extension'])}</td><td>{_esc(run['run_label'])}</td>"
                f"<td class='fail'>failed</td><td colspan='4'>{_esc('; '.join(run.get('errors') or []))}</td></tr>"
            )
            continue
        extensions = run.get("extensions") or [run["extension"]]
        dual = len(extensions) > 1
        expected = ", ".join(
            sorted(
                {
                    (
                        f"{ext}:{type_}"
                        if dual
                        else type_
                    )
                    for ext in extensions
                    for type_ in (
                        EXTENSIONS[ext].expected if ext in EXTENSIONS else ()
                    )
                }
            )
        ) or "-"
        detected = sorted(
            {
                (
                    f"{t.get('attributed_extension')}:{t['type']}"
                    if dual
                    else t["type"]
                )
                for t in run["tracks"]
                if t["is_residual"] and t["confidence"] in ("confirmed", "probable")
            }
        )
        has_live_orphan = any(
            bool(info.get("alive_after_uninstall"))
            for info in (run.get("liveness") or {}).values()
        )
        tag = "<span class='ok'>live orphan</span>" if has_live_orphan else "<span class='muted'>no live heartbeat</span>"
        writer_note = (
            f"<br><span class='muted'>writers: {_esc(' + '.join(extensions))}</span>"
            if dual
            else ""
        )
        rows.append(
            f"<tr><td>{_esc(run['extension'])}{writer_note}</td><td>{_esc(run['run_label'])}</td>"
            f"<td class='ok'>ok</td><td>{_esc(expected)}</td>"
            f"<td>{_esc(', '.join(detected) or '-')}</td>"
            f"<td>{run.get('oracle_event_count', 0)}</td><td>{tag}</td></tr>"
        )
    return (
        "<table><thead><tr><th>Extension</th><th>Run</th><th>Status</th><th>Expected classes</th>"
        "<th>Strong detected</th><th>Oracle events</th><th>Orphan probe</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _render_ledger(classifications: list[dict[str, Any]], limit: int = 160) -> str:
    entries = []
    for run in classifications:
        if run.get("status") != "ok":
            continue
        for track in run["tracks"]:
            if track["first_seen"] == "S0" or not track["is_residual"]:
                continue
            entries.append((run, track))
    entries.sort(
        key=lambda item: (
            list(EXTENSIONS).index(item[0]["extension"]) if item[0]["extension"] in EXTENSIONS else 99,
            TYPE_ORDER.index(item[1]["type"]) if item[1]["type"] in TYPE_ORDER else 99,
            item[1]["key"],
        )
    )
    if not entries:
        return "<p class='muted'>No post-removal artifacts were observed.</p>"
    rows = []
    for run, track in entries[:limit]:
        stages = ",".join(track["stages"])
        evidence = ", ".join(track["evidence"]) or "-"
        writer = track.get("attributed_extension") or "-"
        eviction = track.get("eviction_label") or "-"
        rows.append(
            f"<tr><td>{_badge(track['confidence'])}</td><td>{_esc(writer)}</td>"
            f"<td>{_esc(track['type_label'])}</td>"
            f"<td class='mono'>{_esc(track['container'])}<br>{_esc(track['key'])}</td>"
            f"<td>{_esc(stages)}</td><td>{_esc(track['persistence_class'])}</td>"
            f"<td>{_esc(eviction)}</td>"
            f"<td>{_esc(evidence)}</td><td class='mono preview'>{_esc(track['value_previews'].get(track['last_seen'], ''))}</td></tr>"
        )
    more = ""
    if len(entries) > limit:
        more = f"<p class='muted'>Showing {limit} of {len(entries)} entries. Full data in classification JSON files.</p>"
    return (
        "<div class='scroll'><table class='ledger'><thead><tr><th>Confidence</th><th>Writer</th><th>Class</th>"
        "<th>Container / key</th><th>Stages</th><th>Persistence</th><th>Evicted at</th>"
        "<th>Evidence</th><th>Last preview</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>{more}"
    )


def _render_oracle(classifications: list[dict[str, Any]]) -> str:
    rows = []
    for run in classifications:
        if run.get("status") != "ok":
            continue
        counts = defaultdict(int)
        for event in run.get("oracle_events", []):
            counts[event.get("artifact_class") or "unknown"] += 1
        text = ", ".join(f"{_esc(k)}={v}" for k, v in sorted(counts.items())) or "none"
        rows.append(f"<tr><td>{_esc(run['run_label'])}</td><td>{text}</td></tr>")
    return (
        "<table><thead><tr><th>Run</th><th>Oracle classes received</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _render_controls(evaluation: dict[str, Any], classifications: list[dict[str, Any]]) -> str:
    control_runs = [r for r in classifications if r["extension"] == "control" and r.get("status") == "ok"]
    strong = evaluation.get("control_strong_false_positives", 0)
    if not control_runs:
        return "<p class='muted'>No successful control run in this batch.</p>"
    details = evaluation.get("control_false_positive_details") or []
    if strong:
        body = "".join(
            f"<li><b>{_esc(t['type'])}</b> {_esc(t['container'])} / {_esc(t['key'])} "
            f"({_esc(t['confidence'])})</li>"
            for t in details
        )
        return (
            f"<p class='fail'><strong>{strong} strong false positive(s)</strong> were found in control runs.</p>"
            f"<ul>{body}</ul>"
        )
    return (
        f"<p class='ok'><strong>0 strong false positives</strong> across {len(control_runs)} control run(s). "
        "Site-native baseline state remained unattributed.</p>"
    )


def build_report(batch: str | Path = "latest", *, min_confidence: str = "probable") -> dict[str, Any]:
    data = load_batch(batch)
    path: Path = data["path"]
    report_dir = path / "report"
    report_dir.mkdir(parents=True, exist_ok=True)
    classifications = data["classifications"]
    matrix_data = matrix(classifications, min_confidence=min_confidence)
    eviction_data = eviction_matrix(classifications, min_confidence=min_confidence)
    evaluation = evaluate(classifications)
    batch_meta = data["meta"]

    summary = {
        "batch_id": data["batch_id"],
        "batch_path": str(path),
        "meta": batch_meta,
        "matrix": matrix_data,
        "eviction_matrix": eviction_data,
        "evaluation": evaluation,
        "attribution": evaluation.get("attribution"),
        "novelty": {
            "claim": "Canary-attributed, recovery-stage differential measurement of post-uninstall "
            "extension residual state, plus a selective-eviction ladder, live-orphan probe and "
            "dual-extension writer attribution.",
            "not_claimed": "The existence of residual state (Chromium documents it), malware intent, "
            "or independence of the cumulative eviction operations.",
            "mechanism": "Page-derived per-writer canaries + namespaced page-origin writes + control "
            "runs + S3-S7 recovery ladder with cumulative S7a-S7d selective operations + "
            "oracle-separated attribution + dual-extension collision runs.",
        },
    }
    (report_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (report_dir / "matrix.json").write_text(json.dumps(matrix_data, indent=2, ensure_ascii=False), encoding="utf-8")
    (report_dir / "eviction_matrix.json").write_text(
        json.dumps(eviction_data, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (report_dir / "attribution.json").write_text(
        json.dumps(evaluation.get("attribution") or {}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    with (report_dir / "matrix.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["extension", "artifact_class", "runs", *POST_REMOVAL_STAGES, "best_confidence"])
        for row in matrix_data["rows"]:
            writer.writerow(
                [
                    row["extension"],
                    row["type"],
                    row["runs"],
                    *[row["stages"][s] for s in POST_REMOVAL_STAGES],
                    row["max_confidence"],
                ]
            )

    with (report_dir / "eviction.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["extension", "artifact_class", "at_rest_runs", *EVICTION_STAGES, "survived_all", "best_confidence"]
        )
        for row in eviction_data["rows"]:
            writer.writerow(
                [
                    row["extension"],
                    row["type"],
                    row["runs"],
                    *[row["operations"][s] for s in EVICTION_STAGES],
                    row["survived"],
                    row["max_confidence"],
                ]
            )

    ev = evaluation
    metrics = ev["class_detection"]
    live_count = ev["live_orphan_run_count"]
    control_fp = ev["control_strong_false_positives"]
    runs_ok = ev["runs"]
    runs_failed = ev["runs_failed"]
    repo = ev.get("reproducibility_jaccard")
    repo_text = "n/a (single repeat)" if repo is None else f"{repo:.2f}"
    attribution = ev.get("attribution") or {}
    dual_runs = attribution.get("dual_runs", 0)
    dual_strong = attribution.get("strong_tracks", 0)
    dual_unique = attribution.get("unique_canary", 0)
    dual_shared = attribution.get("shared_class_tracks", 0)
    dual_purity = attribution.get("purity")
    dual_purity_text = "n/a" if dual_purity is None else f"{dual_purity:.2%}"
    generated = batch_meta.get("finished_at") or batch_meta.get("started_at") or ""

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vestige report - {_esc(data["batch_id"])}</title>
<style>
  :root {{ --ink:#17202a; --muted:#64748b; --line:#d9e2ec; --blue:#1769aa; --green:#0f7b4f; --red:#b42318; --amber:#9a6700; }}
  * {{ box-sizing:border-box; }}
  body {{ font: 15px/1.55 system-ui, -apple-system, Segoe UI, sans-serif; color:var(--ink); max-width:1300px; margin:2.5rem auto; padding:0 1.25rem 4rem; }}
  h1 {{ font-size:2rem; margin-bottom:.25rem; letter-spacing:-.02em; }}
  h2 {{ margin-top:2.4rem; padding-bottom:.4rem; border-bottom:2px solid var(--line); font-size:1.35rem; }}
  h3 {{ margin-top:1.5rem; font-size:1.05rem; }}
  .muted {{ color:var(--muted); }}
  .mono, code {{ font-family: ui-monospace, Consolas, monospace; font-size:.88em; }}
  .hero {{ background:linear-gradient(135deg,#082f49,#0b4f6c); color:white; border-radius:.8rem; padding:1.4rem 1.6rem; margin-bottom:1.2rem; }}
  .hero h1 {{ color:white; }} .hero .muted {{ color:#cfe8f7; }}
  .claim {{ border-left:4px solid #7dd3fc; padding:.6rem 1rem; background:#0b3a50; border-radius:.3rem; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(160px,1fr)); gap:.8rem; margin:1rem 0 1.4rem; }}
  .card {{ border:1px solid var(--line); border-radius:.6rem; padding:.8rem 1rem; background:#fbfdff; }}
  .card .n {{ font-size:1.55rem; font-weight:700; letter-spacing:-.02em; }}
  .card .l {{ color:var(--muted); font-size:.82rem; text-transform:uppercase; letter-spacing:.05em; }}
  table {{ border-collapse:collapse; width:100%; margin:.7rem 0 1.2rem; font-size:.9rem; }}
  .scroll {{ overflow-x:auto; max-width:100%; }}
  th,td {{ border:1px solid var(--line); padding:.45rem .55rem; text-align:left; vertical-align:top; }}
  th {{ background:#f2f6fa; font-size:.8rem; text-transform:uppercase; letter-spacing:.04em; }}
  td.num {{ text-align:center; white-space:nowrap; }}
  td.empty {{ color:var(--muted); text-align:center; font-style:italic; }}
  tr:nth-child(even) td {{ background:#fcfdff; }}
  .badge {{ display:inline-block; border-radius:1rem; padding:.08rem .5rem; font-size:.74rem; font-weight:700; white-space:nowrap; }}
  .badge.confirmed {{ background:#d1fae5; color:#065f46; }} .badge.probable {{ background:#dbeafe; color:#1e40af; }}
  .badge.possible {{ background:#fef3c7; color:#92400e; }} .badge.unattributed {{ background:#f1f5f9; color:#475569; }}
  .pill {{ display:inline-block; background:#eef2f7; color:#475569; border-radius:1rem; padding:.05rem .45rem; font-size:.72rem; margin-top:.2rem; }}
  .ok {{ color:var(--green); font-weight:600; }} .fail {{ color:var(--red); font-weight:600; }} .warn {{ color:var(--amber); font-weight:600; }}
  .preview {{ max-width:360px; white-space:normal; overflow-wrap:anywhere; }}
  .note {{ background:#f8fafc; border:1px solid var(--line); border-radius:.5rem; padding:.8rem 1rem; }}
  footer {{ margin-top:3rem; padding-top:1rem; border-top:1px solid var(--line); color:var(--muted); font-size:.85rem; }}
</style>
</head>
<body>
<div class="hero">
  <h1>Vestige</h1>
  <div>Canary-attributed measurement of post-uninstall browser-extension residual state</div>
  <p class="muted mono">batch {_esc(data["batch_id"])} &middot; {_esc(batch_meta.get("started_at", ""))} &middot; Chromium {_esc((classifications[0].get("browser_version") if classifications else "") or "Playwright Chromium")}</p>
  <div class="claim"><strong>Novel feature in this build:</strong> page-derived per-writer canary lineage, a selective-eviction ladder (S7a-S7d), dual-extension writer attribution, and a live-orphan execution probe, with oracle-separated confidence and control calibration.</div>
</div>

<p class="muted">Phenomenon disclaimer: Chromium already documents that injected scripts, modified cookies/cache and installed site service workers can persist. This project measures <em>which</em> artifacts survive <em>which</em> recovery operations, and with what attribution confidence.</p>

<div class="cards">
  <div class="card"><div class="n">{runs_ok}</div><div class="l">successful runs</div></div>
  <div class="card"><div class="n">{metrics["precision"]:.2f}</div><div class="l">class precision</div></div>
  <div class="card"><div class="n">{metrics["recall"]:.2f}</div><div class="l">class recall</div></div>
  <div class="card"><div class="n">{metrics["f1"]:.2f}</div><div class="l">F1</div></div>
  <div class="card"><div class="n">{ev["canary_coverage"]:.0%}</div><div class="l">canary coverage</div></div>
  <div class="card"><div class="n">{live_count}</div><div class="l">runs with live orphan</div></div>
  <div class="card"><div class="n">{control_fp}</div><div class="l">control false positives</div></div>
  <div class="card"><div class="n">{runs_failed}</div><div class="l">failed runs</div></div>
</div>

<h2>1. Recovery-stage persistence matrix</h2>
<p>Only extension-attributable artifacts with at least <strong>{_esc(min_confidence)}</strong> confidence are counted.
A cell is the fraction of successful runs for that extension where at least one artifact of the class survived the recovery stage.</p>
{_render_matrix(matrix_data)}
<h3>Combined view</h3>
{_render_combined(matrix_data)}

<h2>2. Minimal eviction ladder</h2>
<p>S7a-S7d are selective operations applied cumulatively before the final S7 all-data clear. The first operation after which a class disappears identifies the minimal recovery action that evicted it in this ordering. A class that survives S7 is marked clear-resistant.</p>
{_render_eviction(eviction_data)}
<h3>Combined eviction view</h3>
{_render_eviction_combined(eviction_data)}

<h2>3. Dual-extension attribution</h2>
<p>In a dual run both writers receive different page-derived canaries and run in the same profile. This tests whether residuals can be assigned to the correct writer rather than merely to the run.</p>
{_render_attribution(ev)}

<h2>4. Per-run results</h2>
<p>Expected classes are fixed by design and used only for evaluation. The storage collector sees snapshots and canaries without reading the oracle; oracle events are attached afterwards only for confidence support, not artifact discovery.</p>
{_render_runs(classifications)}

<h2>5. Artifact attribution ledger</h2>
<p>Each row is a post-removal artifact track. <b>Confirmed</b> requires namespace + run id + a unique active-writer canary + oracle agreement;
<b>Probable</b> requires namespace + run id + a unique active-writer canary; <b>Possible</b> has only one independent signal. Baseline artifacts first seen at S0 are excluded. The writer column comes from the unique canary match, not from the oracle.</p>
{_render_ledger(classifications)}

<h2>6. Live orphan probe</h2>
<p>At S3 the collector reads a page-world heartbeat, waits 1.15 seconds, and reads it again after the extension target is gone. A positive delta is executed residual code, not just stored data.</p>
"""
    live_rows = [
        f"<tr><td>{_esc(x['run_label'])}</td><td>{_esc(x['extension'])}</td>"
        f"<td class='mono'>{_esc(x['global'])}</td><td>{_esc(x['delta'])}</td></tr>"
        for x in ev["live_orphan_runs"]
    ]
    html_doc += (
        "<table><thead><tr><th>Run</th><th>Extension</th><th>Page-world state</th><th>Heartbeat delta after removal</th></tr></thead>"
        f"<tbody>{''.join(live_rows) or '<tr><td colspan=\"4\" class=\"muted\">No live heartbeat observed.</td></tr>'}</tbody></table>"
    )
    html_doc += f"""
<h2>7. Controls</h2>
{_render_controls(ev, classifications)}

<h2>8. Oracle ground truth</h2>
<p>The oracle is the extension's independent event stream to a local endpoint. It is used only for evaluation and confidence support, never by the detector's storage collector.</p>
{_render_oracle(classifications)}

<h2>9. Evaluation</h2>
<table>
<thead><tr><th>Metric</th><th>Value</th><th>Definition</th></tr></thead>
<tbody>
<tr><td>Class detection precision</td><td>{metrics["precision"]:.4f}</td><td>TP / (TP + FP) over artifact-class instances per extension-run</td></tr>
<tr><td>Class detection recall</td><td>{metrics["recall"]:.4f}</td><td>TP / (TP + FN) over expected artifact-class instances</td></tr>
<tr><td>F1</td><td>{metrics["f1"]:.4f}</td><td>Harmonic mean of precision and recall</td></tr>
<tr><td>Canary coverage of strong tracks</td><td>{ev["canary_coverage"]:.2%}</td><td>Strong residual tracks containing an active-writer canary</td></tr>
<tr><td>Oracle-supported strong tracks</td><td>{ev["oracle_supported_tracks"]} / {ev["strong_residual_tracks"]}</td><td>Strong residual tracks with an oracle event for their class</td></tr>
<tr><td>Repeat reproducibility (Jaccard)</td><td>{repo_text}</td><td>Mean pairwise overlap of detected class sets across repeats</td></tr>
<tr><td>Control strong false positives</td><td>{control_fp}</td><td>Strong residual tracks in no-write control runs</td></tr>
<tr><td>Live orphan runs</td><td>{live_count}</td><td>Runs with a positive page-world heartbeat after removal</td></tr>
<tr><td>Live heartbeat entries</td><td>{ev.get("live_orphan_heartbeat_count", live_count)}</td><td>Per-writer heartbeat deltas across those runs</td></tr>
<tr><td>Dual-extension runs</td><td>{dual_runs}</td><td>Runs with two simultaneous writers and distinct canaries</td></tr>
<tr><td>Dual strong tracks with unique writer</td><td>{dual_unique} / {dual_strong} ({dual_purity_text})</td><td>Strong tracks assigned to exactly one active writer's canary</td></tr>
<tr><td>Shared-class tracks</td><td>{dual_shared}</td><td>Dual-run tracks in classes claimed by both writers; class-only attribution cannot separate these</td></tr>
</tbody></table>

<h3>Per-extension metrics</h3>
<table><thead><tr><th>Extension</th><th>Runs</th><th>TP</th><th>FP</th><th>FN</th><th>Precision</th><th>Recall</th><th>F1</th></tr></thead><tbody>
"""
    for ext, row in ev["per_extension"].items():
        metrics_cell = (
            "n/a"
            if row["expected"] == 0 and row["tp"] + row["fp"] == 0
            else f"{row['precision']:.2f}"
        )
        recall_cell = "n/a" if row["expected"] == 0 else f"{row['recall']:.2f}"
        f1_cell = "n/a" if row["expected"] == 0 else f"{row['f1']:.2f}"
        html_doc += (
            f"<tr><td>{_esc(ext)}</td><td>{row['runs']}</td><td>{row['tp']}</td><td>{row['fp']}</td>"
            f"<td>{row['fn']}</td><td>{metrics_cell}</td><td>{recall_cell}</td><td>{f1_cell}</td></tr>"
        )
    html_doc += f"""
</tbody></table>

<h2>10. Interpretation and limits</h2>
<div class="note">
<p><strong>What this batch shows.</strong> The measured matrix is the contribution, not the mere existence of residual state.
The matrix separates volatile tab-scoped DOM/JS from origin storage, cookies, service-worker registrations and CacheStorage across reload, tab reopen, restart and site-data clear. The S7a-S7d ladder adds the minimal eviction ordering: cookies, storage, service-worker registration and CacheStorage are not equivalent recovery targets. Dual-extension runs test writer attribution with independent page-derived canaries.</p>
<p><strong>What it does not show.</strong> The test extensions are controlled and benign. The service worker is a site-served worker that the extension causes to be registered, not attacker-controlled worker code. Results are for Chromium and a synthetic origin; they do not generalize to arbitrary Chrome Web Store extensions. The canary proves controlled propagation, not malicious intent. The S7a-S7d operations were applied cumulatively in one fixed order, so the reported eviction stage is an ordered minimal stage, not an independence proof for each operation.</p>
<p><strong>Why the live orphan probe matters.</strong> A storage diff alone cannot demonstrate that removed extension code is still executing. The S3 heartbeat delta observes execution after the extension target is gone, while the S4 reload shows that the effect is tab-scoped.</p>
</div>

<footer>
<p>Generated by Vestige 0.1.0. Raw snapshots, classifications, oracle log and profile manifest are in the batch directory.
Downloads: <a href="summary.json">summary.json</a> &middot; <a href="matrix.json">matrix.json</a> &middot; <a href="matrix.csv">matrix.csv</a> &middot; <a href="eviction_matrix.json">eviction_matrix.json</a> &middot; <a href="eviction.csv">eviction.csv</a> &middot; <a href="attribution.json">attribution.json</a>.</p>
<p>Report generated {_esc(generated)}. This report is evidence about a controlled testbed, not an accusation about any extension.</p>
</footer>
</body></html>
"""
    (report_dir / "report.html").write_text(html_doc, encoding="utf-8")
    return {"report_dir": str(report_dir), "html": str(report_dir / "report.html"), "summary": summary}


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Render a Vestige batch report")
    parser.add_argument("--batch", default="latest")
    args = parser.parse_args()
    result = build_report(args.batch)
    print(result["html"])
