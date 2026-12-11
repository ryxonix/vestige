from __future__ import annotations

import json
import time
from pathlib import Path

from vestige.browser import BrowserRuntime, install_extension, primary_page
from vestige.collectors import reset_profile
from vestige.config import EXTENSIONS, SITE_PORT, SITE_URL
from vestige.site import SiteServer

batch = Path("data/debug-sw")
batch.mkdir(parents=True, exist_ok=True)
server = SiteServer(batch / "oracle.jsonl", port=SITE_PORT)
server.start()
runtime = BrowserRuntime(headless=True)
profile = batch / "profile"
reset_profile(profile)
context = runtime.launch(profile)
try:
    installed = install_extension(context, EXTENSIONS["d_sw"].directory)
    print("installed", json.dumps(installed))
    page = primary_page(context)
    page.on("console", lambda msg: print("console:", msg.type, msg.text))
    page.on("pageerror", lambda exc: print("pageerror:", exc))
    url = SITE_URL + "?run_id=debugsw&canary=VSTG-debug-sw"
    page.goto(url, wait_until="load")
    page.wait_for_timeout(500)
    print("content dataset", page.evaluate("Object.assign({}, document.documentElement.dataset)"))
    print("sw api", page.evaluate("typeof navigator.serviceWorker"))
    print("secure context", page.evaluate("isSecureContext"))
    # Direct page registration, independent of the extension injection.
    direct = page.evaluate(
        """async () => {
          try {
            const r = await navigator.serviceWorker.register('/sw.js?run_id=direct&canary=VSTG-direct', {scope: '/'});
            return {ok: true, scope: r.scope, active: r.active?.scriptURL, installing: r.installing?.scriptURL};
          } catch (e) { return {ok: false, error: String(e), name: e.name, message: e.message}; }
        }"""
    )
    print("direct register", json.dumps(direct, indent=2))
    page.wait_for_timeout(2500)
    print("registrations", json.dumps(page.evaluate(
        """async () => (await navigator.serviceWorker.getRegistrations()).map(r => ({
          scope: r.scope, active: r.active?.scriptURL, installing: r.installing?.scriptURL,
          waiting: r.waiting?.scriptURL
        }))"""
    ), indent=2))
    # Now trigger the extension path.
    page.click("#vstg-trigger")
    page.wait_for_timeout(3000)
    print("datasets after trigger", page.evaluate("Object.assign({}, document.documentElement.dataset)"))
    print("sw error", page.evaluate("window.__VESTIGE_SW_ERROR__ || null"))
    print("sw reg", page.evaluate("window.__VESTIGE_SW_REG__ || null"))
    print("registrations after", json.dumps(page.evaluate(
        """async () => (await navigator.serviceWorker.getRegistrations()).map(r => ({
          scope: r.scope, active: r.active?.scriptURL, installing: r.installing?.scriptURL,
          waiting: r.waiting?.scriptURL
        }))"""
    ), indent=2))
    print("oracle", [json.loads(x) for x in (batch / "oracle.jsonl").read_text().splitlines() if x.strip()])
finally:
    context.close()
    runtime.close()
    server.stop()
