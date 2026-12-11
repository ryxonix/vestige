// Vestige A: DOM marker plus a page-world interval that outlives the extension.
(() => {
  const params = new URLSearchParams(location.search);
  const runId = params.get('run_id') || '';
  const tag = 'a';
  let canaries = {};
  try {
    canaries = JSON.parse(document.getElementById('vstg-canary-map')?.textContent || '{}');
  } catch (_error) { canaries = {}; }
  const canary = canaries[tag] || document.getElementById('vstg-canary')?.dataset.canary || '';
  if (!runId || !canary) return;
  if (document.documentElement.dataset.vstgALoaded === runId) return;
  document.documentElement.dataset.vstgALoaded = runId;

  const oracle = (artifactClass, event, detail) => {
    chrome.runtime.sendMessage({
      kind: 'oracle', run_id: runId, canary, artifact_class: artifactClass,
      event, detail: detail || {}
    }).catch(() => {});
  };

  const trigger = () => {
    if (document.documentElement.dataset.vstgADone === runId) return;
    document.documentElement.dataset.vstgADone = runId;

    const script = document.createElement('script');
    script.id = 'vstg-a-heartbeat-injector';
    script.setAttribute('data-vstg-artifact', 'a-injector');
    script.setAttribute('data-canary', canary);
    script.setAttribute('data-run-id', runId);
    const instrument = new URL('/instrument.js', location.origin);
    instrument.searchParams.set('mode', 'heartbeat');
    instrument.searchParams.set('tag', 'a');
    instrument.searchParams.set('run_id', runId);
    instrument.searchParams.set('canary', canary);
    script.src = instrument.toString();
    script.addEventListener('load', () => {
      oracle('injected_script', 'heartbeat_script_loaded', {
        src: instrument.toString(), global: '__VESTIGE_A__'
      });
    }, { once: true });
    document.documentElement.appendChild(script);

    setTimeout(() => {
      if (window.__VESTIGE_A__ || document.getElementById('vstg-a-marker')) {
        oracle('dom_node', 'heartbeat_marker_created', {
          selector: '#vstg-a-marker', live_interval: true
        });
      }
    }, 350);
  };

  const button = document.getElementById('vstg-trigger');
  if (button) button.addEventListener('click', trigger);
  if (document.documentElement.dataset.vstgTriggered === runId) trigger();
})();
