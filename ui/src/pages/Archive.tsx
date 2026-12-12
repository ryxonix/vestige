import { useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../api";
import { Icon } from "../components/Icon";
import { PageHeader } from "../components/Page";
import { ScanTable } from "../components/ScanTable";
import { usePoll } from "../hooks";
import { num, plural } from "../lib/format";

type Filter = "all" | "complete" | "running" | "failed" | "other";

const FILTERS: Array<{ id: Filter; label: string }> = [
  { id: "all", label: "All" },
  { id: "complete", label: "Complete" },
  { id: "running", label: "Running" },
  { id: "failed", label: "Failed" },
  { id: "other", label: "Other" },
];

export default function Archive() {
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const scansQuery = usePoll(() => api.scans(), 8000, []);
  const scans = scansQuery.data?.scans ?? [];

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return scans.filter((scan) => {
      if (filter === "complete" && scan.status !== "complete") return false;
      if (filter === "running" && !["running", "queued"].includes(scan.status)) {
        return false;
      }
      if (filter === "failed" && scan.status !== "failed") return false;
      if (
        filter === "other" &&
        ["complete", "running", "queued", "failed"].includes(scan.status)
      ) {
        return false;
      }
      if (!needle) return true;
      return (
        scan.extension.name.toLowerCase().includes(needle) ||
        scan.extension.extension_id.toLowerCase().includes(needle) ||
        scan.id.toLowerCase().includes(needle) ||
        scan.options.source?.toLowerCase().includes(needle)
      );
    });
  }, [scans, filter, query]);

  const totals = useMemo(() => {
    return scans.reduce(
      (accumulator, scan) => ({
        residual: accumulator.residual + (scan.summary.residual_total ?? 0),
        persistent: accumulator.persistent + (scan.summary.persistent_total ?? 0),
        complete: accumulator.complete + (scan.status === "complete" ? 1 : 0),
      }),
      { residual: 0, persistent: 0, complete: 0 },
    );
  }, [scans]);

  const counts: Record<Filter, number> = {
    all: scans.length,
    complete: scans.filter((scan) => scan.status === "complete").length,
    running: scans.filter((scan) => ["running", "queued"].includes(scan.status)).length,
    failed: scans.filter((scan) => scan.status === "failed").length,
    other: scans.filter(
      (scan) => !["complete", "running", "queued", "failed"].includes(scan.status),
    ).length,
  };

  return (
    <div className="page page-enter">
      <PageHeader
        kicker={
          <>
            Archive <span className="kicker-sep">·</span> 03
          </>
        }
        title="Every case file, on this machine."
        lede={
          <>
            Scans are stored as plain evidence directories: one manifest, one event log,
            and the captured artifacts, screenshots and report that belong to them.
          </>
        }
        actions={
          <Link to="/new" className="btn btn-primary">
            <span>Begin a scan</span>
            <Icon name="arrow" />
          </Link>
        }
        meta={
          <>
            {plural(scans.length, "case file")}
            <br />
            {num(totals.residual)} residual objects
            <br />
            {num(totals.persistent)} persistent across S7
          </>
        }
      />

      <div className="archive-tools">
        <div className="filter-tabs" role="group" aria-label="Filter by status">
          {FILTERS.map((option) => (
            <button
              key={option.id}
              type="button"
              className={`filter-tab ${filter === option.id ? "is-active" : ""}`}
              onClick={() => setFilter(option.id)}
            >
              {option.label}
              <span className="filter-count">{counts[option.id]}</span>
            </button>
          ))}
        </div>
        <label className="search-field">
          <Icon name="search" size={14} />
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search name, ID or source"
            aria-label="Search case files"
          />
          {query ? (
            <button
              type="button"
              className="search-clear"
              onClick={() => setQuery("")}
              aria-label="Clear search"
            >
              <Icon name="close" size={12} />
            </button>
          ) : null}
        </label>
      </div>

      {scansQuery.error ? (
        <div className="inline-error">
          <Icon name="alert" size={14} />
          <span>{scansQuery.error}</span>
          <button type="button" className="text-link" onClick={scansQuery.reload}>
            Retry
          </button>
        </div>
      ) : null}

      {filtered.length ? (
        <ScanTable scans={filtered} />
      ) : scans.length ? (
        <div className="empty-ledger compact">
          <div className="empty-rule">
            <span className="mono">FILTER · EMPTY</span>
            <span className="mono">{query ? "QUERY" : "STATUS"}</span>
          </div>
          <h3>No case files match this view.</h3>
          <p>Clear the search or choose another status to see the rest of the archive.</p>
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => {
              setQuery("");
              setFilter("all");
            }}
          >
            Reset filters
          </button>
        </div>
      ) : (
        <div className="empty-ledger">
          <div className="empty-rule">
            <span className="mono">CASE BOOK · EMPTY</span>
            <span className="mono">NO. 000</span>
          </div>
          <h3>The archive is empty.</h3>
          <p>
            Begin with a real extension. Vestige keeps the raw evidence next to the
            report, so a case can be re-read without running the browser again.
          </p>
          <Link to="/new" className="btn btn-primary btn-sm">
            Open the intake form
            <Icon name="arrow" size={14} />
          </Link>
        </div>
      )}

      <div className="archive-foot mono">
        <span>{plural(totals.complete, "complete scan")}</span>
        <span>Evidence never leaves this machine unless you export it.</span>
      </div>
    </div>
  );
}
