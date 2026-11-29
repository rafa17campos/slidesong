import { useCallback, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { useConfirm } from "@/components/ui/Confirm";

/**
 * Asks before a photo with a warning goes into a shot from a burst strip (the chooser's grid asks on the card).
 * `if (!(await allowed(photo.sensitive))) return;` and render the dialog.
 */
export function useSensitiveAsk(): [(warning?: string | null) => Promise<boolean>, ReactNode] {
  const { t } = useTranslation("chooser");
  const [ask, dialog] = useConfirm();
  const allowed = useCallback(
    async (warning?: string | null) =>
      !warning ||
      ask({
        title: t("card.confirm.warning", { warning }),
        body: t("card.confirm.ask"),
        confirm: t("card.confirm.yes"),
        tone: "warning",
        safe: true,
      }),
    [ask, t],
  );
  return [allowed, dialog];
}
