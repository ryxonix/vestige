# Measured results

Canonical batch: **`20261211-134633`**

- Browser: Chrome for Testing **160.0.8195.19** (Playwright Chromium 1259)
- Platform: Windows, headless persistent context
- Origin: `http://127.0.0.1:8765`
- Design: 6 extensions (5 mechanism representatives + no-write control) x **3 repeats**
- Runs: **18**, failed: **0**
- Removal method: CDP `Extensions.uninstall({id})` after runtime `Extensions.loadUnpacked`
- Uninstall target disappearance verified in every run; extension IDs matched the manifest-derived IDs
- Batch window: 2026-12-11 08:16:34 to 08:22:55 UTC

Machine-readable artifacts: `data/batches/20261211-134633/`.
Rendered report: `data/batches/20261211-134633/report/report.html`.

The earlier canonical batch `20261211-125044` used the original post-removal
five-stage protocol and produced the same class-level persistence matrix. The
current batch adds the selective eviction ladder (`S7a`-`S7d`) and the corrected
ordering in which service-worker unregistration precedes the explicit
CacheStorage clear.

## 1. Persistence matrix

Cells are **runs with at least one strong residual artifact of that class**
surviving the stage, out of 3 repeats. `confirmed` requires namespace + run id
+ a unique active-writer canary + an oracle event; `probable` requires
namespace + run id + a unique active-writer canary.

| Extension | Artifact class | S3 same tab | S4 reload | S5 tab reopen | S6 restart | S7a cookies | S7b web storage | S7c SW unregister | S7d CacheStorage | S7 all clear | Best evidence |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `a_dom` | DOM node | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `a_dom` | injected script/global | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `b_storage` | localStorage | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `b_storage` | IndexedDB | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `c_cookie` | cookie | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `d_sw` | DOM node | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | probable |
| `d_sw` | CacheStorage | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | confirmed |
| `d_sw` | service-worker registration | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `e_combined` | DOM node | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `e_combined` | injected script/global | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `e_combined` | localStorage | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `e_combined` | IndexedDB | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `e_combined` | cookie | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `e_combined` | CacheStorage | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | confirmed |
| `e_combined` | service-worker registration | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 0/3 | 0/3 | 0/3 | confirmed |
| `control` | none | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | 0/3 | - |

Combined view over all 18 runs:

| Artifact class | S3 | S4 | S5 | S6 | S7a | S7b | S7c | S7d | S7 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| DOM node | 9/18 | 0/18 | 0/18 | 0/18 | 0/18 | 0/18 | 0/18 | 0/18 | 0/18 |
| injected script/global | 6/18 | 0/18 | 0/18 | 0/18 | 0/18 | 0/18 | 0/18 | 0/18 | 0/18 |
| localStorage | 6/18 | 6/18 | 6/18 | 6/18 | 6/18 | 0/18 | 0/18 | 0/18 | 0/18 |
| IndexedDB | 6/18 | 6/18 | 6/18 | 6/18 | 6/18 | 0/18 | 0/18 | 0/18 | 0/18 |
| cookie | 6/18 | 6/18 | 6/18 | 6/18 | 0/18 | 0/18 | 0/18 | 0/18 | 0/18 |
| CacheStorage | 6/18 | 6/18 | 6/18 | 6/18 | 6/18 | 6/18 | 6/18 | 0/18 | 0/18 |
| service-worker registration | 6/18 | 6/18 | 6/18 | 6/18 | 6/18 | 6/18 | 0/18 | 0/18 | 0/18 |

The denominator is all 18 runs. Per-extension evaluation, which uses only the
extension's designed classes, is in section 4.

## 2. Minimal eviction ladder

`S7a`-`S7d` are applied cumulatively in this fixed order, before the final
all-data clear `S7`. The eviction stage is the first operation after which the
class is absent. This is an ordered minimal stage, not an independence proof:
an early operation can mask a later operation's effect.

| Artifact class | Runs present at S6 | Evicted at | Operation | Result |
|---|---:|---|---|---|
| cookie | 6 | `S7a` | cookies only | all cookie tracks gone after S7a |
| localStorage | 6 | `S7b` | localStorage + IndexedDB | all localStorage tracks gone after S7b |
| IndexedDB | 6 | `S7b` | localStorage + IndexedDB | all IndexedDB tracks gone after S7b |
| service-worker registration | 6 | `S7c` | service-worker unregister | registration gone, CacheStorage remains |
| CacheStorage | 6 | `S7d` | CacheStorage only | cache entries gone |
| all classes | 0 | - | - | nothing survived the final S7 clear |

The ordering is the substantive result: unregistering the service worker at
`S7c` removes the registration but **does not** remove its CacheStorage. The
cached payload survives until the explicit `S7d` cache clear. Conversely,
cookies and web storage are removed by earlier, narrower operations while the
worker registration and cache are untouched.

## 3. Live-orphan probe

At S3 the collector samples the page-world heartbeat, removes the extension,
waits 1.15 s, and samples again. A positive delta means code installed by the
extension is still executing in the open tab after the extension target is gone.

| Extension | Repeat 1 delta | Repeat 2 delta | Repeat 3 delta | Alive after uninstall |
|---|---:|---:|---:|---|
| `a_dom` (`__VESTIGE_A__`) | +4 | +5 | +5 | 3/3 |
| `e_combined` (`__VESTIGE_E__`) | +4 | +5 | +4 | 3/3 |
| `b_storage`, `c_cookie`, `d_sw`, `control` | 0 | 0 | 0 | 0/3 |

At S4 the heartbeat and injected globals are gone after reload. This separates
**residual execution in a live tab** from **residual data at rest**.

## 4. Attribution and evaluation

| Metric | Value |
|---|---|
| Strong residual tracks | 66 |
| Tracks containing an active-writer canary | 66 (100%) |
| Tracks with oracle support | 60 |
| Confirmed / probable / possible / unattributed tracks | 60 / 6 / 0 / 0 |
| Expected artifact classes detected | 45 / 45 (15 classes x 3 repeats) |
| Class precision / recall / F1 | 1.00 / 1.00 / 1.00 |
| Control strong false positives | 0 over 3 control runs |
| Runs with a live orphan | 6 / 18 |
| Failed runs | 0 |
| Repeat reproducibility (mean pairwise Jaccard) | **1.00** |

Per-extension TP/FP/FN over three repeats:

| Extension | TP | FP | FN |
|---|---:|---:|---:|
| `a_dom` | 6 | 0 | 0 |
| `b_storage` | 6 | 0 | 0 |
| `c_cookie` | 3 | 0 | 0 |
| `d_sw` | 9 | 0 | 0 |
| `e_combined` | 21 | 0 | 0 |
| `control` | 0 | 0 | 0 |

The only six `probable` tracks are the two `d_sw` DOM nodes in each of three
repeats. The D extension emits oracle events for its service-worker
registration and cache, not for the DOM injector nodes, so those nodes
correctly remain one tier below confirmed. Baseline `site_boot` localStorage is
first seen at S0 and is forced `unattributed`; it is excluded from the matrix.

## 5. Dual-extension attribution

Batch **`20261211-135312`** runs two extensions in the same profile with
independent page-derived canaries and removes both together.

- Design: `a_dom+e_combined` and `b_storage+e_combined`, 3 repeats each
- Runs: **6**, failed: **0**
- Strong residual tracks: **81**, all **81** carrying exactly one active
  writer's canary
- Attribution purity: **1.00** (81/81 assigned to a unique writer)
- Strong tracks in classes claimed by both writers: **36**
- Expected writer-class instances detected: **54/54** (18 per repeat round,
  two pairs)
- Oracle-supported strong tracks: **81/81**
- Class precision / recall / F1: 1.00 / 1.00 / 1.00
- Repeat reproducibility (mean pairwise Jaccard): **1.00**
- Live heartbeats after removal: **6/6 runs**, 9 per-writer heartbeat entries
  across the 3 `a_dom+e_combined` runs (A and E each) and 3
  `b_storage+e_combined` runs (E only)

| Pair | Writer | Expected classes | Strong tracks per run | Unique-canary attribution |
|---|---|---|---:|---:|
| `a_dom+e_combined` | `a_dom` | DOM node, injected script | 3 | 3/3 |
| `a_dom+e_combined` | `e_combined` | DOM, injected script, localStorage, IndexedDB, cookie, CacheStorage, SW | 11 | 11/11 |
| `b_storage+e_combined` | `b_storage` | localStorage, IndexedDB | 2 | 2/2 |
| `b_storage+e_combined` | `e_combined` | DOM, injected script, localStorage, IndexedDB, cookie, CacheStorage, SW | 11 | 11/11 |

The pairs deliberately overlap. In `a_dom+e_combined`, both writers produce
DOM nodes and injected page-world scripts; in `b_storage+e_combined`, both
writers produce localStorage and IndexedDB records. A class-only rule would be
ambiguous for 36 of the 81 strong tracks. The canary rule resolves all of them:
each track contains exactly one writer's canary and is assigned to that writer.
No track carried both canaries, and no strong track was left unattributed.

## 6. Interpretation

The measured matrix supports seven narrow statements for this testbed:

1. Extension-injected DOM nodes and page-world scripts survive removal **only
   in the already-open tab**; reload removes them.
2. Page-origin localStorage, IndexedDB, cookies (including an HttpOnly cookie
   set through `chrome.cookies`) and a site-served service-worker registration
   with CacheStorage survive reload, tab reopen and a full browser restart.
3. The selective ladder separates cleanup targets: cookies are evicted by
   cookies-only clearing, web storage by localStorage + IndexedDB clearing,
   the worker registration by unregistration, and CacheStorage only by an
   explicit cache clear.
4. Unregistering a service worker does not delete its CacheStorage in this
   testbed: the cache survives S7c and disappears only at S7d.
5. Chromium's CDP `Storage.clearDataForOrigin(..., "all")` followed by reload
   removes every tested extension residual, including the service-worker
   registration and cache.
6. A no-write control with the same permissions and oracle path produces no
   strong residual in three runs, which calibrates the false-positive rate at
   zero in this batch.
7. Six of the eighteen runs demonstrate residual **execution** after removal,
   not merely residual stored data. The detected class set is identical in all
   three repeats for every extension, giving a repeat Jaccard of 1.00.

These are measurements of controlled mechanism representatives, not a survey
of real extensions.

## 7. Replication and limits

The independent single-repeat batch `20261211-124837` produced the same
class-level matrix under the original protocol: 15/15 expected classes, 0 false
positives, 0 control false positives, and live-orphan deltas of +5 for both A
and E. The canonical batch adds two more repeats, the Jaccard calculation and
the selective eviction ladder.

Limits:

- Five controlled extensions plus one control; not a sample of the Chrome Web
  Store.
- The service worker is **site-served**. The extension causes its registration;
  the experiment does not claim attacker-controlled worker code.
- Cookies are observed live; Windows on-disk cookie decryption is not attempted.
- Disk evidence is a file-presence manifest, not parsed LevelDB/IndexedDB
  recovery.
- The selective operations are cumulative in a fixed order; an earlier
  operation can mask a later operation's effect. Eviction stages are ordered
  minimal stages, not independence proofs.
- `S7` uses CDP's all-storage clear, which is stronger than some browser UI
  flows.
- The canary proves controlled propagation, not malicious intent or
  generalizable attribution outside the namespace/canary protocol.
