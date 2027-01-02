import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, beforeAll, expect, it, vi } from "vitest";

import type { Project } from "@/api/types";

import { SnippetDialog } from "./SnippetDialog";

beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
});
afterEach(() => vi.unstubAllGlobals());

it("says why a preview could not be made, and asks again when reopened", async () => {
  const answers = [
    new Response(JSON.stringify({ detail: "Se están haciendo otras vistas previas" }), { status: 503 }),
    new Response(JSON.stringify({ file: "snip.mp4", from: 0, to: 6 }), {
      headers: { "content-type": "application/json" },
    }),
  ];
  const fetch = vi.fn(async () => answers.shift()!);
  vi.stubGlobal("fetch", fetch);
  const qc = new QueryClient();
  const dialog = (open: boolean) => (
    <QueryClientProvider client={qc}>
      <SnippetDialog open={open} onClose={() => {}} project={{ id: "p1" } as unknown as Project} i={0} />
    </QueryClientProvider>
  );
  const { rerender } = render(dialog(true));
  expect(await screen.findByText(/Se están haciendo otras vistas previas/)).toBeTruthy();
  expect(fetch).toHaveBeenCalledTimes(1); // not again on its own: each one waits its turn on the server
  rerender(dialog(false));
  rerender(dialog(true));
  await vi.waitFor(() => expect(document.querySelector("video")?.getAttribute("src")).toMatch(/snip\.mp4$/));
});
