import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Alert, Spinner } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLgas, useLoad } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { formatDate } from "../lib/types";

type Report = { lat: number; lng: number; cause_name: string; crop_text: string | null; lga_name: string; reported_at: string; in_open_alert: boolean };
type Square = { lat: number; lng: number; farmers: number };
type MapData = { reports: Report[]; farmer_squares: Square[]; open_alerts: { lga_name: string; cause_name: string; farmers: number }[]; window_days: number; note: string };

const JIGAWA: L.LatLngBoundsExpression = [[11.3, 8.4], [13.1, 10.2]];
const HALF = 0.025; // squares are 0.05 degrees wide

// Popups are built from text nodes, never HTML, because crop problem names are typed by farmers.
function popup(lines: string[]): HTMLElement {
  const box = document.createElement("div");
  lines.forEach((line, index) => {
    const row = document.createElement(index === 0 ? "strong" : "div");
    row.textContent = line;
    box.appendChild(row);
  });
  return box;
}

export default function FieldMapPage() {
  const t = useT();
  const { user } = useAuth();
  const { lgas } = useLgas();
  const stateLevel = user?.role === "state_admin" || user?.role === "super_admin";
  const [lgaId, setLgaId] = useState("");
  const data = useLoad(() => api.get<MapData>(`/outbreaks/map${lgaId ? `?lga_id=${lgaId}` : ""}`), [lgaId]);
  const holder = useRef<HTMLDivElement | null>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!holder.current || map.current) return;
    const created = L.map(holder.current, { scrollWheelZoom: false }).fitBounds(JIGAWA);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 17,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a> contributors',
    }).addTo(created);
    layer.current = L.layerGroup().addTo(created);
    map.current = created;
    return () => {
      created.remove();
      map.current = null;
      layer.current = null;
    };
  }, []);

  useEffect(() => {
    const group = layer.current;
    const current = map.current;
    if (!group || !current || !data.data) return;
    group.clearLayers();
    const points: L.LatLngTuple[] = [];
    for (const square of data.data.farmer_squares) {
      L.rectangle([[square.lat - HALF, square.lng - HALF], [square.lat + HALF, square.lng + HALF]], {
        color: "#3b82f6", weight: 1, fillOpacity: Math.min(0.15 + square.farmers * 0.07, 0.55),
      }).bindPopup(popup([`${square.farmers} ${t("farmers")}`])).addTo(group);
      points.push([square.lat, square.lng]);
    }
    for (const report of data.data.reports) {
      L.circleMarker([report.lat, report.lng], {
        radius: 9, weight: 2, color: report.in_open_alert ? "#b91c1c" : "#b45309",
        fillColor: report.in_open_alert ? "#ef4444" : "#f59e0b", fillOpacity: 0.85,
      }).bindPopup(popup([report.cause_name, [report.crop_text, report.lga_name].filter(Boolean).join(" · "), formatDate(report.reported_at)])).addTo(group);
      points.push([report.lat, report.lng]);
    }
    if (points.length) current.fitBounds(L.latLngBounds(points).pad(0.3), { maxZoom: 12 });
    else current.fitBounds(JIGAWA);
  }, [data.data, t]);

  const grouped = useMemo(() => {
    const counts = new Map<string, { cause: string; reports: number; alert: boolean }>();
    for (const r of data.data?.reports ?? []) {
      const key = r.cause_name.toLowerCase();
      const row = counts.get(key) ?? { cause: r.cause_name, reports: 0, alert: false };
      row.reports += 1;
      row.alert = row.alert || r.in_open_alert;
      counts.set(key, row);
    }
    return [...counts.values()].sort((a, b) => b.reports - a.reports);
  }, [data.data]);

  const farmersShown = (data.data?.farmer_squares ?? []).reduce((sum, s) => sum + s.farmers, 0);

  return (
    <section className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">{t("Field map")}</p>
          <h1>{t("Where farmers and crop problems are")}</h1>
          <p className="muted">{t("Crop problems reported by farmers in the last")} {data.data?.window_days ?? 14} {t("days, and where farmers who shared their location are.")}</p>
        </div>
        {stateLevel && (
          <label className="inline-select">{t("Area")}
            <select value={lgaId} onChange={(event) => setLgaId(event.target.value)}>
              <option value="">{t("All LGAs")}</option>
              {lgas.map((lga) => <option key={lga.id} value={lga.id}>{lga.name}</option>)}
            </select>
          </label>
        )}
      </div>

      <Alert kind="error">{data.error}</Alert>
      {data.loading && <Spinner />}
      <div className="field-map-wrap">
        <div ref={holder} className="field-map" role="region" aria-label={t("Map of crop problem reports and farmers")} />
        <ul className="map-legend" aria-label={t("Legend")}>
          <li><span className="swatch swatch-alert" /> {t("Report that is part of an open alert")}</li>
          <li><span className="swatch swatch-report" /> {t("Other crop problem report")}</li>
          <li><span className="swatch swatch-farmers" /> {t("Area with farmers (about 5 km wide, darker means more)")}</li>
        </ul>
      </div>

      {data.data && (
        <div className="table-card">
          <h2>{t("In this view")}</h2>
          <p>{data.data.reports.length} {t("reports on the map")} · {farmersShown} {t("farmers who shared their location")} · {data.data.open_alerts.length} {t("open alerts")}</p>
          {grouped.length === 0 && <p>{t("No reports with a location in this period.")}</p>}
          <ul className="advice-list">
            {grouped.map((row) => <li key={row.cause} className={row.alert ? "advice-warning" : "advice-info"}>{row.cause}: {row.reports} {t("reports")}</li>)}
          </ul>
          <small className="muted">{t("Report points are rounded to about 1 km and no names or phone numbers are shown. An alert means several farmers reported the same problem. It is a reason to inspect, not a confirmed outbreak.")}</small>
        </div>
      )}
    </section>
  );
}
