import { useQueryClient } from "@tanstack/react-query";
import { useMemo } from "react";
import { Trans, useTranslation } from "react-i18next";

import { coverageKey, fetchCoverage, useStartJob } from "@/api/queries";
import type { Coverage, JobKind, Plan, Project } from "@/api/types";
import type { useConfirm } from "@/components/ui/Confirm";
import { useToast } from "@/components/ui/Toast";
import type { useSettings } from "@/hooks/useSettings";
import { locale } from "@/i18n";

import type { ProjectCtx } from "./context";

type Quality = ProjectCtx["quality"];

/**
 * The project page's context: the project, its settings and the jobs it runs (each saving pending settings
 * first and asking where it matters). `starting`: a job was asked for and the server has not answered yet.
 */
export function useProjectActions({
  pid,
  project: p,
  plan,
  settings,
  ask,
  quality,
  setQuality,
  setVersionOpen,
}: {
  pid: string;
  project: Project | undefined;
  plan: Plan | undefined;
  settings: ReturnType<typeof useSettings>;
  ask: ReturnType<typeof useConfirm>[0];
  quality: Quality;
  setQuality: (q: Quality) => void;
  setVersionOpen: (open: boolean) => void;
}) {
  const { t } = useTranslation(["project", "common"]);
  const toast = useToast();
  const qc = useQueryClient();
  const start = useStartJob(pid);
  const startJob = start.mutateAsync; // stable (the mutation result is a new object each render)
  const ctx = useMemo<ProjectCtx | null>(() => {
    if (!p) return null;
    const run = async (kind: JobKind, query?: Record<string, string>) => {
      try {
        await settings.flush(); // what was just typed (title, text at the start…) must be in
        await startJob({ kind, query });
      } catch (e) {
        toast({ text: (e as Error).message, tone: "error" });
      }
    };
    return {
      project: p,
      plan,
      settings,
      busy: !!p.running,
      frozen: !!p.frozen,
      readOnly: !!p.frozen || p.running === "analyze" || p.running === "suggest",
      quality,
      setQuality,
      newVersion: () => setVersionOpen(true),
      analyze: async () => {
        if (p.slots.some((s) => s.asset)) {
          const ok = await ask({
            title: t("analyze.confirm.title"),
            body: t("analyze.confirm.body"),
            confirm: t("analyze.confirm.confirm"),
            tone: "warning",
          });
          if (!ok) return;
        }
        await run("analyze");
      },
      suggest: async () => {
        if (p.source === "own") return run("suggest"); // nothing to choose from: no questions
        if (!p.people?.length) {
          const ok = await ask({
            title: t("suggest.noPeople.title"),
            body: t("suggest.noPeople.body"),
            confirm: t("suggest.noPeople.confirm"),
          });
          if (!ok) return;
        }
        // without the GPU worker, photos not analysed yet carry no quality data and no sensitive-photo warning
        // (a busy one is no reason to ask: the suggestion waits for it, and the job bar says so)
        let cov: Coverage | null = null;
        if (!qc.getQueryData(coverageKey(p))) toast({ text: t("suggest.checking") });
        try {
          cov = await qc.fetchQuery({
            queryKey: coverageKey(p),
            queryFn: () => fetchCoverage(p.id),
            staleTime: 30_000,
          });
        } catch {
          /* not knowing is no reason to block the suggestion */
        }
        if (cov && cov.configured && cov.pending > 0 && !cov.can_analyse) {
          const ok = await ask({
            title: t("suggest.noGpu.title", { name: cov.name }),
            body: (
              <>
                <p style={{ margin: "0 0 8px" }}>
                  <Trans
                    t={t}
                    i18nKey={cov.worker ? "suggest.noGpu.cannot" : "suggest.noGpu.pending"}
                    count={cov.pending}
                    values={{
                      name: cov.name,
                      pending: cov.pending.toLocaleString(locale()),
                      pool: cov.pool.toLocaleString(locale()),
                    }}
                    components={{ b: <b /> }}
                  />
                </p>
                <p style={{ margin: 0 }}>
                  <Trans
                    t={t}
                    i18nKey={cov.worker ? "suggest.noGpu.riskCannot" : "suggest.noGpu.risk"}
                    values={{ name: cov.name }}
                    components={{ b: <b /> }}
                  />
                </p>
              </>
            ),
            confirm: t("suggest.noGpu.confirm"),
            tone: "warning",
          });
          if (!ok) return;
        }
        await run("suggest");
      },
      render: (quality) => run("render", { quality }),
      exportZip: () => run("export"),
    };
  }, [p, plan, settings, startJob, toast, ask, qc, quality, setQuality, setVersionOpen, t]);
  return { ctx, starting: start.isPending };
}
