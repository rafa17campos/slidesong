import { radioKeys } from "@/lib/radio";

export function Setting({ k, hint, children }: { k: string; hint?: string; children: React.ReactNode }) {
  return (
    <div className="set">
      <div className="k">
        {k}
        {hint && <span className="hint">{hint}</span>}
      </div>
      <div className="v">{children}</div>
    </div>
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
    <div className="seg" role="group" aria-label={label}>
      {options.map(([v, t]) => (
        <button key={v} type="button" aria-pressed={value === v} onClick={() => set(v)}>
          {t}
        </button>
      ))}
    </div>
  );
}

export function Cards<T extends string>({
  label,
  value,
  options,
  set,
}: {
  label: string;
  value: T;
  options: [T, string, string, string?][];
  set: (v: T) => void;
}) {
  return (
    <div
      className="radios"
      role="radiogroup"
      aria-label={label}
      onKeyDown={radioKeys(
        options.map(([v]) => v),
        value,
        set,
      )}
    >
      {options.map(([v, t, d, tag]) => (
        <button
          key={v}
          type="button"
          className="rcard"
          role="radio"
          aria-checked={value === v}
          tabIndex={value === v ? 0 : -1}
          onClick={() => set(v)}
        >
          {tag && <span className="badge rec">{tag}</span>}
          <b>{t}</b>
          <span className="d">{d}</span>
        </button>
      ))}
    </div>
  );
}
