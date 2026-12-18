import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { useEffect } from "react";
import { MemoryRouter, useLocation, useNavigate } from "react-router";

import type { Plan, Project, Slot } from "@/api/types";

import { StoryboardStep } from "./StoryboardStep";

// the tiles are under test, not what opens from them
vi.mock("./ShotEditor", () => ({ ShotEditor: () => <div className="editor" /> }));
vi.mock("./Chooser", () => ({ Chooser: () => null }));
vi.mock("./OwnPicker", () => ({ OwnPicker: () => null }));
vi.mock("./PhotoSheet", () => ({ PhotoSheet: () => null }));
vi.mock("./SnippetDialog", () => ({ SnippetDialog: () => null }));
// a tile redraws its frame: count the frames drawn
const drawn: number[] = [];
vi.mock("./ShotFrame", () => ({
  ShotFrame: ({ frame, children }: { frame: { asset?: string | null }; children?: React.ReactNode }) => {
    drawn.push(1);
    return <div data-asset={frame.asset ?? ""}>{children}</div>;
  },
}));

const slot = (i: number, extra: Partial<Slot> = {}): Slot => ({
  start: i * 4,
  end: i * 4 + 4,
  lyric: `line ${i}`,
  asset: `a${i}`,
  ...extra,
});

const project = (over: Partial<Project> = {}): Project => ({
  id: "p1",
  title: "t",
  created: "",
  song: null,
  lines: [],
  slots: [slot(0), slot(1, { asset: null }), slot(2), slot(3)],
  assets: Object.fromEntries(
    [0, 2, 3].map((i) => [`a${i}`, { id: `a${i}`, date: "2024-05-01" }]),
  ) as Project["assets"],
  excluded: [],
  renders: [],
  jobs: {},
  running: null,
  cancelling: false,
  server_now: "2026-01-01T00:00:00Z",
  ...over,
});

const plan: Plan = {
  shots: [0, 1, 2, 3].map((i) => ({ slots: [i], kind: "in", start: i * 4, end: i * 4 + 4 })),
  boundaries: [],
};

let where = { search: "", state: null as unknown };
let back: () => void = () => {};
function Probe() {
  const loc = useLocation();
  const navigate = useNavigate();
  useEffect(() => {
    where = { search: loc.search, state: loc.state };
    back = () => navigate(-1);
  });
  return null;
}

function setup(url: string, { wide = false } = {}) {
  window.matchMedia = ((q: string) => ({
    matches: q.includes("min-width") ? wide : false,
    addEventListener() {},
    removeEventListener() {},
  })) as unknown as typeof window.matchMedia;
  const qc = new QueryClient();
  const ui = (p: Project) => (
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[url]}>
        <StoryboardStep project={p} plan={plan} />
        <Probe />
      </MemoryRouter>
    </QueryClientProvider>
  );
  const view = render(ui(project()));
  return { ...view, rerender: (p: Project) => view.rerender(ui(p)) };
}

const tile = (i: number) => document.querySelector<HTMLElement>(`.tile[data-i="${i}"]`)!;

describe("StoryboardStep", () => {
  beforeAll(() => {
    Element.prototype.scrollIntoView = () => {}; // jsdom has none (opening a shot scrolls to its tile)
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    drawn.length = 0;
  });

  it("does not redraw the tiles when a poll brings the same shots", () => {
    const { rerender } = setup("/");
    expect(drawn.length).toBe(4);
    drawn.length = 0;
    // a poll during a job: every object new, only the job's progress changed
    rerender({ ...structuredClone(project()), running: "render", server_now: "2026-01-01T00:00:02Z" });
    expect(drawn.length).toBe(0);
    // one shot changed: only its tile is redrawn
    const changed = structuredClone(project());
    changed.slots[2]!.locked = true;
    rerender(changed);
    expect(drawn.length).toBe(1);
  });

  it("?review=1 opens the first warning, and on phones back returns to the shots", () => {
    setup("/?review=1");
    expect(where.search).toBe("?shot=2");
    expect(where.state).toEqual({ sheet: true });
    expect(document.querySelector(".sheet[aria-modal]")).not.toBeNull();
    act(() => back());
    expect(where.search).toBe(""); // «review» was replaced, not left behind
    expect(document.querySelector(".sheet")).toBeNull();
  });

  it("?review=1 on a wide screen opens the warning in place", () => {
    setup("/?review=1", { wide: true });
    expect(where.search).toBe("?shot=2");
    expect(where.state).toBeNull();
  });

  it("swaps once on a double tap, saying which photos it saw", async () => {
    const bodies: unknown[] = [];
    let answer: (r: Response) => void = () => {};
    vi.stubGlobal(
      "fetch",
      vi.fn((_url: string, init: RequestInit) => {
        bodies.push(JSON.parse(String(init.body)));
        return new Promise<Response>((resolve) => (answer = resolve));
      }),
    );
    setup("/?swap=1");
    expect(tile(0).className).toContain("xsrc");
    await act(async () => fireEvent.click(tile(2)));
    await act(async () => fireEvent.click(tile(2)));
    expect(bodies).toEqual([{ a: 0, b: 2, expect: { a: "a0", b: "a2" } }]);
    await act(async () =>
      answer(new Response(JSON.stringify({}), { headers: { "content-type": "application/json" } })),
    );
    expect(where.search).toBe("?shot=3"); // the swap is over: on the shot the photo went to
  });

  it("tapping the same shot again cancels the swap", () => {
    vi.stubGlobal("fetch", vi.fn());
    setup("/?swap=2");
    fireEvent.click(tile(1));
    expect(where.search).toBe("");
    expect(fetch).not.toHaveBeenCalled();
  });
});
