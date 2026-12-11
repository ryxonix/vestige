from __future__ import annotations

import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import ORIGIN, POST_REMOVAL_STAGES
from .model import Artifact, canonical_json, sha256_text

PAGE_COLLECT_JS = r"""
async () => {
  const out = {
    url: location.href,
    title: document.title,
    localStorage: [],
    sessionStorage: [],
    indexeddb: [],
    cache_storage: [],
    service_workers: [],
    dom: [],
    globals: [],
    errors: []
  };

  const req = (r) => new Promise((resolve, reject) => {
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error || new Error('request failed'));
  });

  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      out.localStorage.push({ key, value: localStorage.getItem(key) });
    }
  } catch (e) { out.errors.push('localStorage: ' + e); }

  try {
    for (let i = 0; i < sessionStorage.length; i++) {
      const key = sessionStorage.key(i);
      out.sessionStorage.push({ key, value: sessionStorage.getItem(key) });
    }
  } catch (e) { out.errors.push('sessionStorage: ' + e); }

  try {
    if (indexedDB.databases) {
      const dbs = await indexedDB.databases();
      for (const info of dbs) {
        if (!info.name) continue;
        let db;
        try {
          db = await new Promise((resolve, reject) => {
            const open = indexedDB.open(info.name);
            open.onsuccess = () => resolve(open.result);
            open.onerror = () => reject(open.error);
            open.onblocked = () => reject(new Error('blocked'));
          });
          for (const storeName of Array.from(db.objectStoreNames)) {
            const tx = db.transaction(storeName, 'readonly');
            const store = tx.objectStore(storeName);
            const keys = await req(store.getAllKeys());
            const values = await req(store.getAll());
            for (let i = 0; i < keys.length; i++) {
              out.indexeddb.push({
                database: info.name,
                store: storeName,
                key: keys[i],
                value: values[i]
              });
            }
          }
          db.close();
        } catch (e) {
          out.errors.push('indexedDB ' + info.name + ': ' + e);
          try { if (db) db.close(); } catch (_) {}
        }
      }
    }
  } catch (e) { out.errors.push('indexedDB.databases: ' + e); }

  try {
    if (self.caches) {
      for (const name of await caches.keys()) {
        const cache = await caches.open(name);
        for (const request of await cache.keys()) {
          let body = '';
          let status = 0;
          let headers = {};
          try {
            const response = await cache.match(request);
            if (response) {
              status = response.status;
              headers = Object.fromEntries(response.headers.entries());
              body = await response.text();
            }
          } catch (e) { out.errors.push('cache body: ' + e); }
          out.cache_storage.push({
            cache: name,
            url: request.url,
            status,
            headers,
            body
          });
        }
      }
    }
  } catch (e) { out.errors.push('CacheStorage: ' + e); }

  try {
    if (navigator.serviceWorker) {
      const registrations = await navigator.serviceWorker.getRegistrations();
      for (const registration of registrations) {
        out.service_workers.push({
          scope: registration.scope,
          active: registration.active ? {
            scriptURL: registration.active.scriptURL,
            state: registration.active.state
          } : null,
          waiting: registration.waiting ? {
            scriptURL: registration.waiting.scriptURL,
            state: registration.waiting.state
          } : null,
          installing: registration.installing ? {
            scriptURL: registration.installing.scriptURL,
            state: registration.installing.state
          } : null
        });
      }
    }
  } catch (e) { out.errors.push('serviceWorker: ' + e); }

  try {
    for (const el of document.querySelectorAll('[data-vstg-artifact]')) {
      const attrs = {};
      for (const attr of el.attributes) attrs[attr.name] = attr.value;
      out.dom.push({
        tag: el.tagName.toLowerCase(),
        id: el.id || '',
        selector: el.id ? '#' + el.id : el.tagName.toLowerCase() + '[data-vstg-artifact]',
        attrs,
        text: (el.textContent || '').slice(0, 500)
      });
    }
  } catch (e) { out.errors.push('dom: ' + e); }

  try {
    const state = {};
    for (const key of Object.keys(window)) {
      if (!key.startsWith('__VESTIGE_')) continue;
      if (key === '__VESTIGE_PAGE__') continue;
      const value = window[key];
      if (!value || typeof value !== 'object') continue;
      if (typeof value.ticks === 'number') {
        state[key] = {
          ticks: value.ticks,
          startedAt: value.startedAt,
          lastTickAt: value.lastTickAt,
          canary: value.canary,
          runId: value.runId || value.run_id
        };
      }
    }
    out.globals = state;
  } catch (e) { out.errors.push('globals: ' + e); }

  return out;
}
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash(value: Any) -> str:
    return sha256_text(canonical_json(value))


def _page_artifacts(data: dict[str, Any]) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    for item in data.get("localStorage", []):
        artifacts.append(
            Artifact(
                type="local_storage",
                origin=ORIGIN,
                container="localStorage",
                key=str(item.get("key", "")),
                value=str(item.get("value", "")),
            ).to_dict()
        )
    for item in data.get("sessionStorage", []):
        artifacts.append(
            Artifact(
                type="session_storage",
                origin=ORIGIN,
                container="sessionStorage",
                key=str(item.get("key", "")),
                value=str(item.get("value", "")),
            ).to_dict()
        )
    for item in data.get("indexeddb", []):
        database = str(item.get("database", ""))
        store = str(item.get("store", ""))
        key = item.get("key")
        value = item.get("value")
        artifacts.append(
            Artifact(
                type="indexeddb",
                origin=ORIGIN,
                container=f"{database}/{store}",
                key=canonical_json(key),
                value=value,
                metadata={"database": database, "store": store},
            ).to_dict()
        )
    for item in data.get("cache_storage", []):
        cache = str(item.get("cache", ""))
        url = str(item.get("url", ""))
        artifacts.append(
            Artifact(
                type="cache_storage",
                origin=ORIGIN,
                container=cache,
                key=url,
                value={
                    "body": item.get("body", ""),
                    "status": item.get("status"),
                    "headers": item.get("headers", {}),
                },
                metadata={"cache": cache},
            ).to_dict()
        )
    for item in data.get("service_workers", []):
        active = item.get("active") or item.get("waiting") or item.get("installing") or {}
        script_url = str(active.get("scriptURL", ""))
        scope = str(item.get("scope", ""))
        artifacts.append(
            Artifact(
                type="service_worker",
                origin=ORIGIN,
                container=scope,
                key=script_url or scope,
                value={
                    "scope": scope,
                    "active": item.get("active"),
                    "waiting": item.get("waiting"),
                    "installing": item.get("installing"),
                },
                metadata={"scope": scope, "state": active.get("state")},
            ).to_dict()
        )
    for item in data.get("dom", []):
        selector = str(item.get("selector", ""))
        artifacts.append(
            Artifact(
                type="dom_node",
                origin=ORIGIN,
                container=str(item.get("tag", "element")),
                key=selector,
                value={
                    "id": item.get("id", ""),
                    "attrs": item.get("attrs", {}),
                    "text": item.get("text", ""),
                },
                metadata={"selector": selector},
            ).to_dict()
        )
    for name, value in (data.get("globals") or {}).items():
        artifacts.append(
            Artifact(
                type="injected_script",
                origin=ORIGIN,
                container="window",
                key=name,
                value=value,
                metadata={"global": name},
            ).to_dict()
        )
    return artifacts


def _cookie_artifacts(cookies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    artifacts = []
    for cookie in cookies:
        name = str(cookie.get("name", ""))
        domain = str(cookie.get("domain", ""))
        path = str(cookie.get("path", "/"))
        if name == "":
            continue
        artifacts.append(
            Artifact(
                type="cookie",
                origin=ORIGIN,
                container=name,
                key=f"{domain}{path}",
                value=str(cookie.get("value", "")),
                metadata={
                    "domain": domain,
                    "path": path,
                    "httpOnly": bool(cookie.get("httpOnly")),
                    "secure": bool(cookie.get("secure")),
                    "sameSite": cookie.get("sameSite"),
                    "expires": cookie.get("expires"),
                },
            ).to_dict()
        )
    return artifacts


def _heartbeat_state(page) -> dict[str, dict[str, Any]]:
    try:
        return page.evaluate(
            """() => {
              const out = {};
              for (const key of Object.keys(window)) {
                if (!key.startsWith('__VESTIGE_')) continue;
                const value = window[key];
                if (value && typeof value === 'object' && typeof value.ticks === 'number') {
                  out[key] = { ticks: value.ticks, lastTickAt: value.lastTickAt };
                }
              }
              return out;
            }"""
        )
    except Exception:
        return {}


def collect_snapshot(
    context,
    page,
    *,
    stage: str,
    run: dict[str, Any],
    snapshot_dir: Path,
    origin: str = ORIGIN,
) -> dict[str, Any]:
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    started = time.time()
    try:
        data = page.evaluate(PAGE_COLLECT_JS)
    except Exception as exc:  # page may have been closed by a recovery step
        data = {
            "url": "",
            "localStorage": [],
            "sessionStorage": [],
            "indexeddb": [],
            "cache_storage": [],
            "service_workers": [],
            "dom": [],
            "globals": [],
            "errors": [f"page collect failed: {exc}"],
        }
        errors.append(f"page collect failed: {exc}")

    artifacts = _page_artifacts(data)
    try:
        cookies = context.cookies([origin])
    except Exception as exc:
        cookies = []
        errors.append(f"cookie collect failed: {exc}")
    artifacts.extend(_cookie_artifacts(cookies))

    liveness: dict[str, Any] = {}
    if stage in POST_REMOVAL_STAGES:
        before = _heartbeat_state(page)
        if before:
            time.sleep(1.15)
            after = _heartbeat_state(page)
            for key, old in before.items():
                new = after.get(key, {})
                delta = int(new.get("ticks", old.get("ticks", 0))) - int(old.get("ticks", 0))
                liveness[key] = {
                    "ticks_before": old.get("ticks", 0),
                    "ticks_after": new.get("ticks", old.get("ticks", 0)),
                    "delta": delta,
                    "alive_after_uninstall": delta > 0,
                    "last_tick_at": new.get("lastTickAt"),
                }

    service_workers = []
    try:
        for worker in context.service_workers:
            if worker.url.startswith("chrome-extension://"):
                service_workers.append(worker.url)
    except Exception:
        pass

    try:
        version = context.browser.version if context.browser else ""
    except Exception:
        try:
            version = page.evaluate("navigator.userAgent")
        except Exception:
            version = ""

    snapshot = {
        "batch_id": run.get("batch_id"),
        "run_label": run["run_label"],
        "run_id": run["run_id"],
        "stage": stage,
        "timestamp": _now(),
        "elapsed_seconds": round(time.time() - started, 3),
        "browser_version": version,
        "profile": run.get("profile"),
        "extension": run["extension"],
        "extension_id": run.get("extension_id"),
        "url": data.get("url", ""),
        "artifacts": artifacts,
        "meta": {
            "title": data.get("title", ""),
            "errors": errors + list(data.get("errors") or []),
            "cookies": len(cookies),
            "extension_service_workers": service_workers,
            "dom_markers": len(data.get("dom") or []),
            "heartbeat": bool(liveness),
        },
        "liveness": liveness,
    }
    path = snapshot_dir / f"{stage}.json"
    path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
    snapshot["path"] = str(path)
    return snapshot


def profile_manifest(
    profile_dir: Path, extension_ids: str | list[str] | None = None
) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    for path in profile_dir.rglob("*"):
        if not path.is_file():
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        files.append(
            {
                "path": str(path.relative_to(profile_dir)).replace("\\", "/"),
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
            }
        )
    if isinstance(extension_ids, str):
        wanted = [extension_ids]
    else:
        wanted = list(extension_ids or [])
    prefs_by_extension: dict[str, list[str]] = {}
    for extension_id in wanted:
        prefs_hits = []
        for name in ("Preferences", "Secure Preferences"):
            candidate = profile_dir / "Default" / name
            if candidate.exists():
                try:
                    text = candidate.read_text("utf-8", errors="ignore")
                    if extension_id in text:
                        prefs_hits.append(str(candidate.relative_to(profile_dir)))
                except OSError:
                    pass
        prefs_by_extension[extension_id] = prefs_hits
    return {
        "profile": str(profile_dir),
        "generated_at": _now(),
        "file_count": len(files),
        "total_bytes": sum(f["size"] for f in files),
        "files": files,
        "extension_ids_in_preferences": prefs_by_extension,
        "extension_id_in_preferences": sorted(
            {path for paths in prefs_by_extension.values() for path in paths}
        ),
    }


def reset_profile(profile_dir: Path) -> None:
    if profile_dir.exists():
        shutil.rmtree(profile_dir, ignore_errors=True)
    profile_dir.mkdir(parents=True, exist_ok=True)
