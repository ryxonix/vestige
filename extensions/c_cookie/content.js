// Vestige C: script-readable and HttpOnly cookies carrying the page canary.
(() => {
  const params = new URLSearchParams(location.search);
  const runId = params.get('run_id') || '';
  const tag = 'c';
  let canaries = {};
  try {
    canaries = JSON.parse(document.getElementById('vstg-canary-map')?.textContent || '{}');
  } catch (_error) { canaries = {}; }
  const canary = canaries[tag] || document.getElementById('vstg-canary')?.dataset.canary || '';
  if (!runId || !canary) return;
  if (document.documentElement.dataset.vstgCLoaded === runId) return;
  document.documentElement.dataset.vstgCLoaded = runId;

  const oracle = (artifactClass, event, detail) => {
    chrome.runtime.sendMessage({
      kind: 'oracle', run_id: runId, canary, artifact_class: artifactClass,
      event, detail: detail || {}
    }).catch(() => {});
  };

  const trigger = async () => {
    if (document.documentElement.dataset.vstgCDone === runId) return;
    document.documentElement.dataset.vstgCDone = runId;

    const scriptCookie = 'vstg_c_' + runId;
    document.cookie = scriptCookie + '=' + encodeURIComponent(canary) +
      '; path=/; max-age=86400; SameSite=Lax';
    oracle('cookie', 'document_cookie_written', { name: scriptCookie, httpOnly: false });

    const httpOnlyName = 'vstg_c_http_' + runId;
    try {
      const result = await chrome.runtime.sendMessage({
        kind: 'cookie', run_id: runId, canary,
        url: location.origin + '/', name: httpOnlyName, value: canary
      });
      if (result && result.ok) {
        oracle('cookie', 'http_only_cookie_written', { name: httpOnlyName, httpOnly: true });
      }
    } catch (_error) {
      // The script cookie is still a valid residual; do not fail the trigger.
    }
  };

  const button = document.getElementById('vstg-trigger');
  if (button) button.addEventListener('click', trigger);
  if (document.documentElement.dataset.vstgTriggered === runId) trigger();
})();
