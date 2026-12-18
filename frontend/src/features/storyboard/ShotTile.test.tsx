import { cleanup, render, screen } from "@testing-library/react";

import "@/i18n";
import type { TileData } from "@/lib/storyboard";

import { ShotTile } from "./ShotTile";

const tile = (over: Partial<TileData>): TileData => ({
  i: 2,
  start: 8,
  lyric: "la la",
  cont: false,
  locked: false,
  hasAsset: true,
  date: null,
  video: null,
  subs: false,
  joinedTo: null,
  sharesWith: null,
  warnings: [],
  frame: { layout: "photo", asset: "a2" },
  ...over,
});

describe("ShotTile", () => {
  afterEach(cleanup);

  it("says its warnings, and tells reviewed ones apart by more than colour", () => {
    render(
      <ShotTile
        tile={tile({
          locked: true,
          warnings: [
            { kind: "sensitive", text: "en bañador", reviewed: true },
            { kind: "repeat", text: "Parecida al plano 5", other: 4 },
          ],
        })}
        current={false}
        xsrc={false}
        onPick={() => {}}
      />,
    );
    const label = screen.getByRole("button").getAttribute("aria-label")!;
    expect(label).toContain("avisos: Parecida al plano 5");
    expect(label).toContain("avisos revisados (la fijaste): en bañador");
    const [rev, open] = [document.querySelector(".fl.rev")!, document.querySelector(".fl.warn")!];
    expect(rev.querySelectorAll("svg")).toHaveLength(2); // its icon and a check
    expect(open.querySelectorAll("svg")).toHaveLength(1);
  });
});
