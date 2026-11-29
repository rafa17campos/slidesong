import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import "@/i18n";

import { PickCard } from "./Chooser";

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
});
