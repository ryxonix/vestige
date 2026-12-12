import { useMemo, useState } from "react";

import { fileUrl } from "../api";
import { fmtDateTime, fmtTime, num, plural } from "../lib/format";
import { STAGE_LABELS, typeLabel } from "../lib/labels";
import type { DiskSummary, EventRecord, Scan, Screenshot } from "../types";
import { ArtifactLedger } from "./ArtifactLedger";
import { Drawer } from "./Dialog";
import { EventFeed } from "./EventFeed";
import { Icon } from "./Icon";
import { CopyButton } from "./Page";
import { StageTable } from "./StageRail";

type TabId = "artifacts" | "network" | "storage" | "dom" | "disk" | "screens" | "run";

const TABS: Array<{ id: TabId; label: string }> = [
  { id: "artifacts", label: "Artifacts" },
  { id: "network", label: "Network" },
  { id: "storage", label: "Storage writes" },
  { id: "dom", label: "Page changes" },
  { id: "disk", label: "Disk" },
  { id: "screens", label: "Screens" },
  { id: "run", label: "Run log" },
];

function phaseLabel(phase: string): string {
  if (phase === "baseline") return "Before install";
  if (phase === "active") return "Extension active";
  if (phase === "residue") return "After uninstall";
  return STAGE_LABELS[phase] ?? phase;
}

export function EvidenceTabs({ scan, events }: { scan: Scan; events: EventRecord[] }) {
  const [tab, setTab] = useState<TabId>("artifacts");
  const requests = scan.requests ?? [];
  const storage = scan.storage_events ?? [];
  const mutations = scan.mutations ?? [];
  const screenshots = scan.screenshots ?? [];
  const artifacts = scan.artifacts ?? [];

  const counts: Record<TabId, number> = {
    artifacts: artifacts.length,
    network: requests.length,
    storage: storage.length,
    dom: mutations.length,
    disk: (scan.summary.disk?.matched_files ?? 0) + 1,
    screens: screenshots.length,
    run: events.length + scan.stages.length,
  };

  const activeTab = TABS.find((item) => item.id === tab) ?? TABS[0];

  return (
    <div className="evidence">
      <div className="tab-bar" role="tablist" aria-label="Evidence views">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            className={`tab ${tab === item.id ? "is-active" : ""}`}
            onClick={() => setTab(item.id)}
          >
            {item.label}
            <span className="tab-count mono">{counts[item.id]}</span>
          </button>
        ))}
      </div>

      <div className="tab-panel" role="tabpanel" aria-label={activeTab.label}>
        {tab === "artifacts" ? <ArtifactLedger scan={scan} /> : null}
        {tab === "network" ? <NetworkPanel scan={scan} requests={requests} /> : null}
        {tab === "storage" ? <StoragePanel scan={scan} storage={storage} /> : null}
        {tab === "dom" ? <DomPanel scan={scan} mutations={mutations} /> : null}
        {tab === "disk" ? <DiskPanel scan={scan} /> : null}
        {tab === "screens" ? <ScreensPanel scan={scan} screenshots={screenshots} /> : null}
        {tab === "run" ? (
          <div className="run-panel">
            <div className="run-columns">
              <div>
                <h3 className="panel-title">Stages</h3>
                <StageTable stages={scan.stages} />
              </div>
              <div>
                <h3 className="panel-title">Event log</h3>
                <EventFeed events={events} newestFirst={false} limit={600} showSeq />
              </div>
            </div>
            <div className="panel-note">
              <Icon name="file" size={14} />
              <span>
                The full log is persisted at{" "}
                <code>events.jsonl</code> in the case directory. Events are appended as
                the pipeline runs.
              </span>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}

function NetworkPanel({
  scan,
  requests,
}: {
  scan: Scan;
  requests: NonNullable<Scan["requests"]>;
}) {
  const domains = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const request of requests) {
      counts[request.host] = (counts[request.host] ?? 0) + 1;
    }
    return Object.entries(counts).sort((a, b) => b[1] - a[1]);
  }, [requests]);

  if (requests.length === 0) {
    return (
      <div className="empty-inline panel-empty">
        <strong>No network attempts were captured.</strong>
        <span>
          The extension did not request a URL from the generated pages. This is limited
          to the exercised pages and the capture window.
        </span>
      </div>
    );
  }

  return (
    <div>
      <div className="domain-strip">
        <span className="filter-label mono">Hosts</span>
        {domains.map(([host, count]) => (
          <span className="domain-chip" key={host}>
            <span className="mono">{host}</span>
            <span className="domain-count mono">{count}</span>
          </span>
        ))}
      </div>
      <div className="table-scroll tall">
        <table className="ledger-table">
          <thead>
            <tr>
              <th style={{ width: 92 }}>Time</th>
              <th style={{ width: 64 }}>Method</th>
              <th style={{ width: 160 }}>Host</th>
              <th style={{ width: 105 }}>Type</th>
              <th>URL</th>
            </tr>
          </thead>
          <tbody>
            {requests.map((request, index) => (
              <tr key={`${request.at}-${index}`}>
                <td className="mono muted">{fmtTime(request.at)}</td>
                <td className="mono">{request.method}</td>
                <td className="mono">{request.host}</td>
                <td className="mono muted">{request.resource_type || "—"}</td>
                <td className="mono url-cell" title={request.url}>
                  {request.url}
                  {request.frame_url ? (
                    <span className="frame-note">frame {request.frame_url}</span>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="panel-note">
        <Icon name="alert" size={14} />
        <span>
          Attempts are recorded at the browser context and resolved to loopback. Vestige
          cannot infer intent from a URL; this is a request ledger, not a verdict.
        </span>
      </div>
      <div className="panel-copy">
        <CopyButton
          value={JSON.stringify(requests, null, 2)}
          label={`copy ${plural(requests.length, "request")}`}
        />
        <a
          className="text-link"
          href={fileUrl(scan.id, "evidence/requests.json")}
          target="_blank"
          rel="noreferrer"
        >
          evidence/requests.json <Icon name="arrowUpRight" size={12} />
        </a>
      </div>
    </div>
  );
}

function StoragePanel({
  scan,
  storage,
}: {
  scan: Scan;
  storage: NonNullable<Scan["storage_events"]>;
}) {
  if (storage.length === 0) {
    return (
      <div className="empty-inline panel-empty">
        <strong>No live storage writes were observed.</strong>
        <span>
          The capture listens to page localStorage changes during the active session.
          IndexedDB and CacheStorage are read from snapshots instead.
        </span>
      </div>
    );
  }
  return (
    <div>
      <div className="table-scroll">
        <table className="ledger-table">
          <thead>
            <tr>
              <th style={{ width: 92 }}>Time</th>
              <th style={{ width: 80 }}>Event</th>
              <th style={{ width: 200 }}>Origin</th>
              <th style={{ width: 240 }}>Key</th>
              <th>Value preview</th>
            </tr>
          </thead>
          <tbody>
            {[...storage].reverse().map((event, index) => (
              <tr key={`${event.at}-${index}`}>
                <td className="mono muted">{fmtTime(event.at)}</td>
                <td>
                  <span className={`kind-tag kind-${event.kind}`}>{event.kind}</span>
                </td>
                <td className="mono">{event.origin}</td>
                <td className="mono key-cell">{event.key}</td>
                <td className="mono url-cell">{event.value || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="panel-note">
        <Icon name="file" size={14} />
        <span>
          Writes are observed live through DOM storage events, then verified against the
          stored artifact snapshot.
        </span>
      </div>
      <div className="panel-copy">
        <a
          className="text-link"
          href={fileUrl(scan.id, "evidence/storage-events.json")}
          target="_blank"
          rel="noreferrer"
        >
          evidence/storage-events.json <Icon name="arrowUpRight" size={12} />
        </a>
      </div>
    </div>
  );
}

function DomPanel({
  scan,
  mutations,
}: {
  scan: Scan;
  mutations: NonNullable<Scan["mutations"]>;
}) {
  if (mutations.length === 0) {
    return (
      <div className="empty-inline panel-empty">
        <strong>No DOM mutations were observed.</strong>
        <span>
          The trigger page watches for inserted or changed nodes while the extension is
          active. A quiet page does not prove the extension cannot mutate pages it was
          not given in this scan.
        </span>
      </div>
    );
  }
  return (
    <div>
      <div className="table-scroll">
        <table className="ledger-table">
          <thead>
            <tr>
              <th style={{ width: 92 }}>Time</th>
              <th style={{ width: 150 }}>Host</th>
              <th style={{ width: 74 }}>Tag</th>
              <th style={{ width: 230 }}>Selector</th>
              <th>Text / attributes</th>
            </tr>
          </thead>
          <tbody>
            {[...mutations].reverse().map((mutation, index) => {
              const when =
                typeof mutation.at === "number"
                  ? new Date(mutation.at).toISOString()
                  : mutation.received_at ?? String(mutation.at);
              return (
                <tr key={`${mutation.selector}-${index}`}>
                  <td className="mono muted">{fmtTime(when)}</td>
                  <td className="mono">{mutation.host || "—"}</td>
                  <td className="mono">{mutation.tag || "—"}</td>
                  <td className="mono key-cell">{mutation.selector || "—"}</td>
                  <td>
                    {mutation.text ? (
                      <span className="mutation-text">{mutation.text}</span>
                    ) : null}
                    <span className="attr-line mono">
                      {Object.entries(mutation.attrs ?? {})
                        .slice(0, 4)
                        .map(([key, value]) => `${key}="${value}"`)
                        .join(" ")}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="panel-note">
        <Icon name="file" size={14} />
        <span>
          Mutations come from a page-world observer, not from extension self-report. The
          ledger is de-duplicated by selector and tag.
        </span>
      </div>
      <div className="panel-copy">
        <CopyButton
          value={JSON.stringify(mutations, null, 2)}
          label={`copy ${plural(mutations.length, "mutation")}`}
        />
        <a
          className="text-link"
          href={fileUrl(scan.id, "evidence/mutations.json")}
          target="_blank"
          rel="noreferrer"
        >
          evidence/mutations.json <Icon name="arrowUpRight" size={12} />
        </a>
      </div>
    </div>
  );
}

function DiskPanel({ scan }: { scan: Scan }) {
  const disk: DiskSummary = scan.summary.disk ?? scan.coverage.disk ?? {};
  const files = (scan.artifacts ?? []).filter(
    (artifact) => artifact.type === "profile_file",
  );
  const facts = [
    {
      label: "Extension directory",
      value: disk.extension_dir_present ? "present" : "not present",
      ok: disk.extension_dir_present,
    },
    {
      label: "Local Extension Settings",
      value: disk.local_extension_settings_present ? "present" : "not present",
      ok: disk.local_extension_settings_present,
    },
    {
      label: "Sync Extension Settings",
      value: disk.sync_extension_settings_present ? "present" : "not present",
      ok: disk.sync_extension_settings_present,
    },
    {
      label: "Preferences reference",
      value: disk.preferences_reference ? "named" : "not named",
      ok: disk.preferences_reference,
    },
  ];

  return (
    <div>
      <div className="disk-grid">
        {facts.map((fact) => (
          <div className="disk-fact" key={fact.label}>
            <span className="disk-fact-label">{fact.label}</span>
            <span className={`disk-fact-value ${fact.ok ? "is-present" : ""}`}>
              {fact.value}
            </span>
          </div>
        ))}
        <div className="disk-fact">
          <span className="disk-fact-label">Matched files</span>
          <span className="disk-fact-value mono">{num(disk.matched_files)}</span>
        </div>
        <div className="disk-fact">
          <span className="disk-fact-label">Raw profile</span>
          <span className={`disk-fact-value ${scan.options.keep_profile ? "is-present" : ""}`}>
            {scan.options.keep_profile ? "retained" : "deleted after read"}
          </span>
        </div>
      </div>

      {disk.profile_root ? (
        <div className="path-block">
          <span className="filter-label mono">Profile root</span>
          <code>{disk.profile_root}</code>
          <CopyButton value={disk.profile_root} label="path" />
        </div>
      ) : null}

      <div className="panel-note">
        <Icon name="alert" size={14} />
        <span>
          Disk matches are references to the extension ID inside the disposable profile.
          They are not page data and are excluded from the residual count. The raw
          profile is deleted after this manifest is read unless retention was requested.
        </span>
      </div>

      {files.length ? (
        <div className="table-scroll">
          <table className="ledger-table">
            <thead>
              <tr>
                <th>Profile path</th>
                <th style={{ width: 110 }}>Kind</th>
                <th style={{ width: 100, textAlign: "right" }}>Size</th>
              </tr>
            </thead>
            <tbody>
              {files.map((file) => {
                const meta = file.metadata as { preference_reference?: boolean };
                return (
                  <tr key={file.id}>
                    <td className="mono key-cell">{file.key}</td>
                    <td>
                      <span className="type-tag">
                        {meta.preference_reference ? "preference" : "profile file"}
                      </span>
                    </td>
                    <td className="mono num-cell">
                      {num((file.metadata as { size?: number }).size ?? 0)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="empty-inline panel-empty">
          <strong>No extension-linked profile files were found.</strong>
          <span>
            The profile did not name this extension ID in its file paths or preference
            files when it was read.
          </span>
        </div>
      )}
    </div>
  );
}

function ScreensPanel({
  scan,
  screenshots,
}: {
  scan: Scan;
  screenshots: Screenshot[];
}) {
  const [preview, setPreview] = useState<Screenshot | null>(null);
  const phases = useMemo(() => {
    const groups: Record<string, Screenshot[]> = {};
    for (const shot of screenshots) {
      (groups[shot.phase] ??= []).push(shot);
    }
    return Object.entries(groups);
  }, [screenshots]);

  if (screenshots.length === 0) {
    return (
      <div className="empty-inline panel-empty">
        <strong>No screenshots were captured.</strong>
        <span>
          Screens are written during the baseline and active passes. A cancelled or
          failed scan may stop before any image is produced.
        </span>
      </div>
    );
  }

  return (
    <div>
      {phases.map(([phase, shots]) => (
        <div className="shot-group" key={phase}>
          <div className="shot-group-head">
            <span className="panel-title">{phaseLabel(phase)}</span>
            <span className="mono muted">{plural(shots.length, "frame")}</span>
          </div>
          <div className="shot-grid">
            {shots.map((shot) => (
              <button
                type="button"
                className="shot-card"
                key={shot.path}
                onClick={() => setPreview(shot)}
              >
                <span className="shot-frame">
                  <img
                    src={fileUrl(scan.id, shot.path)}
                    alt={`${shot.host} during ${phaseLabel(phase)}`}
                    loading="lazy"
                  />
                </span>
                <span className="shot-caption">
                  <span className="mono">{shot.host}</span>
                  <span className="shot-url">{shot.url}</span>
                </span>
              </button>
            ))}
          </div>
        </div>
      ))}
      <Drawer
        open={preview !== null}
        onClose={() => setPreview(null)}
        kicker={preview ? phaseLabel(preview.phase) : ""}
        title={preview?.host ?? ""}
        footer={
          preview ? (
            <a
              className="text-link"
              href={fileUrl(scan.id, preview.path)}
              target="_blank"
              rel="noreferrer"
            >
              open original <Icon name="arrowUpRight" size={12} />
            </a>
          ) : null
        }
      >
        {preview ? (
          <>
            <img
              className="shot-full"
              src={fileUrl(scan.id, preview.path)}
              alt={`${preview.host} during ${phaseLabel(preview.phase)}`}
            />
            <div className="drawer-timestamp mono">{preview.url}</div>
            <div className="drawer-timestamp mono">
              {fmtDateTime(scan.created_at)} · {preview.name}
            </div>
          </>
        ) : null}
      </Drawer>
    </div>
  );
}
