# Vestige

**A local evidence workbench for browser-extension behavior, residue, and eviction.**

Vestige scans a real browser extension in a disposable Chromium profile. It records what the extension does while installed, removes it through the browser, and shows what survives reloads, restarts, and a ladder of selective cleanup operations.

It is not a risk score and not a malware scanner. It is an evidence ledger:

> What did this extension write, where did it live, when was it last observed, and which cleanup operation actually removed it?

![Vestige case file](docs/assets/case-file.jpg)

## What it does

- **Scans real extensions.** Unpacked folder, `.crx`, `.zip`/`.xpi`, or a Chrome Web Store ID/URL.
- **Uses a fresh profile.** Every case gets its own profile inside the case directory. Your daily browser profile is never opened or modified.
- **Records behavior.** Page visits, network attempts, DOM mutations, storage writes, service-worker starts, screenshots, and injected page state.
- **Measures residue.** The same pages are read again after removal, then across the selective eviction ladder. The controlled testbed additionally exercises reloads, tab restarts, and browser restarts.
- **Explains eviction.** `S7a` cookies only, `S7b` localStorage + IndexedDB, `S7c` service-worker unregister, `S7d` CacheStorage only, then `S7` all site data. The ledger names the first operation after which each object was absent.
- **Shows coverage and confidence.** A quiet scan is not presented as a clean verdict. The case page says what was exercised and what was not observed.
- **Exports the case.** Standalone HTML report, raw JSON, screenshots, and an evidence ZIP.

The headline measured result in the controlled testbed: unregistering a service worker removes its registration but **not** its CacheStorage. The cache survives until an explicit cache clear.

## Install

### pipx (recommended)

Requires Python 3.11+ and Git.

```powershell
pipx install "git+https://github.com/ryxonix/vestige"
vestige setup --install-chromium
vestige
```

`vestige` with no arguments opens the native desktop window. If pywebview is unavailable, it opens the same UI in your system browser. The UI is prebuilt; Node is not required.

Already have Chrome, Edge or Brave? `vestige setup` will detect it, and you can skip the Chromium download.

### One-command installer

```powershell
irm https://raw.githubusercontent.com/ryxonix/vestige/main/install.ps1 | iex
```

The installer bootstraps pipx, installs the latest `main`, and prepares the managed Chromium runtime.

### Releases

Download the wheel from [Releases](https://github.com/ryxonix/vestige/releases), then:

```powershell
pipx install path\to\vestige-0.2.0-py3-none-any.whl
vestige setup --install-chromium
```

### From source

```powershell
git clone https://github.com/ryxonix/vestige
cd vestige
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m vestige
```

## Browser support

| Browser | Status |
|---|---|
| Google Chrome, Chromium, Microsoft Edge, Brave, Opera, Vivaldi | Supported through Playwright + CDP |
| Managed Chromium | Supported and recommended; installed by `vestige setup --install-chromium` |
| Mozilla Firefox | Detected; experimental adapter is not shipped in 0.2.0 |
| Safari | Unsupported |

Chrome and the managed Playwright Chromium were exercised end to end. The remaining Chromium-family entries use the same path but were not independently verified in this build.

## A scan, end to end

```text
01 Prepare extension      copy bundle, parse manifest, hash the tree
02 Launch browser         fresh profile, loopback-only host mapping
03 Capture baseline       pages before installation
04 Install extension      CDP Extensions.loadUnpacked, worker check
05 Run declared pages     synthesized from match patterns, trigger clicked
06 Uninstall extension    CDP Extensions.uninstall
07 Collect residue        same pages, no extension
08 Selective eviction     S7a cookies · S7b web storage · S7c worker · S7d cache · S7 all
09 Disk evidence          file-presence manifest, then profile deleted
10 Build report           ledger frozen, HTML/JSON evidence written
```

Every trigger page is generated locally from the extension's declared match patterns. Hostnames are mapped to `127.0.0.1`; HTTP and HTTPS listeners serve synthetic pages. A `run_id` and canary query parameter are appended so writes can be tied to the case, not to a real site.

### The provenance ledger

Each artifact carries a stable ID, type, origin, container, key, value hash, first-seen stage, last-seen stage, eviction stage, status, and confidence. This joins behavior, origin, survival, and eviction in one record. Controlled canary runs add per-writer attribution and oracle support; real scans use direct observation and state their coverage.

- `persistent`: still present after the final clear
- `residual`: present after uninstall
- `evicted`: observed after uninstall, then removed by a cleanup stage
- `observed`: seen while active but not a residual
- `reference`: profile metadata, excluded from residual counts

## Interface

Five routes: **Overview**, **New scan**, **Archive**, **Case file**, **Settings**.

The case file streams the ten-stage pipeline live, then becomes the evidence view: reading, eviction ladder, artifacts, network, storage writes, page changes, disk, screens, and run log. Artifact rows open a drawer with the survival trail, provenance, value hash, preview, and metadata.

The design system is called **Evidence Ledger**: warm paper, ink, rust, hairline rules, IBM Plex Sans/Mono, tabular numerals, dense tables, and 120–180 ms motion. No gradients, glass, emoji, or decorative charts.

| Case file | Artifact ledger |
|:---:|:---:|
| [![Case file](docs/assets/thumbs/case-file.jpg)](docs/assets/case-file.jpg) | [![Artifact ledger](docs/assets/thumbs/evidence-artifacts.jpg)](docs/assets/evidence-artifacts.jpg) |
| Ten-stage pipeline, evidence reading, eviction ladder | 17 captured objects, status filters, survival trail |

| New scan | Live capture |
|:---:|:---:|
| [![New scan](docs/assets/thumbs/new-scan.jpg)](docs/assets/new-scan.jpg) | [![Live capture](docs/assets/thumbs/live-capture.jpg)](docs/assets/live-capture.jpg) |
| Intake, manifest dossier, engine, capture options | Streaming pipeline, event stream, warnings |

| Standalone report | Mobile case file |
|:---:|:---:|
| [![Case report](docs/assets/thumbs/case-report.jpg)](docs/assets/case-report.jpg) | [![Mobile case](docs/assets/thumbs/mobile-case.jpg)](docs/assets/mobile-case.jpg) |
| HTML evidence report | 390 px, same routes and tabs |

[All 29 screens: every route, evidence tab, dialog, and mobile state →](https://ryxonix.github.io/vestige/#screens)

## Safety boundary

- Chromium runs with `--host-resolver-rules=MAP * 127.0.0.1`; extension traffic does not reach the public internet.
- The trigger server serves generated pages locally and never proxies.
- Each scan uses a new profile under the case directory, never the daily profile.
- The raw profile is deleted by default after the disk manifest is read; `--keep-profile` retains it.
- Artifact previews are bounded; no credentials are intentionally collected.
- Results describe behavior in a synthetic environment, not intent or safety.

An extension can still detect the environment, and a low-coverage scan is not proof of inactivity. The UI says so in the case file.

## Novelty and measured evidence

Vestige's contribution is the **provenance ledger** with stage-level eviction and explicit coverage, validated by a controlled testbed:

- 18/18 controlled runs, 45/45 expected artifact classes, 0 control false positives, repeat Jaccard 1.00.
- 66 strong residual tracks; 60 confirmed, 6 probable, 0 unattributed.
- Dual-writer batch: 81/81 tracks assigned to a unique writer, purity 1.00, including 36 tracks in classes claimed by both writers.
- Eviction ordering: cookies `S7a`, localStorage/IndexedDB `S7b`, service-worker registration `S7c`, CacheStorage `S7d`, nothing after `S7`.

Read the full [project report](docs/REPORT.md), [measured results](docs/RESULTS.md), [protocol](docs/PROTOCOL.md), and [novelty position](docs/NOVELTY.md).

Hosted pages:

- <https://ryxonix.github.io/vestige/>
- <https://ryxonix.github.io/vestige/report.html>
- <https://ryxonix.github.io/vestige/reports/canonical/report.html>
- <https://ryxonix.github.io/vestige/reports/dual/report.html>

## CLI

| Command | Purpose |
|---|---|
| `vestige` | Open the workbench. |
| `vestige setup [--install-chromium]` | Check or install browser prerequisites. |
| `vestige app [--no-window] [--port 8787]` | Serve the local app. |
| `vestige inspect <source>` | Read a bundle and print manifest facts without scanning. |
| `vestige scan <source> [--browser playwright] [--keep-profile]` | Run one real scan from the terminal. |
| `vestige run [--repeats 3]` | Run the controlled S0–S7 batch. |
| `vestige pair --pair a_dom+e_combined --repeats 3` | Run a dual-writer controlled batch. |
| `vestige report --batch latest` | Render a controlled batch report. |
| `vestige doctor` | Check the local install. |

## Data and privacy

App data lives in `%LOCALAPPDATA%\Vestige` by default. Override it with `VESTIGE_APP_DATA`. A scan directory contains `scan.json`, `events.jsonl`, `evidence/`, `source/`, screenshots, and `report.html`. Profiles are deleted unless retention is requested. Nothing is uploaded by Vestige.

## Development

```powershell
# UI
cd ui
npm ci
npm run build

# Python
cd ..
.\.venv\Scripts\python.exe -m pytest
$env:VESTIGE_INTEGRATION = "1"
.\.venv\Scripts\python.exe -m pytest tests/test_real_scan_integration.py -q
```

The UI build writes to `vestige/app/static` and is committed so a pip/pipx install needs no Node. CI builds the UI before running tests; the release workflow attaches sdist, wheel, checksums, and `install.ps1`.

Repository map:

```text
vestige/
  vestige/app/        FastAPI server and compiled UI
  vestige/real/       intake, triggers, browser, scan pipeline, report
  ui/                 React/Vite source
  extensions/         controlled calibration extensions
  tests/              unit, API, CLI, acquisition, integration
  docs/               report, protocol, results, novelty, hosted site
  install.ps1         Windows bootstrap installer
```

## Limitations

Vestige cannot cover a full user journey, cannot prove absence of behavior, and does not classify intent. Trigger pages are synthetic. The eviction ladder is cumulative and ordered, not an independence proof. Disk evidence is a file-presence manifest; cookies are read live, not decrypted from disk. Firefox and Safari scanning are not shipped. See the [report](docs/REPORT.md) for the complete list.

## License

MIT. Controlled research remains part of the project as calibration, not as the only mode.
