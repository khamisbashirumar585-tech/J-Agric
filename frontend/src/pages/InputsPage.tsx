import { FormEvent, useState } from "react";
import { Plus } from "lucide-react";
import { Alert, Modal, SignInPrompt, Spinner, StatusPill } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLoad } from "../lib/hooks";
import { useT } from "../lib/i18n";
import { formatDate, label } from "../lib/types";

type Req = { id: string; input_type: string; item: string; quantity_kg: number; season: string; reason: string | null; status: string; decision_note: string | null; created_at: string };

export default function InputsPage() {
  const { user, loading: authLoading } = useAuth();
  const t = useT();
  const mine = useLoad(() => api.get<Req[]>("/inputs/mine"), [user?.id]);
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ input_type: "fertilizer", item: "", quantity_kg: "", season: `${new Date().getFullYear()} rainy`, reason: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post("/inputs", { ...form, quantity_kg: Number(form.quantity_kg), reason: form.reason || null });
      setAdding(false);
      setForm({ ...form, item: "", quantity_kg: "", reason: "" });
      mine.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  if (authLoading) return <Spinner />;
  if (!user) return <SignInPrompt message={t("Sign in to ask your LGA agriculture office for seed or fertiliser and to follow the decision.")} />;

  return (
    <section className="dashboard-page">
      <div className="dashboard-heading">
        <div>
          <p className="eyebrow">{t("Farm inputs")}</p>
          <h1>{t("Seed and fertiliser requests")}</h1>
          <p className="muted">{t("Send a request to your LGA agriculture office and follow its decision here. A request is not a promise: the office decides what is available.")}</p>
        </div>
        <div className="dashboard-actions">
          <button type="button" className="button button-primary" onClick={() => setAdding(true)}><Plus size={18} /> {t("New request")}</button>
        </div>
      </div>
      <Alert kind="error">{mine.error}</Alert>
      {mine.loading && <Spinner />}
      {mine.data && mine.data.length === 0 && <div className="table-card"><h2>{t("No requests yet")}</h2></div>}
      <div className="request-list">
        {mine.data?.map((req) => (
          <article key={req.id} className="request-card">
            <div className="card-head"><strong>{req.item}</strong><StatusPill status={req.status} /></div>
            <p>{label(req.input_type)} · {req.quantity_kg.toLocaleString()} kg · {req.season}</p>
            {req.reason && <p className="muted">{req.reason}</p>}
            {req.decision_note && <p><strong>{t("Office note")}:</strong> {req.decision_note}</p>}
            <small className="muted">{t("Sent")} {formatDate(req.created_at)}</small>
          </article>
        ))}
      </div>

      {adding && (
        <Modal title={t("New request")} onClose={() => setAdding(false)}>
          <form className="registration-form" onSubmit={submit}>
            <div className="form-grid">
              <label>{t("Type")}
                <select value={form.input_type} onChange={(e) => setForm({ ...form, input_type: e.target.value })}>
                  <option value="seed">{t("Seed")}</option>
                  <option value="fertilizer">{t("Fertiliser")}</option>
                  <option value="other">{t("Other")}</option>
                </select>
              </label>
              <label>{t("Quantity (kg)")}
                <input type="number" min="1" max="100000" value={form.quantity_kg} onChange={(e) => setForm({ ...form, quantity_kg: e.target.value })} required />
              </label>
              <label className="full-width">{t("What exactly?")}
                <input value={form.item} onChange={(e) => setForm({ ...form, item: e.target.value })} minLength={2} maxLength={120} required placeholder={t("e.g. NPK fertiliser, improved millet seed")} />
              </label>
              <label className="full-width">{t("Season")}
                <input value={form.season} onChange={(e) => setForm({ ...form, season: e.target.value })} minLength={3} maxLength={40} required />
              </label>
              <label className="full-width">{t("Why do you need it? (optional)")}
                <textarea value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} maxLength={800} />
              </label>
            </div>
            <Alert kind="error">{error}</Alert>
            <button className="button button-primary registration-submit" disabled={busy}>{busy ? t("Sending…") : t("Send request")}</button>
          </form>
        </Modal>
      )}
    </section>
  );
}
