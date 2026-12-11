# Vestige

**Canary-attributed measurement of post-uninstall browser-extension residual state.**

Vestige is a controlled testbed for a narrow forensic question:

> After a Chromium MV3 extension is removed, which extension-originated artifacts survive which recovery operations?

Chromium already documents that extension changes to a loaded site can persist after removal. Vestige does **not** claim to discover that phenomenon. It makes it measurable.

The build includes a working measurement feature that is not just a storage snapshot:

- **Page-derived, per-writer canary lineage.** The synthetic page exposes one random canary per active extension. Controlled extensions copy only their own canary into namespaced page-origin containers. The page itself never writes it to mutable storage. Attribution therefore does not depend on trusting an extension's self-report.
- **Recovery-stage differential matrix.** Each run passes through `S0` baseline, `S1` installed, `S2` triggered, `S3` removed/live tab, `S4` reload, `S5` tab reopen, `S6` browser restart, selective operations `S7a`-`S7d`, and `S7` all-site-data clear + reload.
- **Selective eviction ladder.** `S7a` clears cookies only; `S7b` clears localStorage + IndexedDB; `S7c` unregisters service workers; `S7d` clears CacheStorage only. Applied cumulatively in this fixed order, this identifies the first operation after which each artifact class disappears, instead of treating "clear everything" as one undifferentiated stage.
- **Dual-extension writer attribution.** Two controlled extensions run in the same profile with independent page-derived canaries. A residual track is assigned only when exactly one active writer's canary appears, which separates writers even when they claim the same artifact class.
- **Live-orphan probe.** At `S3` the collector reads a page-world heartbeat, waits 1.15 seconds after the extension target is gone, reads it again, and records the delta. A positive delta is residual execution, not just data at rest.
- **Oracle-separated attribution.** Extension-emitted oracle events are never read by the storage collector. They are attached only after snapshots are frozen, for confidence support and evaluation; they are not used to discover artifacts.
- **Control calibration.** A no-write control extension with the same permissions and oracle path measures false positives.
- **Confidence tiers.** Confirmed requires namespace + run id + canary + oracle agreement; probable requires namespace + run id + canary; possible has only one signal.

## What was actually verified

The harness was exercised on Chrome for Testing 160.0.8195.19 / Playwright Chromium 1.66:

- `Extensions.loadUnpacked` installed each extension at runtime.
- `Extensions.uninstall({id})` removed it cleanly with no confirmation dialog and left the tab open.
- **18/18 runs** completed across 6 extensions x 3 repeats in the canonical batch.
- The central measured result: DOM/injected-script state died at reload; localStorage, IndexedDB, cookies, service-worker registration and CacheStorage survived reload, tab reopen and browser restart; all extension residuals were gone after the final site-data clear + reload.
- The eviction ladder separated the cleanup operations: cookies fell at `S7a`, localStorage/IndexedDB at `S7b`, the service-worker registration at `S7c`, and CacheStorage still survived the unregister and only fell at `S7d`.
- The live-orphan probe observed A at +4/+5/+5 ticks and E at +4/+5/+4 ticks after removal. Both stopped at reload.
- Class detection was 45/45 expected classes with 0 false positives, 0 control false positives, 66/66 canary-attributed strong tracks, 60/66 oracle-supported strong tracks, and repeat Jaccard **1.00**.
- In a dual-attribution batch (`20261211-135312`, 2 overlapping-class pairs x 3 repeats), 81/81 strong tracks were assigned to exactly one writer (purity 1.00); 36 of them were in classes claimed by both writers, where class-only attribution is ambiguous.

The measured matrix is documented in [`docs/RESULTS.md`](docs/RESULTS.md). The canonical raw batch is `data/batches/20261211-134633/` and the dual batch is `data/batches/20261211-135312/`; open `report/report.html` in either for the evidence ledger.

The repository's `data/` directory is intentionally ignored; each batch contains its own raw evidence.

## Hosted reports

- Landing page: <https://ryxonix.github.io/vestige/>
- Canonical batch report: <https://ryxonix.github.io/vestige/reports/canonical/report.html>
- Dual-attribution report: <https://ryxonix.github.io/vestige/reports/dual/report.html>

The static site is served from `docs/` on `main`. Raw batch data stays under
`data/` and is not committed; the report files and their JSON/CSV evidence are
copied into `docs/reports/`.

## Quick start

```powershell
cd F:\vestige
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m vestige doctor
.\.venv\Scripts\python.exe -m vestige spike
.\.venv\Scripts\python.exe -m vestige run --repeats 3
.\.venv\Scripts\python.exe -m vestige pair --pair a_dom+e_combined --pair b_storage+e_combined --repeats 3
```

The full run takes several minutes because every extension gets two fresh browser launches (S0-S5 and S6-S7). Use `--repeats 3` for the canonical reproducibility batch. The report is written to:

```text
data/batches/<batch-id>/report/report.html
```

Useful commands:

```powershell
python -m vestige list
python -m vestige run --extensions a_dom,b_storage --repeats 3
python -m vestige pair --pair a_dom+e_combined --repeats 3
python -m vestige report --batch latest
python -m vestige status --batch latest
python -m vestige run --headed --extensions e_combined
```

## Recovery stages

| Stage | Operation | Question |
|---|---|---|
| S0 | Fresh profile, no extension, load site | What is site-native baseline state? |
| S1 | Install extension, load site, idle | Did installation alone change anything? |
| S2 | Trigger controlled behavior | What did the extension write or inject? |
| S3 | Remove extension, same tab open | What survives immediately, and is code still running? |
| S4 | Reload page | Which effects are tab-scoped versus origin-scoped? |
| S5 | Close and reopen tab | Does the artifact survive tab lifetime? |
| S6 | Close and relaunch browser | Does it persist to disk? |
| S7a | Clear cookies only, reload | Do cookies outlive all other recovery operations? |
| S7b | Clear localStorage + IndexedDB, reload | What does clearing web storage remove? |
| S7c | Unregister service workers, reload | Does unregistering leave the cached payload behind? |
| S7d | Clear CacheStorage only, reload | Is CacheStorage independent of the worker registration? |
| S7 | Clear all remaining site data, reload | Does a standard cleanup operation remove whatever remains? |

## Controlled extensions

| Extension | Residual mechanisms |
|---|---|
| `a_dom` | DOM marker, page-world heartbeat, live orphan |
| `b_storage` | `localStorage`, IndexedDB |
| `c_cookie` | Script cookie, HttpOnly cookie via `chrome.cookies` |
| `d_sw` | Site-served service worker registration, CacheStorage |
| `e_combined` | A + B + C + D |
| `control` | Same permissions/oracle path, no persistent writes |

## Canary record format

Each active extension receives a different random `run_id`-scoped canary from
the synthetic page's canary map. A single-extension run has one canary; a dual
run has two. Extension A marker example:

```json
{
  "type": "dom_node",
  "origin": "http://127.0.0.1:8765",
  "container": "div",
  "key": "#vstg-a-marker",
  "value_preview": "{\"attrs\":{\"data-canary\":\"VSTG-A-...\",\"data-run-id\":\"...\"}}",
  "metadata": {"selector": "#vstg-a-marker"},
  "value_hash": "sha256:..."
}
```

The classifier checks each active writer's canary and the shared run id in the
artifact blob. Baseline artifacts first seen at `S0` are always marked
`unattributed`. The matrix counts at most one hit per artifact class, per
writer, per run, per stage. In a dual run, a track with no canary or more than
one active canary is not assigned to a writer and cannot enter the strong
matrix.

## Repository layout

```text
vestige/
  vestige/
    browser.py      runtime extension install/removal, recovery operations
    collectors.py   live browser + profile manifest collectors
    diff.py         artifact tracks, confidence, persistence + eviction matrices
    evaluate.py     class detection, control calibration, attribution metrics
    report.py       static HTML, JSON and CSV report
    runner.py       S0-S7 orchestration and dual-extension runs
    site.py         synthetic site and oracle endpoint
  extensions/       five test extensions + no-write control
  tests/            classifier, persistence and site tests
  scripts/          demo launcher and diagnostic helpers
  docs/             protocol, threat model, novelty position, measured results
  docs/reports/     static copies of the measured HTML reports and evidence
  docs/index.html   GitHub Pages landing page
```

## Technical notes

- Playwright disables extensions by default. The launcher passes `ignore_default_args=["--disable-extensions"]`; without that, `Extensions.loadUnpacked` installs the extension but its content scripts never run.
- Extensions are installed **after** browser launch with CDP `Extensions.loadUnpacked`, not with `--load-extension`. On Chrome 160, `Extensions.uninstall` rejects a command-line extension as "not an unpacked extension".
- `Extensions.loadUnpacked` requires `--enable-unsafe-extension-debugging` and a pipe-based DevTools connection. Playwright uses a pipe.
- Service workers require a secure context; `http://127.0.0.1` is treated as potentially trustworthy.
- The test service worker is **site-served**. Chromium MV3 cannot fabricate an arbitrary worker script the way Firefox's old API could; the residual being measured is the registration and its CacheStorage. This limitation is explicit in the report.

## Scope and ethics

- Chromium only; controlled extensions; synthetic local origin.
- No real credentials, personal data, production sites, or remote exfiltration.
- No malware or malicious-intent classification.
- Results do not generalize to arbitrary Chrome Web Store extensions.
- The canary proves controlled propagation, not intent.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest
```

The unit tests cover confidence tiers, baseline exclusion, persistence classes, selective eviction ordering, per-run matrix counting, dual-extension canary attribution, and the synthetic site/oracle endpoint.
