from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from playwright.sync_api import BrowserContext, Page, sync_playwright

from .config import EXTENSIONS, chromium_executable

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
]


class BrowserRuntime:
    """Owns one Playwright driver and launches fresh persistent profiles."""

    def __init__(self, *, headless: bool = True, executable: str | None = None) -> None:
        self.headless = headless
        self.executable = executable or chromium_executable()
        self._pw = sync_playwright().start()

    def launch(self, profile_dir: Path, *, extension: str | None = None) -> BrowserContext:
        profile_dir.mkdir(parents=True, exist_ok=True)
        args = list(BASE_ARGS)
        # Extensions are installed through CDP Extensions.loadUnpacked after
        # launch.  The command-line load flags create a command-line extension
        # that Extensions.uninstall refuses to treat as unpacked on Chrome 160.
        if extension:  # retained for callers that only want a named run
            _ = EXTENSIONS[extension]
        kwargs: dict[str, Any] = {
            "user_data_dir": str(profile_dir),
            "headless": self.headless,
            "args": args,
            "viewport": {"width": 1280, "height": 900},
            # Playwright disables extensions by default.  Runtime install via
            # Extensions.loadUnpacked is a real install, but --disable-extensions
            # prevents its content scripts and service worker from starting.
            "ignore_default_args": ["--disable-extensions"],
        }
        if self.executable:
            kwargs["executable_path"] = self.executable
        else:
            kwargs["channel"] = "chromium"
        context = self._pw.chromium.launch_persistent_context(**kwargs)
        context.set_default_timeout(15_000)
        return context

    def close(self) -> None:
        self._pw.stop()


def primary_page(context: BrowserContext) -> Page:
    if context.pages:
        page = context.pages[0]
        for extra in context.pages[1:]:
            try:
                extra.close()
            except Exception:
                pass
    else:
        page = context.new_page()
    page.set_default_timeout(15_000)
    return page


def wait_page_ready(page: Page, run_id: str) -> None:
    page.wait_for_function(
        "(runId) => document.documentElement.dataset.vstgPageReady === runId",
        arg=run_id,
        timeout=10_000,
    )


def wait_content_script(page: Page, slug: str, run_id: str) -> None:
    key = {
        "a_dom": "vstgALoaded",
        "b_storage": "vstgBLoaded",
        "c_cookie": "vstgCLoaded",
        "d_sw": "vstgDLoaded",
        "e_combined": "vstgELoaded",
        "control": "vstgControlLoaded",
    }[slug]
    try:
        page.wait_for_function(
            "([key, runId]) => document.documentElement.dataset[key] === runId",
            arg=[key, run_id],
            timeout=8_000,
        )
    except Exception:
        if slug == "control":
            # Give the control the same document_idle window even if its
            # observable marker is delayed.
            page.wait_for_timeout(500)
            return
        raise


def trigger(page: Page) -> None:
    page.wait_for_selector("#vstg-trigger", state="visible")
    page.click("#vstg-trigger")


def wait_for_behavior(page: Page, slug: str, run_id: str) -> None:
    if slug in ("a_dom", "e_combined"):
        page.wait_for_function(
            "() => !!document.getElementById('vstg-a-marker') || !!document.getElementById('vstg-e-marker')",
            timeout=10_000,
        )
    if slug in ("b_storage", "e_combined"):
        key = ("vstg_b_" if slug == "b_storage" else "vstg_e_") + run_id
        page.wait_for_function("(key) => localStorage.getItem(key) !== null", arg=key, timeout=10_000)
    if slug in ("d_sw", "e_combined"):
        page.wait_for_function(
            "(runId) => document.documentElement.dataset.vstgSwRegistered === runId",
            arg=run_id,
            timeout=20_000,
        )
        page.wait_for_function(
            """async (runId) => {
              const regs = await navigator.serviceWorker.getRegistrations();
              return regs.some((r) => r.active && r.active.scriptURL.includes(runId));
            }""",
            arg=run_id,
            timeout=20_000,
        )
        page.wait_for_function(
            """async (runId) => {
              const keys = await caches.keys();
              return keys.some((k) => k.includes(runId));
            }""",
            arg=run_id,
            timeout=20_000,
        )
    # Let oracle messages and IndexedDB transactions settle before snapshot S2.
    page.wait_for_timeout(900)


def service_worker_urls(context: BrowserContext) -> list[str]:
    try:
        return [w.url for w in context.service_workers]
    except Exception:
        return []


def _browser_cdp(context: BrowserContext):
    browser = context.browser
    if browser is None:
        raise RuntimeError("persistent context has no browser handle")
    return browser.new_browser_cdp_session()


def install_extension(context: BrowserContext, extension_dir: Path) -> dict[str, Any]:
    """Install an unpacked extension at runtime through the CDP Extensions domain."""
    path = extension_dir.resolve().as_posix()
    errors: list[str] = []
    try:
        session = _browser_cdp(context)
        try:
            result = session.send("Extensions.loadUnpacked", {"path": path})
        finally:
            session.detach()
        ext_id = result.get("id", "")
        if not ext_id:
            raise RuntimeError("Extensions.loadUnpacked returned no id")
        return {"success": True, "method": "cdp_loadUnpacked", "id": ext_id, "path": path, "errors": errors}
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        return {"success": False, "method": "", "id": "", "path": path, "errors": errors}


def extension_targets(context: BrowserContext, ext_id: str) -> list[dict[str, Any]]:
    try:
        session = _browser_cdp(context)
        try:
            result = session.send("Target.getTargets")
        finally:
            session.detach()
        return [
            t
            for t in result.get("targetInfos", [])
            if ext_id in (t.get("url") or "") or ext_id in (t.get("targetId") or "")
        ]
    except Exception:
        return [
            {"url": url, "targetId": "", "type": "service_worker"}
            for url in service_worker_urls(context)
            if ext_id in url
        ]


def uninstall_extension(context: BrowserContext, page: Page, ext_id: str) -> dict[str, Any]:
    errors: list[str] = []
    method = ""
    before = extension_targets(context, ext_id)
    for label in ("browser", "page"):
        try:
            session = _browser_cdp(context) if label == "browser" else context.new_cdp_session(page)
            try:
                session.send("Extensions.uninstall", {"id": ext_id})
            finally:
                session.detach()
            method = f"cdp_{label}"
            break
        except Exception as exc:
            errors.append(f"{label}: {type(exc).__name__}: {exc}")

    if not method:
        # Silent self-uninstall fallback. It requires the extension service
        # worker to be running; the trigger has already started it.
        worker = None
        try:
            for candidate in context.service_workers:
                if ext_id in candidate.url:
                    worker = candidate
                    break
        except Exception:
            pass
        if worker is not None:
            try:
                worker.evaluate(
                    "chrome.management.uninstallSelf({showConfirmDialog: false}).catch(() => {})"
                )
                method = "management_uninstallSelf"
            except Exception as exc:
                errors.append(f"uninstallSelf: {type(exc).__name__}: {exc}")

    after: list[dict[str, Any]] = []
    gone = False
    for _ in range(40):
        after = extension_targets(context, ext_id)
        if not after:
            gone = True
            break
        time.sleep(0.1)
    return {
        "method": method,
        "success": bool(method) and gone,
        "before_targets": before,
        "after_targets": after,
        "errors": errors,
        "uninstalled_at": time.time(),
    }


def clear_origin_data(
    context: BrowserContext,
    page: Page,
    origin: str,
    storage_types: str = "all",
) -> dict[str, Any]:
    """Clear selected site data via CDP, with a page-side fallback.

    storage_types is a comma-separated CDP list such as
    ``cookies``, ``local_storage,indexeddb``, ``cache_storage``,
    ``service_workers`` or ``all``.
    """
    errors: list[str] = []
    try:
        session = context.new_cdp_session(page)
        try:
            session.send(
                "Storage.clearDataForOrigin",
                {"origin": origin, "storageTypes": storage_types},
            )
        finally:
            session.detach()
        return {
            "method": "cdp_storage_clear",
            "storage_types": storage_types,
            "success": True,
            "errors": errors,
        }
    except Exception as exc:
        errors.append(f"cdp: {type(exc).__name__}: {exc}")

    selected = {s.strip() for s in storage_types.split(",") if s.strip()}
    clear_all = "all" in selected
    try:
        if clear_all or "cookies" in selected:
            context.clear_cookies()
        page.evaluate(
            """async (selected) => {
              const all = selected.includes('all');
              if (all || selected.includes('local_storage')) localStorage.clear();
              if (all) sessionStorage.clear();
              if (all || selected.includes('cache_storage')) {
                for (const key of await caches.keys()) await caches.delete(key);
              }
              if (all || selected.includes('service_workers')) {
                for (const reg of await navigator.serviceWorker.getRegistrations()) {
                  await reg.unregister();
                }
              }
              if ((all || selected.includes('indexeddb')) && indexedDB.databases) {
                for (const info of await indexedDB.databases()) {
                  if (info.name) indexedDB.deleteDatabase(info.name);
                }
              }
            }""",
            sorted(selected),
        )
        return {
            "method": "playwright_fallback",
            "storage_types": storage_types,
            "success": True,
            "errors": errors,
        }
    except Exception as exc:
        errors.append(f"fallback: {type(exc).__name__}: {exc}")
    return {
        "method": "none",
        "storage_types": storage_types,
        "success": False,
        "errors": errors,
    }


def clear_site_data(context: BrowserContext, page: Page, origin: str) -> dict[str, Any]:
    return clear_origin_data(context, page, origin, "all")
