from __future__ import annotations

import json
import time
from pathlib import Path

from vestige.browser import BrowserRuntime, install_extension, primary_page
from vestige.collectors import reset_profile
from vestige.config import EXTENSIONS, SITE_PORT, SITE_URL
from vestige.site import SiteServer

batch = Path("data/debug")
batch.mkdir(parents=True, exist_ok=True)
server = SiteServer(batch / "oracle.jsonl", port=SITE_PORT)
server.start()
runtime = BrowserRuntime(headless=True)
profile = batch / "profile"
reset_profile(profile)
context = runtime.launch(profile)
try:
    installed = install_extension(context, EXTENSIONS["a_dom"].directory)
    print("installed", json.dumps(installed))
    time.sleep(2)
    print("workers", [w.url for w in context.service_workers])
    from vestige.browser import _browser_cdp

    session = _browser_cdp(context)
    print("targets", json.dumps(session.send("Target.getTargets"), indent=2))
    session.detach()
    page = primary_page(context)
    page.on("console", lambda msg: print("console:", msg.type, msg.text))
    page.on("pageerror", lambda exc: print("pageerror:", exc))
    page.goto(SITE_URL + "?run_id=debugrun&canary=VSTG-debug", wait_until="load")
    page.wait_for_timeout(2500)
    print("url", page.url)
    print("datasets", page.evaluate("Object.assign({}, document.documentElement.dataset)"))
    print("body", page.evaluate("document.body.innerText.slice(0, 300)"))
    print("cookies", context.cookies([SITE_URL]) if False else "n/a")
    admin = context.new_page()
    admin.goto("chrome://extensions/")
    admin.wait_for_timeout(1000)
    info = admin.evaluate(
        """() => {
          const manager = document.querySelector('extensions-manager');
          if (!manager || !manager.shadowRoot) return 'no manager';
          const itemList = manager.shadowRoot.querySelector('extensions-item-list');
          if (!itemList || !itemList.shadowRoot) return 'no list';
          return [...itemList.shadowRoot.querySelectorAll('extensions-item')].map(i => ({
            id: i.id, name: i.shadowRoot?.querySelector('#name')?.textContent,
            errors: i.shadowRoot?.querySelector('#errors')?.textContent,
            text: i.shadowRoot?.textContent?.slice(0, 300)
          }));
        }"""
    )
    print("extensions", json.dumps(info, indent=2))
finally:
    context.close()
    runtime.close()
    server.stop()
