import i18n, { locale } from "@/i18n";

export type Unit = "seconds" | "minutes" | "mb" | "gb" | "percent";

/** «12 s», «3 min», «1.4 GB», «45%» («45 %» in Spanish): the number in the interface language, with its unit */
export const fmtUnit = (n: number, unit: Unit, digits = 0) =>
  i18n.t(`common:units.${unit}`, { n: n.toLocaleString(locale(), { maximumFractionDigits: digits }) });

/** «12 MB», «1.4 GB» (in the interface language) */
export const fmtSize = (b?: number | null) =>
  b == null ? "" : b > 1e9 ? fmtUnit(b / 1e9, "gb", 1) : fmtUnit(Math.max(1, Math.round(b / 1e6)), "mb");

/**
 * When a photo was taken. Immich's `localDateTime` is the clock time where it was taken, written as if it were
 * UTC: formatted in the browser's zone it would move by its offset (and to another day near midnight).
 */
export const photoDate = (d: string | null | undefined, opts: Intl.DateTimeFormatOptions) =>
  d ? new Date(d).toLocaleString(locale(), { ...opts, timeZone: "UTC" }) : "";

/** «3 Mar 2024 – 12 May 2024» (one date when both are the same day) */
export const dayRange = (
  { from, to }: { from: string; to: string },
  year: "numeric" | "2-digit" = "numeric",
) => {
  const fmt = (d: string) => photoDate(d, { day: "numeric", month: "short", year });
  return from === to ? fmt(from) : `${fmt(from)} – ${fmt(to)}`;
};
