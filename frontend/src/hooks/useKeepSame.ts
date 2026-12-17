import { useState } from "react";

import { keepSame } from "@/lib/storyboard";

/**
 * The list, keeping from the last render each item that is equal (and the list itself when none changed), so
 * memoized children given those items are not redrawn when a refetch brings the same data in new objects.
 */
export function useKeepSame<T>(next: readonly T[]): readonly T[] {
  const [kept, setKept] = useState(next);
  const [seen, setSeen] = useState(next);
  if (next === seen) return kept;
  const out = keepSame(kept, next);
  setSeen(next);
  setKept(out);
  return out;
}
