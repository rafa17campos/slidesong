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
import { useEffect, useId, useRef, useState } from "react";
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
  const items = () => [
    ...(menu.current?.querySelectorAll<HTMLElement>('[role="menuitem"]:not(:disabled)') ?? []),
  ];
  // a menu: the focus goes to its first item, the arrows move through them, Esc closes it back on «⋯»
  useEffect(() => {
    if (!open) return;
    items()[0]?.focus();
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
    if (!open) return;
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
          <button type="button" role="menuitem" tabIndex={-1} onClick={() => choose(onUndo)} disabled={!undo}>
            <Undo2 className="ico" aria-hidden />{" "}
            {undo ? t("history.undo", { what: undo }) : t("history.nothingToUndo")}
          </button>
          <button type="button" role="menuitem" tabIndex={-1} onClick={() => choose(onRedo)} disabled={!redo}>
            <Redo2 className="ico" aria-hidden />{" "}
            {redo ? t("history.redo", { what: redo }) : t("history.nothingToRedo")}
          </button>
          <hr />
          <button type="button" role="menuitem" tabIndex={-1} onClick={() => choose(onVersion)}>
            <CopyPlus className="ico" aria-hidden /> {t("menu.newVersion")}
          </button>
          <button
            type="button"
            role="menuitem"
            tabIndex={-1}
            onClick={() => choose(onFreeze)}
            disabled={disabled}
          >
            {frozen ? <LockOpen className="ico" aria-hidden /> : <Lock className="ico" aria-hidden />}{" "}
            {frozen ? t("menu.unlock") : t("menu.lock")}
          </button>
          <hr />
          <button type="button" role="menuitem" tabIndex={-1} onClick={() => choose(onBackup)}>
            <HardDriveDownload className="ico" aria-hidden /> {t("menu.backup")}
          </button>
          {assistantRefs && (
            <button type="button" role="menuitem" tabIndex={-1} onClick={() => choose(onCopy)}>
              <Copy className="ico" aria-hidden /> {t("menu.copyRef")}
            </button>
          )}
          <hr />
          <button
            type="button"
            role="menuitem"
            tabIndex={-1}
            className="danger-text"
            onClick={() => choose(onDelete)}
            disabled={disabled || frozen}
            title={frozen ? t("menu.unlockToDelete") : undefined}
          >
            <Trash2 className="ico" aria-hidden /> {t("menu.delete")}
          </button>
        </div>
      )}
    </div>
  );
}
