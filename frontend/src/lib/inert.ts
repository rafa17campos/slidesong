// A modal that is not a <dialog> (the shot sheet on phones): everything else on the page out of reach.

/** What stays usable behind it: dialogs opened from it, the toast (its «Undo») and the toast's live regions. */
const SPARE = "dialog, .toast, .sr-only[role=status], .sr-only[role=alert]";

/**
 * Makes inert every element of the page but `keep`, its ancestors and what SPARE names (and what leads to it).
 * Returns the undo: only what it made inert goes back.
 */
export function inertOutside(keep: Element): () => void {
  const made: HTMLElement[] = [];
  const walk = (box: Element) => {
    for (const el of box.children) {
      if (el === keep || !(el instanceof HTMLElement) || el.matches(SPARE) || el.inert) continue;
      if (el.tagName === "SCRIPT" || el.tagName === "STYLE") continue;
      if (el.contains(keep) || el.querySelector(SPARE)) walk(el);
      else {
        el.inert = true;
        made.push(el);
      }
    }
  };
  walk(document.body);
  return () => made.forEach((el) => (el.inert = false));
}
