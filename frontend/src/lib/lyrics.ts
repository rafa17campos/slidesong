import type { Line } from "@/api/types";

// nobody sings a word in less than this: a line that "does" was not really found there
const MIN_SECONDS_PER_WORD = 0.08;

/** Half the lines or more are not to be trusted: as good as not synced. */
export const mostlyUnsure = (lines: Line[]) =>
  lines.length > 0 && unsureLines(lines).size * 2 >= lines.length;

/** The lyric lines whose moment in the song is not to be trusted: filled in, or found impossibly short. */
export function unsureLines(lines: Line[]): Set<number> {
  return new Set(
    lines.flatMap((l, k) => {
      const words = l.text.trim().split(/\s+/).length;
      return l.guess || (words > 1 && l.end - l.start < words * MIN_SECONDS_PER_WORD) ? [k] : [];
    }),
  );
}
