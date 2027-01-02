import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Coverage, Project } from "@/api/types";

import { useProjectActions } from "./useProjectActions";

type Options = Parameters<typeof useProjectActions>[0];
type Question = { title: string; body: ReactNode };

/** «Suggest» with a coverage answer: what was asked first (and answered `yes`), and the jobs started. */
async function suggest(c: Partial<Coverage>, yes = true) {
  const started: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "POST") started.push(url);
      const body = { pool: 10, pending: 4, name: "GPU", configured: true, ...c };
      return new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });
    }),
  );
  const asked: Question[] = [];
  const ask = vi.fn(async (q: Question) => {
    asked.push(q);
    return yes;
  });
  const qc = new QueryClient();
  const { result } = renderHook(
    () =>
      useProjectActions({
        pid: "p1",
        project: { id: "p1", people: ["Ana"], slots: [], jobs: {} } as unknown as Project,
        plan: undefined,
        settings: { flush: async () => {} } as unknown as Options["settings"],
        ask: ask as unknown as Options["ask"],
        quality: "1080" as Options["quality"],
        setQuality: () => {},
        setVersionOpen: () => {},
      }),
    {
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={qc}>{children}</QueryClientProvider>
      ),
    },
  );
  await act(async () => {
    await result.current.ctx!.suggest();
  });
  const text = asked.map((q) => render(<>{q.body}</>).container.textContent).join(" ");
  return { asked, text, started };
}

afterEach(() => vi.unstubAllGlobals());

describe("suggesting with photos not analysed yet", () => {
  it("asks first when the worker is on but cannot analyse photos", async () => {
    const { asked, text, started } = await suggest({ worker: true, busy: false, can_analyse: false });
    expect(asked).toHaveLength(1);
    expect(text).toMatch(/GPU está encendido, pero no tiene instalado todo el análisis/);
    expect(text).not.toMatch(/apagado|Si enciendes/);
    expect(started).toHaveLength(1);
  });

  it("asks first when it is off, and «no» suggests nothing", async () => {
    const { asked, text, started } = await suggest({ worker: false, busy: false, can_analyse: false }, false);
    expect(asked).toHaveLength(1);
    expect(text).toMatch(/GPU está apagado/);
    expect(started).toEqual([]);
  });

  it("asks nothing when it is only busy: the suggestion waits for it", async () => {
    const { asked, started } = await suggest({ worker: true, busy: true, can_analyse: true });
    expect(asked).toEqual([]);
    expect(started).toHaveLength(1);
  });
});
