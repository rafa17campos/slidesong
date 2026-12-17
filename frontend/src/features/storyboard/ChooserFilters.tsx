import { Plus, Star, TriangleAlert, X } from "lucide-react";
import type { Ref } from "react";
import { Trans, useTranslation } from "react-i18next";

import { daysHint, daysLabel, DAYS, type Days, type Margin, type Show, type Sort } from "@/lib/chooser";
import { dayRange } from "@/lib/format";
import { radioKeys } from "@/lib/radio";

import type { ChooserMode } from "./Chooser";
import { MarginSelect, Seg, Toggle } from "./ChooserControls";

/** The chooser's side panel (a column above the photos on phones): dates, people, order, what to show. */
export function ChooserFilters({
  sideRef,
  open,
  onDone,
  mode,
  dayChoices,
  days,
  unchosen,
  onDays,
  part,
  range,
  before,
  after,
  onBefore,
  onAfter,
  people,
  addable,
  onPeople,
  match,
  onMatch,
  together,
  sortChoices,
  effSort,
  onSort,
  orderName,
  show,
  setShow,
  all,
  onHowMany,
}: {
  sideRef: Ref<HTMLElement>;
  /** phones: shown over the photos */
  open: boolean;
  onDone: () => void;
  mode: ChooserMode;
  dayChoices: (typeof DAYS)[number][];
  days: Days;
  /** searching with no window chosen: none of the options is marked */
  unchosen: boolean;
  onDays: (d: Days) => void;
  part: { from: string; to: string } | null;
  range: { from: string; to: string } | null;
  before: Margin;
  after: Margin;
  onBefore: (m: Margin) => void;
  onAfter: (m: Margin) => void;
  people: string[];
  addable: { name: string }[];
  onPeople: (people: string[]) => void;
  match: "any" | "all";
  onMatch: (m: "any" | "all") => void;
  together: boolean;
  sortChoices: Sort[];
  effSort: Sort;
  onSort: (s: Sort) => void;
  orderName: (s: Sort) => string;
  show: Show;
  setShow: (s: Show) => void;
  all: boolean;
  onHowMany: (v: "fit" | "all") => void;
}) {
  const { t } = useTranslation("chooser");
  return (
    <aside ref={sideRef} className={`side ${open ? "open" : ""}`} aria-label={t("filters")}>
      <div>
        <h3 data-filter="days">{t("days.label")}</h3>
        <div
          role="radiogroup"
          aria-label={t("days.label")}
          onKeyDown={radioKeys(
            dayChoices.map((d) => d.id),
            // none chosen (dates of a song part): the arrows start from the first option, where Tab lands
            unchosen || !dayChoices.some((x) => x.id === days) ? dayChoices[0]!.id : days,
            onDays,
          )}
        >
          {dayChoices.map((d, k) => (
            <button
              key={d.id}
              type="button"
              className="opt"
              role="radio"
              aria-checked={!unchosen && days === d.id}
              // Tab stops on the group once: on the chosen option, or the first when none is
              tabIndex={
                (unchosen || !dayChoices.some((x) => x.id === days) ? k === 0 : days === d.id) ? 0 : -1
              }
              onClick={() => onDays(d.id)}
            >
              <span className="radio" />
              {d.id === "part" && part ? (
                <span className="two-lines">
                  {daysLabel(d.id)}
                  <span className="sub tnum">{dayRange(part, "2-digit")}</span>
                </span>
              ) : (
                daysLabel(d.id)
              )}
              {daysHint(d.id) && <span className="hint">{daysHint(d.id)}</span>}
            </button>
          ))}
        </div>
        {range && !unchosen && (
          <div className="margins" role="group" aria-label={t("margin.label")}>
            <MarginSelect label={t("margin.before")} value={before} set={onBefore} />
            <MarginSelect label={t("margin.after")} value={after} set={onAfter} />
          </div>
        )}
      </div>
      <div>
        <h3 data-filter="people">{t("people.label")}</h3>
        <div className="row wrap" style={{ gap: 6 }}>
          {people.map((n) => (
            <button
              key={n}
              type="button"
              className="chip on"
              aria-label={t("people.remove", { name: n })}
              onClick={() => onPeople(people.filter((x) => x !== n))}
            >
              {n} <X className="ico ico-sm x" aria-hidden />
            </button>
          ))}
          <label className="chip" style={{ position: "relative" }}>
            <Plus className="ico ico-sm" aria-hidden />
            {t("people.add")}
            <select
              aria-label={t("people.addPerson")}
              value=""
              onChange={(e) => e.target.value && onPeople([...people, e.target.value])}
              style={{ position: "absolute", inset: 0, opacity: 0, cursor: "pointer" }}
            >
              <option value="">{t("people.addPlaceholder")}</option>
              {addable.map((x) => (
                <option key={x.name} value={x.name}>
                  {x.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        {people.length > 1 && (
          <Seg
            label={t("people.match")}
            value={match}
            options={[
              ["any", t("people.matchAny")],
              ["all", t("people.matchAll")],
            ]}
            set={onMatch}
          />
        )}
        <p className="text-caption muted" style={{ margin: "8px 0 0" }}>
          {together ? t("people.together") : people.length ? t("people.any") : t("people.none")}
        </p>
      </div>
      <div>
        <h3 data-filter="sort">{t("sort.label")}</h3>
        <div
          role="radiogroup"
          aria-label={t("sort.label")}
          onKeyDown={radioKeys(sortChoices, effSort, onSort)}
        >
          {sortChoices.map((k, n) => (
            <button
              key={k}
              type="button"
              className="opt"
              role="radio"
              aria-checked={effSort === k}
              tabIndex={(sortChoices.includes(effSort) ? effSort === k : n === 0) ? 0 : -1}
              onClick={() => onSort(k)}
            >
              <span className="radio" />
              {orderName(k)}
            </button>
          ))}
        </div>
      </div>
      <div>
        <h3 data-filter="show">{t("show.label")}</h3>
        {mode === "change" && (
          <Toggle
            label={t("show.hideUsed")}
            on={show.hideUsed}
            set={(v) => setShow({ ...show, hideUsed: v })}
          />
        )}
        <Toggle
          label={
            <Trans
              t={t}
              i18nKey="show.hideSensitive"
              components={{ icon: <TriangleAlert className="ico ico-sm warn-text" aria-hidden /> }}
            />
          }
          on={show.hideSensitive}
          set={(v) => setShow({ ...show, hideSensitive: v })}
        />
        <Toggle
          label={
            <Trans
              t={t}
              i18nKey="show.onlyFav"
              components={{ icon: <Star className="ico ico-sm" aria-hidden /> }}
            />
          }
          on={show.onlyFav}
          set={(v) => setShow({ ...show, onlyFav: v })}
        />
        <Seg
          label={t("show.shape")}
          value={show.shape}
          options={[
            ["all", t("show.shapeAll")],
            ["portrait", t("show.portrait")],
            ["landscape", t("show.landscape")],
          ]}
          set={(v) => setShow({ ...show, shape: v })}
        />
        {mode === "change" && (
          <Seg
            label={t("show.type")}
            value={show.type}
            options={[
              ["all", t("show.typeAll")],
              ["photo", t("show.photos")],
              ["video", t("show.videos")],
            ]}
            set={(v) => setShow({ ...show, type: v })}
          />
        )}
      </div>
      <div>
        <h3>{t("howMany.label")}</h3>
        <Seg
          label={t("howMany.label")}
          value={all ? "all" : "fit"}
          options={[
            ["fit", t("howMany.fit")],
            ["all", t("howMany.all")],
          ]}
          set={onHowMany}
        />
        <p className="text-caption muted" style={{ margin: "8px 0 0" }}>
          {t("howMany.hint")}
        </p>
      </div>
      <button type="button" className="btn primary only-mobile see-photos" onClick={onDone}>
        {t("seePhotos")}
      </button>
    </aside>
  );
}
