# Protocol and threat model

## Claim boundary

Vestige measures residual state. It does not discover it. Chromium's Extensions Security FAQ already states that injected scripts, data modifications, cookies, cache and site service workers can persist after an extension is removed.

The contribution is the measurement protocol:

1. page-derived, per-writer canary propagation into namespaced page-origin containers;
2. control runs and an extension-owned oracle used for evaluation and confidence support, never for artifact discovery;
3. a recovery ladder S3-S7 (plus S0-S2 preparation), including selective eviction operations S7a-S7d;
4. an artifact-class x recovery-stage persistence matrix and an artifact-class x minimal-eviction-operation matrix, with confidence tiers;
5. dual-extension runs that attribute each residual to one of two simultaneous writers;
6. a live-orphan probe that distinguishes residual execution from residual data.

## Threat model

**In scope**

- A benign, controlled MV3 extension with host access to a synthetic local site.
- A user removes the extension while a page is open.
- The page remains open, then is reloaded, its tab is reopened, the browser is restarted, selective cleanup operations are applied, and site data is finally cleared.
- Residual artifacts in page-origin storage, cookies, CacheStorage, service-worker registrations, DOM and page-world script state.
- Two controlled extensions may run simultaneously to test writer attribution.

**Out of scope**

- Malicious intent detection.
- Attacker-controlled service-worker code. Chromium MV3 cannot fabricate a worker script as Firefox once could; the test extension causes a site-served worker to be registered.
- Remote exfiltration, real sites, real credentials, Chrome Web Store extensions.
- Browser-level forensic completeness, disk encryption, LevelDB parsing.
- Claims about other browsers or other extension architectures.

## Canary rules

- A fresh `run_id` is generated per run.
- Each active extension receives a different page-derived canary. A single-extension run has one canary; a dual run has two.
- The synthetic page exposes the canaries in a page map; each extension copies only the canary for its own tag. The page never stores any canary in localStorage, IndexedDB, cookies, CacheStorage or a service-worker registration.
- The page does write a site-native baseline key (`site_boot`) so the differ can prove it subtracts baseline state.
- Extensions write canaries only into containers whose names include `vstg` and the run id.
- The storage collector freezes snapshots without reading the oracle. Oracle events are attached only afterwards, for confidence support and evaluation; they are not used to discover artifacts.
- `S0` artifacts are always unattributed, even if they later survive.
- Strong evidence requires **namespace + run id + a unique active-writer canary**. Oracle agreement upgrades to confirmed.
- In a dual run, a track with no canary or with more than one active canary is not assigned to a writer and cannot enter the strong matrix.
- A control extension with identical permissions and oracle path performs no persistent writes.

## Stage operations

| Stage | Implementation |
|---|---|
| S0 | fresh profile, launch Chromium without extension, load site, snapshot |
| S1 | same profile, launch, `Extensions.loadUnpacked`, load site, snapshot |
| S2 | click the page trigger, wait for DOM/storage/SW readiness, snapshot |
| S3 | CDP `Extensions.uninstall({id})` for every active extension, verify target disappearance, snapshot and heartbeat delta |
| S4 | reload same tab, wait, snapshot |
| S5 | close tab, open new tab, load same origin, snapshot |
| S6 | close browser, write disk manifest, relaunch same profile without extensions, load site, snapshot |
| S7a | CDP `Storage.clearDataForOrigin({origin, storageTypes:"cookies"})`, reload, snapshot |
| S7b | same call with `"local_storage,indexeddb"`, reload, snapshot |
| S7c | same call with `"service_workers"`, reload, snapshot |
| S7d | same call with `"cache_storage"`, reload, snapshot |
| S7 | same call with `"all"` (remaining site data), reload, snapshot |

The selective operations are cumulative in the order above. The reported
eviction stage is the first operation after which the class is absent. This is
an ordered, minimal-in-sequence result, not an independence proof for each
operation.

If `Extensions.loadUnpacked` is unavailable, the harness fails loudly rather than silently claiming a loaded extension. If `Extensions.uninstall` fails, the run is marked failed and is excluded from the matrix.

## Confidence tiers

| Tier | Evidence |
|---|---|
| Confirmed | namespace + run id + unique active-writer canary + oracle event for the class |
| Probable | namespace + run id + unique active-writer canary |
| Possible | canary only or oracle only |
| Unattributed | no canary/namespace; baseline artifacts are forced here |

Only confirmed and probable tracks enter the default matrix. Possible tracks remain in the ledger.

## Persistence classes

| Class | Definition |
|---|---|
| `volatile_tab` | present at S3, absent at S4 |
| `reload_persistent_tab_closed` | survives reload but not tab close |
| `session_persistent` | survives reload and tab reopen, absent at restart |
| `restart_persistent` | survives restart, absent after site-data clear |
| `clear_resistant` | survives S7 clear + reload |
| `removed_on_uninstall` | present at S2, absent at S3 |

## Eviction stages

For tracks present after restart, the first selective operation after which the
track is absent:

| Eviction stage | Operation |
|---|---|
| `S7a` | cookies only |
| `S7b` | localStorage + IndexedDB |
| `S7c` | service-worker unregister |
| `S7d` | CacheStorage only |
| `S7` | all remaining site data |
| survived | still present at S7 after the all-data clear |

The eviction matrix denominator is the number of runs in which at least one
strong track of the class was present at S6. If multiple tracks represent one
class, the class is counted at the latest stage among them.

## Evaluation

- Class-level precision/recall/F1 uses design-expected classes and strong detections.
- Control strong false positives measure calibration.
- Canary coverage measures how many strong tracks contain an active-writer canary.
- Dual-extension attribution purity counts strong tracks assigned to exactly one active writer.
- Shared-class tracks count dual-run strong tracks whose artifact class is expected from both writers; a class-only rule cannot separate these.
- Reproducibility is mean pairwise Jaccard of detected class sets across repeats.
- Live-orphan count measures runs with a positive S3 heartbeat delta.

## Limitations

- The synthetic extensions are mechanism representatives, not a sample of real extensions.
- Two local origins are not used; the MVP uses one, `http://127.0.0.1:8765`.
- Timing waits are conservative; a real deployment needs event-driven synchronization for every artifact class.
- Windows cookie decryption from disk is not attempted; live browser cookies are the evidence.
- Disk evidence is a file-presence manifest, not a parsed LevelDB/IndexedDB recovery.
- S7 uses CDP's all-storage clear, which is a strong cleanup operation. A weaker browser UI flow may differ.
- The selective operations are applied cumulatively in a fixed order; an operation that removes a class earlier can mask a later operation's effect. The eviction result is an ordered minimal stage, not an independence proof.
- Dual-extension attribution uses controlled extensions that already have distinct namespace keys; the canary establishes writer identity independently of the oracle, but the test does not simulate adversarial key-name spoofing.
- A clean dual run demonstrates attribution for the tested mechanism pairs, not for arbitrary pairs of real extensions.
