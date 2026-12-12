import { useCallback, useEffect, useRef, useState } from "react";

import { api, errorMessage } from "./api";
import type { EventRecord, Scan } from "./types";

interface PollState<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
}

export function usePoll<T>(
  loader: () => Promise<T>,
  intervalMs: number,
  deps: unknown[] = [],
): PollState<T> & { reload: () => void } {
  const [state, setState] = useState<PollState<T>>({
    data: null,
    error: null,
    loading: true,
  });
  const loaderRef = useRef(loader);
  loaderRef.current = loader;
  const [nonce, setNonce] = useState(0);

  const reload = useCallback(() => setNonce((value) => value + 1), []);

  useEffect(() => {
    let alive = true;
    let timer: number | undefined;

    const run = async () => {
      try {
        const data = await loaderRef.current();
        if (!alive) return;
        setState({ data, error: null, loading: false });
      } catch (error) {
        if (!alive) return;
        setState((previous) => ({
          data: previous.data,
          error: errorMessage(error),
          loading: false,
        }));
      }
      if (alive) timer = window.setTimeout(run, intervalMs);
    };

    void run();
    return () => {
      alive = false;
      if (timer) window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, intervalMs, nonce]);

  return { ...state, reload };
}

interface LiveState {
  scan: Scan | null;
  events: EventRecord[];
  error: string | null;
  loading: boolean;
}

/**
 * Streams one scan while it is active. Once terminal, one settling fetch is
 * made so the closing event is not lost, then polling stops.
 */
export function useLiveScan(scanId: string | undefined): LiveState {
  const [state, setState] = useState<LiveState>({
    scan: null,
    events: [],
    error: null,
    loading: true,
  });
  const nextRef = useRef(0);

  useEffect(() => {
    if (!scanId) return;
    let alive = true;
    let timer: number | undefined;
    let settled = 0;
    nextRef.current = 0;
    setState({ scan: null, events: [], error: null, loading: true });

    const run = async () => {
      try {
        const payload = await api.scan(scanId, nextRef.current);
        if (!alive) return;
        if (payload.events.length > 0) {
          nextRef.current = payload.next;
        }
        setState((previous) => ({
          scan: payload.scan,
          events: [...previous.events, ...payload.events].slice(-900),
          error: null,
          loading: false,
        }));
        const active =
          payload.scan.status === "queued" || payload.scan.status === "running";
        if (active) {
          timer = window.setTimeout(run, 900);
        } else if (settled < 1) {
          settled += 1;
          timer = window.setTimeout(run, 600);
        }
      } catch (error) {
        if (!alive) return;
        setState((previous) => ({
          ...previous,
          error: errorMessage(error),
          loading: false,
        }));
        timer = window.setTimeout(run, 2500);
      }
    };

    void run();
    return () => {
      alive = false;
      if (timer) window.clearTimeout(timer);
    };
  }, [scanId]);

  return state;
}

export function useHealth(intervalMs = 5000) {
  return usePoll(() => api.health(), intervalMs);
}
