import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { assetUrl } from "@/api/client";
import type { Project } from "@/api/types";
import { Dialog } from "@/components/ui/Dialog";
import { useToast } from "@/components/ui/Toast";
import { useUndoToast } from "@/hooks/useUndoToast";

import { useShotActions } from "./actions";

/** «Change image» in a project with its own images: one of them for this shot (it stays pinned). */
export function OwnPicker({
  project: p,
  i,
  onClose,
}: {
  project: Project;
  i: number | null;
  onClose: () => void;
}) {
  const { t } = useTranslation(["photos", "storyboard"]);
  const act = useShotActions(p.id);
  const toast = useToast();
  const undoToast = useUndoToast(p.id);
  const current = i != null ? p.slots[i]?.asset : undefined;
  const pick = (asset: string) => {
    const n = i!;
    if (asset !== current)
      act.slot.mutate(
        { i: n, change: { action: "set", asset, expect: current ?? undefined } },
        {
          onSuccess: (r) => undoToast(t("own.changed", { n: n + 1 }), r),
          onError: (e) => toast({ text: e.message, tone: "error" }),
        },
      );
    onClose();
  };
  return (
    <Dialog open={i != null} onClose={onClose} title={t("own.pickTitle", { n: (i ?? 0) + 1 })} wide>
      <div className="pick-grid">
        {(p.images ?? []).map((a, k) => (
          <button
            key={a}
            type="button"
            className={`pick ${a === current ? "own-current" : ""}`}
            aria-pressed={a === current}
            aria-label={p.assets[a]?.name ?? t("own.image", { n: k + 1 })}
            onClick={() => pick(a)}
          >
            <div className="photo frame-169" style={{ backgroundImage: `url(${assetUrl(a, "preview")})` }} />
          </button>
        ))}
      </div>
      <p className="text-small muted" style={{ margin: "12px 0 0" }}>
        <Link to={`/p/${p.id}/photos`}>{t("own.more")}</Link>
      </p>
    </Dialog>
  );
}
