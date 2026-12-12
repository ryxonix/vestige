import type { ReactNode } from "react";

import { SCAN_STATUS_LABELS } from "../lib/labels";

export type ChipTone =
  | "default"
  | "ink"
  | "muted"
  | "rust"
  | "green"
  | "amber"
  | "blue"
  | "outline";

interface ChipProps {
  tone?: ChipTone;
  children: ReactNode;
  title?: string;
  className?: string;
}

export function Chip({ tone = "default", children, title, className = "" }: ChipProps) {
  return (
    <span className={`chip chip-${tone} ${className}`} title={title}>
      {children}
    </span>
  );
}

export function artifactTone(status: string): ChipTone {
  switch (status) {
    case "residual":
      return "amber";
    case "persistent":
      return "rust";
    case "evicted":
      return "green";
    case "observed":
      return "blue";
    case "reference":
    case "baseline":
      return "muted";
    default:
      return "default";
  }
}

export function scanTone(status: string): ChipTone {
  switch (status) {
    case "complete":
      return "green";
    case "running":
    case "queued":
    case "interrupted":
      return "amber";
    case "failed":
      return "rust";
    case "cancelled":
      return "muted";
    default:
      return "default";
  }
}

export function ScanStatusChip({ status }: { status: string }) {
  return (
    <Chip tone={scanTone(status)} className="chip-scan">
      <span
        className={`status-dot ${status === "running" ? "is-live" : ""}`}
        aria-hidden="true"
      />
      {SCAN_STATUS_LABELS[status] ?? status}
    </Chip>
  );
}

export function ArtifactStatusChip({ status }: { status: string }) {
  const label =
    status === "reference"
      ? "Disk reference"
      : status.charAt(0).toUpperCase() + status.slice(1);
  return <Chip tone={artifactTone(status)}>{label}</Chip>;
}
