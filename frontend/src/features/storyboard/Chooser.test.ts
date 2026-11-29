import type { Project } from "@/api/types";

import { namedIn, pairable } from "./Chooser";

describe("namedIn", () => {
  const people = [{ name: "Iker" }, { name: "Nico" }, { name: "Eva Ruiz" }, { name: "Mar" }];
  it("finds people named in the line as whole, capitalised words", () => {
    expect(namedIn("y por la tarde llegaron Iker y Bruno,", people)).toEqual(["Iker"]);
    expect(namedIn("Nico corría por la arena", people)).toEqual(["Nico"]);
    expect(namedIn("vimos el mar", people)).toEqual([]);
    expect(namedIn("Con Eva Ruiz en la playa", people)).toEqual(["Eva Ruiz"]);
  });
});

describe("pairable", () => {
  const project = {
    slots: [{ asset: "a" }, { asset: "b" }],
    pair_overrides: { "0": "mine", "1": "theirs" },
    assets: { clip: { video: true } },
  } as unknown as Project;
  it("drops videos and the photos other shots already show", () => {
    const found = ["a", "b", "mine", "theirs", "clip", "free"].map((id) => ({ id }));
    expect(pairable(found, project, 0).map((x) => x.id)).toEqual(["mine", "free"]);
  });
});
