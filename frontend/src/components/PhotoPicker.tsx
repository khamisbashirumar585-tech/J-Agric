import { useRef, useState } from "react";
import { Camera, ImagePlus, UserRound } from "lucide-react";
import { api } from "../lib/api";
import { fileToJpegDataUrl } from "../lib/photo";
import { useT } from "../lib/i18n";

export type PhotoState = "idle" | "checking" | "ok" | "bad" | "unknown";

type Props = {
  value: string | null;
  onChange: (photo: string | null, state: PhotoState) => void;
  label?: string;
};

/** Take or choose a photo of your face. The server checks it has one clear face and says what to fix. */
export default function PhotoPicker({ value, onChange, label }: Props) {
  const t = useT();
  const camera = useRef<HTMLInputElement>(null);
  const gallery = useRef<HTMLInputElement>(null);
  const [state, setState] = useState<PhotoState>("idle");
  const [message, setMessage] = useState("");

  async function pick(file: File | undefined) {
    if (!file) return;
    setMessage("");
    setState("checking");
    let photo: string;
    try {
      photo = await fileToJpegDataUrl(file);
    } catch (caught) {
      setState("bad");
      setMessage(caught instanceof Error ? caught.message : "That file could not be opened as a photo.");
      onChange(null, "bad");
      return;
    }
    onChange(photo, "checking");
    try {
      const result = await api.post<{ ok: boolean; message: string }>("/identity/photo-check", { photo });
      setState(result.ok ? "ok" : "bad");
      setMessage(result.message);
      onChange(photo, result.ok ? "ok" : "bad");
    } catch {
      // The check could not run (no network, for example). The server checks again when you submit.
      setState("unknown");
      setMessage(t("We could not check the photo just now. It will be checked when you send the form."));
      onChange(photo, "unknown");
    }
  }

  return (
    <div className="photo-picker">
      <div className="photo-label">{label ?? t("Photo of your face")}</div>
      <div className="photo-row">
        <span className={`photo-frame photo-${state}`}>
          {value ? <img src={value} alt={t("Your photo")} /> : <UserRound size={44} aria-hidden="true" />}
        </span>
        <div className="photo-actions">
          <button type="button" className="button button-secondary" onClick={() => camera.current?.click()}>
            <Camera size={18} aria-hidden="true" /> {t("Take a photo")}
          </button>
          <button type="button" className="button button-secondary" onClick={() => gallery.current?.click()}>
            <ImagePlus size={18} aria-hidden="true" /> {t("Choose a photo")}
          </button>
        </div>
      </div>
      <input ref={camera} type="file" accept="image/*" capture="user" hidden onChange={(event) => { void pick(event.target.files?.[0]); event.target.value = ""; }} />
      <input ref={gallery} type="file" accept="image/*" hidden onChange={(event) => { void pick(event.target.files?.[0]); event.target.value = ""; }} />
      <p className="muted photo-tip">{t("Look straight at the camera in good light. Be alone in the photo and keep your face uncovered. This photo is used to check your identity and as your profile picture.")}</p>
      {state === "checking" && <p className="photo-status" role="status">{t("Checking the photo…")}</p>}
      {message && state !== "checking" && (
        <p className={`photo-status photo-status-${state}`} role={state === "bad" ? "alert" : "status"}>{message}</p>
      )}
    </div>
  );
}
