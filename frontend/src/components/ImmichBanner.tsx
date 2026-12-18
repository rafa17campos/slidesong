import { useQueryClient } from "@tanstack/react-query";
import { TriangleAlert } from "lucide-react";
import { useEffect, useRef, type CSSProperties } from "react";
import { useTranslation } from "react-i18next";

import { retryWhenImmichBack, useImmich } from "@/api/queries";

/** Says why nothing from Immich shows (down, wrong address or key) instead of leaving the page quietly empty. */
export function ImmichBanner({ style }: { style?: CSSProperties }) {
  const { t } = useTranslation("common");
  const qc = useQueryClient();
  const problem = useImmich().data?.problem;
  const before = useRef(problem);
  useEffect(() => {
    // it is back: what reads Immich is asked again, and what failed meanwhile
    if (before.current && !problem) void qc.invalidateQueries({ predicate: retryWhenImmichBack });
    before.current = problem;
  }, [problem, qc]);
  if (!problem) return null;
  return (
    <div className="callout danger" role="alert" style={style}>
      <TriangleAlert className="ico" aria-hidden />
      <div>
        <b>{t("immich.title")}</b> {t(`immich.${problem}`)}
      </div>
    </div>
  );
}
