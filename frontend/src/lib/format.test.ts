import { photoDate } from "./format";

describe("photoDate", () => {
  const zone = process.env.TZ;
  beforeAll(() => {
    process.env.TZ = "Europe/Madrid"; // a browser ahead of UTC
  });
  afterAll(() => {
    process.env.TZ = zone;
  });

  it("shows the clock time where the photo was taken, whatever the browser's zone", () => {
    expect(new Date("2026-06-30T23:00:00.000Z").getDate()).toBe(1); // the zone is in force
    const shown = photoDate("2026-06-30T23:00:00.000Z", {
      day: "numeric",
      hour: "2-digit",
      hourCycle: "h23",
    });
    expect(shown).toContain("30");
    expect(shown).toContain("23");
    expect(photoDate("2026-06-30T23:00:00+00:00", { day: "numeric" })).toBe("30");
  });

  it("is empty without a date", () => {
    expect(photoDate(null, { day: "numeric" })).toBe("");
    expect(photoDate(undefined, { day: "numeric" })).toBe("");
  });
});
