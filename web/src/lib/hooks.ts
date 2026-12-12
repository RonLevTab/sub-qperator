import { useCallback, useEffect, useRef, useState, type DependencyList } from "react";

interface Resource<T> {
  data?: T;
  error?: Error;
  loading: boolean;
}

/** Loads on mount and when `deps` change (`keep` leaves the old data up meanwhile); `reload` refreshes in place. */
export function useResource<T>(load: () => Promise<T>, deps: DependencyList, { keep = false } = {}) {
  const [state, setState] = useState<Resource<T>>({ loading: true });
  const seq = useRef(0);
  const reload = useCallback(async () => {
    const n = ++seq.current;
    setState((s) => ({ ...s, loading: true }));
    try {
      const data = await load();
      if (n === seq.current) setState({ data, loading: false });
    } catch (error) {
      if (n === seq.current) setState((s) => ({ data: s.data, error: error as Error, loading: false }));
    }
  }, deps);
  useEffect(() => {
    if (!keep) setState({ loading: true });
    void reload();
  }, [reload, keep]);
  const set = useCallback((data: T) => {
    seq.current++;
    setState({ data, loading: false });
  }, []);
  return { ...state, reload, set };
}

export function useInterval(callback: () => void, ms: number | null) {
  const saved = useRef(callback);
  useEffect(() => {
    saved.current = callback;
  });
  useEffect(() => {
    if (ms === null) return;
    const timer = setInterval(() => saved.current(), ms);
    return () => clearInterval(timer);
  }, [ms]);
}

export function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

/** The current time, ticking every `ms` while active. */
export function useNow(ms: number | null): number {
  const [now, setNow] = useState(Date.now);
  useInterval(() => setNow(Date.now()), ms);
  return now;
}

export const scrollMotion = (): ScrollBehavior =>
  matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";

export const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));

/** Runs `onKey` for keys pressed anywhere on the page while `active`. */
export function useGlobalKey(onKey: (e: KeyboardEvent) => void, active = true) {
  const saved = useRef(onKey);
  useEffect(() => {
    saved.current = onKey;
  });
  useEffect(() => {
    if (!active) return;
    const handler = (e: KeyboardEvent) => saved.current(e);
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [active]);
}
