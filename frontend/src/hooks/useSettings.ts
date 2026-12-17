import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { api, ApiError } from "@/api/client";
import { keys, planKey } from "@/api/queries";
import type { Project, Settings } from "@/api/types";

const DELAY = 700; // typing: save once the user pauses
const POOL_KEYS = ["people", "date_from", "date_to", "album_id", "videos"];
const PLAN_KEYS = ["pace", "motion"];

/** Deep equality of JSON-like values; the order of an object's keys does not matter. */
export function sameValue(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (typeof a !== "object" || typeof b !== "object" || a === null || b === null) return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a);
  const kb = Object.keys(b);
  const ra = a as Record<string, unknown>;
  const rb = b as Record<string, unknown>;
  return ka.length === kb.length && ka.every((k) => k in rb && sameValue(ra[k], rb[k]));
}

// a request the browser finishes after the page is gone (keepalive) cannot carry more than 64 KB
const KEEPALIVE_MAX = 60_000;
const fitsKeepalive = (body: object) => new TextEncoder().encode(JSON.stringify(body)).length < KEEPALIVE_MAX;

/**
 * Project settings with optimistic updates: the page shows a change at once; saving is debounced for typing
 * (`set(..., {debounce: true})`) and immediate otherwise. One request at a time: what changes while one is out
 * waits, merged, for the next. `flush()` saves right away and fails if something could not be saved; every action
 * that reads the settings on the server (suggest, render...) must await it first.
 * The page using it must be remounted for another project (key it by `pid`).
 */
export function useSettings(pid: string, opts: { onLeftUnsaved?: (error: string) => void } = {}) {
  const qc = useQueryClient();
  const onLeftUnsaved = useRef(opts.onLeftUnsaved);
  useEffect(() => {
    onLeftUnsaved.current = opts.onLeftUnsaved; // the latest one: it runs after the page is gone
  });
  const pending = useRef<Partial<Settings>>({}); // changed, not sent yet
  const sending = useRef<Partial<Settings>>({}); // in the request that is out now
  const refusals = useRef<{ count: number; error?: unknown }>({ count: 0 });
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const chain = useRef<Promise<void>>(Promise.resolve());
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  // a failed save left something the server does not have (a refused change is dropped: nothing to retry then)
  const [unsaved, setUnsaved] = useState(false);

  /** What the page shows that the server may not have yet. */
  const unsavedFields = useCallback(() => ({ ...sending.current, ...pending.current }), []);

  const send = useCallback(async () => {
    // taken now, not when the save was asked for: it carries everything changed up to this moment
    const body = pending.current;
    if (!Object.keys(body).length) return;
    pending.current = {};
    sending.current = body;
    setSaving(true);
    try {
      const p = await api.patch<Project>(`/api/projects/${pid}`, body, {
        keepalive: document.hidden && fitsKeepalive(body),
      });
      sending.current = {};
      // the answer is the stored project (no running/history…): merge it over the cached view, keep the
      // fields still pending (changed while this request was out) on top, then refetch the full view
      qc.setQueryData<Project>(keys.project(pid), (old) => ({ ...(old ?? p), ...p, ...pending.current }));
      void qc.invalidateQueries({ queryKey: keys.project(pid) });
      // pace rebuilds the shots and motion changes the camera moves: the plan is stale
      if (PLAN_KEYS.some((k) => k in body)) void qc.invalidateQueries({ queryKey: planKey(pid) });
      setError(null);
      // new people / dates / album / videos: the server starts analysing those photos on the GPU a moment later
      if (POOL_KEYS.some((k) => k in body))
        setTimeout(() => void qc.invalidateQueries({ queryKey: keys.project(pid) }), 3000);
    } catch (e) {
      sending.current = {};
      const status = e instanceof ApiError ? e.status : 0;
      // refused as invalid (too long, bad date, blocked project): drop it, or it would ride along with every
      // later change and get all of them refused too; the screen goes back to what is saved.
      // Network trouble, a job in the way (409) or a server error: keep it, under anything changed since, and
      // retry with the next save
      if (status >= 400 && status < 500 && status !== 409)
        refusals.current = { count: refusals.current.count + 1, error: e };
      else pending.current = { ...body, ...pending.current };
      setError((e as Error).message);
      void qc.invalidateQueries({ queryKey: keys.project(pid) });
      throw e;
    } finally {
      setSaving(false);
      setUnsaved(Object.keys(pending.current).length > 0);
    }
  }, [pid, qc]);

  const flush = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    const refused = refusals.current.count;
    const next = chain.current
      .catch(() => {}) // a save that failed put its changes back: this one sends them again
      .then(async () => {
        await send();
        // something changed before this call was refused meanwhile: the caller must not go on as if it were in
        if (refusals.current.count !== refused) throw refusals.current.error;
      });
    chain.current = next;
    return next;
  }, [send]);

  const set = useCallback(
    (change: Partial<Settings>, opts: { debounce?: boolean } = {}) => {
      pending.current = { ...pending.current, ...change };
      qc.setQueryData<Project>(keys.project(pid), (old) => (old ? { ...old, ...change } : old));
      if (timer.current) clearTimeout(timer.current);
      if (opts.debounce) timer.current = setTimeout(() => void flush().catch(() => {}), DELAY);
      else void flush().catch(() => {});
    },
    [flush, pid, qc],
  );

  // a refetch while a job runs must not undo what is not saved yet: put those fields back on top
  useEffect(
    () =>
      qc.getQueryCache().subscribe((ev) => {
        if (ev.type !== "updated" || ev.action.type !== "success") return;
        const key = ev.query.queryKey;
        if (key[0] !== "project" || key[1] !== pid) return;
        const data = ev.query.state.data as Project | undefined;
        const mine = unsavedFields();
        if (!data || !Object.keys(mine).length) return;
        // compared by value: the cache hands back a copy of arrays and objects (people, tuning), so comparing
        // them by reference never matches and putting them back would fire this again, endlessly
        const now = data as unknown as Record<string, unknown>;
        if (Object.entries(mine).some(([k, v]) => !sameValue(now[k], v)))
          qc.setQueryData<Project>(keys.project(pid), { ...data, ...mine });
      }),
    [qc, pid, unsavedFields],
  );

  useEffect(() => {
    // one request that outlives the page, with all the server may not have
    const sendLast = () => {
      const body = unsavedFields();
      if (!Object.keys(body).length) return;
      void fetch(`/api/projects/${pid}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        keepalive: true,
      }).catch(() => {});
    };
    // save now, the usual way, so that a failure is kept for the next save while this page is open
    const save = () => void flush().catch(() => {});
    // the app going to the background: a phone may kill it there without notice
    const onVisibility = () => {
      if (!document.hidden) return;
      // with a request already out, the usual save would wait for it, maybe for ever: send everything now too
      if (Object.keys(sending.current).length) sendLast();
      save();
    };
    const onPageHide = sendLast; // the page itself going away
    window.addEventListener("pagehide", onPageHide);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("pagehide", onPageHide);
      document.removeEventListener("visibilitychange", onVisibility);
      // leaving this project in the app: if it fails now, nothing retries it, so at least say so
      void flush().catch((e) => {
        if (e instanceof ApiError && e.status === 404) return; // the project is gone (deleted): nothing to save
        onLeftUnsaved.current?.((e as Error).message);
      });
    };
  }, [pid, flush, unsavedFields]);

  // the same object while nothing changes: the project page's context is memoized on it
  return useMemo(() => ({ set, flush, saving, error, unsaved }), [set, flush, saving, error, unsaved]);
}
