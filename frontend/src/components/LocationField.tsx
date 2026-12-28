import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, LoaderCircle, MapPin } from "lucide-react";
import LocationHelp from "./LocationHelp";
import { useT } from "../lib/i18n";
import { Fix, LocationError, LocationProblem, getFix, permissionState } from "../lib/location";

type Props = { value: Fix | null; onChange: (fix: Fix | null) => void };

/** The "share your location" step of the registration form. The form cannot be sent without it. */
export default function LocationField({ value, onChange }: Props) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<LocationProblem | null>(null);
  const alive = useRef(true);

  const ask = useCallback(async () => {
    setBusy(true);
    setProblem(null);
    try {
      const fix = await getFix(20_000, 0);
      if (alive.current) onChange(fix);
    } catch (caught) {
      if (!alive.current) return;
      onChange(null);
      setProblem(caught instanceof LocationError ? caught.problem : "unavailable");
    } finally {
      if (alive.current) setBusy(false);
    }
  }, [onChange]);

  // If the phone has already said yes to this website, read the location straight away.
  useEffect(() => {
    alive.current = true;
    void permissionState().then((state) => {
      if (alive.current && state === "granted") void ask();
    });
    return () => {
      alive.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="location-field full-width">
      <p className="muted">
        {t("J-AGRIC AI needs your location to register you and to serve you in your area. Your phone will ask for permission. We keep only your latest location, and only staff in your area can see it.")}
      </p>
      {value ? (
        <p className="location-ok" role="status">
          <CheckCircle2 size={18} aria-hidden="true" />
          <span>
            {t("Location shared")}
            {value.accuracy_m !== null && <> ({t("accurate to about")} {Math.max(1, Math.round(value.accuracy_m))} m)</>}
          </span>
        </p>
      ) : null}
      <button type="button" className="button button-secondary" onClick={() => void ask()} disabled={busy}>
        {busy ? <LoaderCircle size={17} className="spin" aria-hidden="true" /> : <MapPin size={17} aria-hidden="true" />}
        {busy ? t("Finding your location…") : value ? t("Update my location") : t("Share my location")}
      </button>
      {problem && <LocationHelp problem={problem} />}
    </div>
  );
}
