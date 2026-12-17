import {
  Copy,
  CopyPlus,
  Ellipsis,
  HardDriveDownload,
  Lock,
  LockOpen,
  Redo2,
  Trash2,
  Undo2,
} from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

/** The project's «⋯» menu: undo / redo, a new version, lock, backup, delete. */
export function ProjectMenu({
  onCopy,
  assistantRefs,
  onDelete,
  onVersion,
  onBackup,
  undo,
  redo,
  onUndo,
  onRedo,
  onFreeze,
  frozen,
  disabled,
}: {
  onCopy: () => void;
  /** «Copy reference for Claude» is on (SLIDESONG_ASSISTANT_REFERENCES) */
  assistantRefs: boolean;
  onDelete: () => void;
  onVersion: () => void;
  onBackup: () => void;
  undo: string | null;
  redo: string | null;
  onUndo: () => void;
  onRedo: () => void;
  onFreeze: () => void;
  frozen: boolean;
  disabled: boolean;
}) {
  const { t } = useTranslation(["project", "common"]);
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const id = useId();
  // the ones that can't be used now too: they are focusable, and say why
  const items = () => [...(menu.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? [])];
  /** ↑ on the closed «⋯» opens it on its last item */
  const startAt = useRef<"first" | "last">("first");
  // a menu: the focus goes to its first item, the arrows move through them, Esc closes it back on «⋯»
  useEffect(() => {
    if (!open) return;
    const all = items();
    (startAt.current === "last" ? all[all.length - 1] : all[0])?.focus();
    startAt.current = "first";
    const away = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  const close = () => {
    setOpen(false);
    trigger.current?.focus();
  };
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (!open) {
      if (e.target !== trigger.current || (e.key !== "ArrowDown" && e.key !== "ArrowUp")) return;
      e.preventDefault();
      e.stopPropagation();
      startAt.current = e.key === "ArrowUp" ? "last" : "first";
      setOpen(true);
      return;
    }
    if (e.key === "Escape") {
      // only the menu closes: not the storyboard's sheet or swap underneath (they listen on the window)
      e.preventDefault();
      e.stopPropagation();
      close();
      return;
    }
    if (e.key === "Tab") return setOpen(false);
    const all = items();
    const at = all.indexOf(document.activeElement as HTMLElement);
    const to =
      e.key === "ArrowDown"
        ? (at + 1) % all.length
        : e.key === "ArrowUp"
          ? (at - 1 + all.length) % all.length
          : e.key === "Home"
            ? 0
            : e.key === "End"
              ? all.length - 1
              : null;
    if (to == null || !all.length) return;
    e.preventDefault();
    e.stopPropagation(); // the storyboard's ← → / J K must not move the shot meanwhile
    all[to]!.focus();
  };
  // the focus goes back to «⋯» first: a dialog the item opens returns it there when it closes
  const choose = (fn: () => void) => {
    close();
    fn();
  };
  return (
    <div ref={box} style={{ position: "relative" }} onKeyDown={onKeyDown}>
      <button
        ref={trigger}
        type="button"
        className="icon-btn bare"
        aria-label={t("menu.label")}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => setOpen(!open)}
      >
        <Ellipsis className="ico" />
      </button>
      {open && (
        <div
          ref={menu}
          id={id}
          role="menu"
          aria-label={t("menu.label")}
          className="popover menu"
          style={{ position: "absolute", right: 0, top: "calc(100% + 6px)", zIndex: 40 }}
        >
          <Item off={!undo} onPick={() => choose(onUndo)}>
            <Undo2 className="ico" aria-hidden />{" "}
            {undo ? t("history.undo", { what: undo }) : t("history.nothingToUndo")}
          </Item>
          <Item off={!redo} onPick={() => choose(onRedo)}>
            <Redo2 className="ico" aria-hidden />{" "}
            {redo ? t("history.redo", { what: redo }) : t("history.nothingToRedo")}
          </Item>
          <hr />
          <Item onPick={() => choose(onVersion)}>
            <CopyPlus className="ico" aria-hidden /> {t("menu.newVersion")}
          </Item>
          <Item off={disabled} why={t("menu.busy")} onPick={() => choose(onFreeze)}>
            {frozen ? <LockOpen className="ico" aria-hidden /> : <Lock className="ico" aria-hidden />}{" "}
            {frozen ? t("menu.unlock") : t("menu.lock")}
          </Item>
          <hr />
          <Item onPick={() => choose(onBackup)}>
            <HardDriveDownload className="ico" aria-hidden /> {t("menu.backup")}
          </Item>
          {assistantRefs && (
            <Item onPick={() => choose(onCopy)}>
              <Copy className="ico" aria-hidden /> {t("menu.copyRef")}
            </Item>
          )}
          <hr />
          <Item
            className="danger-text"
            off={disabled || frozen}
            why={frozen ? t("menu.unlockToDelete") : t("menu.busy")}
            onPick={() => choose(onDelete)}
          >
            <Trash2 className="ico" aria-hidden /> {t("menu.delete")}
          </Item>
        </div>
      )}
    </div>
  );
}

/** One of the menu's items. One that can't be used now still takes the focus (it is read, with why), not clicks. */
function Item({
  off = false,
  why,
  onPick,
  className,
  children,
}: {
  off?: boolean;
  why?: string;
  onPick: () => void;
  className?: string;
  children: ReactNode;
}) {
  const whyId = useId();
  const say = off && why;
  return (
    <button
      type="button"
      role="menuitem"
      tabIndex={-1}
      className={className}
      aria-disabled={off || undefined}
      aria-describedby={say ? whyId : undefined}
      title={say || undefined}
      onClick={() => !off && onPick()}
    >
      {children}
      {say && (
        <span id={whyId} hidden>
          {why}
        </span>
      )}
    </button>
  );
}
