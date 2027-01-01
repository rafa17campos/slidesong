import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Coverage, Project } from "@/api/types";

import { Candidates } from "./Candidates";

const project = { id: "p1", people: ["Ana"], jobs: {} } as unknown as Project;

function show(c: Partial<Coverage>) {
  const body = { pool: 10, pending: 4, name: "GPU", configured: true, ...c };
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () => new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } }),
    ),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <Candidates project={project} />
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("Candidates", () => {
  it("does not take a busy GPU worker for one that is off", async () => {
    show({ worker: true, busy: true, can_analyse: true });
    expect(await screen.findByText(/GPU está ocupado/)).toBeTruthy();
    expect(screen.queryByText(/GPU está apagado/)).toBeNull();
  });

  it("says that it is off, or on without the photo analysis", async () => {
    show({ worker: false, busy: false, can_analyse: false });
    expect(await screen.findByText(/GPU está apagado/)).toBeTruthy();
    show({ worker: true, busy: false, can_analyse: false });
    expect(await screen.findByText(/no tiene instalado todo el análisis/)).toBeTruthy();
  });
});
