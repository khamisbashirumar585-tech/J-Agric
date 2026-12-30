import { FormEvent, useState } from "react";
import { ArrowRight, Sprout } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import ProfileFields, { EMPTY_PROFILE, ProfileValues, profilePayload } from "../components/ProfileFields";
import LocationField from "../components/LocationField";
import NinFields from "../components/NinFields";
import PhotoPicker, { PhotoState } from "../components/PhotoPicker";
import { Alert } from "../components/ui";
import { ApiError, api, errorMessage } from "../lib/api";
import { roleHome, useAuth } from "../lib/auth";
import { useT } from "../lib/i18n";
import type { Fix } from "../lib/location";

export default function FarmerRegistrationPage() {
  const navigate = useNavigate();
  const t = useT();
  const { user, signIn, refresh } = useAuth();
  const [account, setAccount] = useState({ full_name: "", phone: "", email: "", password: "" });
  const [profile, setProfile] = useState<ProfileValues>(EMPTY_PROFILE);
  const [nin, setNin] = useState("");
  const [consent, setConsent] = useState(false);
  const [privacy, setPrivacy] = useState(false);
  const [photo, setPhoto] = useState<string | null>(null);
  const [photoState, setPhotoState] = useState<PhotoState>("idle");
  const [fix, setFix] = useState<Fix | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const staffSignedIn = user !== null && user.role !== "farmer";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      if (!user) {
        try {
          await api.post("/auth/register", { ...account, email: account.email.trim() || undefined, nin, nin_consent: consent, photo, latitude: fix?.latitude, longitude: fix?.longitude, privacy_accepted: privacy });
        } catch (caught) {
          // A previous attempt may have created the account but not the profile: carry on and sign in.
          // Only "this phone number already exists" means a half-finished earlier attempt; a taken NIN is a real error.
          if (!(caught instanceof ApiError && caught.status === 409 && /phone number/i.test(caught.message))) throw caught;
        }
        await signIn(account.phone, account.password);
      }
      try {
        await api.post("/farmers/me", { ...profilePayload(profile), latitude: fix?.latitude, longitude: fix?.longitude, accuracy_m: fix?.accuracy_m });
      } catch (caught) {
        if (!(caught instanceof ApiError && caught.status === 409)) throw caught;
      }
      if (user) {
        // Already signed in (an older account): add the NIN and photo to it.
        try {
          const identity = await api.get<{ status: string }>("/identity/me");
          if (identity.status === "missing") await api.post("/identity/me", { nin, nin_consent: consent, photo });
        } catch (caught) {
          if (!(caught instanceof ApiError && caught.status === 409)) throw caught;
        }
      }
      await refresh();
      navigate("/dashboard", { replace: true });
    } catch (caught) {
      setError(errorMessage(caught, "Registration could not be completed."));
    } finally {
      setLoading(false);
    }
  }

  if (staffSignedIn) {
    return (
      <section className="notice-page">
        <div className="notice-card">
          <h1>You are signed in as staff</h1>
          <p>Farmer registration is for farmers. Sign out first if you want to register a farmer account.</p>
          <Link className="button button-primary" to={roleHome(user.role)}>Go to my dashboard</Link>
        </div>
      </section>
    );
  }

  return (
    <section className="registration-page">
      <div className="registration-card">
        <div className="registration-heading">
          <span className="stage-icon"><Sprout size={28} /></span>
          <div>
            <p className="eyebrow">Farmer profile</p>
            <h1>Register as a farmer</h1>
          </div>
        </div>

        <form className="registration-form" onSubmit={handleSubmit}>
          {!user && (
            <fieldset>
              <legend>Account information</legend>
              <div className="form-grid">
                <label>
                  Full name
                  <input value={account.full_name} onChange={(event) => setAccount({ ...account, full_name: event.target.value })} minLength={2} autoComplete="name" required />
                </label>
                <label>
                  Phone number
                  <input type="tel" value={account.phone} onChange={(event) => setAccount({ ...account, phone: event.target.value })} placeholder="08012345678" autoComplete="tel" required />
                </label>
                <label className="full-width">
                  Email address (optional)
                  <input type="email" value={account.email} onChange={(event) => setAccount({ ...account, email: event.target.value })} placeholder="name@example.com" autoComplete="email" />
                  <small className="muted">We send a link to confirm it. Once confirmed, we email you updates about your complaints, programmes and announcements from your local government office. You can stop them at any time.</small>
                </label>
                <label className="full-width">
                  Password (at least 8 characters)
                  <input type="password" value={account.password} onChange={(event) => setAccount({ ...account, password: event.target.value })} minLength={8} autoComplete="new-password" required />
                </label>
              </div>
            </fieldset>
          )}
          {user && <Alert kind="info">Signed in as {user.full_name}. Complete your farm details below.</Alert>}

          <fieldset>
            <legend>Your identity</legend>
            <div className="form-grid">
              <NinFields nin={nin} consent={consent} onNin={setNin} onConsent={setConsent} />
              <div className="full-width">
                <PhotoPicker value={photo} onChange={(next, state) => { setPhoto(next); setPhotoState(state); }} />
              </div>
            </div>
          </fieldset>

          <fieldset>
            <legend>Your location</legend>
            <div className="form-grid">
              <LocationField value={fix} onChange={setFix} />
            </div>
          </fieldset>

          <ProfileFields values={profile} onChange={setProfile} />

          {!user && (
            <label className="check-row full-width">
              <input type="checkbox" checked={privacy} onChange={(event) => setPrivacy(event.target.checked)} required />
              <span>{t("I have read the")} <Link to="/privacy" target="_blank" rel="noopener">{t("privacy notice")}</Link> {t("and I agree.")}</span>
            </label>
          )}

          <Alert kind="error">{error}</Alert>

          <button className="button button-primary registration-submit" type="submit" disabled={loading || (!user && !privacy) || !profile.ward_id || !fix || nin.length !== 11 || !consent || !photo || photoState === "bad" || photoState === "checking"}>
            {loading ? "Creating profile..." : "Create farmer profile"}
            {!loading && <ArrowRight size={18} />}
          </button>
          {!user && <p className="auth-help">Already registered? <Link to="/login">Sign in</Link></p>}
        </form>
      </div>
    </section>
  );
}
