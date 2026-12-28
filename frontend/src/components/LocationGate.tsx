import { ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { LoaderCircle, MapPin } from "lucide-react";
import LocationHelp from "./LocationHelp";
import { useAuth } from "../lib/auth";
import { useT } from "../lib/i18n";
import {
  LocationError,
  LocationProblem,
  REFRESH_MS,
  dueForSending,
  getFix,
  permissionState,
  recentlyShared,
  sendFix,
  watchPermission,
} from "../lib/location";

type State = "checking" | "ok" | LocationProblem;

/**
 * Farmers must have location switched on to use the app. While it is on, the app quietly sends the latest
 * location every 15 minutes. Staff and visitors who are not signed in are not asked.
 * A short GPS hiccup does not lock anyone out if this phone shared its location in the last day.
 */
export default function LocationGate({ children }: { children: ReactNode }) {
  const { user, signOut } = useAuth();
  const t = useT();
  const required = user?.role === "farmer";
  const [state, setState] = useState<State>("checking");
  const hadFix = useRef(false);
  const running = useRef(false);

  const check = useCallback(async () => {
    if (running.current) return;
    running.current = true;
    try {
      if ((await permissionState()) === "denied") {
        setState("denied");
        return;
      }
      const fix = await getFix(15_000, 5 * 60_000);
      hadFix.current = true;
      setState("ok");
      if (dueForSending()) void sendFix(fix).catch(() => undefined);
    } catch (caught) {
      const problem = caught instanceof LocationError ? caught.problem : "unavailable";
      const transient = problem === "timeout" || problem === "unavailable";
      // A passing failure is forgiven if location worked a moment ago, in this session or on this phone today.
      setState(transient && (hadFix.current || recentlyShared()) ? "ok" : problem);
    } finally {
      running.current = false;
    }
  }, []);

  useEffect(() => {
    if (!required) return;
    setState("checking");
    void check();
    const stopWatching = watchPermission(() => void check());
    const timer = window.setInterval(() => void check(), REFRESH_MS);
    const onVisible = () => !document.hidden && void check();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopWatching();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [required, check]);

  if (!required || state === "ok") return <>{children}</>;

  if (state === "checking") {
    return <div className="page-loading" role="status"><LoaderCircle size={18} className="spin" aria-hidden="true" /> {t("Checking your location…")}</div>;
  }

  return (
    <section className="notice-page location-gate">
      <div className="notice-card">
        <span className="stage-icon"><MapPin size={26} aria-hidden="true" /></span>
        <h1>{t("Turn on your location to continue")}</h1>
        <p>{t("Farmers must share their location to use J-AGRIC AI. We keep only your latest location, and only staff in your area can see it.")}</p>
        <LocationHelp problem={state} />
        <div className="location-gate-actions">
          <button type="button" className="button button-primary" onClick={() => void check()}>
            <MapPin size={17} aria-hidden="true" /> {t("Allow location")}
          </button>
          <button type="button" className="button button-secondary" onClick={() => signOut()}>{t("Sign out")}</button>
        </div>
      </div>
    </section>
  );
}
