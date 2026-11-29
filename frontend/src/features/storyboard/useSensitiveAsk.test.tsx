import { act, cleanup, render, screen } from "@testing-library/react";

import "@/i18n";

import { useSensitiveAsk } from "./useSensitiveAsk";

function setup() {
  let allowed!: ReturnType<typeof useSensitiveAsk>[0];
  function Probe() {
    const [ask, dialog] = useSensitiveAsk();
    allowed = ask;
    return <>{dialog}</>;
  }
  render(<Probe />);
  return (warning: string | null) => {
    let answer!: Promise<boolean>;
    act(() => void (answer = allowed(warning)));
    return answer;
  };
}

describe("useSensitiveAsk", () => {
  beforeAll(() => {
    // jsdom has no modal dialogs: opening and closing is all that is needed here
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true;
    };
    HTMLDialogElement.prototype.close = function () {
      this.open = false;
    };
  });
  afterEach(cleanup);

  it("lets a photo without a warning through, without a question", async () => {
    const ask = setup();
    await expect(ask(null)).resolves.toBe(true);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("asks with the focus on Cancel, and answers what is chosen", async () => {
    const ask = setup();
    let answer = ask("in swimwear");
    expect(screen.getByRole("dialog").textContent).toContain("in swimwear");
    expect(document.activeElement?.textContent).toBe("Cancelar");
    act(() => (document.activeElement as HTMLButtonElement).click());
    await expect(answer).resolves.toBe(false);
    answer = ask("in swimwear");
    act(() => screen.getByRole("button", { name: "Ponerla" }).click());
    await expect(answer).resolves.toBe(true);
  });
});
