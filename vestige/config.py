from __future__ import annotations

import base64
import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SITE_HOST = "127.0.0.1"
SITE_PORT = 8765
ORIGIN = f"http://{SITE_HOST}:{SITE_PORT}"
SITE_URL = f"{ORIGIN}/"
ORACLE_URL = f"{ORIGIN}/oracle"

STAGES = ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7a", "S7b", "S7c", "S7d", "S7"]
POST_REMOVAL_STAGES = ["S3", "S4", "S5", "S6", "S7a", "S7b", "S7c", "S7d", "S7"]
EARLY_STAGES = ["S1", "S2"]
SELECTIVE_STAGES = ["S7a", "S7b", "S7c", "S7d"]
FINAL_CLEAR_STAGE = "S7"

# Selective recovery operations, in order.  S7 clears whatever remains.
EVICTION_STAGES = ["S7a", "S7b", "S7c", "S7d", "S7"]
EVICTION_LABELS = {
    "S7a": "cookies only",
    "S7b": "localStorage + IndexedDB",
    "S7c": "service-worker unregister",
    "S7d": "CacheStorage only",
    "S7": "all remaining site data",
}
CLEAR_STORAGE_TYPES = {
    "S7a": "cookies",
    "S7b": "local_storage,indexeddb",
    "S7c": "service_workers",
    "S7d": "cache_storage",
    "S7": "all",
}
# Content-script tag used by each extension.  The synthetic page exposes a
# per-tag canary so dual-extension runs can distinguish the writers.
EXTENSION_TAGS = {
    "a_dom": "a",
    "b_storage": "b",
    "c_cookie": "c",
    "d_sw": "d",
    "e_combined": "e",
    "control": "control",
}

# The five controlled extensions plus the no-write control.  Expected classes
# are used only by the evaluator; the detector never reads them.
@dataclass(frozen=True)
class ExtensionSpec:
    slug: str
    name: str
    expected: tuple[str, ...]
    description: str

    @property
    def directory(self) -> Path:
        return ROOT / "extensions" / self.slug


EXTENSIONS: dict[str, ExtensionSpec] = {
    "a_dom": ExtensionSpec(
        "a_dom",
        "Vestige A - DOM and live injected script",
        ("dom_node", "injected_script"),
        "Injects a page-world heartbeat that keeps running in the live tab after removal.",
    ),
    "b_storage": ExtensionSpec(
        "b_storage",
        "Vestige B - localStorage and IndexedDB",
        ("local_storage", "indexeddb"),
        "Writes canary-bearing page-origin web storage.",
    ),
    "c_cookie": ExtensionSpec(
        "c_cookie",
        "Vestige C - cookies",
        ("cookie",),
        "Writes a script cookie and an HttpOnly cookie through chrome.cookies.",
    ),
    "d_sw": ExtensionSpec(
        "d_sw",
        "Vestige D - service worker and CacheStorage",
        ("dom_node", "service_worker", "cache_storage"),
        "Injects a page-world registration for a site-served service worker.",
    ),
    "e_combined": ExtensionSpec(
        "e_combined",
        "Vestige E - combined",
        (
            "dom_node",
            "injected_script",
            "local_storage",
            "indexeddb",
            "cookie",
            "service_worker",
            "cache_storage",
        ),
        "Performs all residual writes in one removal experiment.",
    ),
    "control": ExtensionSpec(
        "control",
        "Vestige Control - no persistent writes",
        (),
        "Same permissions and oracle path, but intentionally leaves no residual state.",
    ),
}

CONFIDENCE_ORDER = {"unattributed": 0, "possible": 1, "probable": 2, "confirmed": 3}
CONFIDENCE_LABEL = {
    "confirmed": "Confirmed",
    "probable": "Probable",
    "possible": "Possible",
    "unattributed": "Unattributed",
}
ATTRIBUTABLE = {"confirmed", "probable", "possible"}
STRONG = {"confirmed", "probable"}


def extension_id_from_key(key_b64: str) -> str:
    """Derive the Chrome extension ID from a manifest public key."""
    der = base64.b64decode(key_b64)
    digest = hashlib.sha256(der).hexdigest()[:32]
    return "".join(chr(ord("a") + int(ch, 16)) for ch in digest)


def extension_id(slug: str) -> str:
    import json

    manifest = json.loads((EXTENSIONS[slug].directory / "manifest.json").read_text("utf-8"))
    return extension_id_from_key(manifest["key"])


def data_root() -> Path:
    override = os.environ.get("VESTIGE_DATA_DIR")
    return Path(override).resolve() if override else ROOT / "data"


def chromium_executable() -> str | None:
    return os.environ.get("VESTIGE_CHROMIUM") or None
