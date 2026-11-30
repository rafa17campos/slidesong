import { Shuffle } from "lucide-react";
import { useTranslation } from "react-i18next";

import type { Boundary, Plan, Project, Shot } from "@/api/types";
import { useToast } from "@/components/ui/Toast";
import { transitionName, transitions } from "@/lib/names";

import { useShotActions } from "./actions";
import { Section } from "./Section";

export function TransitionSection({
  project: p,
  plan,
  shot,
  i,
  mobile,
}: {
  project: Project;
  plan: Plan | undefined;
  shot: Shot | undefined;
  i: number;
  mobile: boolean;
}) {
  const { t } = useTranslation(["storyboard", "terms"]);
  const act = useShotActions(p.id);
  const toast = useToast();
  const last = shot ? shot.slots.at(-1)! : i;
  if (last >= p.slots.length - 1) return null;
  if (p.slots[i + 1]?.join && i !== last)
    return <div className="muted text-small">{t("transition.joinedNext")}</div>;
  const inner = plan?.inner?.find((b) => b.after_slot === i);
  if (inner?.kind === "diptych" || (shot && shot.slots.length > 1 && i !== last))
    return <div className="muted text-small">{t("transition.diptychNext")}</div>;
  const b: Boundary | undefined = plan?.boundaries.find((x) => x.after_slot === last);
  if (!b) return null;
  const name = transitionName(b.kind);
  const beats =
    b.kind !== "cut" && b.kind !== "flash" && b.beats
      ? ` · ${t("transition.beats", { count: b.beats })}`
      : "";
  return (
    <Section
      icon={<Shuffle className="ico ico-sm" aria-hidden />}
      title={t("transition.title", { n: last + 2 })}
      summary={b.override ? name : t("terms:auto", { name })}
      open={!mobile}
    >
      <select
        className="select"
        aria-label={t("transition.label")}
        value={b.override ? b.kind : ""}
        onChange={(e) =>
          act.transition.mutate(
            { after: last, kind: e.target.value || null },
            { onError: (er) => toast({ text: er.message, tone: "error" }) },
          )
        }
      >
        <option value="">{t("terms:auto", { name: transitionName(b.auto ?? b.kind) })}</option>
        {transitions().map(([k, n]) => (
          <option key={k} value={k}>
            {n}
          </option>
        ))}
      </select>
      <div className="muted text-small">
        {name}
        {beats}
        {b.reason ? ` · ${b.reason}` : ""}
      </div>
    </Section>
  );
}
