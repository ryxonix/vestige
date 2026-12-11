# Novelty position

## The claim

> A canary-attributed, recovery-stage differential method that produces an artifact-class x recovery-stage persistence matrix and a cumulative minimal-eviction-operation ordering for Chromium MV3 extensions, with control-calibrated attribution confidence, dual-writer canary attribution, and a live-orphan probe.

The build implements this claim. It is not merely a storage snapshot tool.

**One-sentence novelty.** To our knowledge, this is the first controlled testbed that measures the minimal cleanup operation in a fixed ladder that evicts each class of extension-originated residual state, and separates two simultaneous writers by independent page-derived canaries when their artifact classes overlap.

Measured outcome:

- Canonical batch `20261211-134633` (6 extensions × 3 repeats, 18/18 runs):
  15-row artifact-class × stage matrix, 45/45 expected classes, 0 false
  positives, 0 control false positives, 6 live-orphan runs, repeat Jaccard
  1.00.
- Eviction ladder: cookies at `S7a`, localStorage/IndexedDB at `S7b`,
  service-worker registration at `S7c`, CacheStorage at `S7d`; nothing
  survived the final `S7`. Unregistering the worker did not delete its cache.
- Dual batch `20261211-135312` (2 overlapping-class pairs × 3 repeats, 6/6
  runs): 81/81 strong tracks assigned to a unique writer, attribution purity
  1.00, 36 shared-class tracks resolved, 54/54 expected writer-class instances,
  repeat Jaccard 1.00.

See [`RESULTS.md`](RESULTS.md) for the full tables and limits.

## Why the phenomenon is not the novelty

Chromium's own Extensions Security FAQ says that after an extension is removed, changes to a loaded site can remain: injected scripts can continue in the existing page, cookies/cache can be modified, and service workers can be installed. Mozilla CVE-2021-43540 documented extension-injected service workers persisting after removal in Firefox. The phenomenon is known.

## What the build adds

1. **Artifact-level causal attribution.** A page-derived canary is copied by the extension into namespaced page-origin containers. The page never writes the canary to mutable storage. The classifier requires namespace + run id + a unique active-writer canary; only then is the artifact attributable.
2. **Recovery-stage measurement.** The same artifact is tracked across same-tab removal, reload, tab reopen, browser restart, selective cleanup operations and the final site-data clear. The output is a matrix, not a binary "left data behind" claim.
3. **Selective eviction ladder.** Cookies, web storage, service-worker registration and CacheStorage are removed by different operations (S7a-S7d), applied cumulatively. This identifies the first operation in the fixed order after which each artifact class disappears, instead of collapsing all cleanup into one S7 clear. The result is an ordered minimal stage, not an independence proof.
4. **Dual-writer attribution.** Two extensions run in one profile with independent page-derived canaries. A track is assigned only when exactly one active writer's canary appears. This is tested on mechanism pairs whose expected artifact classes overlap, where a class-only rule is ambiguous.
5. **Control-calibrated confidence.** A no-write control extension with the same permissions and oracle path establishes false positives. Baseline artifacts first seen at S0 are forcibly unattributed.
6. **Oracle separation.** The extension's independent event stream is never read by the storage collector. It is used only for confidence support and evaluation, never to discover artifacts. This avoids circular self-report.
7. **Live-orphan probe.** A page-world heartbeat is sampled before and after removal. A positive delta demonstrates residual execution even after the extension target is gone. Storage diffs cannot show this.
8. **Open testbed and reproducible evidence.** Raw snapshots, classification ledgers, oracle logs, profile manifests, CSV and static HTML report are emitted per batch.

## What is not claimed

- First discovery of residual state.
- First detection of persistent service workers.
- Malicious-intent detection.
- Generalization to arbitrary Chrome Web Store extensions.
- Attacker-controlled worker code in Chromium.
- That the canary proves intent rather than controlled propagation.
- Independence of the selective operations; they are applied cumulatively in a fixed order.
- Robustness against an adversary who forges or strips canary values.

## Prior-art contrast

| Work | Focus | Post-removal? | Recovery ladder? | Writer attribution? |
|---|---|---|---|---|
| Chromium Extensions Security FAQ | Qualitative persistence statement | Yes | No | No |
| Mozilla CVE-2021-43540 | Injected SW after removal in Firefox | Yes | No | No |
| Arcanum (USENIX Security 2024) | Runtime page-data taint tracking | No | No | Taint flow |
| FSI:DI 2026 AI-extension forensics | Extension-owned storage artifacts | No | No | Artifact location |
| Beyond Permissions (SSRN 2026) | Multi-layer runtime behavior graphs | No | No | Behavior graph |
| JISA 2024 browser lifecycle | Browser-level install/uninstall forensics | Browser-level | Lifecycle, not extension artifacts | Browser-level |
| `client-storage-watch` | Snapshot/diff browser storage | No | No | None |
| **Vestige** | Extension-originated residual state | Yes | S3-S7 + S7a-S7d eviction | Per-writer canary + control + oracle + dual runs |

The prior-art search was documented in the project plan. It is intentionally not exhaustive (no paid patent databases, IEEE Xplore or ACM DL full text); the claim is "to our knowledge, based on the documented search", not "first ever".
