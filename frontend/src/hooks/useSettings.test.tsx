import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";

import { keys } from "@/api/queries";
import type { Project } from "@/api/types";

import { sameValue, useSettings } from "./useSettings";

function setup() {
  const qc = new QueryClient();
  qc.setQueryData(keys.project("p1"), { id: "p1", title: "Viejo", running: null } as unknown as Project);
  const bodies: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, init: RequestInit) => {
      const body = JSON.parse(String(init.body));
      bodies.push(body);
      return new Response(JSON.stringify({ id: "p1", title: "Viejo", running: null, ...body }), {
        headers: { "content-type": "application/json" },
      });
    }),
  );
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
  const hook = renderHook(() => useSettings("p1"), { wrapper });
  return { qc, bodies, hook };
}

/** Like `setup`, but every request waits until `answer` settles the oldest one. */
function held() {
  const s = setup();
  const waiting: ((r: Response) => void)[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((_url: string, init: RequestInit) => {
      s.bodies.push(JSON.parse(String(init.body)));
      return new Promise<Response>((resolve) => waiting.push(resolve));
    }),
  );
  const answer = (status: number, saved: object = {}) =>
    waiting.shift()!(
      new Response(JSON.stringify({ id: "p1", title: "Viejo", running: null, ...saved }), {
        status,
        headers: { "content-type": "application/json" },
      }),
    );
  return { ...s, answer };
}

describe("useSettings", () => {
  afterEach(() => {
    cleanup(); // unmounting saves what is pending: it must still see the stubbed fetch
    vi.unstubAllGlobals();
  });

  it("shows a change at once and saves typed text in one request on flush", async () => {
    vi.useFakeTimers();
    const { qc, bodies, hook } = setup();
    act(() => {
      hook.result.current.set({ title: "N" }, { debounce: true });
      hook.result.current.set({ title: "Nuevo" }, { debounce: true });
      hook.result.current.set({ title_overlay: "Hola" }, { debounce: true });
    });
    expect(qc.getQueryData<Project>(keys.project("p1"))?.title).toBe("Nuevo");
    expect(bodies).toEqual([]);
    await act(() => hook.result.current.flush());
    expect(bodies).toEqual([{ title: "Nuevo", title_overlay: "Hola" }]);
    vi.useRealTimers();
  });

  it("keeps typed text on top of a refetch that arrives before it is saved", () => {
    vi.useFakeTimers();
    const { qc, hook } = setup();
    act(() => hook.result.current.set({ title: "Escribiendo" }, { debounce: true }));
    act(() => {
      qc.setQueryData(keys.project("p1"), {
        id: "p1",
        title: "Viejo",
        running: "render",
      } as unknown as Project);
    });
    expect(qc.getQueryData<Project>(keys.project("p1"))?.title).toBe("Escribiendo");
    vi.useRealTimers();
  });

  it("sets a list (people) without looping on the cache's copy of it", () => {
    vi.useFakeTimers();
    const { qc, hook } = setup();
    act(() => qc.setQueryData<Project>(keys.project("p1"), (old) => ({ ...old!, people: ["Ana"] })));
    act(() => hook.result.current.set({ people: ["Ana", "Luis"] }, { debounce: true }));
    expect(qc.getQueryData<Project>(keys.project("p1"))?.people).toEqual(["Ana", "Luis"]);
    vi.useRealTimers();
  });

  it("keeps an object (tuning) whose keys come back in another order without looping", () => {
    vi.useFakeTimers();
    const { qc, hook } = setup();
    act(() => qc.setQueryData<Project>(keys.project("p1"), (old) => ({ ...old!, tuning: { b: 2, a: 1 } })));
    act(() => hook.result.current.set({ tuning: { a: 1, b: 2 } }, { debounce: true }));
    expect(qc.getQueryData<Project>(keys.project("p1"))?.tuning).toEqual({ a: 1, b: 2 });
    vi.useRealTimers();
  });

  it("compares values deeply, whatever the order of the keys", () => {
    expect(sameValue({ a: 1, b: [1, { c: 2 }] }, { b: [1, { c: 2 }], a: 1 })).toBe(true);
    expect(sameValue(["a", "b"], ["b", "a"])).toBe(false);
    expect(sameValue({ a: 1 }, { a: 1, b: undefined })).toBe(false);
    expect(sameValue([], {})).toBe(false);
    expect(sameValue(null, {})).toBe(false);
  });

  it("is the same object from render to render while nothing changes (memoized contexts rely on it)", () => {
    const { hook } = setup();
    const first = hook.result.current;
    hook.rerender();
    expect(hook.result.current).toBe(first);
  });

  it("saves non-text changes immediately", async () => {
    const { bodies, hook } = setup();
    await act(async () => {
      hook.result.current.set({ pace: "fast" });
      await hook.result.current.flush();
    });
    expect(bodies).toEqual([{ pace: "fast" }]);
  });

  it("keeps a change made while an earlier one is being saved, and sends them in order", async () => {
    const { qc, hook, bodies, answer } = held();
    await act(async () => hook.result.current.set({ people: ["Ana"] }));
    await act(async () => hook.result.current.set({ title: "Segundo" }));
    expect(bodies).toEqual([{ people: ["Ana"] }]); // one request at a time
    await act(async () => answer(200, { people: ["Ana"] }));
    // the first answer is the stored project, without the second change yet
    expect(qc.getQueryData<Project>(keys.project("p1"))?.title).toBe("Segundo");
    expect(bodies).toEqual([{ people: ["Ana"] }, { title: "Segundo" }]);
    await act(async () => answer(200, { title: "Segundo" }));
    expect(qc.getQueryData<Project>(keys.project("p1"))?.title).toBe("Segundo");
  });

  it("does not let a refetch undo what is in the request that is out", async () => {
    const { qc, hook, answer } = held();
    await act(async () => hook.result.current.set({ title: "Enviando" }));
    act(() => {
      qc.setQueryData(keys.project("p1"), { id: "p1", title: "Viejo" } as unknown as Project);
    });
    expect(qc.getQueryData<Project>(keys.project("p1"))?.title).toBe("Enviando");
    await act(async () => answer(200, { title: "Enviando" }));
  });

  it("does not bring an older value back when its save fails after a newer one was typed", async () => {
    const { qc, hook, bodies, answer } = held();
    await act(async () => hook.result.current.set({ title: "Antiguo" }));
    await act(async () => hook.result.current.set({ title: "Nuevo" }));
    await act(async () => answer(500));
    expect(bodies).toEqual([{ title: "Antiguo" }, { title: "Nuevo" }]);
    await act(async () => answer(200, { title: "Nuevo" }));
    expect(qc.getQueryData<Project>(keys.project("p1"))?.title).toBe("Nuevo");
  });

  it("sends again on flush what a failing save left, and fails if it still cannot", async () => {
    const { hook, bodies, answer } = held();
    await act(async () => hook.result.current.set({ title: "Texto" }));
    let done: Promise<string> = Promise.resolve("");
    act(() => {
      done = hook.result.current.flush().then(
        () => "saved",
        () => "failed",
      );
    });
    await act(async () => answer(500));
    await act(async () => answer(500));
    expect(await done).toBe("failed");
    expect(bodies).toEqual([{ title: "Texto" }, { title: "Texto" }]);
    act(() => {
      done = hook.result.current.flush().then(
        () => "saved",
        () => "failed",
      );
    });
    await act(async () => {}); // the request goes out
    await act(async () => answer(200, { title: "Texto" }));
    expect(await done).toBe("saved");
  });

  it("fails a flush asked while a change that gets refused was being saved", async () => {
    const { hook, bodies, answer } = held();
    await act(async () => hook.result.current.set({ title: "Demasiado largo" }));
    let done: Promise<string> = Promise.resolve("");
    act(() => {
      done = hook.result.current.flush().then(
        () => "saved",
        () => "failed",
      );
    });
    await act(async () => answer(422));
    expect(await done).toBe("failed");
    expect(bodies).toHaveLength(1); // a refused change is dropped, not sent again
    await act(() => hook.result.current.flush()); // nothing left: a later action goes ahead
  });

  it("keeps typed text that could not be saved when the app goes to the background", async () => {
    const { hook, bodies, answer } = held();
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    act(() => hook.result.current.set({ lyrics: "letra" }, { debounce: true }));
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    await act(async () => answer(500));
    hidden.mockRestore();
    act(() => void hook.result.current.flush().catch(() => {}));
    await act(async () => {});
    expect(bodies).toEqual([{ lyrics: "letra" }, { lyrics: "letra" }]);
    await act(async () => answer(200, { lyrics: "letra" }));
  });

  it("does not leave typed text waiting behind a request when the app goes to the background", async () => {
    const { hook, bodies, answer } = held();
    await act(async () => hook.result.current.set({ pace: "fast" }));
    act(() => hook.result.current.set({ lyrics: "letra" }, { debounce: true }));
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
    });
    hidden.mockRestore();
    // sent at once, without waiting for the first answer, with what that request carries too
    expect(bodies).toEqual([{ pace: "fast" }, { pace: "fast", lyrics: "letra" }]);
    await act(async () => answer(200, { pace: "fast" }));
    await act(async () => answer(200, { pace: "fast", lyrics: "letra" }));
    await act(async () => answer(200, { pace: "fast", lyrics: "letra" })); // the queued save, as usual
  });

  it("has nothing left to retry after a refused change", async () => {
    const { hook, answer } = held();
    await act(async () => hook.result.current.set({ title: "x".repeat(200) }));
    await act(async () => answer(422));
    expect(hook.result.current.error).toBeTruthy(); // said once, as a toast
    expect(hook.result.current.unsaved).toBe(false); // and no «not saved · retry» after it
  });

  it("keeps a failed change as unsaved, to retry", async () => {
    const { hook, answer } = held();
    await act(async () => hook.result.current.set({ title: "Nuevo" }));
    await act(async () => answer(500));
    expect(hook.result.current.unsaved).toBe(true);
  });

  it("says so when a change made just before leaving the project cannot be saved", async () => {
    const lost: string[] = [];
    const qc = new QueryClient();
    qc.setQueryData(keys.project("p1"), { id: "p1", title: "Viejo" } as unknown as Project);
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("offline");
      }),
    );
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>
    );
    const hook = renderHook(() => useSettings("p1", { onLeftUnsaved: (e) => lost.push(e) }), { wrapper });
    act(() => hook.result.current.set({ title: "Escrito al salir" }, { debounce: true }));
    hook.unmount();
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    expect(lost).toHaveLength(1);
  });

  it("says nothing when the project was deleted meanwhile", async () => {
    const lost: string[] = [];
    const qc = new QueryClient();
    qc.setQueryData(keys.project("p1"), { id: "p1", title: "Viejo" } as unknown as Project);
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail: "Project not found" }), { status: 404 })),
    );
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>
    );
    const hook = renderHook(() => useSettings("p1", { onLeftUnsaved: (e) => lost.push(e) }), { wrapper });
    act(() => hook.result.current.set({ title: "Escrito" }, { debounce: true }));
    hook.unmount();
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    expect(lost).toEqual([]);
  });
});
