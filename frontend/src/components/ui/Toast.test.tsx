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

const frame = () => act(() => new Promise<void>((r) => requestAnimationFrame(() => r())));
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
});
