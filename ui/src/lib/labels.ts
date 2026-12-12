export const ARTIFACT_TYPE_LABELS: Record<string, string> = {
  cookie: "Cookie",
  local_storage: "localStorage",
  session_storage: "sessionStorage",
  indexeddb: "IndexedDB",
  cache_storage: "CacheStorage",
  service_worker: "Service worker",
  profile_file: "Profile file",
  mutated_dom: "DOM mutation",
  network: "Network",
};

export const ARTIFACT_TYPE_ORDER = [
  "cookie",
  "local_storage",
  "indexeddb",
  "cache_storage",
  "service_worker",
  "session_storage",
  "profile_file",
  "mutated_dom",
];

export const STAGE_LABELS: Record<string, string> = {
  active: "Active session",
  residue: "After uninstall",
  S7a: "S7a · cookies",
  S7b: "S7b · storage",
  S7c: "S7c · worker",
  S7d: "S7d · cache",
  S7: "S7 · all site data",
};

export const EVICTION_OPERATIONS: Record<string, string> = {
  S7a: "Clear cookies only",
  S7b: "Clear localStorage + IndexedDB",
  S7c: "Unregister service workers",
  S7d: "Clear CacheStorage only",
  S7: "Clear all remaining site data",
};

export interface TraceStage {
  key: string;
  code: string;
  label: string;
  short: string;
}

export const TRACE_STAGES: TraceStage[] = [
  { key: "active", code: "ACT", label: "Observed during the extension session", short: "A" },
  { key: "residue", code: "RES", label: "Present after uninstall, before eviction", short: "R" },
  { key: "S7a", code: "S7a", label: "Cookies cleared", short: "a" },
  { key: "S7b", code: "S7b", label: "localStorage + IndexedDB cleared", short: "b" },
  { key: "S7c", code: "S7c", label: "Service workers unregistered", short: "c" },
  { key: "S7d", code: "S7d", label: "CacheStorage cleared", short: "d" },
  { key: "S7", code: "S7", label: "All remaining site data cleared", short: "7" },
];

export const SCAN_STATUS_LABELS: Record<string, string> = {
  queued: "Queued",
  running: "Running",
  complete: "Complete",
  failed: "Failed",
  cancelled: "Cancelled",
  interrupted: "Interrupted",
};

export const STAGE_STATUS_LABELS: Record<string, string> = {
  pending: "Pending",
  running: "Running",
  complete: "Complete",
  failed: "Failed",
  skipped: "Skipped",
  cancelled: "Cancelled",
};

export const EVENT_TONES: Record<string, string> = {
  scan: "muted",
  extension: "ink",
  browser: "ink",
  plan: "muted",
  visit: "blue",
  network: "blue",
  storage_write: "amber",
  worker: "green",
  install: "green",
  uninstall: "green",
  trigger: "ink",
  eviction: "rust",
  disk: "muted",
  warning: "amber",
  error: "rust",
  cancel: "muted",
  complete: "green",
};

export const CAPABILITY_TONE = "rust";

export const SOURCE_KIND_LABELS: Record<string, string> = {
  folder: "Unpacked folder",
  crx: "CRX package",
  zip: "ZIP / XPI archive",
  archive: "ZIP / XPI archive",
  cws: "Chrome Web Store",
  id: "Chrome Web Store ID",
  url: "Chrome Web Store URL",
};

export function typeLabel(type: string): string {
  return ARTIFACT_TYPE_LABELS[type] ?? type.replace(/_/g, " ");
}
