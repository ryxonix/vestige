from __future__ import annotations

"""Chromium-family adapter built on Playwright + the CDP Extensions domain."""

import os
import platform
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from playwright.sync_api import BrowserContext, Page, sync_playwright

from .. import __version__ as _vestige_version  # noqa: F401

BASE_ARGS = [
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-sync",
    "--disable-default-apps",
    "--disable-features=Translate,OptimizationHints,MediaRouter,DialMediaRouteProvider,AutofillServerCommunication",
    "--metrics-recording-only",
    "--enable-unsafe-extension-debugging",
    # Every hostname resolves to the loopback trigger server. This is the
    # safety boundary: the scanned extension cannot contact a real site.
    "--host-resolver-rules=MAP * 127.0.0.1",
    "--ignore-certificate-errors",
    "--allow-insecure-localhost",
]

PAGE_STATE_JS = r"""
async () => {
  const out = {
    url: location.href, title: document.title, origin: location.origin,
    localStorage: [], sessionStorage: [], indexedDB: [], cacheStorage: [],
    serviceWorkers: [], dom: { nodes: 0, scripts: 0, iframes: 0, buttons: 0, forms: 0 },
    globals: [], errors: []
  };
  const request = (r) => new Promise((resolve, reject) => {
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error || new Error("request failed"));
  });
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      out.localStorage.push({ key, value: String(localStorage.getItem(key)).slice(0, 20000) });
    }
  } catch (e) { out.errors.push("localStorage: " + e); }
  try {
    for (let i = 0; i < sessionStorage.length; i++) {
      const key = sessionStorage.key(i);
      out.sessionStorage.push({ key, value: String(sessionStorage.getItem(key)).slice(0, 20000) });
    }
  } catch (e) { out.errors.push("sessionStorage: " + e); }
  try {
    if (indexedDB.databases) {
      for (const info of await indexedDB.databases()) {
        if (!info.name) continue;
        let db;
        try {
          db = await new Promise((resolve, reject) => {
            const open = indexedDB.open(info.name);
            open.onsuccess = () => resolve(open.result);
            open.onerror = () => reject(open.error);
            open.onblocked = () => reject(new Error("blocked"));
          });
          for (const storeName of Array.from(db.objectStoreNames)) {
            const tx = db.transaction(storeName, "readonly");
            const store = tx.objectStore(storeName);
            const keys = await request(store.getAllKeys());
            const values = await request(store.getAll());
            for (let i = 0; i < keys.length && i < 500; i++) {
              let value = values[i];
              let preview;
              try { preview = JSON.stringify(value).slice(0, 12000); }
              catch (_) { preview = String(value).slice(0, 12000); }
              out.indexedDB.push({
                database: info.name, store: storeName,
                key: String(keys[i]).slice(0, 400), value: preview
              });
            }
          }
          db.close();
        } catch (e) {
          out.errors.push("indexedDB " + info.name + ": " + e);
          try { if (db) db.close(); } catch (_) {}
        }
      }
    }
  } catch (e) { out.errors.push("indexedDB.databases: " + e); }
  try {
    if (self.caches) {
      for (const name of await caches.keys()) {
        const cache = await caches.open(name);
        for (const req of await cache.keys()) {
          let body = "";
          let status = 0;
          try {
            const response = await cache.match(req);
            if (response) { status = response.status; body = (await response.text()).slice(0, 16000); }
          } catch (e) { out.errors.push("cache body: " + e); }
          out.cacheStorage.push({ cache: name, url: req.url, status, body });
        }
      }
    }
  } catch (e) { out.errors.push("CacheStorage: " + e); }
  try {
    if (navigator.serviceWorker) {
      for (const reg of await navigator.serviceWorker.getRegistrations()) {
        out.serviceWorkers.push({
          scope: reg.scope,
          active: reg.active ? { scriptURL: reg.active.scriptURL, state: reg.active.state } : null,
          waiting: reg.waiting ? { scriptURL: reg.waiting.scriptURL, state: reg.waiting.state } : null,
          installing: reg.installing ? { scriptURL: reg.installing.scriptURL, state: reg.installing.state } : null
        });
      }
    }
  } catch (e) { out.errors.push("serviceWorker: " + e); }
  try {
    out.dom = {
      nodes: document.querySelectorAll("*").length,
      scripts: document.querySelectorAll("script").length,
      iframes: document.querySelectorAll("iframe").length,
      buttons: document.querySelectorAll("button,[role=button]").length,
      forms: document.querySelectorAll("form").length
    };
    const state = {};
    for (const key of Object.keys(window)) {
      if (!key.startsWith("__VESTIGE_")) continue;
      const value = window[key];
      if (!value || typeof value !== "object") continue;
      if (typeof value.ticks === "number") state[key] = value;
    }
    out.globals = state;
  } catch (e) { out.errors.push("dom: " + e); }
  return out;
}
"""


@dataclass
class BrowserInfo:
    id: str
    name: str
    family: str
    path: str | None
    version: str = ""
    supported: bool = True
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "family": self.family,
            "path": self.path,
            "version": self.version,
            "supported": self.supported,
            "note": self.note,
        }


def _exists(path: str | None) -> str | None:
    if path and Path(path).exists():
        return path
    return None


def _candidates() -> list[tuple[str, str, str, list[str]]]:
    pf = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    pf86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))
    home = str(Path.home())
    return [
        (
            "chrome",
            "Google Chrome",
            "chromium",
            [
                rf"{pf}\Google\Chrome\Application\chrome.exe",
                rf"{pf86}\Google\Chrome\Application\chrome.exe",
                rf"{local}\Google\Chrome\Application\chrome.exe",
                "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/usr/bin/google-chrome",
                "/usr/bin/google-chrome-stable",
            ],
        ),
        (
            "edge",
            "Microsoft Edge",
            "chromium",
            [
                rf"{pf}\Microsoft\Edge\Application\msedge.exe",
                rf"{pf86}\Microsoft\Edge\Application\msedge.exe",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
                "/usr/bin/microsoft-edge",
            ],
        ),
        (
            "brave",
            "Brave",
            "chromium",
            [
                rf"{pf}\BraveSoftware\Brave-Browser\Application\brave.exe",
                rf"{pf86}\BraveSoftware\Brave-Browser\Application\brave.exe",
                rf"{local}\BraveSoftware\Brave-Browser\Application\brave.exe",
                "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
                "/usr/bin/brave-browser",
            ],
        ),
        (
            "chromium",
            "Chromium",
            "chromium",
            [
                rf"{local}\Chromium\Application\chrome.exe",
                rf"{pf}\Chromium\Application\chrome.exe",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
                "/usr/bin/chromium",
                "/usr/bin/chromium-browser",
            ],
        ),
        (
            "vivaldi",
            "Vivaldi",
            "chromium",
            [
                rf"{local}\Vivaldi\Application\vivaldi.exe",
                rf"{pf}\Vivaldi\Application\vivaldi.exe",
                "/Applications/Vivaldi.app/Contents/MacOS/Vivaldi",
                "/usr/bin/vivaldi",
            ],
        ),
        (
            "opera",
            "Opera",
            "chromium",
            [
                rf"{local}\Programs\Opera\opera.exe",
                rf"{pf}\Opera\opera.exe",
                "/Applications/Opera.app/Contents/MacOS/Opera",
                "/usr/bin/opera",
            ],
        ),
        (
            "firefox",
            "Mozilla Firefox",
            "firefox",
            [
                rf"{pf}\Mozilla Firefox\firefox.exe",
                rf"{pf86}\Mozilla Firefox\firefox.exe",
                "/Applications/Firefox.app/Contents/MacOS/firefox",
                "/usr/bin/firefox",
            ],
        ),
    ]


def _version_for(path: str) -> str:
    try:
        completed = subprocess.run(
            [path, "--version"],
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        text = (completed.stdout or completed.stderr or "").strip()
        match = re.search(r"(\d+\.\d+(?:\.\d+){0,3})", text)
        if match:
            return match.group(1)
    except Exception:
        pass
    if platform.system() == "Windows":
        try:
            completed = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    f"(Get-Item -LiteralPath '{path}').VersionInfo.ProductVersion",
                ],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            text = (completed.stdout or "").strip()
            if text:
                return text
        except Exception:
            pass
    return ""


def detect_browsers() -> list[BrowserInfo]:
    found: list[BrowserInfo] = []
    seen: set[str] = set()
    for browser_id, name, family, candidates in _candidates():
        path = next((p for p in candidates if _exists(p)), None)
        if not path:
            continue
        key = str(Path(path).resolve()).lower()
        if key in seen:
            continue
        seen.add(key)
        supported = family == "chromium"
        note = (
            "Full scan support."
            if supported
            else "Detected. Firefox needs the experimental adapter, which is not shipped in 0.2.0."
        )
        found.append(
            BrowserInfo(
                id=browser_id,
                name=name,
                family=family,
                path=path,
                version=_version_for(path),
                supported=supported,
                note=note,
            )
        )
    # Always provide the managed Chromium runtime. It is the most reproducible
    # target and works even when no branded browser is installed.
    try:
        pw = sync_playwright().start()
        try:
            managed = pw.chromium.executable_path
        finally:
            pw.stop()
        found.append(
            BrowserInfo(
                id="playwright",
                name="Managed Chromium",
                family="chromium",
                path=managed,
                version="Playwright " + _playwright_version(),
                supported=True,
                note="Bundled, reproducible Chromium for this app.",
            )
        )
    except Exception:
        found.append(
            BrowserInfo(
                id="playwright",
                name="Managed Chromium",
                family="chromium",
                path=None,
                version="not installed",
                supported=False,
                note="Run `python -m playwright install chromium`.",
            )
        )
    return found


def _playwright_version() -> str:
    try:
        from importlib.metadata import version

        return version("playwright")
    except Exception:
        return ""


def browser_by_id(browser_id: str) -> BrowserInfo:
    for info in detect_browsers():
        if info.id == browser_id:
            return info
    raise ValueError(f"unknown browser: {browser_id}")


class ChromiumSession:
    """One disposable Chromium profile and its CDP helpers."""

    def __init__(
        self,
        *,
        browser_id: str = "playwright",
        headless: bool = True,
        profile_dir: Path,
        on_request: Callable[[dict[str, Any]], None] | None = None,
        on_storage: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.info = browser_by_id(browser_id)
        if self.info.family != "chromium" or not self.info.supported:
            raise RuntimeError(f"{self.info.name} is not supported by the Chromium adapter")
        self.headless = headless
        self.profile_dir = profile_dir
        self.on_request = on_request
        self.on_storage = on_storage
        self._pw = sync_playwright().start()
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self._cdp_sessions: list[Any] = []
        self._seen_requests: set[str] = set()
        # Service-worker registrations are captured from the browser side.
        # Page-level getRegistrations() can race installation (and sometimes
        # returns an empty list while the worker is already caching); the CDP
        # ServiceWorker domain reports the registry as Chromium persists it.
        self._sw_lock = threading.Lock()
        self._sw_registrations: dict[str, dict[str, Any]] = {}
        self._sw_versions: dict[str, dict[str, Any]] = {}

    def launch(self) -> BrowserContext:
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        kwargs: dict[str, Any] = {
            "user_data_dir": str(self.profile_dir),
            "headless": self.headless,
            "args": list(BASE_ARGS),
            "viewport": {"width": 1440, "height": 960},
            "ignore_https_errors": True,
            "ignore_default_args": ["--disable-extensions"],
        }
        if self.info.path:
            kwargs["executable_path"] = self.info.path
        else:
            kwargs["channel"] = "chromium"
        context = self._pw.chromium.launch_persistent_context(**kwargs)
        context.set_default_timeout(20_000)
        self.context = context
        if context.pages:
            self.page = context.pages[0]
            for extra in context.pages[1:]:
                try:
                    extra.close()
                except Exception:
                    pass
        else:
            self.page = context.new_page()
        self.page.set_default_timeout(20_000)
        context.on("request", self._request_event)
        self._attach_page_cdp(self.page)
        return context

    def _request_event(self, request: Any) -> None:
        if not self.on_request:
            return
        try:
            url = request.url
            if not url.startswith(("http://", "https://")):
                return
            key = f"{request.method}|{url}"
            if key in self._seen_requests:
                return
            self._seen_requests.add(key)
            self.on_request(
                {
                    "url": url,
                    "method": request.method,
                    "resource_type": request.resource_type,
                    "frame_url": request.frame.url if request.frame else "",
                }
            )
        except Exception:
            return

    def _attach_page_cdp(self, page: Page) -> None:
        try:
            session = self.context.new_cdp_session(page) if self.context else None
        except Exception:
            session = None
        if session is None:
            return
        self._cdp_sessions.append(session)
        try:
            session.send("DOMStorage.enable")
        except Exception:
            pass
        try:
            session.send("ServiceWorker.enable")
        except Exception:
            pass

        def registration_event(event: dict[str, Any]) -> None:
            try:
                with self._sw_lock:
                    for registration in event.get("registrations") or []:
                        registration_id = registration.get("registrationId")
                        if not registration_id:
                            continue
                        if registration.get("isDeleted"):
                            self._sw_registrations.pop(registration_id, None)
                        else:
                            self._sw_registrations[registration_id] = dict(registration)
            except Exception:
                pass

        def version_event(event: dict[str, Any]) -> None:
            try:
                with self._sw_lock:
                    for version in event.get("versions") or []:
                        version_id = version.get("versionId")
                        if version_id:
                            self._sw_versions[version_id] = dict(version)
            except Exception:
                pass

        for event_name, handler in (
            ("ServiceWorker.workerRegistrationUpdated", registration_event),
            ("ServiceWorker.workerVersionUpdated", version_event),
        ):
            try:
                session.on(event_name, handler)
            except Exception:
                pass

        def storage_event(kind: str):
            def handler(event: dict[str, Any]) -> None:
                if not self.on_storage:
                    return
                try:
                    storage = event.get("storageId") or {}
                    key = event.get("key") or event.get("data") or ""
                    if key == "vstg_page_boot":
                        return
                    self.on_storage(
                        {
                            "kind": kind,
                            "origin": storage.get("securityOrigin") or "",
                            "key": key,
                            "value": (event.get("newValue") or event.get("value") or "")[:2000],
                        }
                    )
                except Exception:
                    return

            return handler

        for event_name, kind in (
            ("DOMStorage.domStorageItemAdded", "add"),
            ("DOMStorage.domStorageItemUpdated", "update"),
            ("DOMStorage.domStorageItemRemoved", "remove"),
        ):
            try:
                session.on(event_name, storage_event(kind))
            except Exception:
                pass

    def install(self, extension_dir: Path) -> dict[str, Any]:
        if not self.context:
            raise RuntimeError("browser is not launched")
        path = extension_dir.resolve().as_posix()
        browser = self.context.browser
        if browser is None:
            raise RuntimeError("persistent context has no browser handle")
        session = browser.new_browser_cdp_session()
        try:
            result = session.send("Extensions.loadUnpacked", {"path": path})
        finally:
            session.detach()
        ext_id = result.get("id")
        if not ext_id:
            raise RuntimeError("Extensions.loadUnpacked returned no id")
        return {"id": ext_id, "path": path, "method": "CDP Extensions.loadUnpacked"}

    def targets(self) -> list[dict[str, Any]]:
        if not self.context or self.context.browser is None:
            return []
        session = self.context.browser.new_browser_cdp_session()
        try:
            result = session.send("Target.getTargets")
        finally:
            session.detach()
        return list(result.get("targetInfos") or [])

    def extension_targets(self, ext_id: str) -> list[dict[str, Any]]:
        return [
            target
            for target in self.targets()
            if ext_id in (target.get("url") or "") or ext_id in (target.get("targetId") or "")
        ]

    def uninstall(self, ext_id: str) -> dict[str, Any]:
        if not self.context:
            raise RuntimeError("browser is not launched")
        errors: list[str] = []
        method = ""
        before = self.extension_targets(ext_id)
        for label in ("browser", "page"):
            try:
                if label == "browser":
                    if self.context.browser is None:
                        raise RuntimeError("no browser handle")
                    session = self.context.browser.new_browser_cdp_session()
                else:
                    if self.page is None:
                        raise RuntimeError("no page")
                    session = self.context.new_cdp_session(self.page)
                try:
                    session.send("Extensions.uninstall", {"id": ext_id})
                finally:
                    session.detach()
                method = f"CDP {label}"
                break
            except Exception as exc:
                errors.append(f"{label}: {type(exc).__name__}: {exc}")
        if not method and self.page is not None:
            try:
                self.page.goto(f"chrome-extension://{ext_id}/manifest.json")
                self.page.evaluate(
                    "chrome.management.uninstallSelf({showConfirmDialog:false}).catch(() => {})"
                )
                method = "management.uninstallSelf"
            except Exception as exc:
                errors.append(f"uninstallSelf: {type(exc).__name__}: {exc}")
        gone = False
        for _ in range(50):
            if not self.extension_targets(ext_id):
                gone = True
                break
            time.sleep(0.1)
        return {
            "success": bool(method) and gone,
            "method": method,
            "errors": errors,
            "before_targets": before,
            "after_targets": self.extension_targets(ext_id),
        }

    def go(self, url: str, *, wait_ms: int = 900) -> dict[str, Any]:
        if self.page is None:
            raise RuntimeError("browser has no page")
        response = self.page.goto(url, wait_until="domcontentloaded", timeout=30_000)
        self.page.wait_for_timeout(wait_ms)
        return {
            "url": self.page.url,
            "status": response.status if response else None,
            "title": self.page.title(),
        }

    def service_workers(self, origin: str | None = None) -> list[dict[str, Any]]:
        """Return registrations Chromium knows about, including pre-activation.

        Registration events are scoped by page target rather than page JS, so
        this survives a page whose synchronous registration race would make
        ``navigator.serviceWorker.getRegistrations()`` appear empty.
        """
        with self._sw_lock:
            registrations = list(self._sw_registrations.values())
            versions = list(self._sw_versions.values())
        prefix = (origin or "").rstrip("/") + "/" if origin else ""
        out: list[dict[str, Any]] = []
        for registration in registrations:
            scope = str(registration.get("scopeURL") or "")
            if prefix and not (scope + "/").startswith(prefix):
                continue
            by_status: dict[str, dict[str, Any]] = {}
            for version in versions:
                if version.get("registrationId") != registration.get("registrationId"):
                    continue
                by_status.setdefault(str(version.get("status") or ""), version)
            # A registration without any version is not observable evidence:
            # Chromium emits the registration before (or sometimes without)
            # a version event when installation fails. Never count a bare
            # scope as a service worker or it can masquerade as residue.
            if not by_status:
                continue

            def entry(status: str) -> dict[str, Any] | None:
                version = by_status.get(status)
                if not version:
                    return None
                return {
                    "scriptURL": str(version.get("scriptURL") or ""),
                    "state": str(version.get("status") or ""),
                }

            installing = by_status.get("installing") or by_status.get("new")
            out.append(
                {
                    "scope": scope,
                    "active": entry("activated"),
                    "waiting": entry("installed"),
                    "installing": (
                        {
                            "scriptURL": str(installing.get("scriptURL") or ""),
                            "state": str(installing.get("status") or ""),
                        }
                        if installing
                        else None
                    ),
                }
            )
        return out

    def page_state(self) -> dict[str, Any]:
        if self.page is None:
            raise RuntimeError("browser has no page")
        state = self.page.evaluate(PAGE_STATE_JS)
        try:
            observed = state.setdefault("serviceWorkers", [])
            known = [
                registration
                for registration in self.service_workers(str(state.get("origin") or ""))
                if registration.get("active")
                or registration.get("waiting")
                or registration.get("installing")
            ]
            scopes = {item.get("scope") for item in observed}
            for registration in known:
                if registration.get("scope") not in scopes:
                    observed.append(registration)
        except Exception:
            pass
        return state

    def cookies(self) -> list[dict[str, Any]]:
        if not self.context:
            return []
        return [dict(cookie) for cookie in self.context.cookies()]

    def screenshot(self, path: Path) -> str | None:
        if self.page is None:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.page.screenshot(path=str(path), full_page=False)
            return str(path)
        except Exception:
            return None

    def clear_cookies(self) -> None:
        if self.context:
            self.context.clear_cookies()

    def clear_origin(self, origin: str, storage_types: str) -> dict[str, Any]:
        if not self.context or not self.page:
            raise RuntimeError("browser is not launched")
        session = self.context.new_cdp_session(self.page)
        try:
            session.send(
                "Storage.clearDataForOrigin",
                {"origin": origin, "storageTypes": storage_types},
            )
        finally:
            session.detach()
        return {"origin": origin, "storage_types": storage_types, "success": True}

    def close(self) -> None:
        try:
            if self.context:
                self.context.close()
        except Exception:
            pass
        self.context = None
        self.page = None
        try:
            self._pw.stop()
        except Exception:
            pass
