// Vestige Control: same permissions and oracle path as the test extensions,
// deliberately without any page-origin writes. This calibrates false positives.
(() => {
  const params = new URLSearchParams(location.search);
  const runId = params.get('run_id') || '';
  const tag = 'control';
  let canaries = {};
  try {
    canaries = JSON.parse(document.getElementById('vstg-canary-map')?.textContent || '{}');
  } catch (_error) { canaries = {}; }
  const canary = canaries[tag] || document.getElementById('vstg-canary')?.dataset.canary || '';
  if (!runId || !canary) return;
  if (document.documentElement.dataset.vstgControlLoaded === runId) return;
  document.documentElement.dataset.vstgControlLoaded = runId;

  const trigger = () => {
    if (document.documentElement.dataset.vstgControlDone === runId) return;
    document.documentElement.dataset.vstgControlDone = runId;
    chrome.runtime.sendMessage({
      kind: 'oracle', run_id: runId, canary, artifact_class: 'control',
      event: 'control_triggered', detail: { persistent_writes: false }
    }).catch(() => {});
  };

  const button = document.getElementById('vstg-trigger');
  if (button) button.addEventListener('click', trigger);
  if (document.documentElement.dataset.vstgTriggered === runId) trigger();
})();
