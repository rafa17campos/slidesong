import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";

import { keys, planKey, readsImmich, retryWhenImmichBack, useProject } from "./queries";
import type { Project } from "./types";

const view = (over: Partial<Project>) => ({ id: "p1", slots: [], running: null, edit_rev: 1, ...over });

/** The project as the server answers it now: change `now` and refetch. */
function setup(first: Partial<Project>) {
  let now = view(first);
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(now), { headers: { "content-type": "application/json" } })),
  );
  const qc = new QueryClient();
  qc.setQueryData(planKey("p1"), { shots: [], boundaries: [] });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
  const hook = renderHook(() => useProject("p1"), { wrapper });
  const serve = async (over: Partial<Project>) => {
    now = view(over);
    await act(() => hook.result.current.refetch());
    await waitFor(() => expect(hook.result.current.data).toMatchObject(over));
  };
  const planStale = () => !!qc.getQueryState(planKey("p1"))?.isInvalidated;
  return { qc, hook, serve, planStale };
}

describe("useProject", () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it("marks the plan stale when a job ends", async () => {
    const { hook, serve, planStale } = setup({ running: "suggest" });
    await waitFor(() => expect(hook.result.current.data?.running).toBe("suggest"));
    await serve({ running: "suggest" });
    expect(planStale()).toBe(false);
    await serve({ running: null });
    expect(planStale()).toBe(true);
  });

  it("marks the plan stale when the project was edited (also elsewhere), not on a plain refetch", async () => {
    const { hook, serve, planStale, qc } = setup({ edit_rev: 1 });
    await waitFor(() => expect(hook.result.current.data?.edit_rev).toBe(1));
    await serve({ edit_rev: 1 });
    expect(planStale()).toBe(false);
    await serve({ edit_rev: 2 });
    expect(planStale()).toBe(true);
    expect(qc.getQueryData<Project>(keys.project("p1"))?.edit_rev).toBe(2);
  });
});

describe("readsImmich", () => {
  it("asks again what reads Immich, not what makes something", () => {
    expect(readsImmich(keys.project("p1"))).toBe(true);
    expect(readsImmich(keys.people)).toBe(true);
    expect(readsImmich(["choose-options", "p1", 3])).toBe(true);
    expect(readsImmich(["snippet", "p1", 3, 0])).toBe(false); // a video cut by ffmpeg
    expect(readsImmich(["choose-alts", "p1", 3, []])).toBe(false); // a ranking POST
    expect(readsImmich(["config"])).toBe(false);
  });
});

describe("retryWhenImmichBack", () => {
  const q = (queryKey: readonly unknown[], status: string) => ({ queryKey, state: { status } });
  it("asks again what reads Immich, and what failed, not a snippet that worked", () => {
    expect(retryWhenImmichBack(q(keys.people, "success"))).toBe(true);
    expect(retryWhenImmichBack(q(["choose-alts", "p1", 3, []], "error"))).toBe(true); // the ranking reads Immich
    expect(retryWhenImmichBack(q(["snippet", "p1", 3, 0], "error"))).toBe(true);
    expect(retryWhenImmichBack(q(["snippet", "p1", 3, 0], "success"))).toBe(false);
    expect(retryWhenImmichBack(q(["choose-alts", "p1", 3, []], "success"))).toBe(false);
  });
});
