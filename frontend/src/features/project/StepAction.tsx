import { ArrowRight, Clapperboard, Play, Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { jobLabel } from "@/lib/jobs";
import type { Step } from "@/lib/steps";

import { useProjectCtx } from "./context";

/** The header's main button for the step: analyse, suggest, preview, make the final video (or go on). */
export function StepAction({ step, starting }: { step: Step; starting: boolean }) {
  const { t } = useTranslation(["project", "common"]);
  const ctx = useProjectCtx();
  const { project: p, quality } = ctx;
  const pid = p.id;
  const navigate = useNavigate();
  const photos = p.slots.filter((s) => s.asset).length;
  const dis = !!p.running || starting;
  const waitMsg = p.running ? t("action.wait", { job: jobLabel(p.running) }) : t("action.moment");
  switch (step) {
    case "song":
      return p.slots.length || p.frozen ? (
        <button type="button" className="btn soft-primary" onClick={() => navigate(`/p/${pid}/photos`)}>
          <span className="hide-mobile">{t("action.nextPhotos")}</span>
          <span className="only-mobile">{t("common:steps.photos")}</span>
          <ArrowRight className="ico" aria-hidden />
        </button>
      ) : p.song ? (
        <button
          type="button"
          className="btn primary"
          disabled={dis}
          title={dis ? waitMsg : undefined}
          onClick={() => void ctx.analyze()}
        >
          <Sparkles className="ico" aria-hidden />
          <span className="hide-mobile">{t("action.analyze")}</span>
          <span className="only-mobile">{t("action.analyzeShort")}</span>
        </button>
      ) : null;
    case "photos":
      return p.slots.length && !p.frozen && (p.source !== "own" || p.images?.length) ? (
        <button
          type="button"
          className="btn primary"
          disabled={dis}
          title={dis ? waitMsg : undefined}
          onClick={() => void ctx.suggest()}
        >
          <Sparkles className="ico" aria-hidden />
          <span className="hide-mobile">
            {p.source === "own"
              ? t("action.spread")
              : photos
                ? t("action.suggestAgain")
                : t("action.suggest")}
          </span>
          <span className="only-mobile">
            {p.source === "own" ? t("action.spreadShort") : t("action.suggestShort")}
          </span>
        </button>
      ) : null;
    case "storyboard":
      return photos ? (
        <button
          type="button"
          className="btn primary"
          disabled={dis}
          title={dis ? waitMsg : undefined}
          onClick={() => void ctx.render("preview")}
        >
          <Play className="ico" aria-hidden />
          <span className="hide-mobile">{t("action.preview")}</span>
          <span className="only-mobile">{t("action.previewShort")}</span>
        </button>
      ) : null;
    case "video":
      return photos ? (
        <button
          type="button"
          className="btn primary"
          disabled={dis}
          title={dis ? waitMsg : undefined}
          onClick={() => void ctx.render(quality)}
        >
          <Clapperboard className="ico" aria-hidden />
          <span className="hide-mobile">{t("action.final")}</span>
          <span className="only-mobile">{t("action.finalShort")}</span>
        </button>
      ) : null;
  }
}
