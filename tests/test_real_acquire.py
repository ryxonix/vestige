from __future__ import annotations

import base64
import json
import zipfile
from pathlib import Path

import pytest

from vestige.config import extension_id
from vestige.real.acquire import (
    AcquireError,
    ExtensionBundle,
    _crx3_header,
    _id_from_public_key,
    acquire,
)
from vestige.real.triggers import match_pattern_to_url, plan_triggers

ROOT = Path(__file__).resolve().parents[1]
E_COMBINED = ROOT / "extensions" / "e_combined"


def _varint(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _field(number: int, payload: bytes) -> bytes:
    return _varint((number << 3) | 2) + _varint(len(payload)) + payload


def _write_extension(directory: Path, manifest: dict, files: dict[str, str] | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    for name, content in (files or {}).items():
        target = directory / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    return directory


def test_controlled_manifest_key_matches_id() -> None:
    manifest = json.loads((E_COMBINED / "manifest.json").read_text("utf-8"))
    assert _id_from_public_key(manifest["key"]) == extension_id("e_combined")


def test_acquire_folder_resolves_localised_strings(tmp_path: Path) -> None:
    source = _write_extension(
        tmp_path / "localised",
        {
            "manifest_version": 3,
            "name": "__MSG_extName__",
            "description": "__MSG_extDesc__",
            "version": "1.2.3",
            "default_locale": "en",
            "host_permissions": ["https://example.com/*"],
            "background": {"service_worker": "sw.js"},
        },
        {
            "_locales/en/messages.json": json.dumps(
                {
                    "extName": {"message": "Localised name"},
                    "extDesc": {"message": "Localised description"},
                }
            ),
            "sw.js": "// worker",
        },
    )
    bundle = acquire(str(source), tmp_path / "out")

    assert bundle.source_kind == "folder"
    assert bundle.name == "Localised name"
    assert bundle.description == "Localised description"
    assert bundle.manifest_version == 3
    assert bundle.service_worker == "sw.js"
    assert bundle.tree_hash.startswith("sha256:")
    assert any("No manifest key" in warning for warning in bundle.warnings)


def test_acquire_reports_unresolved_localisation(tmp_path: Path) -> None:
    source = _write_extension(
        tmp_path / "miss",
        {
            "manifest_version": 3,
            "name": "__MSG_missing__",
            "version": "1.0",
            "default_locale": "en",
        },
    )
    bundle = acquire(str(source), tmp_path / "out")

    assert bundle.name == "__MSG_missing__"
    assert any("could not be localised" in warning for warning in bundle.warnings)


def test_acquire_rejects_zip_slip(tmp_path: Path) -> None:
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("manifest.json", json.dumps({"manifest_version": 3, "name": "x", "version": "1"}))
        handle.writestr("../escape.txt", "no")

    with pytest.raises(AcquireError, match="unsafe path"):
        acquire(str(archive), tmp_path / "out")


def test_crx3_header_finds_proof_matching_embedded_id() -> None:
    publisher = b"publisher-key-material"
    extension = b"extension-key-material"
    raw_id = bytes(range(16))
    header = (
        _field(2, _field(1, publisher) + _field(2, b"signature"))
        + _field(2, _field(1, extension) + _field(2, b"signature"))
        + _field(10000, _field(1, raw_id))
    )

    keys, extracted_id = _crx3_header(header)

    assert [base64.b64decode(key) for key in keys] == [publisher, extension]
    assert extracted_id == raw_id


def test_match_pattern_to_url_normalises_hosts() -> None:
    assert match_pattern_to_url("<all_urls>") == "https://vestige.test/"
    assert match_pattern_to_url("*://*.example.com/path/*") == "https://probe.example.com/path/probe"
    assert match_pattern_to_url("http://localhost/*") == "http://localhost/probe"
    assert match_pattern_to_url("https://site.test") == "https://site.test/"
    assert match_pattern_to_url("file:///etc/passwd") is None
    assert match_pattern_to_url("not-a-pattern") is None


def test_plan_triggers_is_bounded_and_deduplicated(tmp_path: Path) -> None:
    bundle = ExtensionBundle(
        directory=tmp_path,
        manifest={
            "manifest_version": 3,
            "name": "plan",
            "version": "1",
            "host_permissions": [
                "https://vestige.test/",
                "https://vestige.test/",
                "http://localhost/*",
                "https://*.example.com/*",
            ],
        },
        source_kind="folder",
        source_value=str(tmp_path),
    )

    pages = plan_triggers(bundle, limit=4)

    assert pages[0].url == "https://vestige.test/"
    assert len(pages) == 3
    assert len({page.url for page in pages}) == 3
    assert any(page.url.startswith("http://localhost/") for page in pages)
    assert any(page.host == "probe.example.com" for page in pages)


def test_plan_triggers_falls_back_for_unsupported_patterns(tmp_path: Path) -> None:
    bundle = ExtensionBundle(
        directory=tmp_path,
        manifest={
            "manifest_version": 3,
            "name": "unsupported",
            "version": "1",
            "host_permissions": ["file:///*", "ftp://example.com/*"],
        },
        source_kind="folder",
        source_value=str(tmp_path),
    )

    pages = plan_triggers(bundle, limit=2)

    assert [page.url for page in pages] == ["https://vestige.test/"]
