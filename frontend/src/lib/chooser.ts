// Sorting and filtering the photos of "Change photo" (client side, like the old page).
import type { Candidate } from "@/api/types";
import i18n from "@/i18n";

export type Sort = "fit" | "query" | "quality" | "near" | "new" | "old";
export const sortName = (s: Sort): string => i18n.t(`chooser:sort.${s}`);

export interface Show {
  hideUsed: boolean;
  hideSensitive: boolean;
  onlyFav: boolean;
  shape: "all" | "portrait" | "landscape";
  type: "all" | "photo" | "video";
}
export const DEFAULT_SHOW: Show = {
  hideUsed: true,
  hideSensitive: false,
  onlyFav: false,
  shape: "all",
  type: "all",
};

const KEY: Record<Sort, (x: Candidate) => number> = {
  fit: (x) => -(x.fit ?? -99),
  query: (x) => x.rank ?? 0,
  quality: (x) => -(x.quality ?? -99),
  near: (x) => x.days ?? 1e9,
  new: (x) => -Date.parse(x.date ?? "1970-01-01"),
  old: (x) => Date.parse(x.date ?? "2999-01-01"),
};

// The server's limits (keep in step with slidesong): "see all" stops at ALL_MAX photos (suggest.ALL_LIMIT);
// a text search brings SEARCH_SHOWN matches, or SEARCH_WIDE to sort by date (app.SEARCH_SHOWN / SEARCH_WIDE).
export const ALL_MAX = 3000;
export const SEARCH_SHOWN = 60;
export const SEARCH_WIDE = 200;

const byDate = (s: Sort) => s === "new" || s === "old";

/** The shot's stored alternatives are a dozen: they serve the fit and quality orders, not the date ones. */
export const altsServe = (s: Sort) => s === "fit" || s === "quality";

export type Keep = "near" | "new" | "old";
const KEEPS: Keep[] = ["near", "new", "old"];
/**
 * Which photos "see all" asks the server to keep past ALL_MAX: those the order puts first. A list already
 * fetched whole (`cached(k)` under ALL_MAX) serves every order, so changing the order does not ask again.
 */
export function pickKeep(all: boolean, sort: Sort, cached: (k: Keep) => number | undefined): Keep {
  if (!all) return "near";
  return KEEPS.find((k) => (cached(k) ?? ALL_MAX) < ALL_MAX) ?? (byDate(sort) ? (sort as Keep) : "near");
}

/** How many matches a search asks for: more to sort by date; a wider list already fetched serves every order. */
export const pickSearchSize = (sort: Sort, wideCached: boolean) =>
  byDate(sort) || wideCached ? SEARCH_WIDE : SEARCH_SHOWN;

export function passes(x: Candidate, s: Show): boolean {
  if (s.hideUsed && x.used) return false;
  if (s.hideSensitive && x.sensitive) return false;
  if (s.onlyFav && !x.fav) return false;
  if (s.shape === "portrait" && !x.portrait) return false;
  if (s.shape === "landscape" && !x.landscape) return false;
  if (s.type === "photo" && x.video) return false;
  if (s.type === "video" && !x.video) return false;
  return true;
}

/** The photos to show, in order, and how many the filters hide. */
export function chooserView(items: Candidate[], sort: Sort, show: Show) {
  const key = KEY[sort];
  const visible = items
    .map((x, n) => ({ ...x, rank: x.rank ?? n }))
    .filter((x) => passes(x, show))
    .sort((a, b) => key(a) - key(b) || a.rank - b.rank);
  return { visible, hidden: items.length - visible.length };
}

export const activeFilters = (s: Show) =>
  (s.hideUsed !== DEFAULT_SHOW.hideUsed ? 1 : 0) +
  (s.hideSensitive ? 1 : 0) +
  (s.onlyFav ? 1 : 0) +
  (s.shape !== "all" ? 1 : 0) +
  (s.type !== "all" ? 1 : 0);

export type Days = "day" | "part" | "same" | "14" | "60" | "any" | "album";
export const DAYS: { id: Days; value: number | null }[] = [
  { id: "day", value: 0 }, // second photo only
  { id: "same", value: 21 },
  { id: "14", value: 14 },
  { id: "60", value: 60 },
  { id: "any", value: null },
  { id: "album", value: -1 },
  // the days of this song part's photos, plus the margins (last: its margins follow the list)
  { id: "part", value: null },
];
export const MARGINS = {
  none: {},
  w1: { days: 7 },
  w2: { days: 14 },
  m1: { months: 1 },
  m3: { months: 3 },
  m6: { months: 6 },
  y1: { months: 12 },
} as const;
export type Margin = keyof typeof MARGINS;

export const daysLabel = (d: Days): string => i18n.t(`chooser:days.${d}`);
export const daysHint = (d: Days): string | undefined =>
  d === "same" ? i18n.t("chooser:days.sameHint") : undefined;
