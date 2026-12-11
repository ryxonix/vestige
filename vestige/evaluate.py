from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from .config import EXTENSIONS, STRONG


def _run_extensions(run: dict[str, Any]) -> list[str]:
    value = run.get("extensions")
    if isinstance(value, (list, tuple)) and value:
        return [str(item) for item in value]
    return [str(run["extension"])]


def _strong_residual_tracks(run: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        t
        for t in run["tracks"]
        if t["is_residual"] and t["confidence"] in STRONG
    ]


def evaluate(classifications: list[dict[str, Any]]) -> dict[str, Any]:
    per_extension: dict[str, dict[str, int]] = defaultdict(
        lambda: {"tp": 0, "fp": 0, "fn": 0, "runs": 0, "expected": 0}
    )
    detected_by_run: dict[str, set[str]] = {}
    by_run: list[dict[str, Any]] = []
    control_false_positives: list[dict[str, Any]] = []
    confidence_counts = {"confirmed": 0, "probable": 0, "possible": 0, "unattributed": 0}
    entropy_tracks = 0
    canary_tracked = 0
    oracle_support = 0

    dual_runs = 0
    dual_strong_tracks = 0
    dual_unique_canary = 0
    dual_possible_tracks = 0
    dual_oracle_supported = 0
    dual_shared_class_tracks = 0
    attribution_runs: list[dict[str, Any]] = []

    for run in classifications:
        status = run.get("status", "ok")
        if status != "ok":
            continue
        extensions = _run_extensions(run)
        strong_tracks = _strong_residual_tracks(run)

        # Assign each strong track to the writer whose canary it carries.
        # A single-extension run is unambiguous even without a canary match;
        # a dual-extension run requires the canary match for attribution.
        detected_by_extension: dict[str, set[str]] = defaultdict(set)
        for track in strong_tracks:
            owner = track.get("attributed_extension")
            if owner is None and len(extensions) == 1:
                owner = extensions[0]
            if owner in extensions:
                detected_by_extension[owner].add(track["type"])

        expected_union: set[str] = set()
        detected_union: set[str] = set()
        for ext in extensions:
            expected = set(EXTENSIONS[ext].expected) if ext in EXTENSIONS else set()
            detected = detected_by_extension.get(ext, set())
            tp = expected & detected
            fp = detected - expected
            fn = expected - detected
            per_extension[ext]["tp"] += len(tp)
            per_extension[ext]["fp"] += len(fp)
            per_extension[ext]["fn"] += len(fn)
            per_extension[ext]["runs"] += 1
            per_extension[ext]["expected"] += len(expected)
            expected_union |= expected
            detected_union |= detected
            by_run.append(
                {
                    "run_label": run["run_label"],
                    "extension": run["extension"],
                    "writer": ext,
                    "expected": sorted(expected),
                    "detected": sorted(detected),
                    "tp": sorted(tp),
                    "fp": sorted(fp),
                    "fn": sorted(fn),
                }
            )
        detected_by_run[run["run_label"]] = detected_union

        for track in run["tracks"]:
            if track["first_seen"] == "S0":
                continue
            confidence_counts[track["confidence"]] = (
                confidence_counts.get(track["confidence"], 0) + 1
            )
            if track["is_residual"] and track["confidence"] in STRONG:
                entropy_tracks += 1
                if track["canary_seen"]:
                    canary_tracked += 1
                if track["oracle_seen"]:
                    oracle_support += 1

        if "control" in extensions:
            for track in strong_tracks:
                control_false_positives.append(track)

        if len(extensions) > 1:
            dual_runs += 1
            attributed = [
                t
                for t in strong_tracks
                if t.get("attributed_extension") in extensions
            ]
            possible_tracks = [
                t
                for t in run["tracks"]
                if t["is_residual"] and t["confidence"] == "possible"
            ]
            shared_classes = {
                type_
                for type_ in expected_union
                if sum(
                    1
                    for ext in extensions
                    if ext in EXTENSIONS and type_ in EXTENSIONS[ext].expected
                )
                > 1
            }
            shared_tracks = [
                t for t in strong_tracks if t["type"] in shared_classes
            ]
            counts = Counter(t["attributed_extension"] for t in attributed)
            dual_strong_tracks += len(strong_tracks)
            dual_unique_canary += len(attributed)
            dual_possible_tracks += len(possible_tracks)
            dual_oracle_supported += len(
                [t for t in attributed if t.get("oracle_seen")]
            )
            dual_shared_class_tracks += len(shared_tracks)
            attribution_runs.append(
                {
                    "run_label": run["run_label"],
                    "extension": run["extension"],
                    "extensions": extensions,
                    "strong_tracks": len(strong_tracks),
                    "unique_canary": len(attributed),
                    "possible_tracks": len(possible_tracks),
                    "oracle_supported": len(
                        [t for t in attributed if t.get("oracle_seen")]
                    ),
                    "shared_class_tracks": len(shared_tracks),
                    "by_extension": dict(counts),
                }
            )

    tp = sum(v["tp"] for v in per_extension.values())
    fp = sum(v["fp"] for v in per_extension.values())
    fn = sum(v["fn"] for v in per_extension.values())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0

    # Pairwise Jaccard of detected class sets for repeat reproducibility.
    repeat_groups: dict[str, list[set[str]]] = defaultdict(list)
    for run in classifications:
        if run.get("status") != "ok":
            continue
        repeat_groups[run["extension"]].append(detected_by_run[run["run_label"]])
    jaccards = []
    for sets in repeat_groups.values():
        if len(sets) < 2:
            continue
        for i in range(len(sets)):
            for j in range(i + 1, len(sets)):
                union = sets[i] | sets[j]
                jaccards.append(len(sets[i] & sets[j]) / len(union) if union else 1.0)
    reproducibility = sum(jaccards) / len(jaccards) if jaccards else None

    per_ext_out = {}
    for ext, v in per_extension.items():
        p = v["tp"] / (v["tp"] + v["fp"]) if v["tp"] + v["fp"] else 0.0
        r = v["tp"] / (v["tp"] + v["fn"]) if v["tp"] + v["fn"] else 0.0
        per_ext_out[ext] = {
            **v,
            "precision": round(p, 4),
            "recall": round(r, 4),
            "f1": round(2 * p * r / (p + r), 4) if p + r else 0.0,
        }

    liveness_runs = []
    for run in classifications:
        if run.get("status") != "ok":
            continue
        for global_name, info in (run.get("liveness") or {}).items():
            if info.get("alive_after_uninstall"):
                liveness_runs.append(
                    {
                        "run_label": run["run_label"],
                        "extension": run["extension"],
                        "global": global_name,
                        "delta": info.get("delta"),
                    }
                )

    return {
        "runs": len([r for r in classifications if r.get("status") == "ok"]),
        "runs_failed": len([r for r in classifications if r.get("status") != "ok"]),
        "class_detection": {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        },
        "per_extension": per_ext_out,
        "by_run": by_run,
        "confidence_counts": confidence_counts,
        "strong_residual_tracks": entropy_tracks,
        "canary_attributed_tracks": canary_tracked,
        "oracle_supported_tracks": oracle_support,
        "canary_coverage": round(canary_tracked / entropy_tracks, 4) if entropy_tracks else 0.0,
        "control_strong_false_positives": len(control_false_positives),
        "control_false_positive_details": control_false_positives,
        "live_orphan_runs": liveness_runs,
        "live_orphan_run_count": len({x["run_label"] for x in liveness_runs}),
        "live_orphan_heartbeat_count": len(liveness_runs),
        "reproducibility_jaccard": None if reproducibility is None else round(reproducibility, 4),
        "attribution": {
            "dual_runs": dual_runs,
            "strong_tracks": dual_strong_tracks,
            "unique_canary": dual_unique_canary,
            "possible_tracks": dual_possible_tracks,
            "oracle_supported": dual_oracle_supported,
            "shared_class_tracks": dual_shared_class_tracks,
            "purity": round(dual_unique_canary / dual_strong_tracks, 4)
            if dual_strong_tracks
            else None,
            "runs": attribution_runs,
        },
    }
