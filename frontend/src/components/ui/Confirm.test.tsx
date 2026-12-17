import { act, cleanup, render } from "@testing-library/react";

import "@/i18n";

import { useConfirm } from "./Confirm";

function setup() {
  let ask!: ReturnType<typeof useConfirm>[0];
  function Probe() {
    const [a, dialog] = useConfirm();
    ask = a;
    return <>{dialog}</>;
  }
  render(<Probe />);
  return (a: Parameters<typeof ask>[0]) => act(() => void ask(a));
}

describe("useConfirm", () => {
  beforeAll(() => {
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true;
    };
    HTMLDialogElement.prototype.close = function () {
      this.open = false;
    };
  });
  afterEach(cleanup);

  it("starts on «Cancel» for a dangerous action", () => {
    setup()({ title: "Delete?", confirm: "Delete", tone: "danger" });
    expect(document.activeElement?.textContent).toBe("Cancelar");
  });

  it("starts on the action otherwise, unless told to be safe", () => {
    setup()({ title: "Go?", confirm: "Go" });
    expect(document.activeElement?.textContent).toBe("Go");
    cleanup();
    setup()({ title: "Delete?", confirm: "Delete", tone: "danger", safe: false });
    expect(document.activeElement?.textContent).toBe("Delete");
  });
});
