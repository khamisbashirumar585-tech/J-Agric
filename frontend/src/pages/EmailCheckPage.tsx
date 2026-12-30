import { FormEvent, useState } from "react";
import { CheckCircle2, XCircle } from "lucide-react";
import { Alert, Spinner } from "../components/ui";
import { api, errorMessage } from "../lib/api";
import { useLoad } from "../lib/hooks";

type Status = {
  provider: string; enabled: boolean; key_saved: boolean; from_saved: boolean; from_address: string; daily_limit: number;
  sent_last_24h: number; waiting: number; failed: number; recent_problem: string;
  people_with_confirmed_email: number; people_with_unconfirmed_email: number; app_url: string;
};
type Check = { ok: boolean; ms: number; problem: string; technical: string; summary: string };

const yes = (value: boolean) => (value ? "Yes" : "No");

export default function EmailCheckPage() {
  const status = useLoad(() => api.get<Status>("/email/status"), []);
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Check | null>(null);
  const [error, setError] = useState("");
  const [flush, setFlush] = useState("");

  async function test(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setResult(null);
    try {
      setResult(await api.post<Check>("/email/check", { to }));
      status.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  async function sendWaiting() {
    setFlush("");
    setError("");
    try {
      const done = await api.post<Record<string, number>>("/email/send-waiting", {});
      setFlush(`Done. ${done.sent ?? 0} sent, ${done.failed ?? 0} failed, ${done.dropped ?? 0} dropped.`);
      status.reload();
    } catch (caught) {
      setError(errorMessage(caught));
    }
  }

  const s = status.data;
  return (
    <section className="dashboard-page narrow">
      <div className="dashboard-heading">
        <div>
          <h1>Email check</h1>
          <p className="muted">See whether the site can send email, and send a test.</p>
        </div>
      </div>
      <Alert kind="error">{status.error || error}</Alert>
      {status.loading && <Spinner />}
      {s && (
        <div className="table-card">
          <h2>{s.enabled ? <><CheckCircle2 size={20} /> Email is on</> : <><XCircle size={20} /> Email is off</>}</h2>
          <dl className="case-grid">
            <div><dt>Service</dt><dd>{s.provider}</dd></div>
            <div><dt>Key saved</dt><dd>{yes(s.key_saved)}</dd></div>
            <div><dt>Sender address</dt><dd>{s.from_address || "Not set"}</dd></div>
            <div><dt>Sent in the last 24 hours</dt><dd>{s.sent_last_24h} of {s.daily_limit}</dd></div>
            <div><dt>Waiting to be sent</dt><dd>{s.waiting}</dd></div>
            <div><dt>Failed</dt><dd>{s.failed}</dd></div>
            <div><dt>People with a confirmed address</dt><dd>{s.people_with_confirmed_email}</dd></div>
            <div><dt>Not confirmed yet</dt><dd>{s.people_with_unconfirmed_email}</dd></div>
            <div><dt>Links in emails open</dt><dd>{s.app_url}</dd></div>
          </dl>
          {s.recent_problem && <Alert kind="error">Last problem: {s.recent_problem}</Alert>}
          {!s.enabled && (
            <div className="muted">
              <p><strong>To switch email on</strong> (free plan, Brevo):</p>
              <ol>
                <li>Create a free account at brevo.com and verify one sender email address you own.</li>
                <li>In Brevo, open SMTP &amp; API and create an API key. Copy it.</li>
                <li>In Render, open your service, then Environment, and add <code>EMAIL_PROVIDER</code> = <code>brevo</code>, <code>EMAIL_API_KEY</code> = the key, and <code>EMAIL_FROM</code> = the verified sender address.</li>
                <li>Save. Render restarts the site. Come back here and send a test.</li>
              </ol>
              <p>Render's free plan blocks normal email ports, so the site sends through Brevo's or Resend's web service instead.</p>
            </div>
          )}
          <button type="button" className="button button-secondary" onClick={() => void sendWaiting()} disabled={!s.enabled || s.waiting === 0}>Send waiting emails now</button>
          {flush && <Alert kind="info">{flush}</Alert>}
        </div>
      )}
      <form className="table-card form-grid" onSubmit={test}>
        <h2 className="full-width">Send a test email</h2>
        <label className="full-width">Send to
          <input type="email" value={to} onChange={(event) => setTo(event.target.value)} placeholder="you@example.com" required />
        </label>
        <div className="full-width form-actions">
          <button className="button button-primary" disabled={busy}>{busy ? "Sending…" : "Send test"}</button>
        </div>
        {result && (
          <div className="full-width">
            <Alert kind={result.ok ? "success" : "error"}>{result.summary}{result.problem ? ` ${result.problem}` : ""}</Alert>
            {result.technical && <pre className="muted">{result.technical}</pre>}
          </div>
        )}
      </form>
    </section>
  );
}
