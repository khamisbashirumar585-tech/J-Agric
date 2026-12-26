import { FormEvent, useState } from "react";
import { ClipboardCheck } from "lucide-react";
import CaseActions from "../components/CaseActions";
import CaseExtras from "../components/CaseExtras";
import ComplaintCase from "../components/ComplaintCase";
import { Alert, Spinner, StatusPill } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLoad } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { ComplaintDetail, formatDate } from "../lib/types";

type Assignment = {
  assignment_id: string;
  complaint_id: string;
  tracking_number: string;
  title: string;
  category: string;
  status: string;
  created_at: string;
};

type OfficerVisit = { id: string; tracking_number: string; farmer_name: string; scheduled_for: string; purpose: string; status: string; outcome: string | null };

function MyVisits() {
  const t = useT();
  const visits = useLoad(() => api.get<OfficerVisit[]>("/visits/assigned"), []);
  const [error, setError] = useState("");
  const upcoming = visits.data?.filter((v) => v.status === "scheduled") ?? [];
  async function close(id: string, status: "completed" | "cancelled") {
    const outcome = status === "completed" ? window.prompt(t("What was found or done?")) : "";
    if (status === "completed" && !outcome) return;
    setError("");
    try {
      await api.patch(`/visits/${id}`, { status, outcome: outcome || null });
      visits.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }
  if (!upcoming.length && !error) return null;
  return (
    <div className="table-card">
      <h2>{t("My planned visits")}</h2>
      <Alert kind="error">{error}</Alert>
      {upcoming.map((v) => (
        <article key={v.id} className="request-card">
          <strong>{formatDate(v.scheduled_for, true)}</strong>
          <p>{v.tracking_number} · {v.farmer_name}</p>
          <p className="muted">{v.purpose}</p>
          <div className="dashboard-actions">
            <button type="button" className="button button-primary" onClick={() => void close(v.id, "completed")}>{t("Mark completed")}</button>
            <button type="button" className="button button-secondary" onClick={() => void close(v.id, "cancelled")}>{t("Cancel visit")}</button>
          </div>
        </article>
      ))}
    </div>
  );
}

const today = () => new Date().toISOString().slice(0, 10);
const emptyReport = () => ({ findings: "", recommendations: "", inspection_date: today(), update_status: "investigation_in_progress", resolution_summary: "" });

export default function OfficerPortalPage() {
  const { user } = useAuth();
  const list = useLoad(() => api.get<Assignment[]>("/officer/complaints/assigned"), []);
  const [selectedId, setSelectedId] = useState("");
  const detail = useLoad(() => (selectedId ? api.get<ComplaintDetail>(`/complaints/${selectedId}`) : Promise.resolve(null)), [selectedId]);
  const [report, setReport] = useState(emptyReport());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  function select(id: string) {
    setSelectedId(id);
    setReport(emptyReport());
    setError("");
    setNotice("");
  }

  function refresh() {
    list.reload();
    detail.reload();
  }

  async function submitReport(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api.post(`/officer/complaints/${selectedId}/reports`, {
        findings: report.findings,
        recommendations: report.recommendations,
        inspection_date: report.inspection_date,
        update_status: report.update_status,
        resolution_summary: report.resolution_summary || null,
      });
      setNotice("Field report submitted and progress recorded.");
      setReport(emptyReport());
      refresh();
    } catch (caught) {
      setError(errorMessage(caught, "Field report could not be submitted."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="officer-page">
      <header className="officer-heading">
        <div>
          <p className="eyebrow">Extension officer portal</p>
          <h1>Assigned complaints</h1>
        </div>
      </header>

      <Alert kind="error">{list.error}</Alert>
      <MyVisits />
      <div className="officer-layout">
        <div className="assignment-list">
          {list.loading && <Spinner />}
          {list.data?.map((item) => (
            <button className={`assignment-card ${selectedId === item.complaint_id ? "active" : ""}`} type="button" key={item.assignment_id} onClick={() => select(item.complaint_id)}>
              <span><ClipboardCheck size={18} /></span>
              <div>
                <small>{item.tracking_number} · {formatDate(item.created_at)}</small>
                <strong>{item.title}</strong>
                <StatusPill status={item.status} />
              </div>
            </button>
          ))}
          {list.data && !list.data.length && <p className="empty-state">No active complaint assignments.</p>}
        </div>

        <div className="report-panel">
          {!selectedId && <div className="empty-state report-empty"><ClipboardCheck size={32} /><p>Select an assigned complaint to see the case and record your work.</p></div>}
          {selectedId && detail.loading && !detail.data && <Spinner />}
          <Alert kind="error">{detail.error}</Alert>
          {detail.data && user && (
            <>
              <ComplaintCase complaint={detail.data} staff />
              <CaseExtras complaintId={detail.data.id} status={detail.data.status} role={user.role} />
              <CaseActions complaint={detail.data} role={user.role} onChanged={refresh} />
              <form className="action-box" onSubmit={submitReport}>
                <h4>Record a field inspection</h4>
                <label>Inspection findings<textarea value={report.findings} onChange={(e) => setReport({ ...report, findings: e.target.value })} minLength={10} required /></label>
                <label>Recommendations<textarea value={report.recommendations} onChange={(e) => setReport({ ...report, recommendations: e.target.value })} minLength={10} required /></label>
                <div className="officer-form-grid">
                  <label>Inspection date<input type="date" max={today()} value={report.inspection_date} onChange={(e) => setReport({ ...report, inspection_date: e.target.value })} required /></label>
                  <label>Investigation status
                    <select value={report.update_status} onChange={(e) => setReport({ ...report, update_status: e.target.value })}>
                      <option value="investigation_in_progress">Investigation in progress</option>
                      <option value="action_required">Action required</option>
                      <option value="resolved">Resolved</option>
                    </select>
                  </label>
                </div>
                <label>Resolution summary <span className="optional">(optional)</span><textarea value={report.resolution_summary} onChange={(e) => setReport({ ...report, resolution_summary: e.target.value })} /></label>
                <Alert kind="error">{error}</Alert>
                <Alert kind="success">{notice}</Alert>
                <button className="button button-primary" type="submit" disabled={busy}>{busy ? "Submitting..." : "Submit field report"}</button>
              </form>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
