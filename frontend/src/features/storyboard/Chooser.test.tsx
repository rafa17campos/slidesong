import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

import type { Project } from "@/api/types";

import { Chooser, type ChooserMode } from "./Chooser";

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });

const project = {
  id: "p1",
  title: "t",
  created: "",
  song: null,
  lines: [],
  slots: [{ start: 0, end: 4, lyric: "", asset: "a0", alts: ["b1"] }],
  assets: { a0: { id: "a0", date: "2024-05-01" } },
  excluded: [],
  renders: [],
  jobs: {},
  running: null,
  cancelling: false,
  server_now: "",
} as unknown as Project;

/** Every edit waits for `answer`; what the chooser reads answers at once (one candidate photo, b1). */
function setup(mode: ChooserMode) {
  const edits: { url: string; body: unknown }[] = [];
  let answer: (r: Response) => void = () => {};
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith("/rank") || url.endsWith("/partners") || url.endsWith("/options"))
        return json([{ id: "b1", date: "2024-05-02" }]);
      if (url.startsWith("/api/config")) return json({});
      if (init?.method === "POST") {
        edits.push({ url, body: JSON.parse(String(init.body)) });
        return new Promise<Response>((resolve) => (answer = resolve));
      }
      return json([]);
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Chooser project={project} i={0} mode={mode} onClose={() => {}} />
    </QueryClientProvider>,
  );
  return { edits, answer: () => answer(json({ ...project, edit_rev: 1 })) };
}

describe("Chooser", () => {
  beforeAll(() => {
    HTMLDialogElement.prototype.showModal = function () {
      this.open = true;
    };
    HTMLDialogElement.prototype.close = function () {
      this.open = false;
    };
    window.matchMedia = (() => ({ matches: false })) as unknown as typeof window.matchMedia;
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("puts a photo once on a double tap, saying which photo it replaces", async () => {
    const { edits, answer } = setup("change");
    const card = await screen.findByRole("button", { name: /Poner la foto/ });
    await act(async () => fireEvent.click(card));
    await act(async () => fireEvent.click(card));
    expect(edits).toHaveLength(1);
    expect(edits[0]!.url).toBe("/api/projects/p1/slots/0");
    expect(edits[0]!.body).toMatchObject({ action: "set", asset: "b1", expect: "a0" });
    await act(async () => answer());
  });

  it("chooses a second photo once on a double tap", async () => {
    const { edits } = setup("pair");
    const card = await screen.findByRole("button", { name: /Poner la foto/ });
    await act(async () => fireEvent.click(card));
    await act(async () => fireEvent.click(card));
    expect(edits).toEqual([{ url: "/api/projects/p1/slots/0/pair", body: { asset: "b1" } }]);
  });
});
