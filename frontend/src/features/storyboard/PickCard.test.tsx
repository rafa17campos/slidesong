import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import "@/i18n";

import { PickCard } from "./PickCard";

const photo = { id: "a", date: "2026-07-01T10:00:00.000Z", sensitive: "swimwear" };

function show() {
  const calls = { put: 0, cancel: 0 };
  render(
    <PickCard
      x={photo as never}
      usedIn={undefined}
      confirming
      onPut={() => calls.put++}
      onCancel={() => calls.cancel++}
    />,
  );
  const answers = screen.getByRole("alertdialog").querySelectorAll("button");
  return { calls, yes: answers[0]!, no: answers[1]! };
}

describe("the question before using a sensitive photo", () => {
  afterEach(cleanup);

  it("puts the focus on the safe answer", () => {
    const { no } = show();
    expect(document.activeElement).toBe(no);
  });

  it("is closed by Escape alone, without the key reaching the chooser's dialog", () => {
    const { calls, no } = show();
    const passed = fireEvent.keyDown(no, { key: "Escape" });
    expect(passed).toBe(false); // prevented: the dialog stays open
    expect(calls).toEqual({ put: 0, cancel: 1 });
    expect((document.activeElement as HTMLElement).className).toBe("pick"); // back on the photo
  });

  it("only places the photo with «Yes», not with the card behind the question", () => {
    const { calls, yes } = show();
    fireEvent.click(document.querySelector("button.pick")!);
    expect(calls.put).toBe(0);
    fireEvent.click(yes);
    expect(calls.put).toBe(1);
  });

  it("is described by why it is asked", () => {
    show();
    const ids = screen.getByRole("alertdialog").getAttribute("aria-describedby")!.split(" ");
    expect(ids.map((id) => document.getElementById(id)!.textContent).join(" ")).toContain("swimwear");
  });

  it("takes the card out of the way, and Esc from it closes the question alone", () => {
    const { calls } = show();
    const card = document.querySelector<HTMLButtonElement>("button.pick")!;
    expect(card.tabIndex).toBe(-1);
    expect(card.getAttribute("aria-disabled")).toBe("true");
    expect(fireEvent.keyDown(card, { key: "Escape" })).toBe(false);
    expect(calls).toEqual({ put: 0, cancel: 1 });
  });
});
