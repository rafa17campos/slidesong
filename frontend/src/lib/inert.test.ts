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
    for (const sel of [".phead", ".frozen-bar", ".version-of", ".mj", ".chooser"])
      expect(inert(sel)).toBe(true);
    for (const sel of [".sheet", ".toast", ".sr-only", "#root", ".page"]) expect(inert(sel)).toBe(false);
    back();
    for (const sel of [".phead", ".frozen-bar", ".version-of", ".mj", ".chooser"])
      expect(inert(sel)).toBe(false);
  });

  it("keeps it so while open: what shows up later is out of reach, a dialog that opens is not", async () => {
    document.body.innerHTML = `
      <div id="root"><div class="page"><div class="sheet"></div><dialog class="chooser"></dialog></div></div>`;
    const back = inertOutside(document.querySelector(".sheet")!);
    const bar = document.createElement("div");
    bar.className = "frozen-bar";
    bar.setAttribute("role", "alert");
    bar.innerHTML = "<button>Retry</button>";
    document.querySelector(".page")!.prepend(bar);
    const portal = document.createElement("div");
    document.body.append(portal);
    const toast = document.createElement("div");
    toast.className = "toast";
    document.body.append(toast);
    const chooser = document.querySelector<HTMLElement>(".chooser")!;
    chooser.inert = false; // what Dialog does before showModal
    chooser.setAttribute("open", "");
    await Promise.resolve(); // the observer's turn
    expect(bar.inert).toBe(true);
    expect(portal.inert).toBe(true);
    expect(!!toast.inert).toBe(false);
    expect(chooser.inert).toBe(false);
    chooser.removeAttribute("open");
    await Promise.resolve();
    expect(chooser.inert).toBe(true); // closed again
    back();
    for (const el of [bar, portal, chooser]) expect(el.inert).toBe(false);
    const later = document.createElement("p");
    document.body.append(later);
    await Promise.resolve();
    expect(!!later.inert).toBe(false); // no longer watched
  });

  it("leaves alone what was inert already", () => {
    document.body.innerHTML = `<div class="a"></div><div class="sheet"></div>`;
    const a = document.querySelector<HTMLElement>(".a")!;
    a.inert = true;
    inertOutside(document.querySelector(".sheet")!)();
    expect(a.inert).toBe(true);
  });
});
