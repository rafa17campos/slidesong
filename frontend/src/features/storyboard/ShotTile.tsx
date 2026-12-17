import { Captions, Check, Columns2, Film, Link2, Pin, Repeat2, TriangleAlert, ZoomIn } from "lucide-react";
import { memo } from "react";
import { useTranslation } from "react-i18next";

import { fmtUnit, photoDate } from "@/lib/format";
import { fmtTime, type TileData } from "@/lib/storyboard";

import { ShotFrame } from "./ShotFrame";

/**
 * A shot in the storyboard. Memoized on plain data (see tileData and keepSame) and a stable onPick: a poll
 * during a job that leaves the shot as it was does not redraw it.
 */
export const ShotTile = memo(function ShotTile({
  tile: x,
  current,
  xsrc,
  onPick,
}: {
  tile: TileData;
  current: boolean;
  xsrc: boolean;
  onPick: (i: number) => void;
}) {
  const { t } = useTranslation(["storyboard", "terms"]);
  const { i, warnings, joinedTo, sharesWith } = x;
  const date = photoDate(x.date, { day: "numeric", month: "short", year: "2-digit" });
  const instrumental = !x.lyric || x.lyric === "♪";
  const todo = warnings.filter((w) => !w.reviewed);
  const reviewed = warnings.filter((w) => w.reviewed);
  const flag = (kinds: string[]) => {
    const ws = warnings.filter((w) => kinds.includes(w.kind));
    return ws.length ? { w: ws[0]!, done: ws.every((w) => w.reviewed) } : null;
  };
  const sens = flag(["sensitive", "empty"]);
  const rep = flag(["repeat"]);
  const label = [
    t("tile.shot", { n: i + 1, time: fmtTime(x.start) }),
    date && t("tile.photoDate", { date }),
    // what the badges only show (their titles are not there on touch screens, nor for screen readers)
    todo.length && t("tile.warnings", { list: todo.map((w) => w.text).join("; ") }),
    reviewed.length && t("tile.reviewedWarnings", { list: reviewed.map((w) => w.text).join("; ") }),
    x.locked && t("tile.pinned"),
    joinedTo != null && t("tile.joined", { n: joinedTo + 1 }),
    !x.hasAsset && joinedTo == null && t("tile.noPhoto"),
  ]
    .filter(Boolean)
    .join(", ");
  return (
    <button
      type="button"
      className={`tile ${xsrc ? "xsrc" : ""} ${joinedTo != null ? "joined" : ""}`}
      data-i={i}
      aria-current={current}
      aria-label={label}
      onClick={() => onPick(i)}
    >
      <ShotFrame frame={x.frame} className="thumb">
        <span className="num">{i + 1}</span>
        <span className="flags">
          {sens && (
            <span
              className={`fl ${sens.done ? "rev" : "warn"}`}
              title={sens.done ? t("tile.reviewed", { text: sens.w.text }) : sens.w.text}
            >
              <TriangleAlert className="ico" aria-hidden />
              {sens.done && <Check className="ico" aria-hidden />}
            </span>
          )}
          {rep && (
            <span
              className={`fl ${rep.done ? "rev" : "warn"}`}
              title={rep.done ? t("tile.reviewed", { text: rep.w.text }) : rep.w.text}
            >
              <Repeat2 className="ico" aria-hidden />
              {rep.done && <Check className="ico" aria-hidden />}
            </span>
          )}
          {warnings.some((w) => w.kind === "pixelate") && (
            <span className="fl bad" title={t("terms:warnings.pixelate")}>
              <ZoomIn className="ico" aria-hidden />
            </span>
          )}
          {x.video != null && (
            <span className="fl">
              <Film className="ico" aria-hidden />
              {fmtUnit(Math.round(x.video), "seconds")}
            </span>
          )}
          {x.locked && (
            <span className="fl pin" title={t("tile.pinnedTitle")}>
              <Pin className="ico" aria-hidden />
            </span>
          )}
          {joinedTo != null && (
            <span className="fl" title={t("tile.joined", { n: joinedTo + 1 })}>
              <Link2 className="ico" aria-hidden />
              {joinedTo + 1}
            </span>
          )}
          {sharesWith != null && (
            <span className="fl" title={t("tile.sharesWith", { n: sharesWith + 1 })}>
              <Columns2 className="ico" aria-hidden />
              {sharesWith + 1}
            </span>
          )}
        </span>
        {date && <span className="dt">{date}</span>}
        <span className="tm">{fmtTime(x.start)}</span>
      </ShotFrame>
      {instrumental ? (
        <div className="ly instr">{t("tile.instrumental")}</div>
      ) : (
        <div className="ly">
          {x.subs && (
            <>
              <Captions className="ico ico-sm cc" aria-label={t("tile.withSubtitle")} />{" "}
            </>
          )}
          {x.cont && <span className="cont">{t("tile.continues")}</span>}
          {x.lyric}
        </div>
      )}
    </button>
  );
});
