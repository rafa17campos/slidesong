import {
  ArrowLeftRight,
  Ban,
  Calendar,
  Captions,
  ChevronLeft,
  ChevronRight,
  ClipboardPaste,
  Ellipsis,
  Images,
  Info,
  Link2,
  Lock,
  Pin,
  Play,
  Redo2,
  Undo2,
  Unlink,
  X,
} from "lucide-react";
import { useRef, useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { useHistoryStep } from "@/api/queries";
import { useOneAtATime } from "@/hooks/useOneAtATime";
import { useUndoToast } from "@/hooks/useUndoToast";
import { photoDate } from "@/lib/format";
import { blocksEdits } from "@/lib/jobs";
import type { Plan, Project, Shot } from "@/api/types";
import { Dialog } from "@/components/ui/Dialog";
import { useToast } from "@/components/ui/Toast";
import { isPortrait, isQualityWarning, SECTION_COLOR, sectionName } from "@/lib/names";
import { fmtTime, frameData, joinedHead, shownAsset, type Group, type Warning } from "@/lib/storyboard";
import { immichIdFrom, useShotActions, type SlotChange } from "./actions";
import { ShotFrame } from "./ShotFrame";

import { BurstStrip } from "./BurstStrip";
import { CameraSection } from "./CameraSection";
import { LengthSection } from "./LengthSection";
import { TransitionSection } from "./TransitionSection";
import { WarningCallout } from "./WarningCallout";

export interface EditorProps {
  project: Project;
  plan: Plan | undefined;
  i: number;
  shot: Shot | undefined;
  group: Group | undefined;
  warnings: Warning[];
  mobile: boolean;
  onStep: (d: -1 | 1) => void;
  onClose?: () => void;
  onGoto: (i: number) => void;
  onExchange: (i: number) => void;
  onChange: (i: number) => void; // open "Cambiar foto"
  onSnippet: (i: number) => void; // play ~6 s of the shot with its music
  onInfo: (id: string, slot: number) => void; // «Photo details»
  /** blocked project: look, play and read, but no edits */
  readOnly?: boolean;
  /** «Warning 2 of 4» while walking the warnings */
  counter?: string | null;
  hasPrev?: boolean;
  hasNext?: boolean;
}

const fmtDate = (d: string | undefined) => photoDate(d, { day: "numeric", month: "long", year: "numeric" });

export function ShotEditor(props: EditorProps) {
  const {
    project: p,
    plan,
    i,
    shot,
    group,
    warnings,
    mobile,
    onStep,
    onClose,
    onGoto,
    onExchange,
    onChange,
    onSnippet,
    onInfo,
    readOnly = false,
    counter = null,
    hasPrev = i > 0,
    hasNext = i < p.slots.length - 1,
  } = props;
  const { t } = useTranslation(["storyboard", "common"]);
  const s = p.slots[i]!;
  const own = p.source === "own";
  const a = s.asset ? p.assets[s.asset] : undefined;
  const act = useShotActions(p.id);
  const toast = useToast();
  const [more, setMore] = useState(false);
  const first = shot?.slots[0] ?? i;

  const fail = (e: Error) => toast({ text: e.message, tone: "error" });
  const undoToast = useUndoToast(p.id);
  const swipe = useRef<{ x: number; y: number } | null>(null);
  const history = useHistoryStep(p.id);
  // one at a time, and saying which photo it is about: a double tap must not also take out the replacement
  const busy = act.slot.isPending;
  const once = useOneAtATime();
  const change = (c: SlotChange, done?: string) =>
    !busy &&
    once((settled) =>
      act.slot.mutate(
        { i, change: { ...c, expect: s.asset ?? undefined } },
        { onError: fail, onSuccess: (r) => done && undoToast(done, r), onSettled: settled },
      ),
    );

  const pin = () => change({ action: s.locked ? "unlock" : "lock" });
  // «Join with the previous one»: this shot shows the photo before it for longer; «Split» undoes it from here
  const joinedTo = s.join ? joinedHead(p, i) : null;
  const before = i > 0 ? joinedHead(p, i - 1) : null;
  const canJoin = before != null && !!p.slots[before]?.asset;
  const joinBusy = act.join.isPending || busy;
  const join = (on: boolean) =>
    !joinBusy &&
    act.join.mutate(
      { i, on },
      {
        onError: fail,
        onSuccess: (r) => undoToast(t(on ? "toasts.joined" : "toasts.split", { n: i + 1 }), r),
      },
    );
  const joinButton = before != null && (
    <button
      type="button"
      className="btn ghost"
      title={canJoin ? t("editor.joinTitle") : t("editor.joinNoPhoto")}
      onClick={() => join(true)}
      disabled={!canJoin || joinBusy}
    >
      <Link2 className="ico" aria-hidden /> {t("editor.join")}
    </button>
  );
  const reject = () => change({ action: "reject" }, t("toasts.rejected", { n: i + 1 }));
  const pickBurst = (id: string) =>
    change({ action: "set", asset: id, source: "burst" }, t("toasts.burst", { n: i + 1 }));
  const paste = async () => {
    try {
      const id = immichIdFrom(await navigator.clipboard.readText());
      if (!id) return toast({ text: t("toasts.noLink"), tone: "error" });
      change({ action: "set", asset: id, source: "immich" }, t("toasts.immich", { n: i + 1 }));
    } catch {
      toast({ text: t("toasts.noClipboard"), tone: "error" });
    }
  };

  const sec = group?.section;
  const total = p.slots.length;
  const lines = s.line_idx ?? [];
  const subsOn = lines.length > 0 && lines.every((k) => p.lines[k]?.sub);
  const instrumental = !s.lyric || s.lyric === "♪";
  const why = s.asset ? (s.why?.[s.asset] ?? []) : [];

  const head = (
    <div className="insp-head">
      {mobile && (
        <button
          type="button"
          className="icon-btn bare"
          aria-label={t("common:actions.close")}
          onClick={onClose}
        >
          <X className="ico" />
        </button>
      )}
      <h2 tabIndex={-1}>
        {counter && (
          <span className="warn-text" style={{ fontWeight: 600 }}>
            {counter} ·{" "}
          </span>
        )}
        <Trans
          t={t}
          i18nKey="shot.heading"
          values={{ n: i + 1, total }}
          components={{ m: <span className="muted" style={{ fontWeight: 500 }} /> }}
        />
      </h2>
      <span className="muted text-small tnum">
        {fmtTime(s.start)}–{fmtTime(s.end)}
      </span>
      {sec && !counter && (
        <span className="sec-pill hide-mobile" style={{ ["--c" as string]: SECTION_COLOR[sec.kind] }}>
          {sectionName(sec)}
        </span>
      )}
      <span className="spacer" />
      <button
        type="button"
        className="icon-btn"
        aria-label={t("shot.prev")}
        onClick={() => onStep(-1)}
        disabled={!hasPrev}
      >
        <ChevronLeft className="ico" />
      </button>
      <button
        type="button"
        className="icon-btn"
        aria-label={t("shot.next")}
        onClick={() => onStep(1)}
        disabled={!hasNext}
      >
        <ChevronRight className="ico" />
      </button>
    </div>
  );

  const body = (
    <>
      <div
        // phones: swipe the photo sideways to go to the previous / next shot
        style={mobile ? { touchAction: "pan-y" } : undefined}
        onPointerDown={mobile ? (e) => (swipe.current = { x: e.clientX, y: e.clientY }) : undefined}
        onPointerUp={
          mobile
            ? (e) => {
                const from = swipe.current;
                swipe.current = null;
                if (!from) return;
                const dx = e.clientX - from.x;
                const dy = e.clientY - from.y;
                if (Math.abs(dx) > 60 && Math.abs(dy) < 50) {
                  if (dx < 0 && hasNext) onStep(1);
                  if (dx > 0 && hasPrev) onStep(-1);
                }
              }
            : undefined
        }
        onPointerCancel={() => (swipe.current = null)}
      >
        <ShotFrame frame={frameData(p, shot, i)} big className="insp-media" />
      </div>
      <div className="media-bar">
        <button
          type="button"
          className="btn sm"
          onClick={() => onSnippet(i)}
          disabled={!shownAsset(p, i) || !!p.running}
        >
          <Play className="ico ico-sm" aria-hidden /> {t("editor.play")}
        </button>
        <span className="spacer" />
        {s.asset && !own && (
          <button type="button" className="btn sm ghost" onClick={() => onInfo(s.asset!, i)}>
            <Info className="ico ico-sm" aria-hidden /> {t("editor.photoDetails")}
          </button>
        )}
      </div>

      <div className="lyric">
        {instrumental ? (
          <q style={{ quotes: "none" }} className="muted">
            {t("editor.instrumental")}
          </q>
        ) : (
          <>
            <q>
              {s.lyric_cont && <span className="cont">{t("editor.lineContinues")}</span>}
              {s.lyric}
            </q>
            {p.subtitles === "some" && lines.length > 0 && (
              <label className="subtoggle">
                <Captions className="ico ico-sm" aria-hidden />
                {t("editor.subtitle")}
                <button
                  type="button"
                  className="switch"
                  role="switch"
                  aria-checked={subsOn}
                  aria-label={t("editor.subtitleHere")}
                  disabled={readOnly}
                  onClick={() => act.subs.mutate({ i, on: !subsOn }, { onError: fail })}
                />
              </label>
            )}
          </>
        )}
      </div>

      {warnings.map((w, k) => (
        <WarningCallout
          key={k}
          w={w}
          onChange={() => onChange(i)}
          onGoto={onGoto}
          onAuto={() => act.move.mutate({ slot: first, factor: null }, { onError: fail })}
          readOnly={readOnly}
        />
      ))}

      {joinedTo != null && (
        <div className="callout">
          <Link2 className="ico" aria-hidden />
          <div className="grow">{t("editor.joined", { n: joinedTo + 1 })}</div>
          <button type="button" className="btn sm ghost" onClick={() => onGoto(joinedTo)}>
            {t("callout.goto", { n: joinedTo + 1 })}
          </button>
          {!readOnly && !mobile && (
            <button
              type="button"
              className="btn sm"
              title={t("editor.splitTitle")}
              onClick={() => join(false)}
              disabled={joinBusy}
            >
              <Unlink className="ico ico-sm" aria-hidden /> {t("editor.split")}
            </button>
          )}
        </div>
      )}

      {!mobile && !readOnly && joinedTo == null && (
        <div className="acts">
          <button type="button" className="btn soft-primary main" onClick={() => onChange(i)}>
            <Images className="ico" aria-hidden /> {own ? t("editor.changeImage") : t("editor.changePhoto")}
          </button>
          <button
            type="button"
            className={`icon-btn ${s.locked ? "on" : ""}`}
            aria-pressed={!!s.locked}
            aria-label={s.locked ? t("editor.unpinPhoto") : t("editor.pinPhoto")}
            title={s.locked ? t("editor.pinnedTitle") : t("editor.pinTitle")}
            onClick={pin}
            disabled={!s.asset || busy}
          >
            <Pin className="ico" />
          </button>
          <button
            type="button"
            className="icon-btn"
            aria-label={t("editor.swap")}
            title={t("editor.swap")}
            onClick={() => onExchange(i)}
            disabled={!s.asset || busy}
          >
            <ArrowLeftRight className="ico" />
          </button>
          {!own && (
            <>
              <button
                type="button"
                className="icon-btn"
                aria-label={t("editor.paste")}
                title={t("editor.paste")}
                onClick={paste}
              >
                <ClipboardPaste className="ico" />
              </button>
              <button
                type="button"
                className="btn danger"
                title={t("editor.rejectTitle")}
                onClick={reject}
                disabled={!s.asset || busy}
              >
                <Ban className="ico" aria-hidden /> {t("editor.reject")}
              </button>
            </>
          )}
          {joinButton}
        </div>
      )}

      {why.length > 0 && (
        <div className="blk">
          <h3>{t("editor.whyTitle")}</h3>
          <div className="why">
            {why.map((w) => (
              <span key={w} className={`chip sm ${isQualityWarning(w) ? "warn" : ""}`}>
                {w}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* a disabled fieldset turns every control inside off at once */}
      <fieldset className="ro stack" disabled={readOnly} style={{ gap: 16 }}>
        <BurstStrip project={p} i={i} onPick={pickBurst} />
        {shot && joinedTo == null && (
          <CameraSection project={p} shot={shot} i={i} group={group} onInfo={onInfo} />
        )}
        {joinedTo == null && <LengthSection project={p} i={i} mobile={mobile} />}
        <TransitionSection project={p} plan={plan} shot={shot} i={i} mobile={mobile} />
      </fieldset>

      {a && !own && (
        <div className="meta-foot">
          <Calendar className="ico ico-sm" aria-hidden /> {fmtDate(a.date)}
          <span className="spacer" />
          <span className="text-caption">
            {a.video
              ? t("editor.metaVideo", { s: Math.round(a.duration ?? 0) })
              : isPortrait(a)
                ? t("editor.metaPortrait")
                : t("editor.metaLandscape")}
          </span>
        </div>
      )}
    </>
  );

  if (!mobile)
    return (
      <>
        {head}
        <div className="insp-body">{body}</div>
      </>
    );
  return (
    <>
      {head}
      <div className="scroll">
        <div className="insp-body">{body}</div>
      </div>
      {readOnly && (
        // the page's frozen / job bar is under the sheet: say why the buttons are gone
        <div className="sheet-bar ro-note" role="note">
          <Lock className="ico ico-sm" aria-hidden />
          {p.frozen
            ? t("editor.readOnlyFrozen")
            : p.running === "analyze"
              ? t("editor.readOnlyAnalyze")
              : t("editor.readOnlySuggest")}
        </div>
      )}
      {!readOnly && joinedTo != null && (
        <div className="sheet-bar">
          <button type="button" className="btn" onClick={() => join(false)} disabled={joinBusy}>
            <Unlink className="ico" aria-hidden />
            {t("editor.split")}
          </button>
          <button type="button" className="btn" onClick={() => setMore(true)}>
            <Ellipsis className="ico" aria-hidden />
            {t("editor.more")}
          </button>
        </div>
      )}
      {!readOnly && joinedTo == null && (
        <div className="sheet-bar">
          <button type="button" className="btn soft-primary" onClick={() => onChange(i)}>
            <Images className="ico" aria-hidden />
            {t("editor.change")}
          </button>
          {!own && (
            <button type="button" className="btn danger" onClick={reject} disabled={!s.asset || busy}>
              <Ban className="ico" aria-hidden />
              {t("editor.reject")}
            </button>
          )}
          <button
            type="button"
            className={`btn ${s.locked ? "selected" : ""}`}
            aria-pressed={!!s.locked}
            onClick={pin}
            disabled={!s.asset || busy}
          >
            <Pin className="ico" aria-hidden />
            {s.locked ? t("editor.pinned") : t("editor.pin")}
          </button>
          <button type="button" className="btn" onClick={() => setMore(true)}>
            <Ellipsis className="ico" aria-hidden />
            {t("editor.more")}
          </button>
        </div>
      )}
      <Dialog open={more} onClose={() => setMore(false)} title={t("shot.title", { n: i + 1 })}>
        <div className="menu" style={{ padding: 0 }}>
          <button
            type="button"
            disabled={!p.history?.undo || blocksEdits(p)}
            onClick={() => {
              setMore(false);
              history.mutate("undo", {
                onSuccess: (r) => toast({ text: t("toasts.undone", { what: r.undone }) }),
                onError: fail,
              });
            }}
          >
            <Undo2 className="ico" />{" "}
            {p.history?.undo ? t("editor.undo", { what: p.history.undo }) : t("editor.nothingToUndo")}
          </button>
          <button
            type="button"
            disabled={!p.history?.redo || blocksEdits(p)}
            onClick={() => {
              setMore(false);
              history.mutate("redo", {
                onSuccess: (r) => toast({ text: t("toasts.redone", { what: r.redone }) }),
                onError: fail,
              });
            }}
          >
            <Redo2 className="ico" />{" "}
            {p.history?.redo ? t("editor.redo", { what: p.history.redo }) : t("editor.nothingToRedo")}
          </button>
          <hr />
          {joinedTo == null && before != null && (
            <button
              type="button"
              onClick={() => (setMore(false), join(true))}
              disabled={!canJoin || joinBusy}
            >
              <Link2 className="ico" /> {canJoin ? t("editor.join") : t("editor.joinNoPhoto")}
            </button>
          )}
          <button type="button" onClick={() => (setMore(false), onExchange(i))} disabled={!s.asset || busy}>
            <ArrowLeftRight className="ico" /> {t("editor.swap")}
          </button>
          {!own && (
            <button type="button" onClick={() => (setMore(false), void paste())}>
              <ClipboardPaste className="ico" /> {t("editor.paste")}
            </button>
          )}
        </div>
      </Dialog>
    </>
  );
}
