import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import "@/i18n";

import { ProjectMenu } from "./ProjectMenu";

function setup(over: { frozen?: boolean } = {}) {
  const calls: string[] = [];
  const on = (name: string) => () => calls.push(name);
  render(
    <ProjectMenu
      onCopy={on("copy")}
      assistantRefs={false}
      onDelete={on("delete")}
      onVersion={on("version")}
      onBackup={on("backup")}
      undo="fijar el plano 3"
      redo={null}
      onUndo={on("undo")}
      onRedo={on("redo")}
      onFreeze={on("freeze")}
      frozen={!!over.frozen}
      disabled={false}
    />,
  );
  const trigger = screen.getByRole("button", { name: "Más opciones del proyecto" });
  return { calls, trigger };
}

const focused = () => document.activeElement?.textContent?.trim();

describe("ProjectMenu", () => {
  afterEach(cleanup);

  it("is a menu: the focus starts on its first item and the arrows go through all of them", () => {
    const { trigger } = setup();
    fireEvent.click(trigger);
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("menu")).toBeInTheDocument();
    expect(focused()).toContain("fijar el plano 3");
    fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" }); // «Redo» can't be used, but is read
    expect(focused()).toBe("Nada que rehacer");
    expect(document.activeElement?.getAttribute("aria-disabled")).toBe("true");
    fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
    expect(focused()).toContain("versión");
    fireEvent.keyDown(document.activeElement!, { key: "Home" });
    fireEvent.keyDown(document.activeElement!, { key: "ArrowUp" }); // wraps to the last
    expect(focused()).toContain("Borrar");
  });

  it("an item that can't be used does nothing, and says why", () => {
    const { calls, trigger } = setup({ frozen: true });
    fireEvent.click(trigger);
    const del = screen.getByRole("menuitem", { name: /Borrar/ });
    expect(del).toHaveAccessibleDescription("Desbloquéalo antes para poder borrarlo");
    fireEvent.click(del);
    expect(calls).toEqual([]);
    expect(screen.getByRole("menu")).toBeInTheDocument();
  });

  it("↓ / ↑ on the closed «⋯» opens it on the first / last item", () => {
    const { trigger } = setup();
    trigger.focus();
    fireEvent.keyDown(trigger, { key: "ArrowUp" });
    expect(screen.getByRole("menu")).toBeInTheDocument();
    expect(focused()).toContain("Borrar");
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    expect(focused()).toContain("fijar el plano 3");
  });

  it("Esc closes only the menu and gives the focus back to «⋯»", () => {
    const { trigger } = setup();
    fireEvent.click(trigger);
    const below = vi.fn();
    window.addEventListener("keydown", below);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    window.removeEventListener("keydown", below);
    expect(below).not.toHaveBeenCalled(); // the storyboard's Esc does not fire too
    expect(screen.queryByRole("menu")).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });

  it("an item closes the menu, back on «⋯», and does its thing", () => {
    const { calls, trigger } = setup();
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("menuitem", { name: /Copia de seguridad/ }));
    expect(calls).toEqual(["backup"]);
    expect(screen.queryByRole("menu")).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });
});
