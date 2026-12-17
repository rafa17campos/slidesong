import { cleanup, fireEvent, render, screen } from "@testing-library/react";

import "@/i18n";

import { ProjectMenu } from "./ProjectMenu";

function setup() {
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
      frozen={false}
      disabled={false}
    />,
  );
  const trigger = screen.getByRole("button", { name: "Más opciones del proyecto" });
  return { calls, trigger };
}

const focused = () => document.activeElement?.textContent?.trim();

describe("ProjectMenu", () => {
  afterEach(cleanup);

  it("is a menu: the focus starts on its first item and the arrows go through the enabled ones", () => {
    const { trigger } = setup();
    fireEvent.click(trigger);
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("menu")).toBeInTheDocument();
    expect(focused()).toContain("fijar el plano 3");
    fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" }); // «Redo» is disabled: skipped
    expect(focused()).toContain("versión");
    fireEvent.keyDown(document.activeElement!, { key: "ArrowUp" });
    fireEvent.keyDown(document.activeElement!, { key: "ArrowUp" }); // wraps to the last
    expect(focused()).toContain("Borrar");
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
