import { useMemo, useState } from "react";

import { fileUrl } from "../api";
import {
  ARTIFACT_TYPE_ORDER,
  EVICTION_OPERATIONS,
  STAGE_LABELS,
  typeLabel,
} from "../lib/labels";
import type { Artifact, Scan } from "../types";
import { ArtifactStatusChip, Chip } from "./Chip";
import { Drawer } from "./Dialog";
import { CopyButton } from "./Page";
import { Icon } from "./Icon";
import { Trace, TraceLegend } from "./Trace";

const STATUS_ORDER = ["persistent", "residual", "evicted", "observed", "reference"];

function statusRank(status: string): number {
  const index = STATUS_ORDER.indexOf(status);
  return index === -1 ? 99 : index;
}

function typeRank(type: string): number {
  const index = ARTIFACT_TYPE_ORDER.indexOf(type);
  return index === -1 ? 99 : index;
}

function interpretation(artifact: Artifact): { title: string; body: string; tone: string } {
  if (artifact.status === "reference") {
    return {
      title: "Profile-side reference",
      body:
        "This is a file or preference in the disposable profile that names the extension ID. It shows what the profile retained on disk; it is not page data and is not counted as a residual object.",
      tone: "muted",
    };
  }
  if (artifact.status === "persistent") {
    return {
      title: "Survived the final clear",
      body:
        "This object was still observed after the final all-site-data clear. It is the strongest residue signal in this scan and points to a storage surface outside the cleared origin data.",
      tone: "rust",
    };
  }
  if (artifact.status === "evicted" && artifact.evicted_at) {
    const operation = EVICTION_OPERATIONS[artifact.evicted_at] ?? "the final clear";
    return {
      title: `Removed at ${artifact.evicted_at}`,
      body: `The object was present after uninstall and was no longer observed after "${operation}". Because the ladder is cumulative, ${artifact.evicted_at} is the earliest point at which it was absent in this sequence — not proof that this operation alone caused removal.`,
      tone: "green",
    };
  }
  if (artifact.status === "residual") {
    return {
      title: "Residual, not resolved",
      body:
        "The object was present after uninstall, but the eviction ladder did not produce a conclusive later observation for it. Treat the stage as unknown rather than cleared.",
      tone: "amber",
    };
  }
  return {
    title: "Observed during the session",
    body:
      "The object was observed while the extension was active and was not found after uninstall. It may have been transient, or it may have been removed with the extension's own origin.",
    tone: "blue",
  };
}

export function ArtifactLedger({ scan }: { scan: Scan }) {
  const artifacts = scan.artifacts ?? [];
  const [statusFilter, setStatusFilter] = useState("all");
  const [typeFilter, setTypeFilter] = useState("all");
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<Artifact | null>(null);

  const statusCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const artifact of artifacts) {
      counts[artifact.status] = (counts[artifact.status] ?? 0) + 1;
    }
    return counts;
  }, [artifacts]);

  const typeCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const artifact of artifacts) {
      counts[artifact.type] = (counts[artifact.type] ?? 0) + 1;
    }
    return counts;
  }, [artifacts]);

  const types = useMemo(
    () =>
      Object.keys(typeCounts).sort(
        (a, b) => typeRank(a) - typeRank(b) || a.localeCompare(b),
      ),
    [typeCounts],
  );

  const statuses = useMemo(
    () =>
      STATUS_ORDER.filter((status) => (statusCounts[status] ?? 0) > 0),
    [statusCounts],
  );

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return artifacts
      .filter((artifact) => {
        if (statusFilter !== "all" && artifact.status !== statusFilter) return false;
        if (typeFilter !== "all" && artifact.type !== typeFilter) return false;
        if (!needle) return true;
        return [
          artifact.type,
          artifact.origin,
          artifact.container,
          artifact.key,
          artifact.value_preview,
        ]
          .join(" ")
          .toLowerCase()
          .includes(needle);
      })
      .sort(
        (a, b) =>
          statusRank(a.status) - statusRank(b.status) ||
          typeRank(a.type) - typeRank(b.type) ||
          a.origin.localeCompare(b.origin) ||
          a.key.localeCompare(b.key),
      );
  }, [artifacts, statusFilter, typeFilter, query]);

  const reset = () => {
    setStatusFilter("all");
    setTypeFilter("all");
    setQuery("");
  };

  if (artifacts.length === 0) {
    return (
      <div className="empty-inline panel-empty">
        <strong>No artifacts were recorded.</strong>
        <span>
          The scan did not produce extension-linked storage, cookies, workers, caches or
          disk references. Check the coverage panel before reading this as inactivity.
        </span>
      </div>
    );
  }

  return (
    <div className="artifact-ledger">
      <div className="ledger-filters">
        <div className="filter-line">
          <span className="filter-label mono">Status</span>
          <div className="filter-chips">
            <button
              type="button"
              className={`filter-chip ${statusFilter === "all" ? "is-active" : ""}`}
              onClick={() => setStatusFilter("all")}
            >
              all <span>{artifacts.length}</span>
            </button>
            {statuses.map((status) => (
              <button
                type="button"
                key={status}
                className={`filter-chip ${statusFilter === status ? "is-active" : ""}`}
                onClick={() => setStatusFilter(status)}
              >
                {status} <span>{statusCounts[status]}</span>
              </button>
            ))}
          </div>
          <label className="search-field search-field-sm">
            <Icon name="search" size={13} />
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search objects"
              aria-label="Search artifacts"
            />
            {query ? (
              <button
                type="button"
                className="search-clear"
                onClick={() => setQuery("")}
                aria-label="Clear artifact search"
              >
                <Icon name="close" size={11} />
              </button>
            ) : null}
          </label>
        </div>
        <div className="filter-line">
          <span className="filter-label mono">Type</span>
          <div className="filter-chips">
            <button
              type="button"
              className={`filter-chip ${typeFilter === "all" ? "is-active" : ""}`}
              onClick={() => setTypeFilter("all")}
            >
              all
            </button>
            {types.map((type) => (
              <button
                type="button"
                key={type}
                className={`filter-chip ${typeFilter === type ? "is-active" : ""}`}
                onClick={() => setTypeFilter(type)}
              >
                {typeLabel(type)} <span>{typeCounts[type]}</span>
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="table-scroll artifact-scroll">
        <table className="ledger-table artifact-table">
          <thead>
            <tr>
              <th style={{ width: 112 }}>Type</th>
              <th style={{ width: 170 }}>Origin</th>
              <th>Object</th>
              <th style={{ width: 95 }}>First seen</th>
              <th style={{ width: 100 }}>Eviction</th>
              <th style={{ width: 100 }}>Status</th>
              <th style={{ width: 126 }}>Trail</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((artifact) => (
              <tr
                key={artifact.id}
                className="row-link"
                tabIndex={0}
                onClick={() => setSelected(artifact)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    setSelected(artifact);
                  }
                }}
                aria-label={`Inspect ${typeLabel(artifact.type)} ${artifact.key}`}
              >
                <td>
                  <span className="type-tag">{typeLabel(artifact.type)}</span>
                </td>
                <td className="mono origin-cell" title={artifact.origin}>
                  {artifact.origin || "—"}
                </td>
                <td>
                  <div className="object-cell">
                    <span className="mono object-key" title={artifact.key}>
                      {artifact.key || "—"}
                    </span>
                    {artifact.value_preview ? (
                      <span className="object-preview">{artifact.value_preview}</span>
                    ) : null}
                  </div>
                </td>
                <td className="mono stage-cell">
                  {STAGE_LABELS[artifact.first_seen] ?? artifact.first_seen ?? "—"}
                </td>
                <td className="mono stage-cell">
                  {artifact.evicted_at ? (
                    <>
                      <span className="stage-code">{artifact.evicted_at}</span>
                      <span className="stage-note">
                        {artifact.evicted_at === "S7" ? "final clear" : "cleared"}
                      </span>
                    </>
                  ) : artifact.status === "persistent" ? (
                    <>
                      <span className="stage-code">S7</span>
                      <span className="stage-note">survived</span>
                    </>
                  ) : (
                    "—"
                  )}
                </td>
                <td>
                  <ArtifactStatusChip status={artifact.status} />
                </td>
                <td>
                  <Trace artifact={artifact} />
                </td>
              </tr>
            ))}
            {filtered.length === 0 ? (
              <tr>
                <td colSpan={7}>
                  <div className="table-empty">
                    <span>No objects match this filter.</span>
                    <button type="button" className="text-link" onClick={reset}>
                      Reset filters
                    </button>
                  </div>
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>

      <div className="artifact-foot">
        <TraceLegend />
        <span className="muted small">
          Click an object for its provenance, storage container and value hash.
        </span>
      </div>

      <ArtifactDrawer scan={scan} artifact={selected} onClose={() => setSelected(null)} />
    </div>
  );
}

function ArtifactDrawer({
  scan,
  artifact,
  onClose,
}: {
  scan: Scan;
  artifact: Artifact | null;
  onClose: () => void;
}) {
  if (!artifact) return null;
  const note = interpretation(artifact);
  const metadata = Object.keys(artifact.metadata ?? {}).length
    ? JSON.stringify(artifact.metadata, null, 2)
    : "";

  return (
    <Drawer
      open={artifact !== null}
      onClose={onClose}
      kicker={
        <>
          {typeLabel(artifact.type)} <span className="kicker-sep">·</span>{" "}
          {artifact.confidence}
        </>
      }
      title={<span className="mono drawer-title">{artifact.key || artifact.id}</span>}
      footer={
        <div className="drawer-footer-row">
          <a
            className="text-link"
            href={fileUrl(scan.id, "evidence/artifacts.json")}
            target="_blank"
            rel="noreferrer"
          >
            evidence/artifacts.json <Icon name="arrowUpRight" size={12} />
          </a>
          <CopyButton value={JSON.stringify(artifact, null, 2)} label="artifact JSON" />
        </div>
      }
    >
      <div className="drawer-status-row">
        <ArtifactStatusChip status={artifact.status} />
        <Chip tone="outline">{artifact.container || "container unknown"}</Chip>
        <Chip tone="outline">{artifact.origin || "origin unknown"}</Chip>
      </div>

      <div className={`interpretation tone-${note.tone}`}>
        <div className="interpretation-title">{note.title}</div>
        <p>{note.body}</p>
      </div>

      <div className="drawer-block">
        <h3>Survival trail</h3>
        <Trace artifact={artifact} full />
        <TraceLegend />
      </div>

      <div className="drawer-block">
        <h3>Provenance</h3>
        <dl className="fact-list fact-list-drawer">
          <div>
            <dt>Origin</dt>
            <dd className="mono">{artifact.origin || "—"}</dd>
          </div>
          <div>
            <dt>Container</dt>
            <dd className="mono">{artifact.container || "—"}</dd>
          </div>
          <div>
            <dt>First seen</dt>
            <dd className="mono">{STAGE_LABELS[artifact.first_seen] ?? artifact.first_seen}</dd>
          </div>
          <div>
            <dt>Last seen</dt>
            <dd className="mono">{STAGE_LABELS[artifact.last_seen] ?? artifact.last_seen}</dd>
          </div>
          <div>
            <dt>Evicted at</dt>
            <dd className="mono">
              {artifact.evicted_at
                ? `${artifact.evicted_at} — ${EVICTION_OPERATIONS[artifact.evicted_at] ?? ""}`
                : "not resolved"}
            </dd>
          </div>
          <div>
            <dt>Value hash</dt>
            <dd className="mono hash-cell">
              {artifact.value_hash}
              <CopyButton value={artifact.value_hash} label="hash" />
            </dd>
          </div>
          <div>
            <dt>Preview size</dt>
            <dd className="mono">{artifact.size} bytes</dd>
          </div>
          <div>
            <dt>Artifact ID</dt>
            <dd className="mono hash-cell">
              {artifact.id}
              <CopyButton value={artifact.id} label="ID" />
            </dd>
          </div>
        </dl>
      </div>

      <div className="drawer-block">
        <h3>Value preview</h3>
        <pre className="value-block">{artifact.value_preview || "—"}</pre>
        <div className="drawer-timestamp mono">
          status {artifact.status} · first seen {artifact.first_seen} · last seen{" "}
          {artifact.last_seen}
        </div>
      </div>

      {metadata ? (
        <div className="drawer-block">
          <h3>Metadata</h3>
          <pre className="value-block">{metadata}</pre>
        </div>
      ) : null}
    </Drawer>
  );
}
