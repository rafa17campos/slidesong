import { locale } from "@/i18n";

/** «12 MB», «1.4 GB» (in the interface language) */
export const fmtSize = (b?: number | null) =>
  b == null
    ? ""
    : b > 1e9
      ? `${(b / 1e9).toLocaleString(locale(), { maximumFractionDigits: 1 })} GB`
      : `${Math.max(1, Math.round(b / 1e6))} MB`;

/**
 * When a photo was taken. Immich's `localDateTime` is the clock time where it was taken, written as if it were
 * UTC: formatted in the browser's zone it would move by its offset (and to another day near midnight).
 */
export const photoDate = (d: string | null | undefined, opts: Intl.DateTimeFormatOptions) =>
  d ? new Date(d).toLocaleString(locale(), { ...opts, timeZone: "UTC" }) : "";
