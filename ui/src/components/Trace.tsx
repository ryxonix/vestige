import { TRACE_STAGES } from "../lib/labels";
import type { Artifact } from "../types";

type MarkState = "before" | "held" | "removed" | "persist" | "absent";

function markStates(artifact: Artifact): MarkState[] {
  const first = Math.max(
    0,
    TRACE_STAGES.findIndex((stage) => stage.key === artifact.first_seen),
  );
  const evictedIndex = artifact.evicted_at
    ? TRACE_STAGES.findIndex((stage) => stage.key === artifact.evicted_at)
    : -1;

  if (artifact.status === "observed" || artifact.status === "baseline") {
    return TRACE_STAGES.map((_, index) =>
      index === first ? "held" : index < first ? "before" : "absent",
    );
  }

  if (artifact.status === "persistent") {
    return TRACE_STAGES.map((_, index) => {
      if (index < first) return "before";
      return index === TRACE_STAGES.length - 1 ? "persist" : "held";
    });
  }

  if (evictedIndex >= 0) {
    return TRACE_STAGES.map((_, index) => {
      if (index < first) return "before";
      if (index < evictedIndex) return "held";
      if (index === evictedIndex) return "removed";
      return "absent";
    });
  }

  return TRACE_STAGES.map((_, index) =>
    index < first ? "before" : "held",
  );
}

export function Trace({ artifact, full = false }: { artifact: Artifact; full?: boolean }) {
  if (artifact.status === "reference" || artifact.type === "profile_file") {
    return <span className="trace-na">disk</span>;
  }
  const states = markStates(artifact);
  return (
    <span className={`trace ${full ? "trace-full" : ""}`} aria-label="Artifact survival trail">
      {TRACE_STAGES.map((stage, index) => (
        <span
          key={stage.key}
          className={`trace-mark is-${states[index]}`}
          title={`${stage.code} — ${stage.label}${
            states[index] === "removed"
              ? " · disappeared after this operation"
              : states[index] === "persist"
                ? " · survived this operation"
                : states[index] === "absent"
                  ? " · not observed"
                  : states[index] === "before"
                    ? " · before observation"
                    : " · present"
          }`}
        >
          <span className="trace-glyph" aria-hidden="true">
            {states[index] === "removed" ? "×" : ""}
          </span>
          {full ? <span className="trace-code">{stage.code}</span> : null}
        </span>
      ))}
    </span>
  );
}

export function TraceLegend() {
  return (
    <div className="trace-legend">
      <span className="legend-item">
        <span className="trace-mark is-held">
          <span className="trace-glyph" />
        </span>
        present
      </span>
      <span className="legend-item">
        <span className="trace-mark is-removed">
          <span className="trace-glyph">×</span>
        </span>
        removed by stage
      </span>
      <span className="legend-item">
        <span className="trace-mark is-persist">
          <span className="trace-glyph" />
        </span>
        survived final clear
      </span>
      <span className="legend-item">
        <span className="trace-mark is-absent">
          <span className="trace-glyph" />
        </span>
        not observed
      </span>
    </div>
  );
}
