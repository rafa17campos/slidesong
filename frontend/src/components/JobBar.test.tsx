import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import type { Job, Project } from "@/api/types";

import { JobBar } from "./JobBar";

const NOW = "2026-06-01T12:00:00Z";

function show(job: Partial<Job>) {
  const project = {
    id: "p1",
    running: null,
    server_now: NOW,
    jobs: { suggest: { state: "done", progress: 1, error: null, where: null, started: NOW, ...job } },
  } as unknown as Project;
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <JobBar project={project} />
    </QueryClientProvider>,
  );
}

beforeEach(() => localStorage.clear());

describe("JobBar", () => {
  it("shows everything to know about a job that ended well, until it is closed", () => {
    show({ warnings: ["Faltan fotos", "Sin la letra"] });
    const notes = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(notes.map((n) => n.textContent)).toEqual(["Faltan fotos", "Sin la letra"]);
    expect(screen.getByRole("status")).toHaveTextContent("Faltan fotos Sin la letra");
    fireEvent.click(screen.getByRole("button"));
    expect(screen.queryByRole("list")).toBeNull();
  });

  it("shows nothing when there is nothing to know", () => {
    show({ warnings: [] });
    expect(screen.queryByRole("list")).toBeNull();
    expect(screen.getByRole("status")).toBeEmptyDOMElement();
  });
});
