import { arrowChoice } from "./radio";

describe("arrowChoice", () => {
  const v = ["a", "b", "c"];
  it("moves with the arrows and wraps round", () => {
    expect(arrowChoice("ArrowRight", v, "a")).toBe("b");
    expect(arrowChoice("ArrowDown", v, "c")).toBe("a");
    expect(arrowChoice("ArrowLeft", v, "a")).toBe("c");
    expect(arrowChoice("ArrowUp", v, "b")).toBe("a");
  });
  it("ignores other keys", () => {
    expect(arrowChoice("Enter", v, "a")).toBeNull();
  });
});
