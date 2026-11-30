import { ArrowRight, Repeat2, TriangleAlert, ZoomIn } from "lucide-react";
import { useTranslation } from "react-i18next";

import { type Warning } from "@/lib/storyboard";

export function WarningCallout({
  w,
  onChange,
  onGoto,
  onAuto,
  readOnly,
}: {
  w: Warning;
  onChange: () => void;
  onGoto: (i: number) => void;
  onAuto: () => void;
  readOnly?: boolean;
}) {
  const { t } = useTranslation(["storyboard", "terms"]);
  if (w.reviewed)
    return (
      <div className="callout">
        {w.kind === "repeat" ? (
          <Repeat2 className="ico" aria-hidden />
        ) : (
          <TriangleAlert className="ico" aria-hidden />
        )}
        <div>
          {w.text}. <span className="muted">{t("callout.reviewed")}</span>
        </div>
        {w.kind === "repeat" && (
          <button type="button" className="btn sm ghost" onClick={() => onGoto(w.other)}>
            {t("callout.goto", { n: w.other + 1 })} <ArrowRight className="ico ico-sm" aria-hidden />
          </button>
        )}
      </div>
    );
  if (w.kind === "repeat")
    return (
      <div className="callout warn">
        <Repeat2 className="ico" aria-hidden />
        <div>
          <b>{w.text}</b>
        </div>
        <button type="button" className="btn sm ghost" onClick={() => onGoto(w.other)}>
          {t("callout.goto", { n: w.other + 1 })} <ArrowRight className="ico ico-sm" aria-hidden />
        </button>
      </div>
    );
  if (w.kind === "pixelate")
    return (
      <div className="callout danger">
        <ZoomIn className="ico" aria-hidden />
        <div>
          <b>{t("terms:warnings.pixelate")}.</b>
          <br />
          <span className="muted">{t("callout.pixelateHint")}</span>
        </div>
        {!readOnly && (
          <button type="button" className="btn sm danger" onClick={onAuto}>
            {t("callout.setAuto")}
          </button>
        )}
      </div>
    );
  return (
    <div className="callout warn">
      <TriangleAlert className="ico" aria-hidden />
      <div>
        <b>{w.text}.</b>
        {w.kind === "sensitive" && (
          <>
            <br />
            <span className="muted">{t("callout.sensitiveHint")}</span>
          </>
        )}
      </div>
      {!readOnly && (
        <button type="button" className="btn sm warning" onClick={onChange}>
          {w.kind === "empty" ? t("callout.addPhoto") : t("callout.change")}
        </button>
      )}
    </div>
  );
}
