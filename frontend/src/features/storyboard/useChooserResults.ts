import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";

import { api } from "@/api/client";
import type { Candidate, Project } from "@/api/types";
import {
  altsServe,
  chooserView,
  DAYS,
  MARGINS,
  pickKeep,
  pickSearchSize,
  SEARCH_WIDE,
  type Days,
  type Margin,
  type Show,
  type Sort,
} from "@/lib/chooser";
import { shiftDay } from "@/lib/storyboard";

import type { ChooserMode } from "./Chooser";
import { usePartners } from "./actions";

/** What the chooser's filters are set to. */
export interface ChooserQuery {
  /** the search actually run ("" = none) */
  query: string;
  people: string[];
  /** only photos with all of the people */
  together: boolean;
  /** «All the photos», not only those that fit */
  all: boolean;
  sort: Sort;
  show: Show;
  /** the dates chosen by hand (null: the default for the mode) */
  daysSet: Days | null;
  /** first and last day of the part's other photos */
  part: { from: string; to: string } | null;
  before: Margin;
  after: Margin;
}

/**
 * The chooser's photos for its filters: where they come from (the shot's alternatives, the server's options, a
 * search, or the second-photo partners), fetched and in the order and filters chosen.
 */
export function useChooserResults(p: Project, i: number, mode: ChooserMode, f: ChooserQuery) {
  const { query, people, together, all, sort, show, daysSet, part, before, after } = f;
  const s = p.slots[i]!;
  // a second photo starts with the same moment and day; with none there, on the weeks around
  const partners = usePartners(p.id, i, mode === "pair");
  const noneThatDay = !!partners.data && !pairable(partners.data, p, i).length;
  // the part may lose its photos while the chooser is open: then not «any date» (days: null), but the same time
  const days: Days =
    daysSet && (daysSet !== "part" || part) ? daysSet : mode !== "pair" || noneThatDay ? "same" : "day";

  const back: { months?: number; days?: number } = MARGINS[before];
  const range =
    days === "part" && part
      ? {
          from: shiftDay(part.from, { months: -(back.months ?? 0), days: -(back.days ?? 0) }),
          to: shiftDay(part.to, MARGINS[after]),
        }
      : null;
  const between = range && { date_from: range.from, date_to: range.to };

  const samePeople = people.length === (p.people ?? []).length && people.every((n) => p.people?.includes(n));
  const source: "alts" | "options" | "search" | "partners" = query
    ? "search"
    : mode === "pair" && days === "day" && samePeople && !together && !all
      ? "partners"
      : mode === "change" && days === "same" && samePeople && !together && !all && altsServe(sort)
        ? "alts"
        : "options";
  // the moment-and-day list comes already in order and without fit or distance in days
  const effSort: Sort =
    source === "search" && sort === "fit"
      ? "query"
      : source === "partners" && (sort === "fit" || sort === "near")
        ? "fit"
        : sort;

  // ---- data ----
  const altIds = useMemo(() => (s.alts ?? []).filter((a) => !p.excluded.includes(a)), [s.alts, p.excluded]);
  const alts = useQuery({
    queryKey: ["choose-alts", p.id, i, altIds],
    queryFn: async () => {
      const got = altIds.length
        ? await api.post<Candidate[]>(`/api/projects/${p.id}/slots/${i}/rank`, { ids: altIds })
        : [];
      const by = new Map(got.map((x) => [x.id, x]));
      return altIds.map((id, n) => ({ ...by.get(id), id, why: s.why?.[id] ?? by.get(id)?.why, rank: n }));
    },
    enabled: source === "alts",
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });
  const dayValue = DAYS.find((d) => d.id === days)!.value;
  const queryClient = useQueryClient();
  const optionsKey = [
    "choose-options",
    p.id,
    i,
    mode,
    samePeople ? null : people,
    together,
    dayValue,
    between,
    all,
  ];
  const keep = pickKeep(
    all,
    effSort,
    (k) => queryClient.getQueryData<Candidate[]>([...optionsKey, k])?.length,
  );
  const options = useQuery({
    queryKey: [...optionsKey, keep],
    queryFn: () =>
      api.post<Candidate[]>(`/api/projects/${p.id}/slots/${i}/options`, {
        people: samePeople ? null : people,
        together,
        days: dayValue,
        ...between,
        all,
        order: keep,
        pair: mode === "pair",
      }),
    enabled: source === "options",
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });
  // a search covers the project's dates until a window is chosen here
  const searchDays = daysSet && daysSet !== "any" ? dayValue : null;
  // Immich orders a search by likeness only: sorting by date gets a wider net of matches to sort
  const searchKey = ["choose-search", p.id, i, mode, query, people, together, daysSet, between];
  const searchSize = pickSearchSize(sort, !!queryClient.getQueryData([...searchKey, SEARCH_WIDE]));
  const search = useQuery({
    queryKey: [...searchKey, searchSize],
    queryFn: () => {
      const qs = new URLSearchParams({
        q: query,
        slot: String(i),
        only_people: String(people.length > 0),
        only_dates: String(daysSet !== "any"),
        pair: String(mode === "pair"),
        together: String(together),
        size: String(searchSize),
        ...between,
      });
      if (searchDays != null) qs.set("days", String(searchDays));
      for (const n of people) qs.append("people", n);
      return api.get<Candidate[]>(`/api/projects/${p.id}/search?${qs}`);
    },
    enabled: source === "search",
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });
  const current = { alts, options, search, partners }[source];
  const found: Candidate[] = useMemo(() => {
    if (source === "partners")
      return (partners.data ?? []).map((x, n) => ({ ...x, quality: x.q, landscape: !x.portrait, rank: n }));
    const raw = current.data ?? [];
    return source === "search" ? raw.map((x) => ({ ...x, why: [`🔎 ${query}`, ...(x.why ?? [])] })) : raw;
  }, [source, partners.data, current.data, query]);
  // the server already leaves these out; this also covers lists cached before the last change
  const items = useMemo(() => (mode === "pair" ? pairable(found, p, i) : found), [mode, found, p, i]);
  const { visible, hidden } = useMemo(() => chooserView(items, effSort, show), [items, effSort, show]);

  return { days, range, source, effSort, keep, current, found, items, visible, hidden };
}

/** The photos that can be the second photo of shot i. */
export function pairable<T extends Pick<Candidate, "id" | "used" | "video">>(
  items: T[],
  p: Project,
  i: number,
): T[] {
  const taken = new Set(p.slots.map((x) => x.asset));
  for (const [k, id] of Object.entries(p.pair_overrides ?? {})) if (Number(k) !== i) taken.add(id);
  return items.filter((x) => !taken.has(x.id) && !x.used && !x.video && !p.assets[x.id]?.video);
}
