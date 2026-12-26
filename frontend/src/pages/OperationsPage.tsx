import { FormEvent, useState } from "react";
import { Alert, Spinner, StatusPill } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLoad } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { formatDate, label } from "../lib/types";

type Alerts = { alerts: { id: string; lga_name: string; cause_name: string; crop_text: string | null; farmers: number; status: string; last_seen: string; first_seen: string; note: string | null }[]; note?: string; threshold?: number; window_days?: number };
type Visit = { id: string; tracking_number: string; complaint_title: string; farmer_name: string; officer_name: string; scheduled_for: string; purpose: string; status: string; outcome: string | null };
type InputReq = { id: string; farmer_name: string; farmer_phone: string; lga_name: string; input_type: string; item: string; quantity_kg: number; season: string; reason: string | null; status: string; decision_note: string | null; created_at: string };
type Summary = Record<string, { requests: number; kg: number }>;
type Perf = { officers: { officer_id: string; full_name: string; lga_name: string; open_cases: number; visits_scheduled: number; visits_completed: number; average_rating: number | null; ratings: number }[]; note: string };

const TABS = ["warning", "visits", "inputs", "officers"] as const;
type Tab = (typeof TABS)[number];

function EarlyWarning() {
  const t = useT();
  const [filter, setFilter] = useState("open");
  const data = useLoad(() => api.get<Alerts>(`/outbreaks?status_filter=${filter}`), [filter]);
  const [error, setError] = useState("");

  async function setStatus(id: string, status: "open" | "resolved") {
    const note = status === "resolved" ? window.prompt(t("What was done? (optional)")) ?? undefined : undefined;
    setError("");
    try {
      await api.post(`/outbreaks/${id}/status`, { status, note: note || null });
      data.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  return (
    <div className="table-card">
      <div className="card-head">
        <h2>{t("Early warning: crop problems reported by several farmers")}</h2>
        <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label={t("Show")}>
          <option value="open">{t("Open")}</option><option value="resolved">{t("Resolved")}</option><option value="all">{t("All")}</option>
        </select>
      </div>
      <p className="muted">{data.data?.threshold ? `${t("An alert is raised when")} ${data.data.threshold} ${t("different farmers in one LGA report the same problem within")} ${data.data.window_days} ${t("days")}. ` : ""}{data.data?.note}</p>
      <Alert kind="error">{error || data.error}</Alert>
      {data.loading && <Spinner />}
      {data.data && data.data.alerts.length === 0 && <p>{t("No alerts.")}</p>}
      {data.data?.alerts.map((alert) => (
        <article key={alert.id} className="request-card">
          <div className="card-head"><strong>{alert.cause_name}</strong><StatusPill status={alert.status === "open" ? "action_required" : "resolved"} /></div>
          <p>{alert.lga_name} · {alert.farmers} {t("farmers")}{alert.crop_text ? ` · ${alert.crop_text}` : ""}</p>
          <small className="muted">{t("First reported")} {formatDate(alert.first_seen)} · {t("Latest")} {formatDate(alert.last_seen)}</small>
          {alert.note && <p>{alert.note}</p>}
          {alert.status === "open" ? (
            <button type="button" className="button button-secondary" onClick={() => void setStatus(alert.id, "resolved")}>{t("Mark as resolved")}</button>
          ) : (
            <button type="button" className="button button-secondary" onClick={() => void setStatus(alert.id, "open")}>{t("Reopen")}</button>
          )}
        </article>
      ))}
    </div>
  );
}

function Visits() {
  const t = useT();
  const [filter, setFilter] = useState("scheduled");
  const data = useLoad(() => api.get<Visit[]>(`/visits?status_filter=${filter}`), [filter]);
  const [error, setError] = useState("");

  async function close(id: string, status: "completed" | "cancelled") {
    const outcome = status === "completed" ? window.prompt(t("What was found or done?")) : "";
    if (status === "completed" && !outcome) return;
    setError("");
    try {
      await api.patch(`/visits/${id}`, { status, outcome: outcome || null });
      data.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  return (
    <div className="table-card">
      <div className="card-head">
        <h2>{t("Field visits")}</h2>
        <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label={t("Show")}>
          <option value="scheduled">{t("Scheduled")}</option><option value="completed">{t("Completed")}</option><option value="cancelled">{t("Cancelled")}</option><option value="all">{t("All")}</option>
        </select>
      </div>
      <p className="muted">{t("Schedule a visit from a complaint's page. Assign an officer to the complaint first.")}</p>
      <Alert kind="error">{error || data.error}</Alert>
      {data.loading && <Spinner />}
      {data.data && data.data.length === 0 && <p>{t("No visits.")}</p>}
      {data.data?.map((visit) => (
        <article key={visit.id} className="request-card">
          <div className="card-head"><strong>{formatDate(visit.scheduled_for, true)}</strong><StatusPill status={visit.status === "scheduled" ? "assigned" : visit.status === "completed" ? "resolved" : "rejected"} /></div>
          <p>{visit.tracking_number} · {visit.farmer_name} → {visit.officer_name}</p>
          <p className="muted">{visit.purpose}</p>
          {visit.outcome && <p><strong>{t("Outcome")}:</strong> {visit.outcome}</p>}
          {visit.status === "scheduled" && (
            <div className="dashboard-actions">
              <button type="button" className="button button-primary" onClick={() => void close(visit.id, "completed")}>{t("Mark completed")}</button>
              <button type="button" className="button button-secondary" onClick={() => void close(visit.id, "cancelled")}>{t("Cancel visit")}</button>
            </div>
          )}
        </article>
      ))}
    </div>
  );
}

function InputRequests() {
  const t = useT();
  const [filter, setFilter] = useState("pending");
  const data = useLoad(() => api.get<InputReq[]>(`/inputs?status_filter=${filter}`), [filter]);
  const summary = useLoad(() => api.get<Summary>("/inputs/summary"), []);
  const [error, setError] = useState("");

  async function decide(id: string, status: string) {
    const note = status === "rejected" ? window.prompt(t("Reason for the farmer (required)")) : window.prompt(t("Note for the farmer (optional)"));
    if (status === "rejected" && !note) return;
    setError("");
    try {
      await api.patch(`/inputs/${id}`, { status, note: note || null });
      data.reload();
      summary.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  return (
    <div className="table-card">
      <div className="card-head">
        <h2>{t("Seed and fertiliser requests")}</h2>
        <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label={t("Show")}>
          {["pending", "approved", "distributed", "rejected", "all"].map((s) => <option key={s} value={s}>{label(s)}</option>)}
        </select>
      </div>
      {summary.data && (
        <p className="muted">{["pending", "approved", "distributed", "rejected"].map((s) => `${label(s)}: ${summary.data?.[s]?.requests ?? 0} (${(summary.data?.[s]?.kg ?? 0).toLocaleString()} kg)`).join(" · ")}</p>
      )}
      <Alert kind="error">{error || data.error}</Alert>
      {data.loading && <Spinner />}
      {data.data && data.data.length === 0 && <p>{t("No requests.")}</p>}
      {data.data?.map((req) => (
        <article key={req.id} className="request-card">
          <div className="card-head"><strong>{req.item} · {req.quantity_kg.toLocaleString()} kg</strong><StatusPill status={req.status} /></div>
          <p>{req.farmer_name} · <a href={`tel:${req.farmer_phone}`}>{req.farmer_phone}</a> · {req.lga_name} · {req.season}</p>
          {req.reason && <p className="muted">{req.reason}</p>}
          {req.decision_note && <p><strong>{t("Note")}:</strong> {req.decision_note}</p>}
          <div className="dashboard-actions">
            {req.status === "pending" && <button type="button" className="button button-primary" onClick={() => void decide(req.id, "approved")}>{t("Approve")}</button>}
            {req.status === "approved" && <button type="button" className="button button-primary" onClick={() => void decide(req.id, "distributed")}>{t("Mark distributed")}</button>}
            {(req.status === "pending" || req.status === "approved") && <button type="button" className="button button-secondary" onClick={() => void decide(req.id, "rejected")}>{t("Reject")}</button>}
          </div>
        </article>
      ))}
    </div>
  );
}

function OfficerPerformance() {
  const t = useT();
  const data = useLoad(() => api.get<Perf>("/feedback/officers"), []);
  return (
    <div className="table-card table-scroll">
      <h2>{t("Officer workload and farmer ratings")}</h2>
      <Alert kind="error">{data.error}</Alert>
      {data.loading && <Spinner />}
      {data.data && (
        <>
          <table className="data-table">
            <thead><tr><th>{t("Officer")}</th><th>{t("LGA")}</th><th>{t("Open cases")}</th><th>{t("Visits planned")}</th><th>{t("Visits done")}</th><th>{t("Average rating")}</th></tr></thead>
            <tbody>
              {data.data.officers.map((o) => (
                <tr key={o.officer_id}>
                  <td>{o.full_name}</td><td>{o.lga_name}</td><td>{o.open_cases}</td><td>{o.visits_scheduled}</td><td>{o.visits_completed}</td>
                  <td>{o.average_rating == null ? "—" : `${o.average_rating} / 5 (${o.ratings})`}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <small className="muted">{data.data.note}</small>
        </>
      )}
    </div>
  );
}

export default function OperationsPage() {
  const { user } = useAuth();
  const t = useT();
  const [tab, setTab] = useState<Tab>("warning");
  const names: Record<Tab, string> = { warning: t("Early warning"), visits: t("Visits"), inputs: t("Input requests"), officers: t("Officers") };
  if (!user) return <Spinner />;
  return (
    <section className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">{t("Operations")}</p>
          <h1>{t("Operations")}</h1>
          <p className="muted">{t("Watch for spreading crop problems, plan field visits, handle input requests and see how the service is doing.")}</p>
        </div>
      </div>
      <div className="tabs" role="tablist">
        {TABS.map((id) => <button key={id} type="button" role="tab" aria-selected={tab === id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{names[id]}</button>)}
      </div>
      {tab === "warning" && <EarlyWarning />}
      {tab === "visits" && <Visits />}
      {tab === "inputs" && <InputRequests />}
      {tab === "officers" && <OfficerPerformance />}
    </section>
  );
}
