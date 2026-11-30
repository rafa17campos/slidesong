import { RefreshCw } from "lucide-react";
import { useTranslation } from "react-i18next";

import { useAlbums } from "@/api/queries";

export function AlbumPicker({
  value,
  onChange,
}: {
  value: string | null;
  onChange: (id: string | null) => void;
}) {
  const { t } = useTranslation("photos");
  const { data, refetch, isFetching } = useAlbums();
  return (
    <div className="row">
      <select
        className="select grow"
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value || null)}
        aria-label={t("album.label")}
      >
        <option value="">{t("album.none")}</option>
        {data?.map((a) => (
          <option key={a.id} value={a.id}>
            {t("album.option", { name: a.name, count: a.count })}
          </option>
        ))}
        {value && !data?.some((a) => a.id === value) && <option value={value}>{t("album.chosen")}</option>}
      </select>
      <button
        type="button"
        className="icon-btn"
        aria-label={t("album.refresh")}
        title={t("album.refresh")}
        onClick={() => void refetch()}
        disabled={isFetching}
      >
        <RefreshCw className={`ico ${isFetching ? "spin" : ""}`} />
      </button>
    </div>
  );
}
