from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_text(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def preview(value: Any, limit: int = 240) -> str:
    if isinstance(value, str):
        text = value
    else:
        text = canonical_json(value)
    text = text.replace("\n", "\\n")
    return text[:limit] + ("..." if len(text) > limit else "")


ARTIFACT_TYPES = [
    "dom_node",
    "injected_script",
    "local_storage",
    "session_storage",
    "indexeddb",
    "cookie",
    "cache_storage",
    "service_worker",
    "profile_file",
    "window_global",
]

TYPE_LABELS = {
    "dom_node": "Injected DOM node",
    "injected_script": "Live injected script/global",
    "local_storage": "localStorage",
    "session_storage": "sessionStorage",
    "indexeddb": "IndexedDB",
    "cookie": "Cookie",
    "cache_storage": "CacheStorage",
    "service_worker": "Service worker registration",
    "profile_file": "Profile file",
    "window_global": "Window global",
}


@dataclass
class Artifact:
    type: str
    origin: str
    container: str
    key: str
    value: Any
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.type not in ARTIFACT_TYPES:
            raise ValueError(f"unknown artifact type: {self.type}")

    @property
    def identity(self) -> str:
        return f"{self.type}|{self.origin}|{self.container}|{self.key}"

    @property
    def value_hash(self) -> str:
        return sha256_text(canonical_json(self.value))

    def to_dict(self) -> dict[str, Any]:
        value_preview = preview(self.value)
        return {
            "type": self.type,
            "origin": self.origin,
            "container": self.container,
            "key": self.key,
            "value_preview": value_preview,
            "value_hash": self.value_hash,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Artifact":
        return cls(
            type=data["type"],
            origin=data.get("origin", ""),
            container=data.get("container", ""),
            key=data.get("key", ""),
            value=data.get("value_preview", ""),
            metadata=data.get("metadata", {}),
        )


def stage_index(stage: str) -> int:
    from .config import STAGES

    return STAGES.index(stage)
