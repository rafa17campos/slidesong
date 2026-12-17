import { Film } from "lucide-react";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import { assetUrl } from "@/api/client";
import { Pic } from "@/components/ui/Pic";
import type { Project } from "@/api/types";

import { useSensitiveAsk } from "./useSensitiveAsk";
import { useBurst } from "./actions";

/** The photo in the shot now and the other photos of that moment (the most frequent fix). */
export function BurstNow({
  project: p,
  i,
  onPick,
}: {
  project: Project;
  i: number;
  onPick: (id: string) => void;
}) {
  const { t } = useTranslation("chooser");
  const s = p.slots[i]!;
  const known = (s.burst?.length ?? 0) > 1;
  const { data } = useBurst(p.id, i, s.asset, known);
  const strip = useRef<HTMLDivElement>(null);
  const [allowed, question] = useSensitiveAsk();
  useEffect(() => {
    const el = strip.current?.querySelector<HTMLElement>(".b.cur");
    if (el && strip.current)
      strip.current.scrollLeft = el.offsetLeft - strip.current.clientWidth / 2 + el.clientWidth / 2;
  }, [data, s.asset]);
  if (!s.asset) return null;
  return (
    <div className="now">
      <div className="curbox">
        <div className="photo frame-43 cur">
          <Pic src={assetUrl(s.asset)} />
        </div>
        <div className="cap">{t("burst.now")}</div>
      </div>
      {known && data && data.length > 1 ? (
        <div style={{ minWidth: 0 }}>
          <div className="row" style={{ marginBottom: 6 }}>
            <Film className="ico ico-sm muted" aria-hidden />
            <span className="strong text-small">{t("burst.title", { count: data.length })}</span>
            <span className="muted text-caption hide-mobile">{t("burst.hint")}</span>
          </div>
          <div className="strip" ref={strip}>
            {data.map((b, k) => {
              const cur = b.id === s.asset;
              const q = b.sensitive ? "⚠️" : b.why.find((w) => /^(😑|💨|〰️)/.test(w))?.slice(0, 2);
              return (
                <button
                  key={b.id}
                  type="button"
                  className={`b ${cur ? "cur" : ""}`}
                  aria-label={[
                    t("burst.photo", { n: k + 1 }),
                    ...(cur ? [t("burst.isSet")] : []),
                    ...(b.best ? [t("burst.isBest")] : []),
                    ...(b.sensitive ? [b.sensitive] : []),
                  ].join(", ")}
                  onClick={() => !cur && void allowed(b.sensitive).then((yes) => yes && onPick(b.id))}
                  title={[b.sensitive, ...b.why].filter(Boolean).join(" · ")}
                >
                  <div className="photo frame-43">
                    <Pic src={assetUrl(b.id)} />
                  </div>
                  {cur ? (
                    <span className="tag">{t("burst.set")}</span>
                  ) : b.best ? (
                    <span className="tag best">{t("burst.best")}</span>
                  ) : null}
                  {q && <span className="q">{q}</span>}
                </button>
              );
            })}
          </div>
        </div>
      ) : (
        <div />
      )}
      {question}
    </div>
  );
}
