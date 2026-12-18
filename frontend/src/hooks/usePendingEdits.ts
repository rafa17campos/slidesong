import { createContext, useContext, useEffect, useRef } from "react";

type Flush = () => Promise<unknown> | void;

/**
 * Edits a control holds back for a moment (a slider's arrow keys save once, after the last press). Undo and redo
 * wait for them, so they take back the latest change and not the one before it.
 */
export interface PendingEdits {
  add: (f: Flush) => () => void;
  /** saves what is held back and waits for what is on its way; fails if one of them failed */
  flush: () => Promise<void>;
}

export function createPendingEdits(): PendingEdits {
  const all = new Set<Flush>();
  return {
    add: (f) => {
      all.add(f);
      return () => void all.delete(f);
    },
    flush: async () => {
      await Promise.all([...all].map((f) => f()));
    },
  };
}

export const PendingEditsCtx = createContext<PendingEdits>(createPendingEdits());

/** Registers what a control has held back; `flush` is read when it is called, not when registered. */
export function usePendingEdit(flush: Flush) {
  const edits = useContext(PendingEditsCtx);
  const ref = useRef(flush);
  useEffect(() => {
    ref.current = flush;
  });
  useEffect(() => edits.add(() => ref.current()), [edits]);
}
