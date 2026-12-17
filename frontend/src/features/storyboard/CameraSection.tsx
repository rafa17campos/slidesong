import {
  ChevronDown,
  Film,
  Image,
  Images,
  Info,
  Move,
  Pencil,
  RotateCcw,
  ScanFace,
  Sparkles,
  X,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { assetUrl } from "@/api/client";
import type { Project, Shot } from "@/api/types";
import { useToast } from "@/components/ui/Toast";
import { fmtUnit } from "@/lib/format";
import { lookName, lookLabel, lookOptions, pairFrom } from "@/lib/names";
import { moveState, type Group } from "@/lib/storyboard";

import { useShotActions } from "./actions";
import { Chooser } from "./Chooser";
import { Section } from "./Section";

const LOOK_ICON: Record<string, ReactNode> = {
  polaroid: <Image className="ico" />,
  polaroid_pair: <Images className="ico" />,
  diptych: <Images className="ico" />,
  face_to_whole: <ScanFace className="ico" />,
  whole_to_face: <ScanFace className="ico" />,
};

export function CameraSection({
  project: p,
  shot,
  i,
  group,
  onInfo,
}: {
  project: Project;
  shot: Shot;
  i: number;
  group: Group | undefined;
  onInfo: (id: string, slot: number) => void;
}) {
  const { t } = useTranslation("storyboard");
  const act = useShotActions(p.id);
  const toast = useToast();
  const fail = (e: Error) => toast({ text: e.message, tone: "error" });
  const first = shot.slots[0]!;
  const asset = p.slots[first]?.asset ?? undefined;
  const a = asset ? p.assets[asset] : undefined;
  const [pairOpen, setPairOpen] = useState(false);

  if (first !== i)
    return (
      <div className="callout">
        <Images className="ico" aria-hidden />
        <div className="grow">{t("camera.sharesWith", { n: first + 1 })}</div>
        <button
          type="button"
          className="btn sm ghost"
          onClick={() => act.look.mutate({ slot: first, kind: "single" }, { onError: fail })}
        >
          {t("camera.split")}
        </button>
      </div>
    );

  if (shot.kind === "video")
    return (
      <div className="callout">
        <Film className="ico" aria-hidden />
        <div>{t("camera.video")}</div>
      </div>
    );

  const mv = moveState(shot);
  const summary = `${lookLabel(shot)}${["polaroid", "polaroid_pair", "diptych"].includes(shot.kind) ? "" : ` · ${fmtUnit(mv.value, "percent")}`}`;
  const prints = shot.kind === "polaroid" ? [asset] : shot.kind === "polaroid_pair" ? [asset, shot.pair] : [];
  return (
    <Section
      icon={<Move className="ico ico-sm" aria-hidden />}
      title={t("camera.title")}
      summary={summary}
      open
    >
      <label className="lookbtn" style={{ position: "relative" }}>
        <span className="lic">{LOOK_ICON[shot.kind] ?? <Sparkles className="ico" />}</span>
        <span className="grow">
          <span className="text-caption muted">{t("camera.framing")}</span>
          <br />
          <span className="strong text-small">{lookLabel(shot)}</span>
        </span>
        <ChevronDown className="ico muted" aria-hidden />
        <select
          aria-label={t("camera.framingLabel")}
          value={shot.override ?? ""}
          onChange={(e) => {
            const kind = e.target.value || null;
            act.look.mutate(
              { slot: first, kind },
              {
                onError: fail,
                // a second photo was asked for but the app found none: let the user pick it
                onSuccess: (plan) => {
                  const sh = plan.shots.find((x) => x.slots[0] === first);
                  if ((kind === "diptych_other" || kind === "polaroid_pair") && !sh?.pair) setPairOpen(true);
                },
              },
            );
          }}
          style={{ position: "absolute", inset: 0, opacity: 0, cursor: "pointer" }}
        >
          <option value="">{t("camera.auto")}</option>
          {lookOptions(a, p.source === "own").map((k) => (
            <option key={k} value={k}>
              {lookName(k)}
            </option>
          ))}
          {shot.override && !lookOptions(a, p.source === "own").includes(shot.override) && (
            <option value={shot.override}>{lookName(shot.override)}</option>
          )}
        </select>
      </label>

      {shot.pair && (
        <div className="pair">
          <div className="photo" style={{ backgroundImage: `url(${assetUrl(shot.pair)})` }} />
          <div className="grow">
            <div className="strong text-small">{t("camera.secondPhoto")}</div>
            <div className="muted text-caption">
              {t("camera.pairFrom", { from: pairFrom(shot.pair_from) })}
            </div>
          </div>
          <button
            type="button"
            className="icon-btn sm bare"
            aria-label={t("camera.secondPhotoDetails")}
            onClick={() => onInfo(shot.pair!, first)}
          >
            <Info className="ico" />
          </button>
          <button type="button" className="btn sm ghost" onClick={() => setPairOpen(true)}>
            {t("camera.changeSecond")}
          </button>
          <button
            type="button"
            className="icon-btn sm bare"
            aria-label={t("camera.removeSecond")}
            onClick={() => act.look.mutate({ slot: first, kind: "single" }, { onError: fail })}
          >
            <X className="ico" />
          </button>
        </div>
      )}

      {prints.map((id, k) =>
        id ? (
          <CaptionField
            key={`${id}-${shot.captions?.[k] ?? ""}`}
            label={k ? t("camera.captionSecond") : t("camera.captionFirst")}
            value={shot.captions?.[k] ?? ""}
            auto={!!shot.caption_auto?.[k]}
            onSave={(text) => act.caption.mutate({ asset: id, text }, { onError: fail })}
          />
        ) : null,
      )}

      {!["polaroid", "polaroid_pair", "diptych"].includes(shot.kind) && (
        <MoveSlider
          key={first}
          shot={shot}
          onCommit={(factor) => act.move.mutate({ slot: first, factor }, { onError: fail })}
        />
      )}
      <Chooser
        project={p}
        i={pairOpen ? first : null}
        mode="pair"
        group={group}
        onClose={() => setPairOpen(false)}
      />
    </Section>
  );
}

function CaptionField({
  label,
  value,
  auto,
  onSave,
}: {
  label: string;
  value: string;
  auto: boolean;
  onSave: (t: string | null) => void;
}) {
  const { t } = useTranslation("storyboard");
  const [text, setText] = useState(value);
  const commit = () => text !== value && onSave(text);
  return (
    <label className="capf">
      <span className="sr-only">{label}</span>
      <Pencil className="ico muted" aria-hidden />
      <input
        className="input"
        value={text}
        maxLength={40}
        placeholder={t("camera.noText")}
        onChange={(e) => setText(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => e.key === "Enter" && (e.currentTarget as HTMLInputElement).blur()}
      />
      {auto ? (
        <span className="badge">{t("camera.autoBadge")}</span>
      ) : (
        <button
          type="button"
          className="icon-btn sm bare"
          aria-label={t("camera.backToAutoText")}
          onClick={() => onSave(null)}
        >
          <RotateCcw className="ico" />
        </button>
      )}
    </label>
  );
}

/** How long after the last arrow key the slider saves. */
export const KEY_SAVE_MS = 400;

function MoveSlider({ shot, onCommit }: { shot: Shot; onCommit: (f: number | null) => void }) {
  const { t } = useTranslation("storyboard");
  const st = moveState(shot);
  const [v, setV] = useState(st.value);
  // follow changes from outside (undo, «Set to auto») without remounting, which would lose the keyboard focus
  const [seen, setSeen] = useState(st.value);
  if (st.value !== seen) {
    setSeen(st.value);
    setV(st.value);
  }
  const pos = (x: number) => `${(Math.min(150, x) / 150) * 100}%`;
  const track = `linear-gradient(90deg, var(--color-zone-ok) 0 ${pos(st.yellow)}, var(--color-zone-warn) ${pos(st.yellow)} ${pos(st.red)}, var(--color-zone-bad) ${pos(st.red)} 100%)`;
  const zone = v > st.red ? "red" : v > st.yellow ? "yellow" : "green";
  // read the control itself: the state may not have caught up yet when the key or pointer is released
  const commit = (x: number) => x !== st.value && onCommit(x / 100);
  // keys: one save after the last press, not one per press (each a request and an undo step)
  const pending = useRef<{ timer: number; value: number } | null>(null);
  const later = (x: number) => {
    if (pending.current) clearTimeout(pending.current.timer);
    pending.current = { value: x, timer: window.setTimeout(() => now(), KEY_SAVE_MS) };
  };
  const now = (x?: number) => {
    const value = x ?? pending.current?.value;
    if (pending.current) clearTimeout(pending.current.timer);
    pending.current = null;
    if (value != null) commit(value);
  };
  // leaving the shot (or the editor) right after the keys: the last value is still saved
  const flush = useRef(now);
  useEffect(() => {
    flush.current = now;
  });
  useEffect(() => () => flush.current(), []);
  return (
    <div className="field">
      <div className="row">
        <span className="label strong text-small">{t("move.title")}</span>
        <span className="spacer" />
        {st.auto ? (
          <span className="badge">{t("move.auto")}</span>
        ) : (
          <button type="button" className="btn xs ghost" onClick={() => onCommit(null)}>
            <RotateCcw className="ico ico-sm" aria-hidden /> {t("move.auto")}
          </button>
        )}
      </div>
      <div className="mv-row">
        <input
          className="mv-range"
          type="range"
          min={0}
          max={150}
          step={5}
          value={v}
          style={{ ["--track" as string]: track }}
          aria-label={t("move.label")}
          aria-valuetext={fmtUnit(v, "percent")}
          onChange={(e) => setV(+e.target.value)}
          onPointerUp={(e) => now(+e.currentTarget.value)}
          onKeyUp={(e) => later(+e.currentTarget.value)}
          onBlur={() => now()}
        />
        <span className="mv-val">{fmtUnit(v, "percent")}</span>
      </div>
      <div className="mv-scale" style={{ position: "relative", height: 14, marginRight: 58 }}>
        <span style={{ position: "absolute", left: 0 }}>{t("move.still")}</span>
        <span style={{ position: "absolute", left: "66.6%", transform: "translateX(-50%)" }}>
          {fmtUnit(100, "percent")}
        </span>
        <span style={{ position: "absolute", right: 0 }}>{fmtUnit(150, "percent")}</span>
      </div>
      {zone === "red" ? (
        <span className="zone danger-text">
          <i style={{ background: "var(--color-danger-solid)" }} />
          {t("move.red")}
        </span>
      ) : zone === "yellow" ? (
        <span className="zone warn-text">
          <i style={{ background: "var(--color-warn-solid)" }} />
          {t("move.yellow")}
        </span>
      ) : (
        <span className="zone ok-text">
          <i style={{ background: "var(--color-ok-solid)" }} />
          {st.autoLimited && v === st.value ? t("move.autoMax") : t("move.ok")}
        </span>
      )}
    </div>
  );
}
