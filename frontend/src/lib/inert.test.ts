import { inertOutside } from "./inert";

describe("inertOutside", () => {
  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("puts all the page out of reach but the sheet, the dialogs and the toast", () => {
    document.body.innerHTML = `
      <div id="root">
        <div class="sr-only" role="status"></div>
        <div class="page">
          <header class="phead"><button>back</button></header>
          <div class="frozen-bar" role="status"><button>unlock</button></div>
          <a class="version-of" href="#">version of</a>
          <div class="mj"><button class="tile">1</button></div>
          <div class="sheet" role="dialog"><button>close</button></div>
          <dialog class="chooser"></dialog>
        </div>
      </div>
      <div class="toast"><button>Undo</button></div>`;
    const inert = (sel: string) => !!document.querySelector<HTMLElement>(sel)!.inert;
    const back = inertOutside(document.querySelector(".sheet")!);
    for (const sel of [".phead", ".frozen-bar", ".version-of", ".mj"]) expect(inert(sel)).toBe(true);
    for (const sel of [".sheet", ".chooser", ".toast", ".sr-only", "#root", ".page"])
      expect(inert(sel)).toBe(false);
    back();
    for (const sel of [".phead", ".frozen-bar", ".version-of", ".mj"]) expect(inert(sel)).toBe(false);
  });

  it("leaves alone what was inert already", () => {
    document.body.innerHTML = `<div class="a"></div><div class="sheet"></div>`;
    const a = document.querySelector<HTMLElement>(".a")!;
    a.inert = true;
    inertOutside(document.querySelector(".sheet")!)();
    expect(a.inert).toBe(true);
  });
});
