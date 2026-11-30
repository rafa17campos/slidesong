import { useState } from "react";
import { useTranslation } from "react-i18next";

const MARGINS = [3, 7, 14, 30] as const;

const MAX_MARGIN = 365;

/** The "flexible" order's date margin: a few usual ones, or any number of days (up to a year). */
export function FlexMargin({
  value,
  onChange,
  onDone,
}: {
  value: number;
  onChange: (days: number, debounce: boolean) => void;
  onDone: () => void;
}) {
  const { t } = useTranslation("photos");
  const isPreset = (v: number) => (MARGINS as readonly number[]).includes(v);
  const [custom, setCustom] = useState(!isPreset(value));
  const [typed, setTyped] = useState(String(value));
  const [editing, setEditing] = useState(false);
  // changed from outside (undo, another device): follow it; what is being typed stays as it is
  const [seen, setSeen] = useState(value);
  if (seen !== value) {
    setSeen(value);
    if (!editing) {
      setTyped(String(value));
      setCustom(!isPreset(value));
    }
  }
  // a whole number of days in range, or null
  const days = (s: string) => {
    const n = Number(s);
    return s.trim() && Number.isInteger(n) && n >= 1 && n <= MAX_MARGIN ? n : null;
  };
  const invalid = typed !== "" && days(typed) === null;
  const labels: Record<(typeof MARGINS)[number], string> = {
    3: t("order.days3"),
    7: t("order.week1"),
    14: t("order.weeks2"),
    30: t("order.month1"),
  };
  return (
    <div className="row wrap">
      <span className="desc">{t("order.flexLead")}</span>
      <select
        className="select"
        style={{ width: "auto", minHeight: 32, padding: "4px 10px" }}
        value={custom ? "custom" : value}
        onChange={(e) => {
          if (e.target.value === "custom") return setCustom(true);
          setCustom(false);
          onChange(+e.target.value, false);
        }}
        aria-label={t("order.margin")}
      >
        {MARGINS.map((v) => (
          <option key={v} value={v}>
            {labels[v]}
          </option>
        ))}
        <option value="custom">{t("order.custom")}</option>
      </select>
      {custom && (
        <label className="row" style={{ gap: 6 }}>
          <span className="desc">±</span>
          <input
            className="input tnum"
            type="number"
            inputMode="numeric"
            min={1}
            max={MAX_MARGIN}
            step={1}
            style={{ width: 80, minHeight: 32, padding: "4px 10px" }}
            value={typed}
            aria-label={t("order.customDays")}
            aria-invalid={invalid || undefined}
            onFocus={() => setEditing(true)}
            onChange={(e) => {
              setTyped(e.target.value);
              const n = days(e.target.value);
              if (n !== null && n !== value) onChange(n, true);
            }}
            onBlur={() => {
              setEditing(false);
              // too many days: the most there can be; anything else that is not a whole number: back to what is saved
              const n = Number(typed);
              const v = days(typed) ?? (Number.isFinite(n) && n > MAX_MARGIN ? MAX_MARGIN : value);
              if (v !== value) onChange(v, false);
              setTyped(String(v));
              onDone();
            }}
          />
          <span className="desc">{t("order.days", { count: days(typed) ?? value })}</span>
          {invalid && (
            <span className="desc warn-text" role="alert">
              {t("order.customRange", { max: MAX_MARGIN })}
            </span>
          )}
        </label>
      )}
    </div>
  );
}
