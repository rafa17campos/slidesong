import type { Job, Project } from "@/api/types";
import i18n from "@/i18n";

import { currentJob, fmtClock, fmtLeft, isStale, noticeKey } from "./jobs";

const NOW = "2026-06-01T12:00:00Z";
const ago = (s: number) => new Date(Date.parse(NOW) - s * 1000).toISOString();
const job = (j: Partial<Job>): Job => ({ state: "done", progress: 1, error: null, where: null, ...j });
const project = (p: Partial<Project>) =>
  ({ id: "p1", running: null, jobs: {}, server_now: NOW, renders: [], ...p }) as Project;

describe("fmtClock", () => {
  it("rounds before splitting into minutes and seconds", () => {
    expect(fmtClock(119.6)).toBe("2:00");
    expect(fmtClock(59.7)).toBe("1:00");
    expect(fmtClock(65.2)).toBe("1:05");
    expect(fmtClock(59.4)).toBe("59 s");
    expect(fmtClock(0)).toBe("0 s");
  });

  it("says the unit in the interface language", async () => {
    await i18n.changeLanguage("en");
    try {
      expect(fmtClock(12)).toBe("12 s");
      expect(fmtLeft(600)).toBe("10 min");
    } finally {
      await i18n.changeLanguage("es");
    }
  });
});

describe("fmtLeft", () => {
  it("goes by 5 s under a minute, then by minutes", () => {
    expect(fmtLeft(1)).toBe("5 s");
    expect(fmtLeft(22)).toBe("20 s");
    expect(fmtLeft(58)).toBe("1 min"); // not «60 s»
    expect(fmtLeft(150)).toBe("3 min");
  });
});

describe("currentJob", () => {
  it("shows the running job, even while it still carries its last run's state", () => {
    const p = project({ running: "render", jobs: { render: job({ state: "cancelled" }) } });
    expect(currentJob(p)).toEqual({
      kind: "render",
      job: { state: "running", progress: 0, error: null, where: null },
    });
    const running = job({ state: "running", progress: 0.4 });
    expect(currentJob(project({ running: "render", jobs: { render: running } }))?.job).toBe(running);
  });

  it("shows the latest failure of the last day, unless it was dismissed", () => {
    const old = job({ state: "error", started: ago(90_000), error: "old" });
    const a = job({ state: "error", started: ago(600), finished: ago(500), error: "a" });
    const b = job({ state: "error", started: ago(300), finished: ago(200), error: "b" });
    expect(currentJob(project({ jobs: { analyze: old } }))).toBeNull();
    const p = project({ jobs: { analyze: a, suggest: b } });
    expect(currentJob(p)?.kind).toBe("suggest");
    expect(currentJob(p, [noticeKey("p1", "suggest", b)])?.kind).toBe("analyze");
  });

  it("shows a cancel for 20 s only, and nothing for a job that went well", () => {
    const cancelled = (s: number) => job({ state: "cancelled", finished: ago(s) });
    expect(currentJob(project({ jobs: { render: cancelled(10) } }))?.kind).toBe("render");
    expect(currentJob(project({ jobs: { render: cancelled(30) } }))).toBeNull();
    expect(currentJob(project({ jobs: { render: job({ finished: ago(1) }) } }))).toBeNull();
  });
});

describe("a job that ended well with a warning", () => {
  it("is shown until it is dismissed, for a day", () => {
    const j = job({ started: ago(300), finished: ago(200), warnings: ["w"] });
    const p = project({ jobs: { export: j } });
    expect(currentJob(p)).toEqual({ kind: "export", job: j });
    expect(currentJob(p, [noticeKey("p1", "export", j)])).toBeNull();
    const old = job({ started: ago(90_000), finished: ago(89_000), warnings: ["w"] });
    expect(currentJob(project({ jobs: { export: old } }))).toBeNull();
    const clean = job({ started: ago(300), finished: ago(200), warnings: [] });
    expect(currentJob(project({ jobs: { export: clean } }))).toBeNull();
  });
});

describe("isStale", () => {
  it("is false with no video", () => {
    expect(isStale(project({ edit_rev: 5 }))).toBe(false);
  });

  it("compares what the video is made of, when both sides know it", () => {
    const renders = [{ file: "a.mp4", rev: 1, vhash: "x" }];
    expect(isStale(project({ renders, video_hash: "x", edit_rev: 9 }))).toBe(false);
    expect(isStale(project({ renders, video_hash: "y", edit_rev: 1 }))).toBe(true);
  });

  it("falls back to the edit count for older videos", () => {
    const renders = [{ file: "a.mp4", rev: 3 }];
    expect(isStale(project({ renders, edit_rev: 3 }))).toBe(false);
    expect(isStale(project({ renders, edit_rev: 4 }))).toBe(true);
    expect(isStale(project({ renders: [{ file: "a.mp4" }], edit_rev: 4 }))).toBe(false);
  });
});
