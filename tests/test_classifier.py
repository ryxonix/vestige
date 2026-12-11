from __future__ import annotations

from vestige.config import STAGES
from vestige.diff import build_tracks, classify_run, eviction_matrix, matrix
from vestige.evaluate import evaluate


def _artifact(type_, key, value, *, container="c", meta=None):
    return {
        "type": type_,
        "origin": "http://127.0.0.1:8765",
        "container": container,
        "key": key,
        "value_preview": value,
        "value_hash": "sha256:test",
        "metadata": meta or {},
    }


def _empty():
    return {stage: {"stage": stage, "artifacts": []} for stage in STAGES}


def _snapshots(canary: str, run_id: str, *, include_after_clear: bool = False):
    stages = _empty()
    # Site-native baseline, present at S0 and after clear.
    stages["S0"]["artifacts"].append(_artifact("local_storage", "site_boot", "native"))
    stages["S7"]["artifacts"].append(_artifact("local_storage", "site_boot", "native"))
    for stage in ("S2", "S3", "S4", "S5", "S6"):
        stages[stage]["artifacts"].append(
            _artifact("local_storage", f"vstg_b_{run_id}", canary, container="localStorage")
        )
    if include_after_clear:
        stages["S7"]["artifacts"].append(
            _artifact("local_storage", f"vstg_b_{run_id}", canary, container="localStorage")
        )
    return stages


def test_confirmed_track_and_persistence_class():
    canary = "VSTG-test-canary"
    run_id = "abc123def456"
    run = {
        "run_label": "b_storage-r1",
        "extension": "b_storage",
        "extension_name": "Vestige B",
        "repeat": 1,
        "run_id": run_id,
        "canary": canary,
        "oracle_events": [{"artifact_class": "local_storage", "run_id": run_id}],
    }
    classified = classify_run(run, _snapshots(canary, run_id))
    target = next(t for t in classified["tracks"] if t["key"].startswith("vstg_b_"))
    assert target["confidence"] == "confirmed"
    assert target["is_residual"] is True
    assert target["persistence_class"] == "restart_persistent"
    assert target["survival_mask"] == "111100000"
    assert target["eviction_stage"] == "S7a"
    assert target["attributed_extension"] == "b_storage"
    assert "canary" in target["evidence"]
    assert "namespace+run_id" in target["evidence"]
    assert "oracle" in target["evidence"]

    baseline = next(t for t in classified["tracks"] if t["key"] == "site_boot")
    assert baseline["confidence"] == "unattributed"
    assert baseline["is_residual"] is False


def test_possible_without_namespace_or_oracle():
    canary = "VSTG-canary-only"
    run_id = "run123"
    snapshots = _empty()
    snapshots["S3"]["artifacts"].append(_artifact("cookie", "mystery", canary, container="cookiejar"))
    run = {
        "run_label": "x-r1",
        "extension": "x",
        "run_id": run_id,
        "canary": canary,
        "oracle_events": [],
    }
    classified = classify_run(run, snapshots)
    track = classified["tracks"][0]
    assert track["confidence"] == "possible"
    assert track["is_extension_attributable"] is False
    assert track["is_residual"] is True
    # A unique canary still names the writer, but without namespace/run-id or
    # oracle support the track remains only "possible" and cannot enter the
    # strong matrix.
    assert track["attributed_extension"] == "x"


def test_matrix_counts_once_per_run_not_per_track():
    canary = "VSTG-multi"
    run_id = "run999"
    snapshots = _empty()
    # Two distinct DOM tracks of the same class: the run must still count once.
    snapshots["S2"]["artifacts"] = [
        _artifact("dom_node", "vstg-a-marker", canary, container="div", meta={"run_id": run_id}),
        _artifact("dom_node", "vstg-a-script", canary, container="script", meta={"run_id": run_id}),
    ]
    for stage in ("S3", "S4", "S5", "S6"):
        snapshots[stage]["artifacts"] = [
            _artifact("dom_node", "vstg-a-marker", canary, container="div", meta={"run_id": run_id}),
            _artifact("dom_node", "vstg-a-script", canary, container="script", meta={"run_id": run_id}),
        ]
    run = {
        "run_label": "a_dom-r1",
        "extension": "a_dom",
        "run_id": run_id,
        "canary": canary,
        "oracle_events": [{"artifact_class": "dom_node"}],
    }
    classified = classify_run(run, snapshots)
    empty_snapshots = _empty()
    empty_run = {**run, "run_label": "a_dom-r2", "run_id": "empty-run"}
    empty_classified = classify_run(empty_run, empty_snapshots)
    data = matrix([classified, empty_classified])
    row = data["rows"][0]
    # The denominator is all successful runs, including repeats with no hit.
    assert row["runs"] == 2
    assert row["stages"]["S3"] == 1
    assert row["stages"]["S4"] == 1
    assert row["stages"]["S6"] == 1
    assert row["stages"]["S7"] == 0


def test_clear_resistant():
    canary = "VSTG-clear"
    run_id = "run777"
    snapshots = _snapshots(canary, run_id, include_after_clear=True)
    run = {
        "run_label": "b-storage-r1",
        "extension": "b_storage",
        "run_id": run_id,
        "canary": canary,
        "oracle_events": [{"artifact_class": "local_storage"}],
    }
    classified = classify_run(run, snapshots)
    target = next(t for t in classified["tracks"] if t["key"].startswith("vstg_b_"))
    assert target["persistence_class"] == "clear_resistant"
    assert target["survival_mask"] == "111100001"


def test_build_tracks_combines_value_changes():
    canary = "VSTG-live"
    run_id = "run555"
    snapshots = _empty()
    snapshots["S2"]["artifacts"].append(_artifact("dom_node", "vstg-a-marker", canary, container="div"))
    snapshots["S3"]["artifacts"].append(_artifact("dom_node", "vstg-a-marker", canary, container="div"))
    snapshots["S4"]["artifacts"].append(_artifact("dom_node", "vstg-a-marker", canary, container="div"))
    tracks = build_tracks(snapshots)
    assert len(tracks) == 1
    assert tracks[0].stages == {"S2", "S3", "S4"}


def test_selective_eviction_ordering():
    canary = "VSTG-evict"
    run_id = "run321"
    snapshots = _empty()
    tracks = [
        ("local_storage", "vstg_b_" + run_id, "localStorage", ("S2", "S3", "S4", "S5", "S6", "S7a")),
        ("cookie", "vstg_c_" + run_id, "cookie", ("S2", "S3", "S4", "S5", "S6")),
        ("cache_storage", "vstg-sw-" + run_id, "cache", ("S2", "S3", "S4", "S5", "S6", "S7a", "S7b", "S7c")),
        (
            "service_worker",
            "sw-" + run_id,
            "scope",
            ("S2", "S3", "S4", "S5", "S6", "S7a", "S7b"),
        ),
    ]
    for type_, key, container, present in tracks:
        for stage in present:
            snapshots[stage]["artifacts"].append(
                _artifact(type_, key, canary, container=container)
            )
    run = {
        "run_label": "b_storage-r1",
        "extension": "b_storage",
        "run_id": run_id,
        "canary": canary,
        "oracle_events": [
            {"artifact_class": t[0], "run_id": run_id} for t in tracks
        ],
    }
    classified = classify_run(run, snapshots)
    by_type = {t["type"]: t for t in classified["tracks"]}
    assert by_type["local_storage"]["eviction_stage"] == "S7b"
    assert by_type["cookie"]["eviction_stage"] == "S7a"
    assert by_type["cache_storage"]["eviction_stage"] == "S7d"
    assert by_type["service_worker"]["eviction_stage"] == "S7c"

    eviction = eviction_matrix([classified])
    rows = {(r["extension"], r["type"]): r for r in eviction["rows"]}
    assert rows[("b_storage", "local_storage")]["runs"] == 1
    assert rows[("b_storage", "local_storage")]["operations"]["S7b"] == 1
    assert rows[("b_storage", "cookie")]["operations"]["S7a"] == 1
    assert rows[("b_storage", "cache_storage")]["operations"]["S7d"] == 1
    assert rows[("b_storage", "service_worker")]["operations"]["S7c"] == 1


def test_dual_extension_canary_writer_attribution():
    run_id = "dual123"
    canary_b = "VSTG-B-dual-canary"
    canary_e = "VSTG-E-dual-canary"
    snapshots = _empty()
    snapshots["S0"]["artifacts"].append(_artifact("local_storage", "site_boot", "native"))
    for stage in ("S2", "S3", "S4", "S5", "S6"):
        snapshots[stage]["artifacts"].extend(
            [
                _artifact(
                    "local_storage",
                    f"vstg_b_{run_id}",
                    canary_b,
                    container="localStorage",
                ),
                _artifact(
                    "local_storage",
                    f"vstg_e_{run_id}",
                    canary_e,
                    container="localStorage",
                ),
                _artifact(
                    "cookie",
                    f"vstg_e_{run_id}_doc",
                    canary_e,
                    container="vstg_e_cookie",
                ),
            ]
        )
    run = {
        "run_label": "b_storage+e_combined-r1",
        "extension": "b_storage+e_combined",
        "extensions": ["b_storage", "e_combined"],
        "run_id": run_id,
        "canary": canary_b,
        "canaries": {"b_storage": canary_b, "e_combined": canary_e},
        "extension_ids": {"b_storage": "ext-b", "e_combined": "ext-e"},
        "oracle_events": [
            {"artifact_class": "local_storage", "canary": canary_b, "extension": "ext-b"},
            {"artifact_class": "local_storage", "canary": canary_e, "extension": "ext-e"},
            {"artifact_class": "cookie", "canary": canary_e, "extension": "ext-e"},
        ],
    }
    classified = classify_run(run, snapshots)
    b_track = next(t for t in classified["tracks"] if t["key"] == f"vstg_b_{run_id}")
    e_track = next(t for t in classified["tracks"] if t["key"] == f"vstg_e_{run_id}")
    e_cookie = next(t for t in classified["tracks"] if t["key"] == f"vstg_e_{run_id}_doc")
    assert b_track["attributed_extension"] == "b_storage"
    assert e_track["attributed_extension"] == "e_combined"
    assert e_cookie["attributed_extension"] == "e_combined"
    assert b_track["confidence"] == "confirmed"
    assert e_track["confidence"] == "confirmed"
    assert not any(t["ambiguous_canary"] for t in classified["tracks"])

    matrix_data = matrix([classified])
    rows = {(r["extension"], r["type"]): r for r in matrix_data["rows"]}
    assert rows[("b_storage", "local_storage")]["runs"] == 1
    assert rows[("e_combined", "local_storage")]["runs"] == 1
    assert rows[("e_combined", "cookie")]["runs"] == 1

    evaluation = evaluate([classified])
    assert evaluation["class_detection"]["fp"] == 0
    attribution = evaluation["attribution"]
    assert attribution["dual_runs"] == 1
    assert attribution["strong_tracks"] == 3
    assert attribution["unique_canary"] == 3
    assert attribution["purity"] == 1.0


def test_ambiguous_dual_canary_is_not_assigned():
    run_id = "dual999"
    canary_b = "VSTG-B-ambiguous"
    canary_e = "VSTG-E-ambiguous"
    snapshots = _empty()
    for stage in ("S2", "S3", "S4", "S5", "S6"):
        snapshots[stage]["artifacts"].append(
            _artifact(
                "local_storage",
                f"vstg_b_{run_id}",
                f"{canary_b} and {canary_e}",
                container="localStorage",
            )
        )
    run = {
        "run_label": "b_storage+e_combined-r1",
        "extension": "b_storage+e_combined",
        "extensions": ["b_storage", "e_combined"],
        "run_id": run_id,
        "canary": canary_b,
        "canaries": {"b_storage": canary_b, "e_combined": canary_e},
        "extension_ids": {"b_storage": "ext-b", "e_combined": "ext-e"},
        "oracle_events": [],
    }
    classified = classify_run(run, snapshots)
    track = classified["tracks"][0]
    assert track["ambiguous_canary"] is True
    assert track["attributed_extension"] is None
    assert track["confidence"] == "possible"
    # A two-canary blob cannot enter the strong matrix of either writer.
    assert matrix([classified])["rows"] == []


def test_track_removed_only_by_final_all_clear():
    canary = "VSTG-final-clear"
    run_id = "run654"
    snapshots = _empty()
    for stage in ("S2", "S3", "S4", "S5", "S6", "S7a", "S7b", "S7c", "S7d"):
        snapshots[stage]["artifacts"].append(
            _artifact("cookie", f"vstg_c_{run_id}", canary, container="cookiejar")
        )
    run = {
        "run_label": "c_cookie-r1",
        "extension": "c_cookie",
        "run_id": run_id,
        "canary": canary,
        "oracle_events": [{"artifact_class": "cookie", "run_id": run_id}],
    }
    classified = classify_run(run, snapshots)
    track = classified["tracks"][0]
    assert track["eviction_stage"] == "S7"
    assert track["eviction_label"] == "all remaining site data"

    eviction = eviction_matrix([classified])
    row = eviction["rows"][0]
    assert row["operations"]["S7"] == 1
    assert row["survived"] == 0

