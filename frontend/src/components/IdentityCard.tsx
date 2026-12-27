import { FormEvent, useState } from "react";
import { BadgeCheck, Clock3, ShieldAlert } from "lucide-react";
import Avatar, { forgetPhoto } from "./Avatar";
import NinFields from "./NinFields";
import PhotoPicker, { PhotoState } from "./PhotoPicker";
import { Alert, Spinner } from "./ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLoad } from "../lib/hooks";
import { useT } from "../lib/i18n";

export type IdentitySummary = {
  status: "missing" | "pending" | "verified" | "rejected";
  nin_masked: string | null;
  has_photo: boolean;
  review_note: string | null;
};

/** A farmer's own photo, NIN status and the form to add or fix them. */
export default function IdentityCard() {
  const { user } = useAuth();
  const t = useT();
  const identity = useLoad(() => api.get<IdentitySummary>("/identity/me"), []);
  const [nin, setNin] = useState("");
  const [consent, setConsent] = useState(false);
  const [photo, setPhoto] = useState<string | null>(null);
  const [photoState, setPhotoState] = useState<PhotoState>("idle");
  const [changing, setChanging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState("");

  if (!user) return null;
  if (identity.loading) return <div className="table-card"><Spinner /></div>;
  const info = identity.data;
  if (!info) return <div className="table-card"><Alert kind="error">{identity.error}</Alert></div>;

  const needsForm = info.status === "missing" || info.status === "rejected";
  const ready = photo !== null && photoState !== "bad" && photoState !== "checking";

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setDone("");
    try {
      if (needsForm) await api.post("/identity/me", { nin, nin_consent: consent, photo });
      else await api.put("/identity/photo", { photo });
      forgetPhoto(user!.id);
      setNin("");
      setConsent(false);
      setPhoto(null);
      setChanging(false);
      setPhotoState("idle");
      setDone(t("Saved. Your details are waiting for review."));
      identity.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  const pill =
    info.status === "verified" ? <span className="id-pill id-verified"><BadgeCheck size={15} aria-hidden="true" /> {t("Verified")}</span>
    : info.status === "pending" ? <span className="id-pill id-pending"><Clock3 size={15} aria-hidden="true" /> {t("Waiting for review")}</span>
    : info.status === "rejected" ? <span className="id-pill id-rejected"><ShieldAlert size={15} aria-hidden="true" /> {t("Needs your attention")}</span>
    : <span className="id-pill id-missing"><ShieldAlert size={15} aria-hidden="true" /> {t("Not added yet")}</span>;

  return (
    <div className="table-card identity-card" id="identity">
      <h2>{t("My identity")}</h2>
      <div className="identity-head">
        {info.has_photo ? <Avatar userId={user.id} name={user.full_name} size={96} /> : <Avatar name={user.full_name} size={96} />}
        <div>
          <p>{pill}</p>
          {info.nin_masked && <p className="muted">NIN: <strong>{info.nin_masked}</strong></p>}
          {info.status === "pending" && <p className="muted">{t("Staff will check your NIN and photo. You will get a notification.")}</p>}
          {info.status === "rejected" && info.review_note && <Alert kind="error">{info.review_note}</Alert>}
          {info.status === "missing" && <p className="muted">{t("Add your NIN and a photo of your face to finish your profile.")}</p>}
        </div>
      </div>

      {(needsForm || changing) && (
        <form className="form-grid" onSubmit={submit}>
          {needsForm && <NinFields nin={nin} consent={consent} onNin={setNin} onConsent={setConsent} />}
          <div className="full-width">
            <PhotoPicker value={photo} onChange={(next, state) => { setPhoto(next); setPhotoState(state); }} />
          </div>
          <div className="full-width">
            <Alert kind="error">{error}</Alert>
            <button className="button button-primary" type="submit" disabled={busy || !ready || (needsForm && (nin.length !== 11 || !consent))}>
              {busy ? t("Saving…") : needsForm ? t("Send for review") : t("Save new photo")}
            </button>
          </div>
        </form>
      )}
      {!needsForm && !changing && (
        <button type="button" className="button button-secondary" onClick={() => { setChanging(true); setDone(""); }}>{t("Change photo")}</button>
      )}
      {info.status === "verified" && changing && <p className="muted">{t("A new photo is checked by staff again.")}</p>}
      <Alert kind="success">{done}</Alert>
    </div>
  );
}
