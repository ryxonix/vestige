from __future__ import annotations

"""Real-extension acquisition and manifest inspection.

This module deliberately does not execute extension code. It only accepts an
unpacked folder, a CRX/zip, or a Chrome Web Store id, normalises it into a
scan directory, and extracts facts from the manifest.
"""

import base64
import hashlib
import io
import json
import re
import shutil
import struct
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CWS_ID_RE = re.compile(r"^[a-p]{32}$")
CWS_DOWNLOAD = (
    "https://clients2.google.com/service/update2/crx"
    "?response=redirect&os=win&arch=x86_64&os_arch=x86_64&nacl_arch=x86-64"
    "&prod=chromiumcrx&prodchannel=unknown&prodversion=130.0.0.0"
    "&acceptformat=crx2,crx3&x=id%3D{extension_id}%26uc"
)


class AcquireError(RuntimeError):
    pass


@dataclass
class ExtensionBundle:
    directory: Path
    manifest: dict[str, Any]
    source_kind: str
    source_value: str
    extension_id: str | None = None
    public_key: str | None = None
    tree_hash: str = ""
    icon: Path | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return str(self.manifest.get("name") or "Unnamed extension")

    @property
    def version(self) -> str:
        return str(self.manifest.get("version") or "")

    @property
    def description(self) -> str:
        return str(self.manifest.get("description") or "")

    @property
    def manifest_version(self) -> int:
        try:
            return int(self.manifest.get("manifest_version") or 0)
        except (TypeError, ValueError):
            return 0

    @property
    def permissions(self) -> list[str]:
        return _string_list(self.manifest.get("permissions"))

    @property
    def optional_permissions(self) -> list[str]:
        return _string_list(self.manifest.get("optional_permissions"))

    @property
    def host_permissions(self) -> list[str]:
        return _string_list(self.manifest.get("host_permissions"))

    @property
    def content_matches(self) -> list[str]:
        out: list[str] = []
        for entry in self.manifest.get("content_scripts") or []:
            if isinstance(entry, dict):
                out.extend(_string_list(entry.get("matches")))
        return _dedupe(out)

    @property
    def all_matches(self) -> list[str]:
        return _dedupe(self.content_matches + self.host_permissions)

    @property
    def service_worker(self) -> str | None:
        background = self.manifest.get("background")
        if isinstance(background, dict):
            return background.get("service_worker") or background.get("page")
        return None

    @property
    def options_page(self) -> str | None:
        options = self.manifest.get("options_ui")
        if isinstance(options, dict) and options.get("page"):
            return str(options["page"])
        if self.manifest.get("options_page"):
            return str(self.manifest["options_page"])
        return None

    @property
    def popup(self) -> str | None:
        action = self.manifest.get("action")
        if isinstance(action, dict) and action.get("default_popup"):
            return str(action["default_popup"])
        browser_action = self.manifest.get("browser_action")
        if isinstance(browser_action, dict) and browser_action.get("default_popup"):
            return str(browser_action["default_popup"])
        return None

    def to_public_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "manifest_version": self.manifest_version,
            "extension_id": self.extension_id,
            "source_kind": self.source_kind,
            "source_value": self.source_value,
            "tree_hash": self.tree_hash,
            "permissions": self.permissions,
            "optional_permissions": self.optional_permissions,
            "host_permissions": self.host_permissions,
            "content_matches": self.content_matches,
            "all_matches": self.all_matches,
            "service_worker": self.service_worker,
            "options_page": self.options_page,
            "popup": self.popup,
            "warnings": self.warnings,
            "manifest": self.manifest,
        }


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, (str, int, float))]


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            out.append(value)
    return out


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while pos < len(buf):
        byte = buf[pos]
        pos += 1
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, pos
        shift += 7
        if shift > 70:
            raise AcquireError("invalid varint in CRX header")
    raise AcquireError("truncated CRX header")


def _protobuf_fields(buf: bytes):
    pos = 0
    while pos < len(buf):
        key, pos = _read_varint(buf, pos)
        number = key >> 3
        wire = key & 7
        if wire == 0:
            value, pos = _read_varint(buf, pos)
            yield number, wire, value
        elif wire == 2:
            length, pos = _read_varint(buf, pos)
            if pos + length > len(buf):
                raise AcquireError("truncated protobuf field")
            value = buf[pos : pos + length]
            pos += length
            yield number, wire, value
        elif wire == 1:
            if pos + 8 > len(buf):
                raise AcquireError("truncated fixed64")
            yield number, wire, buf[pos : pos + 8]
            pos += 8
        elif wire == 5:
            if pos + 4 > len(buf):
                raise AcquireError("truncated fixed32")
            yield number, wire, buf[pos : pos + 4]
            pos += 4
        else:
            raise AcquireError(f"unsupported protobuf wire type {wire}")


def _crx3_header(header: bytes) -> tuple[list[str], bytes | None]:
    """Return (base64 public keys, raw crx id) from a CRX3 header.

    A CRX3 header can carry several proofs: the publisher key and the
    extension's own key. The extension id is derived from the latter, so callers
    must compare every key against the embedded id rather than taking the first.
    """
    public_keys: list[str] = []
    crx_id: bytes | None = None
    for number, wire, value in _protobuf_fields(header):
        if number in (2, 3) and wire == 2:
            # AsymmetricKeyProof { public_key = 1; signature = 2; }
            for sub_number, sub_wire, sub_value in _protobuf_fields(value):
                if sub_number == 1 and sub_wire == 2:
                    public_keys.append(base64.b64encode(sub_value).decode("ascii"))
        elif number == 10000 and wire == 2:
            # SignedData { crx_id = 1; }
            for sub_number, sub_wire, sub_value in _protobuf_fields(value):
                if sub_number == 1 and sub_wire == 2:
                    crx_id = sub_value
    return public_keys, crx_id


def _id_from_raw_crx_id(raw: bytes) -> str:
    alphabet = "abcdefghijklmnop"
    return "".join(alphabet[b >> 4] + alphabet[b & 0x0F] for b in raw[:16])


def _id_from_public_key(key_b64: str) -> str:
    digest = hashlib.sha256(base64.b64decode(key_b64)).hexdigest()[:32]
    return "".join(chr(ord("a") + int(ch, 16)) for ch in digest)


def parse_crx(data: bytes) -> tuple[bytes, str | None, str | None]:
    """Return (zip bytes, base64 public key, extension id)."""
    if len(data) < 12 or data[:4] != b"Cr24":
        raise AcquireError("not a CRX file (missing Cr24 magic)")
    version = struct.unpack_from("<I", data, 4)[0]
    if version == 3:
        header_size = struct.unpack_from("<I", data, 8)[0]
        header_end = 12 + header_size
        if header_end > len(data):
            raise AcquireError("truncated CRX3 header")
        keys, raw_id = _crx3_header(data[12:header_end])
        embedded_id = (
            _id_from_raw_crx_id(raw_id) if raw_id and len(raw_id) >= 16 else None
        )
        key_b64 = None
        ext_id = embedded_id
        for key in keys:
            derived = _id_from_public_key(key)
            if embedded_id is None or derived == embedded_id:
                key_b64 = key
                ext_id = derived
                break
        if key_b64 is None and keys:
            # No proof matched the embedded id: keep the first key but do not
            # silently substitute a different id for the signed one.
            derived = _id_from_public_key(keys[0])
            if embedded_id is not None:
                raise AcquireError("CRX public key does not match embedded extension id")
            key_b64 = keys[0]
            ext_id = derived
        return data[header_end:], key_b64, ext_id
    if version == 2:
        if len(data) < 16:
            raise AcquireError("truncated CRX2 header")
        key_len, sig_len = struct.unpack_from("<II", data, 8)
        key_start = 16
        key_end = key_start + key_len
        zip_start = key_end + sig_len
        if zip_start > len(data):
            raise AcquireError("truncated CRX2 payload")
        key = data[key_start:key_end]
        key_b64 = base64.b64encode(key).decode("ascii") if key else None
        ext_id = _id_from_public_key(key_b64) if key_b64 else None
        return data[zip_start:], key_b64, ext_id
    raise AcquireError(f"unsupported CRX version {version}")


def _safe_extract(zip_bytes: bytes, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        for info in archive.infolist():
            name = info.filename.replace("\\", "/")
            if name.startswith("/") or ".." in Path(name).parts:
                raise AcquireError(f"unsafe path in archive: {name}")
            target = destination / name
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)


def _find_manifest_root(directory: Path) -> Path:
    if (directory / "manifest.json").exists():
        return directory
    candidates = [p.parent for p in directory.rglob("manifest.json")]
    if not candidates:
        raise AcquireError("archive does not contain a manifest.json")
    # Prefer the shallowest manifest.
    candidates.sort(key=lambda p: len(p.relative_to(directory).parts))
    return candidates[0]


def _copy_tree(source: Path, destination: Path) -> None:
    ignore = shutil.ignore_patterns(
        ".git", "node_modules", "__pycache__", ".pytest_cache", "*.pyc", ".DS_Store"
    )
    shutil.copytree(source, destination, ignore=ignore, dirs_exist_ok=True)


def _tree_hash(directory: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in directory.rglob("*") if p.is_file()):
        rel = path.relative_to(directory).as_posix()
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return "sha256:" + digest.hexdigest()


def _pick_icon(directory: Path, manifest: dict[str, Any]) -> Path | None:
    icons = manifest.get("icons")
    if isinstance(icons, dict) and icons:
        try:
            best = max(icons.items(), key=lambda item: int(item[0]))
            candidate = directory / str(best[1])
            if candidate.is_file():
                return candidate
        except (TypeError, ValueError):
            pass
    for candidate in (directory / "icon.png", directory / "icon128.png", directory / "icon48.png"):
        if candidate.is_file():
            return candidate
    return None


def _localise_manifest(manifest: dict[str, Any], directory: Path) -> None:
    """Resolve __MSG_key__ placeholders for user-facing manifest strings."""
    fields = ["name", "short_name", "description"]
    has_placeholder = any(
        isinstance(manifest.get(key), str) and "__MSG_" in manifest[key] for key in fields
    )
    default_locale = manifest.get("default_locale")
    if not has_placeholder:
        return
    if not isinstance(default_locale, str) or not default_locale:
        return
    messages_path = directory / "_locales" / default_locale / "messages.json"
    try:
        messages = json.loads(messages_path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(messages, dict):
        return
    lookup = {str(key).lower(): value for key, value in messages.items()}
    pattern = re.compile(r"__MSG_([A-Za-z0-9_@]+)__", re.IGNORECASE)

    def resolve(value: Any) -> Any:
        if not isinstance(value, str):
            return value

        def replace(match: re.Match[str]) -> str:
            entry = lookup.get(match.group(1).lower())
            if isinstance(entry, dict):
                message = entry.get("message")
                if isinstance(message, str):
                    return message
            return match.group(0)

        return pattern.sub(replace, value)

    for key in ("name", "short_name", "description"):
        if key in manifest:
            manifest[key] = resolve(manifest[key])
    for key in ("action", "browser_action"):
        action = manifest.get(key)
        if isinstance(action, dict) and "default_title" in action:
            action["default_title"] = resolve(action["default_title"])


def _normalise_directory(
    directory: Path,
    *,
    source_kind: str,
    source_value: str,
    public_key: str | None,
    extension_id: str | None,
    warnings: list[str],
) -> ExtensionBundle:
    manifest_path = directory / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text("utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AcquireError(f"invalid manifest.json: {exc}") from exc
    if not isinstance(manifest, dict):
        raise AcquireError("manifest.json must contain an object")
    _localise_manifest(manifest, directory)
    if any(
        isinstance(manifest.get(key), str) and "__MSG_" in manifest.get(key, "")
        for key in ("name", "description")
    ):
        warnings.append("Manifest display strings could not be localised; raw message keys are shown.")
    if public_key:
        manifest["key"] = public_key
    elif not manifest.get("key"):
        warnings.append(
            "No manifest key. The runtime will assign an unpacked id; "
            "store-installed id may differ."
        )
    else:
        public_key = str(manifest["key"])
        extension_id = _id_from_public_key(public_key)
    # A manifest key is what preserves the runtime id when loading unpacked.
    if public_key and not manifest.get("key"):
        manifest["key"] = public_key
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    manifest_version = int(manifest.get("manifest_version") or 0)
    if manifest_version not in (2, 3):
        warnings.append(f"Unsupported manifest_version={manifest_version}; scan may fail.")
    if manifest_version == 2:
        warnings.append("Manifest V2 extensions are outside the tested MV3 target.")
    return ExtensionBundle(
        directory=directory,
        manifest=manifest,
        source_kind=source_kind,
        source_value=source_value,
        extension_id=extension_id,
        public_key=public_key,
        tree_hash=_tree_hash(directory),
        icon=_pick_icon(directory, manifest),
        warnings=warnings,
    )


def _download_crx(extension_id: str) -> bytes:
    url = CWS_DOWNLOAD.format(extension_id=extension_id)
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/130.0.0.0 Safari/537.36"
            )
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read()
    except Exception as exc:  # noqa: BLE001 - surfaced to the UI
        raise AcquireError(f"Chrome Web Store download failed: {exc}") from exc
    if len(data) < 16 or data[:4] != b"Cr24":
        raise AcquireError("Chrome Web Store returned an unexpected payload")
    return data


def _source_id(value: str) -> str | None:
    stripped = value.strip()
    if CWS_ID_RE.match(stripped):
        return stripped
    parsed = urllib.parse.urlparse(stripped)
    if parsed.scheme in ("http", "https"):
        query = urllib.parse.parse_qs(parsed.query)
        for candidate in query.get("id", []):
            if CWS_ID_RE.match(candidate):
                return candidate
        for segment in reversed([s for s in parsed.path.split("/") if s]):
            if CWS_ID_RE.match(segment):
                return segment
    return None


def acquire(source: str, destination: Path) -> ExtensionBundle:
    """Acquire an extension from a folder, archive, CRX or CWS id.

    ``destination`` is created and receives the normalised extension at
    ``destination/extension``.
    """
    raw = source.strip().strip('"')
    if not raw:
        raise AcquireError("extension source is empty")
    destination.mkdir(parents=True, exist_ok=True)
    extension_dir = destination / "extension"
    warnings: list[str] = []

    candidate = Path(raw).expanduser()
    if candidate.exists():
        if candidate.is_dir():
            _copy_tree(candidate, extension_dir)
            return _normalise_directory(
                extension_dir,
                source_kind="folder",
                source_value=str(candidate),
                public_key=None,
                extension_id=None,
                warnings=warnings,
            )
        if candidate.suffix.lower() == ".crx":
            data = candidate.read_bytes()
            zip_bytes, public_key, ext_id = parse_crx(data)
            _safe_extract(zip_bytes, extension_dir)
            root = _find_manifest_root(extension_dir)
            if root != extension_dir:
                nested = destination / "extension-root"
                _copy_tree(root, nested)
                shutil.rmtree(extension_dir, ignore_errors=True)
                extension_dir = nested
            return _normalise_directory(
                extension_dir,
                source_kind="crx",
                source_value=str(candidate),
                public_key=public_key,
                extension_id=ext_id,
                warnings=warnings,
            )
        if candidate.suffix.lower() in (".zip", ".xpi"):
            _safe_extract(candidate.read_bytes(), extension_dir)
            root = _find_manifest_root(extension_dir)
            if root != extension_dir:
                nested = destination / "extension-root"
                _copy_tree(root, nested)
                shutil.rmtree(extension_dir, ignore_errors=True)
                extension_dir = nested
            return _normalise_directory(
                extension_dir,
                source_kind="zip",
                source_value=str(candidate),
                public_key=None,
                extension_id=None,
                warnings=warnings,
            )
        if candidate.suffix.lower() == ".json" and candidate.name == "manifest.json":
            _copy_tree(candidate.parent, extension_dir)
            return _normalise_directory(
                extension_dir,
                source_kind="folder",
                source_value=str(candidate.parent),
                public_key=None,
                extension_id=None,
                warnings=warnings,
            )
        raise AcquireError(f"unsupported extension source: {candidate.suffix or 'file'}")

    ext_id = _source_id(raw)
    if not ext_id:
        raise AcquireError(
            "source is neither an existing folder/file nor a Chrome Web Store id/URL"
        )
    data = _download_crx(ext_id)
    zip_bytes, public_key, embedded_id = parse_crx(data)
    _safe_extract(zip_bytes, extension_dir)
    root = _find_manifest_root(extension_dir)
    if root != extension_dir:
        nested = destination / "extension-root"
        _copy_tree(root, nested)
        shutil.rmtree(extension_dir, ignore_errors=True)
        extension_dir = nested
    bundle = _normalise_directory(
        extension_dir,
        source_kind="cws",
        source_value=ext_id,
        public_key=public_key,
        extension_id=embedded_id or ext_id,
        warnings=warnings,
    )
    if bundle.extension_id and bundle.extension_id != ext_id:
        bundle.warnings.append(
            f"Store id {ext_id} differs from CRX id {bundle.extension_id}; using CRX id."
        )
    return bundle


def inspect_only(source: str, destination: Path) -> ExtensionBundle:
    """Acquire and inspect without launching a browser."""
    return acquire(source, destination)


def capabilities(bundle: ExtensionBundle) -> list[dict[str, str]]:
    """Factual capability labels, not a risk score."""
    checks = [
        ("<all_urls>", "Reads and modifies every site", "broad-hosts"),
        ("cookies", "Reads and writes cookies", "cookies"),
        ("scripting", "Injects scripts programmatically", "scripting"),
        ("tabs", "Reads tab URLs and titles", "tabs"),
        ("history", "Reads browsing history", "history"),
        ("downloads", "Controls downloads", "downloads"),
        ("management", "Manages other extensions", "management"),
        ("debugger", "Attaches the debugger", "debugger"),
        ("nativeMessaging", "Talks to native applications", "native"),
        ("proxy", "Controls proxy settings", "proxy"),
        ("privacy", "Changes privacy settings", "privacy"),
        ("webRequest", "Observes network requests", "webrequest"),
        ("declarativeNetRequest", "Blocks or rewrites requests", "dnr"),
        ("clipboardRead", "Reads the clipboard", "clipboard"),
    ]
    haystack = set(bundle.permissions) | set(bundle.host_permissions) | set(bundle.all_matches)
    out = []
    for token, label, key in checks:
        if token in haystack:
            out.append({"key": key, "label": label, "token": token})
    return out
