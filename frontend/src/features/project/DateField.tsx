import { useEffect, useRef } from "react";

import i18n from "@/i18n";

const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** Date shortcuts: this summer (last summer before June), the last six months, this whole year. */
export function dateShortcuts(now = new Date()): [string, string, string][] {
  const y = now.getMonth() < 5 ? now.getFullYear() - 1 : now.getFullYear();
  const six = new Date(now);
  six.setMonth(six.getMonth() - 6);
  const year = now.getFullYear();
  return [
    [i18n.t("photos:dates.shortcuts.summer"), `${y}-06-01`, `${y}-09-30`],
    [i18n.t("photos:dates.shortcuts.sixMonths"), iso(six), iso(now)],
    [i18n.t("photos:dates.shortcuts.year", { year }), `${year}-01-01`, `${year}-12-31`],
  ];
}

/**
 * A date field that is not remounted when it saves (typing the second digit of a day must not be lost):
 * uncontrolled, saved (debounced) once the date is whole, and updated from outside (shortcuts, undo, another
 * device) only while it is not being edited.
 */
export function DateField({
  label,
  value,
  onChange,
  onDone,
}: {
  label: string;
  value: string | null;
  onChange: (v: string | null) => void;
  onDone: () => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (el && document.activeElement !== el && el.value !== (value ?? "")) el.value = value ?? "";
  }, [value]);
  return (
    <input
      ref={ref}
      className="input"
      type="date"
      aria-label={label}
      defaultValue={value ?? ""}
      onChange={(e) => {
        const v = dateTyped(e.currentTarget);
        if (v !== undefined && v !== value) onChange(v);
      }}
      onBlur={onDone}
    />
  );
}

/**
 * The value of a date field once it is a whole date: undefined while it is being typed (the browser reports
 * a partial date as invalid, and the year goes through 0002, 0020, 0202…), null when cleared.
 */
export function dateTyped(el: { value: string; validity: { badInput: boolean } }): string | null | undefined {
  if (el.validity.badInput) return undefined;
  if (!el.value) return null;
  return Number(el.value.slice(0, 4)) >= 1990 ? el.value : undefined;
}
