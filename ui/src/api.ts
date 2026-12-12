import type {
  BrowserInfo,
  BundlePreview,
  EventsEnvelope,
  Health,
  Overview,
  ScanEnvelope,
  ScanSummary,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) {
    let message = response.statusText || `Request failed (${response.status})`;
    try {
      const payload = (await response.json()) as { detail?: unknown };
      if (typeof payload.detail === "string") message = payload.detail;
    } catch {
      // Keep the status text when the body is not JSON.
    }
    throw new ApiError(message, response.status);
  }
  return (await response.json()) as T;
}

export const api = {
  health: () => request<Health>("/api/health"),
  browsers: () => request<{ browsers: BrowserInfo[] }>("/api/browsers"),
  overview: () => request<Overview>("/api/overview"),
  scans: () => request<{ scans: ScanSummary[] }>("/api/scans"),
  scan: (id: string, after = 0) =>
    request<ScanEnvelope>(`/api/scans/${encodeURIComponent(id)}?after=${after}`),
  events: (id: string, after = 0) =>
    request<EventsEnvelope>(
      `/api/scans/${encodeURIComponent(id)}/events?after=${after}`,
    ),
  inspect: (source: string) =>
    request<BundlePreview>("/api/extensions/inspect", {
      method: "POST",
      body: JSON.stringify({ source }),
    }),
  createScan: (payload: {
    source: string;
    browser_id: string;
    headless: boolean;
    trigger_limit: number;
    keep_profile: boolean;
  }) =>
    request<ScanSummary>("/api/scans", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  cancelScan: (id: string) =>
    request<{ ok: boolean }>(`/api/scans/${encodeURIComponent(id)}/cancel`, {
      method: "POST",
    }),
  deleteScan: (id: string) =>
    request<{ ok: boolean }>(`/api/scans/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
};

export function errorMessage(error: unknown): string {
  if (error instanceof Error) return error.message;
  return String(error);
}

export const fileUrl = (scanId: string, relative: string) =>
  `/api/scans/${encodeURIComponent(scanId)}/file/${relative
    .split("/")
    .map(encodeURIComponent)
    .join("/")}`;

export const reportUrl = (scanId: string) =>
  `/api/scans/${encodeURIComponent(scanId)}/report`;

export const evidenceUrl = (scanId: string) =>
  `/api/scans/${encodeURIComponent(scanId)}/evidence.zip`;

export const exportUrl = (scanId: string) =>
  `/api/scans/${encodeURIComponent(scanId)}/export`;
