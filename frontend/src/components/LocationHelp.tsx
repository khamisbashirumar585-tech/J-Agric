import { useT } from "../lib/i18n";
import type { LocationProblem } from "../lib/location";

/** Plain steps for fixing each location problem, written for a phone. */
export default function LocationHelp({ problem }: { problem: LocationProblem }) {
  const t = useT();
  if (problem === "denied") {
    return (
      <div className="location-help" role="alert">
        <p><strong>{t("Location is switched off for this website.")}</strong></p>
        <ol>
          <li>{t("iPhone: tap the “aA” button in the address bar, then Website Settings, then Location, then Allow.")}</li>
          <li>{t("Android: tap the lock icon in the address bar, then Permissions, then Location, then Allow.")}</li>
          <li>{t("Also check that Location Services (iPhone) or Location (Android) is turned on in your phone settings.")}</li>
        </ol>
        <p className="muted">{t("Then tap the button again.")}</p>
      </div>
    );
  }
  const text: Record<Exclude<LocationProblem, "denied">, string> = {
    unavailable: "Your phone could not find your location. Turn on Location (GPS), move to an open area and try again.",
    timeout: "Finding your location took too long. Check that Location is on and that you have signal, then try again.",
    unsupported: "This browser cannot share your location. Open the website in Safari or Chrome.",
    insecure: "Location only works on a secure website address that starts with https.",
  };
  return <div className="location-help" role="alert"><p>{t(text[problem])}</p></div>;
}
