import { EVICTION_OPERATIONS, STAGE_LABELS } from "../lib/labels";
import type { Scan } from "../types";
import { TraceLegend } from "./Trace";
import { SectionHead } from "./Page";

const ORDER = ["S7a", "S7b", "S7c", "S7d", "S7"];

export function EvictionLadder({ scan }: { scan: Scan }) {
  const summary = scan.summary;
  const residual = summary.residual_total ?? 0;
  const byStage = summary.evicted_by_stage ?? {};
  let remaining = residual;

  const rows = ORDER.map((stage) => {
    const removed = byStage[stage] ?? 0;
    remaining = Math.max(0, remaining - removed);
    return { stage, removed, remaining };
  });

  if (residual === 0) {
    return (
      <section className="section">
        <SectionHead
          index="02"
          title="Eviction ladder"
          note="ordered operations, cumulative"
        />
        <div className="empty-inline panel-empty">
          <strong>No residual objects entered the ladder.</strong>
          <span>
            After uninstall, none of the tracked page objects remained. The ladder still
            ran; the run log records each stage. This is a clean result for the observed
            coverage only.
          </span>
        </div>
        <TraceLegend />
      </section>
    );
  }

  return (
    <section className="section">
      <SectionHead
        index="02"
        title="Eviction ladder"
        note="ordered operations, cumulative"
        aside={
          <span className="section-count mono">
            {residual} → {summary.persistent_total ?? 0}
          </span>
        }
      />
      <div className="ladder-table">
        <div className="ladder-head mono">
          <span>Stage</span>
          <span>Operation</span>
          <span className="ladder-num">Removed</span>
          <span className="ladder-num">Still present</span>
          <span className="ladder-track-head" aria-hidden="true" />
        </div>
        {rows.map((row) => {
          const percent = residual ? (row.remaining / residual) * 100 : 0;
          return (
            <div className={`ladder-row ${row.stage === "S7" ? "is-final" : ""}`} key={row.stage}>
              <span className="mono ladder-stage">{row.stage}</span>
              <span className="ladder-op">
                {EVICTION_OPERATIONS[row.stage]}
                <span className="ladder-op-note">{STAGE_LABELS[row.stage]}</span>
              </span>
              <span className="mono ladder-num">{row.removed}</span>
              <span className="mono ladder-num">{row.remaining}</span>
              <span className="ladder-track" aria-hidden="true">
                <span style={{ width: `${percent}%` }} />
              </span>
            </div>
          );
        })}
      </div>
      <div className="ladder-foot">
        <p className="note-copy">
          The ladder is cumulative and fixed. An object's eviction stage is the first
          operation after which it was no longer observed — not proof that the operation
          alone caused removal. The final row ends with objects that survived the
          all-site-data clear.
        </p>
        <TraceLegend />
      </div>
    </section>
  );
}
