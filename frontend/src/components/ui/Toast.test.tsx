import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useEffect } from "react";

import "@/i18n";

import { ToastProvider, useToast } from "./Toast";

let show: ReturnType<typeof useToast> = () => {};
function Probe() {
  const toast = useToast();
  useEffect(() => {
    show = toast;
  });
  return <button type="button">page</button>;
}

// jsdom paints frames on setTimeout: with fake timers they have to be moved on by hand
const frame = () =>
  act(async () => {
    const painted = new Promise<void>((r) => requestAnimationFrame(() => r()));
    if (vi.isFakeTimers()) vi.advanceTimersByTime(20);
    await painted;
  });
const toastEl = () => document.querySelector<HTMLElement>(".toast");

async function setup(action?: () => void) {
  render(
    <ToastProvider>
      <Probe />
    </ToastProvider>,
  );
  act(() => show({ text: "Foto cambiada", action: action && { label: "Deshacer", run: action } }));
  await frame();
}

describe("Toast", () => {
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    document.querySelectorAll("dialog").forEach((d) => d.remove());
  });

  it("shows inside the topmost open dialog, and moves to the page when it closes", async () => {
    const dialog = document.createElement("dialog");
    dialog.setAttribute("open", "");
    document.body.append(dialog);
    await setup();
    expect(toastEl()?.parentElement).toBe(dialog);
    dialog.removeAttribute("open");
    act(() => void dialog.dispatchEvent(new Event("close")));
    await frame();
    expect(toastEl()?.parentElement).toBe(document.body);
  });

  it("tells screen readers there is an action and its key", async () => {
    await setup(() => {});
    expect(screen.getByRole("status").textContent).toBe("Foto cambiada. Deshacer disponible: Alt+N");
  });

  it("waits while the pointer is on it", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
    await setup(() => {});
    fireEvent.mouseEnter(toastEl()!);
    act(() => void vi.advanceTimersByTime(20_000));
    expect(toastEl()).not.toBeNull();
    fireEvent.mouseLeave(toastEl()!);
    act(() => void vi.advanceTimersByTime(6_000));
    expect(toastEl()).toBeNull();
  });

  it("Alt+N takes the focus to the action; Esc closes it and the focus goes back", async () => {
    const run = vi.fn();
    await setup(run);
    const page = screen.getByRole("button", { name: "page" });
    page.focus();
    const esc = vi.fn();
    window.addEventListener("keydown", esc);
    fireEvent.keyDown(window, { key: "n", code: "KeyN", altKey: true });
    expect(document.activeElement?.textContent).toBe("Deshacer");
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    window.removeEventListener("keydown", esc);
    expect(esc).toHaveBeenCalledTimes(1); // the Alt+N only: Esc stopped at the toast
    expect(toastEl()).toBeNull();
    expect(document.activeElement).toBe(page);
    expect(run).not.toHaveBeenCalled();
  });

  it("Alt+N is left to the text while typing", async () => {
    await setup(() => {});
    const field = document.createElement("input");
    document.body.append(field);
    field.focus();
    // ⌥N on a Mac: the dead key for ñ
    expect(fireEvent.keyDown(field, { key: "Dead", code: "KeyN", altKey: true })).toBe(true); // not prevented
    expect(document.activeElement).toBe(field);
    field.remove();
  });

  it("Alt+N does nothing when the toast has no action", async () => {
    await setup();
    const page = screen.getByRole("button", { name: "page" });
    page.focus();
    expect(fireEvent.keyDown(window, { key: "n", code: "KeyN", altKey: true })).toBe(true);
    expect(document.activeElement).toBe(page);
  });

  it("reached by Tab, Esc takes the focus back to where it was", async () => {
    await setup(() => {});
    const page = screen.getByRole("button", { name: "page" });
    page.focus();
    screen.getByRole("button", { name: "Cerrar aviso" }).focus();
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(toastEl()).toBeNull();
    expect(document.activeElement).toBe(page);
  });

  it("with nowhere to go back to, the focus goes to the main content, not <body>", async () => {
    const main = document.createElement("main");
    document.body.append(main);
    await setup(() => {});
    document.querySelector<HTMLElement>(".toast .btn")!.focus(); // from nowhere (the page's <body>)
    fireEvent.click(document.activeElement!);
    expect(toastEl()).toBeNull();
    expect(document.activeElement).toBe(main);
    main.remove();
  });

  it("forgets where it came from once the focus went elsewhere", async () => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
    await setup(() => {});
    const page = screen.getByRole("button", { name: "page" });
    const other = document.createElement("button");
    document.body.append(other);
    page.focus();
    fireEvent.keyDown(window, { key: "n", code: "KeyN", altKey: true });
    act(() => other.focus()); // Tab away: the toast closes in its time
    act(() => void vi.advanceTimersByTime(6_000));
    expect(toastEl()).toBeNull();
    act(() => show({ text: "Otra", action: { label: "Deshacer", run: () => {} } }));
    await frame();
    const undo = screen.getByRole("button", { name: "Deshacer" });
    undo.focus();
    fireEvent.click(undo);
    expect(document.activeElement).toBe(other); // not the stale spot before the first Alt+N
    other.remove();
  });
});
