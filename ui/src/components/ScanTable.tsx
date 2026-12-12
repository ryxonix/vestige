import { useNavigate } from "react-router-dom";

import { fileUrl } from "../api";
import { fmtDateTime, fmtDuration, num } from "../lib/format";
import type { ScanSummary } from "../types";
import { ScanStatusChip } from "./Chip";
import { ExtensionMark } from "./ExtensionMark";
import { Icon } from "./Icon";

export function ScanTable({
  scans,
  empty,
}: {
  scans: ScanSummary[];
  empty?: React.ReactNode;
}) {
  const navigate = useNavigate();

  if (scans.length === 0) {
    return <>{empty ?? null}</>;
  }

  const open = (id: string) => navigate(`/scans/${id}`);
  const onKey = (event: React.KeyboardEvent, id: string) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      open(id);
    }
  };

  return (
    <div className="table-scroll">
      <table className="ledger-table scan-table">
        <thead>
          <tr>
            <th>Extension</th>
            <th style={{ width: 118 }}>Status</th>
            <th style={{ width: 76, textAlign: "right" }}>Residue</th>
            <th style={{ width: 88, textAlign: "right" }}>Survived</th>
            <th style={{ width: 120 }}>Scanned</th>
            <th style={{ width: 32 }} aria-label="Open" />
          </tr>
        </thead>
        <tbody>
          {scans.map((scan) => {
            const icon = scan.extension.icon
              ? fileUrl(scan.id, scan.extension.icon)
              : null;
            return (
              <tr
                key={scan.id}
                className="row-link"
                tabIndex={0}
                onClick={() => open(scan.id)}
                onKeyDown={(event) => onKey(event, scan.id)}
                aria-label={`Open scan of ${scan.extension.name}`}
              >
                <td>
                  <div className="scan-cell">
                    <ExtensionMark
                      name={scan.extension.name}
                      iconUrl={icon}
                      size="sm"
                    />
                    <div className="scan-cell-copy">
                      <span className="scan-name">{scan.extension.name}</span>
                      <span className="scan-sub mono">
                        {scan.extension.version ? `v${scan.extension.version}` : "version unknown"}
                        {scan.extension.extension_id
                          ? ` · ${scan.extension.extension_id.slice(0, 8)}`
                          : ""}
                      </span>
                    </div>
                  </div>
                </td>
                <td>
                  <ScanStatusChip status={scan.status} />
                  {scan.status === "running" || scan.status === "queued" ? (
                    <div className="row-progress" aria-hidden="true">
                      <span style={{ width: `${Math.max(4, scan.progress)}%` }} />
                    </div>
                  ) : null}
                </td>
                <td className="num-cell">{num(scan.summary.residual_total)}</td>
                <td className="num-cell">
                  <span
                    className={
                      (scan.summary.persistent_total ?? 0) > 0 ? "tone-rust" : "muted"
                    }
                  >
                    {num(scan.summary.persistent_total)}
                  </span>
                </td>
                <td className="mono date-cell">
                  {fmtDateTime(scan.created_at)}
                  {scan.finished_at ? (
                    <span className="duration">{fmtDuration(scan.created_at, scan.finished_at)}</span>
                  ) : null}
                </td>
                <td className="row-arrow">
                  <Icon name="chevronRight" size={14} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
