import { useEffect, useState } from "react";
import { Download, ImageIcon, Sparkles } from "lucide-react";
import { Alert } from "./ui";
import { api, errorMessage, fetchBlob } from "../lib/api";
import { useT } from "../lib/i18n";

type Props = { cropKey: string; quantityKg: number | undefined; budget: string; power: string; materials: string[]; name: string };

/** Asks the image service for a realistic picture of the designed store. The picture is saved, so asking again is free. */
export default function StoragePicture({ cropKey, quantityKg, budget, power, materials, name }: Props) {
  const t = useT();
  const [available, setAvailable] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [src, setSrc] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api.get<{ available: boolean }>("/ai/images/status").then((s) => alive && setAvailable(s.available)).catch(() => alive && setAvailable(null));
    return () => {
      alive = false;
    };
  }, []);
  useEffect(() => () => { if (src) URL.revokeObjectURL(src); }, [src]);

  async function make() {
    if (!quantityKg) return;
    setBusy(true);
    setError("");
    try {
      const made = await api.post<{ url: string }>("/ai/storage-design/image", { crop_key: cropKey, quantity_kg: quantityKg, budget, power, materials });
      setSrc(URL.createObjectURL(await fetchBlob(made.url)));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="result-block storage-picture">
      {src ? (
        <figure>
          <img src={src} alt={`${t("AI picture of the store for")} ${name}`} />
          <figcaption>
            {t("AI-made picture. It shows the idea of the store, not exact measurements. Build to the sizes given above.")}{" "}
            <a className="download-link print-hide" href={src} download={`store-${cropKey}.jpg`}><Download size={14} aria-hidden="true" /> {t("Save picture")}</a>
          </figcaption>
        </figure>
      ) : (
        <div className="print-hide">
          <button type="button" className="button button-secondary" onClick={() => void make()} disabled={busy || available === false || !quantityKg}>
            {busy ? <><ImageIcon size={16} aria-hidden="true" /> {t("Making your picture…")}</> : <><Sparkles size={16} aria-hidden="true" /> {t("Make a picture with AI")}</>}
          </button>
          {busy && <p className="muted" role="status">{t("This can take up to a minute.")}</p>}
          {available === false && <p className="muted">{t("AI pictures are not switched on yet. The site owner must connect an image service.")}</p>}
        </div>
      )}
      <Alert kind="error">{error}</Alert>
    </div>
  );
}
