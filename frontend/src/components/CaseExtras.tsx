import { FormEvent, useState } from "react";
import { Star } from "lucide-react";
import { Alert, StatusPill } from "./ui";
import { api, errorMessage } from "../lib/api";
import { useLoad } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { formatDate } from "../lib/types";
import type { Role } from "../lib/types";

type Visit = { id: string; scheduled_for: string; purpose: string; status: string; outcome: string | null; officer_name: string };
type Feedback = { given: boolean; rating?: number; comment?: string | null };

/** Field visits for a complaint, the farmer's rating once resolved, and (staff) a form to schedule a visit. */
export default function CaseExtras({ complaintId, status, role, onChanged }: { complaintId: string; status: string; role: Role; onChanged?: () => void }) {
  const t = useT();
  const isFarmer = role === "farmer";
  const visits = useLoad(() => api.get<Visit[]>(`/visits/complaint/${complaintId}`), [complaintId]);
  const feedback = useLoad(() => api.get<Feedback>(`/feedback/complaint/${complaintId}`), [complaintId, status]);
  const [when, setWhen] = useState("");
  const [purpose, setPurpose] = useState("");
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState("");
  const closed = status === "resolved" || status === "rejected";

  async function schedule(event: FormEvent) {
    event.preventDefault();
    setError("");
    setDone("");
    try {
      await api.post("/visits", { complaint_id: complaintId, scheduled_for: new Date(when).toISOString(), purpose });
      setDone(t("Visit scheduled. The farmer has been notified."));
      setWhen("");
      setPurpose("");
      visits.reload();
      onChanged?.();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  async function rate(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api.post("/feedback", { complaint_id: complaintId, rating, comment: comment || null });
      feedback.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  return (
    <>
      <section className="case-section">
        <h4>{t("Field visits")}</h4>
        {visits.data && visits.data.length === 0 && <p className="muted">{t("No visits planned.")}</p>}
        {visits.data?.map((visit) => (
          <article key={visit.id} className="report-card">
            <div className="card-head"><strong>{formatDate(visit.scheduled_for, true)}</strong><StatusPill status={visit.status === "scheduled" ? "assigned" : visit.status === "completed" ? "resolved" : "rejected"} /></div>
            <p>{visit.purpose}</p>
            {visit.outcome && <p><strong>{t("Outcome")}:</strong> {visit.outcome}</p>}
            {visit.officer_name && <small className="muted">{visit.officer_name}</small>}
          </article>
        ))}
        {!isFarmer && !closed && (
          <form className="action-box" onSubmit={schedule}>
            <h4>{t("Schedule a visit")}</h4>
            <label>{t("Date and time")}<input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} required /></label>
            <label>{t("Purpose")}<input value={purpose} onChange={(e) => setPurpose(e.target.value)} minLength={3} maxLength={300} required /></label>
            <button className="button button-secondary" type="submit">{t("Schedule")}</button>
          </form>
        )}
        <Alert kind="error">{error}</Alert>
        <Alert kind="success">{done}</Alert>
      </section>

      {status === "resolved" && (
        <section className="case-section">
          <h4>{t("Service rating")}</h4>
          {feedback.data?.given ? (
            <p>{feedback.data.rating} / 5 {feedback.data.comment ? `· ${feedback.data.comment}` : ""}</p>
          ) : isFarmer ? (
            <form className="action-box" onSubmit={rate}>
              <p>{t("How well did the office help you?")}</p>
              <div className="rating-row" role="radiogroup" aria-label={t("Rating")}>
                {[1, 2, 3, 4, 5].map((n) => (
                  <button key={n} type="button" role="radio" aria-checked={rating === n} aria-label={`${n}`} className={n <= rating ? "star on" : "star"} onClick={() => setRating(n)}><Star size={28} /></button>
                ))}
              </div>
              <label>{t("Comment (optional)")}<textarea value={comment} maxLength={1000} onChange={(e) => setComment(e.target.value)} /></label>
              <button className="button button-primary" type="submit" disabled={rating === 0}>{t("Send rating")}</button>
            </form>
          ) : <p className="muted">{t("The farmer has not rated this yet.")}</p>}
        </section>
      )}
    </>
  );
}
