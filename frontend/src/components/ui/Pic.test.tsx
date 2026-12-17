import { fireEvent, render } from "@testing-library/react";

import { Pic } from "./Pic";

describe("Pic", () => {
  it("is not a target of its own: no drag, and the styles' `pic` (no long-press menu, no pointer)", () => {
    const tap = vi.fn();
    const { container } = render(
      <button type="button" onClick={tap}>
        <Pic src="/a.jpg" className="half" />
      </button>,
    );
    const img = container.querySelector("img")!;
    expect(img.className).toBe("pic half");
    expect(img.getAttribute("draggable")).toBe("false");
    fireEvent.click(img);
    expect(tap).toHaveBeenCalledTimes(1); // its box still gets the tap
  });
});
