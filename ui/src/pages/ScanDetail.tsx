import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import {
  api,
  errorMessage,
  evidenceUrl,
  exportUrl,
  fileUrl,
  reportUrl,
} from "../api";
import { ArtifactStatusChip, Chip, ScanStatusChip } from "../components/Chip";
import { Button, buttonClass } from "../components/Button";
import { ConfirmDialog } from "../components/Dialog";
import { EventFeed } from "../components/EventFeed";
import { EvictionLadder } from "../components/EvictionLadder";
import { EvidenceTabs } from "../components/EvidenceTabs";
import { ExtensionMark } from "../components/ExtensionMark";
import { Icon } from "../components/Icon";
import { Metric, MetricStrip } from "../components/Metric";
import { PageHeader, SectionHead } from "../components/Page";
import { StageRail } from "../components/StageRail";
import { useLiveScan } from "../hooks";
import {
  fmtDateTime,
  fmtDuration,
  fmtTime,
  num,
  plural,
  truncate,
} from "../lib/format";
import { SCAN_STATUS_LABELS, SOURCE_KIND_LABELS } from "../lib/labels";
import type { EventRecord, Scan } from "../types";

function Elapsed({ start, end }: { start: string; end?: string | null }) {
  const [, setTick] = useState(0);
  useEffect(() => {
    if (end) return;
    const timer = window.setInterval(() => setTick((value) => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, [end]);
  return <span className="mono">{fmtDuration(start, end ?? new Date().toISOString())}</span>;
}

export default function ScanDetail() {
  const { scanId } = useParams<{ scanId: string }>();
  const navigate = useNavigate();
  const { scan, events, error, loading } = useLiveScan(scanId);
  const [confirm, setConfirm] = useState<"cancel" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  if (!scan) {
    if (loading) {
      return (
        <div className="page">
          <div className="case-skeleton">
            <span className="skeleton-line w-20" />
            <span className="skeleton-line w-60 tall" />
            <span className="skeleton-line w-40" />
            <div className="skeleton-grid">
              <span />
              <span />
              <span />
              <span />
            </div>
            <span className="skeleton-line w-100 big" />
          </div>
        </div>
      );
    }
    return (
      <div className="page">
        <PageHeader kicker="Case file" title="This case could not be opened." />
        <div className="empty-ledger">
          <div className="empty-rule">
            <span className="mono">CASE FILE · MISSING</span>
            <span className="mono">{scanId}</span>
          </div>
          <h3>{error ?? "The scan is no longer on disk."}</h3>
          <p>
            The case directory may have been deleted, or the local engine was restarted
            while the scan was still queued.
          </p>
          <Link to="/scans" className="btn btn-primary btn-sm">
            Return to archive
            <Icon name="arrow" size={14} />
          </Link>
        </div>
      </div>
    );
  }

  const running = scan.status === "running" || scan.status === "queued";
  const complete = scan.status === "complete";
  const halted = scan.status === "failed" || scan.status === "cancelled" || scan.status === "interrupted";
  const hasEvidence = (scan.artifacts?.length ?? 0) > 0 || (scan.requests?.length ?? 0) > 0;
  const ext = scan.extension;
  const icon = ext.icon ? fileUrl(scan.id, ext.icon) : null;
  const name = ext.name || "Unnamed extension";
  const sourceKind = ext.source_kind ? SOURCE_KIND_LABELS[ext.source_kind] ?? ext.source_kind : "";
  const extensionId = ext.runtime_id || ext.extension_id || "id not recorded";
  const completedStages = scan.stages.filter((stage) => stage.status === "complete").length;

  const confirmAction = async () => {
    if (!confirm) return;
    setBusy(true);
    setActionError(null);
    try {
      if (confirm === "cancel") {
        await api.cancelScan(scan.id);
        setConfirm(null);
      } else {
        await api.deleteScan(scan.id);
        navigate("/scans");
      }
    } catch (reason) {
      setActionError(errorMessage(reason));
      setConfirm(null);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page page-enter case-page">
      <div className="case-bar">
        <Link to="/scans" className="back-link">
          <Icon name="arrow" size={13} className="back-arrow" />
          Archive
        </Link>
        <span className="case-bar-id mono">{scan.id}</span>
        <span className="case-bar-time mono">
          opened {fmtDateTime(scan.created_at)} · {scan.event_count} events
        </span>
      </div>

      <header className="case-head">
        <div className="case-identity">
          <ExtensionMark name={name} iconUrl={icon} size="lg" />
          <div className="case-title">
            <div className="kicker">
              Case file <span className="kicker-sep">·</span>{" "}
              {sourceKind || "unknown source"}
            </div>
            <h1>{name}</h1>
            <div className="case-sub mono">
              v{ext.version || "?"}
              <span className="sub-sep">/</span>
              {extensionId}
              <span className="sub-sep">/</span>
              {scan.browser.name || "Chromium"} {scan.browser.version || ""}
            </div>
          </div>
        </div>

        <div className="case-control">
          <div className={`stamp stamp-${scan.status}`}>
            <span className="stamp-rule" />
            <span className="stamp-label mono">{SCAN_STATUS_LABELS[scan.status] ?? scan.status}</span>
            <span className="stamp-sub mono">
              {running ? `${scan.progress}%` : scan.finished_at ? fmtDateTime(scan.finished_at) : "no finish time"}
            </span>
          </div>
          <div className="case-actions">
            {scan.paths.report || complete ? (
              <a
                className={buttonClass("primary", "sm")}
                href={reportUrl(scan.id)}
                target="_blank"
                rel="noreferrer"
              >
                Open report
                <Icon name="arrowUpRight" size={13} />
              </a>
            ) : null}
            {complete ? (
              <a
                className={buttonClass("secondary", "sm")}
                href={evidenceUrl(scan.id)}
                download
              >
                <Icon name="download" size={13} />
                Evidence .zip
              </a>
            ) : null}
            <a
              className={buttonClass("quiet", "sm")}
              href={exportUrl(scan.id)}
              download={`${scan.id}.json`}
              title="Download full scan JSON"
            >
              JSON
            </a>
            {running ? (
              <Button
                variant="danger"
                size="sm"
                onClick={() => setConfirm("cancel")}
                icon={<Icon name="stop" size={12} />}
              >
                Cancel
              </Button>
            ) : (
              <button
                type="button"
                className="icon-button danger-hover"
                onClick={() => setConfirm("delete")}
                title="Delete case file"
                aria-label="Delete case file"
              >
                <Icon name="trash" size={15} />
              </button>
            )}
          </div>
        </div>
      </header>

      {actionError ? (
        <div className="inline-error under-head">
          <Icon name="alert" size={14} />
          <span>{actionError}</span>
        </div>
      ) : null}

      <section className="case-pipeline">
        <div className="pipeline-head">
          <div className="pipeline-title">
            <span className="section-index">00</span>
            <h2>Pipeline</h2>
            <span className="section-note">
              {running ? scan.message : `${completedStages} of ${scan.stages.length} stages complete`}
            </span>
          </div>
          <div className="pipeline-meta mono">
            {running ? (
              <>
                <span className="live-dot" />
                <Elapsed start={scan.created_at} />
                <span className="meta-sep">/</span>
                {scan.progress}%
              </>
            ) : (
              <>
                {fmtDuration(scan.created_at, scan.finished_at)} total
              </>
            )}
          </div>
        </div>
        {running ? (
          <div className="progress-track" aria-label={`Scan progress ${scan.progress}%`}>
            <span style={{ width: `${Math.max(2, scan.progress)}%` }} />
          </div>
        ) : null}
        <StageRail stages={scan.stages} />
      </section>

      {running ? <LivePanel scan={scan} events={events} /> : null}

      {halted ? (
        <div className={`halt-panel ${scan.status === "failed" ? "is-failed" : ""}`}>
          <div className="halt-mark mono">
            {scan.status === "failed" ? "HALTED" : scan.status === "cancelled" ? "STOPPED" : "INTERRUPTED"}
          </div>
          <div className="halt-copy">
            <h2>{scan.message || "The scan did not finish."}</h2>
            <p>
              {scan.status === "failed"
                ? "The evidence collected before the failure is preserved. Read the trace only if you need the engine detail."
                : "Partial evidence is preserved. The pipeline stopped at a safe boundary; nothing was deleted automatically."}
            </p>
            {scan.error ? (
              <details className="trace-details">
                <summary className="mono">technical trace</summary>
                <pre>{scan.error}</pre>
              </details>
            ) : null}
          </div>
        </div>
      ) : null}

      {complete ? <CompleteView scan={scan} events={events} /> : null}

      {!complete && !running && hasEvidence ? (
        <section className="section">
          <SectionHead
            index="01"
            title="Partial evidence"
            note="collected before the stop"
          />
          {scan.warnings?.length ? <Warnings warnings={scan.warnings} /> : null}
          <EvidenceTabs scan={scan} events={events} />
          <MethodNote scan={scan} />
        </section>
      ) : null}

      {!complete && !running && !hasEvidence ? (
        <section className="section">
          <SectionHead index="01" title="What was collected" note="partial case file" />
          {scan.warnings?.length ? <Warnings warnings={scan.warnings} /> : null}
          <div className="empty-inline panel-empty">
            <strong>No evidence was written before the stop.</strong>
            <span>
              The scan did not reach the collection stages. Re-run it to produce a case
              file with artifacts and a report.
            </span>
          </div>
          <MethodNote scan={scan} />
        </section>
      ) : null}

      <ConfirmDialog
        open={confirm === "cancel"}
        title="Stop this scan?"
        body={
          <>
            The current browser session will be closed at the next safe boundary. Evidence
            already written stays in the case file.
          </>
        }
        confirmLabel="Stop scan"
        destructive
        busy={busy}
        onConfirm={() => void confirmAction()}
        onClose={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm === "delete"}
        title="Delete this case file?"
        body={
          <>
            The scan manifest, event log, artifacts, screenshots and report will be
            removed from this machine. This cannot be undone.
          </>
        }
        confirmLabel="Delete case"
        destructive
        busy={busy}
        onConfirm={() => void confirmAction()}
        onClose={() => setConfirm(null)}
      />
    </div>
  );
}

function Warnings({ warnings }: { warnings: string[] }) {
  return (
    <div className="warnings-panel">
      <div className="warnings-head">
        <Icon name="alert" size={14} />
        <span className="mono">
          {warnings.length} {plural(warnings.length, "warning")}
        </span>
        <span className="warnings-note">Read these before citing the result.</span>
      </div>
      <ul>
        {warnings.map((warning) => (
          <li key={warning}>{warning}</li>
        ))}
      </ul>
    </div>
  );
}

function LivePanel({ scan, events }: { scan: Scan; events: ReturnType<typeof useLiveScan>["events"] }) {
  const counts = useMemo(() => {
    return {
      network: events.filter((event) => event.type === "network").length,
      storage: events.filter((event) => event.type === "storage_write").length,
      visits: events.filter((event) => event.type === "visit").length,
      evictions: events.filter((event) => event.type === "eviction").length,
    };
  }, [events]);

  return (
    <section className="live-panel">
      <div className="live-head">
        <div className="live-title">
          <span className="live-dot" />
          <h2>Capture in progress</h2>
          <span className="live-caption mono">{scan.message}</span>
        </div>
        <div className="live-head-meta mono">
          <Elapsed start={scan.created_at} /> elapsed
        </div>
      </div>

      <div className="live-metrics">
        <div className="live-metric">
          <span className="live-metric-n mono">{num(counts.network)}</span>
          <span className="live-metric-l">network attempts</span>
        </div>
        <div className="live-metric">
          <span className="live-metric-n mono">{num(counts.storage)}</span>
          <span className="live-metric-l">storage writes</span>
        </div>
        <div className="live-metric">
          <span className="live-metric-n mono">{num(counts.visits)}</span>
          <span className="live-metric-l">page visits</span>
        </div>
        <div className="live-metric">
          <span className="live-metric-n mono">{num(counts.evictions)}</span>
          <span className="live-metric-l">eviction operations</span>
        </div>
        <div className="live-metric">
          <span className="live-metric-n mono">{num(events.length)}</span>
          <span className="live-metric-l">events captured</span>
        </div>
      </div>

      <div className="live-grid">
        <div className="live-feed">
          <div className="panel-head">
            <h3>Event stream</h3>
            <span className="mono muted">newest first</span>
          </div>
          <EventFeed events={events} newestFirst limit={180} />
        </div>
        <aside className="live-side">
          <div className="panel-head">
            <h3>Planned pages</h3>
            <span className="mono muted">{scan.triggers?.length ?? 0}</span>
          </div>
          <div className="target-list">
            {(scan.triggers ?? []).map((page) => (
              <div className="target-row" key={page.url}>
                <span className="target-scheme mono">{page.scheme}</span>
                <span className="target-host mono">{page.host}</span>
                <span className="target-pattern mono" title={page.pattern}>
                  {truncate(page.pattern, 28)}
                </span>
              </div>
            ))}
            {!scan.triggers?.length ? (
              <div className="muted small">Trigger plan appears after the browser starts.</div>
            ) : null}
          </div>

          <div className="panel-head live-log-head">
            <h3>Warnings</h3>
            <span className="mono muted">{scan.warnings?.length ?? 0}</span>
          </div>
          {scan.warnings?.length ? (
            <ul className="live-warnings">
              {scan.warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          ) : (
            <div className="muted small live-warning-empty">No warnings so far.</div>
          )}
        </aside>
      </div>
    </section>
  );
}

function CompleteView({ scan, events }: { scan: Scan; events: EventRecord[] }) {
  const summary = scan.summary;
  const warnings = scan.warnings ?? [];
  const residual = summary.residual_total ?? 0;
  const persistent = summary.persistent_total ?? 0;
  const evicted = summary.evicted_total ?? 0;
  const mutations = summary.mutations ?? 0;
  const storageWrites = summary.storage_writes ?? 0;
  const requests = summary.requests ?? 0;
  const executed = Boolean(summary.worker_started || summary.content_script_observed);
  const coverageLevel =
    summary.worker_started &&
    summary.content_script_observed &&
    (requests > 0 || storageWrites > 0 || mutations > 0)
      ? "high"
      : executed || requests > 0
        ? "partial"
        : "low";
  const coverageCopy =
    coverageLevel === "high"
      ? "Execution was observed on the generated pages, with corroborating captures."
      : coverageLevel === "partial"
        ? "Some execution was observed. Not every surface produced evidence."
        : "No worker start, DOM mutation or storage write was observed on the generated pages.";

  const byType = Object.entries(summary.by_type ?? {}).sort((a, b) => b[1] - a[1]);
  const domains = summary.domains ?? [];

  return (
    <>
      <MetricStrip>
        <Metric
          label="Residual objects"
          value={num(residual)}
          note="present after uninstall"
          tone={residual > 0 ? "amber" : "ink"}
        />
        <Metric
          label="Survived final clear"
          value={num(persistent)}
          note="still present after S7"
          tone={persistent > 0 ? "rust" : "green"}
        />
        <Metric
          label="Network attempts"
          value={num(requests)}
          note={`${domains.length} host${domains.length === 1 ? "" : "s"}`}
        />
        <Metric
          label="Page effects"
          value={num(mutations)}
          note={`${num(storageWrites)} storage write${storageWrites === 1 ? "" : "s"}`}
        />
      </MetricStrip>

      {warnings.length ? <Warnings warnings={warnings} /> : null}

      <section className="section">
        <SectionHead
          index="01"
          title="Evidence reading"
          note="observed behavior · not a verdict"
          aside={<Chip tone={coverageTone(coverageLevel)}>{coverageLevel} coverage</Chip>}
        />
        <div className="reading-grid">
          <div className="reading-main">
            <p className="reading-lede">
              {executed ? (
                <>
                  The extension <strong>executed</strong> inside the disposable profile.
                  {summary.worker_started ? " Its service worker started." : ""}
                  {mutations > 0
                    ? ` ${num(mutations)} DOM ${plural(mutations, "mutation")} ${mutations === 1 ? "was" : "were"} observed.`
                    : ""}
                  {storageWrites > 0
                    ? ` ${num(storageWrites)} live storage ${plural(storageWrites, "write")} ${storageWrites === 1 ? "was" : "were"} captured.`
                    : ""}
                </>
              ) : (
                <>
                  The extension installed, but <strong>no execution</strong> was observed
                  on the generated pages. That is low coverage, not proof of inactivity.
                </>
              )}
            </p>
            <p className="reading-body">
              {residual > 0 ? (
                <>
                  After uninstall, <strong>{num(residual)} extension-linked {plural(residual, "object")}</strong>{" "}
                  remained across {byType.length} {plural(byType.length, "container type")}.{" "}
                  {persistent > 0
                    ? `${num(persistent)} survived the final all-site-data clear.`
                    : `${num(evicted)} were resolved by the eviction ladder before or at S7.`}
                </>
              ) : (
                <>
                  After uninstall, <strong>no residual page objects</strong> were observed.
                  The eviction ladder still ran, but it had nothing to clear.
                </>
              )}
            </p>
            {requests > 0 ? (
              <p className="reading-body">
                {num(requests)} network {plural(requests, "attempt")} reached Vestige's
                loopback listener across {domains.length} {plural(domains.length, "host")}
                {domains.length ? `: ${domains.slice(0, 5).join(", ")}` : ""}.
              </p>
            ) : null}

            <div className="cap-row">
              <span className="filter-label mono">Declared capabilities</span>
              <div className="cap-list">
                {(scan.extension.capabilities ?? []).length ? (
                  scan.extension.capabilities?.map((capability) => (
                    <Chip key={capability.key} tone="rust" title={capability.token}>
                      {capability.label}
                    </Chip>
                  ))
                ) : (
                  <span className="muted small">No broad capability matched the manifest.</span>
                )}
              </div>
            </div>
          </div>

          <aside className="reading-verdicts">
            <Readout
              index="01"
              label="Execution"
              value={executed ? "Observed" : "Not observed"}
              tone={executed ? "green" : "amber"}
              note={
                executed
                  ? `${summary.worker_started ? "Worker start" : "Worker quiet"} · ${
                      summary.content_script_observed ? "page effects seen" : "no page effects"
                    }`
                  : "Quiet on the exercised pages"
              }
            />
            <Readout
              index="02"
              label="Residue"
              value={residual > 0 ? `${num(residual)} objects` : "None observed"}
              tone={residual > 0 ? "amber" : "green"}
              note={residual > 0 ? "left after uninstall" : "nothing entered the ladder"}
            />
            <Readout
              index="03"
              label="Eviction"
              value={
                persistent > 0
                  ? "Survived S7"
                  : residual > 0
                    ? "Cleared by ladder"
                    : "Not exercised"
              }
              tone={persistent > 0 ? "rust" : residual > 0 ? "green" : "muted"}
              note={
                persistent > 0
                  ? `${num(persistent)} persistent objects`
                  : residual > 0
                    ? "all residual objects resolved"
                    : "no site data to clear"
              }
            />
          </aside>
        </div>

        <div className="coverage-strip">
          <div className="coverage-head">
            <span className="filter-label mono">Coverage</span>
            <span className={`coverage-level is-${coverageLevel}`}>{coverageLevel}</span>
            <span className="coverage-copy">{coverageCopy}</span>
          </div>
          <div className="coverage-facts">
            <CoverageFact
              label="Service worker"
              value={summary.worker_started ? "started" : "not observed"}
              ok={Boolean(summary.worker_started)}
            />
            <CoverageFact
              label="Page effects"
              value={summary.content_script_observed ? "observed" : "not observed"}
              ok={Boolean(summary.content_script_observed)}
            />
            <CoverageFact
              label="Trigger pages"
              value={`${num(scan.coverage.trigger_pages ?? scan.triggers?.length ?? 0)} exercised`}
              ok={Boolean(scan.coverage.trigger_pages || scan.triggers?.length)}
            />
            <CoverageFact
              label="Baseline objects"
              value={num(scan.baseline_count)}
              ok
            />
            <CoverageFact
              label="Uninstall"
              value={scan.coverage.uninstalled ? "confirmed" : "not recorded"}
              ok={Boolean(scan.coverage.uninstalled)}
            />
          </div>
        </div>
      </section>

      <EvictionLadder scan={scan} />

      <section className="section">
        <SectionHead
          index="03"
          title="Evidence"
          note="every captured object, request and write"
          aside={
            <span className="mono muted">
              {num(scan.artifacts?.length)} artifacts · {num(scan.requests?.length)} requests
            </span>
          }
        />
        <EvidenceTabs scan={scan} events={events} />
      </section>

      <MethodNote scan={scan} />
    </>
  );
}

function Readout({
  index,
  label,
  value,
  note,
  tone,
}: {
  index: string;
  label: string;
  value: string;
  note: string;
  tone: "green" | "amber" | "rust" | "muted";
}) {
  return (
    <div className={`readout tone-${tone}`}>
      <span className="readout-index mono">{index}</span>
      <div className="readout-copy">
        <span className="readout-label">{label}</span>
        <span className="readout-note">{note}</span>
      </div>
      <span className="readout-value mono">{value}</span>
    </div>
  );
}

function CoverageFact({
  label,
  value,
  ok,
}: {
  label: string;
  value: string;
  ok: boolean;
}) {
  return (
    <div className="coverage-fact">
      <span className={`status-dot ${ok ? "is-online" : "is-idle"}`} />
      <span className="coverage-fact-label">{label}</span>
      <span className="coverage-fact-value mono">{value}</span>
    </div>
  );
}

function coverageTone(level: string): "green" | "amber" | "rust" | "muted" {
  if (level === "high") return "green";
  if (level === "partial") return "amber";
  return "rust";
}

function MethodNote({ scan }: { scan: Scan }) {
  return (
    <section className="section method-section">
      <SectionHead index="04" title="Method and limits" note="read before citing" />
      <div className="method-grid">
        <div>
          <h3>What happened</h3>
          <p>
            Vestige copied the extension into the case directory, installed it into a
            fresh {scan.browser.name || "Chromium"} profile, generated local pages from
            its declared match patterns, and mapped every hostname to loopback. It
            recorded page mutations, storage writes and network attempts, uninstalled
            the extension through the browser, then collected page-visible and
            profile-side residue.
          </p>
        </div>
        <div>
          <h3>The eviction ladder</h3>
          <p>
            Operations are cumulative and fixed: cookies, then localStorage +
            IndexedDB, then service-worker unregister, then CacheStorage, then a final
            all-data clear. An object's stage is the first operation after which it was
            absent — an ordering, not a causal test of one operation.
          </p>
        </div>
        <div>
          <h3>What this cannot say</h3>
          <p>
            This is not a malware verdict, reputation score or survey of the Web Store.
            It describes one extension in one controlled profile. A low-coverage scan
            cannot support the claim that an extension is inert. Behavior, not intent.
          </p>
        </div>
      </div>
      <div className="method-foot mono">
        <span>case {scan.id}</span>
        <span>generated {fmtDateTime(scan.finished_at ?? scan.updated_at)}</span>
        <span>{scan.options.headless ? "headless" : "visible"} profile</span>
      </div>
    </section>
  );
}
