import { useQueryClient } from "@tanstack/react-query";
import { Ban } from "lucide-react";
import { useTranslation } from "react-i18next";

import { api, assetUrl } from "@/api/client";
import { applyProject } from "@/api/queries";
import type { Project } from "@/api/types";
import { useToast } from "@/components/ui/Toast";

export function Excluded({ project: p, frozen }: { project: Project; frozen: boolean }) {
  const { t } = useTranslation("photos");
  const qc = useQueryClient();
  const toast = useToast();
  if (!p.excluded.length) return null;
  const back = async (asset: string) => {
    try {
      const fd = new FormData();
      fd.append("asset", asset);
      const r = await api.post<Project>(`/api/projects/${p.id}/unexclude`, fd);
      applyProject(qc, p.id, r);
      toast({ text: t("excluded.restored") });
    } catch (e) {
      toast({ text: (e as Error).message, tone: "error" });
    }
  };
  return (
    <section className="card-default p-5" aria-labelledby="f-out">
      <div className="card-head" style={{ marginBottom: 8 }}>
        <Ban className="ico ico-sm" aria-hidden />
        <h3 id="f-out">{t("excluded.title")}</h3>
        <span className="badge">{p.excluded.length}</span>
      </div>
      <div className="tray">
        {p.excluded.map((a) => (
          <button
            key={a}
            type="button"
            aria-label={t("excluded.restore")}
            title={t("excluded.restoreShort")}
            style={{ backgroundImage: `url(${assetUrl(a)})` }}
            disabled={frozen}
            onClick={() => void back(a)}
          />
        ))}
      </div>
      <p className="text-caption muted" style={{ margin: "8px 0 0" }}>
        {t("excluded.hint")}
      </p>
    </section>
  );
}
