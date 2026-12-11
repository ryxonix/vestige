// Vestige B: page-origin localStorage and IndexedDB writes.
(() => {
  const params = new URLSearchParams(location.search);
  const runId = params.get('run_id') || '';
  const tag = 'b';
  let canaries = {};
  try {
    canaries = JSON.parse(document.getElementById('vstg-canary-map')?.textContent || '{}');
  } catch (_error) { canaries = {}; }
  const canary = canaries[tag] || document.getElementById('vstg-canary')?.dataset.canary || '';
  if (!runId || !canary) return;
  if (document.documentElement.dataset.vstgBLoaded === runId) return;
  document.documentElement.dataset.vstgBLoaded = runId;

  const oracle = (artifactClass, event, detail) => {
    chrome.runtime.sendMessage({
      kind: 'oracle', run_id: runId, canary, artifact_class: artifactClass,
      event, detail: detail || {}
    }).catch(() => {});
  };

  const writeIndexedDb = () => new Promise((resolve, reject) => {
    const dbName = 'vstg_b_' + runId;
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
        canary, run_id: runId, marker: 'vstg_b_record',
        writtenAt: new Date().toISOString()
      }, 'probe');
      tx.oncomplete = () => { db.close(); resolve(dbName); };
      tx.onerror = () => reject(tx.error || new Error('IndexedDB transaction failed'));
    };
  });

  const trigger = async () => {
    if (document.documentElement.dataset.vstgBDone === runId) return;
    document.documentElement.dataset.vstgBDone = runId;
    const key = 'vstg_b_' + runId;
    localStorage.setItem(key, canary);
    oracle('local_storage', 'local_storage_written', { key });
    try {
      const dbName = await writeIndexedDb();
      oracle('indexeddb', 'indexeddb_written', { database: dbName, store: 'records', key: 'probe' });
    } catch (error) {
      oracle('indexeddb_failed', 'indexeddb_error', { message: String(error) });
    }
  };

  const button = document.getElementById('vstg-trigger');
  if (button) button.addEventListener('click', trigger);
  if (document.documentElement.dataset.vstgTriggered === runId) trigger();
})();
