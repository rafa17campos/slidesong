import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";

import { planKey } from "@/api/queries";
import type { Plan, Project, Shot } from "@/api/types";

import { createPendingEdits, PendingEditsCtx } from "@/hooks/usePendingEdits";

import { CameraSection, KEY_SAVE_MS } from "./CameraSection";

vi.mock("./Chooser", () => ({ Chooser: () => null }));

const project = {
  id: "p1",
  slots: [{ start: 0, end: 4, lyric: "", asset: "a0" }],
  assets: { a0: { id: "a0", date: "2024-05-01", aspect: 1.5 } },
  source: "immich",
} as unknown as Project;
const shot: Shot = { slots: [0], kind: "in", start: 0, end: 4 };
/** Lets the requests that were started reach fetch (a mutation calls it a few promises later). */
const settle = () =>
  act(async () => {
    for (let k = 0; k < 10; k++) await Promise.resolve();
  });
const planWith = (move: number): Plan => ({ shots: [{ ...shot, move }], boundaries: [] });

/** Each request waits until `answer(k, move)` answers the k-th one with a plan at that move. */
function setup() {
  const qc = new QueryClient();
  const edits = createPendingEdits();
  const sent: unknown[] = [];
  const answers: ((r: Response) => void)[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init: RequestInit) => {
      if (!url.endsWith("/move")) return Promise.resolve(new Response("{}"));
      sent.push(JSON.parse(String(init.body)));
      return new Promise<Response>((resolve) => answers.push(resolve));
    }),
  );
  const view = render(
    <QueryClientProvider client={qc}>
      <PendingEditsCtx.Provider value={edits}>
        <CameraSection project={project} shot={shot} i={0} group={undefined} onInfo={() => {}} />
      </PendingEditsCtx.Provider>
    </QueryClientProvider>,
  );
  const answer = (k: number, move: number) =>
    act(async () =>
      answers[k]!(
        new Response(JSON.stringify(planWith(move)), { headers: { "content-type": "application/json" } }),
      ),
    );
  return { qc, edits, sent, answer, view, slider: screen.getByRole("slider") };
}

describe("MoveSlider", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("saves once after the last arrow key, not once per press", async () => {
    vi.useFakeTimers();
    const { sent, slider } = setup();
    for (const v of [95, 90, 85, 80, 75]) {
      fireEvent.change(slider, { target: { value: String(v) } });
      fireEvent.keyUp(slider, { key: "ArrowLeft" });
      act(() => void vi.advanceTimersByTime(KEY_SAVE_MS / 2));
    }
    expect(sent).toEqual([]);
    await settle();
    expect(sent).toEqual([]);
    act(() => void vi.advanceTimersByTime(KEY_SAVE_MS));
    await settle();
    expect(sent).toEqual([{ factor: 0.75 }]);
  });

  it("saves the keys' value at once when it loses the focus or the shot closes", async () => {
    vi.useFakeTimers();
    const { sent, slider, view } = setup();
    fireEvent.change(slider, { target: { value: "120" } });
    fireEvent.keyUp(slider, { key: "ArrowRight" });
    fireEvent.blur(slider);
    await settle();
    expect(sent).toEqual([{ factor: 1.2 }]);
    fireEvent.change(slider, { target: { value: "125" } });
    fireEvent.keyUp(slider, { key: "ArrowRight" });
    view.unmount();
    await settle();
    expect(sent).toEqual([{ factor: 1.2 }, { factor: 1.25 }]);
  });

  it("undo right after the keys waits for their value to be saved first", async () => {
    vi.useFakeTimers();
    const { edits, sent, slider, answer } = setup();
    fireEvent.change(slider, { target: { value: "80" } });
    fireEvent.keyUp(slider, { key: "ArrowLeft" });
    // Ctrl+Z: the keydown sends the value at once; its keyup does not wait again
    fireEvent.keyDown(slider, { key: "Control", ctrlKey: true });
    fireEvent.keyUp(slider, { key: "z", ctrlKey: true });
    fireEvent.keyUp(slider, { key: "Control" });
    await settle();
    expect(sent).toEqual([{ factor: 0.8 }]);
    let flushed = false;
    void edits.flush().then(() => (flushed = true));
    await settle();
    expect(flushed).toBe(false); // the undo waits for the answer
    await answer(0, 0.8);
    await settle();
    expect(flushed).toBe(true);
    act(() => void vi.advanceTimersByTime(KEY_SAVE_MS * 2));
    await settle();
    expect(sent).toEqual([{ factor: 0.8 }]); // nothing re-armed
  });

  it("undo from elsewhere (the menu) sends what the keys held back", async () => {
    vi.useFakeTimers();
    const { edits, sent, slider, answer } = setup();
    fireEvent.change(slider, { target: { value: "110" } });
    fireEvent.keyUp(slider, { key: "ArrowRight" });
    let flushed = false;
    void edits.flush().then(() => (flushed = true));
    await settle();
    expect(sent).toEqual([{ factor: 1.1 }]);
    await answer(0, 1.1);
    await settle();
    expect(flushed).toBe(true);
  });

  it("keeps the newest plan when an older answer comes last", async () => {
    const { qc, sent, slider, answer } = setup();
    fireEvent.change(slider, { target: { value: "120" } });
    fireEvent.pointerUp(slider);
    fireEvent.change(slider, { target: { value: "60" } });
    fireEvent.pointerUp(slider);
    await settle();
    expect(sent).toEqual([{ factor: 1.2 }, { factor: 0.6 }]);
    await answer(1, 0.6);
    await answer(0, 1.2);
    expect(qc.getQueryData<Plan>(planKey("p1"))?.shots[0]?.move).toBe(0.6);
  });
});
