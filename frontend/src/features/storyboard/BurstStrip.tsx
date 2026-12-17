import { Film } from "lucide-react";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import { assetUrl } from "@/api/client";
import { Pic } from "@/components/ui/Pic";
import type { Project } from "@/api/types";
import { useSensitiveAsk } from "@/features/storyboard/useSensitiveAsk";

import { useBurst } from "./actions";

export function BurstStrip({
  project: p,
  i,
  onPick,
}: {
  project: Project;
  i: number;
  onPick: (id: string) => void;
}) {
  const { t } = useTranslation("storyboard");
  const s = p.slots[i]!;
  const known = (s.burst?.length ?? 0) > 1;
  const { data } = useBurst(p.id, i, s.asset, known);
  const strip = useRef<HTMLDivElement>(null);
  const [allowed, question] = useSensitiveAsk();
  useEffect(() => {
    // the photo in use may be far along the strip: bring it into view
    const el = strip.current?.querySelector<HTMLElement>(".b.cur");
    if (el && strip.current)
      strip.current.scrollLeft = el.offsetLeft - strip.current.clientWidth / 2 + el.clientWidth / 2;
  }, [data, s.asset]);
  if (!known || !data || data.length < 2) return null;
  return (
    <div className="blk">
      <h3>
        <Film className="ico ico-sm" aria-hidden /> {t("burst.title", { count: data.length })}
      </h3>
      <div className="burst" ref={strip}>
        {data.map((b, k) => {
          const cur = b.id === s.asset;
          const q = b.sensitive ? "⚠️" : b.why.find((w) => /^(😑|💨|〰️)/.test(w))?.slice(0, 2);
          return (
            <button
              key={b.id}
              type="button"
              className={`b ${cur ? "cur" : ""}`}
              aria-label={[
                t(
                  cur
                    ? b.best
                      ? "burst.photoInUseBest"
                      : "burst.photoInUse"
                    : b.best
                      ? "burst.photoBest"
                      : "burst.photo",
                  { n: k + 1 },
                ),
                b.sensitive,
              ]
                .filter(Boolean)
                .join(", ")}
              aria-pressed={cur}
              onClick={() => !cur && void allowed(b.sensitive).then((yes) => yes && onPick(b.id))}
              title={[b.sensitive, ...b.why].filter(Boolean).join(" · ")}
            >
              <div className="photo frame-43">
                <Pic src={assetUrl(b.id)} />
              </div>
              {cur ? (
                <span className="tag">{t("burst.inUse")}</span>
              ) : b.best ? (
                <span className="tag best">{t("burst.best")}</span>
              ) : null}
              {q && <span className="q">{q}</span>}
            </button>
          );
        })}
      </div>
      {question}
    </div>
  );
}
