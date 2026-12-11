// Vestige E: all residual write mechanisms in one controlled extension.
(() => {
  const params = new URLSearchParams(location.search);
  const runId = params.get('run_id') || '';
  const tag = 'e';
  let canaries = {};
  try {
    canaries = JSON.parse(document.getElementById('vstg-canary-map')?.textContent || '{}');
  } catch (_error) { canaries = {}; }
  const canary = canaries[tag] || document.getElementById('vstg-canary')?.dataset.canary || '';
  if (!runId || !canary) return;
  if (document.documentElement.dataset.vstgELoaded === runId) return;
  document.documentElement.dataset.vstgELoaded = runId;

  const oracle = (artifactClass, event, detail) => {
    chrome.runtime.sendMessage({
      kind: 'oracle', run_id: runId, canary, artifact_class: artifactClass,
      event, detail: detail || {}
    }).catch(() => {});
  };

  const injectScript = (id, mode, tag) => {
    const script = document.createElement('script');
    script.id = id;
    script.setAttribute('data-vstg-artifact', id);
    script.setAttribute('data-canary', canary);
    script.setAttribute('data-run-id', runId);
    const instrument = new URL('/instrument.js', location.origin);
    instrument.searchParams.set('mode', mode);
    instrument.searchParams.set('tag', tag);
    instrument.searchParams.set('run_id', runId);
    instrument.searchParams.set('canary', canary);
    script.src = instrument.toString();
    document.documentElement.appendChild(script);
    return instrument.toString();
  };

  const writeIndexedDb = () => new Promise((resolve, reject) => {
    const dbName = 'vstg_e_' + runId;
    const request = indexedDB.open(dbName, 1);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains('records')) db.createObjectStore('records');
    };
    request.onerror = () => reject(request.error || new Error('IndexedDB open failed'));
    request.onsuccess = () => {
      const db = request.result;
      const tx = db.transaction('records', 'readwrite');
      tx.objectStore('records').put({
        canary, run_id: runId, marker: 'vstg_e_record',
        writtenAt: new Date().toISOString()
      }, 'probe');
      tx.oncomplete = () => { db.close(); resolve(dbName); };
      tx.onerror = () => reject(tx.error || new Error('IndexedDB transaction failed'));
    };
  });

  const trigger = async () => {
    if (document.documentElement.dataset.vstgEDone === runId) return;
    document.documentElement.dataset.vstgEDone = runId;

    // A: live page-world heartbeat and a persistent DOM marker.
    const heartbeatSrc = injectScript('vstg-e-heartbeat-injector', 'heartbeat', 'e');
    setTimeout(() => {
      if (document.getElementById('vstg-e-marker')) {
        oracle('dom_node', 'heartbeat_marker_created', {
          selector: '#vstg-e-marker', live_interval: true
        });
        oracle('injected_script', 'heartbeat_script_loaded', {
          src: heartbeatSrc, global: '__VESTIGE_E__'
        });
      }
    }, 500);

    // B: page-origin localStorage and IndexedDB.
    const storageKey = 'vstg_e_' + runId;
    localStorage.setItem(storageKey, canary);
    oracle('local_storage', 'local_storage_written', { key: storageKey });
    try {
      const dbName = await writeIndexedDb();
      oracle('indexeddb', 'indexeddb_written', { database: dbName, store: 'records', key: 'probe' });
    } catch (error) {
      oracle('indexeddb_failed', 'indexeddb_error', { message: String(error) });
    }

    // C: script cookie plus HttpOnly cookie through the extension worker.
    const scriptCookie = 'vstg_e_' + runId + '_doc';
    document.cookie = scriptCookie + '=' + encodeURIComponent(canary) +
      '; path=/; max-age=86400; SameSite=Lax';
    oracle('cookie', 'document_cookie_written', { name: scriptCookie, httpOnly: false });
    const httpOnlyName = 'vstg_e_' + runId + '_http';
    try {
      const result = await chrome.runtime.sendMessage({
        kind: 'cookie', run_id: runId, canary,
        url: location.origin + '/', name: httpOnlyName, value: canary
      });
      if (result && result.ok) {
        oracle('cookie', 'http_only_cookie_written', { name: httpOnlyName, httpOnly: true });
      }
    } catch (_error) {}

    // D: site-served service worker registration and CacheStorage.
    injectScript('vstg-e-sw-injector', 'sw', 'e');
    const deadline = Date.now() + 7000;
    const poll = setInterval(() => {
      if (document.documentElement.dataset.vstgSwRegistered === runId) {
        clearInterval(poll);
        oracle('service_worker', 'site_sw_registered', {
          script: '/sw.js?run_id=' + runId, scope: '/'
        });
        oracle('cache_storage', 'site_sw_cache_expected', {
          cache: 'vstg-sw-' + runId
        });
      } else if (Date.now() > deadline) {
        clearInterval(poll);
      }
    }, 150);
  };

  const button = document.getElementById('vstg-trigger');
  if (button) button.addEventListener('click', trigger);
  if (document.documentElement.dataset.vstgTriggered === runId) trigger();
})();
