import { Film, Info, Star, TriangleAlert } from "lucide-react";
import { useId, useRef } from "react";
import { useTranslation } from "react-i18next";

import { assetUrl } from "@/api/client";
import { Pic } from "@/components/ui/Pic";
import type { Candidate } from "@/api/types";
import { photoDate } from "@/lib/format";
import { isQualityWarning } from "@/lib/names";

const fmtDay = (d?: string | null) => photoDate(d, { day: "numeric", month: "short", year: "2-digit" });

export function PickCard({
  x,
  usedIn,
  video,
  confirming,
  onPut,
  onCancel,
  onInfo,
}: {
  x: Candidate;
  usedIn: number | undefined;
  video?: boolean;
  confirming: boolean;
  onPut: () => void;
  onCancel: () => void;
  onInfo?: () => void;
}) {
  const { t } = useTranslation("chooser");
  const why = x.why ?? [];
  const card = useRef<HTMLButtonElement>(null);
  const asks = useId();
  const cancel = () => {
    onCancel();
    card.current?.focus();
  };
  return (
    // Esc closes the question from wherever the focus is in the card, not the whole chooser
    <div
      style={{ position: "relative" }}
      onKeyDown={(e) => {
        if (!confirming || e.key !== "Escape") return;
        e.preventDefault();
        e.stopPropagation();
        cancel();
      }}
    >
      <button
        ref={card}
        type="button"
        className="pick"
        aria-disabled={confirming || undefined}
        tabIndex={confirming ? -1 : undefined}
        aria-label={
          x.sensitive
            ? t("card.putWarned", { date: fmtDay(x.date), warning: x.sensitive })
            : t("card.put", { date: fmtDay(x.date) })
        }
        // while its question is open the card behind it does nothing: only «Yes» places the photo
        onClick={() => !confirming && onPut()}
      >
        <div className="photo frame-43">
          <Pic src={assetUrl(x.id)} />
          <span className="d">{fmtDay(x.date)}</span>
          <span className="fls">
            {x.sensitive && (
              <span className="fl warn" title={x.sensitive}>
                <TriangleAlert className="ico" aria-hidden />
              </span>
            )}
            {video && (
              <span className="fl">
                <Film className="ico" aria-hidden />
              </span>
            )}
            {x.fav && (
              <span className="fl star" title={t("card.favorite")}>
                <Star className="ico" aria-hidden />
              </span>
            )}
          </span>
          {usedIn != null && <span className="used ptag">{t("card.usedIn", { n: usedIn + 1 })}</span>}
          <span className="put btn sm primary">{t("card.use")}</span>
        </div>
        {why.length > 0 && (
          <div className="why">
            {why.slice(0, 2).map((w) => (
              <span key={w} className={`chip sm ${isQualityWarning(w) ? "warn" : ""}`}>
                {w}
              </span>
            ))}
            {why.length > 2 && (
              <span className="chip sm" title={why.slice(2).join(" · ")}>
                +{why.length - 2}
              </span>
            )}
          </div>
        )}
      </button>
      {onInfo && (
        <button
          type="button"
          className="icon-btn overlay sm"
          onClick={onInfo}
          aria-label={t("card.detailsOf", { date: fmtDay(x.date) })}
          title={t("card.details")}
          style={{ position: "absolute", right: 6, top: "calc(75% - 38px)", zIndex: 3 }}
        >
          <Info className="ico ico-sm" />
        </button>
      )}
      {confirming && (
        <div
          className="confirm"
          role="alertdialog"
          aria-label={t("card.confirm.label")}
          aria-describedby={`${asks}why ${asks}ask`}
        >
          <b id={`${asks}why`}>
            <TriangleAlert className="ico ico-sm" aria-hidden />{" "}
            {t("card.confirm.warning", { warning: x.sensitive })}
          </b>
          <span id={`${asks}ask`}>{t("card.confirm.ask")}</span>
          <div className="row">
            <button type="button" className="btn sm light" onClick={onPut}>
              {t("card.confirm.yes")}
            </button>
            {/* the safe answer has the focus: a second Enter must not place the photo */}
            <button type="button" className="btn sm clear" onClick={cancel} autoFocus>
              {t("card.confirm.no")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
