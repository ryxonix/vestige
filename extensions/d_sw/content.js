// Vestige D: inject a page-world registration for a site-served worker.
// The residual is the registration and cache, not attacker-controlled worker
// code: Chromium MV3 cannot fabricate the worker script as Firefox once could.
(() => {
  const params = new URLSearchParams(location.search);
  const runId = params.get('run_id') || '';
  const tag = 'd';
  let canaries = {};
  try {
    canaries = JSON.parse(document.getElementById('vstg-canary-map')?.textContent || '{}');
  } catch (_error) { canaries = {}; }
  const canary = canaries[tag] || document.getElementById('vstg-canary')?.dataset.canary || '';
  if (!runId || !canary) return;
  if (document.documentElement.dataset.vstgDLoaded === runId) return;
  document.documentElement.dataset.vstgDLoaded = runId;

  const oracle = (artifactClass, event, detail) => {
    chrome.runtime.sendMessage({
      kind: 'oracle', run_id: runId, canary, artifact_class: artifactClass,
      event, detail: detail || {}
    }).catch(() => {});
  };

  const trigger = () => {
    if (document.documentElement.dataset.vstgDDone === runId) return;
    document.documentElement.dataset.vstgDDone = runId;

    const script = document.createElement('script');
    script.id = 'vstg-d-sw-injector';
    script.setAttribute('data-vstg-artifact', 'd-sw-injector');
    script.setAttribute('data-canary', canary);
    script.setAttribute('data-run-id', runId);
    const instrument = new URL('/instrument.js', location.origin);
    instrument.searchParams.set('mode', 'sw');
    instrument.searchParams.set('tag', 'd');
    instrument.searchParams.set('run_id', runId);
    instrument.searchParams.set('canary', canary);
    script.src = instrument.toString();
    document.documentElement.appendChild(script);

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
