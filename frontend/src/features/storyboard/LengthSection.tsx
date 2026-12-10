import { Minus, Plus, Scissors, Timer } from "lucide-react";
import { useTranslation } from "react-i18next";

import type { Project } from "@/api/types";
import { useToast } from "@/components/ui/Toast";
import { useUndoToast } from "@/hooks/useUndoToast";
import { runEnd } from "@/lib/storyboard";

import { useShotActions } from "./actions";
import { Section } from "./Section";

const MIN = 1; // seconds a shot keeps at least (the server says so too)

/** How long the shot lasts: the cut to the next one moves a beat at a time, or the shot is cut in two.
 *  `i` is the shot's first slot (not one joined with the one before). */
export function LengthSection({ project: p, i, mobile }: { project: Project; i: number; mobile: boolean }) {
  const { t, i18n } = useTranslation("storyboard");
  const act = useShotActions(p.id);
  const toast = useToast();
  const undoToast = useUndoToast(p.id);
  const last = runEnd(p, i);
  const len = p.slots[last]!.end - p.slots[i]!.start;
  const isLast = last >= p.slots.length - 1;
  const a = p.slots[i]!.asset ? p.assets[p.slots[i]!.asset!] : undefined;
  const clip = a?.video && a.duration ? a.duration : null;
  const busy = act.cut.isPending || act.split.isPending;
  const fail = (e: Error) => toast({ text: e.message, tone: "error" });
  const secs = new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 1, minimumFractionDigits: 1 });
  const cut = (beats: number) => !busy && act.cut.mutate({ i, beats }, { onError: fail });
  const split = () =>
    !busy &&
    act.split.mutate(i, {
      onError: fail,
      onSuccess: (r) => undoToast(t("toasts.cutInTwo", { n: i + 1 }), r),
    });
  const summary =
    t("length.seconds", { s: secs.format(len) }) + (p.slots[last]!.cut ? ` · ${t("length.byHand")}` : "");
  return (
    <Section
      icon={<Timer className="ico ico-sm" aria-hidden />}
      title={t("length.title")}
      summary={summary}
      open={!mobile}
    >
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <button
          type="button"
          className="icon-btn"
          aria-label={t("length.shorter")}
          title={t("length.shorterTitle")}
          onClick={() => cut(-1)}
          disabled={isLast || busy || len < MIN + 0.2}
        >
          <Minus className="ico" />
        </button>
        <span className="tnum" style={{ minWidth: "4.5em", textAlign: "center" }} aria-live="polite">
          {t("length.seconds", { s: secs.format(len) })}
        </span>
        <button
          type="button"
          className="icon-btn"
          aria-label={t("length.longer")}
          title={t("length.longerTitle")}
          onClick={() => cut(1)}
          disabled={isLast || busy || (clip != null && len >= clip - 0.2)}
        >
          <Plus className="ico" />
        </button>
        <span className="spacer" />
        {last === i && (
          <button
            type="button"
            className="btn sm ghost"
            title={t("length.cutInTwoTitle")}
            onClick={split}
            disabled={busy || len < 2 * MIN}
          >
            <Scissors className="ico ico-sm" aria-hidden /> {t("length.cutInTwo")}
          </button>
        )}
      </div>
      <div className="muted text-small">
        {isLast
          ? t("length.lastShot")
          : clip != null
            ? t("length.video", { s: secs.format(clip) })
            : t("length.hint")}
      </div>
    </Section>
  );
}
