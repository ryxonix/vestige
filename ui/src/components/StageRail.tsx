import type { Stage } from "../types";

const STATUS_LABEL: Record<string, string> = {
  pending: "pending",
  running: "in progress",
  complete: "done",
  failed: "failed",
  skipped: "skipped",
  cancelled: "cancelled",
};

export function StageRail({ stages }: { stages: Stage[] }) {
  const current = stages.find((stage) => stage.status === "running");
  return (
    <div className="stage-block">
      <div className="stage-rail" role="list" aria-label="Scan stages">
        {stages.map((stage, index) => (
          <div
            key={stage.id}
            className={`stage-cell is-${stage.status}`}
            role="listitem"
            title={`${stage.label} — ${STATUS_LABEL[stage.status] ?? stage.status}${
              stage.detail ? `: ${stage.detail}` : ""
            }`}
          >
            <span className="stage-bar" aria-hidden="true" />
            <span className="stage-code">{String(index + 1).padStart(2, "0")}</span>
            <span className="stage-label">{stage.label}</span>
            <span className="stage-state">
              {stage.status === "running" ? <span className="live-dot" /> : null}
              {STATUS_LABEL[stage.status] ?? stage.status}
            </span>
          </div>
        ))}
      </div>
      <div className="stage-current">
        {current ? (
          <>
            <span className="live-dot" />
            <span className="stage-current-label">{current.label}</span>
            <span className="stage-current-detail">{current.detail || "working…"}</span>
          </>
        ) : (
          <span className="muted">
            {stages.every((stage) => stage.status === "pending")
              ? "Stages begin when the worker starts."
              : "Pipeline finished."}
          </span>
        )}
      </div>
    </div>
  );
}

export function StageTable({ stages }: { stages: Stage[] }) {
  return (
    <table className="ledger-table stage-table">
      <thead>
        <tr>
          <th style={{ width: 54 }}>Step</th>
          <th>Operation</th>
          <th style={{ width: 100 }}>Status</th>
          <th>Detail</th>
        </tr>
      </thead>
      <tbody>
        {stages.map((stage, index) => (
          <tr key={stage.id}>
            <td className="mono muted">{String(index + 1).padStart(2, "0")}</td>
            <td>{stage.label}</td>
            <td>
              <span className={`stage-inline is-${stage.status}`}>
                {stage.status === "running" ? <span className="live-dot" /> : null}
                {stage.status}
              </span>
            </td>
            <td className="muted detail-cell">{stage.detail || "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
