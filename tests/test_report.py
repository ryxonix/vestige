from __future__ import annotations

from vestige.report import _render_runs


def test_render_runs_keeps_expected_classes_as_names():
    run = {
        "extension": "e_combined",
        "run_label": "e_combined-r1",
        "status": "ok",
        "extensions": ["e_combined"],
        "oracle_event_count": 8,
        "liveness": {"__VESTIGE_E__": {"alive_after_uninstall": True}},
        "tracks": [
            {
                "type": "dom_node",
                "is_residual": True,
                "confidence": "confirmed",
                "attributed_extension": "e_combined",
            }
        ],
    }
    html = _render_runs([run])
    assert "cache_storage, cookie" in html
    assert "c, a, c, h, e, _, s, t" not in html
    assert "live orphan" in html


def test_render_runs_prefixes_dual_writer_classes():
    run = {
        "extension": "a_dom+e_combined",
        "run_label": "a_dom+e_combined-r1",
        "status": "ok",
        "extensions": ["a_dom", "e_combined"],
        "oracle_event_count": 14,
        "liveness": {
            "__VESTIGE_A__": {"alive_after_uninstall": True},
            "__VESTIGE_E__": {"alive_after_uninstall": True},
        },
        "tracks": [
            {
                "type": "dom_node",
                "is_residual": True,
                "confidence": "confirmed",
                "attributed_extension": "a_dom",
            },
            {
                "type": "local_storage",
                "is_residual": True,
                "confidence": "confirmed",
                "attributed_extension": "e_combined",
            },
        ],
    }
    html = _render_runs([run])
    assert "a_dom:dom_node" in html
    assert "e_combined:local_storage" in html
    assert "writers: a_dom + e_combined" in html
