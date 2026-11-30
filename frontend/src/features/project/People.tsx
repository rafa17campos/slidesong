import { Search, X } from "lucide-react";
import { useId, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { usePeople } from "@/api/queries";
import type { Project } from "@/api/types";

const AVATAR = ["#3d6fb6", "#d45a4a", "#4f9a6a", "#9a6bb8", "#c98a2b", "#3d8f99", "#b8577f"];

const avatarColor = (name: string) =>
  AVATAR[[...name].reduce((a, c) => a + c.charCodeAt(0), 0) % AVATAR.length];

export function People({ project: p, onChange }: { project: Project; onChange: (people: string[]) => void }) {
  const { t } = useTranslation("photos");
  const { data: all } = usePeople();
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0); // the suggestion Enter would add (arrows move it)
  const [open, setOpen] = useState(false); // the suggestions show while the box has the focus
  const listId = useId();
  const sel = useMemo(() => p.people ?? [], [p.people]);
  const add = (n: string) => {
    onChange([...sel, n]);
    setQ("");
    setActive(0);
  };
  const found = useMemo(() => {
    const norm = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
    return q
      ? (all ?? []).filter((x) => !sel.includes(x.name) && norm(x.name).includes(norm(q))).slice(0, 8)
      : [];
  }, [q, all, sel]);
  const matches = open ? found : [];
  // "most frequent": by how many of your projects they are in
  const top = (all ?? [])
    .filter((x) => !sel.includes(x.name) && x.used > 0)
    .sort((a, b) => b.used - a.used)
    .slice(0, 4);
  return (
    <>
      <div className="people-sel">
        {sel.map((n) => (
          <button
            key={n}
            type="button"
            className="chip on"
            aria-label={t("people.remove", { name: n })}
            onClick={() => onChange(sel.filter((x) => x !== n))}
          >
            <span className="avatar" style={{ background: avatarColor(n) }}>
              {n[0]}
            </span>
            {n} <X className="ico ico-sm x" aria-hidden />
          </button>
        ))}
        {!sel.length && <span className="muted text-small">{t("people.none")}</span>}
      </div>
      <div style={{ position: "relative" }}>
        <label className="input-ico">
          <Search className="ico" aria-hidden />
          <span className="sr-only">{t("people.add")}</span>
          <input
            className="input"
            role="combobox"
            aria-autocomplete="list"
            aria-expanded={matches.length > 0}
            aria-controls={listId}
            aria-activedescendant={
              matches.length ? `${listId}-${Math.min(active, matches.length - 1)}` : undefined
            }
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setActive(0);
              setOpen(true);
            }}
            onFocus={() => setOpen(true)}
            onBlur={() => setOpen(false)} // Tab away: the list closes (a click on an option keeps the focus)
            onKeyDown={(e) => {
              const n = matches.length;
              const at = Math.min(active, n - 1);
              if (n && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
                e.preventDefault();
                setActive((at + (e.key === "ArrowDown" ? 1 : -1) + n) % n);
              } else if (n && e.key === "Enter") {
                e.preventDefault();
                add(matches[at]!.name);
              } else if (q && e.key === "Escape") {
                e.preventDefault(); // the suggestions close, not the page's dialog or editor
                e.stopPropagation();
                setQ("");
              }
            }}
            placeholder={all ? t("people.placeholderCount", { n: all.length }) : t("people.placeholder")}
          />
        </label>
        {matches.length > 0 && (
          <div
            id={listId}
            role="listbox"
            aria-label={t("people.add")}
            className="popover menu"
            style={{ position: "absolute", left: 0, right: 0, top: "calc(100% + 4px)", zIndex: 10 }}
          >
            {matches.map((x, k) => (
              <button
                key={x.name}
                id={`${listId}-${k}`}
                type="button"
                role="option"
                tabIndex={-1}
                aria-selected={k === Math.min(active, matches.length - 1)}
                className={k === Math.min(active, matches.length - 1) ? "active" : undefined}
                onMouseDown={(e) => e.preventDefault()} // the focus stays in the box
                onClick={() => add(x.name)}
              >
                <span className="avatar" style={{ background: avatarColor(x.name), marginLeft: 0 }}>
                  {x.name[0]}
                </span>
                {x.name}
              </button>
            ))}
          </div>
        )}
      </div>
      {top.length > 0 && (
        <div className="quick">
          <span className="lbl">{t("people.top")}</span>
          {top.map((x) => (
            <button key={x.name} type="button" className="chip sm" onClick={() => add(x.name)}>
              + {x.name}
            </button>
          ))}
        </div>
      )}
    </>
  );
}
