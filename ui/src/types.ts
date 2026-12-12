export type ScanStatus =
  | "queued"
  | "running"
  | "complete"
  | "failed"
  | "cancelled"
  | "interrupted";

export type StageStatus =
  | "pending"
  | "running"
  | "complete"
  | "failed"
  | "skipped"
  | "cancelled";

export type ArtifactStatus =
  | "observed"
  | "residual"
  | "persistent"
  | "evicted"
  | "reference"
  | "baseline";

export interface BrowserInfo {
  id: string;
  name: string;
  family: string;
  path: string | null;
  version: string;
  supported: boolean;
  note: string;
}

export interface Stage {
  id: string;
  label: string;
  status: StageStatus;
  detail: string;
  started_at?: string;
  finished_at?: string;
}

export interface Capability {
  key: string;
  label: string;
  token: string;
}

export interface ExtensionInfo {
  name?: string;
  version?: string;
  description?: string;
  manifest_version?: number;
  extension_id?: string;
  runtime_id?: string;
  install_method?: string;
  source_kind?: string;
  source_value?: string;
  tree_hash?: string;
  permissions?: string[];
  optional_permissions?: string[];
  host_permissions?: string[];
  content_matches?: string[];
  all_matches?: string[];
  service_worker?: string;
  options_page?: string;
  popup?: string;
  warnings?: string[];
  manifest?: Record<string, unknown>;
  capabilities?: Capability[];
  icon?: string;
}

export interface Artifact {
  id: string;
  type: string;
  origin: string;
  container: string;
  key: string;
  value_preview: string;
  value_hash: string;
  size: number;
  metadata: Record<string, unknown>;
  status: ArtifactStatus;
  confidence: string;
  first_seen: string;
  last_seen: string;
  evicted_at: string | null;
}

export interface RequestRecord {
  at: string;
  method: string;
  url: string;
  resource_type: string;
  frame_url: string;
  host: string;
  phase: string;
}

export interface StorageEvent {
  at: string;
  kind: string;
  origin: string;
  key: string;
  value: string;
  phase: string;
}

export interface MutationRecord {
  at: number | string;
  tag: string;
  id?: string;
  classes?: string;
  selector: string;
  attrs: Record<string, string>;
  text: string;
  host: string;
  seq?: number;
  received_at?: string;
}

export interface Screenshot {
  phase: string;
  host: string;
  url: string;
  name: string;
  path: string;
}

export interface TriggerPage {
  url: string;
  host: string;
  scheme: string;
  pattern: string;
  path?: string;
}

export interface DiskSummary {
  matched_files?: number;
  extension_dir_present?: boolean;
  local_extension_settings_present?: boolean;
  sync_extension_settings_present?: boolean;
  preferences_reference?: boolean;
  profile_root?: string;
}

export interface Summary {
  residual_total?: number;
  persistent_total?: number;
  evicted_total?: number;
  observed_total?: number;
  disk_references?: number;
  by_type?: Record<string, number>;
  evicted_by_stage?: Record<string, number>;
  persistent_by_type?: Record<string, number>;
  requests?: number;
  domains?: string[];
  storage_writes?: number;
  mutations?: number;
  worker_started?: boolean;
  content_script_observed?: boolean;
  disk?: DiskSummary;
}

export interface Coverage {
  installed_id?: string;
  worker_started?: boolean;
  worker_targets?: Array<Record<string, unknown>>;
  trigger_pages?: number;
  mutations?: number;
  storage_writes?: number;
  requests?: number;
  content_script_observed?: boolean;
  uninstalled?: boolean;
  disk?: DiskSummary;
  [key: string]: unknown;
}

export interface ScanOptions {
  source?: string;
  browser_id?: string;
  headless?: boolean;
  trigger_limit?: number;
  keep_profile?: boolean;
}

export interface Scan {
  id: string;
  created_at: string;
  updated_at: string;
  status: ScanStatus;
  phase: string;
  progress: number;
  message: string;
  extension: ExtensionInfo;
  browser: { id?: string; name?: string; version?: string };
  options: ScanOptions;
  stages: Stage[];
  coverage: Coverage;
  summary: Summary;
  paths: Record<string, string>;
  warnings: string[];
  error: string | null;
  event_count: number;
  triggers?: TriggerPage[];
  artifacts?: Artifact[];
  screenshots?: Screenshot[];
  requests?: RequestRecord[];
  storage_events?: StorageEvent[];
  mutations?: MutationRecord[];
  baseline_count?: number;
  finished_at?: string;
  cancel_requested?: boolean;
}

export interface ScanSummary {
  id: string;
  created_at: string;
  updated_at: string;
  status: ScanStatus;
  phase: string;
  progress: number;
  message: string;
  extension: {
    name: string;
    version: string;
    extension_id: string;
    icon?: string | null;
    source_kind?: string;
  };
  browser: { name: string; version: string };
  options: ScanOptions;
  summary: Summary;
  coverage: Coverage;
  event_count: number;
  report: boolean;
  error: string | null;
  finished_at?: string;
}

export interface EventRecord {
  seq: number;
  at: string;
  type: string;
  title: string;
  detail: string;
  data: Record<string, unknown>;
}

export interface OverviewStats {
  scans: number;
  complete: number;
  residual: number;
  persistent: number;
  network_attempts: number;
  running: string | null;
}

export interface Overview {
  stats: OverviewStats;
  scans: ScanSummary[];
  browsers: BrowserInfo[];
}

export interface Health {
  ok: boolean;
  version: string;
  data_root: string;
  running: string | null;
  time: string;
}

export interface BundlePreview {
  name: string;
  version: string;
  description: string;
  manifest_version: number;
  extension_id: string;
  source_kind: string;
  source_value: string;
  tree_hash: string;
  permissions: string[];
  optional_permissions: string[];
  host_permissions: string[];
  content_matches: string[];
  all_matches: string[];
  service_worker: string | null;
  options_page: string | null;
  popup: string | null;
  warnings: string[];
  manifest: Record<string, unknown>;
  capabilities: Capability[];
  icon_url?: string;
  inspect_token?: string;
}

export interface ScanEnvelope {
  scan: Scan;
  events: EventRecord[];
  next: number;
}

export interface EventsEnvelope {
  events: EventRecord[];
  next: number;
}
