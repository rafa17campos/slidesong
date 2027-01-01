import { TriangleAlert } from "lucide-react";
import { Trans, useTranslation } from "react-i18next";

import { useCoverage } from "@/api/queries";
import type { Project } from "@/api/types";

/** The candidate photos and how many are analysed on the GPU; a warning when some are not and the GPU worker is off
 *  or cannot analyse photos. */
export function Candidates({ project: p }: { project: Project }) {
  const { t } = useTranslation("photos");
  const filtered = !!(p.people?.length || p.date_from || p.date_to || p.album_id);
  const { data: c, isFetching } = useCoverage(p, filtered);
  const prep = p.prep?.state === "running" && p.prep.total ? p.prep : null;
  if (!c && !prep && isFetching)
    return (
      <section className="card-default p-5" aria-labelledby="f-pool">
        <div className="card-head" style={{ marginBottom: 8 }}>
          <h3 id="f-pool">{t("pool.title")}</h3>
        </div>
        <p className="text-small muted" style={{ margin: 0 }}>
          {t("pool.counting")}
        </p>
      </section>
    );
  if (!c?.pool && !prep) return null;
  // nothing set up to analyse them (it is optional): no progress to show and nothing to switch on
  if (c && !c.configured && c.pending === c.pool && !prep)
    return (
      <section className="card-default p-5" aria-labelledby="f-pool">
        <div className="card-head" style={{ marginBottom: 8 }}>
          <h3 id="f-pool">{t("pool.title")}</h3>
        </div>
        <div className="text-small">
          <Trans t={t} i18nKey="pool.total" count={c.pool} components={{ b: <b className="tnum" /> }} />
        </div>
        <p className="text-caption muted" style={{ margin: "8px 0 0" }}>
          {t("pool.noAnalysis")}
        </p>
      </section>
    );
  const total = prep?.total ?? c?.pool ?? 0;
  const done = prep ? (prep.done ?? 0) : Math.max(0, (c?.pool ?? 0) - (c?.pending ?? 0));
  const unset = !!c && !c.configured && c.pending > 0 && !prep; // some were analysed once
  const offline = !!c && c.configured && c.pending > 0 && !c.can_analyse && !prep;
  return (
    <section className="card-default p-5" aria-labelledby="f-pool">
      <div className="card-head" style={{ marginBottom: 8 }}>
        <h3 id="f-pool">{t("pool.title")}</h3>
      </div>
      <div className="text-small">
        <Trans t={t} i18nKey="pool.total" count={total} components={{ b: <b className="tnum" /> }} />
      </div>
      <div className="row" style={{ marginTop: 12 }}>
        <span className="text-caption muted">{t("pool.analyzed")}</span>
        <span className="spacer" />
        <span className="text-caption strong tnum">{t("pool.progress", { done, total })}</span>
      </div>
      <div className="meter" style={{ marginTop: 4 }}>
        <i style={{ width: `${total ? Math.round((done / total) * 100) : 0}%` }} />
      </div>
      {offline ? (
        <div className="callout warn" style={{ marginTop: 12 }}>
          <TriangleAlert className="ico" aria-hidden />
          <div>
            <Trans
              t={t}
              i18nKey={c!.worker ? "pool.cannot" : "pool.offline"}
              values={{ name: c!.name, n: c!.pending }}
              components={{ b: <b /> }}
            />
          </div>
        </div>
      ) : unset ? (
        <p className="text-caption muted" style={{ margin: "6px 0 0" }}>
          {t("pool.noAnalysisRest")}
        </p>
      ) : (
        <p className="text-caption muted" style={{ margin: "6px 0 0" }}>
          {t("pool.note")}
          {prep
            ? ` ${t("pool.analyzingNow")}`
            : c && c.pending > 0
              ? ` ${c.busy ? t("pool.busy", { name: c.name }) : t("pool.onSuggest")}`
              : ""}
        </p>
      )}
    </section>
  );
}
