import { useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useT } from "../lib/i18n";

/** Shown to a farmer who has not agreed to the current privacy notice (they signed up before it existed, or it changed). */
export default function PrivacyBanner() {
  const { user, refresh } = useAuth();
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!user || user.role !== "farmer" || user.privacy_current !== false) return null;

  async function accept() {
    setBusy(true);
    setError("");
    try {
      await api.post("/auth/privacy/accept");
      await refresh();
    } catch (caught) {
      setError(errorMessage(caught));
      setBusy(false);
    }
  }

  return (
    <div className="privacy-banner" role="region" aria-label={t("Privacy notice")}>
      <p>
        {t("Please read how J-AGRIC AI uses your data, including your location, NIN and photo.")} <Link to="/privacy">{t("Read the privacy notice")}</Link>
      </p>
      <button type="button" className="button button-primary" onClick={() => void accept()} disabled={busy}>{busy ? t("Saving…") : t("I have read it and I agree")}</button>
      {error && <small className="form-error">{error}</small>}
    </div>
  );
}
