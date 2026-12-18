import {
  ArrowUpDown,
  Calendar,
  ChevronDown,
  ExternalLink,
  ListFilter,
  Search,
  Sparkles,
  Users,
} from "lucide-react";
import { useMemo, useRef, useState, type ClipboardEvent } from "react";
import { useTranslation } from "react-i18next";
import { useConfig, usePeople } from "@/api/queries";
import { useOneAtATime } from "@/hooks/useOneAtATime";
import { useUndoToast } from "@/hooks/useUndoToast";
import type { Candidate, Project } from "@/api/types";
import { Dialog } from "@/components/ui/Dialog";
import { useToast } from "@/components/ui/Toast";
import {
  activeFilters,
  ALL_MAX,
  DAYS,
  daysLabel,
  DEFAULT_SHOW,
  sortName,
  type Days,
  type Margin,
  type Show,
  type Sort,
} from "@/lib/chooser";
import { dayRange } from "@/lib/format";
import { SECTION_COLOR, sectionName } from "@/lib/names";
import { fmtTime, photoDays, type Group } from "@/lib/storyboard";
import { immichIdFrom, useShotActions } from "./actions";

import { BurstNow } from "./BurstNow";
import { ChooserFilters } from "./ChooserFilters";
import { PickCard } from "./PickCard";
import { useChooserResults } from "./useChooserResults";

const PAGE = 120;

export type ChooserMode = "change" | "pair";

export { pairable } from "./useChooserResults";

/**
 * "Change photo" (and "Second photo"): search or paste an Immich link, the burst on top, filters for dates,
 * people, order and what to show, and the photos as large thumbnails; a tap puts the photo in the shot.
 */
export function Chooser({
  project: p,
  i,
  mode,
  group,
  onClose,
  onInfo,
}: {
  project: Project;
  i: number | null;
  mode: ChooserMode;
  group?: Group;
  onClose: () => void;
  onInfo?: (id: string, slot: number) => void;
}) {
  return (
    <Dialog
      open={i != null}
      onClose={onClose}
      className="chooser"
      headClassName="ch-head"
      bodyClassName="ch-body"
      title={i != null ? <Title project={p} i={i} mode={mode} group={group} /> : ""}
    >
      {i != null && (
        <ChooserBody
          key={`${mode}-${i}`}
          project={p}
          i={i}
          mode={mode}
          group={group}
          onClose={onClose}
          onInfo={onInfo}
        />
      )}
    </Dialog>
  );
}

function Title({
  project: p,
  i,
  mode,
  group,
}: {
  project: Project;
  i: number;
  mode: ChooserMode;
  group?: Group;
}) {
  const { t } = useTranslation("chooser");
  const s = p.slots[i]!;
  return (
    <div className="ttl">
      <h2 id="ch-t">
        {t(mode === "pair" ? "title.pair" : "title.change", { n: i + 1 })}{" "}
        <span className="muted tnum" style={{ fontWeight: 500, fontSize: 15 }}>
          {fmtTime(s.start)}–{fmtTime(s.end)}
        </span>
      </h2>
      <div className="text-small" style={{ marginTop: 2 }}>
        {group?.section && (
          <span className="sec-pill" style={{ ["--c" as string]: SECTION_COLOR[group.section.kind] }}>
            {sectionName(group.section)}
          </span>
        )}{" "}
        {s.lyric && s.lyric !== "♪" && <q>{s.lyric}</q>}
      </div>
    </div>
  );
}

function ChooserBody({
  project: p,
  i,
  mode,
  group,
  onClose,
  onInfo,
}: {
  project: Project;
  i: number;
  mode: ChooserMode;
  group?: Group;
  onClose: () => void;
  onInfo?: (id: string, slot: number) => void;
}) {
  const { t } = useTranslation("chooser");
  const s = p.slots[i]!;
  const act = useShotActions(p.id);
  const toast = useToast();
  const { data: config } = useConfig();
  const { data: allPeople } = usePeople();

  const [q, setQ] = useState("");
  const [query, setQuery] = useState(""); // the search actually run
  const [daysSet, setDays] = useState<Days | null>(null);
  // «This part»: from the first to the last of the part's other photos (the one being replaced is often the stray
  // one), widened before and after as chosen
  const part = group
    ? photoDays(
        p,
        group.slots.filter((k) => k !== i),
      )
    : null;
  const [before, setBefore] = useState<Margin>("none");
  const [after, setAfter] = useState<Margin>("none");
  // people named in the line join the filter («With Nico and Lía»), unless the user changes it; not for a second
  // photo, which starts from the shot's moment
  const named = useMemo(
    () => (mode === "pair" ? [] : namedIn(s.lyric, allPeople ?? [])),
    [mode, s.lyric, allPeople],
  );
  const [peopleSet, setPeople] = useState<string[] | null>(null);
  const people = peopleSet ?? [...(p.people ?? []), ...named.filter((n) => !p.people?.includes(n))];
  // any of the people, or only photos with all of them: chosen each time, for this shot
  const [match, setMatch] = useState<"any" | "all">("any");
  const together = match === "all" && people.length > 1;
  const [all, setAll] = useState(false);
  const [sort, setSort] = useState<Sort>("fit");
  const [show, setShow] = useState<Show>(DEFAULT_SHOW);
  const [shown, setShown] = useState(PAGE);
  const [confirm, setConfirm] = useState<string | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const sideRef = useRef<HTMLElement>(null);
  // phone: a chip opens the filters at its own section (they are a long column above the photos)
  const openFilter = (k: "days" | "people" | "sort" | "show") => {
    setFiltersOpen(true);
    requestAnimationFrame(() =>
      sideRef.current?.querySelector(`[data-filter="${k}"]`)?.scrollIntoView({ block: "start" }),
    );
  };
  // desktop: straight to the search box; phones: no keyboard popping up over the photos
  const [fine] = useState(() => window.matchMedia("(pointer: fine)").matches);

  const { days, range, source, effSort, keep, current, found, items, visible, hidden } = useChooserResults(
    p,
    i,
    mode,
    { query, people, together, all, sort, show, daysSet, part, before, after },
  );

  const usedAt = useMemo(() => new Map(p.slots.map((x, k) => [x.asset, k])), [p.slots]);

  // ---- actions ----
  const undoToast = useUndoToast(p.id);
  const done = (text: string, result?: unknown) => {
    onClose();
    undoToast(text, result);
  };
  const fail = (e: Error) => toast({ text: e.message, tone: "error" });
  // one at a time, and saying which photo it replaces: a double tap must not put a photo twice
  const once = useOneAtATime();
  const busy = act.slot.isPending || act.pair.isPending;
  const put = (x: Candidate, src: string = source) =>
    !busy &&
    once((settled) =>
      mode === "pair"
        ? act.pair.mutate(
            { i, asset: x.id },
            { onSuccess: (r) => done(t("done.pair", { n: i + 1 }), r), onError: fail, onSettled: settled },
          )
        : act.slot.mutate(
            {
              i,
              change: {
                action: "set",
                asset: x.id,
                why: x.why,
                source: src,
                shown: visible.slice(0, 12).map((y) => y.id),
                expect: s.asset ?? undefined,
              },
            },
            { onSuccess: (r) => done(t("done.changed", { n: i + 1 }), r), onError: fail, onSettled: settled },
          ),
    );
  const tryPut = (x: Candidate) => (x.sensitive && confirm !== x.id ? setConfirm(x.id) : put(x));
  const fromLink = (text: string) => {
    const id = immichIdFrom(text);
    if (!id || !/https?:\/\//.test(text)) return false;
    put({ id, why: ["🔗 chosen in Immich"] }, "immich"); // a stored «why» chip: the server translates it
    return true;
  };
  const onPaste = (e: ClipboardEvent) => {
    const text = e.clipboardData.getData("text");
    if (fromLink(text)) e.preventDefault();
  };
  const reset = () => setShown(PAGE);

  const title =
    source === "search"
      ? t("results.search", { query })
      : source === "partners"
        ? t("results.partners")
        : all
          ? t("results.all")
          : t("results.fit");
  // the server's list, not `items` (the second photo leaves some out)
  const count =
    found.length >= ALL_MAX
      ? t(`results.capped${keep === "near" ? "" : keep === "new" ? "New" : "Old"}`, {
          n: items.length,
          max: ALL_MAX,
        })
      : t("results.count", { count: items.length });
  const names = people.join(together ? " + " : ", ");
  // searching with no window chosen: none of the options applies, so none is marked
  const unchosen = source === "search" && !daysSet;
  const windowLabel = unchosen ? t("days.project") : range ? dayRange(range, "2-digit") : daysLabel(days);
  // the moment-and-day list is not ranked by fit: say what its order is
  const orderName = (k: Sort) => (k === "fit" && source === "partners" ? t("sort.moment") : sortName(k));
  const sub =
    source === "partners"
      ? t("results.count", { count: items.length })
      : [windowLabel, people.length ? names : t("people.everyoneLower"), count].join(" · ");
  const addable = (allPeople ?? []).filter((x) => !people.includes(x.name)).sort((a, b) => b.used - a.used);

  const dayChoices = DAYS.filter(
    (d) =>
      (d.id !== "album" || p.album_id) && (d.id !== "day" || mode === "pair") && (d.id !== "part" || part),
  );
  const sortChoices = [
    ...(source === "search" ? (["query"] as Sort[]) : []),
    "fit",
    "quality",
    ...(source === "partners" ? [] : (["near"] as Sort[])),
    "new",
    "old",
  ] as Sort[];
  const side = (
    <ChooserFilters
      sideRef={sideRef}
      open={filtersOpen}
      onDone={() => setFiltersOpen(false)}
      mode={mode}
      dayChoices={dayChoices}
      days={days}
      unchosen={unchosen}
      onDays={(id) => (setDays(id), reset())}
      part={part}
      range={range}
      before={before}
      after={after}
      onBefore={(m) => (setBefore(m), reset())}
      onAfter={(m) => (setAfter(m), reset())}
      people={people}
      addable={addable}
      onPeople={(list) => (setPeople(list), reset())}
      match={match}
      onMatch={(v) => (setMatch(v), reset())}
      together={together}
      sortChoices={sortChoices}
      effSort={effSort}
      onSort={(k) => (setSort(k), reset())}
      orderName={orderName}
      show={show}
      setShow={setShow}
      all={all}
      onHowMany={(v) => {
        setAll(v === "all");
        setQuery("");
        if (v === "all" && sort === "fit") setSort("near");
        if (v === "fit" && sort === "near") setSort("fit");
        reset();
      }}
    />
  );

  return (
    // pasting an Immich link anywhere in the chooser puts that photo
    <div style={{ display: "contents" }} onPaste={onPaste}>
      {side}
      <section className="main">
        <form
          className="search-row"
          onSubmit={(e) => {
            e.preventDefault();
            if (fromLink(q)) return;
            setQuery(q.trim());
            setAll(false);
            reset();
          }}
        >
          <label className="input-ico">
            <Search className="ico" aria-hidden />
            <span className="sr-only">{t("search.label")}</span>
            <input
              data-autofocus={fine ? "" : undefined}
              className="input"
              type="search"
              placeholder={t("search.placeholder")}
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                if (!e.target.value) setQuery("");
              }}
            />
          </label>
          {config?.immich_web && (
            <a className="btn ghost hide-mobile" href={config.immich_web} target="_blank" rel="noreferrer">
              <ExternalLink className="ico ico-sm" aria-hidden />
              {t("search.openImmich")}
            </a>
          )}
        </form>

        <div className="chipbar" role="toolbar" aria-label={t("filters")}>
          <button type="button" className="chip" onClick={() => openFilter("days")}>
            <Calendar className="ico ico-sm" aria-hidden />
            {windowLabel}
            <ChevronDown className="ico ico-sm" aria-hidden />
          </button>
          <button type="button" className="chip" onClick={() => openFilter("people")}>
            <Users className="ico ico-sm" aria-hidden />
            {people.length ? names : t("people.everyone")}
            <ChevronDown className="ico ico-sm" aria-hidden />
          </button>
          <button type="button" className="chip" onClick={() => openFilter("sort")}>
            <ArrowUpDown className="ico ico-sm" aria-hidden />
            {orderName(effSort)}
            <ChevronDown className="ico ico-sm" aria-hidden />
          </button>
          <button
            type="button"
            className={`chip ${activeFilters(show) ? "on" : ""}`}
            onClick={() => openFilter("show")}
          >
            <ListFilter className="ico ico-sm" aria-hidden />
            {t("filters")}
            {activeFilters(show) ? ` · ${activeFilters(show)}` : ""}
          </button>
        </div>

        {mode === "change" ? (
          <BurstNow project={p} i={i} onPick={(id) => put({ id }, "burst")} />
        ) : (
          <div className="row">
            <button
              type="button"
              className="btn"
              onClick={() =>
                !busy &&
                once((settled) =>
                  act.pair.mutate(
                    { i, asset: null },
                    {
                      onSuccess: (r) => done(t("done.auto", { n: i + 1 }), r),
                      onError: fail,
                      onSettled: settled,
                    },
                  ),
                )
              }
            >
              <Sparkles className="ico ico-sm" aria-hidden /> {t("autoPick")}
            </button>
          </div>
        )}

        <div className="res-h">
          <h3>{title}</h3>
          <span className="muted text-small">{sub}</span>
          <span className="spacer" />
          {hidden > 0 && (
            <button
              type="button"
              className="btn xs ghost"
              onClick={() => setShow({ ...DEFAULT_SHOW, hideUsed: false })}
            >
              {t("results.hidden", { count: hidden })}
            </button>
          )}
        </div>

        {current.isPending && current.fetchStatus !== "idle" ? (
          <p className="muted">
            {source === "search" ? t("loading.search") : all ? t("loading.all") : t("loading.fit")}
          </p>
        ) : current.error ? (
          <p className="danger-text">{current.error.message}</p>
        ) : !visible.length ? (
          <p className="muted">{items.length ? t("empty.filtered") : t("empty.none")}</p>
        ) : (
          <div className="grid">
            {visible.slice(0, shown).map((x) => (
              <PickCard
                key={x.id}
                x={x}
                usedIn={usedAt.get(x.id)}
                video={x.video || p.assets[x.id]?.video}
                confirming={confirm === x.id}
                onPut={() => tryPut(x)}
                onCancel={() => setConfirm(null)}
                onInfo={onInfo && (() => onInfo(x.id, i))}
              />
            ))}
          </div>
        )}
        {visible.length > shown && (
          <button type="button" className="btn more" onClick={() => setShown(shown + PAGE)}>
            {t("results.more")} <span className="muted">({visible.length - shown})</span>
          </button>
        )}
      </section>
    </div>
  );
}

/** Immich people named in a lyric line, as whole words with a capital letter («With Nico and Lía»). */
export function namedIn(lyric: string | undefined, people: { name: string }[]): string[] {
  if (!lyric) return [];
  return people
    .map((x) => x.name)
    .filter(
      (n) =>
        n.length >= 3 &&
        new RegExp(`(^|[^\\p{L}])${n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}($|[^\\p{L}])`, "u").test(lyric),
    );
}
