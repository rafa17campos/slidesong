import type { KeyboardEvent } from "react";

const STEP: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };

/** The option an arrow key moves a radio group to (wrapping round), or null for any other key. */
export function arrowChoice<T>(key: string, values: readonly T[], value: T): T | null {
  const step = STEP[key];
  if (!step || !values.length) return null;
  const at = Math.max(0, values.indexOf(value));
  return values[(at + step + values.length) % values.length]!;
}

/**
 * Keyboard of a radio group made of buttons (role="radio"): the arrows choose the next or previous option and
 * move the focus to it. Give the checked button tabIndex 0 and the others -1, so Tab stops on the group once.
 */
export function radioKeys<T>(values: readonly T[], value: T, set: (v: T) => void) {
  return (e: KeyboardEvent<HTMLElement>) => {
    const next = arrowChoice(e.key, values, value);
    if (next === null) return;
    e.preventDefault();
    set(next);
    e.currentTarget.querySelectorAll<HTMLElement>('[role="radio"]')[values.indexOf(next)]?.focus();
  };
}
