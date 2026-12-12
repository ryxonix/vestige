import type { ReactNode } from "react";

interface MetricProps {
  label: string;
  value: ReactNode;
  note?: ReactNode;
  tone?: "ink" | "rust" | "amber" | "green" | "muted";
}

export function Metric({ label, value, note, tone = "ink" }: MetricProps) {
  return (
    <div className="metric">
      <div className="metric-label">{label}</div>
      <div className={`metric-value tone-${tone}`}>{value}</div>
      {note ? <div className="metric-note">{note}</div> : null}
    </div>
  );
}

export function MetricStrip({ children }: { children: ReactNode }) {
  return <div className="metric-strip">{children}</div>;
}
