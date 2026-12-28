import { useState } from "react";
import { CloudRain, Sun, Wind } from "lucide-react";
import Listen from "../components/Listen";
import { Alert, SignInPrompt, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLoad, useLgas } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { formatDate } from "../lib/types";

type Day = { date: string; temp_max_c: number | null; temp_min_c: number | null; rain_mm: number | null; rain_chance_pct: number | null; wind_kmh: number | null };
type Forecast = { lga_id: string; lga_name: string; days: Day[]; advice: { level: string; text: string }[]; based_on?: "your_location" | "lga"; location_note: string; stale: boolean; disclaimer: string };
type Plan = { summary: string; this_week: string[]; demo_mode: boolean; disclaimer: string };

export default function WeatherPage() {
  const { user, loading: authLoading } = useAuth();
  const t = useT();
  const { lgas } = useLgas();
  const [lgaId, setLgaId] = useState("");
  const forecast = useLoad(() => api.get<Forecast>(`/weather/forecast${lgaId ? `?lga_id=${lgaId}` : ""}`), [user?.id, lgaId]);
  const [crop, setCrop] = useState("");
  const [plan, setPlan] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function makePlan() {
    setBusy(true);
    setError("");
    setPlan(null);
    try {
      const query = new URLSearchParams();
      if (crop) query.set("crop", crop);
      if (lgaId) query.set("lga_id", lgaId);
      setPlan(await api.post<Plan>(`/weather/plan?${query.toString()}`));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  if (authLoading) return <Spinner />;
  if (!user) return <SignInPrompt message={t("Sign in to see the 7-day weather for your area and simple farming advice.")} />;
  const data = forecast.data;
  const readAloud = data ? data.advice.map((item) => item.text).join(" ") : "";

  return (
    <section className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">{t("Weather")}</p>
          <h1>{t("Weather and planting advice")}</h1>
          <p className="muted">{t("A 7-day forecast for your area, with advice for farm work.")}</p>
        </div>
        <label className="inline-select">{t("Area")}
          <select value={lgaId} onChange={(event) => setLgaId(event.target.value)}>
            <option value="">{user?.role === "farmer" ? t("Where I am") : t("My own LGA")}</option>
            {lgas.map((lga) => <option key={lga.id} value={lga.id}>{lga.name}</option>)}
          </select>
        </label>
      </div>

      <Alert kind="error">{forecast.error}</Alert>
      {forecast.loading && <Spinner />}
      {data && (
        <>
          <h2>{data.lga_name}</h2>
          {data.based_on === "your_location" && <Alert kind="info">{t("This forecast is for where your phone is, using the location you shared (rounded to about 1 km).")}</Alert>}
          {data.location_note && <Alert kind="info">{data.location_note}</Alert>}
          {data.stale && <Alert kind="info">{t("The weather service could not be reached, so an earlier forecast is shown.")}</Alert>}
          <div className="weather-days">
            {data.days.map((day) => (
              <article key={day.date} className={`weather-day ${(day.rain_mm ?? 0) >= 5 ? "is-rainy" : ""}`}>
                <strong>{formatDate(day.date)}</strong>
                {(day.rain_mm ?? 0) >= 1 ? <CloudRain size={26} aria-hidden="true" /> : <Sun size={26} aria-hidden="true" />}
                <span className="weather-temp">{day.temp_max_c != null ? Math.round(day.temp_max_c) : "–"}° <small>/ {day.temp_min_c != null ? Math.round(day.temp_min_c) : "–"}°</small></span>
                <small>{t("Rain")}: {day.rain_mm ?? 0} mm ({day.rain_chance_pct ?? 0}%)</small>
                <small><Wind size={13} aria-hidden="true" /> {day.wind_kmh != null ? Math.round(day.wind_kmh) : "–"} km/h</small>
              </article>
            ))}
          </div>

          <div className="table-card">
            <div className="card-head"><h2>{t("What this means for your farm")}</h2><Listen text={readAloud} /></div>
            <ul className="advice-list">
              {data.advice.map((item) => <li key={item.text} className={`advice-${item.level}`}>{item.text}</li>)}
            </ul>
            <div className="inline-form">
              <input value={crop} onChange={(e) => setCrop(e.target.value)} placeholder={t("Your crop (optional)")} maxLength={60} aria-label={t("Your crop (optional)")} />
              <button type="button" className="button button-secondary" onClick={() => void makePlan()} disabled={busy}>{busy ? t("Thinking…") : t("Make my weekly plan")}</button>
            </div>
            <Alert kind="error">{error}</Alert>
            {plan && (
              <div className="advice-box">
                {plan.demo_mode && <Alert kind="info">{t("Demo mode: this plan is built from simple forecast rules. It is not AI advice.")}</Alert>}
                <p>{plan.summary}</p>
                <ul>{plan.this_week.map((item) => <li key={item}>{item}</li>)}</ul>
                <Listen text={`${plan.summary} ${plan.this_week.join(". ")}`} />
              </div>
            )}
            <small className="muted">{data.disclaimer} {t("Weather data from Open-Meteo.")}</small>
          </div>
        </>
      )}
    </section>
  );
}
