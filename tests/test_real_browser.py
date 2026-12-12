from __future__ import annotations

import threading

from vestige.real.browser import ChromiumSession


def registry_session(
    registrations: dict[str, dict[str, object]],
    versions: dict[str, dict[str, object]],
) -> ChromiumSession:
    session = object.__new__(ChromiumSession)
    session._sw_lock = threading.Lock()
    session._sw_registrations = registrations
    session._sw_versions = versions
    return session


def test_versionless_registration_is_not_counted_as_evidence() -> None:
    # Chromium can emit a registration without a version when installation is
    # interrupted. A bare scope used to become a persistent residue artifact.
    session = registry_session(
        {"r1": {"registrationId": "r1", "scopeURL": "http://127.0.0.1/"}},
        {},
    )
    assert session.service_workers() == []


def test_registration_versions_are_matched_and_origin_filtered() -> None:
    session = registry_session(
        {
            "r1": {"registrationId": "r1", "scopeURL": "http://127.0.0.1/"},
            "r2": {"registrationId": "r2", "scopeURL": "http://localhost/"},
        },
        {
            "v1": {
                "versionId": "v1",
                "registrationId": "r1",
                "status": "activated",
                "scriptURL": "http://127.0.0.1/sw.js",
            }
        },
    )
    workers = session.service_workers("http://127.0.0.1")
    assert workers == [
        {
            "scope": "http://127.0.0.1/",
            "active": {"scriptURL": "http://127.0.0.1/sw.js", "state": "activated"},
            "waiting": None,
            "installing": None,
        }
    ]
    assert session.service_workers("http://localhost") == []
