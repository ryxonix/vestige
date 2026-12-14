# Vestige — project report

**A local evidence workbench for browser-extension behavior, residue, and eviction.**

Version 0.2.0 · 12 December 2026 · [github.com/ryxonix/vestige](https://github.com/ryxonix/vestige)

---

## Abstract

Vestige scans a browser extension in a disposable Chromium profile, records what the extension does while it is installed, removes it through the browser, and then measures what remains. It tracks each captured object across a stage ladder: reloads, tab restarts, and browser restarts in the controlled testbed; uninstall and selective cleanup in real scans. The output is an evidence ledger: an artifact list with origin, first-seen stage, last-seen stage, eviction stage, provenance trail, and confidence.

The application is installable from GitHub, runs locally, never opens the user's daily browser profile, and never forwards extension traffic to the public internet. It accepts an unpacked folder, a CRX, a ZIP/XPI, or a Chrome Web Store ID or URL.

Vestige also retains the controlled canary testbed that calibrated the method. That testbed establishes the measurement claim; real scans apply the same ledger without requiring extension cooperation.

**What is new here is not the existence of post-uninstall residue.** Chromium's own extension security documentation describes it. The contribution is a reproducible way to attribute, stage, and evict it per artifact, with explicit coverage and confidence.

---

## 1. The question

> After a Chromium MV3 extension is removed, which extension-originated artifacts survive which recovery operations — and which cleanup operation actually removes each one?

A binary answer ("it left data behind") is not useful for a user, an auditor, or an extension developer. The useful object is a table:

- what was written;
- where it lives;
- who wrote it;
- whether it survived removal;
- which operation removed it;
- how much of the claimed behavior was actually observed.

Vestige is built around that table.

## 2. What the application does

### 2.1 Intake

| Source | Handling |
|---|---|
| Unpacked folder | Copied into the case file; `manifest.json` parsed. |
| `.crx` | CRX2/CRX3 header parsed; extension ID derived from the signed key or embedded CRX ID; ZIP payload extracted. |
| `.zip`, `.xpi` | Safely extracted with path-traversal rejection; manifest root located. |
| Chrome Web Store ID or URL | Downloaded through the official `clients2.google.com/service/update2/crx` endpoint. |

Manifest strings with `__MSG_key__` placeholders are resolved from `_locales/<default_locale>/messages.json`. The case file stores a SHA-256 tree hash, declared permissions, host permissions, content-script matches, background worker, popup, options page, and factual capability labels. A missing manifest key is recorded as a warning rather than silently invented.

### 2.2 Scan

Each scan uses a new profile under the case directory. The pipeline has ten visible stages:

```text
prepare → launch → baseline → install → trigger → uninstall
        → residue → evict → disk → report
```

1. **Prepare** copies the extension into the case and derives its identity.
2. **Launch** starts the chosen Chromium binary with a fresh profile and the loopback safety boundary.
3. **Baseline** visits the generated pages before installation and records site-native state.
4. **Install** loads the unpacked extension through CDP `Extensions.loadUnpacked` and waits for its worker.
5. **Trigger** visits pages synthesized from the extension's declared match patterns, appends `run_id` plus a canary query parameter, clicks the page's hidden trigger, and captures requests, DOM mutations, storage writes, screenshots, cookies, and page state.
6. **Uninstall** removes the extension through CDP `Extensions.uninstall`.
7. **Residue** re-reads the same pages without the extension.
8. **Evict** applies `S7a` cookies only, `S7b` localStorage + IndexedDB, `S7c` service-worker unregister, `S7d` CacheStorage only, and finally `S7` all site data; each is followed by a fresh read.
9. **Disk** reads a file-presence manifest of the disposable profile: extension directory, Local/Sync Extension Settings, and Preferences references.
10. **Report** freezes the ledger and writes HTML, JSON, CSV-adjacent evidence, screenshots, and a downloadable ZIP.

### 2.3 Evidence ledger

Every artifact has a stable ID composed of type, origin, container, and key. The ledger records:

- `status`: `persistent`, `residual`, `evicted`, `observed`, or `reference`;
- `confidence`: `observed` for direct capture, or a controlled-run tier when canaries are present;
- `first_seen`, `last_seen`, and `evicted_at`;
- a value hash and a bounded, redacted preview;
- metadata specific to the type;
- a survival trail across stages.

Artifacts first observed at baseline are excluded from residual counts. Profile-file hits are marked `reference` and excluded from residual totals; `summary.disk_references` tracks them separately. The real scanner never claims a causal eviction: `evicted_at` means "the first operation after which this object was no longer observed in this fixed order."

### 2.4 Interface

Five routes:

| Route | Purpose |
|---|---|
| Overview | Engine state, aggregate counts, recent cases, entry point. |
| New scan | Intake, manifest dossier, browser choice, capture options, safety boundary. |
| Archive | Every case with status, residue, persistence, network attempts, duration. |
| Case file | Live pipeline, evidence reading, eviction ladder, artifacts, network, storage writes, page changes, disk, screens, run log. |
| Settings | Browser engines, data root, retention, export, build information. |

The case page streams events while a scan runs. An artifact opens a drawer with its interpretation, survival trail, provenance, value hash, preview, and raw metadata. The report, JSON export, and evidence ZIP are one click away.

![Case file after uninstall](assets/case-file.jpg)

*The case file after a complete scan: ten pipeline stages, residual totals, the evidence reading, and coverage.*

![Artifact ledger](assets/evidence-artifacts.jpg)

*The artifact ledger after uninstall. Status and type filters sit above origins, first-seen stages, eviction stages, first-absence markers, and survival trails.*

![Artifact provenance drawer](assets/artifact-drawer.jpg)

*An artifact drawer: interpretation, survival trail, origin, container, hash, preview, and metadata.*

## 3. Novel contribution

### 3.1 The provenance ledger

Vestige's defensible novelty is the **provenance ledger**: it joins four normally separate views into one artifact record.

1. **Behavior**: which request, mutation, storage write, or worker event produced the object.
2. **Origin**: the page origin, cookie domain, profile path, or extension identity that owns it.
3. **Survival**: the first and last recovery stage in which the object was observed.
4. **Eviction**: the first operation in the fixed ladder after which it was absent.

This is paired with **coverage** (what the scan actually exercised) and **confidence** (how directly the artifact was observed). A low-coverage scan cannot masquerade as a clean result: the case page says what was not observed and why.

The controlled testbed adds a stronger attribution layer when calibration extensions are used:

- a random page-derived canary per active writer;
- a shared `run_id` in the value;
- namespace checks;
- an independent oracle stream never read by the storage collector;
- a no-write control with the same permissions;
- dual-writer runs where overlapping artifact classes are resolved by canary, not by class guesswork.

Real scans do not require canaries. They record direct observations with `confidence: observed` and expose the limits of that observation.

### 3.2 The eviction ladder

Most tools treat "clear site data" as one operation. Vestige applies four narrower operations in a fixed cumulative order before the final clear:

```text
S7a  cookies only
S7b  localStorage + IndexedDB
S7c  service-worker unregister
S7d  CacheStorage only
S7   all remaining site data
```

The measured controlled result is the ordering: cookies fall at `S7a`, web storage at `S7b`, the worker registration at `S7c`, and CacheStorage survives the unregister until `S7d`. That last separation is the substantive finding: unregistering a worker does not remove its cache.

The ladder is a minimal ordered stage, not an independence proof. An earlier operation can mask a later one's effect. The report says so next to the table.

### 3.3 Live orphan probe

At removal, the collector samples a page-world heartbeat, waits 1.15 seconds after the extension target is gone, and samples again. A positive delta demonstrates residual **execution** in the open tab, not merely stored data. In the canonical batch, both the DOM and combined extensions produced positive deltas in all three repeats; reload removed the heartbeat.

## 4. Architecture

```text
┌─────────────────────────────────────────────────────────────┐
│  Native window (pywebview)  or  any local browser           │
│  React + Vite UI · Evidence Ledger design system            │
└──────────────────────────────┬──────────────────────────────┘
                               │ HTTP /api
┌──────────────────────────────▼──────────────────────────────┐
│  FastAPI app (vestige/app/server.py)                        │
│  scans · inspect · events · reports · exports · SPA         │
└──────────────────────────────┬──────────────────────────────┘
                               │ in-process
┌──────────────────────────────▼──────────────────────────────┐
│  ScanManager / ScanStore (vestige/real/scanner.py)          │
│  one scan at a time · persisted scan.json · events.jsonl    │
└───────┬──────────────────────┬──────────────────────┬───────┘
        │                      │                      │
┌───────▼────────┐   ┌─────────▼────────┐   ┌─────────▼───────┐
│ acquire.py     │   │ triggers.py      │   │ browser.py      │
│ CRX/ZIP/CWS    │   │ HTTP + HTTPS     │   │ Playwright/CDP  │
│ manifest facts │   │ 127.0.0.1:80/443 │   │ Extensions.*    │
└────────────────┘   └──────────────────┘   └─────────────────┘
        │                      │                      │
        └──────────────────────┴──────────────────────┘
                               │
                  ┌────────────▼────────────┐
                  │ report.py · ledger      │
                  │ HTML + JSON + evidence  │
                  └─────────────────────────┘
```

### 4.1 Stack

| Layer | Choice | Reason |
|---|---|---|
| API | Python 3.11+, FastAPI, Uvicorn | Small local surface, typed payloads, easy packaging. |
| Automation | Playwright + CDP Extensions domain | Runtime install/uninstall without a command-line extension flag. |
| UI | React 19, Vite, TypeScript | Fast build; static output committed so users need no Node. |
| Native shell | pywebview | Same UI in a desktop window; browser fallback if unavailable. |
| Persistence | JSON case files + JSONL event stream | Inspectable, portable, no database service. |
| Reports | Server-rendered standalone HTML | Opens without the app and can be archived. |

### 4.2 Concurrency and state

One scan runs at a time because the trigger server binds `127.0.0.1:80` and `:443`. The manager owns a single-worker executor. The UI polls health, scan state, and the event stream. Scans are persisted atomically with a temporary file and replace. Events are append-only JSONL with a sequence number, so a reconnecting UI can ask for events after its last sequence.

If the app closes mid-scan, the next launch marks unfinished scans `interrupted` instead of pretending they completed.

### 4.3 Retention

A profile can be hundreds of megabytes. The disk manifest is read before cleanup, then the raw profile is deleted by default. The scan records:

```json
"retention": {
  "profile": "deleted",
  "at": "2026-12-12T01:21:16.983748+00:00",
  "path": "…/scan-…/profile"
}
```

`paths.profile` is removed so the UI cannot link to a deleted directory. `--keep-profile` retains the profile deliberately and marks it `retained`. Evidence ZIPs always exclude `profile/`.

## 5. Safety boundary

The extension must see its declared origins, but it must not reach the real internet.

- Chromium is launched with `--host-resolver-rules=MAP * 127.0.0.1`.
- The trigger server listens on local HTTP and HTTPS ports and serves generated pages.
- Every path is handled locally. The server logs requests; it does not proxy them.
- `--ignore-certificate-errors` and `--allow-insecure-localhost` allow the local TLS certificate.
- The profile is fresh, inside the case directory, and never the user's daily profile.
- The UI repeats the boundary in plain language: *behavior, not intent*; *synthetic, loopback-only*; *a scan is not a safety verdict*.

Residual risk is explicit: an extension can still attempt real network requests; the host resolver sends them to loopback, where they fail or hit the trigger server. A determined extension can detect the synthetic environment. Vestige measures observed behavior under these conditions, not a hidden capability.

## 6. Browser scope

| Browser | Status | Notes |
|---|---|---|
| Chrome, Chromium, Edge, Brave, Opera, Vivaldi | Supported | Detected from standard install paths; driven through Playwright/CDP. |
| Managed Chromium | Supported, recommended | Reproducible Playwright runtime; `vestige setup --install-chromium`. |
| Firefox | Detected, not shipped | Firefox uses a different extension protocol. The experimental adapter is not in 0.2.0, so the app does not offer it as a scan target. |
| Safari | Unsupported | No Safari extension scanning on Windows; not claimed. |

Chrome and the managed Playwright Chromium were exercised end to end. The other Chromium-family entries share the same CDP path but were not independently verified in this build.

## 7. Interface design

The visual system is called **Evidence Ledger**: warm paper, ink, rust accent, hairline rules, and dense monospaced evidence. It is deliberately closer to an audit file than a dashboard.

- **Type**: IBM Plex Sans for prose, IBM Plex Mono for identifiers, stages, and tables.
- **Color**: paper `#f3efe4`, ink `#15171c`, rust for residue and action, muted green/amber/blue for evidence states.
- **Structure**: numbered sections, rules instead of cards, tabular numerals, no gradients, glass, emoji, or decorative charts.
- **Motion**: 120–180 ms transitions; real press states; drawer and dialog entry; no looping animation.
- **Density**: the artifact ledger is a fixed-layout table with filter chips, counts, and a scroll region; the case rail shows the ten-stage pipeline at a glance.
- **Accessibility**: keyboard-activatable table rows, focus-visible outlines, Escape to close drawer/dialog, body scroll lock, semantic table headers, and a mobile navigation strip.

Screenshots of the final build are in `docs/assets/` and are embedded in the hosted report.

### 7.1 Screens

The hosted [screenshot gallery](https://ryxonix.github.io/vestige/#screens) contains all 29 captured states: overview, intake and manifest dossier, archive and search, settings and browser engines, case file and evidence reading, eviction ladder and method panel, artifact ledger and drawer, every evidence tab, screenshot preview, delete and cancel dialogs, live scan and capture, the standalone report, and mobile overview, case, and evidence.

![Overview](assets/overview.jpg)

*Overview: engine state, aggregate counts, recent cases, and the entry point to a new scan.*

![New scan](assets/new-scan.jpg)

*New scan: extension source, engine choice, manifest dossier, capture options, and the safety boundary.*

![Network evidence](assets/evidence-network.jpg)

*Network evidence: every loopback request with host, method, status, page, and capture stage.*

![Captured screens](assets/evidence-screens.jpg)

*Captured screens: before install and while the extension is active, linked to their origins and URLs.*

![Live capture](assets/live-scan.jpg)

*Live capture: the ten-stage pipeline streams while the browser runs, with elapsed time and an event log.*

![Standalone report](assets/case-report.jpg)

*Standalone HTML report: the same ledger, eviction table, coverage, and limitations without the app.*

![Mobile case file](assets/mobile-case.jpg)

*Mobile case file at 390 px: the pipeline, totals, evidence reading, and ledger remain readable in one column.*

## 8. Measured results

### 8.1 Controlled calibration

Canonical batch `20261211-134633`: six controlled extensions × three repeats, 18/18 runs, Chrome for Testing 160.0.8195.19.

| Metric | Result |
|---|---|
| Expected artifact classes detected | 45/45 |
| Class precision / recall / F1 | 1.00 / 1.00 / 1.00 |
| Strong residual tracks | 66 |
| Strong tracks with active-writer canary | 66/66 |
| Oracle-supported strong tracks | 60/66 |
| Control strong false positives | 0/3 runs |
| Repeat reproducibility (mean pairwise Jaccard) | 1.00 |
| Live-orphan runs | 6/18 |

Controlled eviction ordering:

| Class | Survived to | Evicted at | Operation |
|---|---|---|---|
| Cookie | S6 | S7a | cookies only |
| localStorage | S6 | S7b | localStorage + IndexedDB |
| IndexedDB | S6 | S7b | localStorage + IndexedDB |
| Service-worker registration | S6 | S7c | unregister |
| CacheStorage | S6 | S7d | CacheStorage only |
| All classes | — | S7 | all site data |

Dual-writer batch `20261211-135312`: 6/6 runs, 81/81 strong tracks assigned to exactly one writer, purity 1.00, 36 tracks in classes claimed by both writers resolved by canary, 54/54 expected writer-class instances, Jaccard 1.00.

Full tables and limitations: [`RESULTS.md`](RESULTS.md).

### 8.2 Real-extension scans

Representative scans of the combined calibration extension through the real pipeline:

| Scan | Pages | Requests | Mutations | Storage writes | Residual | Persistent | S7a | S7b | S7c | S7d |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `scan-20261211-234237` | 3 | 7 | 8 | 2 | 12 | 0 | 4 | 4 | 2 | 2 |
| `scan-20261212-064107` | 3 | 7 | 8 | 2 | 12 | 0 | 4 | 4 | 2 | 2 |
| `scan-20261212-065213` | 3 | 7 | 8 | 2 | 12 | 0 | 4 | 4 | 2 | 2 |

The real pipeline reproduced the controlled eviction ordering without canary cooperation. All residual objects were gone at `S7`; the disk manifest found one Preferences reference and no extension directory after uninstall. Integration runs also exposed an asynchronous service-worker registration race: page-level `getRegistrations()` could return an empty list while Chromium had already created an installing registration and its cache. The scanner now reads registrations from Chromium's CDP `ServiceWorker` domain, ignores versionless registration records that can appear when installation is interrupted, waits for activation and the install-time cache for the controlled injector, and revisits a marked page once when activation still fails. Those are capture guarantees, not a claim that every extension registers a worker.

### 8.3 What the numbers mean

These are measurements of controlled mechanism representatives and the same mechanisms running through the real intake/trigger/eviction pipeline. They are not a survey of the Chrome Web Store, not a risk score, and not proof that any particular extension is safe or unsafe. The control extension calibrates false positives in this testbed only.

## 9. Verification

### 9.1 Unit and API tests

`pytest` covers:

- CRX3 header proof selection and ID derivation;
- manifest localisation and unresolved-message warnings;
- ZIP path traversal rejection;
- match-pattern normalization, trigger deduplication, and bounded planning;
- API health, overview aggregation, scan CRUD, evidence ZIP profile exclusion, SPA fallback, inspect, and path traversal rejection;
- interrupted-scan recovery;
- CLI defaults, version, inspect, error codes, and scan argument bounds;
- the existing controlled classifier and report tests.

### 9.2 Browser integration

`tests/test_real_scan_integration.py` runs the real pipeline on Windows when `VESTIGE_INTEGRATION=1`:

```powershell
$env:VESTIGE_INTEGRATION = "1"
.\.venv\Scripts\python.exe -m pytest tests/test_real_scan_integration.py -q
```

It asserts completion, positive residue, zero persistence, worker start, deleted profile, report generation, active-stage cookie provenance, and the `S7a`/`S7b`/`S7c`/`S7d` eviction ordering.

### 9.3 UI exercise

A Playwright smoke pass loads all five routes, opens an artifact drawer, switches evidence tabs, checks mobile width for horizontal overflow, and runs the New scan flow from manifest inspection through completion. The pass reports console errors and page errors; the final run was clean.

## 10. Distribution

### 10.1 Install from GitHub

```powershell
pipx install "git+https://github.com/ryxonix/vestige"
vestige setup --install-chromium
vestige
```

`vestige` with no arguments opens the native window and falls back to the system browser when pywebview is unavailable. `vestige app --no-window` serves the UI only.

The one-command Windows installer:

```powershell
irm https://raw.githubusercontent.com/ryxonix/vestige/main/install.ps1 | iex
```

It installs pipx if needed, installs Vestige from the selected ref, locates the launcher, and prepares Chromium. A release wheel or sdist can be installed the same way.

### 10.2 Releases and CI

- `.github/workflows/ci.yml` builds the UI, installs the package, and runs the unit suite on Windows.
- `.github/workflows/release.yml` checks that the tag matches `vestige.__version__`, builds the UI, tests, produces sdist/wheel with `python -m build`, writes SHA-256 checksums, and publishes a GitHub Release with `install.ps1`.

The UI is compiled into `vestige/app/static` and shipped as package data. End users do not need Node.

### 10.3 Data locations

- App data: `%LOCALAPPDATA%\Vestige` (override with `VESTIGE_APP_DATA`).
- Scans: `<app data>\scans\<scan-id>` with `scan.json`, `events.jsonl`, `evidence/`, `source/`, and `report.html`.
- Inspect cache: `<app data>\inspect\<token>`.

## 11. Limitations

1. **Trigger coverage is bounded.** Pages are synthesized from declared match patterns. A real extension may need a login, a specific route, a user gesture, or a long-lived session that Vestige does not reproduce.
2. **Worker-only behavior may not appear.** If an extension does nothing on the generated pages, the scan reports low coverage rather than inferring inactivity globally.
3. **The eviction ladder is ordered, not independent.** Earlier operations can mask later effects.
4. **Disk evidence is a file-presence manifest.** Vestige does not decrypt cookies or parse LevelDB/IndexedDB internals from disk. Cookies are read live through CDP.
5. **Firefox is not shipped.** Detection is present; the experimental adapter is future work.
6. **Safari is unsupported.**
7. **No malicious-intent classification.** A capability label is a fact about the manifest, not a verdict.
8. **Synthetic environment detection is possible.** An extension can behave differently when it notices the loopback hosts or automation.
9. **One scan at a time.** The trigger listeners need privileged local ports.
10. **Windows-first.** The code has macOS/Linux paths, but the application and installer were verified on Windows.

## 12. Future work

- Firefox WebDriver BiDi adapter with temporary add-on installation and a parallel trigger server that does not require privileged ports.
- User-guided capture: pause on a generated page for manual login or navigation, then continue the same ledger.
- Optional HTTPS-only trigger mode using SNI routing on a single port.
- Structured LevelDB/IndexedDB parsing for deeper disk residue, with explicit confidence.
- Signed scan bundles and a verifier for sharing evidence without sharing a profile.
- Extension update/disable paths, not only uninstall.
- A machine-readable schema version for `scan.json` and ledger migrations.

## 13. Repository map

```text
vestige/
  vestige/
    cli.py              app, scan, inspect, setup, controlled-batch commands
    app/server.py       FastAPI API and SPA serving
    app/static/         compiled UI bundle (committed)
    real/acquire.py     folder/CRX/ZIP/CWS intake and manifest facts
    real/triggers.py    loopback HTTP/HTTPS trigger server
    real/browser.py     Chromium detection and CDP session
    real/scanner.py     ten-stage pipeline, ledger, eviction, retention
    real/report.py      standalone evidence report
    runner.py           controlled S0–S7 batch runner
    collectors.py       controlled live/profile collectors
    diff.py             artifact tracks and confidence
    evaluate.py         class detection and attribution metrics
    site.py             controlled synthetic site and oracle
  ui/                   React/Vite source
  extensions/           controlled calibration extensions + control
  tests/                unit, API, CLI, acquisition, integration
  docs/                 report, protocol, results, novelty, hosted site
  install.ps1           Windows bootstrap installer
  .github/workflows/    CI and release
```

## 14. Reproduction

```powershell
git clone https://github.com/ryxonix/vestige
cd vestige
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m vestige
```

Controlled batches remain available:

```powershell
python -m vestige run --repeats 3
python -m vestige pair --pair a_dom+e_combined --repeats 3
```

Real scan from the CLI:

```powershell
python -m vestige inspect "https://chromewebstore.google.com/detail/…"
python -m vestige scan "https://chromewebstore.google.com/detail/…"
```

## 15. Closing

Vestige makes a narrow phenomenon measurable without pretending to explain intent. The controlled testbed provides the causal calibration; the application applies the same evidence discipline to real extension bundles. The result is a case file a person can read: what the extension did, what survived, which operation removed it, and what the scan did not see.

Behavior, not intent.
