import { FormEvent, useState } from "react";
import { Alert } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useLgas } from "../lib/hooks";

type Sent = { farmers: number; by_email: number; email_on: boolean; audience: string };

export default function AnnouncePage() {
  const { user } = useAuth();
  const { lgas } = useLgas();
  const stateLevel = user?.role === "state_admin" || user?.role === "super_admin";
  const [audience, setAudience] = useState("");
  const [title, setTitle] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [sent, setSent] = useState<Sent | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setSent(null);
    if (stateLevel && !audience) {
      setError("Choose who should get this notice.");
      return;
    }
    const where = !stateLevel ? "the farmers in your local government area" : audience === "all" ? "EVERY farmer in Jigawa" : `the farmers in ${lgas.find((lga) => lga.id === audience)?.name ?? "that area"}`;
    if (!window.confirm(`Send this notice to ${where}? It cannot be taken back.`)) return;
    setBusy(true);
    try {
      const body = stateLevel
        ? audience === "all" ? { scope: "all", title, message } : { scope: "lga", lga_id: audience, title, message }
        : { scope: "lga", title, message };
      setSent(await api.post<Sent>("/announcements", body));
      setTitle("");
      setMessage("");
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="dashboard-page narrow">
      <div className="dashboard-heading">
        <div>
          <h1>Announcements</h1>
          <p className="muted">Write one notice to farmers. They see it in their notifications and in the community chat, and by email if they confirmed an address.</p>
        </div>
      </div>
      <Alert kind="error">{error}</Alert>
      {sent && (
        <Alert kind="success">
          Sent to {sent.farmers} {sent.farmers === 1 ? "farmer" : "farmers"} ({sent.audience}).{" "}
          {sent.email_on ? `${sent.by_email} will also get it by email.` : "Email is not switched on yet, so nobody was emailed."}
        </Alert>
      )}
      <form className="table-card form-grid" onSubmit={submit}>
        {stateLevel && (
          <label className="full-width">Send to
            <select value={audience} onChange={(event) => setAudience(event.target.value)} required>
              <option value="">Choose…</option>
              <option value="all">All farmers in Jigawa</option>
              {lgas.map((lga) => <option key={lga.id} value={lga.id}>{lga.name}</option>)}
            </select>
          </label>
        )}
        <label className="full-width">Title
          <input value={title} onChange={(event) => setTitle(event.target.value)} minLength={3} maxLength={150} required />
        </label>
        <label className="full-width">Message
          <textarea value={message} onChange={(event) => setMessage(event.target.value)} minLength={3} maxLength={1500} rows={6} required />
        </label>
        <div className="full-width form-actions">
          <button className="button button-primary" disabled={busy}>{busy ? "Sending…" : "Send announcement"}</button>
        </div>
      </form>
    </section>
  );
}
