// Shared oracle/background glue for all controlled Vestige extensions.
// The oracle is ground truth for evaluation; the detector never reads it
// while classifying artifacts.
const ORACLE_URL = 'http://127.0.0.1:8765/oracle';

async function postOracle(message) {
  const payload = {
    run_id: message.run_id,
    canary: message.canary || '',
    extension: chrome.runtime.id,
    extension_name: chrome.runtime.getManifest().name,
    artifact_class: message.artifact_class || '',
    event: message.event || 'artifact',
    detail: message.detail || {},
    source: 'extension',
    sent_at: new Date().toISOString()
  };
  const response = await fetch(ORACLE_URL, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(payload)
  });
  if (!response.ok && response.status !== 204) {
    throw new Error('oracle HTTP ' + response.status);
  }
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message || typeof message !== 'object') return false;

  if (message.kind === 'oracle') {
    postOracle(message)
      .then(() => sendResponse({ ok: true }))
      .catch((error) => sendResponse({ ok: false, error: String(error) }));
    return true;
  }

  if (message.kind === 'cookie') {
    chrome.cookies.set({
      url: message.url,
      name: message.name,
      value: message.value,
      path: '/',
      expirationDate: Math.floor(Date.now() / 1000) + 86400,
      httpOnly: true,
      sameSite: 'lax'
    }).then((cookie) => sendResponse({ ok: true, cookie }))
      .catch((error) => sendResponse({ ok: false, error: String(error) }));
    return true;
  }

  return false;
});
