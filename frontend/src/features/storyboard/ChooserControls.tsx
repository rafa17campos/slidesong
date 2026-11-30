import { useTranslation } from "react-i18next";

import { MARGINS, type Margin } from "@/lib/chooser";

export function MarginSelect({
  label,
  value,
  set,
}: {
  label: string;
  value: Margin;
  set: (m: Margin) => void;
}) {
  const { t } = useTranslation("chooser");
  return (
    <label>
      {label}
      <select className="select" value={value} onChange={(e) => set(e.target.value as Margin)}>
        {(Object.keys(MARGINS) as Margin[]).map((m) => (
          <option key={m} value={m}>
            {t(`margin.${m}`)}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Toggle({
  label,
  on,
  set,
}: {
  label: React.ReactNode;
  on: boolean;
  set: (v: boolean) => void;
}) {
  return (
    <label className="tog">
      <span>{label}</span>
      <button type="button" className="switch" role="switch" aria-checked={on} onClick={() => set(!on)} />
    </label>
  );
}

export function Seg<T extends string>({
  label,
  value,
  options,
  set,
}: {
  label: string;
  value: T;
  options: [T, string][];
  set: (v: T) => void;
}) {
  return (
    <div className="seg stretch" role="group" aria-label={label} style={{ marginTop: 8 }}>
      {options.map(([v, t]) => (
        <button key={v} type="button" aria-pressed={value === v} onClick={() => set(v)}>
          {t}
        </button>
      ))}
    </div>
  );
}
