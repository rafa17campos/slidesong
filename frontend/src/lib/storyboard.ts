// What the storyboard and the shot editor show, derived from the project and its plan (no UI here).
import type { Plan, PlanSection, Project, Shot } from "@/api/types";

import i18n from "@/i18n";

import { fmtUnit } from "./format";
import { isPortrait, sectionKindName } from "./names";

export interface Group {
  section: PlanSection | null;
  from: number; // seconds
  to: number;
  slots: number[];
}

/** Shots grouped by song section (one group when the plan has no sections yet). */
export function groupBySection(p: Project, plan: Plan | undefined): Group[] {
  const n = p.slots.length;
  if (!n) return [];
  const secs = [...(plan?.sections ?? [])].filter((s) => s.slot < n).sort((a, b) => a.slot - b.slot);
  const starts = secs.length ? secs : [null];
  return starts.map((sec, k) => {
    const first = k === 0 ? 0 : sec!.slot;
    const next = starts[k + 1];
    const last = next ? next.slot - 1 : n - 1;
    const slots = Array.from({ length: last - first + 1 }, (_, j) => first + j);
    return { section: sec, from: p.slots[first]!.start, to: p.slots[last]!.end, slots };
  });
}

/** First and last day ("yyyy-mm-dd") of the photos in these shots; null with no dated photo. */
export function photoDays(p: Project, slots: number[]): { from: string; to: string } | null {
  const days = slots
    .flatMap((i) => {
      const id = p.slots[i]?.asset;
      const date = id ? p.assets[id]?.date : undefined;
      return date ? [date.slice(0, 10)] : [];
    })
    .sort();
  return days.length ? { from: days[0]!, to: days.at(-1)! } : null;
}

/** "yyyy-mm-dd" moved by months and days; a month after 31 January is the end of February. */
export function shiftDay(day: string, { months = 0, days = 0 }): string {
  const [y, m, d] = day.split("-").map(Number) as [number, number, number];
  const last = new Date(Date.UTC(y, m + months, 0)).getUTCDate();
  return new Date(Date.UTC(y, m - 1 + months, Math.min(d, last) + days)).toISOString().slice(0, 10);
}

/** slot index -> the shot that shows it (a diptych or two prints can cover two slots). */
export function shotBySlot(plan: Plan | undefined): Map<number, Shot> {
  const m = new Map<number, Shot>();
  for (const sh of plan?.shots ?? []) for (const i of sh.slots) m.set(i, sh);
  return m;
}

/** The shot whose photo slot i shows: itself, or for a joined slot the first one of its run. */
export function joinedHead(p: Project, i: number): number {
  while (i > 0 && p.slots[i]?.join) i--;
  return i;
}

/** The last slot of the shot that starts at slot i (the slots joined after it are part of it). */
export function runEnd(p: Project, i: number): number {
  while (i + 1 < p.slots.length && p.slots[i + 1]?.join) i++;
  return i;
}

/** Seconds every slot keeps at least when a cut moves or a shot is cut in two (as the server). */
export const CUT_MIN = 1;

/** Whether the shot starting at slot i can end a beat earlier / later and be cut in two: the same checks as the
 *  server (every slot of both shots keeps CUT_MIN, a video shot no longer than its video). */
export function cutLimits(p: Project, i: number): { shorter: boolean; longer: boolean; split: boolean } {
  const j = runEnd(p, i);
  const len = p.slots[j]!.end - p.slots[i]!.start;
  const split = j === i && len >= 2 * CUT_MIN;
  const dur = p.song?.duration;
  if (!dur || j + 1 >= p.slots.length) return { shorter: false, longer: false, split };
  const e = runEnd(p, j + 1);
  const beats = p.song?.beats?.length
    ? [...p.song.beats].sort((a, b) => a - b)
    : Array.from({ length: Math.floor(dur * 2) + 1 }, (_, k) => k * 0.5);
  const end = p.slots[j]!.end;
  const clip = (k: number) => {
    const a = p.slots[k]!.asset ? p.assets[p.slots[k]!.asset!] : undefined;
    return a?.video && a.duration ? a.duration : null;
  };
  const fits = (k: number, length: number) => {
    const c = clip(k);
    return c == null || length <= c + 0.05;
  };
  const earlier = [...beats].reverse().find((x) => x < end - 0.05);
  const later = beats.find((x) => x > end + 0.05);
  const eps = 1e-6;
  return {
    shorter:
      earlier != null &&
      earlier - p.slots[i]!.start >= (j - i + 1) * CUT_MIN - eps &&
      fits(j + 1, p.slots[e]!.end - earlier),
    longer:
      later != null &&
      p.slots[e]!.end - later >= (e - j) * CUT_MIN - eps &&
      fits(i, later - p.slots[i]!.start),
    split,
  };
}

/** The photo a slot shows: its own, or the one it lengthens when it is joined with the one before. */
export const shownAsset = (p: Project, i: number): string | null =>
  p.slots[i]?.asset ?? (p.slots[i]?.join ? (p.slots[joinedHead(p, i)]?.asset ?? null) : null);

// ---------------- frames and tiles ----------------

/** How a shot is framed in its 16:9 box (photo ids only: equal frames compare equal, see sameData). */
export type FrameData =
  /** one or two album prints with their handwritten text, on a blurred copy of the first */
  | { layout: "prints"; blur: string | null; prints: (string | null)[]; captions: string[] }
  /** two halves */
  | { layout: "diptych"; halves: [string | null, string | null] }
  /** a portrait photo on a blurred copy of itself (whole-photo moves) */
  | { layout: "portrait"; asset: string; aspect: number }
  /** the photo filling the frame (a tilt starts higher or lower) */
  | { layout: "photo"; asset: string | null; position?: string };

export function frameData(p: Project, shot: Shot | undefined, slot: number): FrameData {
  const asset = shownAsset(p, slot);
  const first = shot ? (p.slots[shot.slots[0]!]?.asset ?? null) : asset;
  const kind = shot?.kind;
  if (shot && (kind === "polaroid" || kind === "polaroid_pair"))
    return {
      layout: "prints",
      blur: first,
      prints: kind === "polaroid" ? [first] : [first, shot.pair ?? null],
      captions: shot.captions ?? [],
    };
  if (shot && kind === "diptych") {
    const photos = shot.photos ?? shot.slots;
    const second = photos.length > 1 ? p.slots[photos[1]!]?.asset : shot.pair;
    return { layout: "diptych", halves: [first, second ?? null] };
  }
  if (asset && isPortrait(p.assets[asset]) && (kind === "contain_in" || kind === "contain_out" || !kind))
    return { layout: "portrait", asset, aspect: p.assets[asset]?.aspect ?? 0.75 };
  if (kind === "tilt")
    return { layout: "photo", asset, position: shot?.tilt_dir === "down" ? "50% 20%" : "50% 30%" };
  return { layout: "photo", asset };
}

/** What a storyboard tile shows: plain data, so a tile whose shot did not change keeps it (and is not redrawn). */
export interface TileData {
  i: number;
  start: number;
  lyric: string;
  cont: boolean;
  locked: boolean;
  hasAsset: boolean;
  /** the photo's date (Immich's localDateTime) */
  date: string | null;
  /** a video's length in seconds; null for a photo */
  video: number | null;
  /** its line goes on the video as a subtitle («Subtitles: Chosen») */
  subs: boolean;
  /** joined with the shot before: the shot whose photo it lengthens */
  joinedTo: number | null;
  /** the first slot of the shot it shares (a diptych or two prints of two slots) */
  sharesWith: number | null;
  warnings: Warning[];
  frame: FrameData;
}

export function tileData(p: Project, shot: Shot | undefined, i: number, warnings: Warning[]): TileData {
  const s = p.slots[i]!;
  const a = s.asset ? p.assets[s.asset] : undefined;
  const joinedTo = s.join ? joinedHead(p, i) : null;
  return {
    i,
    start: s.start,
    lyric: s.lyric,
    cont: !!s.lyric_cont,
    locked: !!s.locked,
    hasAsset: !!s.asset,
    date: a?.date ?? null,
    video: a?.video ? (a.duration ?? 0) : null,
    subs: p.subtitles === "some" && (s.line_idx ?? []).some((k) => p.lines[k]?.sub),
    joinedTo,
    sharesWith: shot && shot.slots[0] !== i && joinedTo == null ? shot.slots[0]! : null,
    warnings,
    frame: frameData(p, shot, i),
  };
}

/** Deep equality of plain data (what JSON can hold). */
export function sameData(a: unknown, b: unknown): boolean {
  if (Object.is(a, b)) return true;
  if (!a || !b || typeof a !== "object" || typeof b !== "object") return false;
  if (Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a);
  if (ka.length !== Object.keys(b).length) return false;
  return ka.every(
    (k) =>
      Object.hasOwn(b, k) && sameData((a as Record<string, unknown>)[k], (b as Record<string, unknown>)[k]),
  );
}

/** The new list, keeping each old item that equals its new one (and the old list when nothing changed). */
export function keepSame<T>(old: readonly T[], next: readonly T[]): readonly T[] {
  let changed = old.length !== next.length;
  const out = next.map((x, k) => {
    if (k < old.length && sameData(old[k], x)) return old[k]!;
    changed = true;
    return x;
  });
  return changed ? out : old;
}

// ---------------- warnings ----------------

export type Warning = (
  | { kind: "empty"; text: string }
  | { kind: "sensitive"; text: string }
  | { kind: "repeat"; text: string; other: number; sim?: number }
  | { kind: "pixelate"; text: string }
) & {
  /** the photo is pinned: the user has looked at it and kept it, so the warning no longer counts */
  reviewed?: boolean;
};

/** The "⚠️ ..." tag the suggestion put on a sensitive photo (swimwear, shirtless...), without the icon. */
export function sensitiveTag(p: Project, i: number): string | null {
  const s = p.slots[i];
  const tag = s?.asset ? s.why?.[s.asset]?.find((t) => t.startsWith("⚠️")) : undefined;
  return tag ? tag.replace(/^⚠️\s*/, "") : null;
}

export type Zone = "green" | "yellow" | "red";

/** The camera-move value shown on the slider (in %), and the zone it falls in. */
export function moveState(sh: Shot) {
  const auto = sh.move == null;
  const value = auto ? (sh.res_limited ? (sh.auto_pct ?? 100) : 100) : Math.round(sh.move! * 100);
  const yellow = sh.zones?.[0] ?? 150;
  const red = sh.zones?.[1] ?? 150;
  const zone: Zone = value > red ? "red" : value > yellow ? "yellow" : "green";
  return { auto, value, yellow, red, zone, autoLimited: auto && !!sh.res_limited };
}

export function warningsFor(p: Project, plan: Plan | undefined, i: number): Warning[] {
  const s = p.slots[i];
  if (!s || s.join) return []; // a joined shot shows the photo before it: its warnings are there
  if (!s.asset) return [{ kind: "empty", text: i18n.t("terms:warnings.empty") }];
  const out: Warning[] = [];
  const tag = sensitiveTag(p, i);
  const kept = !!s.locked;
  if (tag)
    out.push({
      kind: "sensitive",
      text: i18n.t("terms:warnings.sensitive", { tag }),
      ...(kept && { reviewed: true }),
    });
  for (const r of plan?.repeats ?? []) {
    const other = r.a === i ? r.b : r.b === i ? r.a : null;
    if (other == null) continue;
    const pct = r.sim != null ? ` (${fmtUnit(Math.round(r.sim * 100), "percent")})` : "";
    out.push({
      kind: "repeat",
      text: `${i18n.t(`terms:warnings.repeat.${r.kind}`, { n: other + 1 })}${pct}`,
      other,
      sim: r.sim,
      ...(kept && { reviewed: true }),
    });
  }
  const sh = shotBySlot(plan).get(i);
  if (sh && sh.kind !== "video" && sh.slots[0] === i && moveState(sh).zone === "red")
    out.push({ kind: "pixelate", text: i18n.t("terms:warnings.pixelate") });
  return out;
}

export const open = (ws: Warning[]) => ws.filter((w) => !w.reviewed);

/** Slots with at least one warning still to review, in order (for the filter and "Revisar avisos"). */
export function slotsWithWarnings(p: Project, plan: Plan | undefined): number[] {
  return p.slots.map((_, i) => i).filter((i) => open(warningsFor(p, plan, i)).length > 0);
}

// ---------------- filters ----------------

export type Filter = "all" | "warnings" | "pinned" | "videos" | "subs";

export function matches(p: Project, plan: Plan | undefined, i: number, f: Filter): boolean {
  const s = p.slots[i]!;
  switch (f) {
    case "all":
      return true;
    case "warnings":
      return open(warningsFor(p, plan, i)).length > 0;
    case "pinned":
      return !!s.locked;
    case "videos":
      return !!(s.asset && p.assets[s.asset]?.video);
    case "subs":
      return (s.line_idx ?? []).some((k) => p.lines[k]?.sub);
  }
}

export const fmtTime = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;

/** The song's sections from its synced lyrics (for the song step, before there is a plan). */
export function sectionsFromLines(p: Project): { group: Group; lines: number[] }[] {
  const out: { group: Group; lines: number[] }[] = [];
  const dur = p.song?.duration ?? p.lines.at(-1)?.end ?? 0;
  p.lines.forEach((l, k) => {
    const key = l.section ? `${l.section.kind}|${l.section.label}` : "";
    const last = out.at(-1);
    if (
      last &&
      (last.group.section ? `${last.group.section.kind}|${last.group.section.label}` : "") === key
    ) {
      last.lines.push(k);
      return;
    }
    const sec = l.section
      ? {
          slot: -1,
          kind: l.section.kind,
          name: sectionKindName(l.section.kind),
          label: l.section.label,
          mood: l.section.mood as "low" | "mid" | "high" | undefined,
        }
      : null;
    out.push({ group: { section: sec, from: k === 0 ? 0 : l.start, to: dur, slots: [] }, lines: [k] });
  });
  out.forEach((x, n) => {
    const next = out[n + 1];
    if (next) x.group.to = next.group.from;
  });
  return out;
}

/** Shots that show each lyric line. */
export function shotsOfLines(p: Project): Map<number, number[]> {
  const m = new Map<number, number[]>();
  p.slots.forEach((s, i) => (s.line_idx ?? []).forEach((k) => m.set(k, [...(m.get(k) ?? []), i])));
  return m;
}
