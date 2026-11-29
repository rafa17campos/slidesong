import { useQueryClient } from "@tanstack/react-query";
import { ImagePlus, Images, Link2, X } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { api, assetUrl } from "@/api/client";
import { applyProject } from "@/api/queries";
import type { Project } from "@/api/types";
import { useToast } from "@/components/ui/Toast";

/** The project's own images: add files or links, and take them out. They take turns over the song. */
export function OwnImages({ project: p, disabled }: { project: Project; disabled: boolean }) {
  const { t } = useTranslation("photos");
  const qc = useQueryClient();
  const toast = useToast();
  const [link, setLink] = useState("");
  const [adding, setAdding] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const images = p.images ?? [];
  const off = disabled || adding;

  const run = async (call: () => Promise<Project>) => {
    setAdding(true);
    try {
      applyProject(qc, p.id, await call());
      return true;
    } catch (e) {
      toast({ text: (e as Error).message, tone: "error" });
      return false;
    } finally {
      setAdding(false);
    }
  };
  const upload = (files: Iterable<File>) => {
    const fd = new FormData();
    for (const f of files) fd.append("files", f);
    if (fd.has("files")) void run(() => api.post<Project>(`/api/projects/${p.id}/images`, fd));
  };
  const addLink = async () => {
    const url = link.trim();
    if (url && (await run(() => api.post<Project>(`/api/projects/${p.id}/images/link`, { url }))))
      setLink("");
  };

  return (
    <section
      className="card-elevated p-6"
      aria-labelledby="f-own"
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault();
        if (!off) upload(e.dataTransfer.files);
      }}
    >
      <div className="card-head">
        <Images className="ico" aria-hidden />
        <h2 id="f-own">{t("own.title")}</h2>
        {images.length > 0 && <span className="badge">{images.length}</span>}
      </div>
      <p className="card-sub" style={{ marginTop: -6 }}>
        {t("own.sub")}
      </p>
      {images.length > 0 && (
        <ul className="own-grid">
          {images.map((a, k) => (
            <li key={a}>
              <div
                className="photo frame-169"
                role="img"
                aria-label={p.assets[a]?.name ?? t("own.image", { n: k + 1 })}
                style={{ backgroundImage: `url(${assetUrl(a, "preview")})` }}
              />
              <button
                type="button"
                className="icon-btn sm"
                aria-label={t("own.remove", { n: k + 1 })}
                title={t("own.remove", { n: k + 1 })}
                disabled={off}
                onClick={() => void run(() => api.del<Project>(`/api/projects/${p.id}/images/${a}`))}
              >
                <X className="ico ico-sm" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="row wrap" style={{ gap: 10, marginTop: 12 }}>
        <input
          ref={file}
          type="file"
          accept="image/*,.heic,.heif"
          multiple
          hidden
          onChange={(e) => {
            upload(e.target.files ?? []);
            e.target.value = "";
          }}
        />
        <button
          type="button"
          className="btn soft-primary"
          disabled={off}
          onClick={() => file.current?.click()}
        >
          <ImagePlus className="ico" aria-hidden />
          {adding ? t("own.adding") : t("own.upload")}
        </button>
        <form
          className="row grow"
          style={{ gap: 8, minWidth: 240 }}
          onSubmit={(e) => {
            e.preventDefault();
            void addLink();
          }}
        >
          <input
            className="input grow"
            type="url"
            inputMode="url"
            value={link}
            onChange={(e) => setLink(e.target.value)}
            // an image copied from a web page: paste it as a file
            onPaste={(e) => {
              if (!e.clipboardData.files.length || off) return;
              e.preventDefault();
              upload(e.clipboardData.files);
            }}
            placeholder={t("own.linkPlaceholder")}
            aria-label={t("own.link")}
            disabled={disabled}
          />
          <button type="submit" className="btn" disabled={off || !link.trim()}>
            <Link2 className="ico" aria-hidden />
            {t("own.add")}
          </button>
        </form>
      </div>
      <p className="text-caption muted" style={{ margin: "10px 0 0" }}>
        {t("own.rights")}
      </p>
    </section>
  );
}
