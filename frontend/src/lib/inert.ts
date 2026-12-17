// A modal that is not a <dialog> (the shot sheet on phones): everything else on the page out of reach.

/** What stays usable behind it: an open dialog (opened from it), the toast (its «Undo») and its live regions. */
const SPARE = "dialog[open], .toast, .sr-only[role=status], .sr-only[role=alert]";
/** walked into, not made inert whole: a closed dialog in it is made inert by itself, and freed when it opens */
const HOLDS = `${SPARE}, dialog`;

/**
 * Makes inert every element of the page but `keep`, its ancestors and what SPARE names (and what leads to it),
 * and keeps it so while open: what shows up later (a bar with a Retry, a portal) is made inert too, a dialog
 * that opens is freed. Returns the undo: only what it made inert goes back.
 */
export function inertOutside(keep: Element): () => void {
  const made = new Set<HTMLElement>();
  const apply = () => {
    const want = new Set<HTMLElement>();
    const walk = (box: Element) => {
      for (const el of box.children) {
        if (el === keep || !(el instanceof HTMLElement) || el.matches(SPARE)) continue;
        if (el.inert && !made.has(el)) continue; // someone else's
        if (el.tagName === "SCRIPT" || el.tagName === "STYLE") continue;
        if (el.tagName !== "DIALOG" && (el.contains(keep) || el.querySelector(HOLDS))) walk(el);
        else want.add(el);
      }
    };
    walk(document.body);
    for (const el of made)
      if (!want.has(el)) {
        el.inert = false;
        made.delete(el);
      }
    for (const el of want)
      if (!made.has(el)) {
        el.inert = true;
        made.add(el);
      }
  };
  apply();
  const seen = new MutationObserver(apply);
  seen.observe(document.body, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ["open"],
  });
  return () => {
    seen.disconnect();
    made.forEach((el) => (el.inert = false));
    made.clear();
  };
}
