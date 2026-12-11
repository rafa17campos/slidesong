import {
  Clapperboard,
  Film,
  Images,
  Info,
  Pin,
  ShieldAlert,
  SlidersHorizontal,
  Sparkles,
  TriangleAlert,
  Users,
} from "lucide-react";
import { useState } from "react";
import { Trans, useTranslation } from "react-i18next";
import { Link } from "react-router";
import { assetUrl } from "@/api/client";
import { useWorker } from "@/api/queries";
import type { Motion, Order, Pace, Project, Sensitive, Subtitles, VideosMode } from "@/api/types";
import { useConfirm } from "@/components/ui/Confirm";
import { ProjectTuning } from "@/features/learning/ProjectTuning";
import i18n, { locale } from "@/i18n";
import { open as openWarnings, warningsFor } from "@/lib/storyboard";
import { useProjectCtx } from "./context";
import { OwnImages } from "./OwnImages";

import { AlbumPicker } from "./AlbumPicker";
import { Candidates } from "./Candidates";
import { DateField, dateShortcuts } from "./DateField";
import { Excluded } from "./Excluded";
import { FlexMargin } from "./FlexMargin";
import { People } from "./People";
import { Cards, Seg, Setting } from "./PhotoControls";

// the project fields behind each setting, and its name under photos:changed
const SUGGEST_FIELDS = [
  [["people"], "people"],
  [["date_from", "date_to"], "dates"],
  [["theme"], "theme"],
  [["avoid"], "avoid"],
  [["album_id"], "album"],
  [["shirtless"], "sensitive"],
  [["order", "flex_days"], "order"],
  [["videos"], "videos"],
  [["learned"], "learning"],
  [["tuning"], "tuning"],
] as const;

/** "a, b and c" in the interface language. */
const listOf = (xs: string[]) => new Intl.ListFormat(locale(), { type: "conjunction" }).format(xs);

/** The settings changed since the last suggestion (they only apply when suggesting again). */
export function changedSinceSuggest(p: Project): string[] {
  const was = p.suggested_with;
  if (!was || !p.slots.some((s) => s.asset)) return [];
  const empty = (v: unknown) =>
    v === undefined ||
    v === "" ||
    (!!v && typeof v === "object" && !Array.isArray(v) && !Object.keys(v).length);
  const norm = (v: unknown) => JSON.stringify(empty(v) ? null : v);
  const now = p as unknown as Record<string, unknown>;
  return SUGGEST_FIELDS.filter(([ks]) => ks.some((k) => norm(now[k]) !== norm(was[k]))).map(([, name]) =>
    i18n.t(`photos:changed.${name}`),
  );
}

/** ② Photos: which photos (people, dates, theme, album), sensitive ones, how the story is told; a summary. */
export function PhotosStep() {
  const { t } = useTranslation("photos");
  const { project: p, plan, settings, suggest, busy, frozen, readOnly } = useProjectCtx();
  const set = settings.set;
  const { data: worker } = useWorker();
  const [ask, confirmDialog] = useConfirm();
  const [tuning, setTuning] = useState(false);
  const own = p.source === "own";
  const photos = p.slots.filter((s) => s.asset || s.join).length; // joined: the photo before goes on
  const pinned = p.slots.filter((s) => s.locked && s.asset).length;
  const changed = changedSinceSuggest(p);
  const videos = p.slots.filter((s) => s.asset && p.assets[s.asset]?.video).length;
  const warned = p.slots.filter((_, i) => openWarnings(warningsFor(p, plan, i)).length > 0).length;
  const sensitiveIn = p.slots.filter((_, i) =>
    warningsFor(p, plan, i).some((w) => w.kind === "sensitive"),
  ).length;

  const setPace = async (pace: Pace) => {
    if (pace === p.pace) return;
    const byHand = p.slots.some((s) => s.cut);
    if (photos || byHand) {
      const ok = await ask({
        title: t("pace.confirm.title"),
        body: t("pace.confirm.body") + (byHand ? " " + t("pace.confirm.byHand") : ""),
        confirm: t("pace.confirm.confirm"),
        tone: "warning",
      });
      if (!ok) return;
    }
    set({ pace });
  };

  return (
    <main className="pg-photos">
      <div className="wrap">
        {/* a blocked project: every setting shown, none can change */}
        <fieldset className="col ro" disabled={readOnly}>
          {own && <OwnImages project={p} disabled={readOnly} />}

          {!own && (
            <section className="card-elevated p-6" aria-labelledby="f-who">
              <div className="card-head">
                <Users className="ico" aria-hidden />
                <h2 id="f-who">{t("who.title")}</h2>
              </div>
              <div className="set">
                <div className="k">
                  {t("who.label")}
                  <span className="hint">{t("who.hint")}</span>
                </div>
                <div className="v">
                  <People project={p} onChange={(people) => set({ people })} />
                </div>
              </div>
              <div className="set">
                <div className="k">{t("dates.label")}</div>
                <div className="v">
                  <div className="dates">
                    <DateField
                      label={t("dates.from")}
                      value={p.date_from ?? null}
                      onChange={(v) => set({ date_from: v }, { debounce: true })}
                      onDone={() => void settings.flush().catch(() => {})}
                    />
                    <span className="muted">→</span>
                    <DateField
                      label={t("dates.to")}
                      value={p.date_to ?? null}
                      onChange={(v) => set({ date_to: v }, { debounce: true })}
                      onDone={() => void settings.flush().catch(() => {})}
                    />
                  </div>
                  <div className="quick">
                    {dateShortcuts().map(([label, from, to]) => (
                      <button
                        key={label}
                        type="button"
                        className={`chip sm ${p.date_from === from && p.date_to === to ? "on" : ""}`}
                        onClick={() => set({ date_from: from, date_to: to })}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
              <div className="set">
                <div className="k">
                  {t("theme.label")}
                  <span className="hint">{t("theme.hint")}</span>
                </div>
                <div className="v">
                  <input
                    className="input"
                    aria-label={t("theme.label")}
                    value={p.theme ?? ""}
                    placeholder={t("theme.placeholder")}
                    onChange={(e) => set({ theme: e.target.value }, { debounce: true })}
                    maxLength={200}
                    onBlur={() => void settings.flush().catch(() => {})}
                  />
                </div>
              </div>
              <div className="set">
                <div className="k">
                  {t("avoid.label")}
                  <span className="hint">{t("avoid.hint")}</span>
                </div>
                <div className="v">
                  <input
                    className="input"
                    aria-label={t("avoid.label")}
                    value={p.avoid ?? ""}
                    placeholder={t("avoid.placeholder")}
                    onChange={(e) => set({ avoid: e.target.value }, { debounce: true })}
                    maxLength={200}
                    onBlur={() => void settings.flush().catch(() => {})}
                  />
                </div>
              </div>
              <div className="set">
                <div className="k">
                  {t("album.label")}
                  <span className="hint">{t("album.hint")}</span>
                </div>
                <div className="v">
                  <AlbumPicker
                    value={p.album_id ?? null}
                    onChange={(album_id) => set({ album_id: album_id ?? "" })}
                  />
                  <div className="desc">{t("album.tip")}</div>
                </div>
              </div>
            </section>
          )}

          {!own && (
            <section className="card-elevated p-6 privacy" aria-labelledby="f-care">
              <div className="card-head">
                <ShieldAlert className="ico" aria-hidden />
                <h2 id="f-care">{t("sensitive.title")}</h2>
                <span className="spacer" />
                {sensitiveIn > 0 && (
                  <Link className="btn sm warning" to={`/p/${p.id}/storyboard`}>
                    <TriangleAlert className="ico ico-sm" aria-hidden />
                    {t("sensitive.inVideo", { count: sensitiveIn })}
                  </Link>
                )}
              </div>
              <p className="card-sub" style={{ marginTop: -6 }}>
                <Trans
                  t={t}
                  i18nKey="sensitive.sub"
                  components={{ icon: <TriangleAlert className="ico ico-sm warn-text" aria-hidden /> }}
                />
              </p>
              {worker && !worker.analysis && (
                <div className="callout warn" style={{ marginBottom: 12 }}>
                  <TriangleAlert className="ico" aria-hidden />
                  <div>
                    <Trans t={t} i18nKey="sensitive.unavailable" components={{ b: <b /> }} />
                  </div>
                </div>
              )}
              <Cards<Sensitive>
                label={t("sensitive.title")}
                value={(p.shirtless as Sensitive) ?? "show"}
                set={(shirtless) => set({ shirtless })}
                options={[
                  ["show", t("sensitive.show.title"), t("sensitive.show.desc"), t("sensitive.show.tag")],
                  ["avoid", t("sensitive.avoid.title"), t("sensitive.avoid.desc")],
                  ["never", t("sensitive.never.title"), t("sensitive.never.desc")],
                ]}
              />
            </section>
          )}

          <section className="card-elevated p-6" aria-labelledby="f-how">
            <div className="card-head">
              <Clapperboard className="ico" aria-hidden />
              <h2 id="f-how">{t("how.title")}</h2>
            </div>
            <Setting k={t("pace.label")}>
              <Seg<Pace>
                label={t("pace.label")}
                value={(p.pace as Pace) ?? "normal"}
                set={(v) => void setPace(v)}
                options={[
                  ...(own ? ([["parts", t("pace.parts")]] as [Pace, string][]) : []),
                  ["slow", t("pace.slow")],
                  ["normal", t("pace.normal")],
                  ["fast", t("pace.fast")],
                ]}
              />
              <div className="desc">
                {t(`pace.desc.${(p.pace as Pace) ?? "normal"}`)}{" "}
                <Trans
                  t={t}
                  i18nKey={p.pace === "parts" ? "pace.moreParts" : "pace.more"}
                  components={{ b: <b /> }}
                />
              </div>
            </Setting>
            {!own && (
              <Setting k={t("order.label")}>
                <Seg<Order>
                  label={t("order.aria")}
                  value={(p.order as Order) ?? "flex"}
                  set={(order) => set({ order })}
                  options={[
                    ["flex", t("order.flex")],
                    ["strict", t("order.strict")],
                    ["free", t("order.free")],
                  ]}
                />
                {(p.order ?? "flex") === "flex" ? (
                  <FlexMargin
                    value={p.flex_days ?? 7}
                    onChange={(flex_days, debounce) => set({ flex_days }, { debounce })}
                    onDone={() => void settings.flush().catch(() => {})}
                  />
                ) : (
                  <div className="desc">
                    {p.order === "strict" ? t("order.strictDesc") : t("order.freeDesc")}
                  </div>
                )}
              </Setting>
            )}
            <Setting k={t("motion.label")} hint={t("motion.hint")}>
              <Seg<Motion>
                label={t("motion.aria")}
                value={(p.motion as Motion) ?? "normal"}
                set={(motion) => set({ motion })}
                options={[
                  ["calm", t("motion.calm")],
                  ["normal", t("motion.normal")],
                  ["lively", t("motion.lively")],
                ]}
              />
              <div className="desc">{t("motion.desc")}</div>
            </Setting>
            {!own && (
              <Setting k={t("videos.label")}>
                <Seg<VideosMode>
                  label={t("videos.label")}
                  value={(p.videos as VideosMode) ?? "some"}
                  set={(videos) => set({ videos })}
                  options={[
                    ["off", t("videos.off")],
                    ["some", t("videos.some")],
                    ["many", t("videos.many")],
                  ]}
                />
                <div className="desc">{t("videos.desc")}</div>
              </Setting>
            )}
            <Setting k={t("opening.label")} hint={t("opening.hint")}>
              <div className="row top" style={{ gap: 12, flexWrap: "wrap" }}>
                <input
                  className="input grow"
                  style={{ minWidth: 180 }}
                  aria-label={t("opening.label")}
                  value={p.title_overlay ?? ""}
                  placeholder={t("opening.placeholder")}
                  onChange={(e) => set({ title_overlay: e.target.value }, { debounce: true })}
                  maxLength={120}
                  onBlur={() => void settings.flush().catch(() => {})}
                />
                {p.title_overlay && p.slots[0]?.asset && (
                  <div
                    className="overlay-prev photo frame-169"
                    aria-hidden
                    style={{ backgroundImage: `url(${assetUrl(p.slots[0].asset)})` }}
                  >
                    <span className="txt">{p.title_overlay}</span>
                  </div>
                )}
              </div>
            </Setting>
            <Setting k={t("subtitles.label")} hint={t("subtitles.hint")}>
              <Seg<Subtitles>
                label={t("subtitles.label")}
                value={(p.subtitles as Subtitles) ?? "off"}
                set={(subtitles) => set({ subtitles })}
                options={[
                  ["off", t("subtitles.off")],
                  ["all", t("subtitles.all")],
                  ["some", t("subtitles.some")],
                ]}
              />
              <div className="desc">
                {(p.subtitles ?? "off") === "some"
                  ? t("subtitles.desc.some", { count: p.lines.filter((l) => l.sub).length })
                  : (p.subtitles ?? "off") === "all"
                    ? t("subtitles.desc.all")
                    : t("subtitles.desc.off")}
              </div>
            </Setting>
            {!own && (
              <Setting k={t("learning.label")} hint={t("learning.hint")}>
                <Seg<"on" | "off">
                  label={t("learning.label")}
                  value={p.learned === false ? "off" : "on"}
                  set={(v) => set({ learned: v === "on" })}
                  options={[
                    ["on", t("learning.on")],
                    ["off", t("learning.off")],
                  ]}
                />
                <div className="desc">{t("learning.desc")}</div>
                <div className="row wrap" style={{ gap: 8, marginTop: 10 }}>
                  <button type="button" className="btn sm" onClick={() => setTuning(true)}>
                    <SlidersHorizontal className="ico ico-sm" aria-hidden />
                    {t("learning.tuning")}
                    {Object.keys(p.tuning ?? {}).length > 0 && ` (${Object.keys(p.tuning ?? {}).length})`}
                  </button>
                  <Link className="btn sm ghost" to="/learning">
                    {t("learning.seeLearned")}
                  </Link>
                </div>
                <ProjectTuning
                  open={tuning}
                  onClose={() => setTuning(false)}
                  value={p.tuning ?? {}}
                  onChange={(tuning) => set({ tuning })}
                  disabled={readOnly}
                />
              </Setting>
            )}
          </section>
        </fieldset>

        <aside className="col aside">
          <section className="card-default p-5" aria-labelledby="f-sum">
            <div className="card-head" style={{ marginBottom: 6 }}>
              <h3 id="f-sum">{t("summary.title")}</h3>
            </div>
            <div className="sum-row">
              <Images className="ico ico-sm" aria-hidden />
              {t("summary.withPhoto")}
              <span className="n">{p.slots.length ? `${photos} / ${p.slots.length}` : "—"}</span>
            </div>
            <div className="sum-row">
              <Pin className="ico ico-sm" aria-hidden />
              {t("summary.pinned")}
              <span className="n">{pinned}</span>
            </div>
            {!own && (
              <div className="sum-row">
                <Film className="ico ico-sm" aria-hidden />
                {t("summary.videos")}
                <span className="n">{videos}</span>
              </div>
            )}
            <div className="sum-row">
              <TriangleAlert className="ico ico-sm" aria-hidden />
              {t("summary.warned")}
              <span className={`n ${warned ? "warn-text" : ""}`}>{warned}</span>
            </div>
            {!own && changed.length > 0 && !frozen && (
              <div className="callout info" style={{ marginTop: 12 }}>
                <Info className="ico" aria-hidden />
                <div>
                  <Trans
                    t={t}
                    i18nKey="summary.changed"
                    values={{ list: listOf(changed) }}
                    components={{ b: <b /> }}
                  />
                </div>
              </div>
            )}
            {frozen ? null : p.slots.length ? (
              <>
                <button
                  type="button"
                  className="btn primary w-full"
                  style={{ marginTop: 12 }}
                  disabled={busy || (own && !p.images?.length)}
                  onClick={() => void suggest()}
                >
                  <Sparkles className="ico" aria-hidden />
                  {own ? t("own.spread") : photos ? t("suggest.again") : t("suggest.first")}
                </button>
                <p className="text-caption muted" style={{ margin: "8px 2px 0", textAlign: "center" }}>
                  {own
                    ? t("own.spreadHint")
                    : photos
                      ? pinned
                        ? t("suggest.keepsPinned", { count: pinned })
                        : t("suggest.mayChangeAll")
                      : t("suggest.firstHint")}
                </p>
              </>
            ) : (
              <p className="text-small muted" style={{ marginTop: 12 }}>
                <Trans
                  t={t}
                  i18nKey="suggest.needsSong"
                  components={{ go: <Link to={`/p/${p.id}/song`} /> }}
                />
              </p>
            )}
          </section>
          {!own && <Candidates project={p} />}
          {!own && <Excluded project={p} frozen={readOnly} />}
        </aside>
      </div>
      {confirmDialog}
    </main>
  );
}
