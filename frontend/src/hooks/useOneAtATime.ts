import { useCallback, useRef } from "react";

/**
 * One request at a time from repeated taps: `once((done) => m.mutate(v, { onSettled: done }))` does nothing
 * while the last one is on its way. A mutation's isPending only shows on the next render, which a fast double
 * tap can beat; this holds from the first tap. Returns whether it started.
 */
export function useOneAtATime() {
  const busy = useRef(false);
  return useCallback((start: (done: () => void) => void) => {
    if (busy.current) return false;
    busy.current = true;
    start(() => {
      busy.current = false;
    });
    return true;
  }, []);
}
