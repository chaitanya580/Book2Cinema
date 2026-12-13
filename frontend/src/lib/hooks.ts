"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorMessage } from "./api";
import type { SystemStatus } from "./types";

/** Fetches a resource, optionally re-polling while `pollWhile(data)` is true. */
export function useResource<T>(path: string | null, opts: { pollMs?: number; pollWhile?: (d: T) => boolean } = {}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(!!path);
  const [kick, setKick] = useState(0);
  const pollWhile = useRef(opts.pollWhile);
  useEffect(() => {
    pollWhile.current = opts.pollWhile;
  });

  const load = useCallback(async () => {
    if (!path) return null;
    try {
      const d = await api<T>(path);
      setData(d);
      setError(null);
      return d;
    } catch (e) {
      setError(errorMessage(e));
      return null;
    } finally {
      setLoading(false);
    }
  }, [path]);

  // One polling loop at a time: every reload() restarts it.
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let cancelled = false;
    const tick = async () => {
      const d = await load();
      if (cancelled) return;
      if (opts.pollMs && d && pollWhile.current?.(d)) timer = setTimeout(tick, opts.pollMs);
    };
    if (kick === 0) tick();
    else if (opts.pollMs) timer = setTimeout(tick, opts.pollMs);
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [load, opts.pollMs, kick]);

  /** Reloads now, then resumes polling if the condition holds. */
  const reload = useCallback(async () => {
    const d = await load();
    setKick((k) => k + 1);
    return d;
  }, [load]);

  return { data, error, loading, reload, setData };
}

let statusCache: Promise<SystemStatus> | null = null;

export function useSystemStatus(): SystemStatus | null {
  const [s, setS] = useState<SystemStatus | null>(null);
  useEffect(() => {
    statusCache ??= api<SystemStatus>("/api/system/status", { auth: false }).catch((e) => {
      statusCache = null;
      throw e;
    });
    statusCache.then(setS).catch(() => setS(null));
  }, []);
  return s;
}

/** Wraps an async action with busy/error state for buttons. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(async <R,>(fn: () => Promise<R>): Promise<R | undefined> => {
    setBusy(true);
    setError(null);
    try {
      return await fn();
    } catch (e) {
      setError(errorMessage(e));
      return undefined;
    } finally {
      setBusy(false);
    }
  }, []);
  return { busy, error, run, setError };
}
