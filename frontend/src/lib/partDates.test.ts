import type { Project } from "@/api/types";

import { photoDays, shiftDay } from "./storyboard";

describe("photoDays", () => {
  const p = {
    slots: [{ asset: "b" }, { asset: null }, { asset: "a" }],
    assets: { a: { date: "2024-03-03T23:50:00.000Z" }, b: { date: "2024-05-12T10:00:00.000Z" } },
  } as unknown as Project;
  it("goes from the earliest to the latest photo, whatever their order", () => {
    expect(photoDays(p, [0, 1, 2])).toEqual({ from: "2024-03-03", to: "2024-05-12" });
    expect(photoDays(p, [1])).toBeNull();
  });
});

describe("shiftDay", () => {
  it("moves by days and months, staying within the month", () => {
    expect(shiftDay("2024-03-01", { days: -7 })).toBe("2024-02-23");
    expect(shiftDay("2024-01-31", { months: 1 })).toBe("2024-02-29");
    expect(shiftDay("2024-01-15", { months: -3 })).toBe("2023-10-15");
  });
});
