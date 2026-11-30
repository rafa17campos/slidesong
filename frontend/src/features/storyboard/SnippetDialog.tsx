import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import type { Project } from "@/api/types";
import { Dialog } from "@/components/ui/Dialog";

import { makeSnippet } from "./actions";

export function SnippetDialog({
  open,
  onClose,
  project: p,
  i,
}: {
  open: boolean;
  onClose: () => void;
  project: Project;
  i: number;
}) {
  const { t } = useTranslation("storyboard");
  // made again whenever the project changed (edit_rev); kept a minute for reopening
  const q = useQuery({
    queryKey: ["snippet", p.id, i, p.edit_rev ?? 0, p.title_overlay, p.subtitles],
    queryFn: () => makeSnippet(p.id, i),
    enabled: open,
    staleTime: 60_000,
    gcTime: 60_000,
    retry: false,
    refetchOnWindowFocus: false, // it runs ffmpeg: never again just for coming back to the tab
  });
  return (
    <Dialog open={open} onClose={onClose} title={t("shot.title", { n: i + 1 })} wide>
      {q.data ? (
        <video
          src={`/api/projects/${p.id}/files/${q.data.file}`}
          controls
          autoPlay
          playsInline
          style={{ width: "100%", borderRadius: 8, background: "var(--color-stage)" }}
        />
      ) : q.error ? (
        <p className="danger-text">{t("snippet.failed", { error: q.error.message })}</p>
      ) : (
        <p className="muted">{t("snippet.making")}</p>
      )}
    </Dialog>
  );
}
