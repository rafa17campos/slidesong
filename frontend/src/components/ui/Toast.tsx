import { X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";

import { typing } from "@/hooks/useShortcuts";

interface ToastData {
  id: number;
  text: string;
  action?: { label: string; run: () => void };
  tone?: "error";
}

type Show = (t: Omit<ToastData, "id">) => void;
const Ctx = createContext<Show>(() => {});

/** The key that takes the keyboard to the toast's buttons (Alt or ⌥ + N, by its place on the keyboard). */
export const TOAST_KEY = "Alt+N";
const isToastKey = (e: KeyboardEvent) => e.altKey && !e.ctrlKey && !e.metaKey && e.code === "KeyN";

/**
 * One toast at a time at the bottom ("Foto cambiada · Deshacer"); errors stay a bit longer. It waits while the
 * pointer is on it or the focus is in it; Alt+N takes the focus to its action (not while typing: ⌥N writes ñ on a
 * Mac), Esc there closes it.
 */
export function ToastProvider({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const [toast, setToast] = useState<ToastData | null>(null);
  const seq = useRef(0);
  // While a modal <dialog> is open the rest of the page is inert (clicks go nowhere): show the toast inside the
  // topmost open dialog, so it can be read and used there too.
  // The host is picked on the next frame: a dialog closing right before the toast (the chooser after «Use it»)
  // is closed by then. If the host closes later, the toast moves to the next open dialog, or to the page.
  const [host, setHost] = useState<Element | null>(null);
  const [placed, setPlaced] = useState(false);
  const [hover, setHover] = useState(false);
  const [focused, setFocused] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  /** where the focus was before it came into the toast (Alt+N or Tab): it goes back there when the toast closes */
  const returnTo = useRef<HTMLElement | null>(null);
  const pickHost = useCallback(() => {
    const open = document.querySelectorAll("dialog[open]");
    setHost(open.length ? open[open.length - 1]! : null);
    setPlaced(true);
  }, []);
  const show = useCallback<Show>(
    (t) => {
      setPlaced(false);
      setHover(false);
      setFocused(false);
      // a new toast replaces one being used: the focus does not fall to the page's <body>
      if (box.current?.contains(document.activeElement)) focusBack(returnTo.current, box.current);
      returnTo.current = null;
      setToast({ ...t, id: ++seq.current });
      requestAnimationFrame(pickHost);
    },
    [pickHost],
  );
  const dismiss = useCallback(() => {
    const back = returnTo.current;
    returnTo.current = null;
    if (box.current?.contains(document.activeElement)) focusBack(back, box.current);
    setToast(null);
  }, []);
  useEffect(() => {
    if (!host) return;
    const onClose = () => requestAnimationFrame(pickHost);
    host.addEventListener("close", onClose);
    return () => host.removeEventListener("close", onClose);
  }, [host, pickHost]);
  // the time it stays counts only while nobody is reading or using it
  const left = useRef(0);
  useEffect(() => {
    if (toast) left.current = toast.tone === "error" ? 9000 : 6000;
  }, [toast]);
  const paused = hover || focused;
  useEffect(() => {
    if (!toast || paused) return;
    const from = Date.now();
    const h = setTimeout(() => setToast(null), left.current);
    return () => {
      clearTimeout(h);
      left.current = Math.max(2000, left.current - (Date.now() - from));
    };
  }, [toast, paused]);
  useEffect(() => {
    if (!toast) return;
    const onKey = (e: KeyboardEvent) => {
      if (!isToastKey(e) || !box.current || !toast.action) return;
      // in a field ⌥N is the dead key for ñ (and IME composition is someone else's): the text wins
      if (e.isComposing || typing(e.target)) return;
      e.preventDefault();
      if (!box.current.contains(document.activeElement))
        returnTo.current = document.activeElement as HTMLElement | null;
      box.current.querySelector<HTMLElement>("button")?.focus();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toast]);
  const error = toast?.tone === "error";
  // screen readers hear that there is an action, and how to get to it in time
  const said = toast
    ? [toast.text, toast.action && t("toast.actionHint", { action: toast.action.label, key: TOAST_KEY })]
        .filter(Boolean)
        .join(". ")
    : "";
  return (
    <Ctx.Provider value={show}>
      {children}
      {/* two fixed live regions, so screen readers announce each kind reliably */}
      <div className="sr-only" role="status" aria-live="polite">
        {toast && !error ? said : ""}
      </div>
      <div className="sr-only" role="alert">
        {toast && error ? said : ""}
      </div>
      {toast &&
        placed &&
        createPortal(
          <div
            ref={box}
            className="toast"
            key={toast.id}
            style={error ? { borderColor: "var(--color-danger-line)" } : undefined}
            onMouseEnter={() => setHover(true)}
            onMouseLeave={() => setHover(false)}
            onFocus={(e) => {
              setFocused(true);
              // reached by Tab or a click: remember where from, as Alt+N does
              const from = e.relatedTarget as HTMLElement | null;
              if (!returnTo.current && from && !e.currentTarget.contains(from)) returnTo.current = from;
            }}
            onBlur={(e) => {
              if (e.currentTarget.contains(e.relatedTarget)) return;
              setFocused(false);
              returnTo.current = null; // gone elsewhere: that is where the focus is now
            }}
            onKeyDown={(e) => {
              if (e.key !== "Escape") return;
              // only the toast closes: not the dialog it is in, nor the storyboard's swap or sheet
              e.preventDefault();
              e.stopPropagation();
              dismiss();
            }}
          >
            <span className={error ? "danger-text" : undefined}>{toast.text}</span>
            {toast.action && (
              <button
                type="button"
                className="btn sm"
                aria-keyshortcuts={TOAST_KEY}
                title={TOAST_KEY}
                onClick={() => {
                  toast.action!.run();
                  dismiss();
                }}
              >
                {toast.action.label}
              </button>
            )}
            <button
              type="button"
              className="icon-btn sm bare"
              aria-label={t("toast.close")}
              onClick={dismiss}
            >
              <X className="ico" />
            </button>
          </div>,
          host && host.isConnected && (host as HTMLDialogElement).open ? host : document.body,
        )}
    </Ctx.Provider>
  );
}

export const useToast = () => useContext(Ctx);

const FOCUSABLE =
  "button:not(:disabled), [href], input:not(:disabled), select, textarea, [tabindex]:not([tabindex='-1'])";

/** The focus leaves the closing toast: to where it came from, else to the dialog or the page's main content. */
function focusBack(back: HTMLElement | null, box: HTMLElement) {
  if (back?.isConnected && back !== document.body) {
    back.focus({ preventScroll: true });
    if (document.activeElement === back) return;
  }
  const dialog = box.closest("dialog");
  if (dialog) {
    const first = [...dialog.querySelectorAll<HTMLElement>(FOCUSABLE)].find((el) => !box.contains(el));
    first?.focus({ preventScroll: true });
    return;
  }
  const main = document.querySelector<HTMLElement>("main");
  if (!main) return;
  if (!main.hasAttribute("tabindex")) main.tabIndex = -1;
  main.focus({ preventScroll: true });
}
