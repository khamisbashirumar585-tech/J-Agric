import { useState } from "react";
import { MapPin } from "lucide-react";
import LocationHelp from "./LocationHelp";
import { Alert, Spinner } from "./ui";
import { api } from "../lib/api";
import { useLoad } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { LocationError, LocationProblem, getFix, sendFix } from "../lib/location";

type Profile = { location_updated_at: string | null; location_accuracy_m: number | null };

/** On the farmer's account page: when location was last shared, and a button to refresh it. */
export default function LocationCard() {
  const t = useT();
  const profile = useLoad(() => api.get<Profile>("/farmers/me").catch(() => null), []);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<LocationProblem | null>(null);

  async function refresh() {
    setBusy(true);
    setProblem(null);
    try {
      await sendFix(await getFix(20_000, 0));
      profile.reload();
    } catch (caught) {
      setProblem(caught instanceof LocationError ? caught.problem : "unavailable");
    } finally {
      setBusy(false);
    }
  }

  if (profile.loading) return <div className="table-card"><Spinner /></div>;
  if (!profile.data) return null; // no farmer profile yet: the registration page asks for the location
  const when = profile.data.location_updated_at ? new Date(profile.data.location_updated_at).toLocaleString() : null;

  return (
    <div className="table-card">
      <h2>{t("My location")}</h2>
      {when ? <p className="muted">{t("Last shared")}: <strong>{when}</strong></p> : <Alert kind="info">{t("You have not shared your location yet.")}</Alert>}
      <p className="muted">{t("The app refreshes it while you use it. Only your latest location is kept.")}</p>
      <button type="button" className="button button-secondary" onClick={() => void refresh()} disabled={busy}>
        <MapPin size={17} aria-hidden="true" /> {busy ? t("Finding your location…") : t("Update my location")}
      </button>
      {problem && <LocationHelp problem={problem} />}
    </div>
  );
}
