import type { Line } from "@/api/types";

import { mostlyUnsure, unsureLines } from "./lyrics";

const line = (text: string, start: number, end: number, guess?: boolean): Line => ({
  text,
  start,
  end,
  guess,
});

describe("unsureLines", () => {
  it("trusts lines sung at any usual pace, a single word too", () => {
    expect(unsureLines([line("one two three four", 10, 11), line("go", 12, 12)]).size).toBe(0);
  });

  it("does not trust a line filled in, however plausible its time looks", () => {
    expect(unsureLines([line("not heard at all", 0, 9.35, true), line("heard well", 10, 12)])).toEqual(
      new Set([0]),
    );
  });

  it("does not trust a line found in no time at all", () => {
    // what transcribing a song without a voice gave: words heard where none are sung
    expect(
      unsureLines([line("what a summer for the two", 29.92, 29.92), line("then came the snow", 29.92, 30.1)]),
    ).toEqual(new Set([0, 1]));
  });

  it("calls it unsynced from half the lines up", () => {
    const heard = line("heard well", 10, 12);
    const filled = line("filled in", 0, 2, true);
    expect(mostlyUnsure([filled, heard])).toBe(true);
    expect(mostlyUnsure([filled, heard, heard])).toBe(false);
    expect(mostlyUnsure([])).toBe(false);
  });
});
