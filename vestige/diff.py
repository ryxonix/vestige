from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Iterable

from .config import (
    CONFIDENCE_ORDER,
    EVICTION_LABELS,
    EVICTION_STAGES,
    EXTENSIONS,
    EXTENSION_TAGS,
    POST_REMOVAL_STAGES,
    STAGES,
    STRONG,
)
from .model import TYPE_LABELS, Artifact, canonical_json


class SnapshotError(ValueError):
    pass


def _run_extensions(run: dict[str, Any]) -> list[str]:
    value = run.get("extensions")
    if isinstance(value, (list, tuple)) and value:
        return [str(item) for item in value]
    return [str(run["extension"])]


def _run_canaries(run: dict[str, Any]) -> dict[str, str]:
    """Map extension slug -> the page-derived canary used for that writer."""
    raw = run.get("canaries")
    out: dict[str, str] = {}
    if isinstance(raw, dict) and raw:
        tag_to_slug = {tag: slug for slug, tag in EXTENSION_TAGS.items()}
        for key, value in raw.items():
            if not value:
                continue
            key = str(key)
            slug = key if key in EXTENSIONS else tag_to_slug.get(key, key)
            out[slug] = str(value)
        return out
    canary = run.get("canary")
    if canary:
        for ext in _run_extensions(run):
            out[ext] = str(canary)
    return out


def _run_extension_ids(run: dict[str, Any]) -> dict[str, str]:
    raw = run.get("extension_ids")
    if isinstance(raw, dict):
        return {str(key): str(value) for key, value in raw.items() if value}
    if run.get("extension_id"):
        return {str(run["extension"]): str(run["extension_id"])}
    return {}


def _event_supports_owner(
    event: dict[str, Any],
    owner: str,
    *,
    canaries: dict[str, str],
    extension_ids: dict[str, str],
    extensions: list[str],
) -> bool:
    """Whether an oracle event may support this owner (confidence only)."""
    event_canary = str(event.get("canary") or "")
    if event_canary:
        return event_canary == canaries.get(owner)
    event_extension = str(event.get("extension") or "")
    if event_extension:
        wanted = extension_ids.get(owner)
        return bool(wanted and event_extension == wanted)
    # Legacy/hand-built event with no writer label: only meaningful when
    # there is a single possible writer in the run.
    return len(extensions) == 1


@dataclass
class Track:
    identity: str
    type: str
    origin: str
    container: str
    key: str
    previews: dict[str, str] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    hashes: dict[str, str] = field(default_factory=dict)
    stages: set[str] = field(default_factory=set)

    @property
    def first_stage(self) -> str | None:
        present = [s for s in STAGES if s in self.stages]
        return present[0] if present else None

    @property
    def last_stage(self) -> str | None:
        present = [s for s in STAGES if s in self.stages]
        return present[-1] if present else None

    @property
    def survival_mask(self) -> str:
        return "".join("1" if s in self.stages else "0" for s in POST_REMOVAL_STAGES)

    @property
    def is_post_removal(self) -> bool:
        return any(s in self.stages for s in POST_REMOVAL_STAGES)

    @property
    def blob(self) -> str:
        return canonical_json(
            {
                "identity": self.identity,
                "previews": self.previews,
                "metadata": self.metadata,
            }
        )

    def persistence_class(self) -> str:
        s = self.stages
        if not self.is_post_removal:
            if "S2" in s:
                return "removed_on_uninstall"
            return "not_observed_after_trigger"
        if "S7" in s:
            return "clear_resistant"
        if "S6" in s:
            return "restart_persistent"
        if "S4" in s or "S5" in s:
            if "S5" not in s:
                return "reload_persistent_tab_closed"
            return "session_persistent"
        return "volatile_tab"

    def eviction_stage(self) -> str | None:
        """First selective operation after restart that removes this track.

        None means the track was not present at S6, or survived every
        selective operation including the final all-storage clear.
        """
        if "S6" not in self.stages:
            return None
        for stage in EVICTION_STAGES:
            if stage not in self.stages:
                return stage
        return None


def _snapshot_artifacts(snapshot: dict[str, Any]) -> Iterable[dict[str, Any]]:
    artifacts = snapshot.get("artifacts")
    if artifacts is None:
        raise SnapshotError("snapshot is missing 'artifacts'")
    if not isinstance(artifacts, list):
        raise SnapshotError("snapshot 'artifacts' must be a list")
    return artifacts


def build_tracks(snapshots: dict[str, dict[str, Any]]) -> list[Track]:
    tracks: dict[str, Track] = {}
    for stage in STAGES:
        snapshot = snapshots.get(stage)
        if not snapshot:
            continue
        for raw in _snapshot_artifacts(snapshot):
            artifact = Artifact.from_dict(raw)
            track = tracks.get(artifact.identity)
            if track is None:
                track = Track(
                    identity=artifact.identity,
                    type=artifact.type,
                    origin=artifact.origin,
                    container=artifact.container,
                    key=artifact.key,
                )
                tracks[artifact.identity] = track
            track.stages.add(stage)
            track.previews[stage] = raw.get("value_preview", "")
            track.hashes[stage] = raw.get("value_hash", "")
            track.metadata.update(raw.get("metadata", {}))
    return list(tracks.values())


def _oracle_classes(oracle_events: list[dict[str, Any]]) -> set[str]:
    out = set()
    for event in oracle_events:
        cls = event.get("artifact_class") or event.get("artifact")
        if cls:
            out.add(str(cls))
    return out


def classify_track(
    track: Track,
    *,
    canaries: dict[str, str],
    run_id: str,
    extensions: list[str],
    oracle_events: list[dict[str, Any]],
    extension_ids: dict[str, str],
) -> dict[str, Any]:
    blob = track.blob
    canary_matches = [
        ext for ext, canary in canaries.items() if canary and canary in blob
    ]
    canary_seen = bool(canary_matches)
    ambiguous_canary = len(canary_matches) > 1
    foreign_canary = False
    attributed: str | None = None
    if len(canary_matches) == 1:
        candidate = canary_matches[0]
        if candidate in extensions:
            attributed = candidate
        else:
            foreign_canary = True
    namespace_seen = bool(run_id) and run_id in blob and "vstg" in blob.lower()

    all_oracle_classes = _oracle_classes(oracle_events)
    owner_oracle_classes: set[str] = set()
    if attributed:
        for event in oracle_events:
            cls = event.get("artifact_class") or event.get("artifact")
            if not cls:
                continue
            if _event_supports_owner(
                event,
                attributed,
                canaries=canaries,
                extension_ids=extension_ids,
                extensions=extensions,
            ):
                owner_oracle_classes.add(str(cls))
    oracle_seen = track.type in (
        owner_oracle_classes if attributed else all_oracle_classes
    )
    first = track.first_stage

    if attributed and canary_seen and namespace_seen and oracle_seen:
        confidence = "confirmed"
    elif attributed and canary_seen and namespace_seen:
        confidence = "probable"
    elif canary_seen or oracle_seen:
        confidence = "possible"
    else:
        confidence = "unattributed"

    evidence: list[str] = []
    if canary_seen:
        evidence.append("canary")
    if namespace_seen:
        evidence.append("namespace+run_id")
    if oracle_seen:
        evidence.append("oracle")
    if first == "S0":
        evidence.append("baseline")
    if ambiguous_canary:
        evidence.append("ambiguous_canary")
    if foreign_canary:
        evidence.append("foreign_canary")

    if first == "S0":
        # Site-native or pre-existing state is never extension-attributable.
        confidence = "unattributed"
        attributed = None
        if "baseline" not in evidence:
            evidence.append("baseline")

    eviction = track.eviction_stage()
    if "S6" in track.stages:
        eviction_label = EVICTION_LABELS.get(eviction, "survived all clears")
    else:
        eviction_label = None

    return {
        "identity": track.identity,
        "type": track.type,
        "type_label": TYPE_LABELS.get(track.type, track.type),
        "origin": track.origin,
        "container": track.container,
        "key": track.key,
        "first_seen": first,
        "last_seen": track.last_stage,
        "stages": [s for s in STAGES if s in track.stages],
        "survival_mask": track.survival_mask,
        "persistence_class": track.persistence_class(),
        "eviction_stage": eviction,
        "eviction_label": eviction_label,
        "value_previews": track.previews,
        "metadata": track.metadata,
        "evidence": evidence,
        "canary_seen": canary_seen,
        "canary_matches": canary_matches,
        "ambiguous_canary": ambiguous_canary,
        "foreign_canary": foreign_canary,
        "namespace_seen": namespace_seen,
        "oracle_seen": oracle_seen,
        "attributed_extension": attributed,
        "attributed_tag": EXTENSION_TAGS.get(attributed) if attributed else None,
        "confidence": confidence,
        "is_residual": bool(track.is_post_removal and first != "S0"),
        "is_extension_attributable": bool(
            confidence in STRONG and first != "S0" and attributed
        ),
    }


def classify_run(run: dict[str, Any], snapshots: dict[str, dict[str, Any]]) -> dict[str, Any]:
    events = run.get("oracle_events") or []
    tracks = build_tracks(snapshots)
    extensions = _run_extensions(run)
    canaries = _run_canaries(run)
    extension_ids = _run_extension_ids(run)
    classified = [
        classify_track(
            t,
            canaries=canaries,
            run_id=run["run_id"],
            extensions=extensions,
            oracle_events=events,
            extension_ids=extension_ids,
        )
        for t in tracks
    ]
    first_snapshot = snapshots.get("S1") or snapshots.get("S0") or {}
    strong_residual = [
        t for t in classified if t["is_residual"] and t["confidence"] in STRONG
    ]
    attributed_strong = [t for t in strong_residual if t["attributed_extension"]]
    by_extension: dict[str, int] = {}
    for track in attributed_strong:
        ext = track["attributed_extension"]
        by_extension[ext] = by_extension.get(ext, 0) + 1
    return {
        "run_label": run["run_label"],
        "batch_id": run.get("batch_id"),
        "browser_version": first_snapshot.get("browser_version", ""),
        "extension": run["extension"],
        "extensions": extensions,
        "extension_name": run.get("extension_name", run["extension"]),
        "extension_ids": extension_ids,
        "repeat": run.get("repeat", 1),
        "run_id": run["run_id"],
        "canary": run["canary"],
        "canaries": canaries,
        "started_at": run.get("started_at"),
        "finished_at": run.get("finished_at"),
        "status": run.get("status", "ok"),
        "errors": run.get("errors", []),
        "tracks": classified,
        "residual": [t for t in classified if t["is_residual"]],
        "attributed": [t for t in classified if t["is_extension_attributable"]],
        "oracle_event_count": len(events),
        "baseline_count": len([t for t in classified if t["first_seen"] == "S0"]),
        "liveness": run.get("liveness", {}),
        "uninstall": run.get("uninstall", {}),
        "attribution": {
            "dual": len(extensions) > 1,
            "strong_residual": len(strong_residual),
            "unique_canary": len(attributed_strong),
            "ambiguous": len(
                [t for t in classified if t.get("ambiguous_canary")]
            ),
            "foreign": len([t for t in classified if t.get("foreign_canary")]),
            "unattributed_strong": len(
                [t for t in strong_residual if not t["attributed_extension"]]
            ),
            "by_extension": by_extension,
        },
    }


def matrix(runs: list[dict[str, Any]], *, min_confidence: str = "probable") -> dict[str, Any]:
    threshold = CONFIDENCE_ORDER[min_confidence]
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    totals: dict[str, int] = {}
    for run in runs:
        if run.get("status") != "ok":
            continue
        extensions = _run_extensions(run)
        for ext in extensions:
            totals[ext] = totals.get(ext, 0) + 1
        hit_stages: dict[str, dict[str, set[str]]] = {}
        strongest: dict[tuple[str, str], str] = {}
        for track in run["tracks"]:
            if track["first_seen"] == "S0":
                continue
            if CONFIDENCE_ORDER.get(track["confidence"], 0) < threshold:
                continue
            if not track["is_residual"]:
                continue
            owner = track.get("attributed_extension")
            if owner is None:
                # A single-extension run has no ambiguity; multi-extension
                # runs require a unique canary match for matrix attribution.
                if len(extensions) == 1:
                    owner = extensions[0]
                else:
                    continue
            if owner not in extensions:
                continue
            type_stages = hit_stages.setdefault(owner, {})
            type_stages.setdefault(track["type"], set()).update(track["stages"])
            key = (owner, track["type"])
            if CONFIDENCE_ORDER[track["confidence"]] > CONFIDENCE_ORDER.get(
                strongest.get(key, "unattributed"), 0
            ):
                strongest[key] = track["confidence"]
        for ext, type_stages in hit_stages.items():
            for type_, stages in type_stages.items():
                key = (ext, type_)
                row = rows.setdefault(
                    key,
                    {
                        "extension": ext,
                        "type": type_,
                        "type_label": TYPE_LABELS.get(type_, type_),
                        "stages": {s: 0 for s in POST_REMOVAL_STAGES},
                        "runs": totals[ext],
                        "max_confidence": "unattributed",
                    },
                )
                row["runs"] = totals[ext]
                for stage in POST_REMOVAL_STAGES:
                    if stage in stages:
                        row["stages"][stage] += 1
                if CONFIDENCE_ORDER[strongest[key]] > CONFIDENCE_ORDER[
                    row["max_confidence"]
                ]:
                    row["max_confidence"] = strongest[key]

    # Every row is divided by all successful runs for that extension, not only
    # the runs in which the class happened to appear.
    for row in rows.values():
        row["runs"] = totals[row["extension"]]

    # Add a cross-extension row per artifact type.  Each extension contributes
    # at most one hit per stage, so the denominator is the number of
    # extension-runs.
    combined: dict[str, dict[str, Any]] = {}
    for (_ext, type_), row in rows.items():
        agg = combined.setdefault(
            type_,
            {
                "extension": "ALL",
                "type": type_,
                "type_label": row["type_label"],
                "stages": {s: 0 for s in POST_REMOVAL_STAGES},
                "runs": 0,
                "max_confidence": "unattributed",
            },
        )
        for s in POST_REMOVAL_STAGES:
            agg["stages"][s] += row["stages"][s]
        if CONFIDENCE_ORDER[row["max_confidence"]] > CONFIDENCE_ORDER[agg["max_confidence"]]:
            agg["max_confidence"] = row["max_confidence"]
    for type_, agg in combined.items():
        agg["runs"] = sum(totals.values())

    ordered = sorted(rows.values(), key=lambda r: (list(TYPE_LABELS).index(r["type"]), r["extension"]))
    ordered_combined = sorted(combined.values(), key=lambda r: list(TYPE_LABELS).index(r["type"]))
    return {
        "min_confidence": min_confidence,
        "post_removal_stages": POST_REMOVAL_STAGES,
        "rows": ordered,
        "combined": ordered_combined,
        "totals": totals,
    }


def eviction_matrix(
    runs: list[dict[str, Any]], *, min_confidence: str = "probable"
) -> dict[str, Any]:
    """Minimal selective operation that removes each class present at S6.

    Denominator: runs in which at least one strong track of the class was
    present at S6 (after restart).  A class that is removed only at S7 is
    counted under S7; a class present at S7 is counted as clear-resistant.
    """
    threshold = CONFIDENCE_ORDER[min_confidence]
    rows: dict[tuple[str, str], dict[str, Any]] = {}
    totals: dict[str, int] = {}
    for run in runs:
        if run.get("status") != "ok":
            continue
        ext_list = _run_extensions(run)
        for ext in ext_list:
            totals[ext] = totals.get(ext, 0) + 1
        at_rest: dict[tuple[str, str], tuple[int, str | None, str]] = {}
        for track in run["tracks"]:
            if track["first_seen"] == "S0":
                continue
            if CONFIDENCE_ORDER.get(track["confidence"], 0) < threshold:
                continue
            if not track["is_residual"]:
                continue
            owner = track.get("attributed_extension")
            if owner is None:
                if len(ext_list) == 1:
                    owner = ext_list[0]
                else:
                    continue
            if owner not in ext_list:
                continue
            if "S6" not in track["stages"]:
                continue
            key = (owner, track["type"])
            stage = track.get("eviction_stage")
            if stage is None and "S6" in track["stages"]:
                stage = next(
                    (s for s in EVICTION_STAGES if s not in track["stages"]), None
                )
            order = EVICTION_STAGES.index(stage) if stage in EVICTION_STAGES else len(EVICTION_STAGES)
            prev = at_rest.get(key)
            # If several tracks represent one class, the class remains until
            # the last of them is removed.
            if prev is None or order > prev[0]:
                at_rest[key] = (order, stage, track["confidence"])
        for (ext, type_), (_order, stage, confidence) in at_rest.items():
            row = rows.setdefault(
                (ext, type_),
                {
                    "extension": ext,
                    "type": type_,
                    "type_label": TYPE_LABELS.get(type_, type_),
                    "runs": 0,
                    "extension_runs": totals[ext],
                    "operations": {s: 0 for s in EVICTION_STAGES},
                    "survived": 0,
                    "max_confidence": "unattributed",
                },
            )
            row["runs"] += 1
            if stage is None:
                row["survived"] += 1
            else:
                row["operations"][stage] += 1
            if CONFIDENCE_ORDER[confidence] > CONFIDENCE_ORDER[row["max_confidence"]]:
                row["max_confidence"] = confidence
    for row in rows.values():
        row["extension_runs"] = totals[row["extension"]]

    # Combined eviction view: every row counts runs where the class was
    # present at S6, regardless of extension.
    combined: dict[str, dict[str, Any]] = {}
    for (_ext, type_), row in rows.items():
        agg = combined.setdefault(
            type_,
            {
                "extension": "ALL",
                "type": type_,
                "type_label": row["type_label"],
                "runs": 0,
                "operations": {s: 0 for s in EVICTION_STAGES},
                "survived": 0,
                "max_confidence": "unattributed",
            },
        )
        agg["runs"] += row["runs"]
        agg["survived"] += row["survived"]
        for stage in EVICTION_STAGES:
            agg["operations"][stage] += row["operations"][stage]
        if CONFIDENCE_ORDER[row["max_confidence"]] > CONFIDENCE_ORDER[
            agg["max_confidence"]
        ]:
            agg["max_confidence"] = row["max_confidence"]

    ordered = sorted(
        rows.values(),
        key=lambda r: (
            list(TYPE_LABELS).index(r["type"]),
            list(totals).index(r["extension"]) if r["extension"] in totals else 99,
        ),
    )
    ordered_combined = sorted(
        combined.values(),
        key=lambda r: list(TYPE_LABELS).index(r["type"]),
    )
    return {
        "stages": EVICTION_STAGES,
        "labels": EVICTION_LABELS,
        "rows": ordered,
        "combined": ordered_combined,
        "totals": totals,
    }


def detection_summary(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per-run class-level detection for evaluation."""
    out = []
    for run in runs:
        detected = {
            t["type"]
            for t in run["tracks"]
            if t["is_residual"] and t["confidence"] in STRONG
        }
        out.append(
            {
                "run_label": run["run_label"],
                "extension": run["extension"],
                "detected": sorted(detected),
                "strong_count": len([t for t in run["tracks"] if t["confidence"] in STRONG]),
                "possible_count": len([t for t in run["tracks"] if t["confidence"] == "possible"]),
                "unattributed_count": len(
                    [t for t in run["tracks"] if t["confidence"] == "unattributed"]
                ),
            }
        )
    return out
